"""Optional per-instance identity register for series-figure compilation.

The original package has no instance register.  This module is deliberately
opt-in: a brief without a usable ``instances`` table follows the original
path.  A complete table adds one narrow check that the object ID, stage,
asset, label, layer and source stay paired across panels and the exported
SVG.  Missing source digests are reported as an advisory limitation instead
of being invented or treated as proof.
"""
from collections import Counter
from hashlib import sha256
from xml.etree import ElementTree as ET

from handoff import need, read
from integrity import reuse, by_id


_FIELDS = ("panel", "stage", "id", "asset", "layer", "label", "source")


def _advisory(rows, warning):
    return {
        "mode": "advisory",
        "registered": len(rows) if isinstance(rows, list) else 0,
        "warnings": [warning],
        "instances": [],
        "counts": [],
        "svg_checked": False,
    }


def _complete(row):
    if not isinstance(row, dict):
        return False
    if any(not isinstance(row.get(k), str) or not row[k].strip()
           for k in ("panel", "id", "asset", "layer", "label", "source")):
        return False
    if type(row.get("stage")) is not int or row["stage"] <= 0:
        return False
    return any(isinstance(row.get(k), str) and row[k].strip()
               for k in ("file_sha256", "fragment_sha256"))


def _fragment_sha(value):
    return sha256(value.encode("utf8")).hexdigest()


def check(brief, plan, rules, previous=None, out=None):
    """Check an optional register against the intended and exported series.

    ``None`` means the old path has no register.  Incomplete rows are kept as
    an explicit advisory result so callers can surface the missing evidence
    without silently fabricating a digest.  Complete rows use hard checks.
    """
    if not brief or "instances" not in brief:
        return None
    rows = brief.get("instances")
    if not isinstance(rows, list) or not rows:
        return _advisory(rows, "instances table is empty or not a list")
    if not all(_complete(row) for row in rows):
        missing = []
        for index, row in enumerate(rows):
            if not _complete(row):
                missing.append(index)
        return _advisory(rows, "incomplete identity/digest rows: " + ",".join(map(str, missing)))

    index = {}
    for row in rows:
        key = (row["panel"], row["id"])
        need(key not in index, "duplicate instance in register " + str(key))
        index[key] = row

    figures = reuse(previous, plan, rules)[0] if previous else plan["figures"]
    panels = by_id(figures)
    seen = set()
    counts = Counter()
    evidence = []
    mapped = None
    if out is not None:
        mapped = by_id(read(out / "mapping.json"))
        need(set(mapped) == set(panels), "ledger panel set changed")

    for panel in figures:
        name = panel["id"]
        nodes = panel["nodes"]
        need(len(nodes) == panel["count"], "ledger count mismatch " + name)
        if mapped is not None:
            entry = mapped[name]
            need(entry["nodes"] == nodes and entry["count"] == len(nodes),
                 "ledger mapping mismatch " + name)
            svg = ET.parse(out / entry["svg"]).getroot()
            groups = [element for element in svg if "data-asset" in element.attrib]
            need(len(groups) == len(nodes) == sum("data-asset" in element.attrib
                                                  for element in svg.iter()),
                 "ledger nested or missing object group " + name)
        for ordinal, node in enumerate(nodes, 1):
            key = (name, node["id"])
            need(key in index and key not in seen, "ledger absent or duplicate object " + str(key))
            seen.add(key)
            row = index[key]
            actual_stage = node.get("stage", ordinal)
            need(type(actual_stage) is int and row["stage"] == actual_stage == ordinal,
                 "ledger stage mismatch " + str(key))
            need(node["asset"] in rules["assets"], "ledger unknown asset " + str(key))
            asset = rules["assets"][node["asset"]]
            actual = {
                "asset": node["asset"],
                "label": node["label"],
                "layer": node.get("layer", "objects"),
                "source": asset["source"],
            }
            for field, value in actual.items():
                need(value == row[field], "ledger " + field + " mismatch " + str(key))
            if row.get("file_sha256"):
                need(row["file_sha256"] == asset.get("sha256"),
                     "ledger source digest mismatch " + str(key))
            if row.get("fragment_sha256"):
                need(row["fragment_sha256"] == _fragment_sha(asset["fragment"]),
                     "ledger fragment digest mismatch " + str(key))
            if mapped is not None:
                group = groups[ordinal - 1]
                need(group.get("id") == "node-" + node["id"]
                     and group.get("data-asset") == row["asset"]
                     and group.get("data-source") == row["source"]
                     and len(group) > 0
                     and group[0].tag.split("}")[-1] == "g",
                     "ledger SVG parent mismatch " + str(key))
                need([text.text for text in group.findall("./{*}text")]
                     == [s for s in row["label"].split("\n") if s],
                     "ledger SVG label mismatch " + str(key))
            counts[(name, row["layer"], node["asset"])] += 1
            evidence.append({"panel": name, "stage": ordinal, "id": node["id"], **actual,
                             "group": "node-" + node["id"],
                             "file_sha256": row.get("file_sha256"),
                             "fragment_sha256": row.get("fragment_sha256")})
    need(seen == set(index), "ledger contains an unobserved instance")
    return {
        "mode": "strict",
        "registered": len(rows),
        "instances": evidence,
        "counts": [dict(panel=p, layer=l, asset=a, count=n)
                   for (p, l, a), n in sorted(counts.items())],
        "svg_checked": bool(out),
    }
