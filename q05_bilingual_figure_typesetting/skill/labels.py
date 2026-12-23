"""Model-assisted figure label correction. All operational state lives outside the installed skill."""
from pathlib import Path
import argparse,json,re,shutil,sys,hashlib,os
from plan import read,write,require,sha,local,build,prompt,load_image
import proof
def scanner(root,work):
    work.mkdir(exist_ok=True,parents=True)
    files=[]
    for f in sorted(root.rglob("*")):
        if not f.is_file() or not f.resolve().is_relative_to(root):continue
        rel=f.relative_to(root).as_posix()
        item={"file":rel,"size":f.stat().st_size}
        if f.suffix.lower() in (".jpg",".jpeg",".png",".webp",".tiff",".tif",".bmp"):
            try:
                im=load_image(f);item.update(exif_oriented_size=list(im.size),sha256=sha(f))
            except Exception as e:item.update(error=str(e))
        if f.suffix.lower()==".json":
            try:
                d=read(f);item["keys"]=list(d)[:60] if isinstance(d,dict) else ["array"]
            except Exception as e:item["error"]=str(e)
        files.append(item)
    write(work/"inputs.json",files)
    print(json.dumps(files[:30],ensure_ascii=False))

def prepare(args):
    plan=read(args.plan);base=build(plan,args.root)
    base["plan_sha256"]=sha(args.plan)
    case=args.root/"case.json"
    meta=read(case) if case.is_file() else {}
    base["case_id"]=meta.get("case_id",plan.get("case_id"))
    require(base["case_id"] is not None,"case_id is required")
    if "case_id" in plan:require(plan["case_id"]==base["case_id"],"wrong case")
    if case.exists():base["case_sha256"]=sha(case)
    root=args.work
    require(not (root/"job.json").exists(),"choose a new work directory for each plan")
    root.mkdir(exist_ok=True,parents=True)
    for v in base["versions"]:
        f=root/v["id"];f.mkdir(exist_ok=True)
        (f/"prompt.txt").write_text(prompt(base,v),encoding="utf8")
        proof.mask(base,v).save(f/"allow.png")
        print(v["id"],v["lang"],v["file"],[(row["id"],row["layout"]["px"],row["layout"]["lines"]) for row in v["labels"]])
    write(root/"job.json",base)
    print("Use the environment's real image editing model on the untouched source for each version. Review prompts first.")
def check_job(root,work):
    base=read(work/"job.json")
    require(sha(local(root,base["image"]))==base["source_sha256"],"source drift")
    if "case_sha256" in base:require(sha(root/"case.json")==base["case_sha256"],"case changed")
    for v in base["versions"]:
        for row in v["labels"]:
            ref=row["source"]
            if ref.get("sha256"):require(sha(local(root,ref["file"]))==ref["sha256"],"reference altered")
    return base
def stage(args):
    base=check_job(args.root,args.work)
    version=proof.index(base,args.version)
    require(re.fullmatch("[a-zA-Z0-9_-]+",args.take),"simple take id required")
    require(args.tool.strip() and args.candidate.is_file(),"actual model output and tool name required")
    folder=args.work/args.version;out=folder/args.take
    pr=args.used_prompt or folder/"prompt.txt"
    require(pr.is_file(),"provide the actual prompt text file")
    require(not out.exists(),"choose a fresh --take for each model call")
    retained=[];history=[]
    if args.retain:
        require(args.mode=="slots","reuse requires permitted local composition")
        old,ids=args.retain.split("=",1)
        require(re.fullmatch("[a-zA-Z0-9_-]+",old),"invalid previous take")
        ids=ids.split(",")
        require(len(set(ids))==len(ids) and set(ids)<{r["id"] for r in version["labels"]},"keep a strict subset of labels in this version")
        prev=folder/old
        audit=read(prev/"audit.json")
        require(audit["version"]==args.version and audit["provenance"]["job_sha256"]==sha(args.work/"job.json"),"incompatible prior edit")
        require(sha(prev/version["file"])==audit["draft_sha256"] and sha(prev/"used-prompt.txt")==audit["provenance"]["prompt_sha256"],"prior edit changed")
        original=load_image(prev/version["file"])
        for row,obs in zip(version["labels"],audit["observations"]):
            if row["id"] in ids:
                require(row["id"]==obs["id"] and not obs["issues"],"unsafe retained label")
                retained.append((row["slot"],original))
        require(len(retained)==len(ids),"incomplete prior edit")
        history.append(dict(ids=ids,take=old,prior_draft=audit["draft_sha256"],candidate=audit["candidate_sha256"],model=audit["provenance"]))
    log=proof.stage(local(args.root,base["image"]),args.candidate,base,version,out,args.mode,not args.no_ocr,retained)
    log["provenance"]=dict(tool=args.tool,call=args.call,raw_name=args.candidate.name,prompt_sha256=sha(pr),
                         job_sha256=sha(args.work/"job.json"),take=args.take,retained=history,mode=args.mode)
    shutil.copyfile(pr,out/"used-prompt.txt")
    write(out/"audit.json",log)
    form=dict(version=args.version,draft_sha256=log["draft_sha256"],audit_sha256=sha(out/"audit.json"),whole_image_review="",
              labels=[dict(id=r["id"],read_lines=[],object_and_spacing="",resolution="") for r in version["labels"]])
    write(out/"review.json",form)
    print(json.dumps({"path":str(out),"before":log["raw_after_scale"],"after":log["final"],"failures":log["issues"],
          "alerts":{p["id"]:p["alerts"] for p in log["observations"]}},ensure_ascii=False))
    if log["issues"]:return 1

