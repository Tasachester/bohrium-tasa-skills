"""Project case-specific CSV headers/status codes without editing originals or guessing a schema."""
from pathlib import Path
from handoff import inside,need
from records import save
import csv
def load(path):
    with Path(path).open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))

def project(out,specs,verify=False):
    if not specs:return []
    tables={k:load(out/(k+".csv")) for k in ("snapshot","clean","excluded","decisions","cells","changes","metric_audit","field_audit","eligibility")}
    tables["lineage"]=load(out/"lineage.csv")
    if (out/"version_cells.csv").is_file():
        tables["version_cells"]=load(out/"version_cells.csv")
        tables["selected_cells"]=[r for r in tables["version_cells"] if r["relation"]=="latest"]
    raw={s["_row"]:s for s in tables["snapshot"]};dec={s["row"]:s for s in tables["decisions"]}
    lineage={s["row"]:s for s in tables["lineage"]}
    bycell={(s["row"],s["field"]):s for s in tables["cells"]};items=[]
    balances={}
    if (out/"balances.json").is_file():
        from handoff import read
        balances=read(out/"balances.json")["rows"]
    for name,spec in specs.items():
        path=inside(out,name,False)
        need(path.parent==out.resolve() and path.suffix==".csv" and path.name==name and path.is_file()==verify,"unique CSV artifact name")
        table=spec["from"];selected=tables[table];fields=spec["columns"]
        need(fields and isinstance(fields,dict),"ordered column bindings required")
        fields={key:{"get":v} if isinstance(v,str) else v for key,v in fields.items()}
        def get(s,expr):
            if expr in s:return s[expr]
            i=s.get("_row",s.get("row"))
            if expr.startswith("balance:"):
                need(i in balances and expr[8:] in balances[i],"unknown balance or missing balance_report")
                return balances[i][expr[8:]]
            if expr.startswith("raw:"):return raw[i][expr[4:]]
            if expr.startswith("decision:"):return dec[i][expr[9:]]
            if expr.startswith("lineage:"):return lineage[i][expr[8:]]
            if expr.startswith("cell:"):
                _,k,attr=expr.split(":",2)
                return bycell[i,k][attr]
            raise ValueError("unbound contract column "+expr)
        result=[]
        for row in selected:
            outrow={}
            for k,d in fields.items():
                value=get(row,d["get"])
                if "map" in d:
                    need(value in d["map"],f"unmapped status {value} for {k}")
                    value=d["map"][value]
                need(isinstance(value,str),"projection must keep textual precision")
                outrow[k]=value
            result.append(outrow)
        if verify:
            with path.open(encoding="utf8",newline="") as stream:
                need(next(csv.reader(stream))==list(fields),"projection column drift")
        else:save(path,result,list(fields))
        need(load(path)==result,"projection changed during write")
        items.append(dict(path=name,rows=len(result),columns=list(fields),source=table))
    return items
