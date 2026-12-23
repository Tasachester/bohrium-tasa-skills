"""Build an evidence-located research brief and an outline scaffold before writing a slide plan.

This module never invents findings or edits a deck. It quotes source text verbatim and
marks gaps for the presenting agent to resolve from the original material.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path


TEXT_SOURCE = {".pdf", ".pptx", ".pptm", ".docx", ".txt", ".md", ".rst", ".csv", ".tsv", ".tex", ".html", ".xml"}
NON_SCIENTIFIC = {"case.json", "task.md"}

QUESTION = re.compile(
    r"\?|？|\b(question|aim|objective|purpose|we ask|we investigate|whether)\b|"
    r"研究问题|研究目的|旨在|探讨|是否|如何影响",
    re.I,
)
METHODS = re.compile(
    r"\b(method|methodology|approach|procedure|experiment|sample|dataset|simulation|we used|we measured|"
    r"participants|protocol|model|paired trials?|randomi[sz]ed|sampled|collected|"
    r"were tested|was tested|assigned|measured using|recorded using)\b|"
    r"方法|实验|样本|数据|材料|流程|测量|建模|模拟|计算|采样|采集|采用|分别统计|分别计数|随机分组|配对试验",
    re.I,
)
RESULTS = re.compile(
    r"\b(result|finding|show(?:ed|s)?|increas(?:e|ed)|decreas(?:e|ed)|higher|lower|improved|reduced|"
    r"compared with|respectively|mean|median|significant)\b|结果|表明|显示|提高|降低|增加|减少|高于|低于|显著|均值|中位数|为[正负](?=[值数，。；、\s]|$)",
    re.I,
)
LIMITS = re.compile(
    r"\b(limit(?:ation)?s?|only|single|cannot|not measured|future|further|next step|caveat|uncertain|"
    r"small sample|not assessed|unavailable)\b|局限|不足|仅|单批|无法|未评估|未测|不能|未来|下一步|进一步|限制|不确定",
    re.I,
)
NEXT = re.compile(r"\b(next step|future work|further work|we recommend|follow-up)\b|下一步|后续|建议|未来", re.I)
CAPTION = re.compile(
    r"^\s*(?:fig(?:ure)?s?\.?|table|图|表)\s*[（(]?\s*[sS]?\d+(?:[.\-–]\d+)?[a-z]?"
    r"(?:\s*[.:：、\-–—]\s*|\s+).+",
    re.I,
)
MEASURE = re.compile(
    r"(?<![\w.])([+\-±]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?)\s*"
    r"(%|‰|℃|°C|个百分点|percentage points?|percent\b|小时|分钟|毫秒|秒|"
    r"[A-Za-zµμ][A-Za-zµμ0-9/^·⋅.+-]{0,10})",
    re.I,
)


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _fold(text):
    return " ".join(str(text).split())


def _sentences(text):
    """Split prose conservatively without breaking decimal points or abbreviations."""
    text = str(text)
    spans = []
    start = 0
    # Newlines are hard separators. Within a line, split at sentence punctuation.
    for line_match in re.finditer(r"[^\n]+", text):
        line = line_match.group(0)
        offset = line_match.start()
        parts = re.split(r"(?<=[。！？!?；;])\s*|(?<=[.])\s+(?=[A-Z\u3400-\u9fff])", line)
        cursor = 0
        for part in parts:
            found = line.find(part, cursor)
            if found >= 0:
                cursor = found + len(part)
            piece = part.strip()
            if piece:
                pos = offset + found + (len(part) - len(part.lstrip()))
                spans.append((piece, pos, pos + len(piece)))
    return spans


def _quote_in(block, sentence):
    pos = block.find(sentence)
    if pos < 0:
        return None
    # evidence.audit folds whitespace before matching. Prefer the exact source slice.
    return block[pos:pos + len(sentence)].strip()


def _add(bucket, quote, file, loc, kind, score):
    if not quote:
        return
    folded = _fold(quote)
    key = (file, loc, folded)
    if any((x["file"], x["loc"], _fold(x["quote"])) == key for x in bucket):
        return
    bucket.append(dict(file=file, loc=loc, quote=quote, kind=kind, score=score))


def _dataset(path, rel):
    """Describe a rectangular CSV/TSV with a unique row key and at least one numeric column."""
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    lines = text.splitlines()
    rows, spans = [], []
    start = 1
    for row in reader:
        if row:
            rows.append(row)
            spans.append((start, reader.line_num))
        start = reader.line_num + 1
    def located(a,b):
        lo,hi=spans[a][0],spans[b][1]
        return (f"L{lo}" if lo==hi else f"L{lo}-L{hi}", " ".join(lines[lo-1:hi]))
    if len(rows) < 2:
        return None
    header, body = rows[0], rows[1:]
    if not header or any(not str(name).strip() for name in header) or len(set(header)) != len(header):
        return None
    if any(len(row) != len(header) for row in body):
        return None
    labels = [row[0] for row in body]
    if any(not value.strip() or value.strip() != value for value in labels) or len(set(labels)) != len(labels):
        return None
    numeric = []
    numeric_values = {}
    for col in range(1, len(header)):
        ok = True
        parsed = []
        for row in body:
            token = row[col].strip().replace("−", "-")
            try:
                value = Decimal(token)
            except InvalidOperation:
                ok = False
                break
            if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token) or not value.is_finite():
                ok = False
                break
            parsed.append(value)
        if ok:
            numeric.append(header[col])
            numeric_values[header[col]] = parsed
    if not numeric:
        return None
    independent = None
    first_numeric = numeric[0]
    values = numeric_values[first_numeric]
    monotonic = all(a <= b for a, b in zip(values, values[1:])) or all(a >= b for a, b in zip(values, values[1:]))
    category_values = []
    for row in body:
        try:
            category_values.append(Decimal(row[0].strip().replace("−", "-")))
        except InvalidOperation:
            category_values = []
            break
    category_monotonic = (all(v.is_finite() for v in category_values) and len(category_values) == len(body) and
                          (all(a <= b for a, b in zip(category_values, category_values[1:])) or
                           all(a >= b for a, b in zip(category_values, category_values[1:]))))
    if category_monotonic and re.search(r"time|date|year|hour|day|minute|时间|小时|年份|日期", header[0], re.I):
        independent = header[0]
    elif len(numeric) >= 2 and monotonic and re.search(r"time|date|year|hour|day|minute|时间|小时|年份|日期", first_numeric, re.I):
        independent = first_numeric
    plot_columns = [name for name in numeric if name != independent] or numeric[:1]
    return dict(
        file=rel, delimiter=delimiter, header=header, category=header[0], numeric_columns=numeric,
        independent_column=independent, plot_columns=plot_columns,
        rows=body, data_rows=len(body), header_quote=located(0,0)[1],
        rows_quote=located(1,-1)[1], rows_loc=located(1,-1)[0],
        loc=located(0,0)[0], end_loc=f"L{spans[-1][1]}",
        even_steps=bool(category_monotonic and len(category_values)>1 and
            len({b-a for a,b in zip(category_values,category_values[1:])})==1),
    )


def constraints(case):
    nested=case.get("constraints")
    cfg={**(nested if isinstance(nested,dict) else {}),**case}
    limits=[scope[k]*scale for scope in (case,nested or {}) if isinstance(scope,dict)
            for k,scale in (("seconds",1),("duration_seconds",1),("duration_minutes",60))
            if type(scope.get(k)) in (int,float) and scope[k]>0]
    if limits:
        cfg["seconds"]=min(limits)
    return cfg

SECTION_RULES = (
    ('exclude',r'references|bibliography|literature review|related work|prior studies|works cited|参考文献|综述|文献综述|相关研究|前人工作|引用文献'),
    ('abstract',r'abstract|摘要'),
    ('intro',r'introduction|background|研究背景|引言|背景'),
    ('question',r'research questions?|objectives?|aims?|研究问题|研究目标|研究目的'),
    ('methods',r'(?:materials and |experimental )?methods?|methodology|experimental design|study design|研究方法|实验方法|材料与方法|方法|实验设计|试验方法'),
    ('results',r'(?:main |primary |secondary )?(?:results?|findings?|outcomes?|endpoints?)|results and discussion|(?:主要|次要|实验|研究|试验)?(?:结果|发现|终点)|结果与讨论'),
    ('discussion',r'discussion|future work|讨论|后续工作|展望'),
    ('limits',r'(?:study )?limitations?|(?:研究)?局限性?|限制|不足'),
    ('conclusion',r'conclusions?|结论|总结'))


def _section(line):
    t=re.sub(r'^(?:#{1,6}\s*)?(?:(?:\d+(?:\.\d+)*|[一二三四五六七八九十]+)[.、)]?\s*)?','',line.strip())
    for label,pattern in SECTION_RULES:
        if re.fullmatch(pattern,t.rstrip(':：').strip(),re.I):
            return label


def _segments(blocks, pdf):
    """Keep exact page/paragraph boundaries. Rejoin PDF wraps only within a locator."""
    section,group='',0
    for loc,block in blocks.items():
        part=[]
        for line in str(block).splitlines()+['']:
            heading=_section(line)
            if not line.strip() or heading:
                if part:
                    yield loc,section,group,(' ' if pdf else '\n').join(part)
                    part=[]
                if heading:
                    section=heading
                    group+=1
                continue
            part.append(line.strip())


def _rank_sections(blocks,rel):
    """Prefer the present study and retain section provenance for manual checking."""
    sections=[_section(line) for b in blocks.values() for line in str(b).splitlines()]
    if len(set(filter(None,sections)))<3 or sum(len(str(v)) for v in blocks.values())<1200:
        return
    pool={k:[] for k in ('question','methods','results','limits','next','discussion','caption')}
    skipped=[]
    seen=set()
    for loc,section,group,text in _segments(blocks,rel.lower().endswith('.pdf')):
        if section=='exclude':
            if not skipped or skipped[-1]!=loc:skipped.append(loc)
            continue
        for sentence,_,_ in _sentences(text):
            q=_fold(sentence)
            if len(q)<5 or q.startswith('#') or re.search(
                r'\b(previous(?:ly)?|prior work|earlier studies|other studies|pilot study)\b|既往|前人|文献报道|先导研究|以往研究',q,re.I):
                continue
            def add(kind,score):
                key=(kind,q.casefold())
                if key in seen:return
                seen.add(key)
                pool[kind].append(dict(file=rel,loc=loc,quote=q,kind=kind,section=section,
                                         group=group,score=score-(len(q)>215)*4))
            if CAPTION.match(q):
                if section not in ('intro','abstract'):add('caption',5)
                continue
            future=NEXT.search(q) or re.search(r'\b(?:will|planned|proposed)\b|拟开展|计划开展',q,re.I)
            if future:
                add('next',7 if section=='discussion' else 3)
                continue
            if section=='discussion' and re.search(r'不能|尚不|可能|无法|尚未|解释|归因|cannot|may |uncertain|interpret',q,re.I):
                add('discussion',7)
                continue
            number=bool(re.search(r'\d',q))
            if QUESTION.search(q) or section=='question' and re.search(r'目标|关注|aim|target',q,re.I):
                add('question',(9 if section=='question' else 3)+3*int(q.endswith(('?','？'))))
                continue
            if section=='methods' and (METHODS.search(q) or number or re.search(
                    r'\b(?:same|paired|matched|control|randomized|recorded)\b|对照|同一|随机|抽样|分组',q,re.I)):
                add('methods',10+2*number+bool(METHODS.search(q)))
            elif section in ('limits','conclusion','discussion') and (LIMITS.search(q) or re.search(
                    r'没有|未能|未覆盖|不可|不代表|尚无|not |lacked|restricted|excluded',q,re.I)):
                add('limits',10 if section=='limits' else 5)
            elif section=='results' and (number or RESULTS.search(q) or re.search(
                    r'difference|no evidence|unchanged|no change|direction|不变|无差异|相反|一致|趋势|未见|未发现|仅覆盖|只适用',q,re.I)):
                add('results',10+3*number+bool(RESULTS.search(q)))
            elif section in ('abstract','intro','conclusion',''):
                if METHODS.search(q) and not RESULTS.search(q):add('methods',2)
                if RESULTS.search(q) and number:add('results',3)
                if LIMITS.search(q):add('limits',2)
    for kind,items in pool.items():
        if kind=='methods' and any(r['score']>=10 for r in items):
            items=[r for r in items if r['score']>=10 and not (
                  re.search(r'归档|交接|档案|归还|保存副本|archive|inventory|handover',r['quote'],re.I) and
                  not re.search(r'\d|随机|采样|测量|paired|sampled',r['quote'],re.I))]
            pool[kind]=items
        if any(x['score']>=6 for x in items):
            pool[kind]=[x for x in items if x['score']>=5]
    return pool,skipped


def brief(root):
    """Read scientific inputs and return exact source quotes grouped by narrative role."""
    import evidence

    root = Path(root).resolve()
    sources = []
    warnings = []
    skipped = []
    role_sentences = {"question": [], "methods": [], "results": [], "limits": [], "next": []}
    captions = []
    metrics = []
    headings = []
    datasets = []
    indexed = []
    discussion = []

    case=constraints(_load(root/"case.json")) if (root/"case.json").is_file() else {}
    excluded={str(case.get(k,"")).replace(chr(92),"/").removeprefix("./").casefold()
              for k in ("template","target_template","starter","start")}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.casefold() in excluded or (path.suffix.lower() in (".pptx",".pptm") and
              re.search("template|starter|legacy|模板|旧稿",path.stem,re.I) and rel not in (case.get("materials") or [])):
            skipped.append(rel)
            continue
        if rel in NON_SCIENTIFIC or rel.startswith("environment/"):
            continue
        if path.suffix.lower() not in TEXT_SOURCE:
            continue
        item = dict(file=rel, locators=[], blocks=0)
        try:
            blocks, info = evidence._read(path)
            item.update(info)
            item["locators"] = list(blocks)
            item["blocks"] = len(blocks)
            sources.append(item)
        except Exception as exc:
            warnings.append(f"{rel}: {type(exc).__name__}: {exc}")
            continue
        if path.suffix.lower() in (".csv", ".tsv"):
            try:
                found = _dataset(path, rel)
                if found:
                    datasets.append(found)
            except Exception as exc:
                warnings.append(f"{rel}: data-table scan skipped: {type(exc).__name__}: {exc}")
            continue

        ranked=_rank_sections(blocks,rel)
        if ranked:
            pool,skipped_refs=ranked
            indexed.append(dict(file=rel,excluded_locs=skipped_refs,
                                counts={k:len(v) for k,v in pool.items()}))
            for kind,rows in pool.items():
                dest=captions if kind=='caption' else discussion if kind=='discussion' else role_sentences[kind]
                dest.extend(rows)
                if kind=='results':
                    for r in rows:
                        for match in MEASURE.finditer(r['quote']):
                            metrics.append(dict(file=rel,loc=r['loc'],quote=r['quote'],
                                                value=match[1],unit=match[2].strip()))
            headings.extend(dict(file=rel,loc=loc,quote=line.strip()) for loc,b in blocks.items()
                            for line in str(b).splitlines() if _section(line))
            continue
        method_heading = False
        for loc, block in blocks.items():
            block = str(block)
            for line in block.splitlines():
                stripped = line.strip()
                if re.match(r"^(#{1,6}\s+|\d+(?:\.\d+)*\s+[A-Z\u3400-\u9fff]|"
                            r"(abstract|introduction|methods?|results?|discussion|conclusions?|limitations?|"
                            r"摘要|引言|方法|结果|讨论|结论|局限)\s*$)", stripped, re.I):
                    quote = _quote_in(block, stripped)
                    if quote:
                        headings.append(dict(file=rel, loc=loc, quote=quote))
                if CAPTION.match(stripped):
                    quote = _quote_in(block, stripped)
                    _add(captions, quote, rel, loc, "caption", 3)
            for sentence, start, end in _sentences(block):
                heading = re.sub(r"^(?:#+\s*|\d+(?:\.\d+)*\.?\s+)", "", sentence.strip())
                if re.fullmatch(r"(?:materials and )?methods?|研究方法|材料与方法|方法", heading, re.I):
                    method_heading = True
                    continue
                under_method, method_heading = method_heading, False
                if sentence.lstrip().startswith("#") or re.fullmatch(
                        r"(?:abstract|introduction|methods?|results?|discussion|conclusions?|limitations?|"
                        r"摘要|引言|方法|结果|讨论|结论|局限)\s*", sentence.strip(), re.I):
                    continue
                quote = _quote_in(block, sentence)
                if not quote:
                    continue
                folded = _fold(sentence)
                base = 1 if re.match(r"^([A-Z]\d+|\d+[.)]|[-*•])\s*", sentence) else 0
                q_score = base + 5 * len(QUESTION.findall(sentence))
                if sentence.rstrip().endswith(("?", "？")):
                    q_score += 3
                if q_score > base:
                    _add(role_sentences["question"], quote, rel, loc, "question", q_score)
                future = NEXT.search(sentence)
                m_score = base + 2 * len(METHODS.findall(sentence)) + 4 * int(under_method)
                # Sampling time, sample size and measurement names also occur in
                # findings. A directional statement alone is not a procedure.
                observation = RESULTS.search(sentence) and not re.search(
                    r"\b(?:randomi[sz]ed|assigned|we used|measured using|paired trials?)\b|"
                    r"采用|随机分组|配对试验|分别统计|分别计数|测量方法",sentence,re.I)
                if m_score > base and not (future or observation or QUESTION.search(sentence) or
                        (LIMITS.search(sentence) and not under_method and
                         re.search(r"^(only\b|仅|只有)|未测|not measured",sentence,re.I))):
                    _add(role_sentences["methods"], quote, rel, loc, "methods", m_score)
                measures = list(MEASURE.finditer(sentence))
                r_score = base + 2 * len(RESULTS.findall(sentence)) + min(4, len(measures))
                if not (future or QUESTION.search(sentence)) and (
                        RESULTS.search(sentence) or (measures and re.search(r"比|difference|delta|change", sentence, re.I))):
                    _add(role_sentences["results"], quote, rel, loc, "results", r_score)
                    for match in measures[:6]:
                        metrics.append(dict(
                            file=rel, loc=loc, quote=quote,
                            value=match.group(1), unit=match.group(2).strip(),
                        ))
                l_score = base + 3 * len(LIMITS.findall(sentence))
                if l_score > base and (not future or re.search(r"无法|不能|未测|cannot|not measured",sentence,re.I)):
                    _add(role_sentences["limits"], quote, rel, loc, "limits", l_score)
                n_score = base + 4 * len(NEXT.findall(sentence))
                if n_score > base:
                    _add(role_sentences["next"], quote, rel, loc, "next", n_score)

    for bucket in role_sentences.values():
        if indexed:
            bucket.sort(key=lambda x: -x['score'])
        else:
            bucket.sort(key=lambda x: (-x["score"], x["file"], x["loc"], x["quote"]))
        bucket[:] = bucket[:8]
    captions.sort(key=lambda x: (x["file"], x["loc"], x["quote"]))
    captions = captions[:30]

    case_path = root / "case.json"

    roles = case.get("roles")
    count = case.get("slide_count") or (len(roles) if isinstance(roles, list) and roles else 6)
    if type(count) is not int or count < 1:
        count = 6
    if not isinstance(roles, list) or len(roles) != count:
        roles = ["question", "methods", "figure", "table", "results", "limits"][:count]
        while len(roles) < count:
            roles.append("evidence")
    seconds = case.get("seconds", case.get("duration_seconds"))
    if isinstance(seconds, (int, float)) and seconds > 0:
        total_seconds = int(round(seconds))
    else:
        total_seconds = max(30 * count, 120)

    weights = []
    for role in roles:
        r = str(role).casefold()
        if any(k in r for k in ("question", "background", "cover", "title", "intro", "问题", "背景")):
            weights.append(0.8)
        elif any(k in r for k in ("method", "data", "design", "方法", "数据")):
            weights.append(1.2)
        elif any(k in r for k in ("figure", "table", "result", "图表", "结果")):
            weights.append(1.4)
        elif any(k in r for k in ("limit", "discussion", "conclusion", "局限", "结论", "讨论")):
            weights.append(1.3)
        else:
            weights.append(1.0)
    raw = [total_seconds * w / sum(weights) for w in weights]
    floor = min(5, total_seconds // count)
    allocated = [max(floor, int(math.floor(x))) for x in raw]
    # Preserve the exact total while keeping each page positive.
    diff = total_seconds - sum(allocated)
    order = sorted(range(count), key=lambda i: (-(raw[i] - math.floor(raw[i])), i))
    if diff > 0:
        for j in range(diff):
            allocated[order[j % count]] += 1
    elif diff < 0:
        for j in range(-diff):
            candidates = [i for i in reversed(order) if allocated[i] > floor]
            if not candidates:
                break
            allocated[candidates[j % len(candidates)]] -= 1

    if floor == 0:
        allocated = [total_seconds/count]*count
    figure_caps = [c for c in captions if re.match(r"\s*(fig|图)", c["quote"], re.I)]
    table_caps = [c for c in captions if re.match(r"\s*(tab|表)", c["quote"], re.I)]
    outline = []
    result_count=sum(bool(re.search('result|finding|结果',str(r),re.I)) for r in roles)
    result_groups={}
    for e in role_sentences['results']:
        result_groups.setdefault((e['file'],e.get('group',0)),[]).append(e)
    groups=[result_groups[k] for k in sorted(result_groups)]
    result_no=0
    for i, (role, sec) in enumerate(zip(roles, allocated), 1):
        r = str(role).casefold()
        ev = []
        purpose = "提出可由材料回答的研究问题或范围"
        visuals = []
        if any(k in r for k in ("question", "background", "cover", "title", "intro", "问题", "背景")):
            ev = role_sentences["question"][:2] or role_sentences["methods"][:1]
        elif any(k in r for k in ("method", "data", "design", "方法", "数据")):
            purpose = "说明对象、样本、条件、指标和可复述的方法"
            ev = role_sentences["methods"][:3]
        elif any(k in r for k in ("table", "表")):
            purpose = "以可编辑表格呈现可追溯的精确数值"
            ev = (role_sentences["results"][:2] + table_caps[:2])[:3]
            visuals = table_caps
        elif any(k in r for k in ("figure", "chart", "图")):
            purpose = "让图形证据直接支撑一句页级主张"
            ev = (role_sentences["results"][:2] + figure_caps[:2])[:3]
            visuals = figure_caps[:3]
        elif any(k in r for k in ("result", "finding", "结果")):
            purpose = "报告主要结果、方向、幅度及适用条件"
            ev = role_sentences["results"][:3]
            if indexed and result_count>1:
                if len(groups)>=result_count:
                    ev=groups[result_no][:2]
                else:
                    ev=role_sentences['results'][result_no::result_count][:2]
                result_no+=1
        elif any(k in r for k in ("discussion", "next", "讨论", "下一步")) and role_sentences["next"]:
            purpose = "区分后续验证与已有结果"
            ev = discussion[:1]+role_sentences["next"][:2]
        elif discussion and ('discussion' in r or '讨论' in r):
            ev = discussion[:2]
        elif any(k in r for k in ("limit", "局限", "限制")) and role_sentences["limits"]:
            purpose = "说明研究边界和不可外推之处"
            ev = role_sentences["limits"][:3]
        elif any(k in r for k in ("limit", "discussion", "conclusion", "局限", "结论", "讨论")):
            purpose = "限定结论、解释不确定性并给出下一步"
            ev = (role_sentences["limits"][:2] + role_sentences["next"][:1] + role_sentences["results"][:1])[:4]
        else:
            purpose = "用可定位证据补充主线中的一个论点"
            ev = (role_sentences["results"][:2] + role_sentences["methods"][:1])[:3]
        cleanup = []
        for x in ev:
            y = {k: x[k] for k in ("file", "loc", "quote", "kind")}
            if not any((y["file"], y["loc"], _fold(y["quote"])) == (z["file"], z["loc"], _fold(z["quote"]))
                       for z in cleanup):
                cleanup.append(y)
        gaps = []
        if not cleanup:
            gaps.append("未从文本型材料定位到该类证据；请回看原文、图表、补充材料或说明缺失")
        if any(k in r for k in ("figure", "图")) and not visuals:
            gaps.append("未识别到图号题注；请核对 PDF 原页或图表标题")
        if any(k in r for k in ("table", "表")) and not (table_caps or role_sentences["results"]):
            gaps.append("未识别到表格题注或可核对数值")
        outline.append(dict(
            page=i,
            role=role,
            seconds=sec,
            purpose=purpose,
            claim_candidates=[x["quote"] for x in cleanup[:2]],
            evidence=cleanup,
            visual_candidates=[{k: x[k] for k in ("file", "loc", "quote")} for x in visuals],
            gaps=gaps,
        ))

    if not sources:
        warnings.append("未读取到可用科学材料；提纲仅为空骨架")
    return dict(
        schema="academic-slide-brief/v1",
        root=str(root),
        status="complete" if sources and not warnings else "partial" if sources else "empty",
        files=sources, excluded_presentations=skipped, section_index=indexed,
        headings=headings[:40],
        questions=role_sentences["question"],
        methods=role_sentences["methods"],
        results=role_sentences["results"],
        limitations=role_sentences["limits"],
        next_steps=role_sentences["next"],
        captions=captions,
        metrics=metrics[:80],
        datasets=datasets,
        outline=outline,
        warnings=warnings,
        limits=(
            "本文件只做可定位的候选提炼，不证明语义正确性、统计有效性或图表可读性。"
            "写计划前通读原文与真实渲染，核对分组、单位、分母、限定语和缺失材料。"
        ),
    )


def write_brief(root, target=None, case=None):
    """Write a brief and return it. target defaults to root/source-brief.json."""
    data = brief(root)
    path = Path(target) if target else Path(root) / "source-brief.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="input directory containing scientific materials")
    parser.add_argument("--out", type=Path, help="output JSON; omit to print the brief")
    args = parser.parse_args(argv)
    data = write_brief(args.root, args.out) if args.out else brief(args.root)
    print(json.dumps(dict(
        status=data["status"], files=len(data["files"]), outline=len(data["outline"]),
        questions=len(data["questions"]), methods=len(data["methods"]), results=len(data["results"]),
        limitations=len(data["limitations"]), captions=len(data["captions"]),
        warnings=data["warnings"],
    ), ensure_ascii=False, indent=2))
    return 0 if data["files"] else 2



def journal_regions(path):
    """Reconstruct page-local lines by geometric gutters and keep repeated tables separate."""
    import pdfplumber
    from statistics import median
    import collections
    docs={}
    with pdfplumber.open(path) as doc:
        for num,page in enumerate(doc.pages,1):
            loc='p'+str(num)
            if not page.chars:
                raise ValueError(f'{loc}: no text layer. Inspect or supply verified OCR before processing.')
            tables=sorted([t for t in page.find_tables() if len(t.rows)>=2 and len(t.columns)>=2],key=lambda t:t.bbox[1])
            items=[]
            for tab in tables:
                grid=[[str(c or '').strip().replace('\n',' ') for c in r] for r in tab.extract()]
                items.append(dict(kind='table',grid=grid,bbox=list(tab.bbox),text='\n'.join(' '.join(r) for r in grid)))
            glyphs=[]
            for c in page.chars:
                if not c.get('upright',True) or not c['text'].strip():continue
                x=(c['x0']+c['x1'])/2
                y=(c['top']+c['bottom'])/2
                if any(t.bbox[0]<=x<=t.bbox[2] and t.bbox[1]<=y<=t.bbox[3] for t in tables):continue
                glyphs.append(c)
            if not glyphs and not items:raise ValueError(f'{loc}: no readable text')
            size=median([c['size'] for c in glyphs] or [10])
            bands=[]
            for c in sorted(glyphs,key=lambda a:(a['top'],a['x0'])):
                if not bands or c['top']-bands[-1][0]['top']>size*.32:bands.append([])
                bands[-1].append(c)
            pieces=[]
            for band in bands:
                row=[]
                for ch in sorted(band,key=lambda c:c['x0']):
                    if not row or ch['x0']-row[-1][-1]['x1']>max(9,size*.98):row.append([])
                    row[-1].append(ch)
                for chars in row:
                    txt=''.join((' ' if i and c['x0']-chars[i-1]['x1']>size*.18 else '')+c['text'] for i,c in enumerate(chars))
                    pieces.append(dict(text=txt,bbox=[chars[0]['x0'],min(c['top'] for c in chars),chars[-1]['x1'],max(c['bottom'] for c in chars)],size=median(c['size'] for c in chars)))
            docs[loc]=dict(height=page.height,width=page.width,size=size,pieces=pieces,tables=items)
    repeated=collections.Counter()
    def edge(p,d):return p['bbox'][1]<.064*d['height'] or p['bbox'][3]>.938*d['height']
    def recurring(p):return re.sub(r'\d+','#',p['text']).strip()
    for d in docs.values():repeated.update({recurring(p) for p in d['pieces'] if edge(p,d)})
    for loc,d in docs.items():
        size=d['size']
        pieces=[p for p in d.pop('pieces') if not (edge(p,d) and repeated[recurring(p)]>1)]
        captions=[]
        for t in d['tables']:
            near=[p for p in pieces if 0<=t['bbox'][1]-p['bbox'][3]<3.5*size and t['bbox'][0]-size<=p['bbox'][0]<=t['bbox'][2]-size and re.match(r'^(?:(?:续\s*|continued\s+)?(?:表|table))\s*[sS]?\d+',p['text'],re.I)]
            if near:
                if len(near)>1:
                    raise ValueError('Multiple captions overlap one table. Inspect the PDF before selecting.')
                cap=near[0]
                label=re.match(r'^(?:续\s*|continued\s+)?(?:表|table)\s*([sS]?\d+[a-z]?)(?![0-9a-z])',cap['text'],re.I)
                if not label:raise ValueError('Invalid table identifier in caption')
                line=[p for p in pieces if abs(p['bbox'][1]-cap['bbox'][1])<size*.3 and p['bbox'][0]>=cap['bbox'][0] and p['bbox'][2]<=t['bbox'][2]+2]
                caption=' '.join(p['text'] for p in line)
                t.update(number=label[1].upper(),caption=caption,continuation=bool(re.search(r'^续\s*表|^continued\s+table|续表|续接|[（(]续[)）]|cont(?:inued|[.])',caption,re.I)))
                captions.extend(line)
                t['text']=caption+'\n'+t['text']
            else:t.update(number='',caption='',continuation=False)
        pieces=[p for p in pieces if p not in captions]
        anchors=[]
        for p in sorted(pieces,key=lambda p:p['bbox'][0]):
            x=p['bbox'][0]
            if not anchors or x-anchors[-1][0]>size*.65:anchors.append([x,0])
            anchors[-1][1]+=1
        starts=[]
        for x,count in anchors:
            if count>=3 and (not starts or x-starts[-1]>.17*d['width']):
                crossing=sum(p['bbox'][0]<x-10 and p['bbox'][2]>x-5 for p in pieces)
                if crossing<=max(1,len(pieces)*.08):starts.append(x)
        if not starts:starts=[0]
        cuts=[x-size*.7 for x in starts[1:]]
        d['columns']=starts
        regions=[]
        def emit(chunk):
            for j in range(len(starts)):
                group=sorted((p for p in chunk if sum(p['bbox'][0]>x for x in cuts)==j),key=lambda p:p['bbox'][1])
                para=None
                for p in group:
                    x,y,r,b=p['bbox']
                    text=p['text']
                    heading=bool(_section(text) or p['size']>size*1.09 or re.fullmatch(r'(?:Interpretation|结果解释|次要发现|研究局限|小结|主要发现|Research aims?)',text,re.I))
                    if heading or not para or para['kind']=='heading' or y-para['bbox'][3]>size*.95 or re.search(r'[。！？!?]$',para['text']):
                        para=dict(kind='heading' if heading else 'paragraph',text=text,bbox=[x,y,r,b],column=j+1)
                        regions.append(para)
                    else:
                        sep=' ' if re.search('[a-zA-Z]$',para['text']) and re.match('[a-zA-Z]',text) else ''
                        para['text']+=sep+text
                        para['bbox']=[min(para['bbox'][0],x),para['bbox'][1],max(para['bbox'][2],r),b]
        chunk=[]
        for p in sorted(pieces+d.pop('tables'),key=lambda p:p['bbox'][1]):
            if 'grid' in p or any(p['bbox'][0]<x-8 and p['bbox'][2]>x for x in cuts):
                emit(chunk);chunk=[]
                if 'grid' not in p:p.update(kind='heading',column=0)
                regions.append(p)
            else:chunk.append(p)
        emit(chunk)
        for i,p in enumerate(regions):
            p.update(region=i,loc=loc)
            p['bbox']=[round(x,2) for x in p['bbox']]
        d['regions']=regions
    return docs


def journal_table(docs,number=None):
    import re
    groups=[p for d in docs.values() for p in d['regions'] if p['kind']=='table']
    nums={t['number'] for t in groups if t['number']}
    if number is None:
        if len(nums)!=1:raise ValueError('Specify one unambiguous numbered table via --table-id')
        number=next(iter(nums))
    parts=[t for t in groups if t['number']==number]
    if not parts or parts[0]['continuation']:raise ValueError('Missing first table fragment or label')
    header=parts[0]['grid'][0]
    if not all(header) or len(set(header))!=len(header):raise ValueError('Blank or duplicate column labels')
    grid=[header]
    keys=set()
    for i,t in enumerate(parts):
        page=int(t['loc'][1:])
        if i and (page!=int(parts[i-1]['loc'][1:])+1 or not t['continuation']):
            raise ValueError('Nonadjacent or ambiguous continuation table')
        if header!=t['grid'][0]:raise ValueError('Continuation header or unit mismatch')
        for row in t['grid'][1:]:
            if len(row)!=len(header) or not all(row) or row[0] in keys:
                raise ValueError('Blank, missing, or duplicate row key. Verify page splits manually.')
            keys.add(row[0]);grid.append(row)
    for t in groups:
        if t not in parts and (t['grid'][0]==header or not t['number']) and abs(int(parts[-1]['loc'][1:])-int(t['loc'][1:]))<=1:
            raise ValueError('Inspect neighboring tables before choosing a continuation')
    return grid,parts


def journal_sections(docs):
    bucket={}
    active=None
    for d in docs.values():
        for p in d['regions']:
            if p['kind']=='table':continue
            line=p['text']
            if p['kind']=='heading':
                active=_section(line)
                if re.search(r'^(?:\d+\.?\s*)?(?:secondary|次要)',line,re.I):active='secondary'
                if re.fullmatch(r'(?:\d+\.?\s*)?(?:interpretation|结果解释|讨论与展望)',line,re.I):active='discussion'
                if re.fullmatch(r'(?:\d+\.?\s*)?(?:研究局限|不足与局限)',line):active='limits'
                continue
            if active in ('methods','question','limits','discussion','results','secondary','abstract','intro','conclusion'):
                for m in re.finditer(r'.+?(?:[。！？!?]|[.](?=\s|$)|$)',line):
                    literal=m[0].strip()
                    if len(literal)>4:bucket.setdefault(active,[]).append((literal,p))
    return bucket


if __name__ == "__main__":
    raise SystemExit(main())
