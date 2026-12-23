"""Difference, practical importance and separate equivalence family."""
from decimal import Decimal
import math
from handoff import need
import q9B, q9C
from scipy.stats import t


def convert(s,u):
    need(set(s)=={"value","unit","source"} and type(s["value"]) in (float,int)
         and isinstance(s["source"],str) and s["source"].strip(),"界值须有数值、单位和出处")
    a=s["unit"]
    x=Decimal(str(s["value"]))
    if a!=u:
        tables=[{"V":0,"mV":-3,"μV":-6,"uV":-6},{"g":0,"kg":3,"mg":-3,"μg":-6,"ug":-6},
                {"Pa":0,"kPa":3,"MPa":6},{"m":0,"cm":-2,"mm":-3,"μm":-6,"um":-6}]
        d=next((v for v in tables if a in v and u in v),None)
        need(d,"界值单位不同类或换算尚未支持")
        x=x.scaleb(d[a]-d[u])
    need(0<float(x)<math.inf,"须提供有限正界值")
    return dict(input=s,value=float(x),unit=u)


def analyze(cfg,out,r):
    opt=cfg["extension"]
    need(isinstance(opt,dict) and not set(opt)-{"importance","equivalence"},"请核查扩展键")
    tests=[(i,x) for i,x in enumerate(r["tests"]) if x["method"] in ("welch","student","paired")]
    need(tests,"需提供双侧均值差检验")
    names={x["outcome"] for i,x in tests}
    imp,eq=[opt.get(k,{}) for k in ("importance","equivalence")]
    if eq:
        from handoff import read
        need(not read(out/"design.json")["missing_margin_evidence"],"等效族缺少题面预设界值的依据")
    for mapping in (imp,eq):
        need(isinstance(mapping,dict) and set(mapping)<=names,"存在未匹配的结局")
    need(not set(eq).intersection(cfg.get("equivalence_margins",{})),"勿重复设置同一等效界值")
    m=sum(x["outcome"] in eq for i,x in tests)
    band={a["test"]:a for a in q9B.run(cfg,out,r)}
    lines=["差异依照主检验，实际重要性使用 Bonferroni 同时区间，等效另作双单侧检验。"
           "未拒绝零差异不能推出等效。均值差区间不能当作个体范围或因果效应。"]
    results=[]
    status="ok"
    for i,x in tests:
        y=x["outcome"]
        if x["status"]!="estimated":
            status="partial"
            results.append(dict(test=i,status=x["status"],reason=x["reason"],effect=None))
            lines.append(f"{y} 无法估计，保留计划族名额。{x['reason']}")
            continue
        u=x["effect_unit"]
        a=x["alpha"]
        lo,hi=band[i]["lower"],band[i]["upper"]
        rec={k:x[k] for k in ("status","method","n","rows","levels","outcome","effect","ci","alpha",
                                "family","family_size","adjust","p","p_adjusted")}
        rec.update(test=i,unit=u,difference=x["p_adjusted"]<a,simultaneous_ci=[lo,hi],
                   importance=None,equivalence=None)

        msg=[f"{y}，{x['levels'][0]} 减 {x['levels'][1]}，均值差 {x['effect']:.6g} {u}。"
             f"原族 {x['family']}（{x['adjust']}，共 {x['family_size']} 项）判定 p 为 {fmt(x['p_adjusted'])}，"
             +("有差异证据。" if rec["difference"] else "差异证据不足。")
             +f"{1-a:.2%} 同时区间为 [{lo:.6g}, {hi:.6g}] {u}。"]
        base=x.get("practical_threshold")
        if y in imp or base:
            info=convert(imp.get(y,base),u)
            v=info["value"]
            need(not base or v==base["value"],"与原有实际意义界值冲突")
            region="above" if lo>v else "below" if hi< -v else "inside" if lo> -v and hi<v else "uncertain"
            reading={"above":"区间高于正界","below":"区间低于负界","inside":"区间落在界内",
                     "uncertain":"区间触及或跨过界值，实际意义未定"}
            rec["importance"]=dict(**info,region=region)
            msg.append(f"实际意义界值 ±{v:.6g} {u}，依据为 {info['input']['source']}。{reading[region]}。")
        else:
            msg.append("未见预设实际意义界值，重要性待确认。")
        if y in eq:
            need(a<.5,"等效分析要求 alpha 小于 0.5")
            info=convert(eq[y],u)
            v=info["value"]
            p1=float(t.sf((x["effect"]+v)/x["se"],x["df"]))
            p2=float(t.cdf((x["effect"]-v)/x["se"],x["df"]))
            p=min(1.,m*max(p1,p2))
            h=float(t.isf(a/m,x["df"]))*x["se"]
            ci=[x["effect"]-h,x["effect"]+h]
            need((p<a)==(ci[0]>-v and ci[1]<v) or math.isclose(p,a,abs_tol=1e-12),"核对临界值")
            rec["equivalence"]=dict(**info,size=m,p_lower=p1,p_upper=p2,p_family=p,
                                    level=1-2*a/m,ci=ci,equivalent=p<a)
            msg.append(f"等效界值 ±{v:.6g} {u}，依据为 {info['input']['source']}。"
                       f"等效族共 {m} 项，Bonferroni 校正 p 为 {fmt(p)}，"
                       f"对应逐项区间（{1-2*a/m:.3%}）为 [{ci[0]:.6g}, {ci[1]:.6g}] {u}，"
                       +("支持界值内等效。" if p<a else "等效证据不足。"))
        elif y in cfg.get("equivalence_margins",{}):
            msg.append("等效按原计划另见 equivalence.json。")
        else:
            msg.append("未预设等效界值，未作等效判断。")
        lines.append("".join(msg)+f" 见 report.json#/tests/{i}。")
        results.append(rec)
    return dict(status=status,results=results,summary="\n\n".join(lines))


def fmt(x):
    return f"{x:.6g}" if x else "低于数值精度"


def run(cfg,out,report):
    try:
        return analyze(cfg,out,report)
    except (KeyError,ValueError,TypeError,ArithmeticError) as exc:
        return dict(status="blocked",results=[],summary=f"暂停额外解释，主分析另见 tests.json。请核查 {exc}")
