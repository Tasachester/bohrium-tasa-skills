"""Optional structured reading of a chart brief. Preserve original recipes and source data."""
from handoff import need,read,dump,inside,sha
import copy,importlib,csv
ACTIVE=('I', 'II', 'III')
def inputs(root,cfg):
    specs=cfg.get("figure_specs",{})
    if root and (root/"case.json").is_file():
        case=read(inside(root,"case.json"))
        if "figure_specs" in case:
            need(not specs or specs==case["figure_specs"],"conflicting chart brief")
            specs=case["figure_specs"]
    return specs
def resolve(request,specs):
    cfg=copy.deepcopy(request)
    if not specs:return cfg
    need(isinstance(specs,dict) and set(specs)=={s["id"] for s in cfg["charts"]},"unmapped figure requirement")
    for c in cfg["charts"]:
        for k in ACTIVE:importlib.import_module("r7_"+k).prepare(c,specs[c["id"]],cfg)
    return cfg
def build(root,cfg,out):
    specs=inputs(root,cfg)
    if not specs:return cfg
    dump(out/"request.json",cfg)
    dump(out/"brief.json",specs)
    return resolve(cfg,specs)
def audit(out,cfg,report,root=None,verify=False):
    present=(out/"brief.json").exists()
    if verify and root:need(present==bool(inputs(root,cfg)),"missing or stale case brief")
    if not present:
        need("brief_audit" not in report,"brief removed")
        return
    request=read(out/"request.json");specs=read(out/"brief.json")
    if root:need(specs==inputs(root,request),"changed case brief")
    need(resolve(request,specs)==cfg,"effective recipe drift")
    with (out/"cohort.csv").open(encoding="utf-8-sig",newline="") as f:rows=list(csv.DictReader(f))
    files=["request.json","brief.json","hooks.py"]
    for k in ACTIVE:
        files.append("r7_"+k+".py")
        files+=importlib.import_module("r7_"+k).review(out,root,cfg,specs,rows,verify)
    listing={n:sha(inside(out,n)) for n in files}
    if verify:
        need(listing==report.get("brief_audit") and set(files)<=set(read(out/"hashes.json")),"brief audit index drift")
    else:report["brief_audit"]=listing
def evidence(out,key,data,verify):
    if not verify:dump(out/key,data)
    need(read(out/key)==data,"evidence drift "+key)
    return [key]
