"""Resolve declared numeric revision precedence independently of measurement QC."""
import json
import re
from decimal import Decimal
from handoff import need, read, dump
from records import save
from publish import load
import decisions as d

ACCOUNTING="All valid keys ranked before QC exclusions. Superseded rows never replace rejected winners. Cell counts include all rows unless labelled output/kept."

def choose(rows,cfg,states,cells):
    spec=cfg["revision"]
    need(isinstance(spec,dict) and set(spec)<={"id","rank","fields","basis","qc_map","unsigned","unique_rank"} and cfg.get("key"),
         "revision requires key, rank, fields and basis")
    for flag in ("unsigned","unique_rank"):
        need(type(spec.get(flag,False)) is bool,"expected boolean "+flag)
    need(isinstance(spec.get("basis"),str) and spec["basis"].strip(),"cite revision precedence")
    cols=set(rows[0])-{"_row"}
    for k in ("rank","fields"):
        v=spec.get(k)
        need(isinstance(v,list) and v and len(set(v))==len(v) and set(v)<=cols,
             "declare distinct source columns for revision."+k)
    need(not set(spec["rank"]) & (set(cfg["key"]) | set(spec["fields"])),"rank must be separate from key and measurements")
    need(not set(spec["fields"]) & set(cfg["key"]),"measurement cannot be part of identity")
    if cfg.get("metric"):
        need(cfg["metric"]["field"] in cfg["key"],"revision key must include metric field")
    ranks_by_cell={(c["row"],c["field"]):c for c in cells if c["field"] in spec["rank"]}
    need(all(c["kind"]=="number" or c["reason"]=="unknown_metric"
             for c in cells if c["field"] in spec["fields"]),"revision fields require number rules")
    if "id" in spec:
        need(spec["id"] in cols,"unknown record ID")
        d.unique(rows,lambda r:r[spec["id"]])
    def uid(r): return r["_row"]
    def key(r): return tuple(json.loads(states[uid(r)]["key"]))
    def rank(r):
        parts=[]
        for name in spec["rank"]:
            token=r[name]
            pattern=r"[0-9]+" if spec.get("unsigned") else r"[+-]?[0-9]+(?:\.[0-9]+)?"
            cell=ranks_by_cell[uid(r),name]
            need(cell["category"]=="valid" and re.fullmatch(pattern,token)
                 and re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?",cell["after"])
                 and Decimal(cell["after"])==Decimal(token),
                 f"expected numeric rank at row {uid(r)}, field {name}")
            parts.append(Decimal(token))
        return tuple(parts)
    valid=[r for r in rows if "missing_or_invalid_key" not in states[uid(r)]["reasons"]]
    ranks={uid(row):rank(row) for row in valid}
    if not valid:return {}
    if spec.get("unique_rank"):
        need(len({(key(r),ranks[uid(r)]) for r in valid})==len(valid),"duplicate rank for a source key")
    return d.select(valid,uid=uid,key=key,rank=lambda r:ranks[uid(r)])[1]

def comparison(c):
    """Use one definition of a comparable observation in grouping and impact."""
    state=c["category"]
    if state=="valid":
        value=Decimal(c["after"]) if c["kind"]=="number" else c["after"]
    elif state=="missing":
        state=c["reason"]
        value=None
    else:
        state=c["reason"]
        value=(c["before"],c["raw_unit"])
    return state,value,c["target_unit"]

def history(cfg,rows,states,cells,counts):
    spec=cfg.get("revision",{})
    labels={s["row"]:s for s in states}
    by_id={r["_row"]:r for r in rows}
    uid=spec.get("id","_row")
    numeric={c["field"] for c in cells if c["kind"]=="number"}
    fields=spec.get("fields") or [k for k in rows[0] if k in numeric]
    if not spec:
        fields=[k for k in fields if k not in cfg.get("key",[]) and k in cfg.get("compare_fields",rows[0])]
    lineages=[]
    events={}
    for r in rows:
        i=r["_row"]
        s=labels[i]
        missing="missing_or_invalid_key" in s["reasons"].split(";")
        winner=s["survivor"] or (i if not s["group"] and s["disposition"]=="kept" else "")
        status=("invalid_key" if missing else "unresolved" if not winner and s["group"] else
                "excluded" if not winner else "selected" if winner==i else "superseded")
        if winner:
            events[i]=dict(key=tuple(json.loads(s["key"])),winner=winner,status=status)
        lineages.append(dict(row=i,id=r[uid],key=s["key"],rank=json.dumps([r[f] for f in spec.get("rank",[])],ensure_ascii=False),
                             action=status,winner_row=winner,winner_id=by_id[winner][uid] if winner else "",
                             disposition=s["disposition"],reasons=s["reasons"],review=s["review"]))
    repeated={i for g in counts["duplicates"] if g["survivor"] for i in g["rows"]}
    alternatives=[]
    if repeated and fields:
        subset=[r for r in rows if r["_row"] in repeated]
        ev={r["_row"]:events[r["_row"]] for r in subset}
        lookup={(c["row"],c["field"]):c for c in cells if c["field"] in fields and c["row"] in repeated}
        for f in fields:
            def classify(r):
                return comparison(lookup[r["_row"],f])
            result=d.impact(subset,uid=lambda r:r["_row"],events=ev,classify=classify)
            for a in result["alternatives"]:
                i,j=a["previous"],a["winner"]
                old,new=lookup[i,f],lookup[j,f]
                a.update(field=f,previous_id=by_id[i][uid],winner_id=by_id[j][uid],
                         old_raw=[old["before"],old["raw_unit"]],new_raw=[new["before"],new["raw_unit"]],
                         winner_disposition=labels[j]["disposition"])
                valid_old,valid_new=old["category"]=="valid",new["category"]=="valid"
                if valid_old and valid_new:a["relation"]="changed" if a["changed"] else "same"
                elif valid_old:a["relation"]="lost"
                elif valid_new:a["relation"]="restored"
                else:a["relation"]="unusable"
                if a["changed"]:
                    a["difference"]="status" if a["reason_changed"] else "value_or_token"
                elif old["raw_unit"]!=new["raw_unit"]:
                    a["difference"]="unit_only" if old["category"]=="valid" else "unavailable_unit_change"
                elif old["before"]!=new["before"]:a["difference"]="representation"
                else:a["difference"]="identical_reading"
                alternatives.append(a)
    summary=dict(repeated_keys=len(counts["duplicates"]),
                 unresolved_keys=sum(not g["survivor"] for g in counts["duplicates"]),
                 compared_keys=len({a["key"] for a in alternatives}),
                 affected_keys=len({a["key"] for a in alternatives if a["changed"]}),
                 superseded_rows=sum(x["action"]=="superseded" for x in lineages),
                 changed_rows=len({a["previous"] for a in alternatives if a["changed"]}),
                 selected_excluded=sum(x["action"]=="selected" and x["disposition"]=="excluded" for x in lineages))
    payload=dict(**summary,fields=fields,basis=spec.get("basis",cfg.get("basis","")),
                 alternatives=alternatives)
    return lineages,json.loads(json.dumps(payload,default=str,ensure_ascii=False)),summary

