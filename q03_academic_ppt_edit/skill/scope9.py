"""Check the scope of claims against explicit limitations in page sources."""
import re
import unicodedata
from pathlib import Path


def norm(s):
    return unicodedata.normalize("NFKC", s).casefold().replace("’", "'").strip()


def clauses(text):
    for segment in re.split(r"(?:[。!\n;]|\.(?!\d)|\b(?:but|however)\b|但(?:是)?|然而|不过)", norm(text)):
        # A question is not a claim. Preserve a possible answer after it.
        for part in re.split(r"[,，]", segment.rsplit("?", 1)[-1]):
            if part.strip():
                yield part.strip()


# Each group defines one concept across writing systems, not interchangeable outcomes.
METRICS = {
    "吞吐量": r"\bthroughput\b|吞吐(?:率|量)?",
    "延迟": r"\b(?:latency|delay|response time)\b|延迟|时延|响应时间",
    "能耗": r"\benergy (?:use|consumption|cost)\b|能耗|能量消耗",
    "功耗": r"\bpower (?:draw|consumption|usage)\b|功耗",
    "准确率": r"\baccuracy\b|准确率|准确度",
    "稳定性": r"\bstability\b|稳定性",
    "可靠性": r"\breliability\b|可靠性",
    "效率": r"\befficiency\b|效率",
    "成本": r"\bcosts?\b|成本",
    "寿命": r"\b(?:life ?span|lifetime)\b|寿命",
    "安全性": r"\bsafety\b|安全性",
    "产量": r"\byield\b|产量|产率",
}
POPULATIONS = {
    "设备": r"\b(?:device|machine|instrument)s?\b|设备|机器|仪器",
    "样本": r"\b(?:sample|specimen)s?\b|样本|样品",
    "个体": r"\b(?:participant|subject|patient|person)s?\b|\bpeople\b|参与者|受试者|患者|人群",
    "地点": r"\b(?:site|location|center|centre)s?\b|地点|站点|中心",
    "批次": r"\bbatch(?:es)?\b|批次",
    "数据集": r"\bdata ?sets?\b|数据集",
    "场景": r"\b(?:setting|scenario|condition|environment)s?\b|场景|环境|条件",
    "试验": r"\b(?:trial|experiment|run)s?\b|试验|实验|测试",
}
MEASURE = r"(?:measur|assess|evaluat|examin|test|monitor|record|report|collect|stud|observ)\w*"
UNMEASURED = (
    rf"\b(?:(?:did |was |were |is |are |has |had )?(?:not|never|didn't|wasn't|weren't)(?: been)? {MEASURE}|"
    r"no (?:data|measurements?|evidence|information|results?) (?:on|of|for|about)|unmeasured|unknown)\b|"
    r"(?:未(?:曾|能)?|没有|并未|不)(?:对.{1,12})?(?:实测|测量|测定|检验|测试|测|评估|评测|考察|记录|采集|观察|研究|报告|涉及|比较)|"
    r"未纳入|未涉及|缺少.{0,10}数据|无.{0,10}数据|未知"
)
SINGLE = r"\b(?:one|single|1)[ -](?:[a-z]+[ -]){0,2}|(?:单(?:一)?|(?<![十百千万])一|(?<![\d.])1)\s*(?:个|台|次|套|组|份|场|种|家|名|批)?"
ALL = r"\b(?:all|every|any|each and every)[ -](?:(?:other|possible|future|new|available)[ -])?|所有|全部|任意|每一?(?:个|台|次|份|种|名|批|组)?|各种|任何"
NO_TEST = (
    r"\b(?:no |without |did not (?:perform |run )?|didn't (?:perform |run )?)(?:any )?(?:inferential |statistical |significance |hypothesis )+tests?\w*|"
    r"\b(?:significance|statistical testing|hypothesis testing)\b.{0,30}\b(?:not|never) (?:assessed|evaluated|tested|conducted|performed)|"
    r"\bdescriptive (?:statistics|analysis|results) only\b|\bno inferential (?:analysis|statistics)\b|"
    r"(?:无|没有|不做|未经|未(?:做|作|进行|开展|提供|报告|检验)?|不能|无法).{0,10}(?:显著性(?:检验|测试|分析)|统计检验|假设检验)|"
    r"(?:未|无法|不能)(?:检验|评估|判断|推断).{0,8}显著性|仅作描述性统计"
)
NO_CAUSE = (
    r"\b(?:cannot|can't|does not|did not|do not|unable to|no evidence (?:for|of))\b.{0,32}\b(?:causal\w*|cause and effect)\b|"
    r"\b(?:correlation|association) only\b|\bnot causal\b|\bobservational (?:study|design|data)\b|"
    r"(?:不(?:可|能|足以|代表|等于|支持)|无法|未|没有|禁止|无).{0,12}因果|仅.{0,4}(?:相关|关联)|观察性(?:研究|数据)"
)
CHANGE = (
    r"\b(?:boost|increas|decreas|improv|reduc|lower|rais|cut|drop|enhanc|grow|grew|achiev|doubl|declin|gain|exceed|degrad|worsen|slow|accelerat|shorten|lengthen|extend|outperform)\w*\b|"
    r"\b(?:higher|faster|better|smaller|greater|less|more|superior|rose|fell|dropped|up|down)\b|"
    r"提高|提升|改善|增长|增大|增加|降低|减小|减少|缩短|延长|下降|上升|达到|优于|劣于|更[高低好快慢少多长短]|较[高低好快慢少多长短]|翻倍|[↑↓]"
)
GENERALIZE = (
    CHANGE + r"|\b(?:work|apply|applies|hold|benefit|generaliz|generalise|guarantee|support|validate|effective|consistent|identical|same|true)\w*\b|"
    r"适用|推广|有效|通用|成立|一致|均可|均有|证明|验证|相同|受益"
)
SIGNIFICANT = r"\b(?:statistically )?significant(?:ly)?\b|\bp\s*[<≤]\s*0?\.\d+|显著|有统计学意义"
CAUSE = (
    r"\b(?:causes?|caused|causing|leads? to|led to|results? in|resulted in|due to|drives?|drove|causal (?:effect|link|relationship|impact)|proves? causality)\b|"
    r"导致|引起|造成|引发|因果(?:效应|作用|关系|联系)|归因于|源于"
)
CAUTION = (
    r"\b(?:no|not|never|cannot|without|neither|unlikely|unknown|uncertain|unmeasured|inconclusive|unproven|unverified|unclear|lack|lacks|whether|if|may|might|could|would|should|possibly|possible|hypothes\w*|future work|further work|potential\w*|remains to be|yet to be|aims? to|plan to|test for|to test|to determine|to verify|to investigate)\b|n't\b|"
    r"未|没有|无(?:法|证据|依据|显著|统计|数据)|不(?:能|可|一定|适用|存在|代表|等于|显著|足|确定|明确|支持|应|涉及|清楚|宜|意味着|构成|说明|表明|证明)|"
    r"是否|能否|可能|尚待|仍需|有待|待验证|假设|推测|预计|拟在|计划|后续|下一步|建议|需进一步|并非|有望|禁止|避免|切勿"
)


