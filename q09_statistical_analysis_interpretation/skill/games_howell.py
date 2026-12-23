"""Dual-scale audit of all Games–Howell contrasts in one prespecified family."""
import csv
import math
import statistics
import warnings
from html import escape
from itertools import combinations
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def label(s):
    return escape(str(s)).replace("\n", " ").replace("\r", " ").replace("|", "&#124;")


def prob(p):
    return f"{p:.6g}" if p else "低于数值分辨率"


def diagnostic(test, key):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        statistic, p = map(float, test())
    if not (math.isfinite(statistic) and math.isfinite(p)):
        return dict(status="not_estimable", reason="统计量退化")
    return {key: statistic, "p": p, "warnings": [str(w.message) for w in caught]}


def collect(cfg, out, spec, audit):
    fields = ("y", "group", "design", "unit")
    require(isinstance(spec, dict) and spec.get("method") == "games_howell",
            "extension.method 须为 games_howell")
    allowed = {*fields, "method", "levels", "subject", "independent_rows",
               "max_missing", "alternative", "rationale"}
    require(set(spec) <= allowed, "无法处理这些扩展选项 " + ", ".join(sorted(set(spec) - allowed)))
    require(spec.get("alternative", "two-sided") == "two-sided", "本扩展仅支持双侧全组对比")
    require(all(isinstance(spec.get(k), str) and spec[k].strip() for k in fields),
            "缺少结局、分组、设计依据或单位")
    y, g, design, unit = (spec[k] for k in fields)
    require(unit.strip().casefold() not in {"?", "unknown", "tbd", "未知", "待确认", "n/a", "na", "null"},
            "需先确认结局单位")
    rule = cfg.get("rules", {}).get(y, {})
    require(rule.get("target_unit", unit) == unit, "结局单位与字典不一致")
    require(rule.get("type", "number") == "number", "须使用连续数值结局")
    for item in cfg.get("describe", []):
        if y in item.get("fields", []):
            require(item.get("units", {}).get(y, unit) == unit, "扩展单位与描述统计不符")
    for item in cfg.get("tests", []):
        if item.get("y") == y:
            require(item.get("unit", unit) == unit, "扩展单位与主检验不符")
            require(not item.get("pair_id") and item.get("method") != "paired",
                    "同一结局有配对分析，先复核独立性")
    levels = spec.get("levels")
    require(isinstance(levels, list) and len(levels) >= 3
            and all(isinstance(v, str) and v.strip() for v in levels)
            and len(set(levels)) == len(levels), "至少指定三个互异组名，按实际标签列全")
    subj = spec.get("subject")
    basis = spec.get("independent_rows")
    require(not cfg.get("melt"), "展长记录可能存在个体内依赖，先核对设计")
    require((isinstance(subj, str) and subj.strip() and basis is None)
            or (subj is None and isinstance(basis, str) and basis.strip()),
            "指定独立个体键 subject，无键须提供 independent_rows 的独立性依据")
    columns = [y, g] + ([subj] if subj else [])
    require(len(set(columns)) == len(columns) and "_row" not in columns,
            "列角色不可重复，行号不能代替个体键")
    alpha = cfg.get("alpha", 0.05)
    limit = spec.get("max_missing", 1)
    require(type(alpha) in (int, float) and 0 < alpha < 1 and 0 < 1-alpha < 1,
            "请检查顶层 alpha 及其精度")
    require(type(limit) in (int, float) and 0 <= limit <= 1, "缺失率界限须在 0 至 1 之间")
    audit.update(outcome=y, group=g, unit=unit, levels=levels, design=design,
                 subject=subj, independent_rows=basis, alpha=alpha, interval_level=1-alpha,
                 family_size=math.comb(len(levels), 2), max_missing=spec.get("max_missing"),
                 interval_scope="approximate simultaneous, all pairs of a single endpoint")
    with (Path(out) / "cohort.csv").open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        require(set(columns + ["_row"]) <= set(reader.fieldnames or []), "请核对分析表字段")
        rows = list(reader)
    require(len({r["_row"] for r in rows}) == len(rows), "分析行号重复")
    require({r[g] for r in rows} == set(levels), "实际组别与预设不符，排查空标签、缺组或额外组")
    if subj:
        seen = {}
        for r in rows:
            subject = r[subj].strip()
            require(subject, f"个体键缺失，见源行 {r['_row']}")
            if subject in seen:
                raise ValueError(f"个体键重复，见源行 {seen[subject]}、{r['_row']}，请核对配对或聚类")
            seen[subject] = r["_row"]
    samples = []
    audit["groups"] = []
    for level in levels:
        subset = [r for r in rows if r[g] == level]
        valid = [r for r in subset if r[y] != ""]
        missing = [r["_row"] for r in subset if r[y] == ""]
        values = []
        for r in valid:
            try:
                value = float(r[y])
            except (TypeError, ValueError):
                raise ValueError(f"结局未清洗为数值，见源行 {r['_row']}") from None
            require(math.isfinite(value), f"非有限结局，见源行 {r['_row']}")
            values.append(value)
        n = len(values)
        audit["groups"].append(dict(level=level, total=len(subset), n=n,
                                    rows=[r["_row"] for r in valid], missing=len(missing),
                                    missing_rows=missing, missing_fraction=len(missing)/len(subset)))
        samples.append(values)
    for group, values in zip(audit["groups"], samples):
        name = group["level"]
        require(group["missing_fraction"] <= limit, f"组 {name} 的结局缺失率超过预设限值")
        require(len(values) >= 2, f"组 {name} 有效样本量不足 2")
        variance = statistics.variance(values)
        require(0 < variance < math.inf, f"组 {name} 为零方差或数值溢出")
        group.update(mean=statistics.mean(values), variance=variance)
    return samples


