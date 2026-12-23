"""版式路由。允许 layout 为模板内唯一名称或 auto。按母版真实占位符逐页匹配，显式整数优先，冲突时停止。"""
def prepare(p,root,case):
 import media,template
 pr=template.open_deck(media.source(root,p['template']))
 ls=[l for m in pr.slide_masters for l in m.slide_layouts]
 for i,row in enumerate(p['slides']):
  name=row.get('layout','auto')
  allowed=row.get('layout_ids',p.get('layout_ids',list(range(len(ls)))))
  if not isinstance(allowed,list) or not all(type(x)==int and 0<=x<len(ls) for x in allowed):raise ValueError('invalid layout_ids')
  if type(name)==int:
   if name not in allowed:raise ValueError('layout outside allowed IDs')
   continue
  if name!='auto':
   ids=[k for k,l in enumerate(ls) if l.name==name and k in allowed]
   if len(ids)!=1:raise ValueError('layout name missing or ambiguous: '+str(name))
   row['layout']=ids[0];continue
  figs=([row['figure']] if row.get('figure') else [])+row.get('extra_figures',[])
  cover=i==0 and not figs
  needs=[{'TITLE','CENTER_TITLE'}]+([{'BODY','OBJECT','SUBTITLE'}] if row.get('body') else [])
  for f in figs:needs.append({'OBJECT','TABLE' if 'table' in f else 'CHART' if 'series' in f else 'PICTURE'})
  ranks=[]
  for j,l in enumerate(ls):
   if j not in allowed:continue
   if any(x._element.xpath(".//p:ph[@orient='vert']|.//a:bodyPr[@vert and @vert!='horz']") for x in l.placeholders):continue
   head=next((x for x in l.placeholders if str(x.placeholder_format.type).split()[0] in ('TITLE','CENTER_TITLE')),None)
   if head is None or not head.width or head.width<pr.slide_width*.54:continue
   slots=[(str(x.placeholder_format.type).split()[0],x.width*x.height) for x in l.placeholders if x.width and x.height and str(x.placeholder_format.type).split()[0] not in {'DATE','FOOTER','SLIDE_NUMBER'}]
   obs=[k for k,a in slots]
   good=True;area=0
   for types in needs:
    choices=[(k!='OBJECT',a,k) for k,a in slots if k in types]
    if not choices:good=False;break
    _,a,k=max(choices);area+=a;slots.remove((k,a))
   if good:ranks.append((cover==('CENTER_TITLE' in obs),-len(slots),area,-j))
  if not ranks and len(figs)>1 and row.get('shared_panels') and not row.get('boxes') and not row.get('slots') and not any(f.get('box') for f in figs):
   from copy import deepcopy
   from fit import choices
   reduced=deepcopy(row);reduced.pop('extra_figures',None)
   reduced['figure']=figs[0]
   inventory=template.inspect(media.source(root,p['template']))
   opts=[a for a in choices(reduced,{**p.get('style',{}),**row.get('style',{})},i+1,inventory,allowed) if not a['check'] and not ls[a['layout']]._element.xpath(".//p:ph[@orient='vert']|.//a:bodyPr[@vert and @vert!='horz']")]
   if opts:
    winner=max(opts,key=lambda x:x['fit']);row.update(layout=winner['layout'],slots=winner['slots'],layout_route={'shared':winner})
    continue
  if not ranks:raise ValueError('no compatible native layout p'+str(i+1)+'; specify layout and boxes')
  row['layout_ids']=[-x[-1] for x in sorted(ranks,reverse=True)]
  row['layout']='auto'
  row['layout_route']={'eligible_names':[ls[j].name for j in row['layout_ids']]}
 if any(r.get('layout')=='auto' for r in p['slides']):
  import fit
  report={'issues':[],'warnings':[]}
  fit.assign(p,root,report)
  if report['issues']:raise ValueError(str(report['issues']))
  p['layout_trace']=report
 return p
