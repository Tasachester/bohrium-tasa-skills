"""Tools for non-rectangular research tasks. Never infer keys or unit policy."""
from collections import defaultdict, Counter
from decimal import Decimal, InvalidOperation
from statistics import mean,median,stdev
from math import isfinite

def require(flag,why):
    if not flag: raise ValueError(why)

def idkey(x):
    if isinstance(x,tuple):
        require(len(x)>0,'empty compound key')
        return tuple(idkey(v) for v in x)
    require(type(x) in (str,int) and str(x).strip(), f'expected nonblank string or integer key, saw {x!r}')
    return x

def unique(rows,key):
    d={}
    for row in rows:
        k=idkey(key(row))
        require(k not in d,f'ambiguous reference key {k!r}')
        d[k]=row
    require(d,'empty reference')
    return d

def select(rows, *, uid, key, rank=None, expected=None, complete=False):
    """Maximal rank wins, explicit tie-break required. rank=None refuses duplicate keys."""
    expected=None if expected is None else unique(expected,lambda x:x)
    require(not complete or expected is not None,'supply expected keys')
    lookup=unique(rows,uid)
    groups=defaultdict(list)
    events={}
    for ref,row in lookup.items():
        k=idkey(key(row))
        if expected is not None and k not in expected:
            events[ref]=dict(key=k,status='orphan',winner=None)
        else:groups[k].append(ref)
    absent=[k for k in expected or () if k not in groups]
    require(not complete or not absent,f'{len(absent)} missing keys e.g. {absent[:3]}')
    winners={}
    for k,refs in groups.items():
        if len(refs)>1:
            require(rank is not None,f'review duplicate key {k!r}')
            ranks={r:rank(lookup[r]) for r in refs}
            for value in ranks.values():
                for part in (value if isinstance(value,tuple) else (value,)):
                    require((type(part)==str and part.strip()) or type(part)==int or
                            (type(part)==float and isfinite(part)) or
                            (type(part)==Decimal and part.is_finite()),'missing or invalid rank')
            best=max(ranks.values())
            chosen=[r for r in refs if ranks[r]==best]
            require(len(chosen)==1,f'unresolved top rank at {k!r}')
            ref=chosen[0]
        else:ref=refs[0]
        winners[k]=lookup[ref]
        for r in refs:events[r]=dict(key=k,status='selected' if r==ref else 'superseded',winner=ref)
    return winners,events,absent

def measure(text,unit,*,factors,missing,lo=None,hi=None,open_lo=False,open_hi=False,integer=False):
    """Priority: exact missing token, unit, parse, domain. Factor converts to target."""
    require(isinstance(text,str) and isinstance(unit,str),'explicitly label SQL NULLs before conversion')
    if text in missing:return missing[text],None
    if unit not in factors:return 'unit',None
    f=Decimal(str(factors[unit]))
    require(f.is_finite() and f>0,'factor must be finite positive')
    if '_' in text or not text.strip():return 'parse',None
    try:v=Decimal(text)
    except InvalidOperation:return 'parse',None
    if not v.is_finite():return 'parse',None
    v*=f
    if ((lo is not None and (v<Decimal(str(lo)) or open_lo and v==Decimal(str(lo)))) or
        (hi is not None and (v>Decimal(str(hi)) or open_hi and v==Decimal(str(hi)))) or
        (integer and v!=v.to_integral_value())):return 'range',None
    return 'valid',v

def paired(rows,*,uid,key,visit,value,levels,replicates):
    """Use pre-screened valid observations only. One difference per complete subject."""
    first,last=levels
    require(idkey(first)!=idkey(last) and replicates in ('error','mean'),'specify two distinct visits and replicate policy')
    groups=defaultdict(lambda:defaultdict(list));decisions={}
    for r in rows:
        k=idkey(key(r));i=idkey(uid(r));t=idkey(visit(r));v=Decimal(str(value(r)))
        require(i not in decisions and t in levels and v.is_finite(),f'bad id, visit or value at {i!r}')
        decisions[i]='unpaired'
        require(replicates=='mean' or not groups[k][t],f'replicate at {k!r} {t!r}')
        groups[k][t].append((i,v))
    pairs=[]
    for k,g in groups.items():
        if len(g)!=2:continue
        a,b=[mean(v for i,v in g[t]) for t in levels]
        ids=[[i for i,v in g[t]] for t in levels]
        pairs.append(dict(key=k,first=a,last=b,change=b-a,ids=ids))
        for subset in ids:
            for i in subset:decisions[i]='used'
    return pairs,decisions

def describe(values):
    x=[Decimal(str(v)) for v in values]
    require(x and all(v.is_finite() for v in x),'empty or nonfinite sample')
    return dict(n=len(x),mean=mean(x),median=median(x),sd=stdev(x) if len(x)>1 else None)

def reconcile(source,audit,*,uid,decision,allowed,original=()):
    """Compare already saved audit rows with raw rows. Map original fields by (raw,export)."""
    ref=unique(source,uid);seen=unique(audit,uid)
    require(ref.keys()==seen.keys(),f'audit keys differ: missing {list(ref.keys()-seen.keys())[:3]}, extra {list(seen.keys()-ref.keys())[:3]}')
    counts=Counter()
    for k,a in seen.items():
        status=decision(a)
        require(status in allowed,f'unknown decision at {k!r}')
        for before,after in original:
            require(ref[k][before]==a[after],f'audit text changed at {k!r} field {before}')
        counts[status]+=1
    return counts

def sensitivity(rows,*,uid,group,value,contrast):
    """Observed first-group mean minus second; omit each independent unit once."""
    a,b=contrast
    require(idkey(a)!=idkey(b),'contrast groups must differ')
    data=unique(rows,uid)
    sums=Counter();n=Counter();obs={}
    for i,r in data.items():
        g=group(r);x=Decimal(str(value(r)))
        require(g in (a,b) and x.is_finite(),'check group and outcome for '+str(i))
        n[g]+=1;sums[g]+=x;obs[i]=(g,x)
    if min(n[a],n[b])<2:
        return dict(status='not_estimable',reason='need at least two independent units per group',counts=dict(n))
    diff=sums[a]/n[a]-sums[b]/n[b]
    changes=[]
    for i,(g,x) in obs.items():
        v=(sums[a]-(x if g==a else 0))/(n[a]-int(g==a))-(sums[b]-(x if g==b else 0))/(n[b]-int(g==b))
        changes.append(dict(omit=i,contrast=v))
    return dict(status='descriptive',contrast=diff,counts=dict(n),low=min(changes,key=lambda r:r['contrast']),
                high=max(changes,key=lambda r:r['contrast']),changes=changes)

