"""Finalize only after inspecting real slide previews and the source, with hash-bound observations."""
import argparse, json, sys
from pathlib import Path
from deck import load, write, required, links
from media import digest, source

from output_rules import check_result, schemas

def sheet(out):
    saved=load(out/"changes.json")
    render=load(out/"render.json")
    pages=[dict(page=e["page"],claim=e.get("claim") or e["title"],layout=e["layout"],
                preview=f"pages/{e['page']:03d}.png",observation="") for e in saved["pages"]]
    return dict(deck_sha256=render["pptx_sha256"],pdf_sha256=render.get("pdf_sha256"),
                export_record="",status="",pages=pages)


def compare(spec,actual,refs,path,bad):
    if isinstance(spec,str) and spec in refs:
        if actual!=refs[spec] or actual is None:bad.append(f"{path}: stale binding {spec}")
    elif isinstance(spec,dict):
        for k,v in spec.items():
            compare(v,actual.get(k) if isinstance(actual,dict) else None,refs,path+"."+k,bad)
    elif isinstance(spec,list):
        for i,v in enumerate(spec):
            compare(v,actual[i] if isinstance(actual,list) and i<len(actual) else None,refs,f"{path}[{i}]",bad)

def finish(root,out):
    case=load(root/"case.json")
    plan=load(out/"plan.json")
    run=load(out/"run.json")
    draft=load(out/"result.json")
    default=sheet(out)
    review=out/"review.json"
    if not review.exists():
        write(review,default)
        print("Inspect slides and fill observations, status and external export details in",review)
        return 1
    rec=load(review)
    bad=[]; manual=set()
    if plan.get("draft_only") and str(rec.get("status","")).casefold() not in ("partial","failed"):
        bad.append("automatic draft: review sources, revise plan, remove draft_only and rebuild before release")
    if draft.get("case_id")!=case.get("case_id",case.get("id")) or draft.get("case_id") is None:
        bad.append("case_id mismatch")
    if rec.get("status") in (None,"","needs_review"):bad.append("record final status in review.json")
    for key in ("deck_sha256","pdf_sha256"):
        if not default[key] or rec.get(key)!=default[key]:bad.append(f"stale {key}")
    if not default["pages"] or len(rec["pages"])!=len(default["pages"]):bad.append("review count")
    if len(default["pages"])!=len(load(out/"render.json").get("pages",[])):
        bad.append("one preview per reviewed page is required")
    for item in default["pages"]:
        if item["preview"] not in run.get("artifacts",{}):
            bad.append("missing preview: "+item["preview"])
    for got,want in zip(rec["pages"],default["pages"]):
        if any(got.get(k)!=v for k,v in want.items() if k!="observation") or not got.get("observation","").strip():
            bad.append(f"review incomplete or stale, page {want['page']}")
    observations=["".join(p.get("observation","").split()).casefold() for p in rec["pages"]]
    if len(observations)>1 and len(set(observations))==1:
        bad.append("record distinct page-specific observations after reviewing each preview")
    if load(out/"render.json").get("renderer","").startswith("supplied") and not rec.get("export_record","").strip():
        bad.append("identify the real export, software version and provenance")
    for name,h in run.get("artifacts",{}).items():
        if name in ("review.json","final-check.json"):continue
        try:
            if digest(source(out,name))!=h:bad.append("artifact changed: "+name)
        except (OSError, ValueError):
            bad.append("missing artifact: "+name)
    changes=load(out/"changes.json")
    refs=links(plan,load(out/"evidence.json"),changes,load(out/"structure.json"),
               load(out/"render.json"),load(out/"data.json"))
    compare(plan.get("result",{}),draft,refs,"result",bad)
    for key in ("$deck","$pdf","$notes"):
        if not refs[key] or refs[key] not in run["artifacts"]:bad.append("missing artifact "+key)
    originals={**changes["inputs"],plan["template"]:changes["template_sha256"]}
    if changes.get("starter"): originals[changes["starter"]["file"]]=changes["starter"]["sha256"]
    for s in load(out/"evidence.json")["pages"]:
        for e in s["evidence"]:
            if e.get("sha256"):originals[e["file"]]=e["sha256"]
    for f,h in originals.items():
        try:
            if digest(source(root,f))!=h:bad.append("input changed: "+f)
        except (OSError, ValueError):
            bad.append("missing input: "+f)
    bad.extend(x for x in run["issues"] if not x.startswith("complete original output_contract"))
    contract=case.get("output_contract",{})
    draft["status"]=rec.get("status")
    for spec in schemas(contract):
        if spec.get("additionalProperties") is False:
            keep=set(spec["properties"])|{"case_id"}
            draft={k:v for k,v in draft.items() if k in keep}
    try:
        manual.update(check_result(draft,contract,run["artifacts"]))
    except ValueError as error:
        bad.append(str(error))
    try:
        import contract_guard
        contract_report=contract_guard.audit(root,out,draft,case)
        contract_guard.write_report(out,contract_report)
        bad.extend(contract_report["errors"])
        manual.update(contract_report["manual"])
    except Exception as error:
        bad.append(f"strict contract audit failed: {type(error).__name__}: {error}")
    if not isinstance(contract,dict) or not any(s.get("properties") for s in schemas(contract)):
        manual.add("Free-form contract: review field meanings and paths")
    conflicts=run["warnings"]
    report=dict(issues=bad,manual=sorted(manual),warnings=conflicts,source_sha256=originals,
                review_sha256=digest(review),status="blocked" if bad else rec.get("status"))
    if bad and (out/"final-check.json").exists():
        # A failed recheck invalidates a previously released status.
        previous=load(out/"result.json")
        if "status" in previous:
            previous["status"]="partial"
            write(out/"result.json",previous)
    if not bad:
        write(out/"result.json",draft)
        report["result_sha256"]=digest(out/"result.json")
    write(out/"final-check.json",report)
    if "contract_report" in locals():
        contract_report["manifest"]=contract_guard.manifest(out)
        contract_report["result_sha256"]=digest(out/"result.json")
        contract_report["release"]=report["status"]
        contract_guard.write_report(out,contract_report)
    print(json.dumps({"issues":bad,"manual":sorted(manual),"written":not bad},ensure_ascii=False))
    return int(bool(bad))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",type=Path,default=Path("/input"))
    parser.add_argument("--out",type=Path,default=Path("/app/output"))
    parser.add_argument("--observations",type=Path,help="one real review observation per page, in order")
    args=parser.parse_args()
    try:
        if args.observations:
            path=args.out/'review.json'
            rec=load(path)
            if rec.get('status') or any(p.get('observation') for p in rec['pages']):
                raise ValueError("Existing review. Edit review.json explicitly and run without --observations.")
            if load(args.out/'plan.json').get('draft_only'):
                raise ValueError("Revise and rebuild the automatic draft before review.")
            lines=[line.strip() for line in args.observations.read_text('utf-8-sig').splitlines() if line.strip()]
            if len(lines)!=len(rec['pages']) or len(set(lines))!=len(lines):
                raise ValueError("Supply distinct observations for all pages")
            render=load(args.out/'render.json')
            if render.get('renderer','').startswith('supplied') and not render.get('office_receipt'):
                raise ValueError("Record provenance in review.json for externally supplied PDF")
            for page,text in zip(rec['pages'],lines):page['observation']=text
            rec.update(status='ok',export_record=json.dumps(render.get('office_receipt') or render.get('renderer')))
            write(path,rec)
        sys.exit(finish(args.root.resolve(),args.out.resolve()))
    except Exception as exc:
        print("Cannot finalize:",type(exc).__name__,exc)
        sys.exit(1)
