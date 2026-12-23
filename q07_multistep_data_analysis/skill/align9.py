"""Audited many-to-one join of CSV/TSV and read-only SQLite projections."""
import argparse
import collections
import csv
import json
import platform
import shutil
import sqlite3
import sys
from pathlib import Path

import records
import handoff
from handoff import dump, inside, need, read, sha

DB = {"db", "sqlite", "sqlite3"}
RESERVED = {"_row", "left_row", "right_row"}
SIDES = ("left", "right")


def spec_kind(opt):
    return opt.get("format", Path(opt["file"]).suffix.lower()[1:])


def inventory(root, cfg):
    files = {}
    for side in SIDES:
        opt = cfg[side]
        path = inside(root, opt["file"])
        kind = spec_kind(opt)
        keys = {"format", "file", "rename"}
        if kind in DB:
            need(not Path(str(path) + "-wal").exists(), "use a frozen SQLite snapshot, WAL present")
            need(("table" in opt) != ("sql" in opt), "choose table or sql")
            need("sql" in opt or "params" not in opt, "params need sql")
            if "sql" in opt:
                need(isinstance(opt["sql"], str) and opt["sql"].strip(), "empty sql")
            keys.update(("table", "sql", "params"))
        else:
            need(kind in {"csv", "tsv", "txt"}, "use CSV, TSV or SQLite")
            keys.update(("header", "encoding", "delimiter", "names"))
            need(type(opt.get("header", 1)) is int and opt.get("header", 1) >= 1, "invalid header")
        need(set(opt) <= keys, f"unsupported {side} option {sorted(set(opt) - keys)}")
        files[opt["file"]] = sha(path)
    for name in ("case.json", "task.md"):
        if (root / name).is_file():
            files[name] = sha(inside(root, name))
    return files


def validate(cfg, traces):
    need(set(cfg) <= {"left", "right", "on", "add", "basis", "where", "unmatched"},
         "unknown option in join plan")
    need(isinstance(cfg.get("basis"), str) and cfg["basis"].strip(), "document the join and exclusion basis")
    need(cfg.get("unmatched", "error") in ("exclude", "error"), "unknown unmatched policy")
    on, add, where = cfg["on"], cfg["add"], cfg.get("where", {})
    for label, pairs in (("on", on), ("add", add), ("where", where)):
        need(isinstance(pairs, dict) and (pairs or label == "where")
             and all(k.strip() and isinstance(v, str) and v.strip() for k, v in pairs.items()),
             f"{label} requires nonblank string pairs")
    left, right = [set(traces[s]["mapping"].values()) for s in SIDES]
    need(set(on) <= left and set(on.values()) <= right, "unknown join key after rename")
    need(len(set(on.values())) == len(on), "repeated right key component")
    need(set(add) <= right and len(set(add.values())) == len(add), "unknown or duplicate projection")
    need(not left.intersection(add.values()) and RESERVED.isdisjoint(left | set(add.values())),
         "output column collision or reserved locator")
    need(set(where) <= left | set(add.values()), "unknown filter column after projection")
    for side, fields in (("left", on.keys()), ("right", on.values())):
        trace = traces[side]
        if "observed_storage" in trace:
            original = {b: a for a, b in trace["mapping"].items()}
            for col in fields:
                types = set(trace["observed_storage"][original[col]]) - {"null"}
                need(len(types) <= 1 and types <= {"integer", "text"},
                     f"{side}.{col}: review mixed or non-integral key storage; use a documented projection")
    return on, add, where


def crosscheck(left, right, on, add, where, ledger):
    """Reconstruct each decision with a separate in-memory SQL left join."""
    left_cols, right_cols = list(on), list(on.values())
    source = {name: ("l", name) for name in left[0] if name != "_row"}
    source.update({target: ("r", name) for name, target in add.items()})
    keys = {}
    for i, name in enumerate(where):
        side, col = source[name]
        fields = left_cols if side == "l" else right_cols
        keys[name] = f"{side}.v{len(fields)}"
        fields.append(col)
    db = sqlite3.connect(":memory:")
    try:
        for name, data, fields in (("l", left, left_cols), ("r", right, right_cols)):
            defs = ", ".join(f"v{i} TEXT" for i in range(len(fields)))
            db.execute(f"CREATE TABLE {name}(pos INTEGER PRIMARY KEY, ref TEXT, {defs})")
            marks = ",".join(["?"] * (len(fields) + 2))
            db.executemany(f"INSERT INTO {name} VALUES ({marks})",
                           ((idx, row["_row"], *(row[k] for k in fields)) for idx, row in enumerate(data)))
        join = " AND ".join(f"l.v{i}=r.v{i}" for i in range(len(on)))
        keep = " AND ".join(f"{sqlcol}=?" for sqlcol in keys.values()) or "1"
        sql = (f"SELECT l.ref,COALESCE(r.ref,''),CASE WHEN r.ref IS NULL THEN 'unmatched' "
               f"WHEN {keep} THEN 'selected' ELSE 'filtered' END FROM l LEFT JOIN r ON {join} ORDER BY l.pos")
        observed = list(db.execute(sql, tuple(where.values())))
        need(observed == [(e["left_row"], e["right_row"], e["status"]) for e in ledger],
             "SQLite cross-check rejected join decisions")
        return dict(rows=len(observed), sql=sql, parameters=list(where.values()),
                    left_fields=left_cols, right_fields=right_cols)
    finally:
        db.close()