def contrast(a, b, audit, stats):
    left, right = a["level"], b["level"]
    n, m = a["n"], b["n"]
    v, w = a["variance"]/n, b["variance"]/m
    se = math.sqrt(v+w)
    df = 1/((v/(v+w))**2/(n-1) + (w/(v+w))**2/(m-1))
    diff = a["mean"] - b["mean"]
    t = diff/se
    q = abs(t)*math.sqrt(2)
    k = len(audit["levels"])
    alpha = audit["alpha"]
    require(all(map(math.isfinite, (diff, se, df, q))), "均值差或标准误溢出，先确认数值尺度")
    p = float(2*stats.t.sf(abs(t), df))
    adj = float(stats.studentized_range.sf(q, k, df))
    critical = float(stats.studentized_range.ppf(1-alpha, k, df))
    half = critical * (se/math.sqrt(2))
    lo, hi = diff-half, diff+half
    require(0 <= adj <= 1 and 0 <= p <= 1 and 0 < half < math.inf
            and all(map(math.isfinite, (lo, hi))), "分布尾部或区间计算失败")
    # The studentized range is the maximum over k(k-1)/2 absolute
    # pairwise contrasts with a shared variance denominator at this df.
    # sf can lose precision by subtracting a CDF near one.
    library_sf = adj
    if k == 3:
        from scipy.integrate import quad
        def radial(angle):
            return math.exp(-df/2*math.log1p(q*q/(2*df*math.cos(angle)**2)))
        area,error = quad(radial,0,math.pi/6,epsabs=1e-300,epsrel=1e-12)
        require(error <= max(1e-299,area*1e-9), "三组尾概率积分不稳定")
        adj=min(1.,area*6/math.pi)
    upper = min(1., k*(k-1)/2*p)
    unreliable = (k!=3 and adj < 1e-10) or adj==0 or adj < p-1e-12 or adj > upper+1e-12
    if unreliable:
        require(upper < alpha or p >= alpha, "极小尾概率的界跨过判定阈值，须提高数值精度")
    reject = (upper < alpha) if unreliable else (adj < alpha)
    require(reject == (lo > 0 or hi < 0) or abs(adj-alpha) < 1e-10,
            "全族概率与区间冲突，请复核数值精度")
    return dict(levels=[left, right], n=[n, m], rows=[a["rows"], b["rows"]],
                effect=diff, unit=audit["unit"], se=se, df=df, t=t, q=q, q_critical=critical,
                p=p, p_adjusted=adj, ci=[lo, hi], significant=reject,
                p_bounds=[p,upper],library_sf=library_sf,tail_method="angular" if k==3 else "scipy",
                precision_warning=("极小尾概率仅解释界限，p_adjusted 保留数值库原值供审计" if unreliable else None))


