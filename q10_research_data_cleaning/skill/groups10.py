"""Optional grouped QC, computed solely from the audited cleaning run."""
import csv
import io
import json
from decimal import Decimal
from handoff import dump, need, read
from publish import load
from records import compiled_rules, require_key_types

ISSUES = ("missing", "censored", "range", "bad_unit", "invalid")
STATES = ("eligible", "review", "unavailable", "excluded")


def compact(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def start(dimensions, metric, field, unit):
    group = {k: value if reason is None else None for k, value, reason in dimensions}
    unresolved = {k: dict(token=value, reason=reason) for k, value, reason in dimensions
                  if reason is not None}
    return dict(group=group, group_issues=unresolved, metric=metric, field=field, unit=unit,
                input=0, retained=0, **dict.fromkeys(STATES, 0), zero=0,
                **dict.fromkeys(ISSUES, 0), **{"retained_" + k: 0 for k in ISSUES},
                changed_cells=0, duplicate_rows=0, ids=[], source_rows=[], review_ids=[],
                excluded_ids=[], issue_ids=[], zero_ids=[], reason_ids={})


def record(g, rid, cell, state, decision, rule):
    status = state["status"]
    need(status in STATES and (status == "excluded") == (decision["disposition"] == "excluded"),
         "group_qc: row and numeric disposition disagree")
    retained = status != "excluded"
    g["input"] += 1
    g["retained"] += retained
    g[status] += 1
    g["ids"].append(rid)
    g["source_rows"].append(cell["row"])
    g["changed_cells"] += cell["before"] != cell["after"]
    g["duplicate_rows"] += bool(decision["group"])
    if status in ("excluded", "review"):
        g[status + "_ids"].append(rid)
    if status == "eligible" and Decimal(state["value"]) == 0:
        g["zero"] += 1
        g["zero_ids"].append(rid)

    category = cell["category"]
    flags = set()
    if category != "valid":
        flags.add("range" if category == "outlier" else category)
    # Unit faults can coexist with missing codes or malformed values.
    if (cell["unit_column"] and cell["unit"] not in rule["factors"]) or (
            category == "invalid" and cell["reason"] == "inline_unit_conflict"):
        flags.add("bad_unit")
    for name in flags:
        g[name] += 1
        if retained:
            g["retained_" + name] += 1
    if flags or status != "eligible" or g["group_issues"]:
        g["issue_ids"].append(rid)
    reasons = []
    if category != "valid":
        reasons.append("cell:" + cell["reason"])
    if "bad_unit" in flags:
        reasons.append("unit:bad_unit")
    for key in ("reasons", "review"):
        reasons.extend("row:" + r for r in decision[key].split(";") if r)
    reasons.extend("group:" + k for k in g["group_issues"])
    for code in dict.fromkeys(reasons):
        g["reason_ids"].setdefault(code, []).append(rid)


def build(out, cfg):
    spec = cfg["group_qc"]
    need(isinstance(spec, dict) and set(spec) <= {"by", "fields", "id", "basis"},
         "group_qc expects by, fields and optionally id and basis")
    raw = load(out / "snapshot.csv")
    columns = set(raw[0]) - {"_row"}
    for option in ("by", "fields"):
        items = spec.get(option)
        need(isinstance(items, list) and all(isinstance(k, str) and k in columns for k in items)
             and len(items) == len(set(items)), "group_qc: invalid or repeated " + option)
    by, fields = spec["by"], spec["fields"]
    need(fields and not set(fields).intersection(by), "group_qc: supply separate measurement fields")
    identity = spec.get("id", "_row")
    need(isinstance(identity, str) and identity in raw[0] and identity not in fields,
         "group_qc: invalid record ID column")
    basis = spec.get("basis", cfg["basis"])
    need(isinstance(basis, str) and basis.strip(), "group_qc: state the reporting basis")
    keys = list(dict.fromkeys([*by, identity]))
    require_key_types(read(out / "source.json"), [k for k in keys if k != "_row"])
    ids = [r[identity] for r in raw]
    need(all(v.strip() for v in ids) and len(set(ids)) == len(raw),
         "group_qc: record IDs must be nonblank and unique, omit id to use _row")
    rules = compiled_rules(cfg, list(columns))
    for local in list(rules.values()) or [cfg.get("rules", {})]:
        need(all(local.get(k, {}).get("type") == "number" for k in fields),
             "group_qc requires numeric rules in every metric")
    cells = {(x["row"], x["field"]): x for x in load(out / "cells.csv")
             if x["field"] in keys or x["field"] in fields}
    decisions = {x["row"]: x for x in load(out / "decisions.csv")}
    states = {(x["row"], x["field"]): x for x in load(out / "eligibility.csv")
              if x["field"] in fields}
    need(len(states) == len(raw) * len(fields), "group_qc: incomplete numeric ledger")

    def dimension(i, k):
        cell = cells[i, k]
        if cell["category"] == "valid":
            return k, cell["after"], None
        return k, cell["before"], cell["reason"]

    groups = {}
    for r in raw:
        i = r["_row"]
        if identity != "_row":
            need(cells[i, identity]["category"] == "valid", "group_qc: invalid record ID")
        dimensions = tuple(dimension(i, k) for k in by)
        for k in fields:
            c = cells[i, k]
            key = dimensions, c["metric"], k, c["target_unit"]
            if key not in groups:
                groups[key] = start(*key)
            rule = rules.get(c["metric"], cfg.get("rules", {})).get(k, {})
            record(groups[key], r[identity], c, states[i, k], decisions[i], rule)
    result = [groups[k] for k in sorted(groups, key=compact)]
    totals = read(out / "quality.json")
    for g in result:
        n = g["retained"]
        need(g["input"] == n + g["excluded"] and n == g["eligible"] + g["review"] + g["unavailable"]
             and g["zero"] <= g["eligible"], "group_qc: invalid denominators")
        g["missing_rate"] = g["missing"] / g["input"]
        g["retained_missing_rate"] = g["retained_missing"] / n if n else None
        g["eligible_rate"] = g["eligible"] / n if n else None
    for f in fields:
        section = [g for g in result if g["field"] == f]
        need(sum(g["input"] for g in section) == totals["input"] and
             sum(g["retained"] for g in section) == totals["output"], "group_qc: totals disagree")
    return dict(by=by, fields=fields, id=identity, basis=basis, groups=result)


def produce(out, cfg, root, verify=False):
    """Verify against ledgers even without access to the original source directory."""
    if "group_qc" not in cfg:
        return None
    expected = build(out, cfg)
    records = expected["groups"]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(records[0]))
    writer.writeheader()
    for row in records:
        writer.writerow({k: compact(v) if isinstance(v, (dict, list)) else v
                         for k, v in row.items()})
    data = stream.getvalue().encode("utf-8")
    table, summary = out / "grouped.csv", out / "grouped.json"
    if verify:
        need({table.name, summary.name} <= set(read(out / "hashes.json")),
             "group_qc: missing grouped evidence")
    else:
        need(not table.exists() and not summary.exists(), "group_qc: output name already used")
        table.write_bytes(data)
        dump(summary, expected)
    need(table.read_bytes() == data and compact(read(summary)) == compact(expected),
         "group_qc: grouped report differs from the ledgers")
    return expected
