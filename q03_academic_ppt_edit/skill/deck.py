"""One tool for discovery, editable migration and per-slide verification."""
import argparse, json, platform, sys, time, tempfile, hashlib
from pathlib import Path
from datetime import datetime, timezone
import evidence, story

def load(p):
    def unique(pairs):
        o={}
        for k,v in pairs:
            if k in o: raise ValueError("duplicate JSON key: "+k)
            o[k]=v
        return o
    def reject(s):raise ValueError("nonfinite value: "+s)
    return json.loads(Path(p).read_text(encoding="utf-8-sig"),object_pairs_hook=unique,parse_constant=reject)

def write(p,obj):
    tmp=p.with_suffix(".part")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False,default=str),encoding="utf-8")
    tmp.replace(p)

def scan(root,work):
    ix=evidence.index(root,work)
    story.catalog(root,work,ix)
    print("Sources:",work/"sources.json",len(ix["files"]))
    for item in ix["files"]:
        rel,key=item["file"],item["id"]
        if Path(rel).suffix.lower() not in (".pptx",".potx"): continue
        try:
            import template,media
            path=media.source(root,rel)
            info=template.inspect(path)
            info.update(file=rel,sha256=item["sha256"])
            write(work/(key+"-layouts.json"),info)
            manifest=media.extract(template.open_deck(path),work,key)
            if info["examples"]:
                seed=dict(starter=rel,starter_sha256=item["sha256"],version="v2",allowed_pages=[],edits=[],
                          audience="",seconds=0,count=len(info["examples"]),slides=[
                          {"role":"","seconds":0,"accept":"","evidence":[]} for x in info["examples"]])
                write(work/(key+"-edit.json"),seed)
            print(key,rel,manifest,[(r["id"],r["name"]) for r in info["layouts"]])
        except Exception as exc:
            print("Review",rel,str(exc))
    for msg in ix["warnings"][:12]: print(msg)

def migration(plan,root,issues,warnings):
    import template, media
    starter=plan.get("starter")
    if not starter: return {}
    path=media.source(root,starter)
    prs=template.open_deck(path)
    mapping={i+1:[] for i in range(len(prs.slides))}
    for i,row in enumerate(plan["slides"],1):
        for origin in row.get("from",[]):
            if type(origin)!=int or origin not in mapping:
                issues.append(f"p{i} no starter page {origin}")
            else: mapping[origin].append(i)
        if not row.get("from") and not row.get("change"):
            warnings.append(f"p{i} explain new page or specify from")
    omitted=plan.get("omitted",{})
    for page,dests in mapping.items():
        if not dests and not omitted.get(str(page)): issues.append(f"starter slide {page} not accounted for")
        if dests and omitted.get(str(page)): issues.append(f"starter slide {page} also marked omitted")
    return dict(file=starter,sha256=media.digest(path),destinations=mapping,omitted=omitted)

def checkpoint(pres,path):
    tmp=path.with_suffix(".part")
    pres.save(str(tmp))
    tmp.replace(path)

