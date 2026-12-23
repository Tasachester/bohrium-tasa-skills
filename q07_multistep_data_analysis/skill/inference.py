"""Predeclared analyses. Unadjusted intervals are explicitly distinguished from family decisions."""
import itertools,math,warnings
import numpy as np
from scipy import stats as st
from handoff import need
def interval(a,b):return [float(a-b),float(a+b)]
def basic(x):
    n=len(x);need(n,"no valid observations")
    a,b,c=np.quantile(x,[.25,.5,.75],method="linear")
    return dict(n=n,mean=float(np.mean(x)),sd=float(np.std(x,ddof=1)) if n>1 else None,
        min=float(np.min(x)),q1=float(a),median=float(b),q3=float(c),max=float(np.max(x)),iqr=float(c-a))
def sw(x):
    if not 3<=len(x)<=5000 or np.ptp(x)==0:return dict(status="not estimable (n or zero variance)")
    w,p=st.shapiro(x);return dict(W=float(w),p=float(p))
def boot(arrays,fn,rng,alpha):
    vals=[]
    for i in range(3000):
        v=fn(*[rng.choice(x,len(x),replace=True) for x in arrays])
        if np.isfinite(v):vals.append(v)
    return np.quantile(vals,[alpha/2,1-alpha/2]).tolist() if len(vals)>=2850 else None
def adjust(ps,mode):
    if mode=="none":return ps
    need(mode in ("holm","bh","bonferroni"),"unknown multiplicity method")
    idx=np.argsort(ps);q=np.asarray(ps)[idx];m=len(ps)
    if mode=="holm":t=np.maximum.accumulate(q*np.arange(m,0,-1))
    elif mode=="bh":t=np.minimum.accumulate((q*m/np.arange(1,m+1))[::-1])[::-1]
    else:t=q*m
    return np.minimum(1,t[np.argsort(idx)]).tolist()
