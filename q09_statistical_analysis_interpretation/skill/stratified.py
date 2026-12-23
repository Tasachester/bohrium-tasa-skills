"""Pairwise Pearson associations, pooled and within predeclared strata."""
import csv
import itertools
import math
import warnings


def require(condition, message):
    if not condition:
        raise ValueError(message)


def named(value):
    return isinstance(value, str) and value.strip() != ""


def parse(cfg, rows):
    plan = cfg["extension"]
    fields = plan.get("fields")
    group, subject = plan.get("group"), plan.get("subject")
    require(named(plan.get("design")), "需说明独立抽样单位及设计依据。")
    require(isinstance(fields, list) and len(fields) >= 2 and all(map(named, fields)),
            "fields 需列出至少两个连续变量。")
    columns = fields + [k for k in (group, subject) if k is not None]
    require(rows and all(named(k) and k in rows[0] and k != "_row" for k in columns)
            and len(set(columns)) == len(columns), "字段缺失、重名或混入标识列。")
    require(plan.get("method", "pearson") == "pearson" and
            plan.get("alternative", "two-sided") == "two-sided" and
            plan.get("adjust", "holm") == "holm" and plan.get("missing", "pairwise") == "pairwise",
            "此矩阵仅支持逐对完整记录、双侧 Pearson 和 Holm 族校正。")
    units = {}
    for k in fields:
        rule = cfg.get("rules", {}).get(k, {})
        require(rule.get("type", "number") == "number", f"{k} 未声明为连续数值。")
        target = rule.get("target_unit")
        unit = plan.get("units", {}).get(k, target)
        require(named(unit) and unit.strip().lower() not in
                {"?", "unknown", "tbd", "未知", "待确认", "未说明"} and
                (target is None or unit == target), f"{k} 单位未知或不符，请核实字典。")
        units[k] = unit
    if subject:
        ids = [r[subject] for r in rows]
        require(all(map(named, ids)) and len(set(ids)) == len(ids),
                "独立对象键缺失或重复，请核实配对、重复测量与聚类结构。")
    require(not cfg.get("melt"), "展长后可能存在对象内依赖，请恢复一行一对象再分析。")
    omitted, levels = [], []
    if group:
        omitted = [r["_row"] for r in rows if not named(r[group])]
        rows = [r for r in rows if named(r[group])]
        actual = {r[group] for r in rows}
        levels = plan.get("levels", sorted(actual))
        require(isinstance(levels, list) and all(map(named, levels)) and
                len(levels) == len(set(levels)) >= 2 and actual and actual <= set(levels),
                "请声明至少两个不同层，核对实际层标签及缺失值。")
    else:
        require("levels" not in plan, "填写 levels 时应指定 group。")
    for r in rows:
        for k in fields:
            if r[k] != "":
                try:
                    r[k] = float(r[k])
                    if not math.isfinite(r[k]):
                        raise ValueError()
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(f"请核对 cohort.csv 中 _row={r['_row']} 的 {k} 非有限数值。")
    return fields, units, rows, omitted, levels


def pair(stats, rows, label, x, y, alpha, max_missing):
    used = [row for row in rows if row[x] != "" and row[y] != ""]
    n = len(used)
    item = dict(x=x, y=y, stratum=label, n=n, eligible=len(rows), missing=len(rows)-n,
                rows=[row["_row"] for row in used],
                missing_rows=[row["_row"] for row in rows if row[x] == "" or row[y] == ""],
                status="not_estimable", r=None, p=None, p_adjusted=None, ci=None, df=None)
    if n < 4:
        return dict(item, reason="完整数值对不足 4，无法构造 Fisher 区间")
    if item["missing"] / len(rows) > max_missing:
        return dict(item, reason="逐对缺失率超过预设上限")
    a, b = [[row[k] for row in used] for k in (x, y)]
    if min(a) == max(a) or min(b) == max(b):
        return dict(item, reason="至少一列为常数")
    with warnings.catch_warnings(record=True) as issues:
        warnings.simplefilter("always")
        r, p = map(float, stats.pearsonr(a, b))
        if issues or not (math.isfinite(r) and math.isfinite(p)):
            return dict(item, reason="近常数列或数值不稳定，请核对精度及量纲")
    if 1 - abs(r) <= 8 * math.ulp(1.0):
        return dict(item, reason="完全或近完全线性相关，核查派生字段和精度", descriptive_r=r)
    z = math.atanh(r)
    half_width = float(stats.norm.isf(alpha/2)) / math.sqrt(n-3)
    ci = [math.tanh(z-half_width), math.tanh(z+half_width)]
    diagnostics = {}
    for k, values in [(x, a), (y, b)]:
        if n > 5000:
            diagnostics[k] = dict(status="n > 5000，跳过 Shapiro-Wilk")
            continue
        with warnings.catch_warnings(record=True) as issues:
            warnings.simplefilter("always")
            W, prob = map(float, stats.shapiro(values))
            diagnostics[k] = (dict(status="无法稳定估计") if issues or
                              not all(map(math.isfinite, (W, prob))) else dict(W=W, p=prob))
    return dict(item, status="estimated", r=r, p=p, df=n-2, ci=ci, shapiro=diagnostics)


def holm(items, alpha):
    # Failed comparisons retain their places at the end of the planned family.
    valid = sorted((v for v in items if v["p"] is not None), key=lambda v: v["p"])
    upper = 0.0
    for i, v in enumerate(valid):
        upper = min(1., max(upper, v["p"] * (len(items)-i)))
        v.update(p_adjusted=upper, reject=upper < alpha)


