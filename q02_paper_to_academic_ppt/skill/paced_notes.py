"""Fit explicitly optional narration to fixed and flexible slide budgets before q2B."""
import math,re
from copy import deepcopy
import q2B

def process(p,root,case):
    if p.get('pace_notes') is not True:return p
    rate=p.get('speaking_rate')
    if not rate:raise ValueError('pace_notes needs speaking_rate and the total seconds')
    c,w,pause=(float(rate[k]) for k in ('han','words','pause'))
    if not math.isfinite(c+w+pause) or min(c,w)<=0 or pause<0:raise ValueError('invalid speaking_rate')
    def cost(phrase,bridge):
        s=phrase+' '+(bridge or '')
        return max(1,math.ceil(60*(len(re.findall(r'[一-鿿]',s))/c+len(re.findall(r'[A-Za-z0-9]+',s))/w)+pause))
    def fits(plan):
        try:q2B.prepare(deepcopy(plan),root,case)
        except ValueError as ex:
            if 'shorten narration' in str(ex) or 'exceed total duration' in str(ex):return False
            raise
        return True
    optional=[]
    for i,row in enumerate(p['slides']):
        row.pop('pace_report',None)
        parts=row.get('optional_notes',[])
        if not isinstance(parts,list):raise ValueError('optional_notes must be a list')
        core=row['notes']
        protected=row.get('keep_spoken',[])
        if not isinstance(protected,list) or not all(isinstance(s,str) and s.strip() and s in core for s in protected):
            raise ValueError(f'p{i+1}: keep_spoken must name literal phrases in the original script')
        taken=[]
        for j,part in enumerate(parts):
            s=part.get('text') if isinstance(part,dict) else part
            priority=part.get('priority',1) if isinstance(part,dict) else 1
            if not isinstance(s,str) or not s.strip() or s!=s.strip() or type(priority)!=int or not 0<=priority<=100:
                raise ValueError(f'p{i+1} invalid optional text or priority')
            if core.count(s)!=1:raise ValueError(f'p{i+1} each optional sentence must occur exactly once')
            a=core.index(s); b=a+len(s)
            if (a and not core[:a].rstrip().endswith(('.','。','！','？','!','?'))) or s[-1] not in '.。！？!?':
                raise ValueError(f'p{i+1} mark a complete optional sentence')
            if any(max(a,x)<min(b,y) for x,y in taken):raise ValueError(f'p{i+1} overlapping optional notes')
            if any(z in s for z in protected):raise ValueError(f'p{i+1} optional text contains a protected phrase')
            taken.append((a,b))
            optional.append((priority,i,j,s))
        row['pace_report']=dict(before_s=cost(core,row.get('transition')),moved=[],kept=protected,
                                fixed=row.get('seconds','auto')!='auto')
    # Fixed allocations are isolated from the shared pool. Remove nothing from other
    # pages while a fixed page alone exceeds its own cap.
    while not fits(p):
        fixed={i for i,r in enumerate(p['slides']) if r.get('seconds','auto')!='auto' and
               cost(r['notes'],r.get('transition'))>r['seconds']}
        choices=[]
        for priority,i,j,s in optional:
            row=p['slides'][i]
            if (i not in fixed if fixed else row.get('seconds','auto')!='auto'):continue
            before=row['notes']
            if before.count(s)!=1:continue
            left,right=before.split(s)
            new=' '.join(x for x in (left.rstrip(),right.lstrip()) if x)
            if not re.search(r'[\w一-鿿]',new) or any(z not in new for z in row.get('keep_spoken',[])):continue
            delta=cost(before,row.get('transition'))-cost(new,row.get('transition'))
            if delta>0:choices.append((priority,-delta,i,j,s,new))
        if not choices:raise ValueError('mandatory narration exceeds budget; shorten it with the author or change the permitted time')
        priority,_,i,j,s,new=min(choices)
        row=p['slides'][i];row['notes']=new
        row['pace_report']['moved'].append(dict(index=j,priority=priority,text=s))
        optional.remove((priority,i,j,s))
    for row in p['slides']:
        report=row['pace_report']
        report['after_s']=cost(row['notes'],row.get('transition'))
        moves=sorted(report['moved'],key=lambda e:e['index'])
        if moves:
            row['qa']='\n'.join(x for x in [row.get('qa',''),*(m['text'] for m in moves)] if x)
    return p
