"""逐条核对样本口径。对带确切样本量的页内标题、讲稿、转场与答疑提取 n=、样本量、共…例 等表述并和该页引用核对。无同口径证据时要求补充，不能推断分组人数。"""
import re,unicodedata
def sizes(s):
 s=unicodedata.normalize('NFKC',s)
 return {int(a or b) for a,b in re.findall(r'(?i)(?:(?:\bn\s*=|样本量(?:为|是|=|:)?|共纳入)\s*(\d+)(?![.\d])|共\s*(\d+)\s*(?:例|人|名|份|个样本))',s)}
def prepare(p,root,case):
 for i,r in enumerate(p['slides'],1):
  ref=set().union(*(sizes(x.get('quote','')) for x in r.get('evidence',[])))
  for field in ['title','body','notes','transition','qa']:
   val=r.get(field,'');claimed=sizes(' '.join(val) if isinstance(val,list) else val)
   if claimed-ref:raise ValueError(f'p{i} sample size unsupported in {field}: '+str(sorted(claimed-ref)))
  if ref:r['sample_evidence']=sorted(ref)
 return p
