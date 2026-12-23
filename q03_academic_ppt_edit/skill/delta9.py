"""Explicit paired changes from one source row, with physical row provenance."""
import re
from decimal import Decimal, localcontext, ROUND_HALF_UP
from copy import deepcopy
import data_link
from contextlib import contextmanager


@contextmanager
def exact_cells(report):
    """CLI-only adapter: keep the decimal spelling of accepted source floats in XLSX."""
    from xlsxwriter.worksheet import Worksheet
    old_parse, old_write = data_link._number, Worksheet._write_number
    conversions = report["decimal_cells"] = {}

    def parse(text, loc):
        try:
            return old_parse(text, loc)
        except ValueError as ex:
            if "would overflow or lose precision" not in str(ex):
                raise
            token = text.strip().replace("−", "-")
            raw = Decimal(token)
            value = float(token)
            if (not raw.is_finite() or not -307 <= raw.adjusted() <= 307 or
                    len(raw.as_tuple().digits) > 15 or Decimal(str(value)) != raw):
                raise
            conversions[str(value)] = dict(input=token, location=loc, old_serialization=format(value, ".16g"))
            return value

    def write(sheet, row, col, number, *args, **kw):
        if type(number) is float and str(number) in conversions:
            number = Decimal(str(number))
        return old_write(sheet, row, col, number, *args, **kw)

    try:
        data_link._number, Worksheet._write_number = parse, write
        yield
    finally:
        data_link._number, Worksheet._write_number = old_parse, old_write

TOKEN = re.compile(r"\{\{delta:([A-Za-z0-9_-]+)\}\}")


def calculate(root, spec):
    name, columns = spec["category"], [spec["first"], spec["second"]]
    data = dict(file=spec["file"], category=name, columns=columns)
    if "sha256" in spec:
        data["sha256"] = spec["sha256"]
    link = {}
    head, records = data_link._read(root, data, link)
    if any(not x.strip() or x != x.strip() for x in head):
        raise ValueError("check heading whitespace")
    unit = spec["unit"]
    if not isinstance(unit, str) or not unit.strip() or not all(
            c.endswith(("("+unit+")", "["+unit+"]", "（"+unit+"）")) for c in columns):
        raise ValueError("both headings must explicitly give the same unit")
    keys = [r[head.index(name)] for _, _, r in records]
    if any(k.strip() != k for k in keys) or keys.count(spec["key"]) != 1:
        raise ValueError("ambiguous or missing comparison key")
    _, loc, row = records[keys.index(spec["key"])]
    vals = [row[head.index(k)].strip().replace("−", "-") for k in columns]
    if not all(re.fullmatch(r"[+-]?[0-9]{1,24}(?:\.[0-9]{1,24})?", s) for s in vals):
        raise ValueError("use finite decimal cells with up to 24 digits on each side")
    a, b = map(Decimal, vals)
    if unit == "%" and any(v < 0 or v > 100 for v in (a, b)):
        raise ValueError("this percentage-point comparison requires two rates between 0 and 100")
    precision = spec["places"]
    if type(precision) is not int or not 0 <= precision <= 12:
        raise ValueError("places must be 0..12")
    with localcontext() as ctx:
        ctx.prec = 64
        exact = b - a
        rounded = abs(exact).quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
    if exact and not rounded:
        raise ValueError("nonzero difference rounded to zero; increase places")
    if "expected" in spec and Decimal(str(spec["expected"])) != exact:
        raise ValueError("declared signed difference contradicts source")
    direction = "高" if exact > 0 else "低" if exact < 0 else "持平"
    value = f"{rounded:.{precision}f}"
    labels = [re.sub(r"[\[(（][^\])）]+[\])）]$", "", k).strip() for k in columns]
    if not all(labels) or len(set(labels)) != 2:
        raise ValueError("provide distinct named group columns")
    rendered_unit = "个百分点" if unit == "%" else " " + unit
    if spec.get("language", "zh") not in ("zh","en"):
        raise ValueError("unknown comparison language")
    if spec.get("language") == "en":
        rendered_unit = " percentage points" if unit == "%" else " " + unit
        verb = "higher" if exact > 0 else "lower"
        text = (f"{labels[1]} was {verb} than {labels[0]} by {value}{rendered_unit}" if exact else
                f"{labels[1]} and {labels[0]} were equal (difference {value}{rendered_unit})")
    else:
        text = (f"{labels[1]}比{labels[0]}{direction}{value}{rendered_unit}" if exact else
                f"{labels[1]}与{labels[0]}持平（相差{value}{rendered_unit}）")
    return dict(file=data["file"], sha256=link["sha256"], loc=loc, key=spec["key"], columns=columns,
                values=vals, signed=str(exact), display=value+rendered_unit, text=text, targets=[])


def expand(root, plan):
    plan = deepcopy(plan)
    records = {key: calculate(root, spec) for key, spec in plan.pop("deltas", {}).items()}
    def apply(text, n, field):
        def bind(m):
            rec = records[m.group(1)]
            row = plan["slides"][n-1]
            line, *tail = map(int, rec["loc"][1:].split("-L"))
            end_line = tail[0] if tail else line
            for ref, item in enumerate(row.get("evidence", []), 1):
                span = re.fullmatch(r"L(\d+)(?:-L?(\d+))?", item.get("loc", ""))
                if (span and item.get("file") == rec["file"] and
                        1 <= int(span[1]) <= line <= end_line <= int(span[2] or span[1])):
                    break
            else:
                raise ValueError(f"p{n} cite {rec['file']} {rec['loc']} before deriving the comparison")
            rec["targets"].append(dict(page=n, field=field, ref=ref))
            if "个百分点" not in rec["display"] and "percentage points" not in rec["display"]:
                info = dict(value=rec["display"], ref=ref, reason=f"{rec['loc']} second minus first: "
                            f"{rec['values'][1]} - {rec['values'][0]} = {rec['signed']}; check rounding")
                reviews = row.setdefault("quantity_review", [])
                if info not in reviews:
                    reviews.append(info)
            return rec["text"]
        if not isinstance(text, str) or "{{delta:" not in text:
            return text
        new = TOKEN.sub(bind, text)
        if "{{delta:" in new:
            raise ValueError("invalid delta placeholder")
        return new
    for n, row in enumerate(plan["slides"], 1):
        for key in ("title", "claim", "body", "notes", "transition", "qa"):
            if key in row:
                val = row[key]
                row[key] = [apply(t, n, key) for t in val] if isinstance(val, list) else apply(val, n, key)
    for op in plan.get("edits", []):
        if "source_value" in op and "{{delta:" in str(op.get("new", "")):
            raise ValueError("source cell conflicts with a delta token; do not substitute imported text")
        if "new" in op:
            op["new"] = apply(op["new"], op["page"], op["op"])
    if any(not rec["targets"] for rec in records.values()):
        raise ValueError("unused delta declaration")
    return plan, records