def test(rows,c,rng,alpha):
    method=c["method"];y=c["y"];group=c.get("group")
    need(c.get("design") and c.get("rationale"),"state design evidence and selection before testing")
    need(y in rows[0],"unknown outcome "+y)
    if method in ("pearson","spearman","slope"):
        if group:
            need(isinstance(c.get("stratum"),str) and c["stratum"] and "levels" not in c,
                 "association with group requires one explicit stratum per test; omit group only for a pooled estimate")
        else:
            need("stratum" not in c and "levels" not in c,"association stratum requires group")
    if method=="paired":
        need(c.get("pair_id") in rows[0],"pair identifier required")
        eligible=[(r[group],r[c["pair_id"]]) for r in rows if r[group] in c["levels"]]
        need(len(set(eligible))==len(eligible) and all(k.strip() for _,k in eligible),"duplicate or missing pairing key")
    clean=[r for r in rows if r[y] and (not group or r[group])]
    out=dict(method=method,outcome=y,unit=c["unit"],design=c["design"],selection=c["rationale"],
        interval_level=1-alpha,interval_scope="pointwise, unadjusted",alternative="two-sided for signed contrasts, upper tail for omnibus")
    if method in ("pearson","spearman","slope"):
        a=[r for r in clean if r[c["x"]] and (not group or r[group]==c["stratum"])]
        n=len(a);need(n>=4,"too few pairs")
        if group:out.update(group=group,stratum=c["stratum"])
        if c.get("subject"):
            ids=[r[c["subject"]] for r in a]
            need(all(x.strip() for x in ids) and len(set(ids))==n,"repeated or missing subject in association")
        x,z=(np.array([float(r[k]) for r in a]) for k in [c["x"],y])
        need(np.isfinite(x).all() and np.isfinite(z).all(),"nonfinite predictor or response")
        need(np.ptp(x)>0 and np.ptp(z)>0,"constant variable")
        out.update(n=n,rows=[r["_row"] for r in a],excluded=len(rows)-n,x=c["x"])
        if method=="slope":
            fit=st.linregress(x,z);b=fit.slope;need(fit.stderr>0,"zero regression SE")
            out.update(se=fit.stderr,statistic=b/fit.stderr,df=n-2,p=fit.pvalue,effect=b,intercept=fit.intercept,
                effect_name="OLS slope per predictor unit",ci=interval(b,fit.stderr*st.t.ppf(1-alpha/2,n-2)),
                residual_normality=sw(z-fit.intercept-b*x),r2=fit.rvalue**2)
        elif method=="pearson":
            r,p=st.pearsonr(x,z);ci=np.tanh(interval(np.arctanh(r),st.norm.ppf(1-alpha/2)/math.sqrt(n-3))).tolist() if abs(r)<1 else None
            out.update(statistic=r,p=p,df=n-2,effect=r,ci=ci,effect_name="Pearson r, Fisher z interval",normality=[sw(x),sw(z)])
        else:
            r,p=st.spearmanr(x,z)
            def rho(ix):return st.spearmanr(x[ix],z[ix]).statistic
            out.update(statistic=r,p=p,effect=r,ci=boot([np.arange(n)],rho,rng,alpha),effect_name="Spearman rho, paired-row percentile bootstrap",warning="asymptotic p, small samples need permutation")
        return out
    levels=c["levels"]
    need(isinstance(levels,list) and all(isinstance(v,str) and v.strip() for v in levels),"levels must be an exact list")
    need(c.get("contrast") is True or not {r[group] for r in rows if r[group]}-set(levels),
         "unlisted groups; specify contrast:true for a planned subset")
    need(len(set(levels))==len(levels)>=2,"declare unique ordered groups")
    by=[[r for r in clean if r[group]==g] for g in levels]
    arrays=[np.asarray([float(r[y]) for r in rr]) for rr in by]
    need(all(np.isfinite(a).all() for a in arrays),"nonfinite response")
    n=[len(a) for a in arrays];need(min(n)>=2,"a group has fewer than two observations")
    out.update(levels=levels,n=n,summary=[basic(a) for a in arrays],rows=[[r["_row"] for r in rr] for rr in by],
        excluded=len(rows)-sum(n),normality=[sw(a) for a in arrays])
    if method=="paired":
        need(len(by)==2,"paired contrast requires two levels")
        ids=c["pair_id"];pairs=[{r[ids]:float(r[y]) for r in rr} for rr in by]
        need(all(len(d)==m and all(k.strip() for k in d) for d,m in zip(pairs,n)),"duplicate or empty pairing key")
        common=sorted(pairs[0].keys()&pairs[1].keys())
        complete=[{r[ids]:r["_row"] for r in rr} for rr in by]
        out.update(n_pairs=len(common),n=len(common),eligible_n=n,excluded=len(rows)-2*len(common),
            rows=[[g[k] for k in common] for g in complete])
        out["eligible_summary"]=out.pop("summary")
        d=np.asarray([pairs[0][k]-pairs[1][k] for k in common]);df=len(d)-1
        need(df>=1 and np.ptp(d)>0,"insufficient nonconstant paired differences")
        diff=float(d.mean());se=float(d.std(ddof=1)/np.sqrt(df+1))
        out.update(se=se,pairs=common,unmatched=sorted(pairs[0].keys()^pairs[1].keys()),normality=sw(d),
            effect_name="mean paired difference, first minus second",effect=diff,dz=diff/d.std(ddof=1),
            statistic=diff/se,df=df,p=2*st.t.sf(abs(diff/se),df),ci=interval(diff,se*st.t.ppf(1-alpha/2,df+0)),
            paired_summary=[basic(np.array([g[k] for k in common])) for g in pairs])
        out["summary"]=out["paired_summary"]
        return out
    if c.get("subject"):
        z=[r[c["subject"]] for rr in by for r in rr];need(all(k.strip() for k in z) and len(set(z))==len(z),"independence violated by repeated IDs")
    if all(np.ptp(a)==0 for a in arrays):raise ValueError("constant groups")
    f,p=st.levene(*arrays,center="median");out["brown_forsythe"]={"F":float(f),"p":float(p)} if np.isfinite(f) else None
    if method in ("welch","student","mannwhitney"):
        need(len(n)==2,"two groups only")
        x,z=arrays;a,b=n;diff=x.mean()-z.mean()
        if method=="mannwhitney":
            u,p=st.mannwhitneyu(x,z,alternative="two-sided",method="auto")
            def delta(x,z):
                z=np.sort(z);return (np.searchsorted(z,x,'left')+np.searchsorted(z,x,'right')).mean()/len(z)-1
            out.update(statistic=u,p=p,effect_name="Cliff delta first vs second, percentile bootstrap",effect=delta(x,z),ci=boot(arrays,delta,rng,alpha))
        else:
            v=x.var(ddof=1)/a;w=z.var(ddof=1)/b;sp=np.sqrt(((a-1)*a*v+(b-1)*b*w)/(a+b-2))
            se,df=(np.sqrt(v+w),(v+w)**2/(v*v/(a-1)+w*w/(b-1))) if method=="welch" else (sp*np.sqrt(1/a+1/b),a+b-2)
            need(se>0,"zero SE")
            out.update(statistic=diff/se,df=df,p=2*st.t.sf(abs(diff/se),df),effect_name="mean difference, first minus second",
                effect=diff,ci=interval(diff,se*st.t.ppf(1-alpha/2,df)),se=se,hedges_g_approx=diff/sp*(1-3/(4*(a+b)-9)))
    elif method in ("anova","welch_anova","kruskal"):
        k=len(n);N=sum(n)
        def eta(*a):
            total=np.var(np.concatenate(a))*N
            return 1-sum(np.var(t)*len(t) for t in a)/total if total>0 else np.nan
        if method=="kruskal":
            h,p=st.kruskal(*arrays)
            def eps(*a):
                try:return (st.kruskal(*a).statistic-k+1)/(N-k)
                except ValueError:return np.nan
            out.update(statistic=h,df=k-1,p=p,effect_name="rank epsilon squared (H-k+1)/(N-k), bootstrap",effect=eps(*arrays),ci=boot(arrays,eps,rng,alpha))
        else:
            if method=="anova":f,p=st.f_oneway(*arrays);df=[k-1,N-k]
            else:
                var=np.asarray([a.var(ddof=1) for a in arrays])
                need(np.all(var>0),"Welch ANOVA requires nonzero variances")
                wt=np.array(n)/var;mu=np.array([a.mean() for a in arrays])
                s=np.sum((1-wt/wt.sum())**2/(np.array(n)-1))
                f=np.sum(wt*(mu-np.average(mu,weights=wt))**2)/(k-1)/(1+2*(k-2)*s/(k*k-1))
                df=[k-1,(k*k-1)/(3*s)];p=st.f.sf(f,*df)
            out.update(statistic=f,df=df,p=p,effect_name="descriptive eta squared, within-group bootstrap",effect=eta(*arrays),ci=boot(arrays,eta,rng,alpha))
    else:raise ValueError("method needs an explicit extension")
    return out