def reviewed(root,work,base,v,take):
    require(re.fullmatch("[a-zA-Z0-9_-]+",take),"invalid take")
    folder=work/v["id"]/take
    log=read(folder/"audit.json");form=read(folder/"review.json");image=folder/v["file"]
    require(log["provenance"]["job_sha256"]==sha(work/"job.json"),"plan changed")
    require(log["provenance"]["prompt_sha256"]==sha(folder/"used-prompt.txt"),"prompt changed")
    require(log["version"]==form["version"]==v["id"],"wrong version")
    require(sha(image)==log["draft_sha256"]==form["draft_sha256"],"stale artwork or review")
    require(sha(folder/"audit.json")==form["audit_sha256"],"review belongs to another audit")
    require(not log["issues"],str(log["issues"]))
    require(form["whole_image_review"].strip(),"inspect layout and protected objects")
    require(len(form["labels"])==len(log["observations"])==len(v["labels"]),"incomplete review")
    delta=proof.delta(load_image(local(root,base["image"])),load_image(image),v["labels"])
    require(delta==log["final"] and delta["changed_outside_slots"]==0,"final non-target drift")
    labels=[]
    for row,actual,obs in zip(v["labels"],form["labels"],log["observations"]):
        ident=row["id"]
        require(ident==actual["id"]==obs["id"],"object/order mismatch")
        got=actual["read_lines"];want=row["layout"]["lines"]
        require(isinstance(got,list) and all(isinstance(s,str) for s in got),ident+": transcribe array of visible lines")
        require(got==want,ident+": transcription or wrap disagrees with authorized lines. Review actual pixels and original source.")
        require(actual["object_and_spacing"].strip(),ident+": verify correct object, clearance, and readable weight")
        if obs["alerts"] or row["source"]["verification"]=="manual":
            require(actual["resolution"].strip(),ident+": resolve OCR/layout/source differences with concrete observations")
        labels.append(dict(version=v["id"],language=v["lang"],id=ident,object=row["object"],original=row["old"],required=row["text"],
            read_lines=got,exact_transcript=True,layout=row["layout"],leader=row["anchor"],box=row["box"],slot=row["slot"],
            symbols=row["symbols"],source=row["source"],evidence=obs,review=actual,
            validation="Agent transcription compared literally with the approved line plan. Bitmap glyphs alone cannot prove Unicode identity."))
    return image,dict(id=v["id"],lang=v["lang"],file=v["file"],sha256=sha(image),model=log["provenance"],
            candidate_sha256=log["candidate_sha256"],raw_change=log["raw_after_scale"],final_change=delta,
            review=form["whole_image_review"],labels=len(labels)),labels

def bind(v,refs):
    if isinstance(v,list):return [bind(x,refs) for x in v]
    if isinstance(v,dict):return {k:bind(x,refs) for k,x in v.items()}
    if isinstance(v,str) and v.startswith("$"):
        require(v in refs,"unresolved result binding "+v)
        return refs[v]
    return v
def validate(data,contract,at="result"):
    if isinstance(contract,list):
        for field in contract:
            if not isinstance(field,(dict,str)):continue
            k=field if isinstance(field,str) else field.get("name",field.get("field"))
            if k:require(k in data and data[k] is not None,"missing field "+k)
    if not isinstance(contract,dict):return
    kind=contract.get("type")
    types=dict(string=(str,),number=(int,float),integer=(int,),boolean=(bool,),array=(list,),object=(dict,),null=(type(None),))
    if isinstance(kind,str) and kind in types:require(type(data) in types[kind],"invalid type at "+at)
    if "enum" in contract:require(data in contract["enum"],"enum mismatch at "+at)
    if isinstance(data,list):
        require(contract.get("minItems",0)<=len(data)<=contract.get("maxItems",float("inf")),"wrong length "+at)
        for x in data:validate(x,contract.get("items",{}),at+"[]")
    if isinstance(data,dict):
        props=contract.get("properties",{})
        if isinstance(props,dict) and (props or "properties" in contract):
            for k in contract.get("required",[]):require(k in data,at+" missing "+k)
            for k,val in data.items():
                if k in props:validate(val,props[k],at+"."+k)
                elif contract.get("additionalProperties") is False:raise ValueError(at+" unexpected key "+k)
        elif at=="result":
            keys=contract.get("required",contract.get("required_fields",contract.get("fields")))
            if keys is None and "case_id" in contract:keys=list(contract)
            if keys is None:
                print("Nonstandard output contract. Manually map and verify all case fields before delivery.",file=sys.stderr)
            if isinstance(keys,dict):keys=list(keys)
            if isinstance(keys,list):validate(data,keys)
