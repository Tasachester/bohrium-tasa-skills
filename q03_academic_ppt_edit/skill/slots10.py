"""Reuse an unambiguous template text slot when its inherited dimensions are missing."""
from collections import Counter
from contextlib import contextmanager
import layout


def _recover(slide, row):
    slots = dict(row.get("slots", {}))
    reserved = {v for v in slots.values() if type(v) is int}
    source = list(slide.slide_layout.placeholders)
    targets = list(slide.placeholders)
    unique = Counter(s.placeholder_format.idx for s in targets)
    recovered = {}
    for role, types in (("title", ("TITLE", "CENTER_TITLE")),
                        ("body", ("BODY", "OBJECT", "SUBTITLE"))):
        if not row.get(role) or slots.get(role, "auto") != "auto":
            continue
        candidates = [s for s in targets if s.placeholder_format.idx not in reserved
                      and str(s.placeholder_format.type).split()[0] in types]
        if len(candidates) != 1 or layout.bounds(candidates[0]):
            continue
        shape = candidates[0]
        idx = shape.placeholder_format.idx
        matching = [s for s in source if s.placeholder_format.idx == idx]
        if unique[idx] != 1 or len(matching) != 1 or not shape.has_text_frame or shape.text.strip():
            continue
        parent = matching[0]
        if parent.placeholder_format.type != shape.placeholder_format.type:
            continue
        if any(s.rotation or s._element.xpath(
                './p:nvSpPr/p:cNvPr[@hidden="1" or @hidden="true"]') for s in (shape, parent)):
            continue
        slots[role] = idx
        recovered[role] = idx
    return ({**row, "slots": slots} if recovered else row), recovered


@contextmanager
def install(report):
    """One CLI process only. The base renderer and all read-back checks remain in use."""
    original = layout.make

    def make(slide, row, plan, W, H, n, root, work, log):
        if "edits" in plan:
            return original(slide, row, plan, W, H, n, root, work, log)
        local, recovered = _recover(slide, row)
        # Binding a real slot with missing dimensions lets layout.label assign
        # the same local rectangle as the old text box, with its true role.
        result = original(slide, local, plan, W, H, n, root, work, log)
        for role, idx in recovered.items():
            item = next(t for t in log["text"] if t["role"] == role and t["slot"] == idx)
            report.setdefault("recovered_slots", []).append(dict(
                page=n, layout=row["layout"], role=role, idx=idx, shape=item["shape"],
                box_pt=item["box"], reason="missing template extent; local geometry"))
        return result

    layout.make = make
    try:
        yield
    finally:
        layout.make = original
