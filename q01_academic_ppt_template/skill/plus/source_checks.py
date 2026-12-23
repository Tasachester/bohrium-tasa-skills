"""Conservative literal checks. Matching text is not proof of scientific meaning."""
from collections import Counter
import re
import unicodedata


def canon(text):
    return unicodedata.normalize('NFKC', text).replace("−","-").replace("μ","µ").replace("⁄","/").replace("∕","/")


# Literal quantities only. Never infer a missing unit or equivalent precision.
# A denominator or exponent belongs to its unit: 9.25 cm is not 9.25 cm/s.
ATOM = (r'(?:°[CF]|%|[µkcmn]?m|ft|ms|[µn]?s|[kµmn]?g|[kMG]?Hz|[kM]?Pa|[µm]?L|'
        r'mV|V|kWh|kW|W|[µm]?mol|[CK]|毫米|厘米|毫秒|千克|公斤|克|米|秒)')
POWER = r'(?:\^?[+\-]?[123](?!\d))?'
UNIT = ATOM + POWER + r'(?:\s*(?:[/·⋅]|per\b)\s*' + ATOM + POWER + r')*'
MEASURE = re.compile(r'(?<![\d.])(?P<value>[+\-±]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?)[^\S\r\n]*'
                     r'(?P<unit>' + UNIT + r')(?![A-Za-zµ])')


