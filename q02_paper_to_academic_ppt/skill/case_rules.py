"""Structured input limits only; task prose and qualitative audience requirements need review."""
import math


def enforce(plan, case):
    if plan.get("case_id") is not None and case.get("case_id") is not None and plan["case_id"]!=case["case_id"]:
        raise ValueError("plan.case_id does not match source case_id")
    rows = plan["slides"]
    durations = [row.get("seconds") for row in rows]
    if not rows or any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in durations):
        raise ValueError("assign positive finite speaking seconds on each page")
    total = sum(durations)
    scopes = [("case", case)]
    if isinstance(case.get("constraints"), dict):
        scopes.append(("case.constraints", case["constraints"]))
    if "allowed_pages" in plan and "edits" not in plan:
        raise ValueError("plan.allowed_pages requires scoped edits")
    for prefix, scope in scopes:
        if isinstance(scope.get("audience"),str) and scope["audience"].strip():
            def key(x):return " ".join(str(x).casefold().split())
            if key(scope["audience"])!=key(plan.get("audience","")):
                raise ValueError(f"copy the specified audience from {prefix}.audience")
        for key in ("slide_count", "min_slides", "max_slides", "max_slide_count"):
            k = scope.get(key)
            if type(k) is not int:
                continue
            if ((key == "slide_count" and len(rows) != k)
                or (key == "min_slides" and len(rows) < k)
                or (key.startswith("max") and len(rows) > k)):
                raise ValueError(f"{len(rows)} slides violate {prefix}.{key}={k}")
        for key, scale in (("seconds", 1), ("duration_seconds", 1), ("duration_minutes", 60),("max_seconds",1),("max_minutes",60)):
            limit = scope.get(key)
            if type(limit) in (float, int) and total > limit * scale + 1e-6:
                raise ValueError(f"speaking time exceeds {prefix}.{key}={limit} ({total} s proposed)")
        for key in ("template", "starter"):
            rel = scope.get(key)
            if isinstance(rel, str) and rel.lower().endswith((".pptx", ".potx")):
                actual = plan.get(key, plan.get("starter") if key == "template" and "edits" in plan else None)
                if actual != rel:
                    raise ValueError(f"plan.{key} must match {prefix}.{key}={rel}")
        for key in ("allowed_shapes", "protected_shapes", "locked_shapes"):
            scopes_by_page = scope.get(key)
            if scopes_by_page is None:
                continue
            if not isinstance(scopes_by_page, dict):
                raise ValueError(f"expected page-to-shape-ID mapping in {prefix}.{key}")
            for page, ids in scopes_by_page.items():
                if (not isinstance(page,str) or not page.isdecimal() or str(int(page))!=page
                        or not 1<=int(page)<=len(rows) or not isinstance(ids,list)
                        or any(type(x) is not int or x<1 for x in ids)):
                    raise ValueError(f"invalid page or shape ID in {prefix}.{key}")
            if not scopes_by_page:
                continue
            if not plan.get("starter") or not plan.get("edits"):
                raise ValueError(f"{prefix}.{key} requires a scoped edit on the actual starter")
            for op in plan['edits']:
                if op.get('op')=='notes':
                    continue
                ids=scopes_by_page.get(str(op['page']),[])
                if (op.get('shape') in ids) != (key=='allowed_shapes'):
                    raise ValueError(f"p{op['page']} shape {op.get('shape')} violates {prefix}.{key}")
        for key in ("allowed_pages", "protected_pages", "locked_pages"):
            if key not in scope or scope[key] is None:
                continue
            ids = scope[key]
            if not isinstance(ids, list) or any(type(n) is not int or not 1 <= n <= len(rows) for n in ids):
                raise ValueError(f"need 1-based page numbers in {prefix}.{key}")
            if not ids and key != "allowed_pages":
                continue
            if not plan.get("starter") or not plan.get("edits"):
                raise ValueError(f"{prefix}.{key} requires a scoped edit on the actual starter, not a rebuild")
            for op in plan["edits"]:
                if (op["page"] in ids) != (key == "allowed_pages"):
                    raise ValueError(f"p{op['page']} violates {prefix}.{key}")
    if total > plan.get("seconds", total) + 1e-6 or len(rows) != plan.get("count", len(rows)):
        raise ValueError("reconcile planned page count and duration with plan.count and plan.seconds")
