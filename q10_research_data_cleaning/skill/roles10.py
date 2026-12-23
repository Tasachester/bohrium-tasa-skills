"""Apply an explicit statistical role to each measure sharing an affine unit dictionary."""
from handoff import read,dump,need
from publish import load
from decimal import Decimal as D
import copy

def expand(cfg):
    m=cfg["metric"]
    roles=m["roles"]
    fields=m["value"] if isinstance(m["value"],list) else [m["value"]]
    need(isinstance(roles,dict) and roles and set(roles)==set(fields),"roles must cover all measurement fields")
    for k,spec in roles.items():
        need(isinstance(spec,dict) and set(spec)<={"kind","basis","min","max"}
             and spec.get("kind") in ("level","difference","spread")
             and isinstance(spec.get("basis"),str) and spec["basis"].strip(),"unsupported role or missing basis: "+k)
        if spec["kind"]=="spread":
            need(D(str(spec.get("min",0))).is_finite() and D(str(spec.get("min",0)))>=0,"spread cannot be negative")
    for key,entry in m["by_name"].items():
        cols=entry.setdefault("columns",{})
        for k,spec in roles.items():
            overrides=cols.setdefault(k,{})
            role=spec["kind"]
            if role!="level":
                need(not {"unit_offsets","offset","min","max"}&set(overrides),
                     "put difference/spread bounds in roles, not columns")
                overrides.update(unit_offsets={},offset="0")
            for limit in ("min","max"):
                if limit in spec:
                    need(limit not in overrides,"conflicting role boundaries")
                    overrides[limit]=spec[limit]
            if role=="spread":overrides.setdefault("min","0")
            prior=overrides.get("basis",entry.get("basis",cfg.get("rules",{}).get(k,{}).get("basis",cfg.get("basis",""))))
            overrides["basis"]=str(prior)+" | "+spec["basis"]+" ["+role+"]"
    return cfg

def scope(rule,spec):
    # Level bounds (e.g. physical temperatures) do not transfer to differences.
    if spec["kind"]!="level":
        for limit in ("min","max"):
            if limit not in spec and not (limit=="min" and spec["kind"]=="spread"):
                rule.pop(limit,None)
    return rule

def produce(out,cfg,root,verify=False):
    roles=({k:dict(kind=v,basis=cfg["rules"][k]["basis"]) for k,v in cfg["column_roles"].items()}
           if "column_roles" in cfg else cfg["metric"]["roles"])
    data=[]
    for cell in load(out/"cells.csv"):
        k=cell["field"]
        if k not in roles:continue
        spec=roles[k]
        if cell["converted"]:
            x=D(cell["parsed"])
            f=D(cell["factor"])
            if spec["kind"]!="level":need(D(cell["offset"])==0,"shifted interval or spread")
            need(x*f+D(cell["offset"])==D(cell["converted"]),"role arithmetic drift")
            if spec["kind"]=="spread" and cell["category"]=="valid":
                need(D(cell["converted"])>=0,"negative spread")
        item={k:cell[k] for k in ("row","field","metric","before","unit","target_unit","factor","offset","converted","category","reason")}
        data.append(dict(**item,role=spec["kind"],basis=spec["basis"]))
    p=out/"roles.json"
    if verify:need(p.name in read(out/"hashes.json") and read(p)==data,"statistical role evidence mismatch")
    else:dump(p,data)

def wide(cfg):
    """The column itself names the measure. No synthetic metric column required."""
    need(not cfg.get("metric"),"use metric.roles for long tables")
    roles=cfg["column_roles"]
    need(isinstance(roles,dict) and roles,"declare wide column roles")
    for name,role in roles.items():
        r=cfg.get("rules",{}).get(name,{})
        need(r.get("type")=="number" and role in ("level","spread","difference")
             and isinstance(r.get("basis"),str) and r["basis"].strip(),"wide role requires a numeric field and basis")
        if role!="level":
            need(D(str(r.get("offset","0")))==0 and all(D(str(x))==0 for x in r.get("unit_offsets",{}).values()),
                 "wide difference or spread must not specify an offset")
        if role=="spread":
            r.setdefault("min","0")
            need(D(str(r["min"]))>=0,"negative minimum for spread")
    return cfg
