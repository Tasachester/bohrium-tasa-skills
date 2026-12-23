"""Read attributed records without automatic NA, ID coercion or duplicate removal."""
import csv,collections,datetime,json,unicodedata,decimal as dm,re
from pathlib import Path
from decimal import Decimal as D
from handoff import sha,read,inside,need,dbopen,schema,qi,pointer,dump
dm.getcontext().prec=120
dm.getcontext().traps[dm.Inexact]=True
def string(x):
    if x is None:return ""
    if isinstance(x,(dict,list)):raise ValueError("project nested data into flat records first")
    if isinstance(x,bytes):raise ValueError("binary field: specify projection")
    return str(x)

# Keep JSON number tokens (including exponent and trailing zeroes) until the
# storage class of each field has been recorded. Public row values stay text.
class _JsonInteger(str):pass
class _JsonReal(str):pass
_STORAGE={str:"text",int:"integer",float:"real",bool:"boolean",
          _JsonInteger:"integer",_JsonReal:"real"}

def _mapped_rows(source,field):
    if "partitions" not in source:return source.get(field,{})
    return {tag+":"+i:cols for tag,t in source["partitions"].items()
            for i,cols in t.get(field,{}).items()}

def null_map(source):
    """Return explicit SQL/JSON nulls indexed by the same _row as the snapshot."""
    return _mapped_rows(source,"null_rows")

def require_key_types(source,fields):
    """Reject ambiguous storage classes before text conversion can merge IDs."""
    need(isinstance(fields,(list,tuple)) and all(isinstance(k,str) and k.strip() for k in fields)
         and len(fields)==len(set(fields)),"supply distinct key column names")
    tables=list(source["partitions"].values()) if "partitions" in source else [source]
    for k in fields:
        kinds=set()
        for t in tables:
            need(k in t["column_types"],"unknown key column "+k)
            kinds.update(t["column_types"][k])
        need(len(kinds)<=1 and "boolean" not in kinds,
             f"mixed or invalid source key type for {k!r}: {sorted(kinds)}; check dictionary before mapping")

