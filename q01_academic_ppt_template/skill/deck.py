"""One tool for discovery, editable migration and per-slide verification."""
import argparse, json, platform, sys, time
from pathlib import Path
from datetime import datetime, timezone
import evidence

def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))

def write(p,obj):
    tmp=p.with_suffix(".part")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False,default=str),encoding="utf-8")
    tmp.replace(p)

def scan(root,work):
    ix=evidence.index(root,work)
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

def required(contract):
    if isinstance(contract,list): return [k for k in contract if isinstance(k,str)]
    if not isinstance(contract,dict): return []
    for key in ("required","required_fields","fields"):
        if isinstance(contract.get(key),list):
            return [k if isinstance(k,str) else k.get("name") for k in contract[key] if isinstance(k,(str,dict))]
    if "properties" in contract: return []
    return list(contract)

def bind(value,refs):
    if isinstance(value,str) and value in refs: return refs[value]
    if isinstance(value,list): return [bind(v,refs) for v in value]
    if isinstance(value,dict): return {k:bind(v,refs) for k,v in value.items()}
    return value

def main(args):
    root,work,out=args.root.resolve(),args.work.resolve(),args.out.resolve()
    if root==out or root in out.parents or out==work:
        raise ValueError("keep input, work and output separate")
    work.mkdir(parents=True,exist_ok=True)
    if args.mode=="scan": return scan(root,work)
    out.mkdir(parents=True,exist_ok=True)
    path=out/"deck.pptx"
    if args.mode=="build" and (path.exists() or (out/"result.json").exists()):
        raise ValueError("use a fresh destination, keep the prior revision for comparison")
    t=time.monotonic()
    case=load(root/"case.json") if (root/"case.json").is_file() else {}
    plan=load(args.plan)
    issues,warnings=[],[]
    result=dict(case_id=case.get("case_id",case.get("id",plan.get("case_id"))),status="partial")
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
        src=collect("evidence",lambda:evidence.audit(plan,root,work))
        changes={}
        if args.mode=="build":
            write(out/"plan.json",plan)
            tpl=construct(plan,root,work,out,changes,issues,warnings)
            write(out/"build-checks.json",dict(issues=issues,warnings=warnings))
        else:
            tpl=media.source(root,plan["template"])
            changes=load(out/"changes.json")
            if plan!=load(out/"plan.json") or media.digest(path)!=changes["deck_sha256"] or media.digest(tpl)!=changes["template_sha256"]:
                raise ValueError("changed deck/plan/template; rebuild in fresh destination")
            old=load(out/"build-checks.json")
            for key,target in (("issues",issues),("warnings",warnings)):
                target.extend(v for v in old[key] if not v.startswith("evidence:"))
        if case.get("slide_count") and type(case["slide_count"])==int and len(changes["pages"])!=case["slide_count"]:
            issues.append("wrong number of slides for case.slide_count")
        if type(case.get("seconds")) in (int,float) and changes["seconds"]>case["seconds"]:
            issues.append("speaking time exceeds case.seconds")
        struct=collect("structure",lambda:template.audit(path,tpl,plan,changes))
        r=collect("render",lambda:render.export(path,out,pdf=args.pdf))
        refs={"$deck":path.name,"$pdf":r.get("pdf"),"$notes":"notes.md",
              "$evidence":src.get("pages",[]),"$changes":changes,"$layout":struct.get("pages",[]),
              "$render":r,"$previews":[x["preview"] for x in r["pages"] if "preview" in x],
              "$slides":plan["slides"]}
        result.update({k:v for k,v in bind(plan.get("result",{}),refs).items() if k not in ("status","case_id")})
        result.setdefault("main_result",{"presentation":"deck.pptx","slides":len(changes["pages"]),
                                         "notes":"notes.md","pdf":r.get("pdf"),"previews":r.get("contact")})
        result.setdefault("sources",src.get("pages",[]))
        result.setdefault("changes","changes.json")
        result.setdefault("uncertainty",plan.get("uncertainty",[]))
        run["artifacts"]={p.relative_to(out).as_posix():media.digest(p) for p in sorted(out.rglob("*"))
                          if p.is_file() and p.name not in ("result.json","run.json")}
        run["review"]="Review all previews, source meaning, slide order and exact original contract before finalizing."
        if not issues: result["status"]="needs_review"
    except Exception as exc:
        issues.append(f"processing failed: {type(exc).__name__}: {exc}")
    missing=[k for k in required(case.get("output_contract")) if k and (k not in result or result[k] is None or result[k]=="")]
    if missing:
        issues.append("complete original output_contract fields: "+", ".join(missing))
        result["status"]="partial"
    run["elapsed_s"]=round(time.monotonic()-t,2)
    write(out/"run.json",run)
    result.setdefault("verification",{"report":"run.json","issues":issues,"warnings":warnings})
    write(out/"result.json",result)
    print(json.dumps(dict(out=str(out),status=result["status"],issues=issues[:15],warnings=warnings[:10],
                          issue_count=len(issues),warning_count=len(warnings)),ensure_ascii=False,indent=1))
    return 1 if issues else 0

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["scan","build","check"])
    for key,default in dict(root="/input",work="/app/work",out="/app/output",
                            plan="/app/work/plan.json",pdf=None).items():
        p.add_argument("--"+key,type=Path,default=default)
    sys.exit(main(p.parse_args()))
