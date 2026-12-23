"""Learns unit spellings from cited measurements, not from a fixed list of dimensions."""
from collections import defaultdict
import re
from decimal import Decimal
from source_checks import canon

NUMBER=r'(?<![.0-9A-Za-z_])(?P<value>[+\-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
# Alphanumeric unit atoms, optional Unicode powers after canonicalization, ratios and products.
ATOM=r'(?:[A-Za-zµΩΩ℧Å°%‰℃α-ωΔφ][A-Za-zµΩΩ℧Å°%‰℃α-ωΔφ]{0,12}|[\u3400-\u9fff]{1,7})(?:\^?[+-]?[0-9]+)?'
SYMBOL=ATOM+r'(?:(?:\s*[/⋅·*]\s*|\s+(?=[A-Za-zµΩ]{1,7}[\^+-]?\d))'+ATOM+r'){0,5}'
# CSV records end at a newline. Do not borrow a label from the next row.
MEASURE=re.compile(NUMBER+r'[^\S\r\n]*(?P<unit>'+SYMBOL.replace(r'\s',r'[^\S\r\n]')+r')(?![A-Za-zµΩ0-9])')
ONLY=re.compile(r'^[+\-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$')
EXTRACT=re.compile(r'[\[(]\s*('+SYMBOL+r')\s*[\])]\s*$')
PLAIN={'the','a','by','all','were','was','of','to','or','under','based','times','days','months','and','for','from','than','with','data','using','subjects','cases','is','on','in','at','vs','per','an','as','are','each','we','out','groups','but','between','through','patients','samples'}
_ZH=re.compile(r'^(千瓦时|千瓦|瓦时|毫安时|毫安|毫伏|千伏|伏特|摄氏度|开尔文|微秒|毫秒|秒钟|分钟|小时|星期|个月|千克|公斤|毫克|毫米|厘米|千米|公里|毫升|平方米|立方米|秒|克|米|升|条|项|组|个|例|件|次|台|天|周|年|人)(?=$|[^\u3400-\u9fff]|同步|记录|有|无|后|前|时|实|内|外|共|其|分|作|发|出|是|为|中|均|仍|的|样|观|测|比|并|设|采|间|一|重|正|负|按|保|持|注|累|缺|开始|结束)')
def unit(u):
    text=re.sub(r'\s+','',canon(u)).replace('⋅','·')
    # Keep compound units and unknown scientific terms intact.
    m=_ZH.match(text)
    return m[1] if m and re.fullmatch(r'[\u3400-\u9fff]+',text) else text
def valid(u):
    return bool(u and u.casefold() not in PLAIN)
def label(m):
    # A numeric tail in an alphanumeric channel ID (e.g. X-07 的...) is not a quantity.
    if re.search(r'[A-Za-z][A-Za-z0-9_]*[-–]$',m.string[:m.start()]) and re.fullmatch(r'\d+',m['value']) and re.match(r'[\u3400-\u9fff]',m['unit']):
        return True
    # Exclude the label index only, still scan all following quantities.
    if not re.fullmatch(r'\d+(?:\.\d+)?',m['value']):
        return False
    prefix=m.string[:m.start()]
    if re.search(r'(?<![A-Za-z])(?:fig(?:ure)?|tab(?:le)?)\.?\s+[Ss]?$',prefix,re.I):
        # The following word can be a caption verb or a title. Retain real
        # short unit symbols (e.g. "table 2 mg") for ordinary unit checks.
        return bool(re.fullmatch(r'[A-Za-z]{4,}|[\u3400-\u9fff]+',m['unit']))
    return bool(re.search(r'(?:^|[^\w]|[\u3400-\u9fff])(?:附?[图表]|插图|補表|图示)\s*[Ss]?$',prefix) and re.match(r'[\u3400-\u9fff]',m['unit']))
def values(s):
    for m in MEASURE.finditer(canon(str(s))):
        if not label(m) and valid(m['unit']):yield Decimal(m['value']),unit(m['unit'])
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
            m=re.fullmatch(r'\s*([^,;:=|\t]{1,50}?)\s*[:,=|\t]\s*([+\-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*',line)
            if m:yield m[1].casefold().strip(),Decimal(m[2]),u,j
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
            if u and ONLY.fullmatch(canon(str(record[1])).strip()):matches.append((Decimal(canon(str(record[1])).strip()),u))
            for v,symbol in matches:
                if u and u!=symbol and u in all_values.get(v,set()):
                    emit(f'unit mismatch between table header {u} and value {v} {symbol}',raw)
                test('table',key,v,symbol,raw)
    for field,s in lines(row):
        scan=canon(s)
        for pair in row.get('verified_pairs',[]):
            if re.sub(r'\s+','',scan)!=pair['text']:continue
            vals=pair['values']
            if not (2<=len(vals)<=9 and pair.get('unit')):continue
            # Preserve every token and rescan each number. Never discard a unit that was present.
            idx=iter(vals[:-1])
            def expand(m):
                expected=next(idx,None)
                return m[0]+' '+pair['unit'] if expected==m[0] else m[0]
            parts_for_units=re.split(r'((?:分别为|分别是|分别达到|依次为))',scan,maxsplit=1)
            if len(parts_for_units)==3:
                parts_for_units[-1]=re.sub(r'(?<![\d.])[-+]?\d+(?:\.\d+)?(?=\s*(?:和|与|及|、))',expand,parts_for_units[-1])
                scan=''.join(parts_for_units)
        for m in MEASURE.finditer(scan):
            if label(m) or not valid(m['unit']):continue
            left=fold(scan[:m.start()])
            keys=[k for k in pairs if re.search(boundaries(k)+r'\s*(?:[:=,]|was|is|shows?|has|measured|recorded|returned|reached|reported|yielded|为|测得|达到|是)?\s*$',left)]
            key=max(keys,key=len) if keys else ''
            test(field,key,Decimal(m['value']),unit(m['unit']),fold(s))
