"""Read attributed records without automatic NA, ID coercion or duplicate removal."""
import csv,io,sqlite3,collections,datetime,json,unicodedata,decimal,math,re
from pathlib import Path
from decimal import Decimal as D
from handoff import sha,read,inside,need,dbopen,schema,qi,pointer,dump
decimal.getcontext().prec=60
class DatabaseReadError(RuntimeError):
    """A declared SQLite mirror could not be read at the source boundary."""
    def __init__(self,file,operation,reason):
        self.file=file
        self.operation=operation
        self.reason=str(reason)
        super().__init__(f"database {operation} failed for {file}: {self.reason}")

def string(x):
    if x is None:return ""
    if isinstance(x,bytes):raise ValueError("binary field: specify projection")
    return str(x)
def table(root,opt):
    path=inside(root,opt["file"]);kind=opt.get("format",path.suffix.lower()[1:])
    trace=dict(file=opt["file"],sha256=sha(path),format=kind)
    if kind in ("db","sqlite","sqlite3"):
        c=dbopen(path)
        try:
            trace["schema"]=schema(c)
            sql=opt.get("sql")
            if not sql:
                t=opt["table"];need(t in trace["schema"],"no such table "+t);sql="SELECT * FROM "+qi(t)
            need(re.match(r"(?i)^\s*(SELECT|WITH)\b",sql),"read only select required")
            cur=c.execute(sql,opt.get("params",[]));trace.update(sql=sql,parameters=opt.get("params",[]))
            names=[x[0] for x in cur.description];rows=[(i,row) for i,row in enumerate(cur,1)]
            kinds={type(None):"null",int:"integer",str:"text",float:"real",bytes:"blob"}
            trace["observed_storage"]={k:dict(collections.Counter(kinds[type(row[j])] for _,row in rows))
                                       for j,k in enumerate(names)}
        finally:c.close()
    elif kind=="xls":
        import xlrd
        book=xlrd.open_workbook(str(path),on_demand=True)
        try:
            need("sheet" in opt or book.nsheets==1,"choose sheet")
            sheet=book.sheet_by_name(opt.get("sheet",book.sheet_names()[0]))
            header=opt.get("header",1)
            need(1<=header<=sheet.nrows,"invalid header row")
            trace["sheet"]=sheet.name
            names=sheet.row_values(header-1)
            def value(r,j):
                cell=sheet.cell(r,j)
                need(cell.ctype!=xlrd.XL_CELL_ERROR,f"Excel error at row {r+1} column {j+1}")
                if cell.ctype in (xlrd.XL_CELL_BLANK,xlrd.XL_CELL_EMPTY):return None
                if cell.ctype==xlrd.XL_CELL_DATE:return xlrd.xldate_as_datetime(cell.value,book.datemode).isoformat()
                return cell.value
            rows=[(i+1,[value(i,j) for j in range(sheet.ncols)]) for i in range(header,sheet.nrows)]
        finally:book.release_resources()
    elif kind in ("xlsx","xlsm"):
        import openpyxl
        wb=openpyxl.load_workbook(path,data_only=True,read_only=True)
        need("sheet" in opt or len(wb.sheetnames)==1,"choose sheet")
        ws=wb[opt.get("sheet",wb.sheetnames[0])];trace["sheet"]=ws.title
        seq=ws.iter_rows(min_row=opt.get("header",1),values_only=True)
        names=next(seq);rows=list(enumerate(seq,opt.get("header",1)+1));wb.close()
    elif kind in ("json","jsonl"):
        def pairs(items):
            need(len(dict(items))==len(items),"duplicate field in source JSON")
            return dict(items)
        def raw(s):return json.loads(s,parse_float=str,parse_int=str,object_pairs_hook=pairs)
        text=path.read_text(encoding="utf-8-sig")
        obj=pointer(raw(text),opt.get("pointer","")) if kind=="json" else [raw(s) for s in text.splitlines() if s.strip()]
        need(isinstance(obj,list) and obj and all(isinstance(r,dict) for r in obj),"select record list")
        names=list(dict.fromkeys(k for r in obj for k in r))
        rows=[(i,[r.get(k) for k in names]) for i,r in enumerate(obj,1)]
    else:
        enc=opt.get("encoding","utf-8-sig");sep=opt.get("delimiter","\t" if kind=="tsv" else ",")
        trace.update(encoding=enc,delimiter=sep)
        with path.open(encoding=enc,errors="strict",newline="") as f:
            r=csv.reader(f,delimiter=sep,strict=True)
            for _ in range(opt.get("header",1)-1):next(r)
            names=opt["names"] if "names" in opt else next(r,[])
            rows=[(r.line_num,row) for row in r]
            if opt.get("skip_blank_lines"):
                trace["skipped_empty_lines"]=[i for i,row in rows if not row]
                rows=[(i,row) for i,row in rows if row]
    names=[string(k) for k in names];ren=opt.get("rename",{})
    need(set(ren)<=set(names),"unknown rename source")
    cols=[ren.get(k,k) for k in names]
    need(cols and len(set(cols))==len(cols) and all(k.strip() for k in cols) and "_row" not in cols,"duplicate, blank or reserved column")
    trace.update(mapping=dict(zip(names,cols)),n=len(rows))
    # Conversion of SQL NULL to an empty exported CSV cell should remain detectable.
    if kind in ("db","sqlite","sqlite3","xls","xlsx","xlsm","json","jsonl"):
        trace["null_rows"]={k:[str(i) for i,r in rows if r[j] is None] for j,k in enumerate(cols)}
    data=[]
    for i,row in rows:
        need(len(row)==len(cols),f"ragged or blank row at {i}")
        data.append(dict(zip(cols,map(string,row)),_row=str(i)))
    need(data or (kind in ("db","sqlite","sqlite3") and opt.get("expected_rows")==0),"empty input")
    return data,trace
