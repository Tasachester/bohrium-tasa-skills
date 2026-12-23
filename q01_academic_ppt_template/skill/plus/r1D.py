"""非对称母版。显式选好版式且有一张表和正文时，测量正文高度与各列需求，从未指定的并列内容槽中分配足够宽的区域给表。保留人工指定的 slots、boxes、figure.box，并在 plan.json 中记录分配依据。"""
from layout import bounds,measure
from fit import overlap
import unicodedata
def assign(plan,root):
 import template,media
 p=template.open_deck(media.source(root,plan['template']))
 layouts=[l for m in p.slide_masters for l in m.slide_layouts]
 for r in plan['slides']:
  fig=r.get('figure') or {};body=r.get('body')
  if 'table' not in fig or not body or r.get('extra_figures') or r.get('boxes') or 'box' in fig:continue
  if any(k in r.get('slots',{}) for k in ['body','figure']):continue
  if type(r.get('layout'))!=int:continue
  font=r.get('style',{}).get('body',plan.get('style',{}).get('body',[22]))
  if isinstance(font,list):font=font[0]
  size=fig.get('pt',16);grid=fig['table'];fm=fig.get('caption_h',38)
  desired=sum(max(sum(1 if unicodedata.east_asian_width(ch) in 'FW' else .6 for ch in str(val))*size for val in col)+13 for col in zip(*grid))
  slots=[]
  for o in layouts[r['layout']].placeholders:
   b=bounds(o)
   if b and min(b[:2])>=0 and b[0]+b[2]<=p.slide_width/12700+.1 and b[1]+b[3]<=p.slide_height/12700+.1:slots.append((o.placeholder_format.idx,str(o.placeholder_format.type).split()[0],b))
  pairs=[]
  for bi,bt,b in slots:
   if bt not in ['BODY','OBJECT']:continue
   cost=measure([body] if isinstance(body,str) else body,b,font,True)
   if cost>b[3]:continue
   for vi,vt,v in slots:
    if vi==bi or vt not in ['OBJECT','TABLE'] or overlap(b,v) or v[3]-fm<len(grid)*size*1.45:continue
    pairs.append((vt=='TABLE',min(v[2]/max(desired,1),1),v[2],-cost,bi,vi))
  if pairs:
   picked=max(pairs);r.setdefault('slots',{}).update(body=picked[-2],figure=picked[-1])
   r['table_allocation']=dict(estimated_width_pt=round(desired,1),assigned_width_pt=picked[2],options=len(pairs))
