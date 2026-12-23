"""One tool for discovery, editable migration and per-slide verification."""
import prepare5
import argparse, json, platform, sys, time
from pathlib import Path
from datetime import datetime, timezone
import evidence, story, paper_map, rehearsal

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
    if "edits" in plan:
        import scoped
        return scoped.construct(plan,root,work,out,changes,issues,warnings)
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

def capture(root, work, plan):
    """Pin all used originals, including figure-only materials not present in evidence quotes."""
    import media
    names = {"case.json", plan["template"]}
    if plan.get("starter"):
        names.add(plan["starter"])
    for row in plan["slides"]:
        names.update(e["file"] for e in row.get("evidence", []) if isinstance(e, dict) and e.get("file"))
        for fig in [row.get("figure") or {}, *row.get("extra_figures", [])]:
            if fig.get("file"):
                names.add(fig["file"])
            if fig.get("data"):
                names.add(fig["data"]["file"])
    if not (root/"case.json").is_file():
        names.discard("case.json")
    originals = {name: media.digest(media.source(root, name)) for name in sorted(names) if not name.startswith("@")}
    if (work/"sources.json").exists():
        known = {x["file"]:x.get("sha256") for x in load(work/"sources.json")["files"]}
        for f, h in originals.items():
            if known.get(f) and known[f] != h:
                raise ValueError("input changed since scan: " + f)
    return originals


def lint(args, root, work):
    import tempfile, data_link, template, case_rules
    problems, alerts = [], []
    request,case,changes={},{},{}
    narrative={}
    try:
        request = load(args.plan)
        output_names(request)
        case = load(root/"case.json") if (root/"case.json").is_file() else {}
        prepared=prepare5.process(request,root,case)
        case_rules.enforce(prepared,case)
        if "edits" in request and not prepared.get("starter"):
            raise ValueError("paper-to-talk expects a narrative plan, not incremental edit commands")
        plan, prep = data_link.expand(prepared,root)
        problems.extend(prep["issues"])
        alerts.extend(prep["warnings"])
        if not problems:
            if plan.get("template"):
                capture(root, work, plan)
            elif (root/"case.json").exists():
                problems.append("template is required to build the requested editable presentation")
            else:
                alerts.append("story-only lint: no template supplied, layout and native data remain unchecked")
            src=evidence.audit(plan,root,work)
            narrative=story.audit(plan,src)
            problems.extend(narrative["issues"])
            alerts.extend(narrative["warnings"])
            crops=paper_map.inspect_figures(plan,root,work)
            problems.extend(crops["issues"])
            alerts.extend(crops["warnings"])
            write(work/"figures.json",crops)
            write(work/"story.json",narrative)
        if not problems and plan.get("template"):
            with tempfile.TemporaryDirectory(dir=work) as temp:
                destination = Path(temp)
                changes = {}
                tpl = construct(plan, root, work, destination, changes, problems, alerts)
                path = destination/"deck.pptx"
                for report in (template.audit(path, tpl, plan, changes),
                               data_link.verify(path, plan, root, changes)):
                    problems.extend(report["issues"])
                    alerts.extend(report["warnings"])
    except Exception as exc:
        problems.append(f"{type(exc).__name__}: {exc}")
    try:
        advice=rehearsal.assess(locals().get("plan",request),case,changes)
        alerts.extend(advice["warnings"])
    except Exception as exc:
        alerts.append(f"rehearsal unavailable: {exc}")
        advice={"pages":[],"warnings":[alerts[-1]]}
    report = preflight(work, problems, alerts, narrative, advice)
    print(json.dumps({k:v for k,v in report.items() if k not in ("pages","rehearsal")}, ensure_ascii=False))
    return int(bool(problems))


def preflight(work, problems, alerts, narrative, advice, **details):
    """A preflight describes the source and native objects only, never PDF success."""
    report=dict(issues=list(problems),warnings=list(dict.fromkeys(alerts)),rehearsal=advice,
                roles=narrative.get("roles",{}),seconds=narrative.get("seconds"),
                pages=narrative.get("pages",[]),**details)
    write(work/"preflight.json",report)
    return report


def output_names(plan):
    names=plan.get("output_names",{})
    if not isinstance(names,dict):raise ValueError("expected output_names object")
    for key,name in names.items():
        suffix={"deck":".pptx","pdf":".pdf","notes":".md"}.get(key)
        if (not suffix or not isinstance(name,str) or any(c in name for c in '\\:*?"<>|\0')
            or any(part in ("",".","..") or part.strip()!=part for part in name.split("/"))
            or Path(name).suffix.lower()!=suffix):
            raise ValueError("unsafe or incorrect output name for "+key)
    return names

