"""Read-only OOXML impact analysis for edits that may affect neighbouring slides."""
from collections import defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import posixpath
from urllib.parse import unquote
from zipfile import ZipFile

from lxml import etree as ET


_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_XSI = "{http://www.w3.org/2001/XMLSchema-instance}"
_R = ("http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "http://purl.oclc.org/ooxml/officeDocument/relationships")


def _hash(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _filehash(path):
    with Path(path).open("rb") as f:
        h = sha256()
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
        return h.hexdigest()


def _value(el, name, value):
    # Some attributes encode namespace prefixes as values, not expanded XML names.
    if name == _MC + "Ignorable" or (el.tag == _MC + "Choice" and name == "Requires"):
        return sorted(el.nsmap.get(token, token) for token in value.split())
    if name == _XSI + "type" or name in {_MC + k for k in ("PreserveAttributes", "PreserveElements", "ProcessContent")}:
        return [(el.nsmap.get(t.split(":")[0]), t.split(":")[1])
                if ":" in t else (el.nsmap.get(None), t) for t in value.split()]
    return value


def _xml(el):
    """Preserve element order, formatting properties, extension data and literal whitespace."""
    attrs = sorted((k, _value(el, k, v)) for k, v in el.items())
    body = el.text
    if len(el) and body and not body.strip():
        body = None
    return el.tag, attrs, body, [(_xml(c), c.tail if c.tail and c.tail.strip() else None) for c in el]


def _index(items, key, part):
    out = {}
    for e in items:
        k = e.get(key)
        if not k or k in out:
            raise ValueError(f"{part}: missing or duplicate {key} {k!r}")
        out[k] = e
    return out


class _Package:
    def __init__(self, z):
        self.z = z
        names = z.namelist()
        self.names = set(names)
        if len(self.names) != len(names):
            raise ValueError("duplicate ZIP member names")
        self.cache = {}
        self.rels = {}
        self.external = set()
        types = self.read_xml("[Content_Types].xml")
        self.defaults = _index(types.findall("{*}Default"), "Extension", "[Content_Types].xml")
        self.overrides = _index(types.findall("{*}Override"), "PartName", "[Content_Types].xml")
        docs = [t for _, kind, external, t in self.edges("") if kind.endswith("/officeDocument") and not external]
        if len(docs) != 1:
            raise ValueError("missing or ambiguous presentation relationship")
        self.doc = docs[0]
        pres = self.read_xml(self.doc)
        rels = {rid: (kind, ext, t) for rid, kind, ext, t in self.edges(self.doc)}
        self.order = []
        for sid in pres.findall("./{*}sldIdLst/{*}sldId"):
            rid = next((sid.get("{" + ns + "}id") for ns in _R if sid.get("{" + ns + "}id")), None)
            if rid not in rels or not rels[rid][0].endswith("/slide") or rels[rid][1]:
                raise ValueError(f"{self.doc}: missing slide relationship {rid!r}")
            self.order.append((sid.attrib["id"], rid, rels[rid][2]))
        if not self.order or any(len(set(column)) != len(self.order) for column in zip(*self.order)):
            raise ValueError("missing or duplicate slide identity")
        self.defaults_digest = _hash([_xml(e) for e in pres if ET.QName(e).localname in
                                     ("sldSz", "notesSz", "defaultTextStyle", "embeddedFontLst")])

    def read_xml(self, name):
        try:
            parser = ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                  remove_comments=True, remove_pis=True)
            root = ET.fromstring(self.z.read(name), parser)
            if root.getroottree().docinfo.doctype:
                raise ValueError("DOCTYPE is not an Office part")
            return root
        except Exception as exc:
            raise ValueError(f"{name}: {exc}") from exc

    def edges(self, name):
        if name in self.rels:
            return self.rels[name]
        base, file = posixpath.split(name)
        rp = posixpath.join(base, "_rels", file + ".rels")
        links = []
        if rp in self.names:
            rows = _index(self.read_xml(rp), "Id", rp)
            for rid, rel in rows.items():
                kind = rel.attrib["Type"]
                mode = rel.get("TargetMode", "Internal")
                dest = rel.attrib["Target"]
                if not dest or mode not in ("Internal", "External"):
                    raise ValueError(f"{rp}: invalid relationship {rid}")
                external = mode == "External"
                if external:
                    self.external.add((rp, rid))
                else:
                    path, marker, fragment = dest.partition("#")
                    path = posixpath.normpath(posixpath.join(base, path)).lstrip("/") if path else name
                    if path not in self.names:
                        path = unquote(path)
                    if path not in self.names:
                        raise ValueError(f"{rp}: {rid} references missing {path!r}")
                    dest = path + marker + fragment
                links.append((rid, kind, external, dest))
        self.rels[name] = sorted(links)
        return self.rels[name]

    def fingerprint(self, name):
        if name not in self.cache:
            entry = self.overrides.get("/" + name)
            if entry is None:
                entry = self.defaults.get(name.rsplit(".", 1)[-1])
            if entry is None:
                raise ValueError(f"missing content type for {name}")
            mime = entry.attrib["ContentType"]
            is_xml = name.lower().endswith(".xml") or mime.endswith(("+xml", "/xml"))
            code = _hash(_xml(self.read_xml(name))) if is_xml else sha256(self.z.read(name)).hexdigest()
            self.cache[name] = dict(content=code, mime=mime, relationships=_hash(self.edges(name)))
        return self.cache[name]

    def walk(self, page):
        slide = self.order[page - 1][2]
        roots = [(slide, (slide,))]
        for _, kind, ext, t in self.edges(self.doc):
            if not ext and kind.rsplit("/", 1)[-1] in ("font", "tableStyles"):
                roots.append((t, (self.doc, t)))
        queue = deque(roots)
        paths = {}
        while queue:
            part, path = queue.popleft()
            if part in paths:
                continue
            paths[part] = path
            self.fingerprint(part)
            for rid, kind, external, dest in self.edges(part):
                key = kind.rsplit("/", 1)[-1]
                # The edge itself is signed. Don't descend via hyperlinks to other
                # slides, notes back-links, or sibling layouts on the same master.
                if external or key == "slide" or (key == "slideLayout" and part != slide):
                    continue
                child = dest.partition("#")[0]
                queue.append((child, path + (rid, child)))
        return paths

    def inventory(self):
        paths, owners = {}, defaultdict(set)
        for p in range(1, len(self.order) + 1):
            try:
                paths[p] = self.walk(p)
            except Exception as exc:
                raise ValueError(f"p{p}: {exc}") from exc
            for part in paths[p]:
                owners[part].add(p)
        return paths, owners


def compare(before, after, allowed):
    """Inspect the actual saved ZIPs. The allowlist uses one-based slide numbers."""
    report = dict(issues=[], warnings=[], pages=[], changed_pages=[], shared=[], status="unverified")
    issues = report["issues"]
    try:
        report.update(before_sha256=_filehash(before), after_sha256=_filehash(after))
        with ZipFile(before) as za, ZipFile(after) as zb:
            a, b = _Package(za), _Package(zb)
            if not isinstance(allowed, (list, tuple, set, frozenset)) or any(
                    type(k) is not int or not 1 <= k <= len(a.order) for k in allowed):
                raise ValueError("invalid allowed pages, expected one-based page numbers")
            editable = set(allowed)
            report["allowed"] = sorted(editable)
            if len(a.order) != len(b.order):
                raise ValueError(f"slide count changed: {len(a.order)} to {len(b.order)}")
            if a.doc != b.doc or a.defaults_digest != b.defaults_digest:
                issues.append("presentation path, slide/notes size, embedded fonts or default text style changed")
            pa, oa = a.inventory()
            pb, ob = b.inventory()
            for name in sorted(oa.keys() | ob.keys()):
                pages = oa[name] | ob[name]
                if pages & editable and pages - editable:
                    report["shared"].append(dict(part=name, edited=sorted(pages & editable),
                        protected=sorted(pages - editable), changed=a.cache.get(name) != b.cache.get(name)))
            for i, (left, right) in enumerate(zip(a.order, b.order), 1):
                row = dict(page=i, protected=i not in editable, before=left[2], after=right[2],
                           parts_before=len(pa[i]), parts_after=len(pb[i]), changes=[])
                report["pages"].append(row)
                if left != right:
                    issues.append(f"p{i}: slide identity or order changed")
                for name in sorted(pa[i].keys() | pb[i].keys()):
                    x = a.cache[name] if name in pa[i] else {}
                    y = b.cache[name] if name in pb[i] else {}
                    if x == y:
                        continue
                    fields = sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))
                    row["changes"].append(dict(part=name, fields=fields, before=x, after=y,
                        old_path=pa[i].get(name), new_path=pb[i].get(name),
                        shared_with_edited=sorted(((oa[name] | ob[name]) & editable) - {i})))
                    if row["protected"]:
                        issues.append(f"p{i}: protected {name} changed ({', '.join(fields)})")
                if row["changes"] or left != right:
                    report["changed_pages"].append(i)
            if a.external or b.external:
                report["warnings"].append("Only external relationship addresses were checked; review linked content separately.")
            report["status"] = "blocked" if issues else "structure_compared"
    except Exception as exc:
        issues.append(f"cannot verify protected resources: {type(exc).__name__}: {exc}")
    return report


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before")
    cli.add_argument("after")
    cli.add_argument("--allow", type=int, nargs="*", default=[])
    opts = cli.parse_args()
    result = compare(opts.before, opts.after, opts.allow)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(result["issues"])))