def save(path,rows,cols=None):
    with Path(path).open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols or list(rows[0]));w.writeheader();w.writerows(rows)
def decimal(x):
    v=D(str(x));need(v.is_finite(),"not finite");return v
def reconcile(root,opt,rows):
    kind=opt.get("format",Path(opt["file"]).suffix.lower()[1:])
    try:
        b,t=table(root,opt)
    except (sqlite3.Error,OSError,ValueError) as exc:
        if kind in ("db","sqlite","sqlite3"):
            raise DatabaseReadError(opt["file"],"reconcile",exc) from exc
        raise
    fields=opt["compare"]
    need(isinstance(fields,list) and fields and len(set(fields))==len(fields)
         and set(fields)<=set(b[0])&set(rows[0]) and "_row" not in fields,"declare distinct common columns")
    need(isinstance(opt.get("numeric",[]),list) and set(opt.get("numeric",[]))<=set(fields),"numeric comparison fields must be selected")
    def pack(r):return tuple(decimal(r[k]) if k in opt.get("numeric",[]) and r[k]!="" else r[k] for k in fields)
    x,y=[collections.Counter(map(pack,s)) for s in (rows,b)]
    def surplus(records,excess):
        # Equal observations need not have unique source IDs. These rows are representatives,
        # not claims about which member of an identical block is "the" extra one.
        found=[]
        for r in records:
            key=pack(r)
            if excess[key]:
                excess[key]-=1
                found.append(dict(row=r["_row"],values={f:r[f] for f in fields}))
        return found
    return dict(database_or_table=t,columns=fields,only_source=sum((x-y).values()),only_check=sum((y-x).values()),
                source_surplus=surplus(rows,x-y),check_surplus=surplus(b,y-x),match=x==y,
                comparison="equal after declared numeric conversion; null and empty compared as blank; multiplicity retained")
def profile(rows,keys):
    from collections import Counter
    out={}
    for k in keys:
        vals=Counter(r[k] for r in rows);n=len(rows)
        out[k]=dict(n=n,blank=sum(c for a,c in vals.items() if a.strip()==""),distinct=len(vals),common=vals.most_common(4))
    return out
def normalized(s,rule):
    if rule.get("nfkc"):s=unicodedata.normalize("NFKC",s)
    if rule.get("trim"):s=s.strip()
    if rule.get("casefold"):s=s.casefold()
    return rule.get("map",{}).get(s,s)
def cell(s,rule,row):
    if s.strip()=="":return "","blank"
    t=normalized(s,rule)
    missing=rule.get("missing",{})
    if t in missing:return "",missing[t] if isinstance(missing,dict) else "missing_code"
    if not t:return "","blank"
    kind=rule.get("type","text")
    if kind=="date":
        try:return datetime.datetime.strptime(t,rule["format"]).isoformat(),"ok"
        except ValueError:return t,"invalid_date"
    if kind=="text":return t,"unknown_category" if rule.get("allowed") and t not in rule["allowed"] else "ok"
    need(kind=="number","unknown type "+kind)
    if re.match(r"^\s*[<>≤≥]",t):return t,"censored"
    if rule.get("decimal_comma"):t=t.replace(",",".")
    if rule.get("strip_suffix") and t.endswith(rule["strip_suffix"]):t=t[:-len(rule["strip_suffix"])].strip()
    if rule.get("minus"):t=t.replace("−","-")
    if "_" in t:return t,"invalid_number"
    try:v=decimal(t)
    except (decimal_module.InvalidOperation,ValueError):return t,"invalid_number"
    if "unit_column" in rule:
        unit=row[rule["unit_column"]].strip()
        if unit not in rule["factors"]:return s,"unknown_unit"
        v*=decimal(rule["factors"][unit])
    if "scale" in rule:v*=decimal(rule["scale"])
    if "offset" in rule:v+=decimal(rule["offset"])
    if ("min" in rule and v<decimal(rule["min"])) or ("max" in rule and v>decimal(rule["max"])):return str(v),"range"
    return str(v),"ok"