def deliver(plan,out,render):
    import shutil,media
    for key,alias in output_names(plan).items():
        original={"deck":"deck.pptx","pdf":render.get("pdf"),"notes":"notes.md"}[key]
        if not original or alias==original:continue
        src=media.source(out,original)
        dest=out/alias
        if not dest.resolve().is_relative_to(out.resolve()) or dest.is_symlink():
            raise ValueError("destination outside output")
        dest.parent.mkdir(exist_ok=True,parents=True)
        if not dest.exists():
            with src.open("rb") as f,dest.open("xb") as g:shutil.copyfileobj(f,g)
        if media.digest(dest)!=media.digest(src):raise ValueError("conflicting output "+alias)

def links(plan, src, changes, struct, r, narrative, data, alignment):
    names=output_names(plan)
    return {"$deck":names.get("deck","deck.pptx"), "$pdf":names.get("pdf",r.get("pdf")) if r.get("pdf") else None, "$notes":names.get("notes","notes.md"),
            "$evidence":src.get("pages",[]), "$changes":changes, "$layout":struct.get("pages",[]),
            "$render":r, "$previews":[x["preview"] for x in r.get("pages",[]) if "preview" in x],
            "$slides":plan["slides"], "$data":data, "$story":narrative.get("pages",[]),
            "$coverage":src.get("coverage",{}), "$page_map":alignment.get("pages",[]),
            "$page_map_file":"page-map.json", "$audience":plan.get("audience")}


