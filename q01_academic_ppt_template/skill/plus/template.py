"""Template inventory and independent structural checks on the saved OOXML, in points."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as SH


def open_deck(path):
    """Read an ordinary PPTX or adapt only the main part content type of a POTX copy."""
    path = Path(path)
    if path.suffix.lower() != ".potx":
        return Presentation(str(path))
    buf = BytesIO()
    with ZipFile(path) as src, ZipFile(buf, "w", ZIP_DEFLATED) as out:
        for name in src.namelist():
            data = src.read(name)
            if name == "[Content_Types].xml":
                data = data.replace(b"presentationml.template.main+xml",
                                    b"presentationml.presentation.main+xml")
            out.writestr(name, data)
    buf.seek(0)
    return Presentation(buf)


def _box(s):
    try:
        box = (s.left, s.top, s.width, s.height)
        if None not in box:
            return [round(x / 12700, 2) for x in box]
    except (KeyError, ValueError, AttributeError, TypeError):
        pass
    return None


def _type(s):
    return str(s.placeholder_format.type).split()[0]


def _target(part, kind):
    links = [r for r in part.rels.values() if r.reltype.endswith("/" + kind)]
    if len(links) != 1 or links[0].is_external:
        raise ValueError(f"{part.partname} expected one internal {kind} relationship")
    return links[0].target_part


def _theme(master):
    part = _target(master.part, "theme")
    root = ET.fromstring(part.blob)
    colors, fonts = {}, {}
    for group in root.findall(".//{*}clrScheme/*"):
        if len(group):
            colors[group.tag.split("}")[-1]] = group[0].get("lastClr", group[0].get("val"))
    for family in ("majorFont", "minorFont"):
        fonts[family] = {f.get("script", f.tag.split("}")[-1]): f.get("typeface")
                         for f in root.findall(f".//{{*}}{family}/*") if f.get("typeface")}
    return {"part": str(part.partname), "name": root.get("name"), "colors": colors, "fonts": fonts}


def journal_palette(pres, report):
    """Resolve one shared theme against the layouts used when rebuilding example pages."""
    import re
    from readability import _lum
    layouts = {s.slide_layout.part.partname: s.slide_layout for s in pres.slides}
    masters = {l.slide_master.part.partname: l.slide_master for l in layouts.values()}
    if len(masters) != 1:
        raise ValueError("theme fit requires one used slide master")
    master = next(iter(masters.values()))
    part = _target(master.part, "theme")
    xml = ET.fromstring(part.blob)
    scheme = xml.find("./{*}themeElements/{*}clrScheme")
    if scheme is None:
        raise ValueError("missing theme color scheme")
    colors = {}
    report.update(master=str(master.part.partname), theme_part=str(part.partname),
                  theme_sha256=sha256(part.blob).hexdigest(), colors=colors, backgrounds={})

    def resolve(fill):
        if fill is None or len(fill) != 1 or len(fill[0]):
            raise ValueError("need unmodified solid colors without gradients or transparency")
        node = fill[0]
        kind, val = node.tag.split("}")[-1], node.get("val")
        if kind == "schemeClr":
            val = colors.get(mapping.get(val, val))
        elif kind == "sysClr":
            val = node.get("lastClr")
        elif kind != "srgbClr":
            val = None
        if not re.fullmatch("[0-9a-fA-F]{6}", val or ""):
            raise ValueError("unresolved theme color in " + fill.tag.split("}")[-1])
        return val.upper()

    mapping = {}
    for field in scheme:
        name = field.tag.split("}")[-1]
        if name in ("dk1","dk2","lt1","lt2","accent1","accent2","accent3","accent4","accent5","accent6"):
            colors[name] = resolve(field)
    if not {"dk1","dk2","lt1","accent1"} <= colors.keys():
        raise ValueError("theme requires dk1, dk2, lt1 and accent1")
    for s in pres.slides:
        if s._element.xpath("./p:cSld/p:bg|./p:clrMapOvr/a:overrideClrMapping"):
            raise ValueError("slide-specific background or color map requires a reviewed plan")
    for name, layout in layouts.items():
        if any(r.reltype.endswith("/themeOverride") for r in layout.part.rels.values()):
            raise ValueError("layout theme override requires a reviewed plan")
        maps = layout._element.xpath("./p:clrMapOvr/a:overrideClrMapping") or master._element.xpath("./p:clrMap")
        mapping = dict(maps[0].attrib) if maps else {}
        if mapping.get("accent1", "accent1") != "accent1":
            raise ValueError("remapped accent requires a reviewed plan")
        bg = layout._element.xpath("./p:cSld/p:bg") or master._element.xpath("./p:cSld/p:bg")
        if not bg:
            raise ValueError("cannot determine the layout background")
        fill = bg[0].find("./{*}bgPr/{*}solidFill")
        if fill is None:
            fill = bg[0].find("./{*}bgRef")
            styles = xml.find("./{*}themeElements/{*}fmtScheme/{*}bgFillStyleLst")
            idx = int(fill.get("idx", "0"))-1001 if fill is not None else -1
            if (styles is None or not 0 <= idx < len(styles) or
                not styles[idx].tag.endswith("}solidFill") or len(styles[idx]) != 1 or
                styles[idx][0].get("val") != "phClr" or len(styles[idx][0])):
                raise ValueError("gradient, image or unresolved background requires manual review")
        rgb = resolve(fill)
        report["backgrounds"][str(name)] = rgb
        if _lum(rgb) < .65:
            raise ValueError(f"theme fit requires light backgrounds, found #{rgb} on {name}")

    def mix(a, b, t):
        return bytes(round(x*(1-t) + y*t) for x,y in zip(bytes.fromhex(a),bytes.fromhex(b))).hex().upper()

    bg = min(report["backgrounds"].values(), key=_lum)
    report.update(darkest_background=bg, contrast={}, adjustments=[])
    def ink(role, source, background=bg, minimum=4.5):
        original = colors[source]
        for step in range(101):
            value = mix(original, "000000", step/100)
            ratio = (_lum(background)+.05)/(_lum(value)+.05)
            if ratio >= minimum:
                report["contrast"][role] = round(ratio, 3)
                if step:
                    report["adjustments"].append(dict(role=role, source=source, original=original,
                                                      applied=value, black_percent=step))
                return value
        raise ValueError(f"insufficient contrast for {role}")

    title = ink("title", "dk2")
    section = ink("section", "accent1")
    rule = ink("rule", "accent1", minimum=3)
    stripe = mix(section, "FFFFFF", .91)
    body = ink("body", "dk1", min((bg, stripe), key=_lum))
    palette = dict(title=title, section=section, rule=rule, footer_rule=mix(rule, bg, .68),
                   header=ink("header", "dk2", "FFFFFF"), stripe=stripe, body=body)
    report.update(palette=palette, status="planned",
                  review="Inspect inherited graphics, placeholder fills and exported colors on every page.")
    return dict(title_color=title, body_color=body, caption_color=body, footer_color=body,
                journal_palette=palette)


def _signature(part):
    """Compare expanded XML names, attributes, text and embedded artwork, not rIds or formatting."""
    def visit(node):
        attrs = {}
        for key, value in node.attrib.items():
            if key.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"):
                rel = part.rels[value]
                value = (rel.reltype, rel.target_ref if rel.is_external else
                         sha256(rel.target_part.blob).hexdigest())
            attrs[key] = value
        return (node.tag, sorted(attrs.items()), (node.text or "").strip(),
                [visit(c) for c in node if c.tag.split("}")[-1] not in ("extLst", "sldLayoutIdLst")])
    return sha256(repr(visit(ET.fromstring(part.blob))).encode()).hexdigest()


def _layouts(p):
    return [(i, layout) for i, m in enumerate(p.slide_masters) for layout in m.slide_layouts]


def _slots(layout):
    return [{"idx": s.placeholder_format.idx, "type": _type(s), "name": s.name, "box": _box(s)}
            for s in layout.placeholders]


def _fixed(layout):
    return [{"name": s.name, "box": _box(s), "text": getattr(s, "text", "")[:120]}
            for s in layout.shapes if not s.is_placeholder]


def inspect(template):
    p = open_deck(template)
    layouts = _layouts(p)
    lookup = {l.part: i for i, (_, l) in enumerate(layouts)}
    result = {"width": round(p.slide_width / 12700, 2), "height": round(p.slide_height / 12700, 2),
              "units": "pt, box = x y width height", "masters": [], "layouts": [], "examples": []}
    for i, m in enumerate(p.slide_masters):
        try:
            theme = _theme(m)
        except (ValueError, ET.ParseError, KeyError) as err:
            theme = {"error": str(err)}
        result["masters"].append({"id": i, "part": str(m.part.partname), "name": m.name,
                                  "theme": theme, "fixed": _fixed(m), "placeholders": _slots(m)})
    for i, (mid, l) in enumerate(layouts):
        result["layouts"].append({"id": i, "master": mid, "name": l.name, "part": str(l.part.partname),
                                  "placeholders": _slots(l), "fixed": _fixed(l)})
    for n, slide in enumerate(p.slides, 1):
        result["examples"].append({"page": n, "layout": lookup.get(slide.slide_layout.part),
                                   "title": getattr(slide.shapes.title, "text", "")[:160],
                                   "objects": len(slide.shapes)})
    return result


def _compact(s):
    return "".join(s.split())


def _pic(s, issues, warnings):
    try:
        image = s.image
        result = {"shape": s.shape_id, "name": s.name, "sha256": sha256(image.blob).hexdigest()}
    except (KeyError, ValueError, AttributeError):
        issues.append(f"missing embedded image {s.name}")
        return {"name": s.name}
    try:
        w, h = image.size
        w *= 1 - s.crop_left - s.crop_right
        h *= 1 - s.crop_top - s.crop_bottom
        result["aspect_error"] = round(abs(s.width * h / (s.height * w) - 1), 4)
        if result["aspect_error"] > .025:
            warnings.append(f"{s.name} aspect ratio differs by >2.5% from cropped pixel ratio")
    except Exception:
        warnings.append(f"{s.name} image ratio unavailable, check source and render")
    return result


def _native(obj, fig, info, issues):
    """Read saved native shapes, including the chart cache and its axis label."""
    if "table" in fig:
        expected = [list(map(str, r)) for r in fig["table"]]
        grid = [[c.text for c in r.cells] for r in obj.table.rows] if obj.has_table else None
        info["table_matches"] = expected == grid
        if expected != grid:
            issues.append("editable table missing or saved cell grid differs from plan")
    if "series" in fig:
        expected = [(str(k), list(v)) for k, v in fig["series"].items()]
        info["chart_cache_matches"] = False
        if obj.has_chart:
            chart = obj.chart
            values = [(s.name, list(s.values)) for s in chart.series]
            labels = [str(c.label) for c in chart.plots[0].categories]
            if values == expected and labels == list(map(str, fig["categories"])):
                info["chart_cache_matches"] = True
                if fig.get("unit") and (not chart.value_axis.has_title or
                        chart.value_axis.axis_title.text_frame.text != fig["unit"]):
                    issues.append("chart value axis unit differs from plan")
        if not info["chart_cache_matches"]:
            issues.append("editable chart missing or saved categories, series or values differ from plan")


def _page(slide, p, row, index, reference, signature, info, issues, warnings, logged=None):
    lp = _target(slide.part, "slideLayout")
    mp = _target(lp, "slideMaster")
    tp = _target(mp, "theme")
    info.update(slide=str(slide.part.partname), layout=index.get(lp), layout_part=str(lp.partname),
                master=str(mp.partname), theme=str(tp.partname))
    if lp not in index or slide.slide_layout.slide_master.part is not mp:
        issues.append("layout or master is not registered in the presentation")
    lid = row.get("layout")
    if lid is None:
        lid = info["layout"]
    if type(lid) is not int or not 0 <= lid < len(reference):
        issues.append(f"unknown expected layout {lid}")
    else:
        if lid != info["layout"]:
            issues.append(f"expected layout {lid}, found {info['layout']}")
        ref = reference[lid][1]
        master = ref.slide_master
        info["template_matches"] = {}
        for tag, got, expected in (("layout", lp, ref.part), ("master", mp, master.part),
                                   ("theme", tp, _target(master.part, "theme"))):
            match = signature(got) == signature(expected)
            info["template_matches"][tag] = match
            if not match:
                issues.append(f"{tag} differs from template")
    if slide._element.get("showMasterSp") in ("0", "false"):
        warnings.append("master shapes suppressed")
    if slide._element.get("show") in ("0", "false"):
        issues.append("slide is hidden")
    slots = {s["idx"]: s for s in _slots(slide.slide_layout)}
    texts, pictures, boxes, bindings, others, visuals = [], [], [], [], [], []
    charts = tables = 0
    def walk(shapes,grouped=False):
        for obj in shapes:
            yield obj,grouped
            if obj.shape_type==SH.GROUP:
                yield from walk(obj.shapes,True)
    for s,grouped in walk(slide.shapes):
        box = None if grouped else _box(s)
        text = getattr(s, "text", "")
        if s.has_table:
            tables += 1
            text = "\n".join(c.text for c in s.table.iter_cells())
        charts += int(s.has_chart)
        if text.strip():
            texts.append(_compact(text))
            if s.has_text_frame:
                info.setdefault("saved_text",{})[str(s.shape_id)]={
                    "slot":s.placeholder_format.idx if s.is_placeholder else None, "box":box,
                    "sizes_pt":sorted({f.font.size.pt for f in s.text_frame.paragraphs if f.font.size})}
        picture = s.shape_type == SH.PICTURE or s._element.tag.endswith("}pic")
        if picture:
            pictures.append(_pic(s, issues, warnings))
        if picture or s.has_chart or s.has_table:
            visuals.append(s)
        active = bool(text.strip() or picture or s.has_chart or s.has_table)
        if s.is_placeholder:
            idx = s.placeholder_format.idx
            slot = slots.get(idx)
            bindings.append({"idx": idx, "type": _type(s), "active": active,
                             "box": box, "layout_box": slot and slot["box"],
                             "geometry": "local" if s._element.xpath("./p:spPr/a:xfrm|./p:xfrm") else "inherited"})
            if slot is None:
                issues.append(f"unbound placeholder {idx}")
            elif _type(s) != slot["type"]:
                warnings.append(f"placeholder {idx} type {_type(s)} vs {slot['type']}")
        elif active:
            others.append({"name": s.name, "box": box})
        if s.shape_type == SH.GROUP:
            warnings.append(f"review nested group {s.name} manually")
        if not active or grouped:
            continue
        if not box:
            warnings.append(f"unknown geometry of {s.name}")
            continue
        x, y, w, h = box
        if min(w, h) <= 0 or x < -0.5 or y < -0.5 or x+w > p.slide_width/12700+.5 or y+h > p.slide_height/12700+.5:
            issues.append(f"off slide or zero size {s.name} {box}")
        elif s.rotation:
            warnings.append(f"check rotated {s.name} in render")
        else:
            boxes.append((s.name, x, y, w, h))
    for a, b in combinations(boxes, 2):
        overlap = 1
        for d in (1, 2):
            overlap *= max(0, min(a[d]+a[d+2], b[d]+b[d+2]) - max(a[d], b[d]))
        if overlap > .12 * min(a[3]*a[4], b[3]*b[4]):
            warnings.append(f"boxes intersect >12% of smaller box: {a[0]} and {b[0]}")
    duplicate = [k for k, v in Counter(b["idx"] for b in bindings).items() if v > 1]
    if duplicate:
        warnings.append(f"repeated placeholder indices {duplicate}")
    if slots and not any(b["active"] for b in bindings):
        warnings.append("no occupied placeholder, document fallback")
    info.update(bindings=bindings, additional_shapes=others, editable_text_shapes=len(texts),
                pictures=pictures, charts=charts, tables=tables)
    if not texts:
        issues.append("no editable visible text found")
    body = row.get("body") or []
    for i, text in enumerate([row.get("title")] + ([body] if isinstance(body, str) else body)):
        if isinstance(text, str) and text.strip() and not any(_compact(text) in t for t in texts):
            issues.append(f"missing editable {'title' if not i else 'body '+str(i)}")
    figures = ([row["figure"]] if row.get("figure") else []) + row.get("extra_figures", [])
    info["visual_checks"] = []
    for i, fig in enumerate(figures):
        check = {"ordinal": i + 1}
        info["visual_checks"].append(check)
        if i >= len(visuals):
            issues.append(f"expected figure {i+1} missing")
            continue
        obj = visuals[i]
        # OOXML z-order follows the original placeholders, which may be the
        # reverse of the authored figure order. Resolve by the saved shape id.
        if logged and i<len(logged):
            candidates=[v for v in visuals if v.shape_id==logged[i].get("shape")]
            if len(candidates)!=1:
                issues.append(f"cannot uniquely resolve visual {i+1} by shape id")
                continue
            obj=candidates[0]
        check["box"]=_box(obj)
        check["shape"] = obj.shape_id
        check["placeholder"]=obj.placeholder_format.idx if obj.is_placeholder else None
        if "file" in fig and (obj.has_table or obj.has_chart):
            issues.append(f"expected image at visual {i+1}")
        _native(obj, fig, check, issues)
        if fig.get("caption") and not any(_compact(fig["caption"]) in t for t in texts):
            issues.append(f"missing editable caption for figure {i+1}")
    tf = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    notes = tf.text if tf else ""
    info["notes_chars"] = len(notes.strip())
    if row.get("notes") and not _compact(notes).startswith(_compact(row["notes"])):
        issues.append("speaker notes missing or assigned to wrong slide")
    elif not notes.strip():
        warnings.append("no speaker notes")
    if row.get("uncertainty") and _compact(row["uncertainty"]) not in _compact(notes):
        issues.append("missing qualification in speaker notes")
    for key in ("transition","qa"):
        if row.get(key) and _compact(row[key]) not in _compact(notes):
            issues.append("missing "+key+" in speaker notes")


def _check_log(page, entry):
    """Match saved shapes against the per-page build log, including cropped image bytes."""
    images = {p.get("shape"): p.get("sha256") for p in page["pictures"]}
    checks = page["visual_checks"]
    for i, log in enumerate(entry.get("figures", [])):
        if i >= len(checks) or log.get("shape") != checks[i].get("shape"):
            page["issues"].append(f"visual {i+1} shape or order differs from build log")
            continue
        if "placeholder" in log and checks[i]["placeholder"]!=log["placeholder"]:
            page["issues"].append(f"visual {i+1} lost the assigned placeholder")
        if log.get("box") and checks[i].get("box") and any(
                abs(a-b)>.1 for a,b in zip(log["box"], checks[i]["box"])):
            page["issues"].append(f"visual {i+1} moved or resized after saving")
        if log.get("image_sha256"):
            match = log["image_sha256"] == images.get(log["shape"])
            checks[i]["image_matches_extraction"] = match
            if not match:
                page["issues"].append(f"visual {i+1} bytes differ from extracted image")


def _consistency(report, changes):
    """Inspect the actual saved title/body/footers across matching layouts, not a sample prefix."""
    from collections import defaultdict
    groups = defaultdict(list)
    if not changes:
        return
    for page, row in zip(report["pages"], changes["pages"]):
        for field in row.get("text", []):
            role = field["role"]
            if role not in ("title", "body", "footer"):
                continue
            key = (None if role == "footer" else page.get("layout"), role)
            shape = page.get("saved_text", {}).get(str(field["shape"]))
            if not shape:
                continue
            groups[key].append({"page":page["page"], **shape})
            if shape["slot"] != field["slot"]:
                report["issues"].append(f"p{page['page']} {role} lost assigned placeholder")
            if shape["box"] and any(abs(x-y) > .1 for x,y in zip(shape["box"],field["box"])):
                report["issues"].append(f"p{page['page']} {role} moved after saving")
    report["consistency"] = []
    for (layout, role), rows in groups.items():
        variants = defaultdict(list)
        for row in rows:
            signature = (row["slot"],tuple(row["box"] or []),tuple(row["sizes_pt"]))
            variants[signature].append(row["page"])
        report["consistency"].append(dict(role=role, layout=layout, variants=len(variants), rows=rows))
        if len(variants)>1:
            report["warnings"].append(f"{role} layout {layout}: check geometry/size differences by pages "
                                      f"{list(variants.values())} against intended overrides")


def audit(deck, template, plan, changes=None):
    """Reopen the saved file. Geometry flags are triage, not a substitute for rendered review."""
    report = {"issues": [], "warnings": [], "pages": []}
    cache = {}

    def signature(part):
        if part not in cache:
            cache[part] = _signature(part)
        return cache[part]

    try:
        p, ref = open_deck(deck), open_deck(template)
        index = {l.part: i for i, (_, l) in enumerate(_layouts(p))}
        reference = _layouts(ref)
        rows = plan["slides"]
        if (p.slide_width, p.slide_height) != (ref.slide_width, ref.slide_height):
            report["issues"].append("slide size changed from template")
        if not len(p.slides) or len(p.slides) != len(rows):
            report["issues"].append(f"{len(p.slides)} saved pages vs {len(rows)} planned")
        for n, slide in enumerate(p.slides, 1):
            page = {"page": n, "issues": [], "warnings": []}
            report["pages"].append(page)
            try:
                row = rows[n-1] if n <= len(rows) else {}
                _page(slide, p, row, index, reference, signature, page, page["issues"], page["warnings"],
                      changes["pages"][n-1].get("figures") if changes else None)
                if changes is not None:
                    _check_log(page, changes["pages"][n-1])
                footer = row.get("footer", plan.get("footer", ""))
                if footer:
                    expected = footer.replace("{n}", str(n)).replace("{N}", str(len(rows)))
                    if not any(_compact(expected) == _compact(getattr(s, "text", "")) for s in slide.shapes):
                        page["issues"].append("footer or page number differs from plan")
            except Exception as exc:
                page["issues"].append(f"structural inspection failed: {type(exc).__name__} {exc}")
            for key in ("issues", "warnings"):
                report[key].extend(f"p{n} {msg}" for msg in page[key])
        _consistency(report, changes)
        import native_review,typography
        native_review.rehearsal(p,plan,changes,report)
        typography.audit(p,plan,changes,report)
    except Exception as exc:
        report["issues"].append(f"cannot inspect package: {type(exc).__name__} {exc}")
    return report