def finish(args):
    base=check_job(args.root,args.work);plan=read(args.plan)
    require(sha(args.plan)==base["plan_sha256"],"plan changed, start a new revision")
    selected=dict(p.split("=",1) for p in args.pick)
    versions=[];labels=[];images=[];refs={}
    require(len(args.pick)==len(selected) and set(selected)=={v["id"] for v in base["versions"]},"select exactly one take per requested version")
    for v in base["versions"]:
        image,run,rows=reviewed(args.root,args.work,base,v,selected[v["id"]])
        require(run["candidate_sha256"] not in {x["candidate_sha256"] for x in versions},"same model proposal used for distinct outputs")
        versions.append(run);images.append(image);labels+=rows
        refs["$file."+v["id"]]=run["file"];refs["$labels."+v["id"]]=rows
    name=plan.get("checks_file","label_checks.json")
    if name is not None:require(re.fullmatch(r"[^/\\:]+\.json",name) and name.lower()!="result.json","invalid check filename")
    report=dict(case_id=base["case_id"],original_file=base["image"],source_sha256=base["source_sha256"],
                versions=versions,labels=labels,all_reviewed=True,protected=base["fixed"])
    refs.update({"$case_id":base["case_id"],"$labels":labels,"$versions":versions,"$checks":name,"$report":report,
                 "$images":[v["file"] for v in versions],"$source":base["image"]})
    defaults=dict(status=plan.get("success_status","complete"),images="$images",label_checks="$labels",versions="$versions",source="$source",uncertainty=[])
    data=bind(plan.get("result",defaults),refs)
    data["case_id"]=base["case_id"]
    if "status" not in data and "status" in defaults:data["status"]=plan.get("success_status","complete")
    if not name:require("$labels" in json.dumps(plan.get("result",defaults)) or "$report" in json.dumps(plan.get("result",defaults)),"inline label checks required")
    meta=read(args.root/"case.json") if "case_sha256" in base else {}
    contract=meta.get("output_contract",{})
    if isinstance(contract,dict) and contract.get("additionalProperties") is False and contract.get("properties"):
        data={k:x for k,x in data.items() if k=="case_id" or k in contract["properties"]}
    validate(data,contract)
    require(not args.out.exists() or not any(args.out.iterdir()),"use an empty output to prevent mixed revisions")
    args.out.mkdir(parents=True,exist_ok=True)
    for im,v in zip(images,versions):
        path=args.out/v["file"];shutil.copyfile(im,path)
        require(sha(path)==v["sha256"],"copy failed")
    if name:write(args.out/name,report)
    write(args.out/"result.json",data)
    print(json.dumps({"case_id":base["case_id"],"reviewed":len(labels),"images":refs["$images"],"checks":name},ensure_ascii=False))

def main():
    cli=argparse.ArgumentParser(description=__doc__);sub=cli.add_subparsers(dest="cmd",required=True)
    for name in ("scan","prepare","stage","finish"):
        p=sub.add_parser(name)
        p.add_argument("--root",type=Path,default=Path("/input"))
        p.add_argument("--work",type=Path,default=Path("/app/work"))
        if name in ("prepare","finish"):p.add_argument("plan",type=Path)
        if name=="stage":
            p.add_argument("version");p.add_argument("candidate",type=Path)
            p.add_argument("--tool",required=True);p.add_argument("--used-prompt",type=Path)
            p.add_argument("--call");p.add_argument("--take",default="r1")
            p.add_argument("--retain",help="r1=A,C keeps verified A,C slots of this same version when correcting B")
            p.add_argument("--mode",choices=["slots","direct"],default="slots")
            p.add_argument("--no-ocr",action="store_true")
        if name=="finish":
            p.add_argument("--pick",nargs="+",required=True)
            p.add_argument("--out",type=Path,default=Path("/app/output"))
    args=cli.parse_args()
    args.root=args.root.resolve();args.work=args.work.resolve()
    require(args.work!=args.root and args.root not in args.work.parents,"work outside input")
    if args.cmd=="scan":return scanner(args.root,args.work)
    if args.cmd=="finish":
        args.out=args.out.resolve()
        require(args.out!=args.root and args.root not in args.out.parents and args.out!=args.work and args.out not in args.work.parents,"separate input, output and work")
    return {"prepare":prepare,"stage":stage,"finish":finish}[args.cmd](args)
if __name__=="__main__":
    try:sys.exit(main() or 0)
    except Exception as e:
        print("Check stopped:",type(e).__name__,str(e),file=sys.stderr)
        sys.exit(2)
