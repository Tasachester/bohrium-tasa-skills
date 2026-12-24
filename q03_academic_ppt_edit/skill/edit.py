"""Guarded, ordered edits on a PPTX copy. Preserve unedited OPC part payloads."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE as CT
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

import media
import template


def _pages(pres):
    # Accessing Presentation.slides renames the original slide parts in memory.
    pages = [pres.part.related_slide(s.rId) for s in pres._element.sldIdLst]
    if len({s.part for s in pages}) != len(pages):
        raise ValueError("multiple pages refer to the same slide")
    return pages


def _index(i, count, field):
    if type(i) is not int or not 1 <= i <= count:
        raise ValueError(f"{field} must be an integer in 1..{count}")
    return i - 1


def _shape(slide, sid):
    def walk(shapes):
        for obj in shapes:
            yield obj
            if obj.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from walk(obj.shapes)
    matches = [obj for obj in walk(slide.shapes) if obj.shape_id == sid]
    if type(sid) is not int or len(matches) != 1:
        raise ValueError(f"expected one shape with id {sid}, found {len(matches)}")
    return matches[0]


def _frame(slide, op, shape):
    if op["op"] == "notes":
        frame = slide.notes_slide.notes_text_frame
        if frame is None:
            raise ValueError("notes slide has no body placeholder")
        return frame
    if op["op"] == "cell" and shape.has_table:
        table = shape.table
        cell = table.cell(_index(op.get("row"), len(table.rows), "row"),
                          _index(op.get("col"), len(table.columns), "col"))
        if cell.is_spanned:
            raise ValueError("target the top-left cell of the merged area")
        return cell.text_frame
    if op["op"] == "text" and shape.has_text_frame:
        return shape.text_frame
    raise ValueError("wrong shape type for " + op["op"])


def _replace(frame, op):
    old, new = op.get("old"), op.get("new")
    before = frame.text
    if not isinstance(old, str) or not isinstance(new, str) or old == new:
        raise ValueError("provide different old and new strings")
    start = before.find(old)
    if start < 0 or start != before.rfind(old):
        raise ValueError("old must match exactly once, including any overlapping occurrences")
    end = start + len(old)
    first, last = before.count("\n", 0, start), before.count("\n", 0, end)
    touched = [p._p for p in frame.paragraphs[first:last+1]]
    head, tail, styles = [], [], []
    pos = before.rfind("\n", 0, start) + 1
    # Partition the mixed XML content, keeping the prefix/suffix runs, breaks,
    # fields and their original formatting. Never silently flatten a live field.
    for para in touched:
        style = None
        for node in para.content_children:
            right = pos + len(node.text)
            if right <= start:
                head.append(deepcopy(node))
            elif pos >= end:
                tail.append(deepcopy(node))
            else:
                if node.tag == qn("a:fld"):
                    raise ValueError("cannot replace a dynamic field")
                if node.tag == qn("a:r"):
                    if style is None:
                        style = node
                    if pos < start:
                        head.append(deepcopy(node))
                        head[-1].text = node.text[:start-pos]
                    if right > end:
                        tail.append(deepcopy(node))
                        tail[-1].text = node.text[end-pos:]
            pos = right
        styles.append(style)
        pos += 1
    lines = new.split("\n")
    for i, line in enumerate(lines):
        j = min(i, len(touched)-1)
        para = deepcopy(touched[j])
        for child in para.content_children:
            para.remove(child)
        children = list(head) if not i else []
        for k, part in enumerate(line.split("\v")):
            if k:
                children.append(para.add_br())
            if part:
                run = deepcopy(styles[j]) if styles[j] is not None else para.add_r()
                run.text = part
                children.append(run)
        if i == len(lines)-1:
            children.extend(tail)
        for child in children:
            if para.endParaRPr is not None:
                para.endParaRPr.addprevious(child)
            else:
                para.append(child)
        touched[0].addprevious(para)
    for para in touched:
        para.getparent().remove(para)
    after = before[:start] + new + before[end:]
    if frame.text != after:
        raise ValueError("replacement failed to round-trip")
    return before, after


def _box(obj):
    return [v/12700 for v in (obj.left, obj.top, obj.width, obj.height)]


def _picture(slide, obj, op, root, work, warnings):
    blips = obj._element.xpath("./p:blipFill/a:blip")
    if (len(blips) != 1 or not blips[0].get(qn("r:embed")) or blips[0].get(qn("r:link"))
            or obj._element.xpath(".//a:videoFile|.//a:audioFile|.//a:tile|.//*[local-name()='svgBlip']")):
        raise ValueError("expected an embedded bitmap, without linked or alternate media")
    before = dict(image_sha256=sha256(obj.image.blob).hexdigest(), box=_box(obj),
                  crop=[obj.crop_left, obj.crop_top, 1-obj.crop_right, 1-obj.crop_bottom])
    spec = dict(op, page=op.get("source_page"))
    data, meta = media.picture(spec, root, work)
    # Only rebind the requested picture. Other shapes may use the same rId or image part.
    _, rid = slide.part.get_or_add_image_part(data)
    blips[0].set(qn("r:embed"), rid)
    obj.crop_left = obj.crop_top = obj.crop_right = obj.crop_bottom = 0
    iw, ih = meta["pixels"]
    scale = min(obj.width/iw, obj.height/ih)
    w, h = round(iw*scale), round(ih*scale)
    if min(w, h) <= 0:
        raise ValueError("image has no usable display area")
    obj.left, obj.top = obj.left+(obj.width-w)//2, obj.top+(obj.height-h)//2
    obj.width, obj.height = w, h
    if "alt" in op:
        obj._element.nvPicPr.cNvPr.set("descr", op["alt"])
    if scale > 12700*72/110:
        warnings.append("bitmap under 110 effective ppi")
    meta.update(shape=obj.shape_id, box=_box(obj), ppi=round(12700*72/scale), type="image")
    return before, meta


def _series(chart):
    values = {s.name: list(s.values) for s in chart.series}
    if len(values) != len(chart.series):
        raise ValueError("ambiguous series names")
    result = dict(categories=[str(c.label) for c in chart.plots[0].categories], series=values)
    result.update(min=chart.value_axis.minimum_scale, max=chart.value_axis.maximum_scale)
    if chart.value_axis.has_title:
        result["unit"] = chart.value_axis.axis_title.text_frame.text
    return result


def _private(part):
    refs = [r for owner in part.package.iter_parts() for r in owner.rels.values()
            if not r.is_external and r.target_part is part]
    if len(refs) != 1:
        raise ValueError(f"cannot edit shared part {part.partname}")
    return refs[0].rId


def _chart(obj, op, modified):
    if not obj.has_chart:
        raise ValueError("expected a native chart")
    chart = obj.chart
    kinds = {CT.LINE:"line", CT.LINE_MARKERS:"line", CT.COLUMN_CLUSTERED:"column", CT.BAR_CLUSTERED:"bar"}
    if len(chart.plots) != 1 or chart.chart_type not in kinds:
        raise ValueError("only single-plot line and clustered bar/column charts supported")
    if op.get("kind", "chart") not in ("chart", kinds[chart.chart_type]):
        raise ValueError("chart edits retain the original kind")
    rid = _private(chart.part)
    if sum(c.get(qn("r:id")) == rid for c in obj.part.slide._element.xpath(".//c:chart")) != 1:
        raise ValueError("shared chart relationship")
    book = chart.part.chart_workbook.xlsx_part
    if book is None or book.partname.ext != "xlsx":
        raise ValueError("expected an embedded xlsx workbook")
    _private(book)
    with ZipFile(BytesIO(book.blob)) as xlsx:
        sheets = etree.fromstring(xlsx.read("xl/workbook.xml")).findall("./{*}sheets/{*}sheet")
        if len(sheets) != 1:
            raise ValueError("chart edit would overwrite additional worksheets")
    before = _series(chart)
    categories, series = op["categories"], op["series"]
    if not isinstance(categories, list) or not categories or not isinstance(series, dict) or not series:
        raise ValueError("provide a category list and named series")
    if any(str(label).startswith(("=", "{=")) for label in [*categories, *series]):
        raise ValueError("use literal category and series labels")
    data = CategoryChartData()
    data.categories = categories
    for name, values in series.items():
        if (not isinstance(name, str) or not name.strip() or not isinstance(values, list)
                or len(values) != len(categories)
                or any(v is not None and (type(v) not in (int,float) or not isfinite(v)) for v in values)):
            raise ValueError("expected one finite number or null per category")
        data.add_series(name, values)
    chart.replace_data(data)
    if "unit" in op and op["unit"] != before.get("unit"):
        chart.value_axis.has_title = True
        chart.value_axis.axis_title.text_frame.text = op["unit"]
    for key, prop in (("min", "minimum_scale"), ("max", "maximum_scale")):
        if key in op:
            if type(op[key]) not in (int, float) or not isfinite(op[key]):
                raise ValueError("use finite numeric axis bounds")
            setattr(chart.value_axis, prop, op[key])
    modified.update((chart.part, book))
    after = _series(chart)
    lo = after["min"] if after["min"] is not None else -float("inf")
    hi = after["max"] if after["max"] is not None else float("inf")
    if lo >= hi or any(v is not None and not lo <= v <= hi for vs in series.values() for v in vs):
        raise ValueError("axis hides values, specify appropriate min/max")
    if (after["categories"] != list(map(str, categories)) or after["series"] != series
            or ("unit" in op and after.get("unit") != op["unit"])):
        raise ValueError("chart cache differs from requested data")
    return before, after


def _step(pres, pages, op, root, work, modified):
    page, action, reason = op["page"], op["op"], op.get("reason")
    slide = pages[_index(page, len(pages), "page")]
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("each operation requires a reason")
    if action not in ("notes", "text", "cell", "picture", "chart", "add_figure"):
        raise ValueError(f"unsupported edit {action}")
    obj = None if action in ("notes", "add_figure") else _shape(slide, op.get("shape"))
    warnings = []
    if action in ("text", "cell", "notes"):
        frame = _frame(slide, op, obj)
        if action == "notes":
            _private(slide.notes_slide.part)
        modified.add(frame.part)
        before, after = _replace(frame, op)
    elif action == "chart":
        before, after = _chart(obj, op, modified)
    elif action == "picture":
        modified.add(slide.part)
        before, after = _picture(slide, obj, op, root, work, warnings)
    else:
        if len({"table", "file", "series"}.intersection(op["figure"])) != 1:
            raise ValueError("figure requires exactly one of table, file or series")
        box = op["box"]
        x, y, w, h = box
        if (any(type(v) not in (int,float) or not isfinite(v) or v < 0 for v in box)
                or x+w > pres.slide_width/12700 or y+h > pres.slide_height/12700):
            raise ValueError("box must be on the slide in points")
        issues = []
        before = None
        fig=op["figure"]
        caption=fig.get("caption","")
        ch=fig.get("caption_h",40) if caption else 0
        after = media.put(slide, fig, [x,y,w,h-ch], None, root, work, issues, warnings)
        if caption:
            import layout
            log={"warnings":warnings,"text":[]}
            layout.label(slide,None,[x,y+h-ch,w,ch],[caption],"caption",op.get("style",{}),log)
            after.update(caption=caption,caption_shape=log["text"][0]["shape"])
        else:warnings.append("check existing legend, caption, units and source on page")
        if issues:
            raise ValueError(", ".join(issues))
        obj = _shape(slide, after["shape"])
        modified.add(slide.part)
    record = dict(page=page, op=action, reason=reason, shape=obj.shape_id if obj is not None else None,
                  before=before, after=after, warnings=warnings)
    if action == "cell":
        record.update(row=op["row"], col=op["col"])
    return record


def _overlay(starter, dest, pres, existing, modified):
    # Only append relationships and content types. Keep unknown parts, attributes,
    # original part names, and all untouched XML bytes from the input package.
    with ZipFile(starter) as src, ZipFile(dest, "w", ZIP_DEFLATED) as out:
        names = set(src.namelist())
        if len(names) != len(src.namelist()):
            raise ValueError("duplicate ZIP member")
        changes = {}
        ct = "[Content_Types].xml"
        types = etree.fromstring(src.read(ct))
        for part in pres.part.package.iter_parts():
            name = str(part.partname)[1:]
            relname = str(part.partname.rels_uri)[1:]
            if part not in existing:
                if name in names or relname in names or name in changes:
                    raise ValueError(f"new part collision: {name}")
                etree.SubElement(types, "{%s}Override" % types.nsmap[types.prefix],
                                 PartName="/"+name, ContentType=part.content_type)
                changes[ct] = etree.tostring(types, encoding="UTF-8", xml_declaration=True)
                changes[name] = part.blob
            elif part in modified:
                changes[name] = part.blob
            added = set(part.rels) - existing.get(part, set())
            if added:
                if relname not in names:
                    changes[relname] = part.rels.xml
                else:
                    rels = etree.fromstring(src.read(relname))
                    if added.intersection(r.get("Id") for r in rels):
                        raise ValueError("relationship id collision")
                    for rel in etree.fromstring(part.rels.xml):
                        if rel.get("Id") in added:
                            rels.append(rel)
                    changes[relname] = etree.tostring(rels, encoding="UTF-8", xml_declaration=True)
        for item in src.infolist():
            name = item.filename
            out.writestr(item, changes.pop(name) if name in changes else src.read(item))
        for name, data in changes.items():
            out.writestr(name, data)


def apply(starter, dest, plan, root, work):
    """Apply an ordered plan to a fresh destination and verify the saved edited parts."""
    starter, dest = Path(starter), Path(dest)
    if starter.suffix.lower() != ".pptx" or starter.resolve() == dest.resolve() or dest.exists():
        raise ValueError("use a PPTX starter and a fresh destination")
    digest = media.digest(starter)
    if plan.get("starter_sha256", digest) != digest:
        raise ValueError("starter_sha256 does not match the input")
    edits = plan.get("edits")
    if not isinstance(edits, list) or not edits:
        raise ValueError("edits must be a nonempty list")
    pres = template.open_deck(starter)
    pages = _pages(pres)
    import guard
    guard.native(pres,plan,Path(root))
    existing = {p: set(p.rels) for p in pres.part.package.iter_parts()}
    modified, records = set(), []
    for i, op in enumerate(edits, 1):
        try:
            records.append(_step(pres, pages, op, Path(root), Path(work), modified))
        except Exception as exc:
            raise ValueError(f"edit {i}: {exc}") from exc
    with NamedTemporaryFile(suffix=".pptx", dir=dest.parent, delete=False) as temp:
        path = Path(temp.name)
    try:
        _overlay(starter, path, pres, existing, modified)
        saved = template.open_deck(path)
        if len(_pages(saved)) != len(pages):
            raise ValueError("slide count changed")
        parts = {p.partname: p for p in saved.part.package.iter_parts()}
        for part in pres.part.package.iter_parts():
            if part in modified or part not in existing:
                if part.partname not in parts or part.blob != parts[part.partname].blob:
                    raise ValueError(f"edited part failed to round-trip: {part.partname}")
        if media.digest(starter) != digest:
            raise ValueError("starter changed during edit")
        path.replace(dest)
    finally:
        path.unlink(missing_ok=True)
    return records