def table(root,opt):
    path=inside(root,opt["file"]);kind=opt.get("format",path.suffix.lower()[1:])
    trace=dict(file=opt["file"],sha256=sha(path),format=kind)
    if 'header_rows' in opt:
        from transcription import headers
        need(kind in ('csv','tsv','txt','xlsx','xlsm'),'unsupported multi-row header format')
        need(type(opt.get('header',1)) is int and opt.get('header',1)>=1,'first header row must be positive')
    if kind in ("db","sqlite","sqlite3"):
        trace["null_rows"]={}
        c=dbopen(path)
        try:
            trace["schema"]=schema(c)
            sql=opt.get("sql")
            if not sql:
                t=opt["table"];need(t in trace["schema"],"no such table "+t);sql="SELECT * FROM "+qi(t)
            need(re.match(r"(?i)^\s*(SELECT|WITH)\b",sql),"read only select required")
            cur=c.execute(sql,opt.get("params",[]));trace.update(sql=sql,parameters=opt.get("params",[]))
            names=[x[0] for x in cur.description];rows=[(i,row) for i,row in enumerate(cur,1)]
        finally:c.close()
    elif kind in ("xlsx","xlsm"):
        import openpyxl
        wb=openpyxl.load_workbook(path,data_only=True,read_only=True)
        need("sheet" in opt or len(wb.sheetnames)==1,"choose sheet")
        ws=wb[opt.get("sheet",wb.sheetnames[0])];trace["sheet"]=ws.title
        seq=ws.iter_rows(min_row=opt.get("header",1),values_only=True)
        if 'header_rows' in opt:
            names=headers(opt,([string(c) for c in row] for row in seq),trace)
        else:names=next(seq,[])
        rows=list(enumerate(seq,opt.get("header",1)+opt.get("header_rows",1)));wb.close()
        import excel
        trace["formula_cells"]=excel.inspect(path,ws.title,opt.get("accept_cached_formulas"))
    elif kind in ("json","jsonl"):
        def pairs(items):
            need(len(dict(items))==len(items),"duplicate field in source JSON")
            return dict(items)
        def bad_constant(s):raise ValueError("nonfinite JSON number "+s)
        def raw(s):return json.loads(s,parse_float=_JsonReal,parse_int=_JsonInteger,
                                     parse_constant=bad_constant,object_pairs_hook=pairs)
        text=path.read_text(encoding="utf-8-sig")
        obj=pointer(raw(text),opt.get("pointer","")) if kind=="json" else [raw(s) for s in text.splitlines() if s.strip()]
        need(isinstance(obj,list) and obj and all(isinstance(r,dict) for r in obj),"select record list")
        names=list(dict.fromkeys(k for r in obj for k in r))
        trace["null_rows"]={}
        rows=[(i,[r.get(k) for k in names]) for i,r in enumerate(obj,1)]
    else:
        enc=opt.get("encoding","utf-8-sig");sep=opt.get("delimiter","\t" if kind=="tsv" else ",")
        trace.update(encoding=enc,delimiter=sep)
        with path.open(encoding=enc,errors="strict",newline="") as f:
            r=csv.reader(f,delimiter=sep,strict=True)
            for _ in range(opt.get("header",1)-1):next(r)
            names=headers(opt,r,trace) if "header_rows" in opt else (opt["names"] if "names" in opt else next(r,[]))
            rows=[(r.line_num,row) for row in r]
            if opt.get("skip_blank_lines"):
                trace["skipped_empty_lines"]=[i for i,row in rows if not row]
                rows=[(i,row) for i,row in rows if row]
    names=[string(k) for k in names];ren=opt.get("rename",{})
    need(not any("\ufffd" in name or "\0" in name for name in names),"damaged header; verify source bytes")
    need(set(ren)<=set(names),"unknown rename source")
    cols=[ren.get(k,k) for k in names]
    need(cols and all(isinstance(k,str) and k.strip() and "\0" not in k and "\ufffd" not in k for k in cols)
         and len(set(cols))==len(cols) and not {"_row","@key","@rule"}&set(cols),"duplicate, blank or reserved column")
    trace.update(mapping=dict(zip(names,cols)),n=len(rows))
    data=[];types={k:set() for k in cols}
    is_json=kind in ("json","jsonl")
    for i,row in rows:
        need(len(row)==len(cols),f"ragged or blank row at {i}")
        for name,k,v in zip(names,cols,row):
            if v is None:
                field="null_rows" if "null_rows" in trace else "blank_rows"
                if is_json and name not in obj[i-1]:field="absent_rows"
                trace.setdefault(field,{}).setdefault(str(i),[]).append(k)
            else:
                types[k].add(_STORAGE.get(type(v),type(v).__name__))
        record=dict(zip(cols,map(string,row)),_row=str(i))
        need(not any("\0" in v for v in record.values()),f"null byte at {i}: check encoding")
        data.append(record)
    need(data or (kind in ("sqlite","db","sqlite3") and opt.get("expected_rows")==0),"empty input")
    trace["column_types"]={k:sorted(s) for k,s in types.items()}
    if "key_columns" in opt:require_key_types(trace,opt["key_columns"])
    return data,trace
def save(path,rows,cols=None):
    with Path(path).open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols or list(rows[0]));w.writeheader();w.writerows(rows)
def decimal(x):
    v=D(str(x));need(v.is_finite(),"not finite");return v
def reconcile(root,opt,rows,*,source=None):
    b,t=table(root,opt)
    fields=opt["compare"]
    need(isinstance(fields,list) and fields and len(set(fields))==len(fields) and rows and
         set(fields)<=set(t["column_types"])&set(rows[0]),"declare common columns")
    numeric=opt.get("numeric",[])
    need(isinstance(numeric,list) and set(numeric)<=set(fields),"declare numeric comparison columns")
    def histogram(data,trace):
        nulls=null_map(trace);absent=_mapped_rows(trace,"absent_rows")
        def value(r,k):
            if k in nulls.get(r["_row"],()):return ("null",)
            if k in absent.get(r["_row"],()):return ("absent",)
            return decimal(r[k]) if k in numeric and r[k]!="" else r[k]
        return collections.Counter(tuple(value(r,k) for k in fields) for r in data)
    x,y=histogram(rows,source or {}),histogram(b,t)
    return dict(database_or_table=t,columns=fields,only_source=sum((x-y).values()),only_check=sum((y-x).values()),match=x==y)