def construct(plan,root,work,out,changes,issues,warnings):
    import template, layout, media
    tpl=media.source(root,plan["template"])
    pres=template.open_deck(tpl)
    W,H=pres.slide_width/12700,pres.slide_height/12700
    layouts=[l for m in pres.slide_masters for l in m.slide_layouts]
    changes.update(template=plan["template"],template_sha256=media.digest(tpl),size_pt=[W,H],
                   starter=migration(plan,root,issues,warnings),pages=[])
    # Drop sample slide relationships; keeping slide masters, layouts, media and theme.
    ids=pres.slides._sldIdLst
    for s in list(ids):
        pres.part.drop_rel(s.rId)
        ids.remove(s)
    # Custom show / section references would otherwise point to stale slide IDs.
    for el in pres._element.xpath("./p:custShowLst|./p:extLst/p:ext[*[local-name()='sectionLst']]"):
        el.getparent().remove(el)
        warnings.append("removed example show/sections; check if required")
    elapsed=0
    rows=plan["slides"]
    if not rows: raise ValueError("empty slide plan")
    if len(rows)!=plan.get("count",len(rows)): issues.append("slide count differs from plan.count")
    for n,row in enumerate(rows,1):
        lid=row.get("layout")
        if type(lid)!=int or not 0<=lid<len(layouts):
            raise ValueError(f"p{n} use flat layout id between 0 and {len(layouts)-1}")
        if not row.get("title","").strip(): issues.append(f"p{n} missing claim/title")
        slide=pres.slides.add_slide(layouts[lid])
        secs=row.get("seconds",0)
        if not isinstance(secs,(int,float)) or secs<=0:
            warnings.append(f"p{n} assign speaking time")
            secs=0
        entry=dict(page=n,layout=lid,layout_name=layouts[lid].name,title=row.get("title"),
                   start_s=elapsed,end_s=elapsed+secs,changes=[],text=[],figures=[],issues=[],warnings=[])
        for field in ("from","change","role","uncertainty","claim","transition"):
            if field in row: entry[field]=row[field]
        elapsed+=secs
        changes["pages"].append(entry)
        try:
            layout.make(slide,row,plan,W,H,n,root,work,entry)
        except Exception as exc:
            entry["issues"].append(f"layout failed {type(exc).__name__}: {exc}")
        for key,target in (("issues",issues),("warnings",warnings)):
            target.extend(f"p{n} {msg}" for msg in entry[key])
        if n==1 or n%5==0 or n==len(rows): checkpoint(pres,out/"deck.pptx")
    if elapsed>plan.get("seconds",elapsed): issues.append("speaking time exceeds budget")
    changes.update(seconds=elapsed,budget=plan.get("seconds"),audience=plan.get("audience"),
                   deck_sha256=media.digest(out/"deck.pptx"))
    write(out/"changes.json",changes)
    (out/"notes.md").write_text("\n\n".join(
        f"## {r['page']}  {r['title']}  ({r['start_s']}–{r['end_s']} s)\n\n"+r.get("delivered_notes","")
        for r in changes["pages"]),encoding="utf-8")
    return tpl

from output_rules import required

def bind(value,refs):
    if isinstance(value,str) and value in refs: return refs[value]
    if isinstance(value,list): return [bind(v,refs) for v in value]
    if isinstance(value,dict): return {k:bind(v,refs) for k,v in value.items()}
    return value

def links(plan,src,changes,struct,r,narrative,diff,data):
    return {"$deck":"deck.pptx","$pdf":r.get("pdf"),"$notes":"notes.md",
            "$evidence":src.get("pages",[]),"$changes":changes,"$layout":struct.get("pages",[]),
            "$render":r,"$previews":[x["preview"] for x in r.get("pages",[]) if "preview" in x],
            "$story":narrative.get("pages",[]),"$slides":plan["slides"],"$diff":diff,"$data":data,
            "$edits":changes.get("edits",[]),"$version":changes["version"]}

def case_guard(plan,case):
    from case_rules import enforce
    enforce(plan,case)


def preflight(request,root,work):
    import revision, data_link, template, media
    import anchor
    request=anchor.resolve(request,root)
    case_guard(request,load(root/"case.json") if (root/"case.json").is_file() else {})
    plan,rep=data_link.expand(request,root)
    if rep["issues"]:return rep
    if "edits" in plan or "template" in plan:
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            path=Path(tmp)/"deck.pptx"
            changes={}
            if "edits" in plan:
                plan,changes=revision.apply(plan,root,work,path)
            else:
                construct(plan,root,work,Path(tmp),changes,rep["issues"],rep["warnings"])
            tpl=media.source(root,plan["template"])
            for report in (revision.diff(root,path,plan,changes),revision.edit_evidence(plan),
                           data_link.verify(path,plan,root,changes),template.audit(path,tpl,plan,changes)):
                for key in ("issues","warnings"):rep[key].extend(report[key])
    pre=story.audit(plan,evidence.audit(plan,root,work))
    for key in ("issues","warnings"):pre[key].extend(rep[key])
    return pre

