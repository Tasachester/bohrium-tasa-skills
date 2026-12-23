"""Optional two-way coverage check against a declared, unique reference roster."""
import csv
import json
from pathlib import Path
from handoff import dump, need, read, sha
from publish import load
from records import evaluate, require_key_types, save, table


def _entry(key, status, roster_row, original, items):
    def array(values):
        return json.dumps(values, ensure_ascii=False)
    return dict(key=array(key), status=status, roster_row=roster_row, raw_key=array(original),
                source_rows=array([s["row"] for s in items]),
                kept_rows=array([s["row"] for s in items if s["disposition"] == "kept"]),
                excluded_rows=array([s["row"] for s in items if s["disposition"] == "excluded"]))


def _source(out, source, root, fields):
    if root is None:
        saved = read(out / "roster.json")
        trace, members = saved["source"], saved["members"]
    else:
        rows, trace = table(root, source)
        require_key_types(trace, fields)
        # Save only key material, excluding non-key data and the query text.
        trace = {k: trace[k] for k in ("file", "sha256", "format", "n", "mapping", "column_types")}
        members = [{"row": r["_row"], "raw_key": [r[f] for f in fields]} for r in rows]
    need(trace["file"] == source["file"] and
         read(out / "input-lock.json").get(source["file"]) == trace["sha256"],
         "roster input changed or missing from the input lock")
    need(members and trace["n"] == len(members) == source.get("expected_rows", len(members)),
         "empty roster or unexpected roster row count")
    need(len({m["row"] for m in members}) == len(members), "duplicate roster row number")
    main = read(out / "source.json")
    parts = list(main["partitions"].values()) if "partitions" in main else [main]
    require_key_types({"partitions": dict(enumerate([*parts, trace]))}, fields)
    return trace, members


def _expected(cfg, fields, members):
    rules = cfg.get("rules", {})
    metric = cfg.get("metric") or {}
    need(all(rules.get(f, {}).get("type", "text") in ("text", "date") for f in fields),
         "use text or date identity rules for roster keys")
    result = {}
    for member in members:
        raw = member["raw_key"]
        row = member["row"]
        need(isinstance(row, str) and row and isinstance(raw, list) and len(raw) == len(fields)
             and all(isinstance(x, str) for x in raw), "invalid roster evidence")
        record = dict(zip(fields, raw), _row=row)
        key = []
        for f in fields:
            cell = evaluate(record, f, rules.get(f, {}), {}, "", cfg["roster"]["basis"])
            value = cell["after"]
            need(cell["category"] == "valid" and value.strip(), f"invalid roster key at {row}, {f}")
            if f == metric.get("field"):
                need(value in metric["by_name"], f"unknown roster metric at {row}")
            key.append(value)
        key = tuple(key)
        if key in result:
            raise ValueError(f"duplicate roster key after normalization at rows {result[key]['row']} and {row}")
        result[key] = member
    return result


def produce(out, cfg, root, verify=False):
    """Compare coverage without altering records, key policy or QC decisions."""
    if "roster" not in cfg:
        return
    out = Path(out)
    spec = cfg["roster"]
    fields = cfg.get("key")
    need(isinstance(spec, dict) and {"source","basis"} <= set(spec) <= {"source","basis","separator"} and
         isinstance(spec["basis"], str) and spec["basis"].strip() and
         isinstance(spec["source"], dict) and spec["source"].get("file") and
         isinstance(fields, list) and fields, "roster requires key, source and basis")
    summary, ledger = out / "roster.json", out / "roster.csv"
    if verify:
        hashes = read(out / "hashes.json")
        for path in (summary, ledger):
            need(path.name in hashes and hashes[path.name] == sha(path), "roster evidence changed")
    else:
        need(root is not None and not summary.exists() and not ledger.exists(), "choose fresh roster output")
    trace, members = _source(out, spec["source"], root, fields)
    expected = _expected(cfg, fields, members)
    snapshot = load(out / "snapshot.csv")
    raw = {r["_row"]: [r[f] for f in fields] for r in snapshot}
    decisions = load(out / "decisions.csv")
    need(len(raw) == len(snapshot) == len(decisions) and raw.keys() == {s["row"] for s in decisions},
         "missing or duplicated roster evidence rows")
    observed, invalid = {}, []
    for s in decisions:
        key = tuple(json.loads(s["key"]))
        need(len(key) == len(fields) and s["disposition"] in ("kept", "excluded"), "invalid source decision")
        if "missing_or_invalid_key" in s["reasons"].split(";"):
            need(s["disposition"] == "excluded", "invalid key retained")
            invalid.append(_entry(key, "invalid_key", "", raw[s["row"]], [s]))
        else:
            observed.setdefault(key, []).append(s)

    rows = []
    for key, member in expected.items():
        items = observed.get(key, [])
        status = ("missing" if not items else
                  "matched" if any(s["disposition"] == "kept" for s in items) else "excluded")
        rows.append(_entry(key, status, member["row"], member["raw_key"], items))
    for key, items in observed.items():
        if key not in expected:
            rows.append(_entry(key, "outside", "", raw[items[0]["row"]], items))
    rows.extend(invalid)
    counts = dict.fromkeys(("matched", "missing", "excluded", "outside", "invalid_key"), 0)
    for row in rows:
        counts[row["status"]] += 1
    need(sum(counts[s] for s in ("matched", "missing", "excluded")) == len(expected), "roster balance")
    result = dict(basis=spec["basis"], fields=fields, source=trace, members=members, counts=counts,
                  expected=len(expected), observed_rows=len(decisions),
                  kept_rows=sum(s["disposition"] == "kept" for s in decisions),
                  review_rows=[s["row"] for s in decisions if s["review"] and s["disposition"] == "kept"],
                  invalid_rows=[json.loads(r["source_rows"])[0] for r in invalid],
                  missing_keys=[list(k) for k in expected if k not in observed],
                  outside_keys=[list(k) for k in observed if k not in expected])
    if "separator" in spec:
        sep=spec["separator"]
        need(isinstance(sep,str) and sep and all(sep not in part for key in [*expected,*observed] for part in key),
             "ambiguous roster separator")
        labels=[sep.join(key) for key in set(expected)|set(observed)]
        need(len(labels)==len(set(labels)),"roster label collision")
        for tag in ("missing","outside"):
            result[tag+"_labels"]=[sep.join(key) for key in result[tag+"_keys"]]
    if not verify:
        save(ledger, rows)
        dump(summary, result)
    with ledger.open(encoding="utf-8", newline="") as stream:
        data = csv.DictReader(stream, strict=True)
        need(data.fieldnames == list(rows[0]) and list(data) == rows, "roster ledger mismatch")
    need(json.dumps(read(summary), sort_keys=True) == json.dumps(result, sort_keys=True),
         "roster counts, basis or reference keys changed")
    return result
