#!/usr/bin/env python3
"""export_artwork.py REQUIREMENTS.json PLOT.py OUTPUT_DIR [--case CASE.json] [--verify-only]"""
from pathlib import Path
import argparse, sys, os, json, warnings, tempfile, math, platform, time, hashlib
from rules import Rules,read

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def clean(d):
    if isinstance(d,dict):return {str(k):clean(v) for k,v in d.items()}
    if isinstance(d,(list,tuple)):return [clean(v) for v in d]
    if hasattr(d,"item"):return clean(d.item())
    if isinstance(d,float):return round(d,7) if math.isfinite(d) else None
    return d
def write(path,d):
    tmp=path.with_suffix(".part")
    tmp.write_text(json.dumps(clean(d),ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
    os.replace(tmp,path)

def conform(data,info,preflight):
    """Only infer fields with unambiguous semantics. Agent must inspect the case contract."""
    contract=info.get("output_contract",{})
    if not contract:return data,[]
    defs={};needed=[]
    if isinstance(contract,list):needed=contract
    elif isinstance(contract,dict):
        defs=contract.get("properties",{})
        needed=contract.get("required",contract.get("required_fields",contract.get("fields",[])))
        if not defs and not needed:needed=[k for k in contract if k not in ("type","title","description","$schema")]
    if not isinstance(needed,(list,dict)):return data,["read input output_contract"]
    fields=[p if isinstance(p,str) else p.get("name",p.get("field")) for p in needed if isinstance(p,(str,dict))]
    aliases={k:data["file_name"] for k in ("artifact","artifact_path","artwork_file","artwork_path","export_file","output_file","output_path","figure_file","figure_path")}
    aliases.update(preflight_path="preflight.json",preflight_file="preflight.json",report_path="preflight.json",
        format=preflight["format"],checks=preflight["checks"],measurements=preflight["measurements"],
        failed_checks=preflight["failed_checks"],sha256=preflight["measurements"].get("sha256"),
        preflight_report=preflight)
    unresolved=[]
    for name in fields:
        if not name:continue
        if name not in data and name in aliases:data[name]=aliases[name]
        spec=defs.get(name,{}) if isinstance(defs,dict) else {}
        if isinstance(spec,dict):
            if spec.get("type")=="object" and name=="preflight":data[name]=preflight
            if spec.get("type")=="string" and name=="preflight_report":data[name]="preflight.json"
            if "enum" in spec and data.get(name) not in spec["enum"]:unresolved.append(name)
            t={"string":str,"array":list,"object":dict,"boolean":bool}.get(str(spec.get("type")))
            if t and not isinstance(data.get(name),t):unresolved.append(name)
        if data.get(name) is None:unresolved.append(name)
    if isinstance(contract,dict) and contract.get("additionalProperties") is False and defs:
        data={k:v for k,v in data.items() if k in defs or k=="case_id"}
    return data,sorted(set(unresolved))

def execute(config,plot,out,*,case=None,verify_only=False,review=None):
    import report
    t=time.monotonic()
    config,plot,out=map(lambda p:Path(p).resolve(),(config,plot,out))
    out.mkdir(parents=True,exist_ok=True)
    run=dict(errors=[],warnings=[],python=platform.python_version(),operation="verify" if verify_only else "export",
             labels=[],stroke_targets=[],inputs=[])
    m=dict(readable=False)
    checks={};r=None;raw={};info={};path=None;ref=None;rules_ok=False
    pre=out/"preflight.json";result=out/"result.json"
    if out in (config.parent,plot.parent) and (pre in (config,plot) or result in (config,plot)):raise ValueError("output collides with input")
    def issue(where,e):
        run["errors"].append(f"{where}: {type(e).__name__}: {e}")
    try:
        for p in (config,plot):run["inputs"].append(dict(file=p.name,sha256=sha(p)))
        raw=read(config)
        meta=next((p for p in ([Path(case)] if case else [config.parent/"case.json",Path("/input/case.json")]) if p.is_file()),None)
        if meta:info=read(meta)
        r=Rules(raw);path=out/r.name
        if path in (config,plot) or path.is_symlink():raise ValueError("unsafe output path")
        with tempfile.TemporaryDirectory(prefix="figure-") as tmp:
            work=Path(tmp)
            os.environ.setdefault("MPLCONFIGDIR",str(work/"mpl"))
            os.environ["MPLBACKEND"]="Agg"
            import art,inspect_file,visual
            from PIL import __version__ as pillow
            run.update(matplotlib=art.mpl.__version__,pillow=pillow,ghostscript=bool(art.gs()))
            with warnings.catch_warnings(record=True) as ww:
                warnings.simplefilter("always")
                fig=art.create(plot,r);rules_ok=True
                initial=len(ww)
                art.layout(fig,r,run)
                ref=art.preview(fig)
                run["source_fonts"]=sorted(set(a.get_fontproperties().get_name() for a in fig.findobj(art.Text) if a.get_visible() and a.get_text().strip()))
                if not verify_only:
                    temp=work/("export"+path.suffix)
                    art.write(fig,r,temp,work,run)
                    if not temp.is_file() or not temp.stat().st_size:raise RuntimeError("output absent")
                    from shutil import copyfile
                    with tempfile.NamedTemporaryFile(dir=out,delete=False) as dst:staged=Path(dst.name)
                    try:
                        copyfile(temp,staged);os.replace(staged,path)
                    finally:staged.unlink(missing_ok=True)
                msgs=list(dict.fromkeys(str(w.message) for w in ww))
                run["glyph_warnings"]=list(dict.fromkeys(str(w.message) for w in ww[initial:]
                    if "glyph" in str(w.message).lower() and "missing" in str(w.message).lower()))
                run["initial_warning_count"]=initial
                run["warnings"].extend(msgs[:35])
                import matplotlib.pyplot as plt
                plt.close(fig)
            im=inspect_file.inspect(path,work,m)
            m["readable"]=True
            visual.compare(im,ref,run,m,Path(review) if review else None)
            if sha(path)!=m["sha256"]:raise ValueError("file changed during preflight")
            for p,f in zip((config,plot),run["inputs"]):
                if sha(p)!=f["sha256"]:raise ValueError(f"source changed: {p.name}")
    except Exception as e:issue("export or inspection",e)
    if rules_ok:
        try:checks=report.evaluate(r,m,run)
        except Exception as e:issue("requirement comparison",e)
    if run["errors"]:checks["processing"]={"required":"no errors","measured":run["errors"],"pass":False}
    ok=bool(checks) and all(v["pass"] for v in checks.values())
    failed=[k for k,v in checks.items() if not v["pass"]]
    run["elapsed_s"]=round(time.monotonic()-t,3)
    run.pop("stroke_targets",None)
    caseid=info.get("case_id",info.get("id",raw.get("case_id") if isinstance(raw,dict) else None))
    has_file=bool(m.get("sha256"))
    audit=dict(case_id=caseid,file_name=r.name if r else None,format=m.get("format"),checks=checks,all_pass=ok,
        failed_checks=failed,measurements=m,request=raw,run=run,
        limits=["No claim of compatibility with applications not run.",
        "Pixel edge tests are diagnostics. Inspect source and decoded previews for symbol identity, overlaps and crop.",
        "Source dimensions of bitmap panels limit real detail. Placement resolution cannot restore missing information."])
    write(pre,audit)
    result_data=dict(case_id=caseid,status="complete" if ok else "partial" if has_file else "failed",
        file_name=r.name if r and has_file else None,artwork=r.name if r and has_file else None,preflight="preflight.json",
        all_pass=ok,main_result={"file":m.get("file_name"),"sha256":m.get("sha256"),"format":m.get("format")},
        outputs=([r.name] if r and has_file else [])+["preflight.json"],sources=run["inputs"],
        evidence={"preflight":"preflight.json","sha256":sha(pre)},uncertainty=run["warnings"]+run["errors"]+failed,
        changes={"operation":run["operation"],"stroke_adjustments":run.get("adjusted_strokes",0),
          "layout_iterations":run.get("layout_iterations",0),"alpha_colors":run.get("preblended_colors",0)})
    result_data,unresolved=conform(result_data,info,audit)
    if unresolved:
        if "status" in result_data:result_data["status"]="partial"
        print("Review these original output_contract fields in result.json:",unresolved)
    write(result,result_data)
    print(json.dumps(dict(file=m.get("file_name"),all_pass=ok,failed=failed,errors=run["errors"]),ensure_ascii=False))
    return 0 if ok and not unresolved else 2 if run["errors"] else 1

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("config","plot","out"):parser.add_argument(k,type=Path)
    parser.add_argument("--case",type=Path)
    parser.add_argument("--verify-only",action="store_true",help="read existing bytes, refresh both reports, leave artwork untouched")
    parser.add_argument("--review",type=Path,help="separate working directory for matched diagnostic previews")
    sys.exit(execute(**vars(parser.parse_args())))
