"""Reconstruct endpoint cohorts and check the exported inferential numbers."""
import math
from handoff import need


def approx(a,b,label):
    need(math.isclose(float(a),float(b),rel_tol=2e-8,abs_tol=2e-12), "recomputed "+label)


def calculated(t,c,table):
    import numpy as np
    from scipy import stats
    method=t["method"]
    if c.get("group") and "stratum" in c:
        table=[r for r in table if r[c["group"]]==c["stratum"]]
    def verify_interval(lo,hi):
        need(isinstance(t["ci"],list) and len(t["ci"])==2,"invalid interval")
        for a,b in zip(t["ci"],(lo,hi)):approx(a,b,"interval")
    by_id={r["_row"]:r for r in table}
    def vector(group,k):
        return np.asarray([float(by_id[i][k]) for i in group])
    y=c["y"]
    if method in ("pearson","spearman","slope","ols"):
        valid=[r for r in table if all(r[k] for k in [y,c["x"]]+c.get("covariates",[])+list(c.get("factors",{})))]
        need(t["rows"]==[r["_row"] for r in valid],"model cohort")
        x=vector(t["rows"],c["x"]);z=vector(t["rows"],y)
        need(t["n"]==len(x),"association denominator")
        if method=="ols":
            # QR and manually weighted score residuals instead of the SVD fit.
            cols=[np.ones(len(x)),x]+[vector(t["rows"],key) for key in c.get("covariates",[])]
            for key,levels in c.get("factors",{}).items():
                for category in levels[1:]:
                    cols.append(np.array([float(row[key]==category) for row in valid]))
            X=np.column_stack(cols);q,r=np.linalg.qr(X,mode="reduced")
            b=np.linalg.solve(r,q.T@z)
            residual=z-X@b
            weight=np.linalg.solve(r.T,np.eye(len(b))[:,1])
            df=len(z)-len(b)
            if t["covariance"]=="HC3":
                h=(q*q).sum(axis=1)
                se=np.linalg.norm((q@weight)*residual/(1-h))
            else:se=np.linalg.norm(weight)*np.linalg.norm(residual)/math.sqrt(df)
            approx(t["se"],se,"adjusted SE")
            approx(t["df"],df,"model df")
            effect=b[1];stat=effect/se;p=2*stats.t.sf(abs(stat),df)
            half=stats.t.ppf(1-t["alpha"]/2,df)*se
            for a,v in zip(t["ci"],[effect-half,effect+half]):approx(a,v,"regression interval")
        elif method=="slope":
            stat=stats.pearsonr(x,z).statistic
            effect=np.cov(x,z)[0,1]/np.var(x,ddof=1)
            stat=stat*math.sqrt((len(z)-2)/(1-stat**2))
            p=2*stats.t.sf(abs(stat),len(z)-2)
            approx(t["df"],len(z)-2,"slope df")
            ssx=sum((x-x.mean())**2)
            sse=sum((z-z.mean()-effect*(x-x.mean()))**2)
            se=math.sqrt(sse/(len(z)-2)/ssx)
            approx(t["se"],se,"slope SE")
            margin=se*stats.t.ppf(1-t["alpha"]/2,len(z)-2)
            verify_interval(effect-margin,effect+margin)
        elif method=="pearson":
            effect=stat=np.corrcoef(x,z)[0,1]
            ref=stats.pearsonr(x,z)
            p=ref.pvalue
            approx(t["df"],len(z)-2,"Pearson df")
            if abs(ref.statistic)<1:
                ci=ref.confidence_interval(confidence_level=1-t["alpha"])
                verify_interval(ci.low,ci.high)
            else:need(t["ci"] is None,"boundary correlation interval")
        else:
            effect=stat=np.corrcoef(stats.rankdata(x),stats.rankdata(z))[0,1]
            p=stats.spearmanr(x,z).pvalue
    else:
        groups=[[r for r in table if r[c["group"]]==k and r[y]!=""] for k in c["levels"]]
        if method=="paired":
            pairs=[{r[c["pair_id"]]:r["_row"] for r in g} for g in groups]
            common=sorted(set(pairs[0])&set(pairs[1]))
            selected=[[a[key] for key in common] for a in pairs]
        else:selected=[[r["_row"] for r in g] for g in groups]
        need(t["rows"]==selected,"selected observations changed")
        a=[vector(g,y) for g in selected]
        need(t["n"]==(len(a[0]) if method=="paired" else list(map(len,a))),"group denominator")
        if method in ("welch","student","paired"):
            ref=(stats.ttest_rel(*a) if method=="paired" else stats.ttest_ind(*a,equal_var=method=="student"))
            stat,p=ref.statistic,ref.pvalue
            effect=np.mean(a[0])-np.mean(a[1])
            if hasattr(ref,"df"):approx(t["df"],ref.df,"contrast df")
            if hasattr(ref,"confidence_interval"):
                ci=ref.confidence_interval(confidence_level=1-t["alpha"])
                verify_interval(*ci)
        elif method=="mannwhitney":
            stat,p=stats.mannwhitneyu(*a,alternative="two-sided")
            effect=2*stat/(len(a[0])*len(a[1]))-1
        elif method=="kruskal":
            stat,p=stats.kruskal(*a)
            effect=(stat-len(a)+1)/(sum(map(len,a))-len(a))
        else:
            flat=np.concatenate(a)
            effect=sum(len(v)*(v.mean()-flat.mean())**2 for v in a)/np.sum((flat-flat.mean())**2)
            if method=="anova":stat,p=stats.f_oneway(*a)
            else:
                # Independent optimized library path when available.
                try:stat,p=stats.f_oneway(*a,equal_var=False)
                except TypeError:
                    stat=t["statistic"];p=stats.f.sf(stat,*t["df"])
    for key,value in (("statistic",stat),("effect",effect),("p",p)):
        if key=="p":need(math.isclose(t[key],value,rel_tol=2e-7,abs_tol=1e-300),"recomputed p")
        else:approx(t[key],value,key)


def reconcile_tests(table,cfg,tests):
    from decisions import expanded
    specs=expanded(cfg)
    need(len(tests)==len(specs),"missing planned tests")
    families={}
    for i,(c,t) in enumerate(zip(specs,tests)):
        family=c.get("family","main")
        need(t["index"]==i and t["family"]==family and t["method"]==c["method"]
             and t["outcome"]==c["y"],"test identity")
        families.setdefault(family,[]).append(t)
        if t["status"]=="not_estimable":
            need(t["reason"] and all(t[key] is None for key in ("effect","ci","p","p_adjusted")),
                 "unavailable test should not report estimates")
        else:
            calculated(t,c,table)
    for values in families.values():
        n=len(values)
        ranked=sorted(values,key=lambda t:t["p"] if t["p"] is not None else 1.0)
        ps=[t["p"] if t["p"] is not None else 1.0 for t in ranked]
        mode=cfg.get("adjust","holm") if n>1 else "none"
        for i,t in enumerate(ranked):
            need(t["family_size"]==n and t["adjust"]==mode,"family definition")
            if t["p"] is None:continue
            if mode=="holm":q=max((n-j)*ps[j] for j in range(i+1))
            elif mode=="bh":q=min(n*ps[j]/(j+1) for j in range(i,n))
            elif mode=="bonferroni":q=n*ps[i]
            else:q=ps[i]
            approx(t["p_adjusted"],min(1,q),"multiplicity")