import decimal as decimal_module
def clean(rows,cfg):
    rules=cfg.get("rules",{});metric=cfg.get("metric");cols=list(rows[0])
    need(set(rules)<=set(cols) and set(cfg.get("key",[]))<=set(cols),"missing dictionary or key column")
    key_fields=cfg.get("key",[])
    need(isinstance(key_fields,list) and len(set(key_fields))==len(key_fields) and "_row" not in key_fields and "_row" not in rules,
         "use actual field names; _row is reserved")
    for label in ["compare_fields","compare_numbers"]:
        if label not in cfg: continue
        arr=cfg[label]
        need(isinstance(arr,list) and (arr or label=="compare_numbers") and len(set(arr))==len(arr)
             and set(arr)<=set(cols[:-1]),"empty, unknown or repeated "+label)
    need(set(cfg.get("compare_numbers",[]))<=set(cfg.get("compare_fields",cols[:-1])),"compare_numbers must refer to included fields")
    for k,rule in rules.items():
        for name in ("allowed","missing"):
            if name in rule:
                expected=(dict,list) if name=="missing" else (list,)
                need(isinstance(rule[name],expected) and all(isinstance(v,str) for v in rule[name]),"invalid "+name+" for "+k)
        if "unit_column" in rule:
            need(rule["unit_column"] in cols[:-1] and rule["unit_column"]!=k and rule.get("target_unit")
                 and rule.get("factors") and rule.get("type")=="number","check unit declaration: "+k)
    changes=[];issues=[];cleaned=[];groups=collections.defaultdict(list);rejected=[];log=[]
    def event(r,k,code,before,after,action):
        changes.append(dict(row=r["_row"],field=k,reason=code,before=before,after=after,action=action))
    for row in rows:
        r=row.copy();local=dict(rules);bad=False
        if metric:
            name=normalized(row[metric["field"]],rules.get(metric["field"],{}))
            if name not in metric["by_name"]:
                event(r,metric["field"],"unknown_metric",name,name,"quarantine");bad=True
                issues.append((row["_row"],metric["field"],"unknown_metric"))
            else:local[metric["value"]]={**local.get(metric["value"],{}),**metric["by_name"][name]}
        units={};context=row.copy()
        for rule in local.values():
            if rule.get("unit_column"):
                uk=rule["unit_column"];context[uk]=normalized(row[uk],local.get(uk,{}))
        for k,rule in local.items():
            original=row[k];v,status=cell(original,rule,context)
            action="retain"
            if status!="ok":
                action=rule.get("actions",{}).get(status,"flag")
                if status in ("invalid_number","range","unknown_unit","censored","invalid_date","unknown_category") and status not in rule.get("actions",{}):
                    raise ValueError(f"{k} row {row['_row']}: specify an explicit action for {status}")
                need(action in ["flag","null","quarantine","retain"],"unsupported action")
                if action=="null":v=""
                if action=="quarantine":bad=True
                issues.append((row["_row"],k,status))
            if status in ("ok","range") and v!="" and rule.get("unit_column"):
                col=rule["unit_column"];need(col not in units or units[col]==rule["target_unit"],"ambiguous unit")
                units[col]=rule["target_unit"]
            if original!=v or status!="ok":event(row,k,status if status!="ok" else "normalized",original,v,action if status!="ok" else "convert")
            r[k]=v
        for col,target in units.items():
            for other,rule in local.items():
                if rule.get("unit_column")==col and r[other] and (row["_row"],other) in {(a,b) for a,b,reason in issues[-len(local):] if reason!="range"}:
                    need(r[col]==target or bad,"unconverted value shares a converted unit. Null or quarantine explicitly")
            if r[col]!=target:event(r,col,"unit",r[col],target,"convert");r[col]=target
        keys=cfg.get("key",[])
        key=tuple(r[k] for k in keys)
        if keys and not all(k.strip() for k in key):
            event(row,",".join(keys),"missing_key",str(key),"","quarantine");bad=True
        if bad:rejected.append(row);continue
        cleaned.append(r)
        if keys:groups[key].append(r)
    removed=set()
    for key,grp in groups.items():
        if len(grp)<2:continue
        fields=cfg.get("compare_fields",[k for k in cols if k!="_row"])
        def val(r,k):
            if k in cfg.get("compare_numbers",[]):
                try:return decimal(r[k])
                except (ValueError,decimal_module.InvalidOperation):pass
            return r[k]
        equal=len({tuple(val(r,k) for k in fields) for r in grp})==1
        policy=cfg.get("duplicates","flag") if equal else cfg.get("conflicts","quarantine")
        need(policy in ("flag","quarantine","first","last","retain"),"unknown duplicate policy")
        if policy=="retain":need(cfg.get("retain_reason","").strip(),"state why repeated records are distinct")
        log.append(dict(key=list(key),rows=[r["_row"] for r in grp],equal=equal,policy=policy))
        exclude=grp if policy=="quarantine" else grp[1:] if policy=="first" else grp[:-1] if policy=="last" else []
        for r in exclude:
            removed.add(r["_row"]);event(r,",".join(keys),"duplicate" if equal else "key_conflict",str(key),"",policy)
    kept=[r for r in cleaned if r["_row"] not in removed]
    rejected+=[row for row in rows if row["_row"] in removed]
    need(len(rows)==len(kept)+len(rejected),"count reconciliation")
    summary=dict(input=len(rows),output=len(kept),excluded=len(rejected),duplicates=log,
        issues_by_field={k:dict(collections.Counter(s for _,field,s in issues if field==k)) for k in rules.keys()|{key for _,key,_ in issues}},
        changed_by_field=dict(collections.Counter(a["field"] for a in changes if a["before"]!=a["after"] and a["reason"] not in ("missing_key","duplicate","key_conflict"))),
        before=profile(rows,cols[0:-1]),after=profile(kept,cols[0:-1]))
    active={r["_row"] for r in kept}
    summary["disposition"]={"kept":sorted(active),"excluded":[r["_row"] for r in rejected]}
    summary["unresolved"]=[a for a in changes if a["row"] in active and a["after"] and
        (a["action"]=="flag" or a["reason"] in ("invalid_number","unknown_unit","invalid_date","censored"))]
    summary["unresolved_keys"]=[g for g in log if g["policy"]=="flag"]
    # Matching measurements without a declared unique key are not proof of duplication.
    signatures=collections.defaultdict(list)
    for r in kept:
        signatures[tuple(r[k] for k in cols if k!="_row")].append(r["_row"])
    summary["repeated_content"]=[v for v in signatures.values() if len(v)>1]
    summary["key_policy"]="specified: "+str(key_fields) if key_fields else "No declared key; repeated contents retained."
    summary["field_audit"]={}
    for k in cols[:-1]:
        records=[c for c in changes if c["field"]==k and c["reason"] not in ("missing_key","duplicate","key_conflict")]
        targets={c["row"] for c in records}
        summary["field_audit"][k]=dict(affected_rows=len(targets),kept_affected_rows=len(targets&active),
            reasons=dict(collections.Counter(c["reason"] for c in records)),
            actions=dict(collections.Counter(c["action"] for c in records)),
            input_blank=summary["before"][k]["blank"],output_blank=summary["after"][k]["blank"])
    for info in (summary["before"],summary["after"]):
        for col,stats in info.items():stats["blank_rate"]=stats["blank"]/stats["n"] if stats["n"] else None
    return kept,rejected,changes,summary
