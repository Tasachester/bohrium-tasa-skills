"""Check explicit table corrections against uniquely bound source records and flag unsupported universals."""
import csv
import io
import re
import unicodedata
from decimal import Decimal
from pathlib import Path
from pptx import Presentation
import media

def fold(s):
    return ' '.join(unicodedata.normalize("NFKC",s).casefold().split())

def quantity(s):
    raw=unicodedata.normalize('NFKC',s.strip()).replace('−','-')
    m=re.fullmatch(r'([+-]?\d{1,32}(?:\.\d{1,20})?)\s*([^\d\s,;]*)',raw)
    return (Decimal(m[1]),m[2]) if m else None

def reference(root,ref):
    name=ref.get('file','')
    if not name or ref.get('owner')=='prior' or ref.get('kind')=='schematic':return
    file=media.source(root,name)
    if file.stat().st_size>500000 or file.suffix.lower() not in ('.csv','.tsv'):return
    try:raw=file.read_text(encoding='utf-8-sig')
    except UnicodeError:return
    # Bind only when the whole source, including header, is quoted. Other scopes need manual review.
    loc=re.fullmatch(r'L1-L(\d+)',str(ref.get('loc','')))
    if not loc or int(loc[1])!=len(raw.splitlines()) or ref.get('quote','').strip()!=raw.strip():return
    try:records=list(csv.reader(io.StringIO(raw),delimiter='\t' if file.suffix.lower()=='.tsv' else ',',strict=True))
    except csv.Error:return
    if len(records)<2 or len(records[0])<2 or any(len(x)!=len(records[0]) for x in records):return
    return records[0],records[1:]

def check_cell(root,doc,op,refs,result):
    i,j=op.get('row'),op.get('col')
    page=op['page']
    if not (type(i) is int and type(j) is int and i>1 and j>1 and quantity(op.get('new',''))):return
    shape=next((o for o in doc.slides[page-1].shapes if o.shape_id==op.get('shape') and o.has_table),None)
    if shape is None or i>len(shape.table.rows) or j>len(shape.table.columns):return
    table=shape.table
    cells=[table.cell(r,c) for r,c in ((0,0),(0,j-1),(i-1,0),(i-1,j-1))]
    if any(x.is_spanned or x.is_merge_origin for x in cells):return
    key_header,col_header,key=[fold(x.text) for x in cells[:3]]
    if not all((key_header,col_header,key)) or key_header==col_header:return
    found=[]
    for ref in refs:
        parsed=reference(root,ref)
        if parsed is None:continue
        header,rows=parsed
        norm=list(map(fold,header))
        if norm.count(key_header)!=1 or norm.count(col_header)!=1:continue
        a,b=norm.index(key_header),norm.index(col_header)
        matches=[r for r in rows if fold(r[a])==key]
        if len(matches)!=1:
            result['issues'].append(f'p{page} table row {key}: missing or duplicate key in {ref["file"]}')
            continue
        expected=matches[0][b]
        if quantity(expected) is not None:found.append((expected,ref))
    if not found:
        result['unbound'].append(dict(page=page,row=i,col=j))
        return
    for expected,ref in found:
        result['bindings'].append(dict(page=page,shape=shape.shape_id,key=key,column=col_header,actual=op['new'],
                                       expected=expected,source=ref['file'],location=ref['loc']))
        if quantity(expected)!=quantity(op['new']):
            result['issues'].append(f'p{page} table value mismatch for {key} / {col_header}: {op["new"]!r} conflicts with {expected!r} ({ref["file"]})')

HISTORY=re.compile(r'\b(?:legacy|older|historic(?:al)?|archived|pre[- ]?existing|earlier|former|outdated)\b|历史|旧版|早期|以往',re.I)
LIMIT=re.compile(r'\b(?:may|might|could|caution|depends?|different|var(?:y|ies)|check|verify|except|limit(?:ed)?|cannot|not all)\b|可能|需核对|不一定|另有|不同|例外|受限',re.I)
UNIVERSAL=re.compile(r'\b(?:all|every|any|always|universally|without exception)\b|所有|全部|每一|一律|无一例外',re.I)
CAUTION=re.compile(r'\b(?:not|never|whether|unknown|except|avoid|cannot|may|could|might|check|verify|uncertain|if|no)\b|未|不|只|可能|核对|例外|[?？]',re.I)
SUBJECT=re.compile(r'\b(?:records?|surveys?|sources?|projects?|standards?|documents?|measurements?|samples?|datasets?|versions?|instruments?|devices?|data|files?|archives?)\b|记录|资料|文档|标准|测量|样本|数据|版本|仪器|设备|文件',re.I)

def review(root,plan):
    result=dict(issues=[],warnings=[],bindings=[],unbound=[],limitations=[])
    if not plan.get('edits'):return result
    file=media.source(root,plan['starter'])
    if media.digest(file)!=plan.get('starter_sha256'):raise ValueError('wrong starter version')
    doc=Presentation(file)
    sources={}
    for op in plan['edits']:
        page=op.get('page')
        if type(page) is not int or not 1<=page<=min(len(plan['slides']),len(doc.slides)):continue
        refs=plan['slides'][page-1].get('evidence') or []
        if op.get('op')=='cell':check_cell(root,doc,op,refs,result)
        if op.get('op') not in ('text','notes'):continue
        for sentence in re.split(r'(?<=[.。!?！？])\s*|[;\n]',str(op.get('new',''))):
            if not all(x.search(sentence) for x in (HISTORY,UNIVERSAL,SUBJECT)) or CAUTION.search(sentence):continue
            for ref in refs:
                name=ref.get('file','')
                if ref.get('owner')=='prior' or Path(name).suffix.lower() not in ('.txt','.md'):continue
                if name not in sources:
                    p=media.source(root,name)
                    try:sources[name]=p.read_text(encoding='utf-8-sig').splitlines() if p.stat().st_size<=160000 else []
                    except UnicodeError:sources[name]=[]
                for n,line in enumerate(sources[name],1):
                    if HISTORY.search(line) and LIMIT.search(line) and SUBJECT.search(line):
                        result['limitations'].append(dict(page=page,claim=sentence,source=name,line=n,excerpt=line[:220]))
                        result['issues'].append(f'p{page} unsupported claim: historical scope conflicts with a stated limitation ({name} L{n})')
    if result['unbound']:result['warnings'].append('Review unbound table edits against row names and source units.')
    result['issues']=list(dict.fromkeys(result['issues']))
    return result
