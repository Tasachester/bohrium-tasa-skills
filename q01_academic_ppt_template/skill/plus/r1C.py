"""逐页核对迁移。把必须保留的原文片段列入 plan 的 retain 数组，每项含 from、text。脚本从旧稿逐页检索并核对目标原生对象。迁移表逐页列出源页、版式、主张和原文证据。"""
def audit(plan,root,path,out,changes):
 import template,media
 def visible(s):
  buf=[]
  def visit(objs):
   for o in objs:
    if o.has_text_frame:buf.append(o.text)
    if o.has_table:buf.extend(c.text for c in o.table.iter_cells())
    if hasattr(o,'shapes'):visit(o.shapes)
  visit(s.shapes);return '\n'.join(buf)
 old=template.open_deck(media.source(root,plan['starter'])) if plan.get('starter') else None
 now=template.open_deck(path);issues=[];records=[]
 for i,(r,s) in enumerate(zip(plan['slides'],now.slides,strict=True),1):
  records.append(dict(page=i,origin=r.get('from',[]),title=r['title'],layout=s.slide_layout.name,locators=[str(e.get('file'))+' '+str(e.get('loc')) for e in r.get('evidence',[])],retained=[]))
 for rule in plan.get('retain',[]):
  k=rule['from'];t=rule['text']
  if not old or type(k)!=int or not 1<=k<=len(old.slides) or not t.strip() or t not in visible(old.slides[k-1]):raise ValueError('retention source absent')
  pages=[a for a in records if k in a['origin'] and t in visible(now.slides[a['page']-1])]
  if not pages:issues.append('lost protected literal from slide '+str(k)+': '+t)
  for a in pages:a['retained'].append(t)
 return dict(issues=issues,warnings=[],pages=records)
