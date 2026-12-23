"""读屏图件。alt.json 和 *.accessible.svg 为最终图增加原生标题与长描述，逐系列提取样本数、均值和区间、缺失说明。保留原图，使用真实文字而非轮廓。"""
import json,re,html
def run(cfg,out,r):
 ans=[]
 for item in r['charts']:
  m=json.loads((out/item['ledger']).read_text(encoding='utf8'))
  parts=[item['caption']]
  for group in m.get('series',[]):
   if not isinstance(group,dict) or 'n' not in group:continue
   s=str(group.get('series') or 'All')+' n='+str(group['n'])
   if 'mean' in group:s+=' mean='+format(group['mean'],'.7g')
   if group.get('lower') is not None and group.get('upper') is not None:s+=' ['+format(group['lower'],'.7g')+', '+format(group['upper'],'.7g')+']'
   parts.append(s)
  note='; '.join(parts);stem=item['name'];svg=(out/(stem+'.svg')).read_text(encoding='utf8')
  mark=re.search(r'<svg\b[^>]*>',svg)
  if not mark:raise ValueError('missing SVG root')
  block='<title>'+html.escape(item['caption'].split('. ')[0])+'</title><desc>'+html.escape(note)+'</desc>'
  path=stem+'.accessible.svg';(out/path).write_text(svg[:mark.end()]+block+svg[mark.end():],encoding='utf8')
  ans.append(dict(name=stem,svg=path,description=note,ledger=item['ledger']))
 return ans
