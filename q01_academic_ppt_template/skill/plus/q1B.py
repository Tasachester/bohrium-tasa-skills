"""整册标题排版。给定 uniform_titles 为允许的字号数组，逐版式测量可用尺寸，为同一版式选最大共同可读字号，无解退回改文案。"""
def prepare(p,root,case):
 if not p.get('uniform_titles'):return p
 import media,template,layout
 pr=template.open_deck(media.source(root,p['template']))
 ls=[l for m in pr.slide_masters for l in m.slide_layouts];groups={}
 sizes=sorted(set(p['uniform_titles']),reverse=True)
 if not sizes or any(type(x) not in (int,float) or x<=0 for x in sizes):raise ValueError('invalid title ladder')
 for i,r in enumerate(p['slides']):
  l=ls[r['layout']];obj=layout.locate(l,r,'title',['CENTER_TITLE','TITLE'],set())
  box=r.get('boxes',{}).get('title') or layout.bounds(obj)
  if not box:raise ValueError('supply title box for page '+str(i+1))
  groups.setdefault(r['layout'],[]).append((r,box))
 for key,group in groups.items():
  size=next((s for s in sizes if all(layout.measure([r['title']],box,s,False)<=box[3] for r,box in group)),None)
  if size is None:raise ValueError('no common readable title size for layout '+str(key))
  for r,box in group:
   if 'title' in r.get('style',{}) and r['style']['title']!=[size]:raise ValueError('conflicting title override')
   r.setdefault('style',{})['title']=[size]
 return p
