"""A single source selection drives one native table and one existing native chart."""
import re
from decimal import Decimal
from copy import deepcopy
import data_link, edit, template, media

def need(ok,reason):
    if not ok:raise ValueError(reason)
def expand(root,doc,op,request,report):
    n=op['page'];tid=op['table'];cid=op['chart'];unit=op['unit'];reason=op['reason']
    need(type(n)==int and 1<=n<=len(doc.slides) and type(tid)==type(cid)==int and tid!=cid,'invalid native address')
    slide=doc.slides[n-1];table=edit._shape(slide,tid);art=edit._shape(slide,cid)
    need(table.has_table and art.has_chart,'expected native table and chart')
    table=table.table
    need(not any(c.is_merge_origin or c.is_spanned for c in table.iter_cells()),'merged target requires review')
    data=deepcopy(op['data']);info={}
    header,rows=data_link._read(root,data,info)
    need(info['source_rows']==len(rows),'partial source selection, all rows required')
    need(isinstance(unit,str) and unit.strip()==unit and unit,'explicit unit required')
    need(all(name.endswith(('('+unit+')','['+unit+']','（'+unit+'）')) for name in data['columns']),'column unit mismatch')
    need('sha256' in data and info['sha256']==data['sha256'],'pin the source hash')
    need(any(ref.get('file')==data['file'] and ref.get('quote','').strip()==media.source(root,data['file']).read_text('utf-8-sig').strip()
         for ref in request['slides'][n-1].get('evidence',[])),'cite the complete source table on the edited page')
    values={x[header.index(data['category'])]:(loc,x) for _,loc,x in rows}
    keys=[r.cells[0].text for r in list(table.rows)[1:]]
    labels=[c.text for c in table.rows[0].cells]
    need(len(set(keys))==len(keys) and set(keys)==set(values) and labels[0]==data['category'],'missing, duplicate or extra row keys')
    need(all(labels.count(col)==1 for col in data['columns']),'table column mismatch')
    need('rows' not in data or keys==data['rows'],'chart rows disagree with native table order')
    data['rows']=keys
    ops=[];targets=[]
    for i,k in enumerate(keys,2):
        loc,row=values[k]
        for col in data['columns']:
            j=labels.index(col)+1
            old=table.cell(i-1,j-1).text
            raw=row[header.index(col)].strip()
            data_link._number(raw,loc)
            m=re.fullmatch(r'([+-]?(?:\d+(?:\.\d+)?|\.\d+))(\s*(?:'+re.escape(unit)+r')?)',old)
            need(m is not None,'unexpected table unit or nonnumeric cell: '+old)
            text=raw+m[2]
            targets.append(dict(row=i,col=j,key=k,old=old,new=text,source=loc))
            if text!=old:ops.append(dict(op='cell',page=n,shape=tid,row=i,col=j,row_label=k,column_label=col,old=old,new=text,reason=reason))
    old=edit._series(art.chart)
    need(not old.get('unit') or old['unit']==unit,'original chart unit mismatch')
    need(list(old['series'])==data['columns'],'original chart series mismatch')
    spec=dict(page=n,shape=cid,op='chart',kind='chart',data=data,unit=unit,reason=reason)
    for x in ['min','max']:
        if x in op:spec[x]=op[x]
    ops.append(spec)
    report.setdefault('bindings',[]).append(dict(page=n,table=tid,chart=cid,targets=targets,source_sha256=info['sha256'],spec=spec))
    return ops
def inspect(root,path,report):
    if not report.get('bindings'):return
    doc=template.open_deck(path)
    for binding in report['bindings']:
        s=doc.slides[binding['page']-1];t=edit._shape(s,binding['table']).table
        for entry in binding['targets']:
            i,j=entry['row']-1,entry['col']-1
            need(t.cell(i,0).text==entry['key'] and t.cell(i,j).text==entry['new'],'stale value or moved row in saved table')
        fig=deepcopy(binding['spec']);link=dict(op='chart',page=binding['page'],kind='chart',issues=[],warnings=[],outliers=[])
        data_link._bind(fig,root,link)
        chart=edit._shape(s,binding['chart']).chart
        data_link._chart(chart,fig,link)
        need(not link['issues'],'chart readback: '+str(link['issues']))
        refs=chart._chartSpace.xpath('.//c:ser/c:tx/*/c:f|.//c:ser/c:cat/*/c:f|.//c:ser/c:val/*/c:f')
        need(len(refs)==3*len(fig['series']),'unexpected or missing references')
        binding.update(formulas=[x.text for x in refs],book=link['workbook_sha256'],sheet=link['worksheet'],readback=True)
