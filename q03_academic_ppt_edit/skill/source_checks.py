"""Conservative literal checks. Matching text is not proof of scientific meaning."""
from collections import Counter
import re
import unicodedata


def canon(text):
    return unicodedata.normalize('NFKC', text).replace("−","-").replace("μ","µ").replace("⁄","/").replace("∕","/")


# Literal quantities only. Never infer a missing unit or equivalent precision.
# A denominator or exponent belongs to its unit: 9.25 cm is not 9.25 cm/s.
ATOM = (r'(?:°[CF]|%|[µkcmn]?m|ft|ms|[µn]?s|[kµmn]?g|[kMG]?Hz|[kM]?Pa|[µm]?L|'
        r'mV|V|kW|W|[µm]?mol|[CK]|毫米|厘米|毫秒|千克|公斤|克|米|秒)')
POWER = r'(?:\^?[+\-]?[123](?!\d))?'
UNIT = ATOM + POWER + r'(?:\s*(?:[/·⋅]|per\b)\s*' + ATOM + POWER + r')*'
NUMBER = r'[+\-±]?(?:(?:\d{1,3}(?:,\d{3})+)|\d+)(?:\.\d+)?(?:[eE][+\-]?\d+)?'
MEASURE = re.compile(r'(?<![\d.])(?P<value>' + NUMBER + r')\s*'
                     r'(?P<unit>' + UNIT + r')(?![A-Za-zµ])')


def quantities(text):
    return Counter((m['value'].replace(',', ''), re.sub(r'\s+', '', m['unit']))
                   for m in MEASURE.finditer(canon(text)))


def prose(row):
    body=row.get('body', [])
    fields=[row.get(k, '') for k in ('title','notes','claim','transition','qa','uncertainty')]
    fields.extend([body] if isinstance(body,str) else body)
    for fig in [row.get('figure') or {}, *row.get('extra_figures',[])]:
        fields.append(fig.get('caption', ''))
        if not fig.get('data'):
            fields.extend(str(cell) for line in fig.get('table',[]) for cell in line)
            for series in fig.get('series',{}).values():
                fields.extend(f"{category}: {v} {fig.get('unit','')}" for category,v in
                              zip(fig.get('categories',[]),series) if v is not None)
    return [s for s in fields if isinstance(s, str) and s.strip()]


def check_quantities(row, sources, issues, warnings, edits=None):
    """For edits, parse the *whole field*, and inspect only newly introduced quantities."""
    new=set()
    if edits is None:
        for text in prose(row):
            new.update(quantities(text))
    else:
        for before,after in edits:
            new.update(quantities(after)-quantities(before))
            if quantities(before) and not quantities(after) and re.fullmatch(
                    r"\s*[+−±-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?\s*",after):
                issues.append(f"measurement lost unit: {before!r} -> {after!r}; verify the recorded unit")
    cited=set()
    for e in sources:
        cited.update(quantities(e.get('quote','')))
    verified=[]
    for v,unit in sorted(new):
        record={'value':v,'unit':unit,'status':'located_literal'}
        if (v,unit) not in cited:
            exceptions=[d for d in row.get('quantity_review',[]) if isinstance(d,dict)
                        and (v,unit) in quantities(d.get('value','')) and d.get('reason','').strip()
                        and type(d.get('ref')) is int and 1<=d['ref']<=len(row.get('evidence',[]))
                        and row['evidence'][d['ref']-1] in sources]
            if exceptions:
                d=exceptions[0]
                record.update(status='manual_review',ref=d['ref'],reason=d['reason'])
                warnings.append(f"review nonliteral {v} {unit}: {d['reason']}")
            else:
                record['status']='unlocated'
                issues.append(f"unlocated measurement {v} {unit}: cite a literal passage or supply quantity_review "
                              "with source ref and derivation/unit justification")
        else:
            record['refs']=[i for i,e in enumerate(row['evidence'],1)
                            if e in sources and (v,unit) in quantities(e.get('quote',''))]
        verified.append(record)
    return verified



def named_pairs(lines):
    """Conservative label/value pairs: only explicit separators, same units and short labels."""
    for line in lines:
        text=canon(line)
        for m in MEASURE.finditer(text):
            head=re.split(r"[.!?。；;，,\n]",text[:m.start()])[-1].strip()
            if head.endswith((':','=')) and 1<=len(head[:-1].strip())<=50:
                yield head[:-1].strip().casefold(),m['value'].replace(',', ''),re.sub(r'\s+','',m['unit'])


def check_owners(row,sources,issues,warnings,edits=None):
    known={}
    for n,e in enumerate(row.get('evidence',[]),1):
        if e not in sources:
            continue
        for key,value,unit in named_pairs([e.get('quote','')]):
            known.setdefault((key,unit),{}).setdefault(value,[]).append(n)
    if edits is not None:
        pairs=set()
        for before,after in edits:
            pairs.update(set(named_pairs([after]))-set(named_pairs([before])))
    else:
        lines=prose(row)
        for fig in [row.get('figure') or {}, *row.get('extra_figures',[])]:
            lines.extend(f"{r[0]}: {r[1]}" for r in fig.get('table',[]) if len(r)==2)
        pairs=set(named_pairs(lines))
    results=[]
    for key,value,unit in sorted(pairs):
        values=known.get((key,unit))
        if not values:
            continue
        item=dict(key=key,value=value,unit=unit,source_values=values)
        if len(values)>1:
            item['status']='ambiguous'
            warnings.append(f"multiple source values for {key} ({unit}); inspect contexts")
        elif value not in values:
            item['status']='mismatch'
            issues.append(f"quantity owner mismatch: {key} shows {value} {unit}, source {list(values)}")
        else:
            item['status']='matched'
        results.append(item)
    return results