def compare(items, levels):
    pooled = {(v["x"], v["y"]): v for v in items if v["stratum"] is None}
    opposite = {k: [] for k in pooled}
    for v in items:
        key = v["x"], v["y"]
        base = pooled[key]["r"]
        if (v["stratum"] is not None and v["r"] is not None and base is not None
                and abs(base) > 1e-12 and abs(v["r"]) > 1e-12 and v["r"] * base < 0):
            opposite[key].append(v["stratum"])
    return [dict(x=x, y=y, strata=values, all_strata=len(values) == len(levels))
            for (x, y), values in opposite.items() if values]


def render(result):
    def safe(label):
        import html
        return html.escape(str(label)).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")

    lines = [
        f"双侧 Pearson 相关，共 {result['family_size']} 个计划比较，"
        f"Holm 族校正，α={result['alpha']:.6g}。按变量对排除缺失，"
        f"另有 {len(result['missing_group_rows'])} 行因分层缺失从合并及分层中同时排除。",
        "各列单位为 " + "、".join(f"{safe(k)} ({safe(u)})" for k, u in result["units"].items())
        + "。相关系数无量纲。",
        "",
        f"|范围|变量对|有效 n|缺失|r|逐项 {100*result['interval_level']:.6g}% Fisher 区间|原始 p|Holm p|判断|",
        "|---|---|---:|---:|---:|---|---:|---:|---|"
    ]
    for item in result["results"]:
        label = "合并" if item["stratum"] is None else safe(result["group"])+"="+safe(item["stratum"])
        prefix = f"|{label}|{safe(item['x'])} × {safe(item['y'])}|{item['n']}|{item['missing']}|"
        if item["r"] is None:
            lines.append(prefix + f"—|—|—|—|{item['reason']}|")
        else:
            lo, hi = item["ci"]
            decision = "拒绝零相关" if item["reject"] else "证据不足"
            lines.append(prefix + f"{item['r']:.6g}|[{lo:.6g}, {hi:.6g}]|"
                         f"{item['p']:.6g}|{item['p_adjusted']:.6g}|{decision}|")
    lines.append("")
    for flag in result["reversals"]:
        labels = "、".join(map(safe, flag["strata"]))
        lines.append(f"{safe(flag['x'])} 与 {safe(flag['y'])} 出现方向反转。"
                     f"在 {labels} 层内，相关方向与合并结果相反。"
                     "组间差异可能混杂合并关联，请检查分层散点图。这一提示未检验层间差异。")
    departures = [str(i) for i, value in enumerate(result["results"]) if
                  any(test.get("p", 1.) < result["alpha"] for test in value.get("shapiro", {}).values())]
    if departures:
        lines.append("以下 results 索引的至少一列存在偏离正态的迹象，须谨慎解读其区间与检验。"
                     + "、".join(departures) + "（从 0 起算，诊断 p 未校正）。")
    if not result["subject"]:
        lines.append("未提供独立对象键，需从抽样记录核实重复、聚类与独立性。")
    lines.append("请核查线性、极端点、缺失机制和二元正态前提，尤其注意不同层混合的分布。"
                 "逐对 Shapiro-Wilk 仅检查边际分布，小样本下区间精度有限。"
                 "逐项区间未经族校正。证据不足仍可能存在关联，相关性不能确证因果或实际重要性。"
                 "各项来源行和诊断见 extension.json 的 results。")
    return "\n".join(lines)


def run(cfg, out, report):
    try:
        from scipy import stats
        plan = cfg["extension"]
        alpha = cfg.get("alpha", .05)
        max_missing = plan.get("max_missing", 1)
        require(type(alpha) in (int, float) and 0 < alpha < 1 and alpha/2 > 0 and
                type(max_missing) in (int, float) and 0 <= max_missing <= 1,
                "请核对顶层 alpha 与逐对缺失率上限 max_missing。")
        with (out/"cohort.csv").open(encoding="utf-8-sig", newline="") as f:
            original = list(csv.DictReader(f))
        fields, units, rows, omitted, levels = parse(cfg, original)
        group = plan.get("group")
        items, matrices = [], []
        for label in [None] + levels:
            subset = rows if label is None else [r for r in rows if r[group] == label]
            matrix = [[None] * len(fields) for _ in fields]
            for i, j in itertools.combinations(range(len(fields)), 2):
                v = pair(stats, subset, label, fields[i], fields[j], alpha, max_missing)
                matrix[i][j] = matrix[j][i] = v["r"]
                items.append(v)
            for i, name in enumerate(fields):
                values = {r[name] for r in subset if r[name] != ""}
                if len(values) > 1:
                    matrix[i][i] = 1.
            matrices.append(dict(stratum=label, r=matrix))
        holm(items, alpha)
        result = dict(status="ok" if all(v["r"] is not None for v in items) else "partial",
                      method="pearson", alternative="two-sided", adjustment="holm",
                      alpha=alpha, interval_level=1-alpha, interval_scope="pointwise",
                      design=plan["design"], group=group, levels=levels, fields=fields, units=units,
                      subject=plan.get("subject"), missing_group_rows=omitted, input_n=len(original),
                      family_size=len(items), results=items, matrices=matrices,
                      reversals=compare(items, levels))
        result["summary"] = render(result)
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, ImportError) as exc:
        return dict(status="blocked", results=[], reason=str(exc),
                    summary=f"无法运行相关矩阵，请核对配方、cohort.csv 和 SciPy 依赖。{exc}")
