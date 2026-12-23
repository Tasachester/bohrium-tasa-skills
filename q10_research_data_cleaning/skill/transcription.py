"""Apply explicitly authorized column and footnote conventions only."""
import re
from handoff import need,read,dump
from publish import load

def headers(opt,reader,trace):
    n=opt['header_rows']
    names=opt.get('names')
    need(type(n) is int and 1<=n<=32 and isinstance(names,list) and names and all(isinstance(k,str) and k.strip() for k in names),
         'header_rows needs the exact column names in source order')
    matrix=[list(next(reader,[])) for _ in range(n)]
    need(all(len(row)==len(names) and any(str(c or '').strip() for c in row) for row in matrix),
         'multi-row header is empty, ragged or differs from declared names')
    trace.update(header_rows=n,first_header=opt.get('header',1),header_cells=matrix,declared_names=names)
    return names

SYMBOLS=set('*†‡\u00a7¶#※⁎⁑⁂⁰¹²³⁴⁵⁶⁷⁸⁹ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ')
def validate(rule):
    if 'footnotes' not in rule:return
    mapping=rule['footnotes']
    need(isinstance(mapping,dict) and mapping and isinstance(rule.get('basis'),str) and rule['basis'].strip(),
         'footnotes require a field-level basis and an explicit dictionary')
    need(all(tag and set(tag)<=SYMBOLS and isinstance(ref,str) and ref.strip() for tag,ref in mapping.items()),
         'ambiguous footnote symbol or empty reference')
    need(not any(a!=b and a.endswith(b) for a in mapping for b in mapping),'overlapping footnote suffixes')

def split(text,rule):
    notes=rule.get('footnotes')
    if not notes or text in rule.get('map',{}) or text in rule.get('missing',{}):return text,[]
    original=text.rstrip();s=original;tags=[]
    while s:
        if re.search(r'[×·]\s*10[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+$',s):break
        match=next((tag for tag in notes if s.endswith(tag)),None)
        if match is None:break
        if match in tags:return text,[]
        tags.append(match);s=s[:-len(match)].rstrip()
    return (s,tags[::-1]) if s.strip() and tags else (text,[])

def produce(p,verify=False):
    from records import compiled_rules
    cfg=read(p/'rules.json')
    rules=compiled_rules(cfg,list(load(p/'snapshot.csv')[0]))
    rec=[]
    for cell in load(p/'cells.csv'):
        if cell['kind']!='number':continue
        rule=rules.get(cell['metric'],cfg.get('rules',{}))[cell['field']]
        base,tags=split(cell['before'],rule)
        if tags:
            rec.append(dict(row=cell['row'],field=cell['field'],original=cell['before'],base=base,
                            markers=tags,references=[rule['footnotes'][tag] for tag in tags],basis=rule['basis'],
                            category=cell['category'],action=cell['action'],reason=cell['reason']))
    j=p/'footnotes.json'
    if verify:need(j.name in read(p/'hashes.json') and read(j)==rec,'footnote evidence mismatch')
    else:dump(j,rec)