def main(args):
    root,work,out=args.root.resolve(),args.work.resolve(),args.out.resolve()
    if root==out or root in out.parents or out in root.parents or out==work or root==work or root in work.parents or out in work.parents:
        raise ValueError("keep input, work and output separate")
    work.mkdir(parents=True,exist_ok=True)
    if args.mode=="scan": return scan(root,work)
    if args.mode=="lint": return lint(args, root, work)
    one_pass=args.mode=="produce"
    out.mkdir(parents=True,exist_ok=True)
    path=out/"deck.pptx"
    if args.mode=="build" and (path.exists() or (out/"result.json").exists()):
        raise ValueError("use a fresh destination, keep the prior revision for comparison")
    t=time.monotonic()
    narrative,advice={},{"pages":[],"warnings":[]}
    if one_pass:
        preflight(work,["Preflight in progress. Do not use a previous report."],[],narrative,advice,stage="running")
    try:
        if one_pass and args.pdf is not None:
            raise ValueError("use check --pdf with the actual export of this run after produce")
        if one_pass and any(out.iterdir()):
            raise ValueError("use an empty destination to preserve previous revisions")
        case=load(root/"case.json") if (root/"case.json").is_file() else {}
        request=load(args.plan)
        if one_pass and (not isinstance(request,dict) or not isinstance(case,dict)):raise ValueError("plan and case must be JSON objects")
    except Exception as exc:
        if not one_pass:raise
        print(json.dumps(preflight(work,[str(exc)],[],narrative,advice,stage="blocked"),ensure_ascii=False))
        return 1
    if args.mode=="check":
        import media
        if (out/"final-check.json").is_file():
            raise ValueError("keep the finalized build; use a fresh destination")
        previous=load(out/"run.json")
        if previous.get("mode")=="produce" and "preflight_s" not in previous:
            raise ValueError("fix blocked preflight and produce a fresh build before export")
        if (out/"review.json").is_file():
            review=load(out/"review.json")
            if review.get("status") or any(p.get("observation") for p in review.get("pages",[])):
                raise ValueError("keep the reviewed build; use a fresh destination")
        prior=load(out/"changes.json")
        if request!=load(out/"request.json") or media.digest(path)!=prior["deck_sha256"]:
            raise ValueError("changed deck or request; rebuild in fresh destination")
        for rel,h in prior["inputs"].items():
            if media.digest(media.source(root,rel))!=h: raise ValueError("changed input: "+rel)
        for rel,h in previous.get("artifacts",{}).items():
            if media.digest(media.source(out,rel))!=h: raise ValueError("changed output: "+rel)
    issues,warnings=[],[]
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
        import pptx, PIL, media, template, render
        run.update(pptx=pptx.__version__,pillow=PIL.__version__,plan_sha256=media.digest(args.plan))
        import case_rules,data_link
        if one_pass:
            output_names(request)
            if not request.get("template") and not (request.get("starter") and request.get("edits")):raise ValueError("template is required for an editable presentation")
        prepared=prepare5.process(request,root,case)
        case_rules.enforce(prepared,case)
        if "edits" in request and not prepared.get("starter"):
            raise ValueError("paper-to-talk expects a narrative plan, not incremental edit commands")
        plan,prep=data_link.expand(prepared,root)
        collect("data-input",lambda:prep)
        if prep["issues"]:raise ValueError("Correct source bindings before rendering")
        originals=capture(root,work,plan)
        src=collect("evidence",lambda:evidence.audit(plan,root,work))
        narrative=collect("story",lambda:story.audit(plan,{**src,"issues":[],"warnings":[]}))
        diagrams=collect("figures",lambda:paper_map.inspect_figures(plan,root,work))
        if one_pass:
            write(work/"figures.json",diagrams)
            write(work/"story.json",narrative)
            if issues:raise ValueError("Fix source or narrative issues before slide generation")
        changes={}
        if args.mode=="build" or one_pass:
            write(out/"request.json",request)
            write(out/"plan.json",plan)
            tpl=construct(plan,root,work,out,changes,issues,warnings)
            changes.update(inputs=originals,version=plan.get("version","v1"))
            write(out/"changes.json",changes)
            write(out/"build-checks.json",dict(issues=issues,warnings=warnings))
        else:
            tpl=media.source(root,plan["template"])
            changes=load(out/"changes.json")
            if plan!=load(out/"plan.json") or media.digest(path)!=changes["deck_sha256"] or media.digest(tpl)!=changes["template_sha256"]:
                raise ValueError("changed deck/plan/template; rebuild in fresh destination")
            old=load(out/"build-checks.json")
            for key,target in (("issues",issues),("warnings",warnings)):
                target.extend(v for v in old[key] if not v.startswith(("evidence:","data-input:","story:","figures:")))
        if case.get("slide_count") and type(case["slide_count"])==int and len(changes["pages"])!=case["slide_count"]:
            issues.append("wrong number of slides for case.slide_count")
        if type(case.get("seconds")) in (int,float) and changes["seconds"]>case["seconds"]:
            issues.append("speaking time exceeds case.seconds")
        data=collect("data",lambda:data_link.verify(path,plan,root,changes))
        try:
            advice=rehearsal.assess(plan,case,changes)
            write(out/"rehearsal.json",advice)
            run["reports"]["rehearsal"]="rehearsal.json"
            warnings.extend("rehearsal: "+msg for msg in advice["warnings"])
        except Exception as exc:
            warnings.append(f"rehearsal unavailable: {exc}")
        struct=collect("structure",lambda:template.audit(path,tpl,plan,changes))
        if one_pass:
            if issues:raise ValueError("Resolve native slide or data checks before export")
            # Only this validated in-process build may reach the renderer. No cached slide is reused.
            if media.digest(path)!=changes["deck_sha256"]:raise ValueError("deck changed before export")
            if media.digest(args.plan)!=run["plan_sha256"] or request!=load(args.plan):
                raise ValueError("plan changed before export")
            if originals!=capture(root,work,plan) or case!=(load(root/"case.json") if (root/"case.json").is_file() else {}):
                raise ValueError("inputs changed before export")
            run["preflight_s"]=round(time.monotonic()-t,3)
            preflight(work,issues,warnings,narrative,advice,stage="native_verified",
                      plan_sha256=run["plan_sha256"],deck_sha256=changes["deck_sha256"])
        r=collect("render",lambda:render.export(path,out,pdf=args.pdf))
        alignment=collect("page-map",lambda:paper_map.reconcile(plan,narrative,changes,struct,r,data,diagrams))
        deliver(plan,out,r)
        refs=links(plan,src,changes,struct,r,narrative,data,alignment)
        result.update({k:v for k,v in bind(plan.get("result",{}),refs).items() if k not in ("status","case_id")})
        result.setdefault("main_result",{"presentation":refs["$deck"],"slides":len(changes["pages"]),
                                         "notes":refs["$notes"],"pdf":refs["$pdf"],"previews":r.get("contact")})
        result.setdefault("sources",src.get("pages",[]))
        result.setdefault("changes","changes.json")
        result.setdefault("uncertainty",plan.get("uncertainty",[x["uncertainty"] for x in plan["slides"] if x.get("uncertainty")]))
        run["artifacts"]={p.relative_to(out).as_posix():media.digest(p) for p in sorted(out.rglob("*"))
                          if p.is_file() and p.name not in ("result.json","run.json","review.json","final-check.json")}
        run["review"]="Review all previews, source meaning, slide order and exact original contract before finalizing."
        if not issues: result["status"]="needs_review"
    except Exception as exc:
        issues.append(f"processing failed: {type(exc).__name__}: {exc}")
        if one_pass and "preflight_s" not in run:
            preflight(work,issues,warnings,narrative,advice,stage="blocked")
    missing=[k for k in required(case.get("output_contract")) if k and (k not in result or result[k] is None or result[k]=="")]
    if missing:
        issues.append("complete original output_contract fields: "+", ".join(missing))
        result["status"]="partial"
    run["elapsed_s"]=round(time.monotonic()-t,2)
    write(out/"run.json",run)
    result.setdefault("verification",{"report":"run.json","issues":issues,"warnings":warnings})
    write(out/"result.json",result)
    if not issues:
        from finish import sheet
        write(out/"review.json",sheet(out))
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
