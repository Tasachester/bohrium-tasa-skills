"""Compare two same-input build/export directories and save page-level difference evidence.

This is a local paired-delivery diagnostic. It does not impersonate the official
base-agent control, infer a score, or treat every changed page as a rework page.
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path


def _load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {} if default is None else default


def _fold(text):
    return "".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _deck(path):
    from pptx import Presentation
    prs = Presentation(str(path))
    pages = []
    def walk(shapes):
        for s in shapes:
            yield s
            if hasattr(s, "shapes"):
                yield from walk(s.shapes)
    for i, slide in enumerate(prs.slides, 1):
        texts, charts, tables, pics = [], 0, 0, 0
        values=[]
        for s in walk(slide.shapes):
            if s.has_text_frame and s.text.strip():
                texts.append(s.text)
            if s.has_table:
                tables += 1
                texts.extend(c.text for c in s.table.iter_cells() if c.text.strip())
            if s.has_chart:
                charts += 1
                values.append([(ser.name, list(ser.values)) for ser in s.chart.series])
            if s._element.tag.endswith("}pic"):
                pics += 1
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide and slide.notes_slide.notes_text_frame else ""
        pages.append(dict(page=i,chart_values=values,layout=str(slide.slide_layout.part.partname), text="\n".join(texts), notes=notes, charts=charts, tables=tables, pictures=pics))
    return pages


def _summary(out):
    out = Path(out).resolve()
    run = _load(out/"run.json")
    render = _load(out/"render.json")
    data = _load(out/"data.json")
    structure = _load(out/"structure.json")
    evidence = _load(out/"evidence.json")
    narrative = _load(out/"narrative.json")
    readability = _load(out/"readability.json")
    contract = _load(out/"contract-report.json")
    result = _load(out/"result.json")
    report_counts = {}
    for key, doc in (("run", run), ("render", render), ("data", data), ("structure", structure),
                     ("evidence", evidence), ("narrative", narrative), ("readability", readability),
                     ("contract", contract)):
        if doc:
            report_counts[key] = dict(issues=len(doc.get("issues", doc.get("errors", []))),
                                      warnings=len(doc.get("warnings", [])))
    return dict(
        path=str(out), result_status=result.get("status"),
        report_counts=report_counts,
        total_issues=len(run.get("issues",[]))+len(contract.get("errors",[])) if run else None,
        total_warnings=len(run.get("warnings",[]))+len(contract.get("warnings",[])) if run else None,
        artifacts=len([p for p in out.rglob("*") if p.is_file()]) if out.is_dir() else 0,
        contract_status=contract.get("status") if contract else None,
        narrative_status=narrative.get("status") if narrative else None,
        readability_status=readability.get("status") if readability else None,
        renderer=render.get("renderer") if render else None,
        pdf_sha256=render.get("pdf_sha256") if render else None,
    )


def compare(baseline_out, candidate_out, *, baseline_seconds=None, candidate_seconds=None):
    left, right = Path(baseline_out).resolve(), Path(candidate_out).resolve()
    left_deck, right_deck = left/"deck.pptx", right/"deck.pptx"
    a_pages = _deck(left_deck) if left_deck.is_file() else []
    b_pages = _deck(right_deck) if right_deck.is_file() else []
    diffs = []
    for i in range(max(len(a_pages), len(b_pages))):
        a = a_pages[i] if i < len(a_pages) else None
        b = b_pages[i] if i < len(b_pages) else None
        left_text = _fold(a["text"]) if a else ""
        right_text = _fold(b["text"]) if b else ""
        left_notes = _fold(a["notes"]) if a else ""
        right_notes = _fold(b["notes"]) if b else ""
        diffs.append(dict(
            page=i+1,
            only_baseline=a is not None and b is None,
            only_candidate=b is not None and a is None,
            chart_data_changed=(a or {}).get("chart_values")!=(b or {}).get("chart_values"),
            layout_changed=(a or {}).get("layout")!=(b or {}).get("layout"),
            visible_text_changed=left_text != right_text,
            notes_changed=left_notes != right_notes,
            baseline_objects=None if not a else dict(charts=a["charts"], tables=a["tables"], pictures=a["pictures"]),
            candidate_objects=None if not b else dict(charts=b["charts"], tables=b["tables"], pictures=b["pictures"]),
        ))
    base, cand = _summary(left), _summary(right)
    inputs=[_load(o/"changes.json").get("inputs") for o in (left,right)]
    same=bool(inputs[0] and inputs[0]==inputs[1] and "case.json" in inputs[0])
    engines=[base["renderer"],cand["renderer"]]
    comparable=bool(same and all(engines) and engines[0]==engines[1] and not engines[0].startswith("supplied") and a_pages and b_pages and base["pdf_sha256"] and cand["pdf_sha256"])
    timing = None
    if baseline_seconds is not None or candidate_seconds is not None:
        timing = dict(baseline_seconds=baseline_seconds, candidate_seconds=candidate_seconds)
        import math
        if comparable and all(isinstance(t,(int,float)) and math.isfinite(t) and t>0 for t in (baseline_seconds,candidate_seconds)):
            timing["delta_seconds"] = round(candidate_seconds - baseline_seconds, 4)
            timing["saved_pct"] = round((baseline_seconds - candidate_seconds) / baseline_seconds * 100, 2)
    changed_visible = [x["page"] for x in diffs if x["visible_text_changed"]]
    changed_notes = [x["page"] for x in diffs if x["notes_changed"]]
    return dict(
        schema="paired-delivery-gain/v1",
        baseline=base, candidate=cand,
        same_recorded_inputs=same, comparable_export=comparable,
        delta={k:cand[k]-base[k] for k in ("total_issues","total_warnings","artifacts")
               if comparable and None not in (cand[k],base[k])},
        pages=diffs, pages_visible_changed=changed_visible, pages_notes_changed=changed_notes,
        timing=timing,
        limits=(
            "Paired local delivery diagnostic only. A changed page is not automatically a rework page or a quality gain. "
            "Official usage gain needs same-input base-agent vs Skill-agent runs, page-level manual grading and comparable timing."
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline-seconds", type=float)
    parser.add_argument("--candidate-seconds", type=float)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    report = compare(args.baseline, args.candidate, baseline_seconds=args.baseline_seconds,
                     candidate_seconds=args.candidate_seconds)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