def profile(rows,keys):
    from collections import Counter
    out={}
    for k in keys:
        vals=Counter(r[k] for r in rows);n=len(rows)
        out[k]=dict(n=n,blank=sum(c for a,c in vals.items() if a.strip()==""),distinct=len(vals),common=vals.most_common(4))
    return out
_EXPONENTS="⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻"
def normalized(s,rule):
    if rule.get("footnotes"):
        from transcription import split
        s,_=split(s,rule)
    # Transliterate a printed exponent BEFORE NFKC would change 10³ to 103.
    if rule.get("type")=="number":
        if "glyphs" in rule:
            from glyphs10 import translate
            s=translate(s,rule)
        if rule.get("scientific_print"):
            match=re.fullmatch(r"\s*([+\-−]?[0-9０-９.,．，]+)\s*[×·]\s*10(?:\s*\^\s*([+\-−]?[0-9]+)|([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))\s*",s)
            if match:
                exponent=match[2] or match[3].translate(str.maketrans(_EXPONENTS,"0123456789+-"))
                s=match[1]+"e"+exponent
        # A footnote, superscript or subscript is not a measurement digit.
        if any(c in s for c in _EXPONENTS+"₀₁₂₃₄₅₆₇₈₉") and s not in rule.get("map",{}):
            return s
        if rule.get("decimal_spaces"):
            s=re.sub(r"(?<=[0-9０-９])\s*([.．,，])\s*(?=[0-9０-９])",r"\1",s)
        if any(c in s for c in _EXPONENTS+"₀₁₂₃₄₅₆₇₈₉"):
            return rule["map"][s]
    if rule.get("nfkc"):s=unicodedata.normalize("NFKC",s)
    if rule.get("trim"):s=s.strip()
    if rule.get("casefold"):s=s.casefold()
    result=rule.get("map",{}).get(s,s)
    need(isinstance(result,str) and (not s.strip() or result.strip()),"map must yield a nonempty text token; use missing for nulls")
    return result

def combine(root,cfg):
    """Union only explicitly selected same-grain partitions with identical named fields."""
    if "sources" not in cfg:
        return table(root,cfg["source"])
    need("source" not in cfg and cfg["sources"],"select source OR sources")
    tables={};rows=[];columns=None
    for src in cfg["sources"]:
        tag=src["id"]
        need(tag and ":" not in tag and tag not in tables,"supply unique source id")
        data,t=table(root,src)
        if columns is None:columns=list(data[0])
        need(set(columns)==set(data[0]),"align partition schemas with rename first")
        tables[tag]=t
        for row in data:
            row["_row"]=tag+":"+row["_row"]
            rows.append({k:row[k] for k in columns})
    return rows,dict(partitions=tables,n=len(rows))

def resolve(config,root):
    if "review11" in config:
        import review11
        config=review11.configure(config,root)
    cfg=_dictionary(config,root)
    if "column_roles" in cfg:
        from roles10 import wide
        return wide(cfg)
    if "roles" in (cfg.get("metric") or {}):
        from roles10 import expand
        return expand(cfg)
    return cfg

