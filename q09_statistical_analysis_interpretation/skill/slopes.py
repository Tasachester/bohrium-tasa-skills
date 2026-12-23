"""Same-cohort crude and adjusted slopes with HC3 uncertainty and case deletion."""
import csv
import json
import math
from pathlib import Path

import numpy as np

from handoff import need
from inference import adjust, sw
from model import adjusted
from recheck import calculated


def _unit(key, value, rules):
    need(isinstance(value, str) and value.strip().casefold() not in {
        "", "unknown", "n/a", "none", "?", "na", "tbd", "未知", "待确认", "不明"
    }, f"{key} 缺少可核对的单位")
    target = rules.get(key, {}).get("target_unit")
    need(not target or target == value, f"{key} 与数据字典的目标单位不一致")
    return value


def _select(cfg, out, audit):
    c = cfg["extension"]
    need(isinstance(c, dict), "extension 须为对象")
    allowed = {"y", "x", "unit", "x_unit", "design", "subject", "covariates",
               "max_missing", "covariate_units", "rationale", "independent"}
    need(not set(c) - allowed, "不支持的选项 " + ", ".join(sorted(set(c) - allowed)))
    need(isinstance(c.get("design"), str) and c["design"].strip(), "请记录独立观测的依据")
    need(c.get("independent", True) is True and not cfg.get("melt"),
         "请按独立单位分析，重复、配对或聚类数据须另选模型")
    y, x, z = c["y"], c["x"], c["covariates"]
    need(isinstance(z, list) and z, "至少指定一个数值协变量")
    fields = [y, x] + z
    need(all(isinstance(k, str) and k.strip() and k not in {"_row", "(intercept)"} for k in fields)
         and len(set(fields)) == len(fields), "模型字段不得为空、重复或使用保留名")
    rules = cfg.get("rules", {})
    need(all(rules.get(k, {}).get("type", "number") == "number" for k in fields),
         "模型只接受按字典确认的数值字段")
    units = {y: _unit(y, c["unit"], rules), x: _unit(x, c["x_unit"], rules)}
    extra_units = c.get("covariate_units", {})
    need(isinstance(extra_units, dict) and set(extra_units) <= set(z), "协变量单位键无效")
    for key in z:
        unit = extra_units.get(key, rules.get(key, {}).get("target_unit"))
        units[key] = _unit(key, unit, rules) if unit is not None else None
    alpha = cfg.get("alpha", 0.05)
    ceiling = c.get("max_missing", 1)
    need(type(alpha) in {int, float} and 0 < alpha < 1, "alpha 须在 0 和 1 之间")
    need(type(ceiling) in {int, float} and 0 <= ceiling <= 1, "max_missing 须在 0 到 1 内")
    audit.update(x=x, y=y, covariates=z, design=c["design"], subject=c.get("subject"),
                 units=units, unit=units[y] + "/" + units[x], alpha=alpha)
    with (Path(out) / "cohort.csv").open(encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    need(table and set(fields + ["_row"]) <= set(table[0]), "分析表为空或缺少模型字段")
    missing = {key: [r["_row"] for r in table if r[key] == ""] for key in fields}
    skip = {row for ids in missing.values() for row in ids}
    valid = [r for r in table if r["_row"] not in skip]
    audit.update(total=len(table), n=len(valid), missing=len(skip), missing_by_field=missing,
                 rows=[r["_row"] for r in valid], missing_fraction=len(skip)/len(table),
                 excluded_rows=[r["_row"] for r in table if r["_row"] in skip],
                 n_available_xy=sum(r[x] != "" and r[y] != "" for r in table))
    need(len({r["_row"] for r in table}) == len(table), "分析表存在重复源行标识")
    if "subject" in c:
        key = c["subject"]
        need(key in table[0] and key not in fields + ["_row"], "独立个体键缺失或与字段冲突")
        ids = [r[key].strip() for r in table]
        need(all(ids) and len(ids) == len(set(ids)), "独立个体键为空或重复，须核对依赖结构")
    need(audit["missing_fraction"] <= ceiling, "共同缺失比例超过预设上限")
    need(len(valid) >= len(z) + 4, "完整行不足，调整模型残差自由度须至少为 2")
    for r in table:
        for k in fields:
            if r[k] != "":
                try:
                    finite = math.isfinite(float(r[k]))
                except (ValueError, TypeError):
                    finite = False
                need(finite, f"源行 {r['_row']} 的 {k} 无法解析为有限数字，请回查清洗规则")
    return valid


def _fit(audit, rows, name, covariates):
    x, y, alpha = audit["x"], audit["y"], audit["alpha"]
    spec = dict(x=x, y=y, covariates=covariates, covariance="HC3")
    fit = adjusted(rows, spec, alpha, sw)
    fit.update(model=name, method="ols", outcome=y, alpha=alpha, unit=audit["unit"],
               interval_level=1-alpha, interval_scope="pointwise", excluded=audit["missing"])
    calculated(fit, spec, rows)  # QR cross-check of SVD results, using the shared cohort.
    terms = [x] + covariates
    data = np.array([[float(r[k]) for k in terms] for r in rows])
    centered = data - data.mean(axis=0)
    scale = np.linalg.norm(centered, axis=0)
    need(np.all(scale > 0), "常量预测变量")
    # Normalized columns make the VIF and condition number invariant to units.
    normalized = centered / scale
    q, r = np.linalg.qr(normalized, mode="reduced")
    inv_r = np.linalg.solve(r, np.eye(len(terms)))
    fit["vif"] = dict(zip(terms, np.maximum(1., np.sum(inv_r**2, axis=1)).tolist()))
    fit["scaled_condition_number"] = float(np.linalg.cond(normalized))
    n = len(rows)
    response = np.array([float(row[y]) for row in rows])
    residual = response - response.mean() - q @ (q.T @ (response-response.mean()))
    leverage = 1/n + (q*q).sum(axis=1)
    need(np.all(1-leverage > 1e-10), "存在单位杠杆值，不能删一复核")
    change = -(q @ inv_r[0]) * residual / ((1-leverage) * scale[0])
    need(math.isclose(np.linalg.norm(change), fit["se"], rel_tol=2e-7, abs_tol=1e-12),
         "删一斜率变化与 HC3 标准误复核不一致")
    slopes = fit["effect"] + change
    peak = int(np.argmax(np.abs(change)))
    fit["deletion"] = dict(
        max_change_row=rows[peak]["_row"], change=float(change[peak]),
        min_slope=float(slopes.min()), max_slope=float(slopes.max()),
        sign_change_rows=[row["_row"] for row, slope in zip(rows, slopes)
                          if slope * fit["effect"] < 0],
    )
    return fit


def _comparison(audit, rows):
    crude = _fit(audit, rows, "crude", [])
    full = _fit(audit, rows, "adjusted", audit["covariates"])
    fits = [crude, full]
    for fit, p in zip(fits, adjust([f["p"] for f in fits], "holm")):
        fit.update(p_adjusted=float(p), adjust="holm", family_size=2)
    delta = full["effect"] - crude["effect"]
    x = np.array([float(row[audit["x"]]) for row in rows])
    xc = x - x.mean()
    decomposition = []
    for key in audit["covariates"]:
        z = np.array([float(row[key]) for row in rows])
        zx = float(xc @ (z-z.mean()) / (xc @ xc))
        b = full["coefficients"][key]
        decomposition.append(dict(field=key, slope_on_x=zx, adjusted_coefficient=b,
                                  contribution_to_delta=-zx*b))
    check = math.fsum(t["contribution_to_delta"] for t in decomposition)
    need(math.isclose(delta, check, rel_tol=2e-7, abs_tol=1e-11),
         "斜率改变量与协变量分解不一致，请核对数值稳定性")
    flip = bool(crude["effect"] * full["effect"] < 0)
    return dict(status="ok", results=fits, sign_flip=flip, delta=delta,
                decomposition=decomposition, decomposition_sum=check)


def _summary(a):
    crude, full = a["results"]
    lines = [
        f"两模型均用 {a['n']}/{a['total']} 行，因缺失排除 {a['missing']} 行。"
        f"仅要求 {a['x']} 和 {a['y']} 有值时可用 {a['n_available_xy']} 行。",
        f"斜率表示 {a['x']} 每增加 1 {a['units'][a['x']]}，{a['y']} 条件均值的线性变化。"
        f"调整模型固定 {', '.join(a['covariates'])}。"
    ]
    for title, fit in (("粗斜率", crude), ("调整斜率", full)):
        lo, hi = fit["ci"]
        p = fit["p_adjusted"]
        ptxt = f"= {p:.5g}" if p > 0 else "低于数值精度"
        evidence = "有反对零斜率的证据" if p < a["alpha"] else "反对零斜率的证据不足"
        deletion = fit["deletion"]
        lines.append(f"{title} {fit['effect']:.6g} {a['unit']}，"
                     f"{100*fit['interval_level']:.6g}% 逐项 HC3 近似区间 [{lo:.6g}, {hi:.6g}]，"
                     f"t({fit['df']}) = {fit['statistic']:.5g}，两项检验经 Holm 校正后 p {ptxt}，{evidence}。"
                     f"影响诊断标记了 {len(fit['influence'])} 行，逐一删行后有 "
                     f"{len(deletion['sign_change_rows'])} 次斜率变号。")
    direction = "两项点估计方向相反" if a["sign_flip"] else "两项点估计未出现反向"
    lines.append(f"调整斜率减去粗斜率为 {a['delta']:.6g} {a['unit']}，{direction}。"
                 f"{a['x']} 的调整模型 VIF 为 {full['vif'][a['x']]:.5g}。"
                 "差值与分解仅描述模型变化，无法据此判定混杂、因果、实际意义或两斜率存在显著差异。"
                 "区间按各模型分别计算，可能与校正检验的判断不同。")
    lines.append("请复核独立性、线性、残差形态和共线性。HC3 不能消除聚类相关或小样本偏差。")
    if a["missing"]:
        lines.append("结论限于共同完整样本，缺失机制可能引入选择偏倚。")
    if not a["subject"]:
        lines.append("未提供个体键，无法自动核对重复个体。")
    if None in a["units"].values():
        lines.append("部分协变量未记录单位，请先核对字典再单独解读这些系数。")
    return "\n\n".join(lines)


def run(cfg, out, report):
    audit = {}
    try:
        rows = _select(cfg, out, audit)
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            result = dict(audit, **_comparison(audit, rows))
        result["summary"] = _summary(result)
        json.dumps(result, allow_nan=False)
        return result
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, np.linalg.LinAlgError) as exc:
        reason = "请核对字段、单位及样本条件。" + str(exc)
        return dict(audit, status="blocked", reason=reason, results=[],
                    summary="同样本斜率比较暂停。" + reason)
