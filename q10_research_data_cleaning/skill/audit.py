"""Reconcile cell, record, group and metric denominators without pooling table means."""
from collections import Counter,defaultdict
from decimal import Decimal
from records import profile,save
from handoff import need

def rate(x,n):return x/n if n else None

def subtotal(cells,active):
    retained=[c for c in cells if c["row"] in active]
    blanks=sum(not x["before"].strip() for x in cells)
    missing=sum(x["category"]=="missing" for x in cells)
    nulls=sum(not c["after"].strip() for c in retained)
    valid=[x for x in retained if x["category"]=="valid"]
    return dict(input=len(cells),output=len(retained),input_blank=blanks,input_missing_codes=missing-blanks,
                input_missing=missing,input_missing_rate=rate(missing,len(cells)),
                input_source_null=sum(c["reason"]=="source_null" for c in cells),
                censored=sum(c["category"]=="censored" for c in cells),
                invalid=sum(c["category"]=="invalid" for c in cells),
                range_violations=sum(c["category"]=="outlier" for c in cells),
                input_true_zero=sum(c["parsed"]!="" and Decimal(c["parsed"])==0 and c["category"]!="missing" for c in cells),
                output_blank=nulls,output_blank_rate=rate(nulls,len(retained)),
                output_valid=len(valid),output_review=sum(x["action"]=="flag" for x in retained),
                output_valid_zero=sum(x["kind"]=="number" and Decimal(x["after"])==0 for x in valid),
                unit_conversions=sum(x["converted"]!="" and x["unit_column"]!="" and
                    (x["unit"]!=x["target_unit"] or Decimal(x["factor"])!=1 or Decimal(x["offset"])!=0) for x in cells),
                affected_rows=sum(x["reason"]!="ok" for x in cells),
                kept_affected_rows=sum(x["reason"]!="ok" for x in retained),
                changed_cells=sum(x["before"]!=x["after"] for x in cells),
                kept_changed_cells=sum(x["before"]!=x["after"] for x in retained))

def summarize(rows,kept,removed,states,cells,groups,out):
    active={r["_row"] for r in kept};cols=[k for k in rows[0] if k!="_row"]
    before=profile(rows,cols);after=profile(kept,cols)
    for profile_ in (before,after):
        for x in profile_.values():x["blank_rate"]=rate(x["blank"],x["n"])
    byfield=defaultdict(list);bymetric=defaultdict(list)
    for c in cells:
        byfield[c["field"]].append(c)
        if c["kind"]=="number":bymetric[(c["metric"],c["field"],c["target_unit"])].append(c)
    fields={};issues={};changed={};ledger=[]
    for k in cols:
        cells_=byfield[k];a=subtotal(cells_,active)
        need(before[k]["blank"]==a["input_blank"] and after[k]["blank"]==a["output_blank"],"blank reconciliation "+k)
        ledger.append(dict(field=k,**a))
        issues[k]=dict(Counter(x["reason"] for x in cells_ if x["category"]!="valid"))
        fields[k]=dict(**a,reasons=dict(Counter(x["reason"] for x in cells_ if x["reason"]!="ok")),
                       actions=dict(Counter(x["action"] for x in cells_ if x["reason"]!="ok")))
        changed[k]=a["changed_cells"]
    if out is not None:save(out/"field_audit.csv",ledger)
    metrics=[dict(metric=m,field=k,target_unit=u,**subtotal(cells_,active)) for (m,k,u),cells_ in sorted(bymetric.items())]
    if out is not None:save(out/"metric_audit.csv",metrics,["metric","field","target_unit"]+list(ledger[0])[1:])
    unresolved=[s for s in states if s["review"] and s["row"] in active]
    exclusions=Counter(reason for s in states if s["disposition"]=="excluded" for reason in s["reasons"].split(";") if reason)
    missing_cols=[k for k,a in fields.items() if a["input_missing"]==len(rows)]
    alerts=[]
    if not kept:alerts.append("No retained records. Check all exclusions and dictionary alignment.")
    if missing_cols:alerts.append("All source values missing: "+", ".join(missing_cols))
    if unresolved:alerts.append("Review flagged retained rows before any downstream use.")
    if removed:alerts.append("Do not silently discard excluded rows; see decisions.csv and excluded.csv.")
    need(len(rows)==len(kept)+len(removed),"record partition")
    return dict(input=len(rows),output=len(kept),excluded=len(removed),duplicate_groups=sum(g["equal"] for g in groups),
                conflict_groups=sum(not g["equal"] for g in groups),duplicates=groups,field_audit=fields,metric_audit=metrics,
                exclusion_reasons=dict(exclusions),issues_by_field=issues,changed_by_field=changed,before=before,after=after,
                disposition=dict(kept=[r["_row"] for r in kept],excluded=[r["_row"] for r in removed]),
                unresolved=unresolved,unresolved_keys=[g for g in groups if g["policy"]=="flag"],
                all_missing_columns=missing_cols,alerts=alerts,
                accounting="Physical records before QC; key groups among QC-eligible records only. Cell counts include excluded records unless output/kept. Blank is not zero. Reasons may overlap.")

