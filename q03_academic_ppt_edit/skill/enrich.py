"""Optional checks and plan expansion. The original commands remain available unchanged."""
import argparse
import importlib
import json
import sys
import tempfile
from pathlib import Path
import anchor, data_link, deck, media, revision

ENABLED = "scope9 table9 protect9 delta9 locate9".split()


def require(test, msg):
    if not test:
        raise ValueError(msg)


def prepare(root, plan, report):
    edits = plan.get("edits", [])
    if any("page_title" in op for op in edits) or "retired" in plan:
        require("locate9" in ENABLED, "title lookup and retired require locate9")
        plan, report["title_lookup"] = importlib.import_module("locate9").expand(root, plan)
    if any(op.get("op") == "sync_column" for op in edits):
        require("table9" in ENABLED, "sync_column requires table9")
        plan = importlib.import_module("table9").expand(root, plan)
        report["synced"] = [op["source_value"] for op in plan["edits"] if "source_value" in op]
    if "deltas" in plan or "{{delta:" in json.dumps(plan):
        require("delta9" in ENABLED, "delta placeholders require delta9")
        plan, report["comparisons"] = importlib.import_module("delta9").expand(root, plan)
    if "scope9" in ENABLED:
        record(report, "claims", importlib.import_module("scope9").audit(root, plan))
    return plan


def record(report, key, item):
    report[key] = item
    for name in ("issues", "warnings"):
        report[name].extend(item.get(name, []))


def inspect(root, plan, path, report):
    report["pptx_sha256"] = media.digest(path)
    if "protect9" in ENABLED and "edits" in plan:
        original = media.source(root, plan["starter"])
        require(media.digest(original) == plan["starter_sha256"], "starter hash mismatch")
        record(report, "protected", importlib.import_module("protect9").compare(
            original, path, revision.scope(plan)))
    if "retired" in plan:
        record(report, "withdrawn", importlib.import_module("locate9").check(path, plan["retired"]))


def run(args, report):
    root, work, out = args.root, args.work, args.out
    target = work/"expanded.json"
    require(args.plan != target, "do not replace the source plan")
    report["input_plan_sha256"] = media.digest(args.plan)
    plan = prepare(root, deck.load(args.plan), report)
    if report["issues"]:
        return 1
    if args.mode == "check":
        require(target.is_file() and deck.load(target) == plan, "changed plan or data since produce")
    else:
        require(not target.exists(), "use a fresh work directory per lint or produce")
        with target.open("x", encoding="utf8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2, allow_nan=False)
    report["expanded_sha256"] = media.digest(target)
    args.plan = target
    if args.mode == "check":
        inspect(root, plan, out/"deck.pptx", report)
        if report["issues"]:
            return 1
    rc = deck.main(args)
    report["base_exit"] = rc
    if args.mode == "lint":
        record(report, "preflight", deck.load(work/"preflight.json"))
        if not rc and ("retired" in plan or ("protect9" in ENABLED and "edits" in plan)):
            # Keep temporary writes confined to work. Verify the actual native parts.
            resolved = anchor.resolve(plan, root)
            expanded, prep = data_link.expand(resolved, root)
            require(not prep["issues"], str(prep["issues"]))
            with tempfile.TemporaryDirectory(dir=work) as d:
                draft = Path(d)/"deck.pptx"
                if "edits" in expanded:
                    revision.apply(expanded, root, work, draft)
                else:
                    deck.construct(expanded, root, work, Path(d), {}, report["issues"], report["warnings"])
                inspect(root, plan, draft, report)
    else:
        if args.mode == "produce" and (out/"deck.pptx").is_file():
            inspect(root, plan, out/"deck.pptx", report)
        if (out/"run.json").is_file():
            runlog = deck.load(out/"run.json")
            report["issues"].extend(runlog.get("issues", []))
        elif rc:
            report["issues"].extend(deck.load(work/"preflight.json").get("issues", []))
        if args.before_pdf:
            import versions
            require("edits" in plan and args.mode=="check" and args.pdf, "pair both exports for a scoped edit")
            pair = versions.compare(media.source(root, plan["starter"]), out/"deck.pptx",
                                    allowed=revision.scope(plan), before_pdf=args.before_pdf, after_pdf=args.pdf)
            visible = {op["page"] for op in plan["edits"] if op["op"] != "notes"}
            for page in pair["pages"]:
                if page["page"] not in visible and "visual" in page["changes"]:
                    pair["issues"].append(f"p{page['page']} unexpected visual change")
            record(report, "paired_render", pair)
    return int(bool(rc or report["issues"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("lint", "produce", "check"))
    for key, default in dict(root="/input", work="/app/work", out="/app/output",
                             plan="/app/work/plan.json", pdf=None, before_pdf=None).items():
        parser.add_argument("--"+key.replace("_", "-"), type=Path, default=default)
    args = parser.parse_args()
    for name in ("root", "work", "out", "plan"):
        setattr(args, name, getattr(args, name).resolve())
    dirs = (args.work, args.out, args.root)
    require(not any(x.is_relative_to(y) for i,x in enumerate(dirs) for j,y in enumerate(dirs) if i != j),
            "input, work and output must be separate")
    require(args.mode=="check" or not (args.pdf or args.before_pdf), "supply PDFs only for check")
    args.work.mkdir(parents=True, exist_ok=True)
    audit = args.work/("enhanced-check.json" if args.mode == "check" else "enhanced.json")
    report = dict(features=ENABLED, issues=[], warnings=[], mode=args.mode)
    with audit.open("x", encoding="utf8") as f:
        try:
            if "delta9" in ENABLED:
                from delta9 import exact_cells
                with exact_cells(report):
                    rc = run(args, report)
            else:
                rc = run(args, report)
        except Exception as ex:
            rc = 1
            report["issues"].append(f"{type(ex).__name__}: {ex}")
        report["exit"] = rc
        report["stage"] = "blocked_or_partial" if rc else ("preflight" if args.mode=="lint" else "needs_review")
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
    print(json.dumps(dict(report=str(audit), stage=report["stage"], issues=report["issues"][:6]), ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