def transition_table(cfg,lines,cells,payload):
    """Selected-snapshot QC and old-to-selected transitions have different denominators."""
    spec=cfg["revision"]
    mapping=spec.get("qc_map")
    if mapping is not None:
        need(isinstance(mapping,dict) and "ok" in mapping and
             all(isinstance(v,str) and v.strip() and v==v.strip() and v.casefold()!="zero"
                 for v in mapping.values()),"invalid QC label map")
        need(all(v.casefold() not in ("ok",mapping["ok"].casefold())
                 for k,v in mapping.items() if k!="ok"),"invalid and valid QC labels overlap")
    index={r["row"]:r for r in lines}
    changes={(a["previous"],a["field"]):a["relation"] for a in payload["alternatives"]}
    reports={f:dict(transitions=dict.fromkeys(("same","changed","lost","restored","unusable"),0),
                    selected_qc={},review_ids=[]) for f in spec["fields"]}
    table=[]
    for cell in cells:
        f=cell["field"]
        if f not in reports:continue
        report=reports[f]
        row=index[cell["row"]]
        valid=cell["category"]=="valid"
        code="ok" if valid else cell["reason"]
        if mapping is not None:
            need(code in mapping,"missing revision.qc_map entry for "+code)
            code=mapping[code]
        need(code.strip().casefold()!="zero" and (valid or code.strip().casefold() not in ("ok","valid")),
             "reserved QC label in revision")
        metric=cell["metric"]
        if row["action"]=="superseded":
            relation=changes[row["row"],f]
            report["transitions"][relation]+=1
        elif row["action"]=="selected":
            relation="latest"
            counts=report["selected_qc"].setdefault(metric,dict.fromkeys(mapping.values(),0) if mapping else {})
            counts[code]=counts.get(code,0)+1
            counts["zero"]=counts.get("zero",0)+int(valid and cell["kind"]=="number" and Decimal(cell["after"])==0)
            if not valid or row["disposition"]!="kept" or row["review"]:
                report["review_ids"].append(row["id"])
        else:relation=row["action"]
        table.append(dict(row=row["row"],id=row["id"],field=f,metric=metric,
                          winner_id=row["winner_id"],relation=relation,qc=code,
                          value=cell["after"] if valid else "",target_unit=cell["target_unit"],
                          raw_value=cell["before"],raw_unit=cell["raw_unit"],disposition=row["disposition"]))
    for report in reports.values():
        need(sum(report["transitions"].values())==payload["superseded_rows"],"historical denominator")
        report["review_text"]="、".join(report["review_ids"]) or "无"
    payload["by_field"]=reports
    return table

def publish_history(out,cfg,rows,states,cells,counts,verify=False):
    lines,payload,summary=history(cfg,rows,states,cells,counts)
    ledger=out/"lineage.csv"
    detail=out/"impact.json"
    if cfg.get("revision"):
        transitions=transition_table(cfg,lines,cells,payload)
        path=out/"version_cells.csv"
        if not verify:save(path,transitions)
        need(load(path)==transitions,"version cell readback mismatch")
    if not verify:
        counts["history"]=summary
        if cfg.get("revision"):
            counts["accounting"]=ACCOUNTING
        save(ledger,lines)
        dump(detail,payload)
    actual=load(ledger)
    if cfg.get("revision"):
        # Selection is separate from the later QC decision. A rejected winner stays selected.
        by_row={s["row"]:s for s in states}
        events=choose(rows,cfg,by_row,cells)
        for r in rows:
            events.setdefault(r["_row"],dict(status="invalid_key",winner=None))
        d.reconcile([{"row":r["_row"]} for r in rows],actual,uid=lambda v:v["row"],
                    decision=lambda v:v["action"],allowed={"selected","superseded","invalid_key"},
                    events=events,winner=lambda v:v["winner_row"] or None)
    need(actual==lines and read(detail)==payload and counts["history"]==summary,
         "revision choices, audit or impact changed")