def match(data, traces, cfg, out):
    on, add, where = validate(cfg, traces)
    left, right = data["left"], data["right"]

    def key(row, fields, side):
        parts = tuple(row[k] for k in fields)
        need(all(v.strip() for v in parts), f"blank {side} key at row {row['_row']}")
        return parts

    lookup = {}
    for row in right:
        k = key(row, on.values(), "right")
        if k in lookup:
            raise ValueError(f"duplicate right key {k!r} at rows {lookup[k]['_row']}, {row['_row']}")
        lookup[k] = row

    ledger, selected = [], []
    uses = collections.Counter()
    for row in left:
        k = key(row, on, "left")
        ref = lookup.get(k)
        loc = dict(left_row=row["_row"], right_row=ref["_row"] if ref else "")
        failed = []
        status = "unmatched"
        if ref:
            uses[ref["_row"]] += 1
            merged = {name: row[name] for name in row if name != "_row"}
            merged.update({target: ref[name] for name, target in add.items()})
            merged.update(loc)
            failed = [f for f, value in where.items() if merged[f] != value]
            status = "filtered" if failed else "selected"
            if not failed:
                selected.append(merged)
        ledger.append(dict(**loc, status=status, key=json.dumps(k, ensure_ascii=False),
                           failed=json.dumps(failed, ensure_ascii=False)))
    unused = [r for r in right if r["_row"] not in uses]
    records.save(out / "unused_right.csv", unused, list(right[0]))
    records.save(out / "ledger.csv", ledger)
    outcomes = collections.Counter(e["status"] for e in ledger)
    counts = dict(left=len(left), right=len(right), matched=sum(uses.values()),
                  unmatched=outcomes["unmatched"], filtered=outcomes["filtered"],
                  selected=len(selected), unused_right=len(unused))
    need(len(left) == counts["matched"] + counts["unmatched"]
         and counts["matched"] == counts["filtered"] + counts["selected"]
         and len(right) == len(uses) + len(unused), "join count reconciliation failed")
    dump(out / "counts.json", counts)
    check = crosscheck(left, right, on, add, where, ledger)
    need(not counts["unmatched"] or cfg.get("unmatched") == "exclude",
         "unmatched left keys: inspect ledger.csv, document any exclusions")
    need(selected, "zero selected rows: inspect ledger.csv")
    return selected, counts, check


def program():
    return {Path(p).name: sha(p) for p in (__file__, records.__file__, handoff.__file__)}


def align(plan, root, out):
    plan_hash = sha(plan)
    cfg = read(plan)
    files = inventory(root, cfg)
    inputs, traces = {}, {}
    for side in SIDES:
        opt = cfg[side]
        rows, trace = records.table(root, opt)
        need(trace["sha256"] == files[opt["file"]], "source changed while opening")
        inputs[side], traces[side] = rows, trace
        records.save(out / f"{side}.csv", rows)
        dump(out / f"{side}.json", trace)
    for name in ("case.json", "task.md"):
        if name in files:
            shutil.copyfile(inside(root, name), out / name)
            need(sha(out / name) == files[name], "case changed while copying")
    selected, counts, check = match(inputs, traces, cfg, out)
    staged = out / "joined.pending"
    records.save(staged, selected)
    with staged.open(encoding="utf8", newline="") as stream:
        need(list(csv.DictReader(stream)) == selected, "joined.csv round trip failed")
    hashes = {p.name: sha(p) for p in sorted(out.iterdir()) if p.is_file() and p != staged}
    hashes["joined.csv"] = sha(staged)
    need(files == inventory(root, cfg) and plan_hash == sha(plan), "plan or input changed; recompute")
    audit = dict(plan=cfg, plan_sha256=plan_hash, inputs=files, counts=counts,
                 sources=traces, sqlite_check=check, outputs=hashes, code=program(),
                 python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                 key_policy="Exact text after records.table; CSV identifiers are never cast to numbers.")
    dump(out / "audit.json", audit)
    staged.replace(out / "joined.csv")
    return counts


def check_prior(plan, root, out):
    audit = read(inside(out, "audit.json"))
    need(audit["plan_sha256"] == sha(plan) and audit["plan"] == read(plan), "join plan changed; recompute")
    need(audit["code"] == program(), "join code changed; recompute")
    need(audit["inputs"] == inventory(root, audit["plan"]), "join input changed; recompute")
    need("joined.csv" in audit["outputs"] and all(sha(inside(out, name)) == value
         for name, value in audit["outputs"].items()), "join output changed; recompute")
    need(audit["counts"] == read(inside(out, "counts.json")), "counts disagree")
    return audit["counts"]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("plan", type=Path)
    args.add_argument("--root", type=Path, default=Path("/input"))
    args.add_argument("--out", type=Path, required=True)
    args.add_argument("--check", action="store_true", help="check the existing audit without writing")
    opts = args.parse_args()
    root, out = opts.root.resolve(), opts.out.resolve()
    writable = False
    try:
        if opts.check:
            counts = check_prior(opts.plan, root, out)
        else:
            need(root.is_dir() and not out.is_relative_to(root), "separate input and output")
            need(not out.exists() or not any(out.iterdir()), "choose an empty output")
            out.mkdir(parents=True, exist_ok=True)
            writable = True
            counts = align(opts.plan, root, out)
    except Exception as exc:
        if writable:
            dump(out / "failure.json", dict(status="failed", reason=str(exc), error=type(exc).__name__))
        print(f"align9: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