def markdown(q,cfg):
    def safe(x):return str(x).replace("|","\\|").replace("\n"," ")
    def ratio(x,n):return f"{x}/{n} ({x/n:.2%})" if n else "n/a (0 denominator)"
    lines=["# "+cfg["title"],"",cfg["purpose"],"",cfg["basis"],"",
           f"Input {q['input']} = retained {q['output']} + excluded {q['excluded']}.",
           f"Equivalent key groups: {q['duplicate_groups']}; conflicting groups: {q['conflict_groups']}; retained rows under review: {len(q['unresolved'])}.",
           q["accounting"],"","## Per-field QC",
           "|Field|Blank + code|Input missing|Censored|Invalid|Range|Unit conversions|Kept changed|Output blank|",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k,a in q["field_audit"].items():
        lines.append(f"|{safe(k)}|{a['input_blank']} + {a['input_missing_codes']}|{ratio(a['input_missing'],a['input'])}|{a['censored']}|{a['invalid']}|{a['range_violations']}|{a['unit_conversions']}|{a['kept_changed_cells']}|{ratio(a['output_blank'],a['output'])}|")
    lines+=["","## Metric-specific checks","|Metric|Value field|Target unit|Kept / input|Valid kept|Valid zeros|Blank kept|",
            "|---|---|---|---:|---:|---:|---:|"]
    for a in q["metric_audit"]:
        lines.append(f"|{safe(a['metric'])}|{safe(a['field'])}|{safe(a['target_unit'])}|{a['output']}/{a['input']}|{a['output_valid']}|{a['output_valid_zero']}|{a['output_blank']}|")
    lines+=["","Valid excludes outliers, flagged invalid cells and censored/missing values. Unit checks include parsed conversions before QC and duplicate resolution. Unknown metrics are quarantined, not assigned a scale.","",
            "## Reconciliation","Each _row in snapshot.csv has a decision in decisions.csv. Its raw values and rule tokens are in cells.csv. Match group IDs against quality.json. Derived from transcribed aggregates; no imputation or population inference.",
            "","## Exceptions, review and limits"]+["- "+s for s in q["alerts"]+list(cfg.get("limits",[]))]
    for code,n in q["exclusion_reasons"].items():lines.append(f"- {code} affects {n} excluded rows (counts can overlap).")
    h=q["history"]
    if h["repeated_keys"]:
        lines+=["","## Version decisions",
                f"{h['repeated_keys']} repeated keys. Compared {h['compared_keys']} keys across {h['superseded_rows']} superseded rows.",
                f"{h['affected_keys']} keys changed on at least one tracked field. {h['unresolved_keys']} groups have no unique winner.",
                f"{h['selected_excluded']} selected rows were quarantined. Older versions never fill unavailable results.",
                "Use lineage.csv to match the selected record and impact.json for the field comparisons."]
    for name,v in q["field_audit"].items():
        if v["input_source_null"]:lines.append(f"- {safe(name)} has {v['input_source_null']} explicit source nulls, included in the blank column. See source.json for positions.")
    report="\n".join(lines)+"\n"
    if "review11" in q:
        import review11
        report+=review11.section(q)
    return report
