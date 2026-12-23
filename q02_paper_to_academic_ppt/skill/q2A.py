"""快速定位原文。evidence 的 loc 可设 auto，按原生解析器逐页或逐行查找完整引文，只接受唯一命中。重复或跨页引文必须手动给出准确位置。"""
def prepare(p,root,case):
 import evidence,media,unicodedata
 def norm(v):return ' '.join(unicodedata.normalize('NFC',v).split())
 cache={}
 for i,row in enumerate(p['slides'],1):
  for e in row.get('evidence',[]):
   if e.get('loc')!='auto':continue
   f=e['file']
   if f not in cache:
    segments,_=evidence._read(media.source(root,f))
    cache[f]={key:norm(text) for key,text in segments.items() if isinstance(text,str)}
   q=norm(e['quote'])
   candidates=[k for k,s in cache[f].items() if q and q in s]
   if len(candidates)!=1 or cache[f][candidates[0]].count(q)!=1:raise ValueError(f'page {i} nonunique quote in {f}: {candidates[:5]}')
   e['loc']=candidates[0]
 return p
