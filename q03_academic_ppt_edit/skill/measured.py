"""Learns unit spellings from cited measurements, not from a fixed list of dimensions."""
from collections import defaultdict
import re
from decimal import Decimal
from source_checks import canon

NUMBER=r'(?<![.0-9A-Za-z_])(?P<value>[+\-]?(?:(?:\d{1,3}(?:,\d{3})+)|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)'
# Alphanumeric unit atoms, optional Unicode powers after canonicalization, ratios and products.
ATOM=r'(?:[A-Za-zµΩΩ℧Å°%‰℃α-ωΔφ][A-Za-zµΩΩ℧Å°%‰℃α-ωΔφ]{0,12}|[\u3400-\u9fff]{1,7})(?:\^?[+-]?[0-9]+)?'
SYMBOL=ATOM+r'(?:(?:\s*[/⋅·*]\s*|\s+(?=[A-Za-zµΩ]{1,7}[\^+-]?\d))'+ATOM+r'){0,5}'
MEASURE=re.compile(NUMBER+r'\s*(?P<unit>'+SYMBOL+r')(?![A-Za-zµΩ0-9])')
ONLY=re.compile(r'^[+\-]?(?:(?:\d{1,3}(?:,\d{3})+)|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?$')
EXTRACT=re.compile(r'[\[(]\s*('+SYMBOL+r')\s*[\])]\s*$')
PLAIN={'the','a','by','all','were','was','of','to','or','under','based','times','days','months','and','for','from','than','with','data','using','subjects','cases','is','on','in','at','vs','per','an','as','are','each','we','out','groups','but','between','through','patients','samples'}
def unit(u):
    return re.sub(r'\s+','',canon(u)).replace('⋅','·')
def valid(u):
    return bool(u and u.casefold() not in PLAIN)
def values(s):
    for m in MEASURE.finditer(canon(str(s))):
        if valid(m['unit']):yield Decimal(m['value'].replace(',', '')),unit(m['unit'])
def header(s):
    m=EXTRACT.search(canon(str(s)))
    return unit(m[1]) if m and valid(m[1]) else None
def tables(row):
    for f in [row.get('figure') or {},*row.get('extra_figures',[])]:
        if f.get('table'):yield f['table']
    if row.get('_native_tables'):yield from row['_native_tables']
def source_rows(row,refs):
    """Expand a header unit only when the source itself states it and the row has a single numeric field."""
    for j,ref in enumerate(row.get('evidence',[]),1):
        if ref not in refs or not ref.get('quote'):continue
        text=canon(ref['quote'])
        found=re.findall(r'[\[(]\s*('+SYMBOL+r')\s*[\])]',text)
        found={unit(s) for s in found if valid(s)}
        if len(found)!=1:continue
        u=next(iter(found))
        for line in re.split(r'[;\n。]|(?<!\d)\.|\.(?!\d)',text):
            m=re.fullmatch(r'\s*([^,;:=|\t]{1,50}?)\s*[:,=|\t]\s*([+\-]?(?:(?:\d{1,3}(?:,\d{3})+)|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*',line)
            if m:yield m[1].casefold().strip(),Decimal(m[2].replace(',', '')),u,j
def verify(row,refs,facts,issues,warnings,edits):
    from contrasts import fold,boundaries,lines
    all_values=defaultdict(set);pairs=defaultdict(lambda:defaultdict(set))
    for source in refs:
        for value,u in values(source.get('quote','')):all_values[value].add(u)
    for u,by in facts.items():
        if not valid(u):continue
        for key,vals in by.items():
            for v in vals:
                all_values[v].add(u)
                pairs[key][u].add(v)
    for binding in row.get('bindings',[]):
        if binding.get('source_key'):
            key=fold(binding['source_key'])
            if key in pairs:pairs[fold(binding['key'])]=pairs[key]
    if not pairs and not all_values:return
    approved=set()
    for d in row.get('quantity_review',[]):
        if d.get('reason') and type(d.get('ref')) is int and 1<=d['ref']<=len(row.get('evidence',[])) and row['evidence'][d['ref']-1] in refs:
            approved.update(values(d.get('value','')))
    changed=None if edits is None else [fold(after) for _,after in edits]
    def emit(msg,raw):
        dest=issues if changed is None or any(raw and (raw in z or z and z in raw) for z in changed) else warnings
        if msg not in dest:dest.append(msg)
    def test(field,key,value,u,raw):
        if (value,u) in approved:return
        if key in pairs and len(pairs[key])==1:
            original,ev=next(iter(pairs[key].items()))
            if original!=u:
                emit(f'unit mismatch in {field}: {key} shows {u}, source has {original}',raw)
            elif len(ev)==1 and value not in ev:
                emit(f'quantity owner mismatch in {field}: {key} shows {value} {u}, source {next(iter(ev))} {u}',raw)
        elif value in all_values and u not in all_values[value] and len(all_values[value])==1:
            emit(f'unit mismatch in {field}: {value} {u}, source unit {next(iter(all_values[value]))}',raw)
    for t in tables(row):
        if len(t)<2:continue
        for record in t[1:]:
            if len(record)!=2:continue
            key=fold(record[0]);raw=fold(record[1]);u=header(t[0][1])
            matches=list(values(record[1]))
            raw=canon(str(record[1])).strip()
            if u and ONLY.fullmatch(raw):matches.append((Decimal(raw.replace(',', '')),u))
            for v,symbol in matches:
                if u and u!=symbol and u in all_values.get(v,set()):
                    emit(f'unit mismatch between table header {u} and value {v} {symbol}',raw)
                test('table',key,v,symbol,raw)
    for field,s in lines(row):
        for m in MEASURE.finditer(canon(s)):
            if not valid(m['unit']):continue
            left=fold(canon(s)[:m.start()])
            keys=[k for k in pairs if re.search(boundaries(k)+r'\s*(?:[:=,]|was|is|shows?|has|measured|recorded|returned|reached|reported|yielded|为|测得|达到|是)?\s*$',left)]
            key=max(keys,key=len) if keys else ''
            test(field,key,Decimal(m['value'].replace(',', '')),unit(m['unit']),fold(s))