def restrictions(text):
    """Extract local, explicit limitations with no reference to the claims."""
    for s in clauses(text):
        if re.search(NO_TEST, s):
            yield "significance", "缺少显著性检验", SIGNIFICANT, ""
        if re.search(NO_CAUSE, s):
            yield "causality", "缺少因果证据", CAUSE, ""
        for label, term in POPULATIONS.items():
            if re.search(rf"(?:{SINGLE})(?:{term})", s):
                yield "scope", f"{label}范围超出原研究", GENERALIZE, rf"(?:{ALL})(?:{term})"
        # Keep the object of negation local, e.g. "measured speed and did not test cost".
        for part in re.split(r"\band\b|而|并且|且|仅测|只测", s):
            if not re.search(UNMEASURED, part):
                continue
            # Do not infer "no measurement" from "not measured precisely" or a stated p-value.
            if re.search(r"\b(?:precisely|directly|accurately|reliably|consistently|significance)\b|显著性|精确|直接", part):
                continue
            for label, term in METRICS.items():
                if re.search(term, part):
                    yield "metric", f"{label}缺少实测依据", CHANGE, term


def cite(root, ref, cache):
    filename = ref.get("file", "")
    if not isinstance(filename, str) or filename in ("task.md", "case.json") or filename.startswith("environment/"):
        return []
    if filename not in cache:
        lines = []
        rel = Path(filename)
        if (rel.suffix.lower() in {".txt", ".md"} and not rel.drive and not rel.root
                and ".." not in rel.parts and ":" not in filename and "\x00" not in filename):
            try:
                src = (root / rel).resolve()
                if src.is_relative_to(root) and src.is_file() and src.stat().st_size <= 160000:
                    lines = [(f"{filename} L{i}", s) for i, s in
                             enumerate(src.read_text(encoding="utf-8-sig").splitlines(), 1) if s.strip()]
            except (OSError, UnicodeError, RuntimeError, ValueError):
                pass
        cache[filename] = lines
    if cache[filename]:
        return cache[filename]
    quote = ref.get("quote")
    if isinstance(quote, str) and quote.strip():
        return [(f"引文 {filename} {ref.get('loc', '')}", quote)]
    return []


