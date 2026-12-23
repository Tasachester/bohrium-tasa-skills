"""Join cell decisions to their row disposition. No aggregation of published estimates."""
import csv
from collections import Counter, defaultdict
from decimal import Decimal
from handoff import need,read,dump
from records import save
from publish import load

def produce(path,verify=False):
    decisions={r["row"]:r for r in load(path/"decisions.csv")}
    tally=Counter();breakdown=defaultdict(Counter)
    ledger=[]
    for cell in load(path/"cells.csv"):
        if cell["kind"]!="number":continue
        row=decisions[cell["row"]]
        if row["disposition"]=="excluded":status="excluded"
        elif row["review"] or cell["action"]=="flag":status="review"
        elif cell["after"]=="":status="unavailable"
        elif cell["category"]!="valid":status="review"
        else:status="eligible"
        value=cell["after"] if status=="eligible" else ""
        if status=="eligible":need(Decimal(value).is_finite(),"non-finite eligible value")
        item=dict(row=cell["row"],metric=cell["metric"],field=cell["field"],key=row["key"],
                  source_token=cell["before"],source_unit=cell["raw_unit"],status=status,
                  value=value,unit=cell["target_unit"] if value else "",
                  cell_reason=cell["reason"],cell_action=cell["action"],
                  row_reason=row["reasons"],review=row["review"],selected_row=row["survivor"],
                  basis=cell["basis"])
        ledger.append(item)
        tally[status]+=1
        counts=breakdown[cell["metric"],cell["field"],cell["target_unit"]]
        counts[status]+=1
        if value and Decimal(value)==0:counts["eligible_zero"]+=1
        if status=="eligible":
            counts["unchanged" if value==cell["before"] and cell["raw_unit"]==cell["target_unit"] else "transformed"]+=1
    fields="row metric field key source_token source_unit status value unit cell_reason cell_action row_reason review selected_row basis".split()
    classes="eligible review unavailable excluded".split()
    obj=dict(numeric_cells=len(ledger),**{k:tally[k] for k in classes},by_metric=[])
    for (m,k,u),counts in sorted(breakdown.items()):
        need(counts["unchanged"]+counts["transformed"]==counts["eligible"],"value movement mismatch")
        obj["by_metric"].append(dict(metric=m,field=k,unit=u,
           **{a:counts[a] for a in classes+["eligible_zero","unchanged","transformed"]}))
    need(sum(tally.values())==len(ledger),"numeric-cell denominator")
    csvpath=path/"eligibility.csv"
    if not verify:
        save(csvpath,ledger,fields)
        dump(path/"eligibility.json",obj)
    with csvpath.open(encoding="utf8",newline="") as f:
        need(next(csv.reader(f))==fields,"eligibility columns")
    need(read(path/"eligibility.json")==obj and load(csvpath)==ledger,"eligibility differs from ledgers")
    return obj
