"""Compare saved Office objects and their dependencies, optionally paired with real PDF exports."""
import argparse
import json
import sys
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from media import digest


def _dependencies(start, cache, shared=False):
    """Fingerprint reachable parts and edges. Follow slide links by address only."""
    found, stack = {}, [start]
    while stack:
        part = stack.pop()
        name = str(part.partname)
        if name in found:
            continue
        edges = []
        for r in part.rels.values():
            kind = r.reltype.rsplit("/", 1)[-1]
            if shared and part is start and kind == "notesMaster":
                continue  # first-ever use of speaker notes may create a master
            edges.append((r.rId, r.reltype, r.is_external, r.target_ref))
            if r.is_external or kind == "slide":
                continue
            if not shared and kind == "slideLayout" and part is not start:
                continue  # do not attribute sibling layouts to this page
            stack.append(r.target_part)
        if part not in cache:
            cache[part] = sha256(part.blob).hexdigest()
        found[name] = sha256(repr((part.content_type, cache[part], sorted(edges))).encode()).hexdigest()
    return found


def _fields(shapes, fields, cache, prefix=""):
    for s in shapes:
        key = prefix + str(s.shape_id)
        if s.shape_type == MSO_SHAPE_TYPE.GROUP:
            _fields(s.shapes, fields, cache, key + ".")
        fields["geometry/" + key] = [None if v is None else round(v / 12700, 3)
                                     for v in (s.left, s.top, s.width, s.height)] + [s.rotation]
        if s._element.tag.endswith("}pic"):
            for rid in s._element.xpath("./p:blipFill/a:blip/@r:embed"):
                fields["media/" + key] = cache[s.part.related_part(rid)]
            fields["crop/" + key] = [dict(x.attrib) for x in s._element.xpath("./p:blipFill/a:srcRect")]
        if s.has_text_frame:
            fields["text/" + key] = s.text
        if s.has_table:
            for i, row in enumerate(s.table.rows, 1):
                for j, cell in enumerate(row.cells, 1):
                    fields[f"cells/{key}/R{i}C{j}"] = cell.text
        if s.has_chart:
            # Includes scatter x/y values and labels without assuming one chart type.
            fields["chart/" + key + "/titles"] = s.chart._element.xpath(".//c:title//a:t/text()")
            for i, ser in enumerate(s.chart._element.xpath(".//c:ser"), 1):
                for child in ser:
                    tag = child.tag.rsplit("}", 1)[-1]
                    values = [v.text for v in child.iter() if v.tag.endswith("}v")]
                    if values:
                        fields[f"chart/{key}/series{i}/{tag}"] = values


def _snapshot(path):
    prs = Presentation(str(path))
    cache = {}
    shared = _dependencies(prs.part, cache, shared=True)
    notes_master = {}
    for rel in prs.part.rels.values():
        if rel.reltype.endswith("/notesMaster"):
            notes_master = _dependencies(rel.target_part, cache)
    pages = []
    # Access via rId. prs.slides would renumber non-sequential slide part names.
    for sid in prs._element.xpath("./p:sldIdLst/p:sldId"):
        slide = prs.part.related_slide(sid.rId)
        parts = _dependencies(slide.part, cache)
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        fields = dict(identity=[sid.id, sid.rId, str(slide.part.partname)],
                      layout=str(slide.slide_layout.part.partname),
                      notes=notes.text if notes is not None else None)
        _fields(slide.shapes, fields, cache)
        pages.append((fields, parts))
    return pages, shared, notes_master


def _changed(a, b):
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])


def _excerpt(a, b):
    # Center long before/after text or value lists on their first difference.
    strings = [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in (a, b)]
    if max(map(len, strings)) <= 160:
        return [a, b]
    pos = next((i for i, pair in enumerate(zip_longest(*strings)) if pair[0] != pair[1]), 0)
    start = max(0, pos - 48)
    return [("…" if start else "") + x[start:start+160] +
            ("…" if len(x) > start+160 else "") for x in strings]


def _page(n, old, new):
    a, pa = old or ({}, {})
    b, pb = new or ({}, {})
    keys = _changed(a, b)
    parts = _changed(pa, pb)
    changes = {key.split("/")[0] for key in keys}
    for path in parts:
        changes.add(path.split("/")[2] if path.startswith("/ppt/") else "other")
    if not old or not new:
        changes.add("added" if new else "removed")
    return dict(page=n, changed=bool(changes), changes=sorted(changes), parts=parts,
                field_count=len(keys), before_after={k: _excerpt(a.get(k), b.get(k)) for k in keys[:16]})