def fields(row, edits):
    if edits is not None:
        for i, edit in edits:
            if edit.get("op") in ("text", "notes", "cell"):
                yield f"edits[{i}].new", edit.get("new")
            if isinstance(edit.get("figure"), dict):
                yield f"edits[{i}].figure.caption", edit["figure"].get("caption")
        return
    for field in ("title", "claim", "body", "notes", "transition", "qa", "uncertainty"):
        value = row.get(field)
        if isinstance(value, list):
            for i, item in enumerate(value):
                yield f"{field}[{i}]", item
        else:
            yield field, value
    for i, item in enumerate([row.get("figure")] + list(row.get("extra_figures") or [])):
        if isinstance(item, dict):
            yield ("figure" if i == 0 else f"extra_figures[{i - 1}]") + ".caption", item.get("caption")


def audit(root, plan):
    """Read-only check of newly authored claims. Empty findings do not certify a study."""
    root = Path(root).resolve()
    files, index = {}, {}
    result = dict(issues=[], warnings=[], findings=[], checked_fields=0, unverified_pages=[])
    for page, row in enumerate(plan.get("slides", []), 1):
        if not isinstance(row, dict):
            continue
        changes = None
        if "edits" in plan:
            changes = [(i, op) for i, op in enumerate(plan.get("edits") or [])
                       if isinstance(op, dict) and op.get("page") == page]
            if not changes:
                continue
        cited = {}
        for ref in row.get("evidence") or []:
            if not isinstance(ref, dict) or ref.get("owner") == "prior" or ref.get("kind") == "schematic":
                continue
            for loc, source in cite(root, ref, files):
                if (loc, source) not in index:
                    index[loc, source] = list(restrictions(source))
                for rule in index[loc, source]:
                    cited.setdefault(rule, (loc, source))
        if not cited:
            result["unverified_pages"].append(page)
        for field, value in fields(row, changes):
            if not isinstance(value, str) or not value.strip():
                continue
            result["checked_fields"] += 1
            for s in clauses(value):
                if re.search(CAUTION, s) or re.search(r"\b(?:non[- ]?significant|non[- ]?causal)\b|非显著|非因果", s):
                    continue
                for (code, reason, verb, subject), (loc, source) in cited.items():
                    if not re.search(verb, s) or not re.search(subject, s):
                        continue
                    result["findings"].append(dict(page=page, field=field, code=code, claim=s[:200],
                                                   source=loc, excerpt=source[:220], reason=reason))
                    result["issues"].append(f"p{page} {field} [scope/{code}] {reason} ({loc})")
    if result["unverified_pages"]:
        result["warnings"].append("未识别明确限制，请对照原文核对主张范围，页码 " +
                                  ", ".join(map(str, result["unverified_pages"])))
    result["issues"] = list(dict.fromkeys(result["issues"]))
    return result
