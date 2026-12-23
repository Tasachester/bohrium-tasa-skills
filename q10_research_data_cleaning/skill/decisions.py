"""Tools for non-rectangular research tasks. Never infer keys or unit policy."""
from collections import defaultdict, Counter
from decimal import Decimal, DecimalException, Inexact, InvalidOperation, Overflow, localcontext
from statistics import mean,median,stdev
from math import isfinite

def require(flag,why):
    if not flag: raise ValueError(why)

def _shape(x,label,rank=False):
    """Type per position, including tuple arity and nesting. Never normalize an ID."""
    if type(x) is tuple:
        require(x,f'empty compound {label}')
        return tuple(_shape(v,label,rank) for v in x)
    good=type(x) is int or (type(x) is str and x.strip())
    if rank:
        good=good or (type(x) is float and isfinite(x)) or (type(x) is Decimal and x.is_finite())
    if not good:
        expected='nonblank text, integer or finite number' if rank else 'nonblank string or integer'
        raise ValueError(f'expected {expected} for {label}, saw {x!r}')
    return type(x).__name__

def idkey(x):
    _shape(x,'key')
    return x

def _consistent(label,rank=False):
    first=None
    def check(x):
        nonlocal first
        shape=_shape(x,label,rank)
        if first is None:first=shape
        if shape!=first:raise ValueError(f'inconsistent {label} type or shape: {shape!r} vs {first!r}')
        return x
    return check

def _index(rows,key,check):
    require(not isinstance(rows,(str,bytes)),'supply a collection of records or keys')
    d={}
    for row in rows:
        k=check(key(row))
        require(k not in d,f'ambiguous reference key {k!r}')
        d[k]=row
    require(d,'empty reference')
    return d

def unique(rows,key):
    return _index(rows,key,_consistent('reference key'))

def select(rows, *, uid, key, rank=None, expected=None, complete=False):
    """Maximal rank wins, explicit tie-break required. rank=None refuses duplicate keys."""
    check=_consistent('selection key')
    expected=None if expected is None else _index(expected,lambda x:x,check)
    require(not complete or expected is not None,'supply expected keys')
    lookup=_index(rows,uid,_consistent('record ID'))
    groups=defaultdict(list)
    events={}
    for ref,row in lookup.items():
        k=check(key(row))
        if expected is not None and k not in expected:
            events[ref]=dict(key=k,status='orphan',winner=None)
        else:groups[k].append(ref)
    absent=[k for k in expected or () if k not in groups]
    require(not complete or not absent,f'{len(absent)} missing keys e.g. {absent[:3]}')
    winners={};check_rank=_consistent('rank',rank=True)
    for k,refs in groups.items():
        if len(refs)>1:
            require(rank is not None,f'review duplicate key {k!r}')
            ranks={r:check_rank(rank(lookup[r])) for r in refs}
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
    with localcontext() as ctx:
        ctx.traps[Inexact]=ctx.traps[InvalidOperation]=ctx.traps[Overflow]=True
        try:
            f=Decimal(str(factors[unit]))
            bounds=[None if x is None else Decimal(str(x)) for x in (lo,hi)]
        except DecimalException as e:raise ValueError('invalid factor or bounds') from e
        lo,hi=bounds
        require(f.is_finite() and f>0,'factor must be finite positive')
        require(all(x is None or x.is_finite() for x in bounds) and
                (lo is None or hi is None or lo<=hi),'invalid bounds')
        if '_' in text or not text.strip():return 'parse',None
        try:v=Decimal(text)
        except InvalidOperation:return 'parse',None
        if not v.is_finite():return 'parse',None
        # Decimal construction is exact; a product needs at most the sum of digit counts.
        ctx.prec=max(ctx.prec,len(v.as_tuple().digits)+len(f.as_tuple().digits))
        try:v*=f
        except DecimalException as e:raise ValueError('cannot represent exact conversion') from e
        if ((lo is not None and (v<lo or open_lo and v==lo)) or
            (hi is not None and (v>hi or open_hi and v==hi)) or
            (integer and v!=v.to_integral_value())):return 'range',None
    return 'valid',v

