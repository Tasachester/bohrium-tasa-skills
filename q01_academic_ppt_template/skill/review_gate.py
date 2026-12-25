"""Read-only delivery gate for an editable academic slide package.

This never edits the deck or result.json. It reports missing artifacts and
structural risks so the agent can repair the plan and rebuild in a fresh output.
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except Exception as exc:
        return None, f"cannot read {path.name}: {exc}"

def main(argv=None):
    ap=argparse.ArgumentParser(description="check a completed academic PPT output without modifying it")
    ap.add_argument("--out", default="/app/output", help="completed output directory")
    ap.add_argument("--work", default=None, help="optional work directory containing plan.json")
    ap.add_argument("--json", action="store_true", help="also write review-gate.json in the output directory")
    args=ap.parse_args(argv)
    out=Path(args.out).resolve()
    work=Path(args.work).resolve() if args.work else None
    checks=[]; blockers=[]; warnings=[]
    def check(name, ok, detail="", warn=False):
        row={"name":name,"ok":bool(ok),"detail":detail}
        checks.append(row)
        if not ok and warn: warnings.append(row)
        elif not ok: blockers.append(row)
    check("output directory", out.is_dir(), str(out))
    required=["result.json","deck.pptx"]
    for name in required: check(f"required {name}", (out/name).is_file(), str(out/name))
    check("speaker notes artifact", (out/"notes.md").is_file(), str(out/"notes.md"), warn=True)
    result={}
    if (out/"result.json").is_file():
        result,err=load_json(out/"result.json")
        check("result JSON", isinstance(result,dict), err or "object")
    else: result={}
    for key in ("case_id","status","uncertainty","deck","sources"):
        check(f"result field {key}", key in result, "present" if key in result else "missing")
    has_preview = "preview" in result or (isinstance(result.get("main_result"),dict) and bool(result["main_result"].get("previews") or result["main_result"].get("pdf")))
    check("result preview reference", has_preview, "present" if has_preview else "missing", warn=True)
    if isinstance(result,dict):
        status=result.get("status")
        check("honest status", status in {"ok","needs_review","partial","failed"}, repr(status))
        for key in ("deck",):
            value=result.get(key)
            check(f"result path {key}", isinstance(value,str) and not Path(value).is_absolute(), repr(value))
        if isinstance(result.get("main_result"),dict):
            for key in ("pdf","previews","notes"):
                if key in result["main_result"]:
                    value=result["main_result"].get(key)
                    check(f"main_result path {key}", isinstance(value,str) and not Path(value).is_absolute(), repr(value))
        for key in ("sources","uncertainty"):
            check(f"result nonempty {key}", bool(result.get(key)), "nonempty" if result.get(key) else "empty", warn=True)
    # A real PDF and at least one rendered PNG are required for visual checking.
    pdfs=list(out.glob("*.pdf")); pngs=list(out.glob("*.png")) + list((out/"pages").glob("*.png"))
    check("real PDF preview", bool(pdfs), ", ".join(p.name for p in pdfs[:4]))
    check("PNG preview", bool(pngs), f"{len(pngs)} PNG files", warn=True)
    # Read the editable deck when python-pptx is available.
    deck=out/"deck.pptx"
    slides=[]
    if deck.is_file():
        try:
            from pptx import Presentation
            pres=Presentation(str(deck)); slides=list(pres.slides)
            check("editable PPTX", True, f"{len(slides)} slides")
            for i,slide in enumerate(slides,1):
                texts=[]
                for shape in slide.shapes:
                    if getattr(shape,"has_text_frame",False):
                        texts.append(shape.text.strip())
                check(f"slide {i} title/text", bool(" ".join(texts)), "visible text present")
                has_notes=False
                try: has_notes=bool(slide.notes_slide.notes_text_frame.text.strip())
                except Exception: pass
                check(f"slide {i} speaker notes", has_notes, "notes present", warn=True)
        except Exception as exc:
            check("editable PPTX", False, str(exc))
    # Cross-check any generated structure/render ledgers with the deck.
    for name in ("structure.json","render.json","evidence.json","changes.json"):
        path=out/name
        if path.exists():
            obj,err=load_json(path)
            check(f"ledger {name} JSON", isinstance(obj,(dict,list)), err or "valid")
    structure=out/"structure.json"
    if structure.is_file() and slides:
        obj,err=load_json(structure)
        pages=obj.get("pages") if isinstance(obj,dict) else None
        if isinstance(pages,list): check("structure page count", len(pages)==len(slides), f"structure={len(pages)} deck={len(slides)}")
    # Reject accidental local absolute paths in text ledgers. Relative paths are reproducible.
    for path in out.glob("*.json"):
        try: txt=path.read_text(encoding="utf-8")
        except Exception: continue
        abs_hits=re.findall(r"(?:[A-Za-z]:\\|/app/|/home/|/Users/)[^\"\\n]+",txt)
        check(f"portable paths {path.name}", not abs_hits, "absolute path found" if abs_hits else "relative paths")
    review={"status":"passed" if not blockers else "blocked","out":str(out),"checks":checks,"warnings":warnings,"blockers":blockers}
    if args.json:
        (out/"review-gate.json").write_text(json.dumps(review,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(review,ensure_ascii=False,indent=2))
    return 0 if not blockers else 2

if __name__=="__main__": raise SystemExit(main())
