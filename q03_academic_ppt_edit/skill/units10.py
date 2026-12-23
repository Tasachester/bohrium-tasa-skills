"""Validate explicit percentage-point contrasts before checking direct quantities."""
from contextlib import contextmanager
from decimal import Decimal, localcontext
import csv
import io
import re

import contrasts
from contrasts import fold
from source_checks import canon

# Deliberately narrow. A subtraction must be supported by a pair, never just by a number.
_POINT = re.compile(
    r"(?:(?:at|on|after)\s+(?P<start>[^,;]{1,45})\s*,\s*)?"
    r"(?P<a>[\w][\w +()/\-]{0,63}?)\s+(?:was|is|were|are)\s+"
    r"(?P<amount>[+-]?[0-9]{1,12}(?:\.[0-9]{1,16})?)\s+percentage\s+points?\s+"
    r"(?P<direction>higher|greater|larger|more|lower|less|smaller)\s+than\s+"
    r"(?P<b>[\w][\w +()/\-]{0,63}?)"
    r"(?:\s+(?:at|on|after)\s+(?P<end>[^,;]{1,45}))?", re.I)
_TIME = re.compile(r"\b(?:at|on|after)\s+([0-9]+(?:\.[0-9]+)?)\s*"
                   r"(?:min(?:ute)?s?|h|hrs?|hours?|s(?:ec(?:ond)?s?)?|d|days?|weeks?|months?|cycles?)\b", re.I)
_TAG = re.compile(r"\s*(?:\(\s*%\s*\)|\[\s*%\s*\])\s*$")
_UNITS = {k: n for n, group in enumerate(("s sec secs second seconds", "min mins minute minutes",
          "h hr hrs hour hours", "d day days", "week weeks", "month months", "cycle cycles"))
          for k in group.split()}


def _key(text, category=""):
    text = fold(text)
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([a-z]+)?",text)
    if not m:
        return text, None
    if m[2]:
        return m[1], _UNITS.get(m[2],m[2])
    return m[1], next((_UNITS[t] for t in re.findall(r"[a-z]+",fold(category)) if t in _UNITS),None)


def _same_key(x, y):
    return x[0]==y[0] and (x[1] is None or y[1] is None or x[1]==y[1])


def _csv_pair(row, refs, a, b, anchors):
    """Read only explicit, located header+row quotations for a source-bound chart."""
    matches=[]
    for fig in [row.get('figure') or {}, *row.get('extra_figures',[])]:
        data=fig.get('data',{})
        if not data.get('sha256') or fig.get('unit')!='%':
            continue
        cols=data.get("columns",[])
        keys=[fold(_TAG.sub("",canon(c))) if _TAG.search(canon(c)) else None for c in cols]
        if any(keys.count(k)!=1 for k in (a,b)):
            continue
        names=[cols[keys.index(k)] for k in (a,b)]
        for j,ref in enumerate(row.get("evidence",[]),1):
            if ref not in refs or ref.get('file')!=data['file'] or not ref.get('quote'):
                continue
            quoted=csv.reader(io.StringIO(ref['quote']),delimiter="\t" if data['file'].lower().endswith(".tsv") else ",", strict=True)
            head=next(quoted,[])
            if len(head)!=len(set(head)) or not all(k in head for k in [data['category'],*names]):
                continue
            for cells in quoted:
                if len(cells)!=len(head):
                    continue
                label=cells[head.index(data['category'])]
                if label not in fig["categories"] or not all(_same_key(x,_key(label,data['category'])) for x in anchors):
                    continue
                pos=fig["categories"].index(label)
                raw=[cells[head.index(name)].strip() for name in names]
                if not all(re.fullmatch(r"\+?\d{1,12}(?:\.\d{1,16})?",v) for v in raw):
                    continue
                pair=list(map(Decimal,raw))
                if all(Decimal(str(fig["series"][k][pos]))==v and 0<=v<=100 for k,v in zip(names,pair)):
                    matches.append((pair,{j}))
    if len(matches)!=1:
        raise ValueError("ambiguous or absent percentage pair at the stated endpoint")
    return matches[0]