def _dictionary(config,root):
    """Compile metric long-form field/unit catalogs, independently of row order."""
    import copy
    cfg=copy.deepcopy(config);m=cfg.get("metric")
    if not m or "catalog" not in m:return cfg
    c=m.pop("catalog")
    items,source=table(root,c["source"])
    need(not m.get("by_name"),"select metric.catalog OR by_name")
    by=m["by_name"]={}
    names=c["columns"]
    need({"name","unit","target","factor"}<=set(names) and set(names.values())<=set(items[0]),"catalog fields")
    allowed={"name","unit","target","factor","min","max","offset"}
    need(set(names)<=allowed,"unmapped catalog column")
    for item in items:
        row={k:item[v].strip() for k,v in names.items()}
        k,u=row["name"],row["unit"]
        need(k and u and row["target"],"empty catalog key or target unit")
        f=decimal(row["factor"]);need(f>0,"nonpositive scale")
        r=by.setdefault(k,dict(type="number",unit_column=c["unit_column"],target_unit=row["target"],factors={},unit_offsets={},basis=[]))
        need(r["target_unit"]==row["target"] and u not in r["factors"],"duplicate or inconsistent metric-unit rule")
        r["factors"][u]=row["factor"];r["unit_offsets"][u]=row.get("offset") or "0"
        decimal(r["unit_offsets"][u]);r["basis"].append(source["file"]+":"+item["_row"])
        for key in ("min","max"):
            if row.get(key):
                need(key not in r or decimal(r[key])==decimal(row[key]),"inconsistent metric bounds")
                r[key]=row[key]
        if "min" in r and "max" in r:need(decimal(r["min"])<=decimal(r["max"]),"inverted metric range")
    cfg["catalog_evidence"]=source
    for k,r in by.items():
        need(r["target_unit"] in r["factors"],"missing target identity in catalog: "+k)
    return cfg

def compiled_rules(cfg,cols):
    """Check the entire dictionary, including unobserved units and metrics."""
    common=cfg.get("rules",{});m=cfg.get("metric")
    base=set("type trim nfkc casefold map missing actions basis".split())
    numeric=set("unit_column target_unit factors unit_offsets min max integer numeric_sentinels scale offset minus decimal_comma thousands strip_suffix scientific_print decimal_spaces inline_units footnotes glyphs plain_decimal".split())
    def validate(k,r):
        kind=r.get("type","text")
        extra={"number":numeric,"text":{"allowed"},"date":{"format"}}
        need(kind in extra,"unrecognized type for "+k)
        unknown=set(r)-base-extra[kind]
        need(not unknown,f"unsupported {k} rule(s): {sorted(unknown)}")
        need(all(v in ("null","quarantine","flag","retain") for v in r.get("actions",{}).values()),"invalid action "+k)
        need(isinstance(r.get("missing",{}),(dict,list)),"declare missing tokens")
        for text,replacement in r.get("map",{}).items():
            need(text.strip() and isinstance(replacement,str) and replacement.strip(),"empty alias "+k)
            if kind=="number":
                need(text not in r.get("missing",{}),"missing token also mapped: "+k)
                need(replacement in r.get("missing",{}) or numstr(replacement,r) is not None,
                     "numeric alias must be an explicit numeric token or missing marker: "+k)
        if kind!="number":return
        from transcription import validate as validate_markers
        validate_markers(r)
        if "plain_decimal" in r:
            need(type(r["plain_decimal"]) is bool and r.get("basis") and not r.get("scientific_print"),
                 "plain_decimal needs evidence, boolean and no exponent repair")
        if "glyphs" in r:
            import glyphs10
            glyphs10.validate(r)
        for k1 in ("decimal_spaces","scientific_print"):
            if k1 in r:need(type(r[k1]) is bool,"expected boolean "+k1)
            if r.get(k1):need(str(r.get("basis","")).strip(),"supply field-level authority for "+k1)
        need(decimal(r.get("scale",1))>0,"nonpositive scale "+k);decimal(r.get("offset",0))
        bounds={a:decimal(r[a]) for a in ("min","max") if a in r}
        if len(bounds)==2:need(bounds["min"]<=bounds["max"],"inverted range "+k)
        if {"unit_column","target_unit","factors","unit_offsets"}&set(r):
            u=r.get("unit_column");t=r.get("target_unit");f=r.get("factors",{});b=r.get("unit_offsets",{})
            need(u in cols and u!=k and t and f and set(b)<=set(f),"incomplete unit dictionary "+k)
            need(all(unit.strip() and decimal(v)>0 for unit,v in f.items()),"nonpositive unit factor "+k)
            for v in b.values():decimal(v)
            if t in f:
                need(decimal(f[t])==1 and decimal(b.get(t,0))==0,"nonidentity target unit "+k)
    if not m:
        for k,r in common.items():validate(k,r)
        return {}
    values=m["value"] if isinstance(m["value"],list) else [m["value"]]
    need(len(values)==len(set(values)) and m["by_name"],"duplicate value columns or empty dictionary")
    for k,r in common.items():
        if k not in values:validate(k,r)
    lookup={}
    for name,entry in m["by_name"].items():
        need(name.strip() and set(entry.get("columns",{}))<=set(values),"bad metric or column override")
        fields=lookup[name]=dict(common)
        for k in values:
            rule={"type":"number",**common.get(k,{}),**{a:v for a,v in entry.items() if a!="columns"},**entry.get("columns",{}).get(k,{})}
            need(rule["type"]=="number","expected number in metric.value")
            if "roles" in m:
                from roles10 import scope
                scope(rule,m["roles"][k])
            validate(k,rule);fields[k]=rule
    return lookup

