"""试讲预算。speaking_rate 设置英文词/分钟 words、中文字符/分钟 han 和每页停顿 pause 秒，按实际讲稿及转场分配剩余秒数。仅为缺失或 auto 的时长分配，超时退回缩稿。"""
import math,re
def prepare(p,root,case):
 rate=p.get('speaking_rate')
 if not rate:return p
 c,w,pause=[float(rate[k]) for k in ('han','words','pause')]
 if min(c,w)<=0 or pause<0 or not math.isfinite(c+w+pause):raise ValueError('invalid speaking_rate')
 pool=p['seconds'];unassigned=[]
 for i,r in enumerate(p['slides']):
  text=' '.join([r.get(k,'') or '' for k in ('notes','transition')])
  sec=max(1,math.ceil(60*(len(re.findall(r'[一-鿿]',text))/c+len(re.findall(r'[A-Za-z0-9]+',text))/w)+pause))
  r['speech_floor']=sec
  if r.get('seconds','auto')=='auto':unassigned.append((i,sec))
  elif r['seconds']<sec:raise ValueError('shorten narration on page '+str(i+1))
  else:pool-=r['seconds']
 total=sum(x[1] for x in unassigned)
 if total>pool:raise ValueError('spoken notes exceed total duration')
 left=int(pool)-total
 if not unassigned:return p
 shares=[left*s/total for i,s in unassigned];extra=[int(x) for x in shares]
 for j in sorted(range(len(shares)),key=lambda j:extra[j]-shares[j])[:left-sum(extra)]:extra[j]+=1
 for (i,sec),k in zip(unassigned,extra):p['slides'][i]['seconds']=sec+k
 return p