def _located(row, refs, facts, m):
    a, b = fold(m["a"]), fold(m["b"])
    if a == b:
        raise ValueError("two distinct groups required")
    anchors = {_key(t) for t in [m["start"], m["end"]] if t}
    for _, text in contrasts.lines(row):
        if _TIME.fullmatch(text):
            anchors.add(_key(text.split(maxsplit=1)[1]))
    by = facts.get("%", {})
    pair = []
    refids = None
    for label in (a, b):
        values = by.get(label, {})
        if not values:
            pair, refids = _csv_pair(row,refs,a,b,anchors)
            if any(k in by and set(by[k])!={v} for k,v in zip((a,b),pair)):
                raise ValueError("quoted rates disagree with bound table")
            break
        if len(values)>1:
            raise ValueError("ambiguous percentage for " + label)
        val, source_ids = next(iter(values.items()))
        if not val.is_finite() or not 0 <= val <= 100 or len(val.as_tuple().digits)>24 or val.as_tuple().exponent < -24:
            raise ValueError("invalid percentage for " + label)
        pair.append(val)
        refids = set(source_ids) if refids is None else refids.intersection(source_ids)
    if not refids:
        raise ValueError("cite both measured percentages together")
    contexts = [row['evidence'][i-1] for i in sorted(refids)]
    for ref in contexts:
        if ref not in refs or not ref.get("loc") or not ref.get("quote"):
            raise ValueError("missing source location")
    for e in contexts:
        times={_key(t[0].split(maxsplit=1)[1]) for t in _TIME.finditer(e["quote"])}
        if len(times)>1:
            raise ValueError("multiple time points in the cited percentage pair")
        anchors.update(times)
    if any(not _same_key(x,y) for x in anchors for y in anchors):
        raise ValueError("inconsistent endpoint or time unit")
    # Passages with no matching chart must contain both readings in the same quotation.
    # If a named pair also occurs in the chart, require a unique row for the two measurements.
    hits = []
    for fig in [row.get("figure") or {}, *row.get("extra_figures", [])]:
        series = fig.get("series", {})
        named = {}
        for key, vals in series.items():
            label = fold(_TAG.sub("", canon(key)))
            if label not in (a, b):
                continue
            if label in named or fig.get("unit") != "%":
                raise ValueError("ambiguous chart unit or label")
            named[label] = vals
        if not named:
            continue
        if set(named) != {a,b}:
            raise ValueError("chart pair incomplete")
        for i, k in enumerate(fig.get("categories", [])):
            if all(named[g][i] is not None and Decimal(str(named[g][i])) == val
                   for g, val in zip((a, b), pair)):
                hits.append(_key(k,fig.get("data",{}).get("category","")))
        if len(hits)!=1:
            raise ValueError("no unique chart row matches the cited pair")
    for key in anchors:
        if hits:
            if not _same_key(key,hits[0]):
                raise ValueError("endpoint differs from the cited chart row")
        elif not any(re.search(contrasts.boundaries(key[0]),fold(e['quote'])) for e in contexts):
            raise ValueError("endpoint missing from the cited percentages")
    with localcontext() as ctx:
        ctx.prec = 64
        diff = pair[0] - pair[1]
        amount = Decimal(m["amount"])
        stated = amount if m["direction"].lower() in ("higher","greater","larger","more") else -amount
    if amount <= 0 or diff != stated:
        raise ValueError("comparison direction or magnitude contradicts measured percentages")
    return dict(groups=[a,b],values=list(map(str,pair)),signed=str(diff),refs=sorted(refids),
                category=hits[0][0] if hits else None)


@contextmanager
def install(report):
    """Scope the adapter to one CLI command. Never change a plan, a slide or an issue list."""
    original = contrasts.verify
    records = report.setdefault("percentage_points", [])
    def verify(row, refs, facts, issues, warnings, edits):
        projected = row
        for field in ("title", "claim", "body", "notes", "transition", "qa"):
            value = row.get(field, [])
            if not value:
                continue
            pieces = []
            changed = False
            for item in ([value] if isinstance(value,str) else value):
                if not isinstance(item, str):
                    continue
                for text in contrasts.split(item):
                    m = _POINT.fullmatch(text)
                    if m and (edits is None or any(text in contrasts.split(after) and
                                                  text not in contrasts.split(before) for before,after in edits)):
                        check = dict(field=field, text=text)
                        records.append(check)
                        try:
                            check.update(_located(row,refs,facts,m),status="verified")
                        except ValueError as ex:
                            check.update(status="blocked",reason=str(ex))
                            issues.append(f"percentage point comparison in {field}: {ex}")
                        else:
                            # Only the derived quantity is not a direct measurement.
                            # The original direction, bindings and numeric checks still see the full phrase.
                            text = text[:m.start("amount")] + text[m.start("direction"):]
                            changed = True
                    pieces.append(text)
            if changed:
                if projected is row:
                    projected = dict(row)
                projected[field] = pieces
        return original(projected, refs, facts, issues, warnings, edits)
    try:
        contrasts.verify=verify
        yield
    finally:
        contrasts.verify=original