def numstr(t,rule):
    if rule.get("minus"):t=t.replace("−","-")
    if rule.get("strip_suffix") and t.endswith(rule["strip_suffix"]):
        t=t[:-len(rule["strip_suffix"])].strip()
    if rule.get("plain_decimal") and ("e" in t or "E" in t):return None
    sep=rule.get("thousands")
    point="," if rule.get("decimal_comma") else "."
    if sep:
        need(len(sep)==1 and sep not in "0123456789+-Ee"+point,"invalid grouping separator")
        if sep in t:
            pat=r"[+-]?[0-9]{1,3}(?:"+re.escape(sep)+r"[0-9]{3})+(?:"+re.escape(point)+r"[0-9]*)?(?:[eE][+-]?[0-9]+)?"
            if not re.fullmatch(pat,t):return None
            t=t.replace(sep,"")
    if point==",":
        if "." in t:return None
        t=t.replace(",",".")
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",t):return None
    return t

def evaluate(row,k,rule,context,metric,basis):
    raw=row[k];v=normalized(raw,rule);kind=rule.get("type","text")
    need(kind in ("text","date","number"),"unknown type "+kind)
    rec=dict(row=row["_row"],metric=metric,field=k,kind=kind,before=raw,token=v,after=v,reason="ok",
             action="retain",category="valid",unit_column="",raw_unit="",unit="",target_unit="",
             parsed="",factor="",offset="",converted="",minimum="",maximum="",basis=str(rule.get("basis",basis)))
    if "unit_column" in rule:
        col=rule["unit_column"]
        need(kind=="number" and col!=k and rule.get("factors") and rule.get("target_unit"),"incomplete unit rules")
        rec.update(unit_column=col,raw_unit=row[col],unit=context[col],target_unit=rule["target_unit"])
    def issue(code,group,default="quarantine",value=None):
        need(isinstance(code,str) and code and code not in ("ok","normalized","unit"),"invalid reason label")
        action=rule.get("actions",{}).get(code,default)
        need(action in ("flag","retain","null","quarantine"),"unsupported action for "+code)
        if group=="missing" or action=="null":rec["after"]=""
        elif value is not None:rec["after"]=value
        if group=="invalid" and action=="retain":raise ValueError("invalid item must be flagged, nulled or quarantined")
        rec.update(reason=code,category=group,action=action)
        return rec
    if not raw.strip():return issue("blank","missing","null")
    if "\ufffd" in v:return issue("damaged_text","invalid")
    missing=rule.get("missing",{})
    if raw in missing or v in missing:
        code=missing[raw if raw in missing else v] if isinstance(missing,dict) else "missing_code"
        return issue(code,"missing","null")
    if kind=="date":
        try:
            d=datetime.datetime.strptime(v,rule["format"])
            v=d.date().isoformat() if not any(s in rule["format"] for s in ("%H","%I","%M","%S","%f","%z","%Z")) else d.isoformat()
        except ValueError:return issue("invalid_date","invalid")
    elif kind=="text" and "allowed" in rule and v not in rule["allowed"]:
        return issue("unknown_category","invalid")
    elif kind=="number":
        if rule.get("inline_units"):
            import r10A
            v,mismatch=r10A.split(v,rule,rec["unit"])
            if mismatch:return issue("inline_unit_conflict","invalid")
            rec["token"]=v
        if re.match(r"^\s*[<>≤≥]",v):
            limit=re.sub(r"^\s*(?:<=|>=|<|>|≤|≥)\s*","",v)
            if numstr(limit,rule) is None:return issue("malformed_limit","invalid")
            if rec["unit_column"] and rec["unit"] not in rule["factors"]:return issue("unknown_unit","invalid")
        if re.match(r"^\s*[<>≤≥]",v):return issue("censored","censored","null")
        s=numstr(v,rule)
        if s is None:return issue("invalid_number","invalid")
        if s in missing:
            return issue(missing[s] if isinstance(missing,dict) else "missing_code","missing","null")
        n=decimal(s);rec["parsed"]=str(n)
        if "numeric_sentinels" in rule:
            for marker,label in rule["numeric_sentinels"].items():
                if n==decimal(marker):return issue(label,"missing","null")
        unit=rec["unit"];f=D(1);b=D(0)
        if rec["unit_column"]:
            if unit not in rule["factors"]:return issue("unknown_unit","invalid")
            f=decimal(rule["factors"][unit]);b=decimal(rule.get("unit_offsets",{}).get(unit,0))
            need(f>0,"nonpositive unit factor")
        scale=decimal(rule.get("scale",1));need(scale>0,"nonpositive scale")
        f=f*scale;b=b*scale+decimal(rule.get("offset",0))
        n=n*f
        if b:n+=b
        v=str(n)
        rec.update(factor=str(f),offset=str(b),converted=v,minimum=str(rule.get("min","")),maximum=str(rule.get("max","")))
        if rule.get("integer") and n!=n.to_integral_value():return issue("noninteger","invalid",value=v)
        if ("min" in rule and n<decimal(rule["min"])) or ("max" in rule and n>decimal(rule["max"])):
            return issue("range","outlier",value=v)
    rec["after"]=v
    if raw!=v or (rec["factor"] and (decimal(rec["factor"])!=1 or decimal(rec["offset"])!=0)):
        rec.update(reason="normalized",action="convert")
    return rec