def prepare(cfg,root,out):
    rows,trace=table(root,cfg["source"]);dump(out/"source.json",trace);save(out/"snapshot.csv",rows)
    if cfg.get("check"):
        try:
            extra=reconcile(root,cfg["check"],rows);dump(out/"reconcile.json",extra)
            need(extra["match"] or (cfg["check"].get("differences_allowed") is True and cfg["check"].get("difference_reason","").strip()),"table mismatch: inspect reconcile.json")
        except DatabaseReadError as exc:
            # The source rows remain auditable. Continue only for the declared
            # mirror check, and make the unavailable cross-check explicit.
            dump(out/"check-failure.json",dict(status="unavailable",file=exc.file,
                 format=cfg["check"].get("format",Path(exc.file).suffix.lower()[1:]),
                 operation=exc.operation,reason=exc.reason))
    cleaned,excluded,changes,counts=clean(rows,cfg)
    save(out/"clean.csv",cleaned,list(rows[0]));save(out/"excluded.csv",excluded,list(rows[0]))
    save(out/"changes.csv",changes,["row","field","reason","before","after","action"])
    dump(out/"quality.json",counts)
    with (out/"clean.csv").open(encoding="utf8",newline="") as f:need(list(csv.DictReader(f))==cleaned,"output roundtrip failed")
    need(cleaned,"zero usable records after rules")
    return cleaned,counts