def main(args):
    root,work,out=args.root.resolve(),args.work.resolve(),args.out.resolve()
    if root==out or root in out.parents or out==work or root==work or root in work.parents or out in work.parents:
        raise ValueError("keep input, work and output separate")
    work.mkdir(parents=True,exist_ok=True)
    if args.mode=="scan": return scan(root,work)
    if args.mode=="lint":
        try:pre=preflight(load(args.plan),root,work)
        except Exception as exc:pre=dict(issues=[f"{type(exc).__name__}: {exc}"],warnings=[])
        write(work/"preflight.json",pre)
        print(json.dumps({k:pre.get(k) for k in ("issues","warnings","roles","seconds")},ensure_ascii=False))
        return int(bool(pre["issues"]))
    out.mkdir(parents=True,exist_ok=True)
    path=out/"deck.pptx"
    one_pass=args.mode=="produce"
    if one_pass:
        write(work/"preflight.json",dict(stage="starting",issues=["Native checks incomplete"],warnings=[]))
        if args.pdf is not None:
            raise ValueError("produce requires a fresh build. Use check --pdf only after exporting this draft.")
        if any(out.iterdir()):
            raise ValueError("produce requires an empty output directory")
    if args.mode=="build" and (path.exists() or (out/"result.json").exists()):
        raise ValueError("use a fresh destination, keep the prior revision for comparison")
    t=time.monotonic()
    try:
        case=load(root/"case.json") if (root/"case.json").is_file() else {}
        request=load(args.plan)
        if not isinstance(case,dict) or not isinstance(request,dict):
            raise ValueError("case and plan must be JSON objects")
    except (ValueError,OSError) as exc:
        if not one_pass:raise
        report=dict(stage="blocked",issues=[str(exc)],warnings=[])
        write(work/"preflight.json",report)
        print(json.dumps(report,ensure_ascii=False))
        return 1
    issues,warnings=[],[]
    previous={}
    if args.mode=="check":
        import media
        if (out/"run.json").is_file():
            prior_run=load(out/"run.json")
            if prior_run.get("mode")=="produce" and "native_s" not in prior_run:
                raise ValueError("blocked native preflight, revise before exporting")
        previous=load(out/"result.json")
        if (out/"final-check.json").exists() or (out/"review.json").exists():
            raise ValueError("Preserve reviewed version. Build to a new output directory.")
        plan=load(out/"plan.json")
        tpl=media.source(root,plan["template"])
        prior=load(out/"changes.json")
        if request!=load(out/"request.json") or media.digest(path)!=prior["deck_sha256"] or media.digest(tpl)!=prior["template_sha256"]:
            raise ValueError("Changed deck/plan/template. Build to a new output directory.")
        for rel,h in prior["inputs"].items():
            if media.digest(media.source(root,rel))!=h:raise ValueError("Input changed since build: "+rel)
        for rel,h in load(out/"run.json").get("artifacts",{}).items():
            if media.digest(media.source(out,rel))!=h:raise ValueError("Output changed since build: "+rel)
    result=dict(case_id=case.get("case_id",case.get("id",request.get("case_id"))),status="partial")
    if result["case_id"] is None: issues.append("input case_id missing")
    write(out/"result.json",result)
    run={"started_utc":datetime.now(timezone.utc).isoformat(),"python":platform.python_version(),
         "issues":issues,"warnings":warnings,"mode":args.mode,"reports":{}}
    def collect(name,fn):
        try:
            report=fn()
        except Exception as exc:
            report=dict(issues=[f"{type(exc).__name__}: {exc}"],warnings=[])
        write(out/(name+".json"),report)
        for k,arr in (("issues",issues),("warnings",warnings)):
            arr.extend(f"{name}: {v}" for v in report[k])
        run["reports"][name]=name+".json"
        return report
    try:
        import pptx, PIL, media, template, render, revision, data_link
        run.update(pptx=pptx.__version__,pillow=PIL.__version__,plan_sha256=media.digest(args.plan))
        import anchor
        located=anchor.resolve(request,root)
        case_guard(located,case)
        expanded,prep=data_link.expand(located,root)
        collect("data-input",lambda:prep)
        if prep["issues"]:raise ValueError("Correct source bindings before rendering")
        changes={}
        if args.mode=="build" or one_pass:
            write(out/"request.json",request)
            inputs=revision.preserve_inputs(expanded,root)
            if "edits" in expanded:
                with tempfile.TemporaryDirectory(dir=work) as tmp:
                    candidate=Path(tmp)/"candidate.pptx"
                    plan,changes=revision.apply(expanded,root,work,candidate)
                    tpl=media.source(root,plan["template"])
                    guard=revision.diff(root,candidate,plan,changes)
                    if guard["issues"]:
                        write(out/"diff.json",guard)
                        raise ValueError("Unexpected edit: "+" | ".join(guard["issues"][:5]))
                    import shutil
                    shutil.copyfile(candidate,path)
                (out/"notes.md").write_text(revision.notes_md(changes),encoding="utf8")
            else:
                plan=expanded
                tpl=construct(plan,root,work,out,changes,issues,warnings)
                changes["mode"]="rebuild" if plan.get("starter") else "generate"
            changes.update(inputs=inputs,version=request.get("version","v1"))
            write(out/"plan.json",plan)
            write(out/"changes.json",changes)
            write(out/"build-checks.json",dict(issues=issues,warnings=warnings))
        else:
            changes=prior
            old=load(out/"build-checks.json")
            for key,target in (("issues",issues),("warnings",warnings)):
                target.extend(v for v in old[key] if not v.startswith("data-input:"))
        src=collect("evidence",lambda:evidence.audit(plan,root,work))
        narrative=collect("story",lambda:story.audit(plan,{"issues":[],"warnings":[],"pages":src["pages"]}))
        collect("object-sources",lambda:revision.edit_evidence(plan))
        diff=collect("diff",lambda:revision.diff(root,path,plan,changes))
        data=collect("data",lambda:data_link.verify(path,expanded,root,changes))
        struct=collect("structure",lambda:template.audit(path,tpl,plan,changes))
        if one_pass:
            if issues:
                raise ValueError("native preflight blocked. Fix the reported page or source before export.")
            if media.digest(path)!=changes["deck_sha256"] or media.digest(args.plan)!=run["plan_sha256"]:
                raise ValueError("changed deck or plan during construction")
            for name,h in changes["inputs"].items():
                if media.digest(media.source(root,name))!=h:
                    raise ValueError("original changed during construction: "+name)
            native_s=round(time.monotonic()-t,4)
            write(work/"preflight.json",dict(stage="native_verified",issues=[],warnings=warnings,
                pages=len(changes["pages"]),deck_sha256=changes["deck_sha256"],plan_sha256=run["plan_sha256"],
                native_s=native_s))
            run["native_s"]=native_s
        r=collect("render",lambda:render.export(path,out,pdf=args.pdf))
        if "edits" in plan:
            paired=collect("visual-diff",lambda:revision.render_pair(root,work,path,plan,changes,r,args.pdf))
            if paired.get("status")=="compared":
                diff=paired
                write(out/"diff.json",diff)
            elif paired.get("status")=="unverified":
                diff["visual_status"]="unverified; see visual-diff.json"
                write(out/"diff.json",diff)
        refs=links(plan,src,changes,struct,r,narrative,diff,data)
        result.update({k:v for k,v in bind(plan.get("result",{}),refs).items() if k not in ("status","case_id")})
        result.setdefault("main_result",{"presentation":"deck.pptx","slides":len(changes["pages"]),
                                         "notes":"notes.md","pdf":r.get("pdf"),"previews":r.get("contact")})
        result.setdefault("sources",src.get("pages",[]))
        result.setdefault("changes","changes.json")
        result.setdefault("page_diff","diff.json")
        result.setdefault("uncertainty",plan.get("uncertainty",[]))
        run["artifacts"]={p.relative_to(out).as_posix():media.digest(p) for p in sorted(out.rglob("*"))
                          if p.is_file() and p.name not in ("result.json","run.json","review.json","final-check.json")}
        run["review"]="Review all previews, source meaning, slide order and exact original contract before finalizing."
        if not issues: result["status"]="needs_review"
    except Exception as exc:
        issues.append(f"processing failed: {type(exc).__name__}: {exc}")
    missing=[k for k in required(case.get("output_contract")) if k and (k not in result or result[k] is None or result[k]=="")]
    if missing:
        issues.append("complete original output_contract fields: "+", ".join(missing))
        result["status"]="partial"
    run["elapsed_s"]=round(time.monotonic()-t,2)
    if one_pass and "native_s" not in run:
        write(work/"preflight.json",dict(stage="blocked",issues=issues,warnings=warnings))
    write(out/"run.json",run)
    result.setdefault("verification",{"report":"run.json","issues":issues,"warnings":warnings})
    for k,v in previous.items():result.setdefault(k,v)
    write(out/"result.json",result)
    if not issues:
        try:
            from finish import sheet
            if not (out/"review.json").exists():
                write(out/"review.json",sheet(out))
        except Exception as exc:
            print("Call finish.py to prepare review sheet:",exc)
    print(json.dumps(dict(out=str(out),status=result["status"],issues=issues[:15],warnings=warnings[:10],
                          issue_count=len(issues),warning_count=len(warnings)),ensure_ascii=False,indent=1))
    return 1 if issues else 0

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["scan","lint","build","produce","check"])
    for key,default in dict(root="/input",work="/app/work",out="/app/output",
                            plan="/app/work/plan.json",pdf=None).items():
        p.add_argument("--"+key,type=Path,default=default)
    sys.exit(main(p.parse_args()))