def compare_cell(z,cfg):
    if cfg.get("revision"):
        from versions10 import comparison
        return comparison(z)
    v=z["after"]
    if z["category"]!="valid":
        return (z["category"],z["reason"],z["before"] if z["category"] in ("censored","invalid","outlier") else v,z["unit"])
    if v and z["field"] in cfg.get("compare_numbers",[]):v=decimal(v)
    return ("valid",v)

def clean(rows,cfg,nulls=None,absent=None):
    nulls=nulls or {}
    absent=absent or {}
    revision=cfg.get("revision")
    rules=cfg.get("rules",{});metric=cfg.get("metric");cols=[k for k in rows[0] if k!="_row"]
    keys=cfg.get("key",[]);compare=cfg.get("compare_fields",cols)
    if "C" in cfg.get("review11",{}).get("features",""):
        from review11 import comparison_C
        compare=comparison_C(cfg,cols)
    need(isinstance(keys,list) and len(set(keys))==len(keys) and isinstance(compare,list) and compare and set(compare)<=set(cols) and set(rules)<=set(cols) and set(keys)<=set(cols),"unknown rule, comparison or key")
    need(set(cfg.get("compare_numbers",[]))<=set(cols),"unknown numeric comparison")
    compiled=compiled_rules(cfg,cols)
    if revision is not None:
        need(isinstance(revision,dict),"invalid revision")
        for local_rules in (list(compiled.values()) or [rules]):
            for f in revision.get("fields",[]):
                need(local_rules.get(f,{}).get("type")=="number","revision fields require number rules: "+f)
    if metric:
        values=metric["value"] if isinstance(metric["value"],list) else [metric["value"]]
        need(values and set(values)<=set(cols) and metric["field"] in cols and metric["field"] not in values,"metric fields")
    changes=[];cells=[];groups=collections.defaultdict(list);log=[];states={};staged={};byrow={}
    def event(i,k,reason,before,after,action):
        changes.append(dict(row=i,field=k,reason=reason,before=before,after=after,action=action))
    def reject(i,reason):
        states[i]["disposition"]="excluded"
        states[i]["reasons"].append(reason)
    for row in rows:
        i=row["_row"]
        states[i]=dict(row=i,key="",disposition="kept",reasons=[],review=[],group="",survivor="",metric="")
        s=states[i];local=dict(rules);m="";unknown=False
        if metric:
            field=metric["field"];m=normalized(row[field],local.get(field,{}));s["metric"]=m
            unknown=m not in metric["by_name"]
            if not unknown:local=compiled[m]
        ctx={k:normalized(row[k],local.get(k,{})) for k in cols}
        ledger=byrow[i]={}
        for k in cols:
            rule=local.get(k,{})
            if unknown and k in values:rule={}
            rec=evaluate(row,k,rule,ctx,m,cfg.get("source_ref") or cfg.get("basis") or "recipe.json")
            if k in nulls.get(i,()) or k in absent.get(i,()):
                tag="source_null" if k in nulls.get(i,()) else "source_absent"
                rec.update(reason=tag,category="missing",after="",action=rule.get("actions",{}).get(tag,"null"))
            if unknown and k==field:rec.update(reason="unknown_metric",action="quarantine",category="invalid")
            if unknown and k in values:
                rec.update(kind="number",reason="unknown_metric",category="invalid",after="",action="null")
            if "B" in cfg.get("review11",{}).get("features","") and k==cfg["metric"]["value"]:
                from review11 import classify_B
                classify_B(rec,rule)
            ledger[k]=rec
            if ((rec["category"]=="missing" or rec["reason"]=="below_limit") and rec["unit_column"] and
                rec["unit"] not in rule["factors"]):
                # A missing numeric cell and an invalid declared unit are distinct facts.
                label=k+":unknown_unit"
                action=rule.get("actions",{}).get("unknown_unit","quarantine")
                need(action in ("quarantine","flag","null"),"cannot retain unknown unit")
                if action=="quarantine":reject(i,label)
                else:s["review"].append(label)
                event(i,"@rule",label,rec["raw_unit"],"",action)
            if rec["action"]=="quarantine":reject(i,k+":"+rec["reason"])
            if rec["action"]=="flag":s["review"].append(k+":"+rec["reason"])
        targets={}
        for k,z in ledger.items():
            u=z["unit_column"]
            if not u or not z["converted"] or not z["after"]:continue
            need(u not in targets or targets[u]==z["target_unit"],"inconsistent target for shared unit")
            targets[u]=z["target_unit"]
        for u,t in targets.items():
            if ledger[u]["category"]!="valid":
                reject(i,u+":ambiguous_unit")
                continue
            if ledger[u]["after"]!=t:
                if any(z["unit_column"]==u and z["after"] and not z["converted"] for z in ledger.values()):
                    reject(i,u+":mixed_unit")
                    continue
                ledger[u].update(reason="unit",after=t,action="convert")
        r=staged[i]={**{k:c["after"] for k,c in ledger.items()},"_row":i}
        for k,c in ledger.items():
            if c["reason"]!="ok":event(i,k,c["reason"],c["before"],c["after"],c["action"])
            cells.append(c)
        for constraint in cfg.get("ordered",[]):
            fields=constraint["fields"];tag=constraint["id"]
            need(len(fields)>=2 and set(fields)<=set(cols) and tag and constraint.get("basis"),"ordered rule must have fields, id and basis")
            if constraint.get("metrics") and m not in constraint["metrics"]:continue
            entries=[ledger[k] for k in fields]
            need(all(x["kind"]=="number" for x in entries) or unknown,"order QC only compares numeric fields")
            if unknown:continue
            need(len({x["target_unit"] for x in entries})==1,"order QC requires common units")
            if any(x["category"]!="valid" for x in entries):
                action=constraint.get("unavailable","flag");reason="not_evaluable:"+tag
            elif any(decimal(r[a])>decimal(r[b]) for a,b in zip(fields,fields[1:])):
                action=constraint.get("action","quarantine");reason="order_violation:"+tag
            else:continue
            need(action in ("flag","quarantine"),"unsupported order disposition")
            if action=="quarantine":reject(i,reason)
            else:s["review"].append(reason)
            event(i,"@rule",reason,json.dumps([r[k] for k in fields],ensure_ascii=False),"",action)
        if "balances" in cfg:
            from relations10 import inspect_row
            for tag,action,before,after in inspect_row(cfg,ledger,m):
                if action=="quarantine":reject(i,tag)
                else:s["review"].append(tag)
                event(i,"@rule",tag,before,after,action)
        key=tuple(r[k] for k in keys);s["key"]=json.dumps(key,ensure_ascii=False)
        if keys and any(not r[k].strip() or ledger[k]["category"]!="valid" for k in keys):
            reject(i,"missing_or_invalid_key");event(i,"@key","missing_key",s["key"],"","quarantine")
        elif keys and (revision is not None or s["disposition"]=="kept"):groups[key].append(i)
    if revision is not None:
        from versions10 import choose
        version_events=choose(rows,cfg,states,cells)
        for i,ev in version_events.items():
            states[i]["survivor"]=ev["winner"]
        compare=revision["fields"]
    for key,ids in groups.items():
        if len(ids)<2:continue
        equal=len({tuple(compare_cell(byrow[i][k],cfg) for k in compare) for i in ids})==1
        policy="revision" if revision is not None else (cfg.get("duplicates","flag") if equal else cfg.get("conflicts","quarantine"))
        code="duplicate" if equal else "key_conflict"
        need(policy in ("flag","quarantine","first","last","prefer") or revision is not None,"duplicate policy")
        chosen=ids[0] if policy=="first" else ids[-1] if policy=="last" else ""
        if revision is not None:
            chosen=version_events[ids[0]]["winner"]
        if policy=="prefer":
            p=cfg["priority"];order=p["order"];field=p["field"]
            need(field in cols and order and len(set(order))==len(order),"priority specification")
            ranks=[order.index(staged[i][field]) if staged[i][field] in order else len(order) for i in ids]
            if min(ranks)<len(order) and ranks.count(min(ranks))==1:chosen=ids[ranks.index(min(ranks))]
            else:policy="quarantine"
        group=str(len(log)+1)
        log.append(dict(group=group,key=list(key),rows=ids,equal=equal,policy=policy,survivor=chosen))
        for i in ids:
            s=states[i];s.update(group=group,survivor=chosen)
            if policy=="flag":s["review"].append(code)
            elif chosen!=i:reject(i,"superseded" if revision is not None else code)
            event(i,"@key",code,s["key"],chosen,"survivor" if chosen==i else policy)
    kept=[];excluded=[]
    for row in rows:
        i=row["_row"];s=states[i]
        for test in ("reasons","review"):s[test]=";".join(s[test])
        if s["disposition"]=="kept":kept.append(staged[i])
        else:excluded.append(row)
    return kept,excluded,changes,cells,list(states.values()),log