def infer(rows,cfg):
    alpha=cfg.get("alpha",.05);need(0<alpha<1,"alpha")
    need(cfg.get("on_unavailable","stop") in ("stop","record"),"on_unavailable must be stop or record")
    rng=np.random.default_rng(cfg.get("seed",421))
    out=[];families={}
    for i,c in enumerate(cfg.get("tests",[])):
        need(c.get("alternative","two-sided")=="two-sided","one-sided alternative not implemented")
        for key,unit in (("y","unit"),("x","x_unit")):
            if key not in c or (key=="x" and c["method"]!="slope"):continue
            u=c.get(unit,"")
            need(isinstance(u,str) and u.strip().lower() not in ("","?","unknown","未知"),"declare "+unit)
            target=cfg.get("rules",{}).get(c[key],{}).get("target_unit")
            need(not target or target==u,unit+" differs from dictionary")
        try:
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("once");v=test(rows,c,rng,alpha)
                v["warnings"]=[str(x.message) for x in w][:8]
            need(math.isfinite(v["p"]) and math.isfinite(v["effect"]),"undefined test")
        except (ValueError,ArithmeticError) as exc:
            if cfg.get("on_unavailable")!="record":raise
            v=dict(method=c["method"],outcome=c["y"],unit=c["unit"],levels=c.get("levels"),
                   status="not_estimable",reason=str(exc),effect=None,ci=None,p=None,p_adjusted=None)
        families.setdefault(c.get("family","main"),[]).append(i);out.append(v)
    for family,idx in families.items():
        method=cfg.get("adjust","holm") if len(idx)>1 else "none"
        for i,q in zip(idx,adjust([out[j]["p"] if out[j]["p"] is not None else 1.0 for j in idx],method)):
            v=out[i];v.update(family=family,adjust=method,alpha=alpha,family_size=len(idx))
            if v["p"] is None:continue
            v["p_adjusted"]=float(q)
            v["effect_unit"]=v["unit"] if v["method"] in ("paired","student","welch") else (
                v["unit"]+"/"+cfg["tests"][i]["x_unit"] if v["method"]=="slope" else "unitless")
            v["interpretation"]=("Evidence against this null" if q<alpha else "Insufficient evidence against this null, not evidence of equivalence")+f" at alpha {alpha}. Effect unit: {v['effect_unit']}. Check design, units and interval. No causal claim."
    return out
