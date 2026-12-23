"""Predeclared adjusted effects. No data-dependent predictor selection."""
import numpy as np
from scipy import stats
from handoff import need


def design(rows, c):
    x, y = c["x"], c["y"]
    numeric = [x] + c.get("covariates", [])
    factors = c.get("factors", {})
    columns = [y] + numeric + list(factors)
    need(len(columns) == len(set(columns)), "overlapping predictor/outcome/factor")
    keep = [r for r in rows if all(r[k] != "" for k in columns)]
    need(keep, "no complete regression rows")
    mat = [[1.]*len(keep)] + [[float(r[k]) for r in keep] for k in numeric]
    names = ["(intercept)"] + numeric
    for col, levels in factors.items():
        need(len(levels) >= 2 and len(set(levels)) == len(levels)
             and set(levels) == {r[col] for r in keep}, "factor levels do not match: "+col)
        for key in levels[1:]:
            names.append(col+"="+key)
            mat.append([float(r[col]==key) for r in keep])
    X = np.array(mat).T
    z = np.array([float(r[y]) for r in keep])
    need(np.isfinite(X).all() and np.isfinite(z).all(), "nonfinite model value")
    need(len(set(names)) == len(names), "ambiguous model term")
    return keep, X, z, names


def adjusted(rows, c, alpha, sw):
    keep, X, y, names = design(rows, c)
    n, k = X.shape
    df = n-k
    need(df >= 2 and np.ptp(y)>0, "too few residual degrees of freedom or constant outcome")
    coefs, _, rank, sing = np.linalg.lstsq(X, y, rcond=None)
    need(rank == k and sing[0]/sing[-1] < 1e10, "rank deficient or ill-conditioned model")
    eps = y-X@coefs
    sse = float(eps@eps)
    sst = float(np.sum((y-y.mean())**2))
    need(sse > np.finfo(float).eps*sst, "zero residual variance")
    inv = np.linalg.pinv(X)
    h = np.sum(X*inv.T,axis=1)
    need(np.max(h) < 1-1e-10, "unit leverage: uncertainty not estimable")
    covariance = c.get("covariance", "HC3")
    need(covariance in ("HC3","classical"), "choose HC3 or classical")
    if covariance == "HC3":
        weighted = inv*(eps/(1-h))
        variance = weighted@weighted.T
    else:
        variance = inv@inv.T*(sse/df)
    se = np.sqrt(np.diag(variance))
    need(np.all(se>0), "zero coefficient SE")
    b, s = float(coefs[1]), float(se[1])
    t = b/s
    margin = s*stats.t.ppf(1-alpha/2,df)
    cook = eps**2/(k*sse/df)*h/(1-h)**2
    high = [dict(row=r["_row"], leverage=float(h[i]), cooks_distance=float(cook[i]))
            for i,r in enumerate(keep) if h[i]>2*k/n or cook[i]>4/n]
    return dict(n=n,rows=[r["_row"] for r in keep],excluded=len(rows)-n,x=c["x"],
                covariates=c.get("covariates",[]), factors=c.get("factors",{}),
                references={k:v[0] for k,v in c.get("factors",{}).items()},
                coefficients=dict(zip(names,coefs.tolist())), covariance=covariance,
                effect_name="conditional OLS slope, other terms fixed",effect=b,
                ci=[b-margin,b+margin],se=s,statistic=t,df=df,p=2*stats.t.sf(abs(t),df),
                r2=1-sse/sst,adjusted_r2=1-(sse/df)/(sst/(n-1)),
                residual_normality=sw(eps),condition_number=float(sing[0]/sing[-1]),
                influence=high,warning="Review residuals, dependence, confounding and influence; no automatic exclusions. "
                +("HC3 with approximate t reference." if covariance=="HC3" else "Classical SE assumes constant variance."))
