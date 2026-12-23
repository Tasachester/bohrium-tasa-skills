"""Audit the academic storyline, role coverage, evidence support and transitions.

The audit is conservative: it reports review leads and never rewrites scientific
claims. Set plan.strict_narrative=true only when its critical findings should
block production for the current case.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


ROLE_PATTERNS = {
    "question": r"question|background|problem|motivation|intro|ask|问题|背景|动机|目标",
    "methods": r"method|design|sample|procedure|data|方法|设计|样本|流程|数据",
    "evidence": r"figure|fig|table|chart|结果|图表|证据",
    "results": r"result|finding|outcome|结果|发现|主要结果",
    "limits": r"limit|limitation|caveat|uncertain|risk|局限|限制|不足|不确定",
    "next": r"next|future|recommend|follow|下一步|后续|建议|展望",
    "conclusion": r"conclusion|summary|takeaway|结论|总结|要点",
}
GENERIC_TITLE = re.compile(
    r"^\s*(background|question|aim|methods?|data|results?|findings?|discussion|"
    r"conclusions?|limitations?|next steps?|takeaways?|summary|overview|"
    r"背景|问题|方法|数据|结果|讨论|结论|局限|不足|下一步|总结|概述)\s*[：:·\-—]?\s*$",
    re.I,
)
LIMIT_WORD = re.compile(
    r"limit|uncertain|cannot|only|single|not measured|未测|未评估|仅|单批|局限|不足|无法|不能|不确定|限制",
    re.I,
)
STOP = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has",
    "into", "under", "using", "shown", "show", "shows", "more", "less", "than", "not", "but",
    "页面", "结果", "方法", "研究", "数据", "图表", "可以", "以及", "我们", "显示", "表明", "通过",
}


def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " ".join(str(x) for x in value if isinstance(x, str))
    return ""


def _role(row):
    declared = _text(row.get("role")).strip()
    if declared:
        return declared.casefold()
    text = _text(row.get("title")) + " " + _text(row.get("claim"))
    for role, pattern in ROLE_PATTERNS.items():
        if re.search(pattern, text, re.I):
            return role
    return "other"


def _matches(role, family):
    return re.search(ROLE_PATTERNS[family], str(role), re.I) is not None


def _tokens(text):
    text = str(text).casefold()
    latin = re.findall(r"[a-z][a-z0-9_-]{2,}", text)
    cjk_runs = re.findall(r"[\u3400-\u9fff]+", text)
    cjk = []
    for run in cjk_runs:
        cjk.extend(run[i:i + 2] for i in range(max(0, len(run) - 1)))
        if len(run) == 1:
            cjk.append(run)
    return {x for x in latin + cjk if x not in STOP and not x.isdigit()}


def _estimate_seconds(notes):
    text = notes.split("\n\nQ&A")[0]
    parts = re.findall(r"[\u3400-\u9fff]|[A-Za-z0-9]+(?:[.+-][A-Za-z0-9]+)*", text)
    return round(sum(.25 if "\u3400" <= x[0] <= "\u9fff" else .48 for x in parts), 1)


def _directions(text):
    """Find simple signed pairwise directions; negation and hedging stay review-only."""
    out = []
    for m in re.finditer(
            r"(?<![A-Za-z])([A-Za-z][\w-]{1,30})\s+(?:is|was|were)\s+"
            r"(higher|lower|greater|smaller|more|less)\s+than\s+([A-Za-z][\w-]{1,30})",
            text, re.I):
        sign = 1 if m.group(2).casefold() in ("higher", "greater", "more") else -1
        out.append((tuple(sorted((m.group(1).casefold(), m.group(3).casefold()))), sign if m.group(1).casefold()<=m.group(3).casefold() else -sign, m.group(0)))
    for m in re.finditer(r"([\u3400-\u9fffA-Za-z0-9_-]{1,16})比([\u3400-\u9fffA-Za-z0-9_-]{1,16}?)"
                         r"(高|低|大|小|长|短|强|弱|多|少)", text):
        sign = 1 if m.group(3) in "高大长强多" else -1
        out.append((tuple(sorted((m.group(1), m.group(2)))), sign if m.group(1)<=m.group(2) else -sign, m.group(0)))
    for m in re.finditer(r"([\u3400-\u9fffA-Za-z0-9_-]{1,16}?)(高于|低于)([\u3400-\u9fffA-Za-z0-9_-]{1,16})", text):
        sign = 1 if m.group(2) == "高于" else -1
        out.append((tuple(sorted((m.group(1), m.group(3)))), sign if m.group(1)<=m.group(3) else -sign, m.group(0)))
    return out


def audit_plan(plan, root=None, case=None):
    root = Path(root).resolve() if root else None
    case = case or {}
    if not isinstance(plan, dict) or not isinstance(plan.get("slides"), list):
        return dict(schema="academic-narrative-audit/v1", status="not_applicable", issues=[], warnings=[],
                    findings=[], coverage={}, pages=[], strengths=[],
                    limits="No rebuilt slide plan was present (for example a scoped edit plan).")

    rows = plan["slides"]
    findings = []
    strengths = []
    pages = []
    coverage = defaultdict(list)

    def finding(severity, code, page, message):
        findings.append(dict(severity=severity, code=code, page=page, message=message))

    titles = defaultdict(list)
    quote_pages = defaultdict(list)
    directions = defaultdict(list)
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            finding("critical", "invalid-page", i, "slide entry is not an object")
            continue
        title = _text(row.get("title")).strip()
        claim = _text(row.get("claim")).strip()
        body = _text(row.get("body")).strip()
        notes = _text(row.get("notes")).strip()
        role = _role(row)
        visible = " ".join([_text(row.get("role")), title, claim, body, _text(row.get("caption"))]).strip()
        for family in ROLE_PATTERNS:
            if _matches(role, family) or re.search(ROLE_PATTERNS[family], visible, re.I):
                coverage[family].append(i)
        if not title:
            finding("critical", "missing-title", i, "missing page claim/title")
        elif GENERIC_TITLE.match(title):
            finding("warning", "generic-title", i, f"title is a generic section label: {title!r}; state the page's claim")
        letters = len(re.findall(r"[\u3400-\u9fff]|[A-Za-z]", title))
        if letters > 96:
            finding("warning", "long-title", i, f"title has about {letters} visible letters; check wrapping and length")
        if title:
            titles[re.sub(r"\s+", "", title).casefold()].append(i)
        body_items = row.get("body") if isinstance(row.get("body"), list) else ([body] if body else [])
        if len(body_items) > 6:
            finding("warning", "dense-body", i, f"{len(body_items)} body items may overload one slide")
        if len(body + claim) > 650:
            finding("warning", "dense-text", i, "visible claim/body copy is very dense; move detail to speaker notes")
        if not notes or len(re.findall(r"[\w\u3400-\u9fff]", notes)) < 8:
            finding("warning", "thin-notes", i, "speaker notes are missing or too thin to explain the evidence")
        estimated = _estimate_seconds(notes)
        allotted = row.get("seconds")
        if type(allotted) not in (int, float) or allotted <= 0:
            finding("warning", "missing-time", i, "assign positive speaking seconds")
        elif estimated > allotted * 1.25 + 2:
            finding("warning", "time-overrun", i, f"notes need about {estimated:.1f}s vs {allotted}s allotted")
        previous = rows[i-2] if i > 1 and isinstance(rows[i-2], dict) else {}
        previous_bridge = (_text(previous.get("transition")).strip() or
                           re.search(r"接下来|下一页|回到|最后|then|next|finally", _text(previous.get("notes")), re.I))
        if i > 1 and not previous_bridge:
            finding("info", "bridge-unclear", i, "no explicit spoken bridge from the preceding page")

        refs = row.get("evidence") if isinstance(row.get("evidence"), list) else []
        if not refs:
            finding("critical" if plan.get("strict_narrative") else "warning", "missing-evidence", i,
                    "no page-level source evidence")
        missing_supports = []
        evidence_text_parts = []
        for j, ref in enumerate(refs, 1):
            if not isinstance(ref, dict):
                missing_supports.append(j)
                continue
            if not _text(ref.get("supports")).strip():
                missing_supports.append(j)
            q = _text(ref.get("quote"))
            if q:
                evidence_text_parts.append(q)
                quote_pages[" ".join(q.split()).casefold()].append(i)
            evidence_text_parts.append(_text(ref.get("visual")))
        if missing_supports:
            finding("warning", "missing-supports", i,
                    f"evidence item(s) {missing_supports} do not state what claim they support")
        claim_tokens = _tokens(" ".join([title, claim, body]))
        evidence_tokens = _tokens(" ".join(evidence_text_parts))
        overlap = claim_tokens & evidence_tokens
        ratio = len(overlap) / max(1, len(claim_tokens))
        numbers = set(re.findall(r"\d+(?:\.\d+)?", title + " " + claim + " " + body))
        evidence_numbers = set(re.findall(r"\d+(?:\.\d+)?", " ".join(evidence_text_parts)))
        unlocated_numbers = numbers - evidence_numbers
        if claim_tokens and ratio < .08 and not (numbers & evidence_numbers):
            claim_cjk = bool(re.search(r"[\u3400-\u9fff]", title + claim + body))
            evidence_cjk = bool(re.search(r"[\u3400-\u9fff]", " ".join(evidence_text_parts)))
            if claim_cjk != evidence_cjk:
                finding("info", "cross-language-paraphrase", i,
                        "claim and cited text use different scripts; lexical overlap is not informative, review translation accuracy")
            else:
                finding("warning", "weak-lexical-support", i,
                        "claim shares few content terms with cited text; verify this is a valid paraphrase")
        if unlocated_numbers:
            finding("info", "numbers-not-in-cited-quotes", i,
                    f"numbers {sorted(unlocated_numbers)} are absent from cited quote text; check derivation/owner or add quantity_review")
        if i == len(rows) and not (LIMIT_WORD.search(visible) or any(_matches(role, r) for r in ("limits", "next", "conclusion"))):
            finding("warning", "unqualified-ending", i, "final page does not state a limitation, boundary or next step")
        for pair, sign, raw in _directions(title + "。" + claim + "。" + body):
            directions[(i, pair, sign)].append(raw)

        pages.append(dict(
            page=i, role=role, title=title, claim_present=bool(claim or title),
            evidence_count=len(refs), missing_supports=missing_supports,
            claim_evidence_token_overlap=round(ratio, 3),
            numbers_not_in_cited_quotes=sorted(unlocated_numbers),
            estimated_seconds=estimated, allotted_seconds=allotted,
        ))

    for title, where in titles.items():
        if len(where) > 1:
            finding("warning", "duplicate-title", where[1],
                    f"identical/near-identical title repeats on pages {where}")
    for quote, where in quote_pages.items():
        unique_pages = sorted(set(where))
        if len(unique_pages) > 3:
            finding("info", "evidence-reused", unique_pages[0],
                    f"the same quote is cited on {len(unique_pages)} pages ({unique_pages}); confirm each support is specific")

    by_pair = defaultdict(list)
    for (page, pair, sign), raws in directions.items():
        by_pair[pair].append((page, sign, raws))
    for pair, records in by_pair.items():
        signs = {sign for _, sign, _ in records}
        if len(signs) > 1:
            detail = "; ".join(f"p{p}: {'高/大' if s > 0 else '低/小'} {r[0]}" for p, s, r in records)
            finding("warning", "direction-conflict", records[-1][0],
                    f"possible conflicting direction for {pair}: {detail}")

    required_families = []
    for raw in case.get("roles", []) if isinstance(case, dict) else []:
        for family in ("question", "methods", "results", "evidence", "limits", "next", "conclusion"):
            if _matches(str(raw), family) and family not in required_families:
                required_families.append(family)
                break
    if not required_families:
        required_families = ["question", "methods", "results", "limits"]
    coverage_report = {}
    for family in required_families:
        present = sorted(set(coverage.get(family, [])))
        coverage_report[family] = present
        if not present:
            finding("critical" if plan.get("strict_narrative") else "warning", "role-missing", None,
                    f"no page appears to cover required role '{family}'")

    def first(family):
        vals = coverage.get(family, [])
        return min(vals) if vals else None
    q, m, r, lim = first("question"), first("methods"), first("results") or first("evidence"), first("limits")
    if q is not None and m is not None and q > m:
        finding("info", "arc-question-late", q, "research question appears after methods; check whether the audience gets the problem first")
    if m is not None and r is not None and m > r:
        finding("info", "arc-methods-late", m, "methods appear after results; explain the setup earlier or justify the order")
    if lim is not None and r is not None and lim < r:
        finding("info", "arc-limits-early", lim, "limitations appear before main results; confirm the intended narrative")

    critical = [x for x in findings if x["severity"] == "critical"]
    warnings = [x for x in findings if x["severity"] == "warning"]
    if not warnings and not critical:
        strengths.append("required narrative roles are covered and no structural narrative risk was detected")
    if pages and all(p["evidence_count"] for p in pages) and not any(p["missing_supports"] for p in pages):
        strengths.append("every page has cited evidence with an explicit supports statement")
    if pages and all(not p["numbers_not_in_cited_quotes"] for p in pages):
        strengths.append("visible numbers appear in cited quote text (semantic ownership still needs review)")

    issues = [f"{('p'+str(x['page'])+' ') if x['page'] else ''}{x['message']}" for x in critical]
    warn = [f"{('p'+str(x['page'])+' ') if x['page'] else ''}{x['message']}" for x in findings
            if x["severity"] in ("warning", "info")]
    return dict(
        schema="academic-narrative-audit/v1",
        status="blocked" if critical else "review" if warnings else "clear",
        issues=issues,
        warnings=warn,
        findings=findings,
        coverage=coverage_report,
        pages=pages,
        strengths=strengths,
        limits=(
            "Lexical/role checks are review leads, not semantic grading. Read the original sources, "
            "confirm every claim, comparison, denominator, uncertainty and figure owner by hand."
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/input"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    case_path = args.root / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.is_file() else {}
    report = audit_plan(plan, args.root, case)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(status=report["status"], findings=report["findings"], coverage=report["coverage"]),
                     ensure_ascii=False, indent=2))
    return 1 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