def prepare(cfg,root,out):
    rows,trace=combine(root,cfg);dump(out/"source.json",trace);save(out/"snapshot.csv",rows)
    identity=list(cfg.get("key",[]))
    if cfg.get("revision",{}).get("id"):identity.append(cfg["revision"]["id"])
    require_key_types(trace,identity)
    if cfg.get("check"):
        extra=reconcile(root,cfg["check"],rows,source=trace);dump(out/"reconcile.json",extra)
        need(extra["match"] or cfg["check"].get("differences_allowed"),"table mismatch: inspect reconcile.json")
    cfg=resolve(cfg,root);dump(out/"rules.json",cfg)
    if "C" in cfg.get("review11",{}).get("features",""):require_key_types(trace,cfg["key"])
    kept,removed,changes,cells,states,log=clean(rows,cfg,null_map(trace),_mapped_rows(trace,"absent_rows"))
    save(out/"clean.csv",kept,list(rows[0]));save(out/"excluded.csv",removed,list(rows[0]))
    save(out/"changes.csv",changes,["row","field","reason","before","after","action"])
    save(out/"cells.csv",cells);save(out/"decisions.csv",states)
    from audit import summarize
    counts=summarize(rows,kept,removed,states,cells,log,out)
    from versions10 import publish_history
    publish_history(out,cfg,rows,states,cells,counts)
    if "review11" in cfg:
        import review11
        review11.artifacts(out,cfg,counts)
    dump(out/"quality.json",counts)
    with (out/"clean.csv").open(encoding="utf8",newline="") as f:need(list(csv.DictReader(f))==kept,"output roundtrip failed")
    return kept,counts