def paired(rows,*,uid,key,visit,value,levels,replicates):
    """Use pre-screened valid observations only. One difference per complete subject."""
    first,last=levels
    check_visit=_consistent('visit');check_key=_consistent('pair key');check_id=_consistent('record ID')
    require(check_visit(first)!=check_visit(last) and replicates in ('error','mean'),'specify two distinct visits and replicate policy')
    groups=defaultdict(lambda:defaultdict(list));decisions={}
    for r in rows:
        k=check_key(key(r));i=check_id(uid(r));t=check_visit(visit(r));v=Decimal(str(value(r)))
        require(i not in decisions and t in levels and v.is_finite(),f'bad id, visit or value at {i!r}')
        decisions[i]='unpaired'
        require(replicates=='mean' or not groups[k][t],f'replicate at {k!r} {t!r}')
        groups[k][t].append((i,v))
    pairs=[]
    for k,g in groups.items():
        if len(g)!=2:continue
        with localcontext() as ctx:
            ctx.prec=max(120,ctx.prec);ctx.traps[Inexact]=True
            a,b=[mean(v for i,v in g[t]) for t in levels]
            change=b-a
        ids=[[i for i,v in g[t]] for t in levels]
        pairs.append(dict(key=k,first=a,last=b,change=change,ids=ids))
        for subset in ids:
            for i in subset:decisions[i]='used'
    return pairs,decisions

def describe(values):
    x=[Decimal(str(v)) for v in values]
    require(x and all(v.is_finite() for v in x),'empty or nonfinite sample')
    with localcontext() as ctx:
        ctx.prec=max(120,ctx.prec);ctx.traps[Inexact]=True
        return dict(n=len(x),mean=mean(x),median=median(x),sd=stdev(x) if len(x)>1 else None)

def reconcile(source,audit,*,uid,decision,allowed,original=(),events=None,winner=None):
    """Use independent events for exact row decisions. Without them only check IDs, text and allowed labels."""
    check=_consistent('record ID')
    ref=_index(source,uid,check);seen=_index(audit,uid,check)
    require(ref.keys()==seen.keys(),f'audit keys differ: missing {list(ref.keys()-seen.keys())[:3]}, extra {list(seen.keys()-ref.keys())[:3]}')
    require(winner is None or (events is not None and callable(winner)),'winner check needs events and a reader')
    if events is None:
        import warnings
        warnings.warn('Counts only. Supply independent events and a winner reader to detect swapped decisions.',
                      RuntimeWarning,stacklevel=2)
    if events is not None:
        require(isinstance(events,dict) and events.keys()==ref.keys(),'need every source decision and no extra IDs')
        for k in events:check(k)
    original=tuple(original)
    counts=Counter()
    for k,a in seen.items():
        status=decision(a)
        require(status in allowed,f'unknown decision at {k!r}')
        if events is not None:
            ev=events[k]
            require(isinstance(ev,dict) and 'status' in ev and ev['status']==status,
                    f'audit decision differs at {k!r}')
            if winner is not None:
                found=winner(a)
                require('winner' in ev and ev['winner']==found and
                        (found is None or check(found) in ref),f'audit winner differs at {k!r}')
        for before,after in original:
            require(ref[k][before]==a[after],f'audit text changed at {k!r} field {before}')
        counts[status]+=1
    return counts

def impact(rows,*,uid,events,classify):
    """Describe how an earlier alternative differs. No automatic substitution."""
    data=unique(rows,uid)
    require(set(events)==set(data),'need all and only the selection decisions')
    result=[];seen=set()
    for i,ev in events.items():
        if ev['status']!='superseded':continue
        w=ev['winner']
        require(events[w]['key']==ev['key'] and events[w]['status']=='selected','selection mismatch')
        before=classify(data[i]);after=classify(data[w])
        require(len(before)==len(after)==3,'classify each source as (status, value, target_unit)')
        require(before[2]==after[2],'review target-unit mismatch')
        result.append(dict(key=ev['key'],previous=i,winner=w,before=before,after=after,
                           changed=before!=after,reason_changed=before[0]!=after[0]))
        if before!=after:seen.add(ev['key'])
    return dict(alternatives=result,affected_keys=len(seen),repeated_keys=len({r['key'] for r in result}))

