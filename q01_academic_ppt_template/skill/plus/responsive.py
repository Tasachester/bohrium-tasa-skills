"""Capacity-aware layout planning for dense titles, shared columns and multi-panel pages.

Enable with plan-level or page-level ``"responsive_layout": true``. The solver only
adds geometry choices (body_fraction and explicit panel boxes) while preserving the
chosen template, placeholders, content, captions, fonts and scientific text.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path


def _overlap(a, b):
    x, y, w, h = a
    u, v, m, n = b
    return max(0, min(x + w, u + m) - max(x, u)) * max(0, min(y + h, v + n) - max(y, v))


def _size(style, role):
    value = style.get(role, {"title": [32, 30, 28, 26, 24], "body": [22, 20, 18],
                            "caption": [15, 14], "footer": [12]}[role])
    return value if isinstance(value, (int, float)) else value[0]


def _image_aspect(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width / im.height
    except Exception:
        return 1.5


def _panel_need(spec, root, work, style):
    """Return drawing aspect and table minimum dimensions; captions are added later."""
    if "table" in spec:
        from r1A import width
        grid = spec.get("table", [])
        if not grid or not grid[0]:
            return dict(kind="table", aspect=1.6, min_w=120, min_h=60, caption=spec.get("caption", ""))
        size = spec.get("pt", 16)
        needed_w = sum(max(width(v, size) for v in col) + 14 for col in zip(*grid))
        needed_h = len(grid) * size * 1.48 + 8
        return dict(kind="table", aspect=needed_w / max(1, needed_h), min_w=needed_w,
                    min_h=needed_h, caption=spec.get("caption", ""))
    if "series" in spec or "chart" in str(spec.get("kind", "")):
        return dict(kind="chart", aspect=1.65, min_w=150, min_h=90, caption=spec.get("caption", ""))
    rel = spec.get("file", "")
    aspect = 1.5
    if rel and not str(rel).startswith("@"):
        try:
            from media import source
            path = source(root, rel)
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}:
                crop = spec.get("crop", [0, 0, 1, 1])
                aspect = (crop[2] - crop[0]) * _image_aspect(path) / max(1e-9, crop[3] - crop[1])
        except Exception:
            pass
    return dict(kind="picture", aspect=max(.05, min(20, aspect)), min_w=84, min_h=54,
                caption=spec.get("caption", ""), ppi_check=True)


def _caption_height(panel, width, height, style):
    if not panel.get("caption"):
        return 0
    from typography import adjust_caption
    return adjust_caption(dict(caption=panel["caption"]), width, height, style)


def _score_box(need, box, style):
    x, y, w, h = box
    cap = _caption_height(need, w, h, style)
    draw_h = h - cap
    if w < 30 or draw_h < 30:
        return None
    if need["kind"] == "table":
        fit_w = min(1.0, w / max(1, need["min_w"]))
        fit_h = min(1.0, draw_h / max(1, need["min_h"]))
        if fit_w < 1 or fit_h < 1:
            # Keep an explicit penalty so an infeasible grid never beats a feasible one.
            return 0.02 * fit_w * fit_h
        # Small tables gain from readable expansion, but extreme empty columns are penalized.
        density = min(1.0, (need["min_w"] * need["min_h"]) / max(1, w * draw_h))
        return 0.72 + 0.22 * (w / max(w, need["min_w"])) * (draw_h / max(draw_h, need["min_h"])) - 0.12 * density
    aspect = need["aspect"]
    draw_w = min(w, draw_h * aspect)
    used_h = draw_w / aspect
    coverage = (draw_w * used_h) / max(1, w * draw_h)
    cap_penalty = cap / max(1, h) * .25
    return coverage - cap_penalty + (0.08 if abs(math.log(max(.01, (w / max(1, draw_h)) / aspect))) < .35 else 0)


def _candidate_boxes(kind, n, area, gap, hero=None):
    x, y, w, h = area
    if kind == "grid":
        cols = hero
        rows = math.ceil(n / cols)
        cw, rh = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
        boxes = []
        for i in range(n):
            row, col = divmod(i, cols)
            left = x + col * (cw + gap)
            top = y + row * (rh + gap)
            if row == rows - 1 and n % cols:
                # Center a short final row instead of leaving a lopsided hole.
                count = n % cols
                total = count * cw + (count - 1) * gap
                left = x + (w - total) / 2 + col * (cw + gap)
            boxes.append([round(left, 2), round(top, 2), round(cw, 2), round(rh, 2)])
        return boxes
    if kind == "hero-left" and n >= 3:
        hw = (w - gap) * hero
        sw = w - gap - hw
        boxes = [[round(x, 2), round(y, 2), round(hw, 2), round(h, 2)]]
        rest = n - 1
        sh = (h - gap * (rest - 1)) / rest
        for i in range(rest):
            boxes.append([round(x + hw + gap, 2), round(y + i * (sh + gap), 2), round(sw, 2), round(sh, 2)])
        return boxes
    if kind == "hero-top" and n >= 3:
        hh = (h - gap) * hero
        bw = (w - gap * (n - 2)) / (n - 1)
        boxes = [[round(x, 2), round(y, 2), round(w, 2), round(hh, 2)]]
        for i in range(n - 1):
            boxes.append([round(x + i * (bw + gap), 2), round(y + hh + gap, 2), round(bw, 2), round(h - hh - gap, 2)])
        return boxes
    return None


def arrange(panels, area, gap, style, root, obstacles=()):
    """Choose the best non-overlapping panel geometry for 2–6 visuals."""
    n = len(panels)
    if not 2 <= n <= 6:
        raise ValueError("responsive panel solver supports 2 to 6 visuals")
    needs = [_panel_need(p, root, None, style) for p in panels]
    candidates = []
    for cols in range(1, n + 1):
        boxes = _candidate_boxes("grid", n, area, gap, hero=cols)
        candidates.append(dict(name=f"grid-{cols}", boxes=boxes))
    for frac in (.45, .55, .62):
        candidates.append(dict(name=f"hero-left-{frac}", boxes=_candidate_boxes("hero-left", n, area, gap, hero=frac)))
        candidates.append(dict(name=f"hero-top-{frac}", boxes=_candidate_boxes("hero-top", n, area, gap, hero=frac)))
    ranked = []
    for candidate in candidates:
        boxes = candidate["boxes"]
        if not boxes or any(box[2] < 36 or box[3] < 40 for box in boxes):
            continue
        collision = sum(_overlap(box, obstacle) for box in boxes for obstacle in obstacles)
        if collision > 2:
            continue
        scores = [_score_box(need, box, style) for need, box in zip(needs, boxes)]
        if any(score is None for score in scores):
            continue
        # Worst-panel quality dominates; total area coverage breaks ties.
        objective = min(scores) * .68 + (sum(scores) / n) * .32
        ranked.append((objective, candidate["name"], boxes, scores,
                       round(sum((b[2] * b[3] for b in boxes), 0) / max(1, area[2] * area[3]), 4)))
    if not ranked:
        return None
    best = max(ranked, key=lambda row: (row[0], -row[4]))
    return dict(layout=best[1], boxes=best[2], objective=round(best[0], 4),
                panel_scores=[round(x, 4) for x in best[3]], area_coverage=best[4],
                gaps_pt=gap)


def _template_context(root, row, plan):
    import template, media
    from layout import bounds, measure
    path = media.source(root, plan["template"])
    prs = template.open_deck(path)
    layouts = [l for m in prs.slide_masters for l in m.slide_layouts]
    if type(row.get("layout")) is not int or not 0 <= row["layout"] < len(layouts):
        raise ValueError("responsive layout requires an assigned integer layout")
    layout = layouts[row["layout"]]
    W, H = prs.slide_width / 12700, prs.slide_height / 12700
    slots = []
    for ph in layout.placeholders:
        b = bounds(ph)
        if b:
            slots.append(dict(idx=ph.placeholder_format.idx,
                              type=str(ph.placeholder_format.type).split()[0], box=b))
    obstacles = []
    for master in (layout.slide_master, layout):
        for shape in master.shapes:
            if shape.is_placeholder:
                continue
            b = bounds(shape)
            if b and b[2] * b[3] < W * H * .12:
                obstacles.append(b)
    title = next((s for s in slots if s["type"] in ("TITLE", "CENTER_TITLE")), None)
    body_idx = row.get("slots", {}).get("body")
    body = next((s for s in slots if s["idx"] == body_idx), None)
    if body is None:
        body = max((s for s in slots if s["type"] in ("BODY", "OBJECT", "SUBTITLE")),
                   key=lambda s: s["box"][2] * s["box"][3], default=None)
    content = [s["box"] for s in slots if s["type"] not in ("DATE", "FOOTER", "SLIDE_NUMBER", "TITLE", "CENTER_TITLE")]
    return prs, layout, W, H, slots, obstacles, title, body, content


def _shared_fraction(row, plan, root, style, ctx):
    _, _, W, H, slots, obstacles, title, body, content = ctx
    fig = row["figure"]
    if not body or not content:
        return None, None
    area = list(body["box"])
    if "title" in row.get("boxes", {}):
        title_box = row["boxes"]["title"]
    else:
        title_box = title["box"] if title else [.055 * W, .04 * H, .89 * W, .145 * H]
    if area[1] < title_box[1] + title_box[3]:
        area[1] = title_box[1] + title_box[3] + .012 * H
        area[3] = body["box"][1] + body["box"][3] - area[1]
    if area[3] < 80 or area[2] < 120:
        return None, None
    from layout import measure
    lines = row.get("body", [])
    if isinstance(lines, str):
        lines = [lines]
    pt = _size(style, "body")
    panel = _panel_need(fig, root, None, style)
    gap = .02 * W
    trials = []
    for frac in (.28, .32, .36, .38, .42, .46, .50, .54, .58, .62, .66):
        bw = (area[2] - gap) * frac
        fw = area[2] - gap - bw
        needed = measure(lines, [area[0], area[1], bw, area[3]], pt, True)
        body_ok = needed <= area[3]
        if panel["kind"] == "table":
            visual_ok = fw >= panel["min_w"] and area[3] - _caption_height(panel, fw, area[3], style) >= panel["min_h"]
            visual_score = min(1, fw / max(1, panel["min_w"])) * min(1, (area[3] - _caption_height(panel, fw, area[3], style)) / max(1, panel["min_h"]))
        else:
            visual_score = _score_box(panel, [area[0] + bw + gap, area[1], fw, area[3]], style) or 0
            visual_ok = visual_score >= .35
        clearance = area[3] - needed
        trials.append(dict(fraction=frac, body_needed_pt=round(needed, 2), body_clearance_pt=round(clearance, 2),
                           body_fits=body_ok, visual_fits=visual_ok, visual_score=round(visual_score, 4),
                           body_box=[round(area[0], 2), round(area[1], 2), round(bw, 2), round(area[3], 2)],
                           figure_box=[round(area[0] + bw + gap, 2), round(area[1], 2), round(fw, 2), round(area[3], 2)]))
    feasible = [x for x in trials if x["body_fits"] and x["visual_fits"]]
    if feasible:
        # Prefer a balanced split with visual legibility and positive body clearance.
        best = max(feasible, key=lambda x: x["visual_score"] * .55 +
                   min(1, x["body_clearance_pt"] / max(1, area[3])) * .45)
        return best, trials
    return None, trials


def enhance(plan, root):
    """Return a copied plan with geometry additions and a diagnostic report."""
    root = Path(root).resolve()
    plan = copy.deepcopy(plan)
    report = dict(
        schema="responsive-layout-report/v1", issues=[], warnings=[], pages=[],
        limits="Geometry is an estimate. Inspect exported pages for actual wrapping, fonts and figure legibility.",
    )
    def enabled(row):
        return row.get("responsive_layout", plan.get("responsive_layout", True))

    if not any(enabled(row) for row in plan.get("slides", [])):
        report["status"] = "disabled"
        report["warnings"].append("set responsive_layout=true to enable capacity-aware geometry")
        return plan, report
    for page, row in enumerate(plan.get("slides", []), 1):
        if not enabled(row):
            continue
        figs = ([row["figure"]] if row.get("figure") else []) + row.get("extra_figures", [])
        info = dict(page=page, figures=len(figs), action="none", warnings=[])
        report["pages"].append(info)
        style = {**plan.get("style", {}), **row.get("style", {})}
        try:
            ctx = _template_context(root, row, plan)
        except Exception as exc:
            report["issues"].append(f"p{page}: {exc}")
            info["warnings"].append(str(exc))
            continue
        _, layout, W, H, slots, obstacles, title, body, content = ctx
        assigned=row.get("slots",{})
        if ("body_fraction" in row or "body_fraction" in plan or
                any(k.startswith("figure") for k in assigned)):
            info["action"]="preserve-explicit"
            continue
        if len(figs)==1 and body and any(slot["idx"]!=body["idx"] and
                slot["type"] in ("OBJECT", "TABLE" if "table" in figs[0] else "CHART" if "series" in figs[0] else "PICTURE")
                for slot in slots):
            info["action"]="preserve-native-slots"
            continue
        if len(figs) == 1 and row.get("body") and not row.get("boxes") and not figs[0].get("box"):
            best, trials = _shared_fraction(row, plan, root, style, ctx)
            info["trials"] = trials
            if best:
                row["body_fraction"] = best["fraction"]
                info.update(action="shared-fraction", selected=best)
            else:
                report["warnings"].append(f"p{page}: no shared text/figure fraction satisfies the conservative estimate")
            continue
        if len(figs) < 2 or row.get("boxes") or any(f.get("box") for f in figs):
            info["action"] = "preserve-explicit"
            continue
        # Skip when the template already provides a distinct native slot for every visual.
        used = {v for v in row.get("slots", {}).values() if type(v) is int}
        compatible = []
        for fig in figs:
            typ = "TABLE" if "table" in fig else "CHART" if "series" in fig else "PICTURE"
            pool = [s for s in slots if s["idx"] not in used and s["type"] in {typ, "OBJECT", "BITMAP"}]
            if not pool:
                compatible = []
                break
            pick = max(pool, key=lambda s: s["box"][2] * s["box"][3])
            compatible.append(pick)
            used.add(pick["idx"])
        if compatible and len(compatible) == len(figs):
            info["action"] = "preserve-native-slots"
            info["slots"] = [s["idx"] for s in compatible]
            continue
        # Start below the title (and body, if a separate body box exists above the visuals).
        title_box = row.get("boxes", {}).get("title") or (title["box"] if title else [.055 * W, .04 * H, .89 * W, .145 * H])
        left = title_box[0]
        right = title_box[0] + title_box[2]
        top = title_box[1] + title_box[3] + .015 * H
        bottom = .93 * H
        # Respect content slots when they provide a more precise footer boundary.
        for b in content:
            if b[3] < H * .12 and b[1] > H * .7:
                bottom = min(bottom, b[1] - .006 * H)
        if row.get("body"):
            from layout import measure
            lines = row.get("body", [])
            if isinstance(lines, str):
                lines = [lines]
            bpt = _size(style, "body")
            body_b = (body["box"] if body else [left, top, right - left, bottom - top])
            need_h = measure(lines, body_b, bpt, True)
            proposed_body = [round(left, 2), round(top, 2), round(right - left, 2), round(min(need_h + 6, (bottom - top) * .42), 2)]
            if proposed_body[3] < 28:
                report["warnings"].append(f"p{page}: body cannot be placed above multi-panel grid")
                continue
            row.setdefault("boxes", {})["body"] = proposed_body
            top = proposed_body[1] + proposed_body[3] + .012 * H
        area = [left, top, right - left, bottom - top]
        iw = right - left
        gap = max(8.0, min(.018 * iw, 18.0))
        result = arrange(figs, area, gap, style, root, obstacles)
        if not result:
            report["warnings"].append(f"p{page}: no collision-free responsive panel grid found; keep existing layout")
            continue
        row["boxes"] = row.setdefault("boxes", {})
        row["boxes"]["figure"] = [round(area[0], 2), round(area[1], 2), round(area[2], 2), round(area[3], 2)]
        for fig, box in zip(figs, result["boxes"]):
            fig["box"] = box
        row["responsive_solver"] = result
        info.update(action="arranged", selected=result)
        report["warnings"].extend(f"p{page}: {msg}" for msg in ([] if not result else []))
        if any(score < .35 for score in result["panel_scores"]):
            report["warnings"].append(f"p{page}: at least one panel has low predicted fit; inspect captions/labels")
    report["status"] = "blocked" if report["issues"] else "adjusted" if any(
        p["action"] in ("arranged", "shared-fraction") for p in report["pages"]) else "unchanged"
    return plan, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write enhanced plan JSON")
    parser.add_argument("--report", type=Path, help="write responsive report JSON")
    args = parser.parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    enhanced, report = enhance(plan, args.root)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(enhanced, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
