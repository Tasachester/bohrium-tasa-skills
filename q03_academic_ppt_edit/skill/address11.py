"""Resolve an explicit conjunction against one version, including the full group path."""
import edit
def expand(doc,op,report):
    title=op['title']; sid=op['shape']; page=op.get('page')
    if not isinstance(title,str) or not title.strip() or type(sid)!=int or sid<1:raise ValueError('need exact title and native ID')
    if 'page' in op and (type(page)!=int or not 1<=page<=len(doc.slides)):raise ValueError('invalid page')
    if 'group' in op and (not isinstance(op['group'],list) or any(type(x)!=int or x<1 for x in op['group'])):raise ValueError('group must list ancestor IDs from outer to inner')
    choices=[]; named=[]
    for n,s in enumerate(doc.slides,1):
        if s.shapes.title is None or s.shapes.title.text!=title:continue
        named.append(n)
        if page and n!=page:continue
        try:obj=edit._shape(s,sid)
        except ValueError as e:
            if 'found 0' in str(e):continue
            raise
        group=[int(x.xpath('./p:nvGrpSpPr/p:cNvPr/@id')[0]) for x in obj._element.iterancestors() if x.tag.endswith('}grpSp')][::-1]
        if 'group' in op and op['group']!=group:continue
        choices.append((n,group,obj.name))
    if len(choices)!=1:raise ValueError(f'title/ID/group absent or ambiguous. Named pages {named}, matches {choices}. Specify the exact page and group.')
    n,group,name=choices[0]
    sub=dict(op['edit'])
    if sub.get('op') not in ('text','cell','picture','chart','sync_column'):raise ValueError('native target action required')
    if any(k in sub for k in ('page','shape','page_title','group')):raise ValueError('use one target selector')
    if 'shape_name' in sub and sub['shape_name']!=name:raise ValueError('native name mismatch')
    sub.update(shape=sid,page=n,shape_name=name)
    report.setdefault('addresses',[]).append(dict(title=title,named_pages=named,page=n,shape=sid,group=group,name=name))
    return [sub]
