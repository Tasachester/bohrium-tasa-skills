"""Dictionary-authorized within-row balances, after normalization and before key resolution."""
from decimal import Context, Decimal, DecimalException, Inexact, localcontext
import json
import re
from handoff import need


def _number(token, name):
    need(type(token) in (int, str) and
         re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", str(token)),
         f"balance {name} requires an integer or decimal string")
    try:
        value = Decimal(token)
    except DecimalException as exc:
        raise ValueError(f"invalid balance {name}") from exc
    need(value.is_finite(), f"nonfinite balance {name}")
    return value


def _residual(values, target):
    # Align every coefficient and allow enough carry digits for all additions.
    terms = [*values, target]
    places = max(x.adjusted() for x in terms) - min(x.as_tuple().exponent for x in terms)
    with localcontext(Context(prec=places + len(str(len(terms))) + 2)) as ctx:
        ctx.traps[Inexact] = True
        try:
            subtotal = sum(values, Decimal(0))
            return subtotal, subtotal - target
        except DecimalException as exc:
            raise ValueError("cannot evaluate balance exactly") from exc


def _names(values):
    return (isinstance(values, list) and values and
            all(isinstance(v, str) and v.strip() for v in values) and len(set(values)) == len(values))


def inspect_row(cfg, ledger, metric):
    """Return only failed or unevaluable checks. Do not mutate a cell or choose a version."""
    checks = cfg.get("balances", [])
    need(isinstance(checks, list), "balances must be a list")
    seen, events = set(), []
    for spec in checks:
        need(isinstance(spec, dict) and set(spec) <= {
            "id", "parts", "total", "constant", "unit", "tolerance", "basis", "metrics",
            "action", "unavailable"}, "unknown balance option")
        name = spec.get("id")
        need(isinstance(name, str) and re.fullmatch(r"[\w.-]+", name) and name not in seen,
             "supply unique balance IDs")
        seen.add(name)
        need(isinstance(spec.get("basis"), str) and spec["basis"].strip(), f"balance {name} needs a basis")
        parts = spec.get("parts")
        need(_names(parts) and len(parts) >= 2 and set(parts) <= ledger.keys(),
             f"balance {name} needs at least two distinct source columns")
        need(("total" in spec) != ("constant" in spec), f"balance {name} needs either total or constant")
        fields = list(parts)
        if "total" in spec:
            total = spec["total"]
            need(isinstance(total, str) and total in ledger and total not in parts, f"invalid total in balance {name}")
            fields.append(total)
        else:
            target = _number(spec["constant"], "constant")
        tol = _number(spec.get("tolerance"), "tolerance")
        need(tol >= 0, "negative balance tolerance")
        fail, unavailable = spec.get("action", "quarantine"), spec.get("unavailable", "flag")
        need(all(a in ("flag", "quarantine") for a in (fail, unavailable)), "invalid balance action")
        if "unit" in spec:
            need(isinstance(spec["unit"], str) and spec["unit"].strip(), "invalid balance unit")
        if "metrics" in spec:
            labels = spec["metrics"]
            need(_names(labels) and set(labels) <= cfg.get("metric", {}).get("by_name", {}).keys(),
                 "invalid balance metric filter")
            if metric not in labels:
                continue
        cells = [ledger[k] for k in fields]
        need(all(c["kind"] == "number" for c in cells), f"balance {name} requires numeric fields")
        unknown = any(c["reason"] == "unknown_metric" and c["category"] == "invalid" for c in cells)
        unit = cells[0]["target_unit"]
        if not unknown:
            need(all(c["target_unit"] == unit for c in cells) and unit == spec.get("unit", unit),
                 f"incompatible target units in balance {name}")
        bad = {k: c["reason"] for k, c in zip(fields, cells) if c["category"] != "valid"}
        if bad:
            reason, action = "balance_unavailable:" + name, unavailable
            detail = dict(unavailable=bad, fields=fields)
        else:
            values = [_number(ledger[k]["after"], k) for k in parts]
            if "total" in spec:
                target = _number(ledger[total]["after"], total)
            subtotal, diff = _residual(values, target)
            if diff.copy_abs() <= tol:
                continue
            reason, action = "balance_violation:" + name, fail
            detail = dict(parts={k: ledger[k]["after"] for k in parts}, sum=str(subtotal),
                          expected=str(target), difference=str(diff), tolerance=str(tol), target_unit=unit)
        events.append((reason, action, json.dumps(detail, ensure_ascii=False, separators=(",", ":")), ""))
    return events

def produce(out,cfg,verify=False):
    from records import require_key_types
    from handoff import dump,read
    from publish import load
    spec=cfg["balance_report"]
    need(isinstance(spec,dict) and set(spec)=={"id"} and cfg.get("balances"),"balance_report requires an id and balances")
    name=spec["id"]
    rows=load(out/"snapshot.csv")
    if name!="_row":require_key_types(read(out/"source.json"),[name])
    need(name in rows[0] and all(r[name].strip() for r in rows) and len({r[name] for r in rows})==len(rows),
         "balance report IDs must be nonempty and unique")
    states={s["row"]:s for s in load(out/"decisions.csv")}
    evidence={}
    for item in load(out/"changes.csv"):
        if item["field"]!="@rule":continue
        code,_,k=item["reason"].partition(":")
        if code not in ("balance_violation","balance_unavailable"):continue
        evidence[item["row"],k]=code.split("_",1)[1]
    result={"id":name,"rows":{},"checks":{}}
    for rule in cfg["balances"]:
        k=rule["id"]
        info=result["checks"][k]={s:[] for s in ("pass","violation","unavailable","not_applicable")}
        for row in rows:
            i=row["_row"]
            default="not_applicable" if "metrics" in rule and states[i]["metric"] not in rule["metrics"] else "pass"
            outcome=evidence.get((i,k),default)
            result["rows"].setdefault(i,{})[k]=outcome
            info[outcome].append(row[name])
        for tag in ("violation","unavailable"):
            info[tag+"_text"]="、".join(info[tag]) or "无"
    path=out/"balances.json"
    if verify:
        need(path.name in read(out/"hashes.json") and read(path)==result,"changed balance evidence")
    else:dump(path,result)
    return result

def disclosed(card,report,doc,folder):
    """Allow only contract-authorized, explicitly identified unavailable subtotals."""
    from handoff import read
    rule=card.get("disclose_unavailable")
    if not rule:return False
    need(isinstance(rule,dict) and set(rule)=={"check","basis"} and isinstance(rule["basis"],str)
         and rule["basis"].strip(),"cite the contract for disclosed checks")
    if report["status"].startswith("partial") or doc.get("status")!="ok":return False
    check=rule["check"]
    allowed="balance_unavailable:"+check
    if not all(s["review"]==allowed for s in report["quality"]["unresolved"]):return False
    detail=read(folder/"balances.json")["checks"][check]
    phrase=detail["unavailable_text"]
    note=doc.get("uncertainty","")
    template=card.get("result",{}).get("uncertainty","")
    return (bool(detail["unavailable"]) and isinstance(note,str) and phrase in note
            and isinstance(template,str) and "@json:run/balances.json#/checks/"+check+"/unavailable_text" in template)
