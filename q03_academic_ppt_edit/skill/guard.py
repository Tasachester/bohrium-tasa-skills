"""Check narrow permissions against resolved native IDs, group descendants and saved speaker text."""
import re
from source_checks import quantities,canon
from pathlib import Path

def scope(plan,scope,prefix):
    if not isinstance(scope,dict):return
    for field in ('allowed_notes_pages','protected_notes_pages','locked_notes_pages',
                  'allowed_notes','protected_notes','locked_notes'):
        if field not in scope:continue
        rule=scope[field]
        if type(rule) is bool:rule=list(range(1,len(plan['slides'])+1)) if rule else []
        if not isinstance(rule,list) or not all(type(p) is int and 1<=p<=len(plan['slides']) for p in rule):
            raise ValueError(f'expected a boolean or page list in {prefix}.{field}')
        if rule and not plan.get('edits'):raise ValueError(f'{prefix}.{field} requires scoped edits')
        for op in plan.get('edits',[]):
            if op['op']=='notes' and (op['page'] in rule)!=field.startswith('allowed'):
                raise ValueError(f"p{op['page']} notes violate {prefix}.{field}")
    for field in ('protected_cells','locked_cells','allowed_cells'):
        if field not in scope:continue
        rule=scope[field]
        if not isinstance(rule,list):raise ValueError(f'{prefix}.{field} requires an array of addresses')
        refs=set()
        for z in rule:
            coords=tuple(z.get(k) for k in ('page','shape','row','col'))
            if any(type(a) is not int or a<1 for a in coords) or coords[0]>len(plan['slides']):
                raise ValueError(f'invalid cell address for {prefix}.{field}')
            refs.add(coords)
        if refs and not plan.get('edits'):raise ValueError(f'{prefix}.{field} requires scoped edits')
        for op in plan.get('edits',[]):
            if op['op']!='cell':continue
            coords=tuple(op.get(k) for k in ('page','shape','row','col'))
            if (coords in refs)!=(field=='allowed_cells'):raise ValueError(f'cell {coords} violates {prefix}.{field}')
    for field in ('allowed_operations','allowed_ops'):
        if field not in scope:continue
        rule=scope[field]
        if not isinstance(rule,list) or not all(isinstance(k,str) for k in rule):
            raise ValueError(f'expected an array of operations in {prefix}.{field}')
        for op in plan.get('edits',[]):
            if op['op'] not in rule:raise ValueError(f"{op['op']} violates {prefix}.{field}")

def native(pres,plan,root):
    import edit,deck
    pages=edit._pages(pres)
    case=deck.load(root/'case.json') if (root/'case.json').exists() else {}
    scopes=[s for s in (case,case.get('constraints',{}),plan) if isinstance(s,dict)]
    for op in plan['edits']:
        n=op['page'];sid=op.get('shape')
        if op['op'] in ('notes','add_figure'):continue
        item=edit._shape(pages[n-1],sid)
        if 'shape_name' in op and item.name!=op['shape_name']:raise ValueError(f'p{n} native shape name mismatch')
        for parent in item._element.iterancestors():
            if parent.tag.endswith('}grpSp'):
                gid=int(parent.xpath('./p:nvGrpSpPr/p:cNvPr')[0].get('id'))
                for spec in scopes:
                    if any(gid in spec.get(field,{}).get(str(n),[]) for field in ('protected_shapes','locked_shapes')):
                        raise ValueError(f'p{n} shape {sid} belongs to protected group {gid}')
        if op['op']=='cell':
            cell=edit._frame(pages[n-1],op,item)
            t=item.table
            r,c=op['row']-1,op['col']-1
            if 'row_label' in op and t.cell(r,0).text!=op['row_label']:raise ValueError(f'p{n}: row_label does not match selected cell')
            if 'column_label' in op and t.cell(0,c).text!=op['column_label']:raise ValueError(f'p{n}: column_label does not match selected cell')
            # One merged origin may cover an individually protected address.
            target=t.cell(r,c)
            if target.is_merge_origin:
                for spec in scopes:
                    for name in ('protected_cells','locked_cells','allowed_cells'):
                        if name not in spec:continue
                        coords={(x['row'],x['col']) for x in spec[name] if x['page']==n and x['shape']==sid}
                        covered={(r+j+1,c+k+1) for j in range(target.span_height) for k in range(target.span_width)}
                        if (covered-coords if name=='allowed_cells' else covered&coords):
                            raise ValueError(f'p{n} merged cell conflicts with {name}')

def drift(plan,changes,report):
    if not plan.get('edits'):return
    # Find literal old measurements still visible or spoken after correction. Never edit a protected location.
    records=[]
    for op in changes.get('edits',[]):
        if op['op'] not in ('cell','text','notes'):continue
        old=quantities(op['before'])-quantities(op['after'])
        if not old:continue
        for j,row in enumerate(plan['slides'],1):
            for k in ['title','body','notes','saved_values']:
                texts=row.get(k,[])
                if isinstance(texts,str):texts=[texts]
                overlap=old & quantities('\n'.join(texts))
                if not overlap:continue
                vals=sorted(f'{v} {u}' for v,u in overlap)
                protected=j not in changes['allowed']
                records.append(dict(changed_on=op['page'],page=j,field=k,values=vals,protected=protected))
                report['warnings'].append(f"p{j} {k}: old measurement {vals} remains after p{op['page']} edit. "
                                          "Confirm whether this is a distinct population before requesting a change.")
    report['remaining_literals']=records