def quantities(text):
    return Counter((m['value'], re.sub(r'\s+', '', m['unit']))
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


def column_literals(row,sources):
    """Match only complete records in a verified quotation starting at the header."""
    import csv,io
    by_value={}
    for i,e in enumerate(row.get('evidence',[]),1):
        name=e.get('file','').lower()
        if e not in sources or not name.endswith(('.csv','.tsv')) or not re.fullmatch(r'L1-L\d+',e.get('loc','')):continue
        try:
            grid=list(csv.reader(io.StringIO(e['quote']),delimiter='\t' if name.endswith('.tsv') else ',',strict=True))
        except csv.Error:continue
        if not grid or any(len(r)!=len(grid[0]) for r in grid) or len(set(grid[0]))!=len(grid[0]):continue
        for j,col in enumerate(grid[0]):
            match=re.search(r'(?:\(([^()]+)\)|\[([^\[\]]+)\])$',canon(col.strip()))
            if not match:continue
            unit=re.sub(r'\s+','',match[1] or match[2])
            for k,r in enumerate(grid[1:],2):
                key=(canon(r[j].strip()),unit)
                cell=dict(ref=i,record=k,field=col,key=r[0])
                by_value.setdefault(key,[]).append(cell)
                # Identical scales only. Never convert between prefixes or reinterpret a percentage.
                for latin,local in [('s','秒'),('ms','毫秒'),('mm','毫米'),('cm','厘米'),('kg','千克')]:
                    if unit in (latin,local):
                        alias=latin if unit==local else local
                        by_value.setdefault((key[0],alias),[]).append(dict(cell,header_unit=unit,display_unit=alias))
    return by_value


def verified_pdf_values(row,sources,tables,issues):
    """The only accepted cells are complete cited PDF regions re-extracted by evidence.audit."""
    import collections
    cells=collections.defaultdict(list)
    owners=collections.defaultdict(set)
    for idx,grid in tables.items():
        ref=row['evidence'][idx-1]
        if ref not in sources or 'region' not in ref or not ref['file'].lower().endswith('.pdf'):continue
        if len(grid)<2 or len(set(grid[0]))!=len(grid[0]) or any(len(r)!=len(grid[0]) for r in grid):continue
        for j,h in enumerate(grid[0][1:],1):
            m=re.fullmatch(r'(.+?)(?:\(([^()]+)\)|\[([^\[\]]+)\])',canon(h.strip()))
            if not m:continue
            u=re.sub(r'\s+','',m[2] or m[3])
            for ri,r in enumerate(grid[1:],2):
                v=canon(r[j].strip())
                if not r[0].strip() or not re.fullmatch(SCALAR,v):continue
                cells[v,u].append(dict(ref=idx,loc=ref['loc'],record=ri,field=h,key=r[0]))
                owners[canon(r[0]),u].add(v)
    # Short explicit single-owner statements only. Ambiguous comparisons stay manual.
    for text in prose(row):
        for clause in re.split(r'[。；，;\n]|,\s',canon(text)):
            for m in MEASURE.finditer(clause):
                unit=re.sub(r'\s+','',m['unit'])
                keys=[(key,vals) for (key,u),vals in owners.items() if unit==u and re.search(
                    r'(?<![A-Za-z0-9_-])'+re.escape(key)+r'(?![A-Za-z0-9_-])',clause[:m.start()])]
                if len(keys)!=1 or len(keys[0][1])!=1:continue
                key,vals=keys[0]
                between=clause[:m.start()].rsplit(key,1)[-1]
                if len(between)>15 or re.search(r'比|差|累计|合计|增幅|相对|提高|减少|增加|低于|高于|超过|不等|并非|不是|[+−=]',between):continue
                if m['value'] not in vals and (m['value'],unit) in cells:
                    issues.append(f'PDF table owner mismatch: {key} / {unit}, cited {sorted(vals)}, displayed {m["value"]}')
    return cells


def check_quantities(row, sources, issues, warnings, edits=None, tables=None):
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
    cells=column_literals(row,sources)
    if tables:
        for pair,hits in verified_pdf_values(row,sources,tables,issues).items():
            cells.setdefault(pair,[]).extend(hits)
    for v,unit in sorted(new):
        record={'value':v,'unit':unit,'status':'located_literal'}
        if (v,unit) not in cited and (v,unit) in cells:
            record.update(status='located_cell',cells=cells[v,unit])
            warnings.append(f"check series and row for {v} {unit} against source cells {cells[v,unit]}")
        elif (v,unit) not in cited:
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



# Canonical labels for exact source-page checks. A prose mention of Fig. 2
# elsewhere does not support a Fig. 2 caption on a crop taken from Fig. 1.
LABEL=re.compile(r"(?<![a-zA-Z])(?P<tag>fig(?:ure)?s?|tab(?:le)?s?|eq(?:uation)?s?|图|表|式)\.?\s*[(（]?\s*"
                 r"(?P<num>S?\d+(?:[.-]\d+)*)(?:\s*[(（]([a-z])[)）]|([a-z])(?![a-z]))?",re.I)


def labels(text):
    result=set()
    for m in LABEL.finditer(canon(text)):
        tag=m['tag'].lower()
        kind='F' if tag.startswith('fig') or tag=='图' else 'T' if tag.startswith('tab') or tag=='表' else 'E'
        result.add(kind+m['num'].upper()+(m[3] or m[4] or '').lower())
    return result


def differences(file,base,target,quote):
    """Two matched records. All columns use their declared scale, without division."""
    import io,csv
    from decimal import Decimal,localcontext
    grid=list(csv.reader(io.StringIO(quote),delimiter='\t' if file.lower().endswith('.tsv') else ',',strict=True))
    if not grid or len(grid[0]) not in (2,3) or len(set(grid[0]))!=len(grid[0]) or any(len(x)!=len(grid[0]) for x in grid):
        raise ValueError('Delta needs a key and one or two unique, unit-labelled measures in a rectangular file')
    def get(key):
        hits=[(n,r) for n,r in enumerate(grid[1:],2) if r[0].strip()==key]
        if len(hits)!=1 or not key:raise ValueError('Missing or duplicate comparison key '+key)
        return hits[0]
    if base==target:raise ValueError('Select two distinct keys')
    a,x=get(base)
    b,y=get(target)
    records=[]
    body=[]
    for i,col in enumerate(grid[0][1:],1):
        m=re.fullmatch(r'(.+?)\s*(?:\(([^()]+)\)|\[([^\[\]]+)\])',canon(col.strip()))
        if not m:raise ValueError('Specify the unit in the column header: '+col)
        label=m[1].strip()
        u=(m[2] or m[3]).strip()
        if not u or not label:raise ValueError('Empty label or unit')
        values=[canon(r[i].strip()) for r in [x,y]]
        if any(len(v)>32 or not re.fullmatch(r'[+-]?\d+(?:\.\d+)?',v) for v in values):
            raise ValueError('Delta expects plain decimal cells, with units only in headers: '+col)
        first,last=map(Decimal,values)
        with localcontext() as ctx:
            ctx.prec=72
            diff=last-first
            magnitude=last.copy_abs()-first.copy_abs()
        signed=format(diff,'+f') if diff else '0'
        result_unit='个百分点' if u=='%' else u
        status='增加' if diff>0 else '减少' if diff<0 else '持平'
        records.append(dict(file=file,field=col,base=base,target=target,base_record=a,target_record=b,base_value=values[0],
                            target_value=values[1],operation='target - base',difference=signed,unit=u,delta_unit=result_unit,
                            relative_defined=bool(first),direction=status))
        # Put the scale next to its label. A percentage point is never a relative percent.
        change='持平  0' if not diff else signed
        body.append(f'{label}    {change} 个百分点' if u=='%' else f'{label}（{result_unit}）    {change}')
        suffix='    基准为零，不计算相对变化' if not first else ''
        if first<0 or last<0:
            # Independent comparison on the magnitude scale. Preserve source precision.
            signed_magnitude=format(magnitude,'+f') if magnitude else '0'
            records[-1].update(magnitude_difference=signed_magnitude,magnitude_operation='abs(target) - abs(base)')
            suffix+=f'    绝对值变化  {signed_magnitude}'
        scale='%' if u=='%' else ''
        def operand(key,v):
            return f'{key}（{v}{scale}）' if v.startswith('-') else f'{key}  {v}{scale}'
        body.append(operand(target,values[1])+'    −    '+operand(base,values[0])+suffix)
    return records,body


def check_slide(row,checked,cited_tables=None):
    bad,warn=[],[]
    sources=[e for e,c in zip(row.get('evidence',[]),checked['evidence'])
             if c['status']!='unverified' and e['file'] not in ('case.json','task.md')
             and not e['file'].startswith('environment/')]
    if 'difference_input' in row or 'differences' in row:
        try:
            file,base,target=row['difference_input']
            refs=[e for e in sources if e['file']==file and re.fullmatch(r'L1-L\d+',e.get('loc',''))]
            if len(refs)!=1:raise ValueError('Supply the full verified data quotation')
            records,body=differences(file,base,target,refs[0]['quote'])
            if row['differences']!=records or row['body']!=body:raise ValueError('Rebuild the displayed subtraction and its records')
            checked['differences']=records
        except (ValueError,KeyError,TypeError) as exc:
            bad.append('difference: '+str(exc))
    checked['quantity_checks']=check_quantities(row,sources,bad,warn,tables=cited_tables)
    checked['owner_checks']=check_owners(row,sources,bad,warn)
    checked['table_cells']=table_cells(row,sources,bad,warn,cited_tables or {})
    checked['count_owners']=count_owners(row,sources,bad,warn)
    checked['bindings']=verify_bindings(row,sources,bad)
    from contrasts import audit
    checked['comparisons']=audit(row,sources,bad,warn)
    def anchors(refs):
        return labels('\n'.join(e.get('quote','')+' '+e.get('visual','') for e in refs))
    mentioned=labels('\n'.join(prose(row)))
    checked['labels']=sorted(mentioned)
    missing=mentioned-anchors(sources)
    if missing:
        bad.append(f'unlocated label(s) {sorted(missing)}: cite the source caption or visual observation')
    for fig in [row.get('figure') or {}, *row.get('extra_figures',[])]:
        file=fig.get('file','')
        if not file or file.startswith('@'):
            continue
        if file.lower().endswith('.pdf'):
            local=[e for e in sources if e['file']==file and e['loc']==f"p{fig.get('page')}"]
            off_page=labels(fig.get('caption',''))-anchors(local)
            if off_page:
                bad.append(f'{sorted(off_page)} not anchored to crop page: {file} p{fig.get("page")}')
        elif not any(e['file']==file and e['loc']=='image' for e in sources):
            bad.append('standalone picture needs its own image evidence: '+file)
    return bad,warn



SCALAR = r'[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?'
COUNT = r'(?:次|份|例|人|个|件|株|组|台|项|只|枚|条|种|天|样本)'
CELL = re.compile(r'(' + SCALAR + r')\s*(' + UNIT + '|' + COUNT + r')?')
TAG = re.compile(r'^(?:表|Table)\s*[Ss]?\d+(?:\.\d+)?(?:\s*[:.、-])?\s*', re.I)


def journal_claims(rows,file,grid,fragments,whole=False):
    """Conservative checks on the final outline, using all PDF rows, never the displayed subset."""
    from decimal import Decimal, InvalidOperation

    def norm(s):
        return re.sub(r'\s+', '', canon(s))

    def scalar(s):
        try:
            return Decimal(s) if re.fullmatch(SCALAR,s) else None
        except InvalidOperation:
            return None

    # A cell reference uses the PDF fragment's row including its repeated header.
    source=[dict(loc=t['loc'],region=t['region'],record=i,key=r[0],values=r[1:])
            for t in fragments for i,r in enumerate(t['grid'][1:],2)]
    index={norm(r[0]):i for i,r in enumerate(grid[1:])}
    fields={}
    for j,h in enumerate(grid[0][1:] if grid else [],1):
        h=norm(h)
        m=re.fullmatch(r'(.+?)(?:\(([^()]+)\)|\[([^\[\]]+)\])',h)
        base,u=(m[1],m[2] or m[3]) if m else (h,'')
        for alias in {base,h}:
            fields.setdefault(alias,[]).append((j,u))

    def choice(words):
        return '(?:'+'|'.join(re.escape(w) for w in sorted(words,key=len,reverse=True))+')'

    key=choice(index)
    sep=r'(?:和|及|与|、|以及)'
    group=rf'(?P<groups>{key}(?:{sep}{key}){{0,8}})'
    metric=rf'(?P<metric>{choice(fields)})'
    rank=r'(?P<mode>均为|均|都|为|是)?(?P<tie>并列|共同|同为|唯一|独占)?(?P<rank>最[高低大小多少长短])'
    statement=re.compile(r'(?P<only>仅有|只有|仅)?'+group+r'的?'+metric+
                         r'(?:(?:'+rank+r')(?:值)?(?:,?(?:为|是|达|=|:)?(?P<readout>[+-]?\d.*))?|'
                         r'(?P<op>分别为|分别是|分别达到|依次为|均为|同为|都是|为|是|达到|达|=|:)(?P<data>.+))')
    reverse=re.compile(metric+rank+r'(?:的)?(?:是|为|:)'+group)
    checks=[]
    scanned=[]
    def examine(where,text,uncertain):
        c=dict(**where,text=text,rule='manual',status='manual_review')
        checks.append(c)
        def review(why):
            c.update(reason=why)
        if uncertain:
            return review('疑问、假设、否定或限定范围需核对上下文')
        if not index or len(index)!=len(source):
            return review('没有可用的整表或行键经规范化后冲突')
        m=statement.fullmatch(text) or reverse.fullmatch(text)
        if not m:
            return review('未匹配直接断言，请核对行键、完整指标名、数值和范围')
        parts=m.groupdict()
        keys=re.findall(key,m['groups'])
        if (not keys or len(set(keys))!=len(keys) or any(k.isdigit() for k in keys)
                or not re.fullmatch(sep.join(map(re.escape,keys)),m['groups'])):
            return review('行键重复、为纯数字或无法唯一分词')
        if len(fields[m['metric']])!=1:
            return review('同名指标有多个单位，需写完整列名')
        j,unit=fields[m['metric']][0]
        values=[scalar(canon(r[j]).strip()) for r in grid[1:]]
        actual=[values[index[k]] for k in keys]
        c.update(keys=keys,column=grid[0][j],column_number=j+1,unit=unit,
                 expected=[grid[index[k]+1][j] for k in keys],
                 source_indices=[index[k] for k in keys])
        if None in actual:
            return review('数据不是单个有符号十进制数')
        errors=[]
        pending=[]
        if m['rank']:
            c.update(rule='extreme',rank=m['rank'])
            if None in values or len(values)<2:
                return review('整列不足两行或含非数值，无法确认极值')
            extreme=(max if m['rank'][-1] in '高大多长' else min)(values)
            owners=[r[0] for v,r in zip(values,grid[1:]) if v==extreme]
            c.update(extreme=str(extreme),extreme_keys=owners)
            tie=m['tie'] in ('并列','共同','同为')
            only=bool(parts.get('only')) or m['tie'] in ('唯一','独占')
            c.update(tie_required=tie,exclusive=only)
            if any(v!=extreme for v in actual):
                errors.append('指定组不是整列极值，实际为 '+'、'.join(owners))
            elif tie and len(owners)<2:
                errors.append('列中只有一个极值组，不能声称并列')
            elif only and len(owners)!=len(keys):
                errors.append('独占断言遗漏并列组 '+'、'.join(owners))
            elif len(keys)<len(owners):
                pending.append('还有并列组，核对是否应一并列出')
        data=parts.get('data') or parts.get('readout')
        if data:
            ordered=(parts.get('op') or '').startswith(('分别','依次'))
            if not m['rank']:
                c['rule']='ordered_values' if ordered else 'value'
            items=re.split(sep,data)
            shared=m['rank'] or parts.get('op') in ('均为','同为','都是')
            if not ordered and len(items)==1 and shared:
                items=items*len(keys)
            if len(items)!=len(keys) or (len(keys)>1 and not ordered and not shared):
                pending.append('组数和读数无法明确逐一对应')
            else:
                # Only the last value may supply a common unit. No conversions or rounding.
                readings=[re.fullmatch('('+SCALAR+')('+re.escape(unit)+')?',s) for s in items]
                if (not all(readings) or (unit and not readings[-1][2] and m['metric']!=norm(grid[0][j]))
                        or any(scalar(x[1]) is None for x in readings)):
                    # A different *dimension* attached to a literal is not a unit conversion.
                    observed=re.fullmatch('('+SCALAR+r')([A-Za-z°℃%µ]+)',items[-1])
                    families=(('°C','K','°F'),('mm','cm','m','µm','km'),('mL','L','µL'),('ms','s','min','h'),('N','kN'),('%',),('mg','g','kg','µg'))
                    cls=lambda x:next((i for i,a in enumerate(families) if x in a),None)
                    if observed and cls(unit) is not None and cls(observed[2]) is not None and cls(unit)!=cls(observed[2]):
                        errors.append('原表指标与明确写出的单位量纲不同')
                    else:pending.append('单位缺失、换算、限定词或复杂数值须复查')
                else:
                    c.update(displayed=[x[1] for x in readings])
                    for k,v,x in zip(keys,actual,readings):
                        if v!=scalar(x[1]):
                            errors.append(f'{k} 原表为 {v}{unit}，文中为 {x[1]}{unit}')
        c.update(status='contradiction' if errors else 'manual_review' if pending else 'verified',
                 reason='。'.join(errors+pending) or '与原表对应列一致')

    for n,row in enumerate(rows,1):
        result_page=row['role'] in ('results','secondary')
        if not result_page and not whole:
            continue
        prose_fields=[('title',row['title']),('notes',row['notes'])]
        prose_fields.extend((f'body[{i}]',s) for i,s in enumerate(row['body']))
        for field,s in prose_fields:
            where=dict(slide=n,role=row['role'],field=field,original=s)
            scanned.append(where)
            for sentence in re.split(r'[。;!\n]|(?<!\d)\.|\.(?!\d)',canon(s)):
                sentence=norm(sentence)
                uncertain=re.search(r'\?|是否|假如|若|可能|假设|推测|并非|不能|不是|不一定|未必|仅在|之中|范围内|子集|'
                                    r'排除|剔除|限定|仅比较|(?:中|内|之间|而言|来看|条件下|情况下),',sentence)
                for part in re.split(r',(?![为是达=:]?[+-]?\d)',sentence):
                    if not result_page:
                        # Do not score table numbers, lists of keys or page references as findings.
                        # Keep indirect statements for a reviewer. Only exact matches can block.
                        if not (index and fields and re.search(key,part) and re.search(metric,part) and
                                re.search(r'最[高低大小多少长短]|并列|分别|依次|均为|[为是达=:]\s*[+\-]?\d',part)):
                            continue
                        if re.search(r'文献|上轮|预试|早期|以往|前测|计划|拟定|预计|假定|模拟|基线|既往|预测|如果|例如|相比|曾经',sentence):
                            examine(where,part,True)
                            continue
                    if part and (re.search(r'最[高低大小多少长短]|并列|分别|依次|均为|[0-9]',part)
                                 or (index and re.search(key,part))):
                        examine(where,part,uncertain)
    for c in checks:
        if not c.get('source_indices'):continue
        row=rows[c['slide']-1]
        if c['rule']=='extreme':required=list(range(len(source)))
        else:required=c['source_indices']
        c['cells']=[dict(loc=source[i]['loc'],region=source[i]['region'],record=source[i]['record'],
                         key=source[i]['key'],field=c['column'],value=source[i]['values'][c['column_number']-2])
                    for i in required]
        fig=row.get('figure') or {}
        data=fig.get('data') or {}
        c['visual']=dict(kind=fig.get('kind','text'),column=data.get('columns',[]),number=data.get('pdf_table'))
        if c.get('status')!='verified':continue
        # Source rows support all claims. Only single-measure result titles must identify the displayed series.
        if c['field']=='title' and row['role'] in ('results','secondary') and data.get('pdf_table'):
            if data.get('pdf_table')!=fragments[0]['number'] or data.get('columns')!=[c['column']]:
                c.update(status='contradiction',reason='标题指标或表号与原生图不同，请拆分研究结果页。')
    counts={state:sum(c['status']==state for c in checks)
            for state in ('verified','contradiction','manual_review')}
    status=('blocked' if counts['contradiction'] else
            'needs_review' if counts['manual_review'] or not checks else 'passed')
    return dict(schema='journal-claims/v1',status=status,counts=counts,file=file,
                table_id=fragments[0]['number'] if fragments else None,
                header=grid[0] if grid else [],source=source,scanned=scanned,checks=checks,
                scope=('逐页扫描标题、正文和最终讲稿。非结果页只检含行键和列名的明确读数及极值。' if whole else
                       '仅核对 results 和 secondary 的明确中文断言。')+'整列含并列，按带符号十进制原值比较。'
                      'source_indices 和 region 从 0 起，record 和 column_number 含表头及键列从 1 起。'
                      '未匹配、未提及、因果推断及比较范围仍须人工复核。')


def observations(quote):
    """Only complete parallel clauses. Do not split decimals, exponents or thousands."""
    text = TAG.sub('', canon(quote).strip())
    text = re.sub(r'^(?:显示|记录|列出|表明|报告|shows?\b|reports?\b)\s*:?\s*', '', text, flags=re.I)
    for part in re.split(r'(?<!\d),|,(?!\d)|[。;\n]|\s+(?:and|versus)\s+', text):
        part = part.strip().removesuffix('.').strip()
        match = re.fullmatch(r'(.{1,48}?)\s*(?:[:=]|为|是|共|was|were)?\s*(' + SCALAR +
                             r')\s*(' + UNIT + '|' + COUNT + r')?', part)
        if not match:
            continue
        label, value, unit = match.groups()
        label = label.strip()
        if not label or re.search(r'[<>≈~±=:/,]|(?:约|至|超过|不足|少于|大于|小于|至少|至多|约为|接近|近似|about|around|up to)$',label,re.I):
            continue
        if re.search(r'\d$',label) and part.startswith(label+value):
            continue
        yield label, value, unit or ''


def caption_table(quote):
    """Infer two columns only for one caption with distinct keys and a shared unit."""
    if not TAG.match(canon(quote).strip()):
        return
    pairs = list(observations(quote))
    if not 2 <= len(pairs) <= 8 or len({u for _,_,u in pairs}) != 1:
        return
    clauses = re.split(r'(?<!\d),|,(?!\d)|[。;\n]|\s+(?:and|versus)\s+',canon(quote))
    if len([c for c in clauses if c.strip()]) != len(pairs):
        return
    labels = [key for key,_,_ in pairs]
    if len(set(labels)) != len(labels) or max(map(len,labels)) > 24 or any(
            re.search(r'[\d.][\s\-–—]|\d.+\d|[+−-]$|介于|between|[至到]$',k,re.I) for k in labels):
        return
    suffix = re.search(r'(检出|报警|返工|缺陷|失效|合格|检验|计数|读数|浓度|质量|数量|温度|时长|频率|得分|发生率|次数|剂量|产量)$',labels[0])
    metric = suffix.group() if suffix and all(k.endswith(suffix.group()) and k!=suffix.group() for k in labels) else ''
    en = bool(re.match(r'(?i)Table',quote.strip()))
    unit = pairs[0][-1]
    header = [("Group" if en else "组别"), (metric or ("Value" if en else "数值")) + (f" ({unit})" if unit else "")]
    return [header]+[[k.removesuffix(metric).strip(),v] for k,v,u in pairs]


def count_owners(row,sources,issues,warnings):
    """Check short count readouts against complete parallel caption clauses."""
    from decimal import Decimal
    index = {}
    for n,ref in enumerate(row.get('evidence',[]),1):
        if ref not in sources:
            continue
        parsed = caption_table(ref.get('quote',''))
        if not parsed:
            continue
        unit = re.search(r'\((' + COUNT + r')\)$',parsed[0][1])
        if unit:
            for key,value in parsed[1:]:
                index.setdefault((key,unit[1]),[]).append((value,n))
    if not index:
        return []
    report = []
    body = row.get("body",[])
    for text in [row.get("title",""),*([body] if isinstance(body,str) else body),row.get("notes","")]:
        for key,value,unit in observations(text or ""):
            refs = index.get((key,unit))
            if not refs:
                continue
            status = "matched"
            if len({Decimal(v) for v,_ in refs})!=1:
                status = "ambiguous"
                warnings.append(f"ambiguous ownership of {key} ({unit})")
            elif Decimal(value)!=Decimal(refs[0][0]):
                status = "mismatch"
                issues.append(f"count owner mismatch: {key} shows {value} {unit}, source {refs}")
            report.append(dict(key=key,value=value,unit=unit,located=refs,status=status))
    return report


def table_cells(row,sources,issues,warnings,cited):
    """Compare the same row, metric and unit using only located page evidence."""
    from decimal import Decimal
    report = []
    for fig in [row.get('figure') or {}, *row.get('extra_figures',[])]:
        table = fig.get('table') or []
        if fig.get('data') or len(table)<2 or len(table[0])<2:
            continue
        # Manual tables can be sorted or projected. Align by exact keys, never by position.
        headers = [str(x).strip() for x in table[0]]
        index = {}
        for ref,records in cited.items():
            if row["evidence"][ref-1] not in sources:
                continue
            columns = [k.strip() for k in records[0]]
            if not columns or columns[0]!=headers[0] or len(set(columns))!=len(columns):
                continue
            for n,record in enumerate(records[1:],2):
                for field,value in zip(columns[1:],record[1:]):
                    index.setdefault((record[0].strip(),field),[]).append((canon(value).strip(),ref,n))
        if index:
            for n,record in enumerate(table[1:],2):
                key = str(record[0]).strip()
                for col,shown in zip(headers[1:],record[1:]):
                    values = index.get((key,col),[])
                    shown = canon(str(shown)).strip()
                    item = dict(row=n,key=key,column=col,value=shown,located=values)
                    if len(values)!=1 or headers.count(col)!=1:
                        item["status"]="ambiguous" if values else "unresolved"
                        warnings.append(f"verify ownership of {key}/{col}: {item['status']}")
                    else:
                        v,ref,num = values[0]
                        same = v==shown or (re.fullmatch(SCALAR,v) and re.fullmatch(SCALAR,shown)
                                            and Decimal(v)==Decimal(shown))
                        item["status"]="matched" if same else "mismatch"
                        if not same:
                            issues.append(f"table owner mismatch: {key}/{col} shows {shown}, ref {ref} record {num} has {v}")
                    report.append(item)
            continue
        if len(headers)!=2:
            warnings.append("manual table: verify ownership with a full CSV/TSV range or use figure.data")
            continue
        header = canon(str(table[0][1]))
        unit_match = re.search(r'[(\[](' + UNIT + '|' + COUNT + r')[)\]]$',header)
        headings = [canon(str(r[0])).strip() for r in table[1:] if len(r)==2]
        known = {key:[] for key in headings if key}
        for i,e in enumerate(row.get('evidence',[]),1):
            if e not in sources:
                continue
            for label,val,u in observations(e.get('quote','')):
                candidates = [k for k in known if label==k or
                              (label.startswith(k) and label[len(k):].strip() in header)]
                if candidates:
                    known[max(candidates,key=len)].append((val,u,i))
        for idx,r in enumerate(table[1:],2):
            if len(r)!=2:
                continue
            key = canon(str(r[0])).strip()
            cell = CELL.fullmatch(canon(str(r[1])).strip())
            if not cell:
                continue
            val,unit = cell.groups()
            unit = unit or (unit_match[1] if unit_match else '')
            refs = known.get(key,[])
            item = dict(row=idx,key=key,value=val,unit=unit,located=refs)
            if not refs or len({(Decimal(v),u) for v,u,_ in refs})>1 or headings.count(key)>1:
                item['status'] = 'ambiguous' if refs else 'unresolved'
                warnings.append(f"verify table row {idx} ({key}): {item['status']} ownership")
            elif Decimal(val)!=Decimal(refs[0][0]) or (unit and refs[0][1] and unit!=refs[0][1]):
                item['status'] = 'mismatch'
                issues.append(f"table row {idx} owner mismatch: {key} shows {val} {unit}, source {refs}")
            else:
                item['status'] = 'matched'
            report.append(item)
    return report


def named_pairs(lines):
    """Conservative label/value pairs: only explicit separators, same units and short labels."""
    for line in lines:
        text=canon(line)
        for m in MEASURE.finditer(text):
            head=re.split(r"[.!?。；;，,\n]",text[:m.start()])[-1].strip()
            if head.endswith((':','=')) and 1<=len(head[:-1].strip())<=50:
                yield head[:-1].strip().casefold(),m['value'],re.sub(r'\s+','',m['unit'])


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


def verify_bindings(row,sources,issues):
    """Verify explicit visible keys plus exact quantities and a page-local source."""
    body=row.get('body',[])
    visible=[row.get('title',''), *([body] if isinstance(body,str) else body)]
    for f in [row.get('figure') or {}, *row.get('extra_figures',[])]:
        visible.append(f.get('caption',''))
        visible.extend(f"{r[0]}: {r[1]}" for r in f.get('table',[]) if len(r)==2)
        for values in f.get('series',{}).values():
            visible.extend(f"{k}: {v} {f.get('unit','')}" for k,v in zip(f.get('categories',[]),values))
    pairs=set(named_pairs(visible))
    report=[]
    for b in row.get('bindings',[]):
        ref=b.get('ref')
        key=canon(b.get('key','')).strip().casefold()
        vals=quantities(b.get('value',''))
        if not key or sum(vals.values())!=1 or type(ref)!=int or not 1<=ref<=len(row['evidence']):
            issues.append(f"invalid binding {b}")
            continue
        source=row['evidence'][ref-1]
        val,unit=next(iter(vals))
        shown=(key,val,unit) in pairs
        cited=source in sources and (val,unit) in quantities(source.get('quote',''))
        if b.get('source_key'):
            cited=cited and (canon(b['source_key']).strip().casefold(),val,unit) in set(named_pairs([source.get('quote','')]))
        if not shown:issues.append(f"missing visible pair {key}: {val} {unit}")
        if not cited:issues.append(f"unlocated bound value {val} {unit} at ref {ref}")
        report.append(dict(**b,visible=shown,located=cited,ownership='literal pair' if b.get('source_key') else 'verify manually'))
    return report
