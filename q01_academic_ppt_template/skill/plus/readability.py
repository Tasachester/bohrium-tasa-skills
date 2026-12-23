"""Offline readability and accessibility audit for editable slides and exported PDFs.

Checks explicit colour contrast, small live text, picture/chart descriptions,
chart colour-only encoding, table readability, reading order and optional PDF
font/size signals. Unknown inherited values are counted, not guessed.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _lum(hex_color):
    h = str(hex_color).lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in rgb]
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def _contrast(a, b):
    x, y = sorted((_lum(a), _lum(b)))
    return round((y + .05) / (x + .05), 2)


THEME = {
    "TEXT_1": "dk1", "BACKGROUND_1": "lt1", "TEXT_2": "dk2", "BACKGROUND_2": "lt2",
    "ACCENT_1": "accent1", "ACCENT_2": "accent2", "ACCENT_3": "accent3", "ACCENT_4": "accent4",
    "ACCENT_5": "accent5", "ACCENT_6": "accent6", "HYPERLINK": "hlink", "FOLLOWED_HYPERLINK": "folHlink",
    "DARK_1": "dk1", "LIGHT_1": "lt1", "DARK_2": "dk2", "LIGHT_2": "lt2",
}


def _theme_colors(slide):
    try:
        import template
        colors = template._theme(slide.slide_layout.slide_master.part).get("colors", {})
        return {str(k): str(v).lstrip("#").upper()[-6:] for k, v in colors.items()
                if isinstance(v, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", v.lstrip("#"))}
    except Exception:
        return {}


def _color_rgb(color, theme):
    try:
        if color is None or color.type is None:
            return None
        rgb = color.rgb
        if rgb is not None:
            return str(rgb).upper()
    except (AttributeError, TypeError, ValueError, NotImplementedError):
        pass
    try:
        theme_color = color.theme_color
        if theme_color is not None:
            name = getattr(theme_color, "name", str(theme_color))
            return theme.get(THEME.get(name, name))
    except (AttributeError, TypeError, ValueError, NotImplementedError):
        pass
    return None


def _fill_rgb(fill, theme):
    try:
        if fill.type == 1:  # MSO_FILL.SOLID
            return _color_rgb(fill.fore_color, theme)
    except Exception:
        pass
    return None


def _slide_background(slide, theme):
    try:
        rgb = _fill_rgb(slide.background.fill, theme)
        if rgb:
            return rgb
    except Exception:
        pass
    try:
        rgb = _fill_rgb(slide.slide_layout.background.fill, theme)
        if rgb:
            return rgb
    except Exception:
        pass
    try:
        rgb = _fill_rgb(slide.slide_layout.slide_master.background.fill, theme)
        if rgb:
            return rgb
    except Exception:
        pass
    # Most Office themes pair TEXT_1 with a white/very light background.
    return theme.get("lt1") or "FFFFFF"


def _desc(shape):
    try:
        node = shape._element.xpath(".//p:cNvPr")[0]
        value = (node.get("descr") or node.get("title") or "").strip()
        if re.search(r"\.(?:png|jpe?g|gif|bmp|tiff?|webp|emf|wmf|svg)$", value, re.I):
            return ""
        if value.casefold() == str(getattr(shape, "name", "")).casefold():
            return ""
        return value
    except Exception:
        return ""


def _simple_theme_name(style):
    return getattr(style, "name", str(style))


def _is_title(shape):
    try:
        return shape.is_placeholder and "TITLE" in str(shape.placeholder_format.type).upper()
    except Exception:
        return False


def _audit_chart(chart, shape, add, theme):
    series = list(chart.series)
    if len(series) > 1:
        try:
            if not chart.has_legend:
                add("chart-legend", f"multi-series chart {shape.name!r} has no legend")
        except Exception:
            pass
    colors = []
    markers = []
    for s in series:
        col = None
        for accessor in (lambda: s.format.line.color, lambda: s.format.fill.fore_color,
                         lambda: s.marker.format.fill.fore_color, lambda: s.marker.format.line.color):
            try:
                col = _color_rgb(accessor(), theme)
                if col:
                    break
            except Exception:
                pass
        if col:
            colors.append(col)
        try:
            markers.append(_simple_theme_name(s.marker.style))
        except Exception:
            markers.append("UNKNOWN")
    color_only = False
    if len(colors) >= 2 and len(set(colors)) > 1:
        lums = [_lum(c) for c in colors]
        distinct_markers = len(set(markers)) >= len(colors) and len(set(markers)) > 1
        if max(lums) - min(lums) < .12 and not distinct_markers:
            color_only = True
    if color_only:
        add("chart-color-only",
            f"chart {shape.name!r} series differ mainly by hue/luminance; add distinct markers, line styles or labels")
    try:
        marker_names=[str(x.marker.style).split()[0] for x in series]
        distinct=len(set(marker_names))==len(series) and not set(marker_names)&{"NONE","AUTOMATIC","None"}
    except (ValueError,AttributeError,TypeError):
        distinct=False
    if len(series) > 1 and len(colors) < len(series) and not distinct:
        add("chart-color-review",
            f"chart {shape.name!r}: explicit series colours were found for {len(colors)}/{len(series)} series; inspect grayscale and colour-vision reliance")
    try:
        if chart.value_axis.has_title:
            axis_unit = chart.value_axis.axis_title.text_frame.text.strip()
        else:
            axis_unit = ""
        if not axis_unit:
            add("chart-axis-title", f"chart {shape.name!r} has no value-axis title/unit")
    except Exception:
        add("chart-axis-review", f"chart {shape.name!r}: inspect axis titles and units manually")
    return dict(series=len(series), legend=getattr(chart, "has_legend", None),
                colors=colors, markers=markers, color_only=color_only)


def _audit_table(shape, add, background, theme):
    small = 0
    bold_header = 0
    header_cells = 0
    right_numeric = 0
    numeric_cells = 0
    try:
        rows = list(shape.table.rows)
        for ri, row in enumerate(rows):
            for ci, cell in enumerate(row.cells):
                cell_bg = _fill_rgb(cell.fill, theme) or background
                text = cell.text.strip()
                for p in cell.text_frame.paragraphs:
                    for run in p.runs:
                        if run.font.size and run.font.size.pt < 10:
                            small += 1
                        color = _color_rgb(run.font.color, theme) or _color_rgb(p.font.color, theme)
                        if ri == 0:
                            header_cells += 1
                            if run.font.bold or p.font.bold:
                                bold_header += 1
                            if color and cell_bg:
                                ratio = _contrast(color, cell_bg)
                                if ratio < 3.0:
                                    add("table-contrast",
                                        f"table {shape.name!r} header R{ri+1}C{ci+1} contrast {ratio}:1")
                        elif color and cell_bg:
                            ratio = _contrast(color, cell_bg)
                            if ratio < 4.5:
                                add("table-contrast",
                                    f"table {shape.name!r} R{ri+1}C{ci+1} contrast {ratio}:1")
                        if ri > 0 and re.fullmatch(r"[+\-−]?\d[\d.,%]*(?:\s*[A-Za-zμµ%/^]+)?", text):
                            numeric_cells += 1
                            if p.alignment is not None and str(p.alignment).startswith("RIGHT"):
                                right_numeric += 1
        if len(rows) > 1 and header_cells and not bold_header:
            add("table-header-emphasis", f"table {shape.name!r} first row has no explicit bold header text")
        if small:
            add("table-small-text", f"table {shape.name!r} has {small} explicit run(s) below 10 pt")
        if numeric_cells and right_numeric < numeric_cells:
            add("table-numeric-align",
                f"table {shape.name!r}: only {right_numeric}/{numeric_cells} numeric data cells have explicit right alignment")
    except Exception as exc:
        add("table-review", f"table {shape.name!r} could not be inspected fully: {type(exc).__name__}")
    return dict(rows=len(getattr(shape.table, "rows", [])), small_runs=small,
                bold_header_runs=bold_header, numeric_cells=numeric_cells, right_numeric=right_numeric)


def _walk(shapes):
    for shape in shapes:
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk(shape.shapes)
        else:
            yield shape


def _pdf_audit(pdf_path):
    info = dict(path=str(Path(pdf_path).name), pages=0, fonts=[], tiny_spans=0, errors=[])
    try:
        import pdfplumber
        sizes = []
        fonts = set()
        with pdfplumber.open(pdf_path) as pdf:
            info["pages"] = len(pdf.pages)
            for page in pdf.pages:
                for ch in page.chars:
                    if not ch.get("text", "").strip():
                        continue
                    size = float(ch.get("size") or 0)
                    sizes.append(size)
                    if ch.get("fontname"):
                        fonts.add(ch["fontname"])
                info["tiny_spans"] += sum(1 for ch in page.chars
                                          if ch.get("text", "").strip() and float(ch.get("size") or 99) < 6.5)
        info["fonts"] = sorted(fonts)
        info["min_size_pt"] = round(min(sizes), 2) if sizes else None
    except Exception as exc:
        info["errors"].append(f"{type(exc).__name__}: {exc}")
    return info


def audit(deck, pdf=None, plan=None):
    """Inspect an actual saved PPTX and optional exported PDF."""
    from pptx import Presentation
    plan = plan or {}
    issues, warnings, pages = [], [], []
    findings = []
    strict = bool(plan.get("strict_readability"))
    blocking_codes = {
        "contrast", "small-text", "picture-description", "chart-description", "table-description",
        "chart-color-only", "chart-legend", "chart-axis-title", "table-contrast", "table-small-text",
        "reading-order", "slide-title", "pdf-page-count", "pdf-tiny-text", "table-numeric-align",
        "table-header-emphasis", "table-review", "chart-axis-review", "pdf-inspection",
    }
    minimum = plan.get("min_font_pt") if isinstance(plan.get("min_font_pt"), dict) else {}
    defaults = dict(title=20, body=14, caption=10, footer=8, table=10, other=10)

    def add(code, message, page, category="warning"):
        row = dict(code=code, message=message, page=page, severity=category)
        findings.append(row)
        target = issues if strict and (category == "critical" or code in blocking_codes) else warnings
        target.append(f"p{page} {message}" if page else message)

    def threshold(role):
        value = minimum.get(role)
        return value if isinstance(value, (int, float)) and value > 0 else defaults[role]

    try:
        prs = Presentation(str(deck))
    except Exception as exc:
        return dict(schema="readability-audit/v1", status="blocked",
                    issues=[f"cannot open deck: {type(exc).__name__}: {exc}"], warnings=[],
                    findings=[], pages=[], pdf=None, limits="Static accessibility diagnostics only.")

    for n, slide in enumerate(prs.slides, 1):
        theme = _theme_colors(slide)
        bg = _slide_background(slide, theme)
        row = dict(page=n, background=bg, contrast_checks=[], unknown_colors=0, pictures=0,
                   charts=0, tables=0, missing_descriptions=[], min_explicit_pt=None)
        sizes = []
        active = []
        for order, shape in enumerate(_walk(slide.shapes)):
            if getattr(shape, "text", "").strip():
                active.append((order, shape))
            if shape.shape_type == 13 or shape._element.tag.endswith("}pic"):
                row["pictures"] += 1
                if not _desc(shape):
                    row["missing_descriptions"].append(shape.name)
                    add("picture-description", f"picture {shape.name!r} has no alt/title description", n)
            if shape.has_chart:
                row["charts"] += 1
                row["chart_checks"] = getattr_row = _audit_chart(shape.chart, shape, lambda c, m: add(c, m, n), theme)
                if not _desc(shape):
                    row["missing_descriptions"].append(shape.name)
                    add("chart-description", f"chart {shape.name!r} has no alt/title description", n)
            if shape.has_table:
                row["tables"] += 1
                row["table_checks"] = _audit_table(shape, lambda c, m: add(c, m, n), bg, theme)
                if not _desc(shape):
                    row["missing_descriptions"].append(shape.name)
                    add("table-description", f"table {shape.name!r} has no alt/title description", n)
            if not shape.has_text_frame:
                continue
            shape_bg = _fill_rgb(shape.fill, theme) or bg
            title = _is_title(shape)
            for p in shape.text_frame.paragraphs:
                for run in p.runs:
                    text = run.text.strip()
                    if not text:
                        continue
                    size = None
                    for f in (run.font, p.font):
                        if f.size:
                            size = float(f.size.pt)
                            break
                    if size:
                        sizes.append(size)
                        role = "title" if title else "body"
                        if size < threshold(role):
                            add("small-text", f"{role} text {size:g} pt < {threshold(role):g} pt in {shape.name!r}", n)
                    color = _color_rgb(run.font.color, theme) or _color_rgb(p.font.color, theme)
                    if not color:
                        row["unknown_colors"] += 1
                        continue
                    ratio = _contrast(color, shape_bg)
                    bold = bool(run.font.bold or p.font.bold)
                    large = bool(size and (size >= 18 or size >= 14 and bold))
                    needed = 3.0 if large else 4.5
                    check = dict(shape=shape.name, text=text[:48], foreground=color, background=shape_bg,
                                 ratio=ratio, required=needed)
                    row["contrast_checks"].append(check)
                    if ratio < needed:
                        add("contrast", f"text contrast {ratio}:1 < {needed}:1 for {text[:36]!r} in {shape.name!r}", n)
        row["min_explicit_pt"] = min(sizes) if sizes else None
        # Reading order: title should be the first active editable text shape where a title exists.
        title_indices = [i for i, (_, shape) in enumerate(active) if _is_title(shape)]
        if title_indices and title_indices[0] > 0:
            add("reading-order", "title text is not first in shape reading order", n)
        if not any(_is_title(shape) for _, shape in active):
            add("slide-title", "no native title placeholder with text", n)
        pages.append(row)

    pdf_info = _pdf_audit(pdf) if pdf else None
    if pdf_info:
        if pdf_info["pages"] and pdf_info["pages"] != len(prs.slides):
            add("pdf-page-count", f"PDF has {pdf_info['pages']} pages vs {len(prs.slides)} slides", None)
        if pdf_info["tiny_spans"]:
            add("pdf-tiny-text", f"export contains {pdf_info['tiny_spans']} characters below 6.5 pt", None)
        for e in pdf_info["errors"]:
            add("pdf-inspection", e, None)
    all_sizes = [p["min_explicit_pt"] for p in pages if p["min_explicit_pt"] is not None]
    summary = dict(slides=len(prs.slides), pictures=sum(p["pictures"] for p in pages),
                   charts=sum(p["charts"] for p in pages), tables=sum(p["tables"] for p in pages),
                   contrast_checks=sum(len(p["contrast_checks"]) for p in pages),
                   contrast_failures=sum(1 for f in findings if f["code"] == "contrast"),
                   unknown_colors=sum(p["unknown_colors"] for p in pages),
                   missing_descriptions=sum(len(p["missing_descriptions"]) for p in pages),
                   min_explicit_pt=min(all_sizes) if all_sizes else None)
    return dict(
        schema="readability-audit/v1",
        status="blocked" if issues else "review" if warnings else "clear",
        issues=list(dict.fromkeys(issues)), warnings=list(dict.fromkeys(warnings)),
        findings=findings, pages=pages, summary=summary, pdf=pdf_info,
        limits=(
            "Checks cover explicit colours and sizes; inherited/theme values may be counted as unknown. "
            "WCAG contrast is a heuristically useful floor, not a guarantee of projected legibility. "
            "Inspect every rendered page, alt-text meaning, chart labels and scientific wording by hand."
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck", type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    plan = _load(args.plan) if args.plan else {}
    report = audit(args.deck, args.pdf, plan)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(status=report["status"], summary=report.get("summary"),
                          issues=report["issues"], warnings=report["warnings"]), ensure_ascii=False, indent=2))
    return 1 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