def _visual(report, old, new, counts):
    import fitz
    from PIL import Image, ImageChops
    report["before_pdf_sha256"], report["after_pdf_sha256"] = digest(old), digest(new)
    with fitz.open(str(old)) as a, fitz.open(str(new)) as b:
        if not (a.is_pdf and b.is_pdf) or (len(a), len(b)) != counts:
            raise ValueError("expected a PDF page per slide in each version")
        engines = [[d.metadata.get(k) for k in ("creator", "producer")] for d in (a, b)]
        report["pdf_engines"] = engines
        if engines[0] != engines[1]:
            raise ValueError("PDF creator/producer differs, re-export with the same software")
        if not any(engines[0]):
            report["warnings"].append("No PDF producer metadata, confirm matching export settings")
        for page, x, y in zip(report["pages"], a, b):
            if x.rect != y.rect:
                page["visual"] = dict(size_changed=True)
            else:
                images = []
                for p in (x, y):
                    pix = p.get_pixmap(dpi=72, colorspace=fitz.csRGB, alpha=False)
                    images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
                diff = ImageChops.difference(*images)
                red, green, blue = diff.split()
                mask = ImageChops.lighter(red, ImageChops.lighter(green, blue))
                page["visual"] = dict(dpi=72, bbox=mask.getbbox(),
                                      pixels=diff.width*diff.height-mask.histogram()[0])
                if not page["visual"]["pixels"]:
                    continue
            page["changed"] = True
            page["changes"].append("visual")


def compare(before, after, *, allowed=None, before_pdf=None, after_pdf=None):
    """Compare by ordinal. An explicit allowlist also locks sequence and shared resources."""
    report = dict(issues=[], warnings=[], pages=[], changed_pages=[], allowed=None,
                  geometry="x, y, width, height (pt, in parent), rotation (deg)")
    issues = report["issues"]
    try:
        report["before_sha256"], report["after_sha256"] = digest(before), digest(after)
        a, ga, ma = _snapshot(before)
        b, gb, mb = _snapshot(after)
        report["pages"] = [_page(i, x, y) for i, (x, y) in enumerate(zip_longest(a, b), 1)]
        report["shared_changes"] = _changed(ga, gb)
        report["notes_master_changes"] = _changed(ma, mb)
        if not ma and mb:
            report["warnings"].append("A notes master was added, check new speaker notes")
        if allowed is not None:
            if any(type(n) is not int or not 1 <= n <= len(a) for n in allowed):
                issues.append("invalid allowed page number")
            else:
                report["allowed"] = sorted(set(allowed))
            if len(a) != len(b) or any("identity" in p["changes"] for p in report["pages"]):
                issues.append("slide count, order or identity changed")
            if ga != gb or (ma and ma != mb):
                issues.append("presentation, master, layout, theme or shared resources changed")
            if not ma and mb and not any("notes" in p["changes"] and p["page"] in allowed
                                         for p in report["pages"]):
                issues.append("unrequested notes master")
    except Exception as exc:
        issues.append(f"version check failed: {type(exc).__name__}: {exc}")
        return report
    if before_pdf is not None or after_pdf is not None:
        try:
            if not (before_pdf and after_pdf):
                raise ValueError("supply both PDFs")
            _visual(report, before_pdf, after_pdf, (len(a), len(b)))
        except Exception as exc:
            issues.append(f"PDF comparison failed: {type(exc).__name__}: {exc}")
    for p in report["pages"]:
        if p["changed"]:
            report["changed_pages"].append(p["page"])
            if allowed is not None and p["page"] not in allowed:
                issues.append(f"p{p['page']} unrequested change: {', '.join(p['changes'])}")
    return report


def restore(saved, expected, destination):
    data = Path(saved).read_bytes()
    actual = sha256(data).hexdigest()
    if actual != expected.lower():
        raise ValueError("preserved version SHA-256 mismatch")
    with Path(destination).open("xb") as out:
        out.write(data)
    if digest(destination) != actual:
        raise IOError("restored file verification failed")
    return dict(restored=str(destination), sha256=actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="mode")
    check = sub.add_parser("diff")
    check.add_argument("before")
    check.add_argument("after")
    check.add_argument("--allow", type=int, nargs="*", help="only these 1-based pages may change")
    check.add_argument("--before-pdf")
    check.add_argument("--after-pdf")
    check.add_argument("--out", type=Path)
    undo = sub.add_parser("restore")
    for key in ("saved", "expected_sha256", "destination"):
        undo.add_argument(key)
    args = parser.parse_args()
    try:
        if args.mode == "restore":
            print(json.dumps(restore(args.saved, args.expected_sha256, args.destination)))
        else:
            result = compare(args.before, args.after, allowed=args.allow,
                             before_pdf=args.before_pdf, after_pdf=args.after_pdf)
            body = json.dumps(result, ensure_ascii=False, indent=2)
            if args.out:
                with args.out.open("x", encoding="utf-8") as f:
                    f.write(body)
                print(json.dumps({k: result[k] for k in ("issues", "warnings", "changed_pages")}))
            else:
                print(body)
            sys.exit(int(bool(result["issues"])))
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