def render(audit):
    unit = label(audit["unit"])
    lines = [f"Games–Howell 双侧比较。{label(audit['outcome'])} 按 {label(audit['group'])} 分组，"
             f"共 {audit['family_size']} 个预设对比，α = {audit['alpha']:.6g}，"
             f"均值差按前组减后组给出，区间为约 {100*audit['interval_level']:.6g}% 的同时置信区间。",
             "", f"设计依据为{label(audit['design'])}。"]
    if audit["subject"] is None:
        lines.append("没有个体键，无法排查重复个体。逐行独立依据为" + label(audit["independent_rows"]) + "。")
    for g in audit["groups"]:
        sw = g["shapiro"]
        test = f"W = {sw['W']:.6g}，p = {prob(sw['p'])}" if "p" in sw else sw["reason"]
        lines.append(f"- {label(g['level'])} 有效 {g['n']}/{g['total']}，缺失 {g['missing']}，"
                     f"均值 {g['mean']:.6g} {unit}，样本 SD {math.sqrt(g['variance']):.6g} {unit}，"
                     f"Shapiro–Wilk {test}。")
    bf = audit["brown_forsythe"]
    lines.extend(["", "Brown–Forsythe " + (f"F = {bf['F']:.6g}，p = {prob(bf['p'])}。" if "p" in bf
                                           else "诊断退化，无法估计。"),
                  "该比较允许异方差，依赖组间及组内独立、各组近似正态等条件。诊断无法证明这些条件成立，"
                  "小样本、异常值或选择性缺失会影响结论。按可用观测计算，未插补。", ""])
    for idx, pair in enumerate(audit["results"]):
        left, right = map(label, pair["levels"])
        lo, hi = pair["ci"]
        direction = "较高" if pair["effect"] > 0 else "较低"
        decision = (f"有证据支持前组均值{direction}。" if pair["significant"]
                    else "均值差异证据不足，不能据此判定等效。")
        reported = prob(pair["p_adjusted"])
        if pair["precision_warning"]:
            ub=pair["p_bounds"][1]
            reported = (f"至多约 {ub:.6g}（并集上界，极小尾概率不精读）" if ub else "低于数值分辨率")
        lines.append(f"- {left} 减 {right} 的均值差为 {pair['effect']:.6g} {unit}，"
                     f"区间 [{lo:.6g}, {hi:.6g}] {unit}，q = {pair['q']:.6g}，"
                     f"df = {pair['df']:.6g}，Welch 原始 p = {prob(pair['p'])}，"
                     f"全族校正 p 为 {reported}。{decision}"
                     f"源行见 extension.json#/results/{idx}/rows。")
    lines.extend(["", "仅以未舍入的全族校正 p 与 α 比较。区间描述总体均值差的不确定性，"
                  "不提供个体范围，也不能单独判定实际重要性或因果关系。"])
    return "\n".join(lines)


def run(cfg, out, report):
    audit = dict(method="games_howell", status="blocked", results=[])
    try:
        samples = collect(cfg, out, cfg.get("extension"), audit)
        from scipy import stats
        require(hasattr(stats, "studentized_range"), "缺少 SciPy 的 studentized_range 分布")
        for group, x in zip(audit["groups"], samples):
            group["shapiro"] = (diagnostic(lambda: stats.shapiro(x), "W") if 3 <= len(x) <= 5000
                                else dict(status="not_estimable", reason="样本数不在 3 至 5000 内"))
        audit["brown_forsythe"] = diagnostic(lambda: stats.levene(*samples, center="median"), "F")
        audit["results"] = [contrast(a, b, audit, stats) for a, b in combinations(audit["groups"], 2)]
        audit.update(status="ok", summary=render(audit))
    except (ValueError, ArithmeticError, ImportError, OSError, RuntimeError) as exc:
        audit.update(reason=str(exc), summary=f"Games–Howell 全族比较暂停。{label(exc)}。请复核后重跑。")
    return audit
