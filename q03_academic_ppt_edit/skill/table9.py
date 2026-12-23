"""Expand keyed CSV updates into ordinary, permission-checked native table edits."""
from copy import deepcopy
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re


def _require(ok, msg):
    if not ok:
        raise ValueError("sync_column: " + msg)


def _name(value):
    return (isinstance(value, str) and bool(value) and value == value.strip()
            and not any(ord(c) < 32 for c in value))


def _source(root, name):
    _require(_name(name) and not Path(name).anchor and not name.startswith("@"),
             "use a relative source path")
    path = (root / name).resolve()
    _require(path.is_relative_to(root) and path.is_file(), "missing or out-of-root source")
    return path


def _values(root, op, slide):
    name, key, field = op["file"], op["key"], op["field"]
    path = _source(root, name)
    suffix = path.suffix.lower()
    _require(suffix in (".csv", ".tsv"), "expected CSV or TSV")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    _require(op.get("sha256", digest) == digest, "stale source digest")
    refs = [e for e in slide.get("evidence", []) if e.get("file") == name]
    spans = []
    for ref in refs:
        _require(ref.get("sha256", digest) == digest, "stale evidence digest")
        m = re.fullmatch(r"L([1-9]\d*)(?:-L([1-9]\d*))?", ref.get("loc", ""))
        _require(m is not None, "expected a source locator such as L2-L5")
        spans.append((int(m[1]), int(m[2] or m[1])))
    _require(spans, f"cite {name} in this slide's evidence")
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""),
                        delimiter="\t" if suffix == ".tsv" else ",", strict=True)
    names = next(reader, [])
    _require(names and all(map(_name, names)) and len(names) == len(set(names)),
             "empty, padded or duplicate headers")
    _require(key != field and key in names and field in names, "missing or ambiguous key or field")
    i, j = names.index(key), names.index(field)
    values = {}
    first = reader.line_num + 1
    for row in reader:
        last = reader.line_num
        _require(len(row) == len(names), f"ragged CSV record at line {first}")
        label, value = row[i], row[j]
        _require(_name(label) and label not in values, f"empty, padded or duplicate key at line {first}")
        _require(_name(value), f"empty, padded or multiline value at line {first}")
        _require(any(a <= first <= last <= b for a, b in spans),
                 f"line {first} missing from slide evidence")
        loc = f"L{first}" if first == last else f"L{first}-L{last}"
        values[label] = value, dict(file=name, sha256=digest, loc=loc, key=key, field=field, match=label)
        first = last + 1
    _require(values and all(1 <= a <= b <= reader.line_num for a, b in spans),
             "no data rows or evidence span out of range")
    return values


def _expand(root, plan):
    # These are the same native addressing and permission helpers used by deck.py.
    import anchor, case_rules, edit, guard, template

    starter = _source(root, plan["starter"])
    _require(starter.suffix.lower() == ".pptx", "need a PPTX starter")
    _require(sha256(starter.read_bytes()).hexdigest() == plan.get("starter_sha256"),
             "wrong starter version")
    deck = template.open_deck(starter)
    slides = edit._pages(deck)
    _require(len(slides) == len(plan["slides"]), "slide count mismatch")
    case = json.loads(_source(root, "case.json").read_text("utf-8-sig")) if (root / "case.json").exists() else {}
    out = []
    sync_targets = set()
    generated = set()
    for op in plan["edits"]:
        if op["op"] != "sync_column":
            out.append(op)
            continue
        page, sid, col = op["page"], op["shape"], op["column"]
        _require(type(page) is int and 1 <= page <= len(slides), "page out of range")
        _require(type(sid) is int and sid > 0, "need a native table ID")
        _require(isinstance(op["reason"], str) and op["reason"].strip(), "missing reason")
        shape = edit._shape(slides[page - 1], sid)
        _require(shape.has_table and op.get("shape_name", shape.name) == shape.name, "wrong native table")
        table = shape.table
        _require(not any(c.is_merge_origin or c.is_spanned for c in table.iter_cells()),
                 "merged table needs individual review")
        headers = [cell.text for cell in table.rows[0].cells]
        if isinstance(col, str):
            _require(_name(col) and headers.count(col) == 1, "ambiguous table column")
            col = headers.index(col) + 1
        _require(type(col) is int and 2 <= col <= len(headers), "invalid or key column")
        header = headers[col - 1]
        _require(_name(header) and op.get("column_label", header) == header, "wrong or empty column label")
        target = (page, sid, col)
        _require(target not in sync_targets, "overlapping column updates")
        sync_targets.add(target)
        values = _values(root, op, plan["slides"][page - 1])
        labels = [table.cell(r, 0).text for r in range(1, len(table.rows))]
        _require(len(labels) == len(values) and set(labels) == values.keys(),
                 "missing, extra or duplicate table row key")
        for row, label in enumerate(labels, 2):
            old = table.cell(row - 1, col - 1).text
            new, source = values[label]
            _require(_name(old), f"empty or irregular target in row {row}")
            if old == new:
                continue
            generated.add(len(out))
            out.append(dict(op="cell", page=page, shape=sid, row=row, col=col,
                            row_label=label, column_label=header, old=old, new=new,
                            reason=op["reason"], source_value=source))
    _require(out, "no changes after reconciliation")
    plan["edits"] = out
    resolved = anchor.resolve(plan, root)
    for i, op in enumerate(resolved["edits"]):
        if i in generated or op["op"] != "cell":
            continue
        if any((op["page"], op["shape"]) == (p, s)
               and (op["col"] in (1, c) or op["row"] == 1) for p, s, c in sync_targets):
            raise ValueError("sync_column: separate conflicting manual and keyed edits")
    case_rules.enforce(resolved, case)
    guard.native(deck, resolved, root)
    return plan


def expand(root, plan):
    """Return a new plan. Do not modify sources or the caller's plan."""
    try:
        copy = deepcopy(plan)
        if not any(op.get("op") == "sync_column" for op in copy.get("edits", [])):
            return copy
        return _expand(Path(root).resolve(), copy)
    except ValueError:
        raise
    except (KeyError, TypeError, AttributeError, IndexError, OSError, csv.Error) as exc:
        raise ValueError(f"sync_column: invalid input ({exc})") from exc
