"""One-command entry for scan, evidence-located draft plan, editable production and reports.

Without --auto-plan, the caller supplies a reviewed plan. With --auto-plan, a
conservative draft is written to WORK/plan.auto.json and produced as a starting
deliverable. It quotes source text verbatim and never invents missing findings;
the draft must still be reviewed and improved before final delivery.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path


def _load(path):
    from deck import load
    return load(path)


def _write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _template(root, case):
    import media
    named = case.get("template") or case.get("target_template")
    if isinstance(named, str) and named.lower().endswith((".pptx", ".potx")):
        return named
    choices = []
    for name in ("template.pptx", "target.pptx"):
        if (root / name).is_file():
            return name
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in (".pptx", ".potx"):
            rel = path.relative_to(root).as_posix()
            lower = path.name.lower()
            score = 2 if any(k in lower for k in ("template", "target", "模板", "目标")) else 0
            if any(k in lower for k in ("legacy", "starter", "original", "旧稿", "原稿")):
                score -= 3
            choices.append((score, rel))
    if not choices:
        raise ValueError("no target PPTX/POTX found in input root")
    choices.sort(key=lambda item: (-item[0], item[1]))
    if len(choices)>1 and choices[0][0]==choices[1][0]:
        raise ValueError("ambiguous template. Set template in a reviewed plan")
    if choices[0][0] <= -3:
        raise ValueError("only starter/legacy decks were found; identify the target template explicitly")
    return choices[0][1]


def _clean(text, limit=120):
    # Do not strip a leading minus, the integer part of a decimal, or a group ID.
    text = re.sub(r"^\s*(?:[-*•](?=\s)|#{1,6}|\d+[.)](?=\s))\s*[:：]?\s*", "", str(text)).strip()
    text = re.sub(r"\s+", " ", text)
    if len(text) > limit:
        cut = text[:limit]
        boundary = max(cut.rfind("。"), cut.rfind("；"), cut.rfind("，"), cut.rfind(". "), cut.rfind("; "), cut.rfind(", "))
        if boundary >= limit * .55:
            text = cut[:boundary].rstrip(" ,;，；")
        else:
            text = cut.rstrip(" ,;，；") + "…"
    return text


def _example_layouts(root, case, template_name, count):
    """Honor explicit page mapping only. Do not infer it from the page count."""
    import media, template
    task = root / "task.md"
    prompt = task.read_text("utf-8-sig") if task.is_file() else ""
    directive = re.compile(
        r"按.{0,15}模板逐页对应的版式|逐页(?:沿用|保留|匹配|套用)(?:原|指定|目标)?模板(?:的)?版式|"
        r"沿用(?:原|指定|目标)?模板(?:的)?版式顺序|"
        r"\bmatch (?:each|every) template slide['’]s layout|"
        r"\b(?:use|follow|preserve|keep|retain|match) (?:the )?(?:supplied|original|provided|template)"
        r"(?: template)?(?:['’]s)? layout (?:sequence|order)\b",re.I)
    requested = case.get("match_example_layouts")
    if requested is False or (requested is not True and not any(
            not re.search(r"\b(?:not|never|avoid)\b|无需|不必|不要|禁止",line,re.I) and directive.search(line)
            for line in re.split(r"[。\n.!?；;]",prompt))):
        return []
    deck = template.open_deck(media.source(root,template_name))
    if len(deck.slides)!=count:
        raise ValueError("Example and requested slide counts differ. Supply an explicit page map via --plan.")
    ids = {l.part.partname:i for i,l in enumerate(l for m in deck.slide_masters for l in m.slide_layouts)}
    return [ids[s.slide_layout.part.partname] for s in deck.slides]


def _compose(row, item, dataset, english, used, warnings):
    """Use page-specific evidence and keep full statements in the speaker notes."""
    from source_checks import caption_table, TAG, canon
    r = str(row["role"]).casefold()
    def tr(en,zh):
        return en if english else zh
    refs = row["evidence"]
    quotes = list(dict.fromkeys(e["quote"] for e in refs if not dataset or e["file"]!=dataset["file"]))
    visuals = item.get("visual_candidates",[])
    if not dataset and ("table" in r or "表" in r) and len(visuals)>1:
        # Require independent context for a tie, never use alphabetical file order.
        relevant = {ref["file"] for page in used for ref in page["evidence"]}
        corroborated = [v for v in visuals if v["file"] in relevant and any(
            e["file"]==v["file"] and e["loc"]!=v["loc"] and e["kind"]=="results"
            for e in item["evidence"])]
        if len(corroborated)!=1:
            raise ValueError("Ambiguous source tables. Specify --plan with page-local evidence.")
        visuals = corroborated
        warnings.append("Several tables found. Verify inferred source: "+visuals[0]["file"])
    if not dataset and ("table" in r or "表" in r) and len(visuals)==1:
        source = visuals[0]
        table = caption_table(source["quote"])
        if table:
            refs[:] = [source|{"supports":tr("Row labels and values","逐行名称、数值和单位")}]
            row["visual_candidates"]=visuals
            tag = TAG.match(canon(source["quote"]).strip()).group().strip().rstrip(":：.")
            subject = "与".join(t[0] for t in table[1:]) if len(table)==3 else "各组"
            if len(subject)>16:
                subject = "各组"
            metric = table[0][1].split(" (")[0]
            row.update(figure=dict(kind="table",table=table,pt=18,caption=source["quote"],
                                   alt=source["quote"]),body=[],notes=source["quote"],
                       title=tag+"  "+tr("Comparison by group",subject+"的"+metric+"对照"))
        elif len(item["visual_candidates"])>1:
            raise ValueError("Table cells need explicit source mapping via --plan.")
    if not row.get("figure") and quotes:
        # Limit editing to documented roles. Preserve qualifiers, signs and units.
        sections = [
            (("question","问题"),tr("Research question","研究问题")),
            (("method","design","方法"),tr("Study design","研究设计与测量方法")),
            (("result","finding","结果"),tr("Observed results","观测结果")),
            (("discussion","next","讨论","下一步"),tr("Further work","后续验证") if
             any(x.get("kind")=="next" for x in item["evidence"]) else tr("Discussion","讨论")),
            (("limit","局限","限制"),tr("Scope and limitations","结论的适用范围"))]
        label = next((v for keys,v in sections if any(k in r for k in keys)),None)
        if label:
            if any(k in r for k in ("result","finding","结果")):
                prose = [q for q in quotes if not TAG.match(q) and not re.match(r"^(图|Fig(?:ure)?\.?)\s*\d",q,re.I)]
                if prose and any(x.get("figure") for x in used):
                    quotes = prose
            fresh = [q for q in quotes if not any(q in old["body"] for old in used)]
            content = (fresh or quotes)[:3]
            row.update(title=label,body=[_clean(q,240) for q in content],notes=" ".join(quotes))
            if any(k in r for k in ("result","finding","结果")):
                if any(old.get("figure") for old in used):
                    row["notes"] += tr(" Read the values against the group labels on the preceding display.",
                                       " 请结合前面的图表，按组别核对读数及其方向。")
            if any(k in r for k in ("limit","局限","限制")):
                row["notes"] += tr(" Keep the conclusion within these bounds.",
                                   " 解读结果时应保留这些限制。")
            if label in [old["title"] for old in used] and len(content[0])<=72:
                row.update(title=_clean(content[0],72),body=row["body"][1:])
    seen = {old["title"] for old in used}
    if row["title"] in seen:
        warnings.append(tr("Repeated claim. Review the outline.","重复主张，请核对大纲。"))
        base = row["title"]
        page = 2
        while row["title"] in seen:
            row["title"] = base+tr(f" (part {page})",f"（续 {page}）")
            page += 1
    row["claim"] = (row["body"][0] if not row.get("figure") and row["body"] else row["title"])
    if english:
        row.pop("transition",None)
        if dataset:
            row["notes"] = " ".join(quotes + ["Compare the recorded series in source order.",*row["body"]])
            for k in ("caption","alt"):
                row["figure"][k] = row["figure"][k].replace("数据图","Chart").replace("数据表","Table").replace("；数据来源："," — Source: ").replace(" 行原始记录"," records")


def _long_form(plan,case,root,brief,work,english):
    """Apply only to drafts from recognized sectioned documents. Respect template constraints."""
    import template,media
    if not brief.get('section_index'):
        return
    pres=template.open_deck(media.source(root,plan['template']))
    task=root/'task.md'
    instruction=task.read_text("utf-8-sig") if task.exists() else ""
    def tr(a,b):return a if english else b
    try:
        theme=template._theme(pres.slide_masters[0]).get('colors',{})
    except (AttributeError,KeyError,ValueError):
        theme={}
        brief['warnings'].append('Check theme colors manually before choosing emphasis.')
    def lightness(rgb):
        if not re.fullmatch('[a-fA-F0-9]{6}',str(rgb)):return None
        channels=[int(rgb[i:i+2],16)/255 for i in (0,2,4)]
        return sum(w*((v/12.92) if v<=.04045 else ((v+.055)/1.055)**2.4)
                   for v,w in zip(channels,(.2126,.7152,.0722)))
    fg=lightness(theme.get('accent1'))
    bg=lightness(theme.get('lt1'))
    locked=any(case.get(k) for k in ('preserve_format','strict_style','preserve_typography')) or re.search(
        r'不得改变字体|不得调整字号|原样保留格式|preserve (?:all )?(?:fonts|formatting)',instruction,re.I)
    if not locked:
        plan['style']=dict(reading=True,body=[23,22,21,20,19],title=[30,28,26],footer=[14],
                           accent_title=fg is not None and bg is not None and (bg+.05)/(fg+.05)>=3.2)
    number=case.get('page_numbers') is True or (case.get('page_numbers') is not False and
        re.search(r'页码|(?:slide|page) numbers?',instruction,re.I) and not re.search(
            r'无须页码|不要页码|不加页码|no (?:slide|page) numbers?',instruction,re.I))
    results=[i for i,r in enumerate(plan['slides']) if re.search('result|finding|结果',str(r['role']),re.I)]
    queue=[]
    for i,r in enumerate(plan['slides']):
        refs=r.get('evidence',[])
        if i in results and len(results)>1 and refs:
            j=results.index(i)
            # Alphabetic identifiers cannot be mistaken for a measured value.
            part=j+1
            mark=''
            while part:
                part,letter=divmod(part-1,26)
                mark=chr(65+letter)+mark
            r['title']=tr("Finding ","研究发现 ")+mark
            r['body']=[_clean(x['quote'],240) for x in refs[:2]]
            r['claim']=r['body'][0]
        if any(x.get('kind')=='discussion' for x in brief['outline'][i]['evidence']):
            r['title']=tr("Interpretation and next test","解释与后续验证")
        if number and refs:
            ref=next((x for x in refs if r.get('figure') and
                      re.match(r'^(?:图|表|Fig(?:ure)?\.?|Table)\s*[Ss]?\d',x.get('quote',''),re.I)),refs[0])
            loc=ref['loc']
            src=Path(ref['file']).name
            if len(src)>30:src=src[:15]+'…'+src[-10:]
            r['footer']=src.replace('{','(').replace('}',')')+'   '+loc+'     /     {n}   ·   {N}'
        queue.append(dict(page=i+1,role=r['role'],claim=r['claim'],seconds=r['seconds'],
                          evidence=[{k:x[k] for k in ('file','loc','quote')} for x in refs],
                          review=tr('Confirm the caption, units, signs and group keys.',
                                    '核对图表编号、量纲、正负号与分组键。') if r.get('figure') else
                                 tr('Check the full paragraph for exclusions and qualifiers.',
                                    '回看完整段落，核实排除条件与限定语。')))
    if work:
        _write(Path(work)/'reading-map.json',dict(index=brief['section_index'],pages=queue,
               warnings=brief['warnings'],draft_only=True))
        _write(Path(work)/'timing.json',[r['seconds'] for r in plan['slides']])


def draft_plan(root, work=None, bindings=None):
    """Create a conservative editable plan from source-located scholar candidates."""
    import scholar
    root = Path(root).resolve()
    case_path = root / "case.json"
    case = scholar.constraints(_load(case_path)) if case_path.is_file() else {}
    if bindings is None:
        bindings = {}
    if not isinstance(bindings,dict):
        raise ValueError("bindings must map 1-based page numbers to source file names")
    brief = scholar.brief(root)
    template_name = _template(root, case)
    if any(case.get(key) for key in ("locked_pages","protected_pages")) or "allowed_pages" in case:
        raise ValueError("protected or scoped edits require an in-place editor. Never rebuild a locked deck")
    roles = case.get("roles")
    outline = brief["outline"]
    datasets = brief.get("datasets", [])
    if not isinstance(roles, list) or len(roles) != len(outline):
        roles = [row["role"] for row in outline]
    count = case.get("slide_count") if type(case.get("slide_count")) is int else len(outline)
    if count != len(outline):
        outline = (outline + outline[-1:])[:count]
        roles = (roles + ["evidence"] * count)[:count]
    seconds = case.get("seconds", case.get("duration_seconds"))
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        seconds = sum(row["seconds"] for row in outline)
    layouts = _example_layouts(root,case,template_name,count)
    english = bool(re.match(r"英文|英语|en",str(case.get("language","")),re.I))
    used=set()
    rows = []
    for page, (role, item) in enumerate(zip(roles, outline), 1):
        role_low = str(role).casefold()
        uses_data = any(token in role_low for token in ("figure", "table", "chart", "图", "表"))
        dataset = None
        if uses_data and (datasets or str(page) in bindings):
            key=str(page)
            if key in bindings:
                used.add(key)
            target=bindings.get(key)
            choices=[d for d in datasets if key not in bindings or d["file"]==target]
            if len(choices)!=1:
                raise ValueError(f"p{page}: ambiguous or unavailable data source {target!r}. "
                                 "Use --bindings JSON mapping page numbers to CSV/TSV paths, "
                                 "or --plan for figures from a paper. Available: "+str([d["file"] for d in datasets]))
            dataset=choices[0]
        refs = []
        for ref in item.get("evidence", []):
            if not isinstance(ref, dict) or not ref.get("quote"):
                continue
            refs.append(dict(
                file=ref["file"], loc=ref["loc"], quote=ref["quote"],
                supports=f"自动提纲用于第{page}页“{_clean(item.get('claim_candidates', [''])[0], 60) if item.get('claim_candidates') else role}”的候选证据；定稿前核对语义、单位与归属",
            ))
        primary = item.get("claim_candidates", [""])[0] if item.get("claim_candidates") else ""
        if any(token in role_low for token in ("figure", "table", "图", "表")) and item.get("visual_candidates"):
            primary = item["visual_candidates"][0].get("quote", primary)
        if not primary and item.get("visual_candidates"):
            primary = item["visual_candidates"][0].get("quote", "")
        if dataset:
            refs.append(dict(
                file=dataset["file"], loc=dataset["loc"], quote=dataset["header_quote"],
                supports=f"定义第{page}页原生数据对象的列名、类别顺序和数值来源",
            ))
            refs.append(dict(
                file=dataset["file"], loc=dataset["rows_loc"], quote=dataset["rows_quote"],
                supports=f"提供第{page}页图表/表格逐行读取的原始数值与类别顺序",
            ))
        title = _clean(primary, 96)
        if not title:
            title = {"cover": "研究问题与汇报范围", "title": "研究问题与汇报范围"}.get(str(role).casefold(), f"{role}：待依据原文改写页级主张")
        body = []
        for ref in refs:
            if dataset and ref["file"] == dataset["file"]:
                continue
            text = _clean(ref["quote"], 240)
            if text and text != title and all(text != old for old in body):
                body.append(text)
            if len(body) == 3:
                break
        is_method=any(k in role_low for k in ("method","design","方法"))
        is_opening=any(k in role_low for k in ("question","cover","title","问题"))
        if not body and refs and is_method:
            # Retain the complete sentence, including qualifiers, in the body.
            body=[_clean(refs[0]["quote"],240)]
            title="实验设计与测量条件" if "实验" in body[0] else ("研究方法" if re.search("[一-鿿]",body[0]) else "Study design")
        if is_opening and not body and brief["methods"] and not any(
                re.search(r"method|design|方法",str(v),re.I) for v in roles):
            method=brief["methods"][0]
            if method["quote"]!=primary and len(method["quote"])<85:
                refs.append({k:method[k] for k in ("file","loc","quote")}|{"supports":"研究设计与适用范围"})
                body=[_clean(method["quote"],85)]
        if not body and not refs:
            body = [f"本页尚未定位到科学证据：{'; '.join(item.get('gaps', [])) or '请回看原文与图表'}"]
        limits = brief.get("limitations", [])
        uncertainty_quote = limits[0]["quote"] if limits else "自动初稿未推断材料未报告的统计显著性、因果关系或外推范围，定稿前请复核限制。"
        notes = " ".join(ref["quote"] for ref in refs if not dataset or ref["file"]!=dataset["file"])
        if not notes:
            notes = item["purpose"]
        if dataset:
            notes += " 依次核对" + dataset["category"] + "与" + "、".join(dataset["numeric_columns"]) + "。"
        scope_here=any(ref["quote"]==uncertainty_quote for ref in refs)
        if limits and not scope_here and page==len(outline):
            refs.append({k:limits[0][k] for k in ("file","loc","quote")} | {"supports":"适用范围与不确定性"})
        row = dict(
            layout="auto", role=role, title=title, body=body, claim=title,
            notes=notes, seconds=item["seconds"], uncertainty=uncertainty_quote if scope_here or page==len(outline) else "",
            evidence=refs, change="自动初稿：由 scholar 原文候选生成；定稿前必须改写、增删证据并逐页复核。",
        )
        if item.get("visual_candidates"):
            row["visual_candidates"] = item["visual_candidates"]
        if dataset and any(token in role_low for token in ("figure", "chart", "图")):
            cols = dataset.get("plot_columns") or dataset["numeric_columns"]
            category=dataset["category"]
            regular=dataset.get("independent_column")==category and dataset["even_steps"]
            kind = "line" if regular else "column"
            if dataset.get("independent_column") and not regular:
                brief["warnings"].append(f"p{page}: unequal or non-key time points. Categorical bars only, do not infer rates.")
            values=[Decimal(r[dataset["header"].index(name)].strip().replace("−","-"))
                    for name in cols for r in dataset["rows"]]
            spec = dict(kind=kind, data=dict(file=dataset["file"], category=dataset["category"], columns=cols),
                        category_title=category, caption=f"数据图 · {dataset['file']}",
                        alt=f"{_clean(primary, 140)}；数据来源：{dataset['file']}，{dataset['data_rows']} 行原始记录")
            if kind in ("line", "column") and all(v >= 0 for v in values):
                spec["min"] = 0
            row["figure"] = spec
        if dataset and any(token in role_low for token in ("table", "表")):
            row["figure"] = dict(
                kind="table",
                data=dict(file=dataset["file"], category=dataset["category"], columns=dataset["numeric_columns"]),
                pt=16, caption=f"数据表 · {dataset['file']}",
                alt=f"{_clean(primary, 140)}；数据来源：{dataset['file']}，{dataset['data_rows']} 行原始记录",
            )
        if dataset and row.get("figure"):
            if row["figure"]["kind"]=="table":
                for ref in brief.get("captions",[]):
                    if re.search(r"(?:表|Table)\s*[Ss]?\d",ref["quote"],re.I) and sum(
                         bool(re.search(r"(?:表|Table)\s*[Ss]?\d",r["quote"],re.I)) for r in brief["captions"])==1:
                        if not any(r["quote"]==ref["quote"] for r in refs):
                            refs.append({k:ref[k] for k in ("file","loc","quote")}|{"supports":"候选表号，须确认与数据同源"})
                        break
            fig=row["figure"]
            # Use an actual, single caption identifier when present on this page.
            pattern=r"(?<![A-Za-z])(?:表|Table)\s*[Ss]?\d+(?:\.\d+)?" if fig["kind"]=="table" else r"(?<![A-Za-z])(?:图|Fig(?:ure)?\.?)\s*[Ss]?\d+(?:\.\d+)?"
            tags={m.group() for ref in refs if ref["file"]!=dataset["file"] for m in re.finditer(pattern,ref["quote"],re.I)}
            if len(tags)==1:
                fig["caption"]=next(iter(tags))+" · "+dataset["file"]
            if fig["kind"]!="table" and len(cols)<=3 and dataset["data_rows"]>1:
                first,last = [dict(zip(dataset["header"],dataset["rows"][idx])) for idx in (0,-1)]
                anchors=[col+"  "+first[col]+" → "+last[col] for col in cols]
                if regular and max(map(len,anchors))<=32:
                    row["body"]=[category+"  "+first[category]+" → "+last[category],*anchors]
                    row["notes"]+=" 首末读数为"+"。".join(row["body"])+"。中间读数请对照图中各点。"
                else:
                    row["notes"]+=" "+" / ".join(", ".join(k+" "+record[k] for k in [category,*cols])
                                                 for record in (first,last))
        if layouts:
            row["layout"]=layouts[page-1]
        _compose(row,item,dataset,english,rows,brief["warnings"])
        if page<len(roles):
            for pattern,en,zh in [
                ("method|design|方法","How was the comparison set up?","先看研究采用的观测条件。"),
                ("figure|chart|图","Follow each series in the chart.","接下来按图例逐组查看读数。"),
                ("table|表","Compare the values row by row.","接下来逐行核对各组读数。"),
                ("result|结果","What did the measurements show?","这些记录呈现了怎样的差异？"),
                ("discussion|讨论","What remains to be tested?","还有哪些问题需要进一步验证？"),
                ("limit|conclusion|结论|局限|限制","How far do these findings extend?","最后看这些观察能支持多大范围的结论。")]:
                if re.search(pattern,str(roles[page]),re.I):
                    row["transition"]=en if english else zh
                    break
        rows.append(row)
    if used!=set(bindings):
        raise ValueError("bindings include unused or nonvisual pages: "+str(set(bindings)-used))
    contract = case.get("output_contract") if isinstance(case.get("output_contract"), dict) else {}
    result = {}
    for key in contract.get("properties",contract):
        low = str(key).casefold()
        if low in ("deck", "presentation", "pptx", "file"):
            result[key] = "$deck"
        elif low in ("render", "pdf", "preview"):
            result[key] = "$pdf"
        elif low in ("pages", "evidence", "page_evidence"):
            result[key] = "$evidence"
        elif low == "uncertainty":
            result[key] = uncertainty_quote
        elif low == "version":
            result[key] = "review-auto-draft-" + str(case.get("case_id", case.get("id", "case")))
        elif low == "rollback":
            result[key] = "原件保持不变；使用同一输入、新 work/out 目录和修订后的 plan.json 重跑 workflow.py。"
        elif low == "status":
            result[key] = "needs_review"
    plan = dict(
        case_id=case.get("case_id", case.get("id")),
        template=template_name, audience=case.get("audience", "学术汇报听众"),
        count=len(rows), seconds=seconds, result=result, slides=rows,
        responsive_layout=True, draft_only=True, version="review-auto-draft",
        uncertainty=uncertainty_quote,
    )
    _long_form(plan,case,root,brief,work,english)
    starter = case.get("starter") or case.get("start")
    if isinstance(starter, str) and starter.lower().endswith((".pptx", ".potm")):
        import media, template
        plan["starter"] = starter
        start_count = len(template.open_deck(media.source(root, starter)).slides)
        for page, row in enumerate(rows, 1):
            row.setdefault("from", [page] if page <= start_count else [])
        if start_count > len(rows):
            plan["omitted"] = {str(page): "自动初稿受工单页数限制未分配；请人工确认原页内容去向"
                               for page in range(len(rows)+1, start_count+1)}
    return plan, dict(
        case_id=plan["case_id"], template=template_name, pages=len(rows),
        roles=roles, seconds=sum(row["seconds"] for row in rows),
        outline_gaps=[g for item in outline for g in item.get("gaps", [])],
        warnings=brief.get("warnings", []),
    )


def _run(script, args, timeout=900):
    started = time.perf_counter()
    p = subprocess.run([sys.executable, "-B", str(script)] + [str(x) for x in args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return dict(rc=p.returncode, seconds=round(time.perf_counter() - started, 3),
                stdout=p.stdout[-8000:], stderr=p.stderr[-4000:])


def run(root, work, out, plan=None, auto_plan=False, pdf=None, timeout=900, bindings=None):
    root, work, out = Path(root).resolve(), Path(work).resolve(), Path(out).resolve()
    if len({root, work, out}) < 3 or root in work.parents or root in out.parents or out in work.parents:
        raise ValueError("keep root, work and out separate")
    here = Path(__file__).resolve().parent
    report = dict(schema="workflow-report/v1", root=str(root), work=str(work), out=str(out),
                  stages={}, status="running", next_actions=[])
    work.mkdir(parents=True, exist_ok=True)
    scanned = _run(here/"deck.py", ["scan", "--root", root, "--work", work], timeout)
    report["stages"]["scan"] = scanned
    if scanned["rc"]:
        report["status"] = "blocked_at_scan"
        return report, scanned["rc"]
    plan_path = Path(plan).resolve() if plan else (work/"plan.json")
    if auto_plan or (plan is None and not plan_path.is_file()):
        try:
            draft, summary = draft_plan(root, work, bindings)
        except ValueError as exc:
            report.update(status="plan_required",error=str(exc),next_actions=["inspect work/source-brief.json and define --bindings or --plan"])
            return report,2
        plan_path = work/"plan.auto.json"
        _write(plan_path, draft)
        report["draft"] = summary
        report["draft_plan"] = str(plan_path)
    if not plan_path.is_file():
        report["status"] = "plan_required"
        report["next_actions"] = ["write a reviewed plan.json", "rerun workflow.py --plan PLAN"]
        return report, 0
    args = ["produce", "--root", root, "--work", work, "--out", out, "--plan", plan_path]
    if pdf:
        # produce intentionally rejects supplied PDFs; use build/check for that path.
        args = ["build", "--root", root, "--work", work, "--out", out, "--plan", plan_path, "--pdf", Path(pdf).resolve()]
    produced = _run(here/"deck.py", args, timeout)
    report["stages"]["produce" if not pdf else "build"] = produced
    report["plan"] = str(plan_path)
    run_path = out/"run.json"
    if run_path.is_file():
        run_info = _load(run_path)
        report["producer"] = dict(mode=run_info.get("mode"), status=_load(out/"result.json").get("status"),
                                  issues=run_info.get("issues", []), warnings=run_info.get("warnings", []),
                                  reports=list(run_info.get("reports", {})),
                                  artifacts=len(run_info.get("artifacts", {})))
    if produced["rc"]:
        report["status"] = "needs_plan_or_environment_fix"
        report["next_actions"] = ["read work/preflight.json and out/run.json", "revise plan/source binding or export environment",
                                  "rerun in fresh work/out for a final build"]
        rc = produced["rc"]
    else:
        report["status"] = "needs_human_review"
        report["next_actions"] = ["inspect every out/pages/*.png against sources/template", "fill out/review.json observations and final status",
                                  "run python -B finish.py --root ROOT --out OUT", "read out/final-check.json and out/contract-report.json"]
        if report.get("draft_plan"):
            report["next_actions"].insert(0,"Revise draft against originals, remove draft_only after review, then rebuild via --plan in a fresh output")
        rc = 0
    return report, rc


def compile_brief(root, script):
    """Expand a human-authored page script into the existing production contract."""
    import csv, io
    import scholar, template, media, evidence
    root=Path(root).resolve()
    case=scholar.constraints(_load(root/'case.json'))
    if any(case.get(k) for k in ('locked_pages','protected_pages')) or 'allowed_pages' in case:
        raise ValueError('Use in-place editing for protected slides')
    doc=Path(script).read_text('utf-8-sig').splitlines()
    fit=False
    default=None
    uncertainty=None
    pages=[]
    for line in doc:
        if not line.strip() or line.lstrip().startswith('#'):continue
        if not pages and line.strip()=='design=wide':
            fit=True
        elif not pages and line.startswith('source='):
            default=line.split('=',1)[1].strip()
        elif not pages and line.startswith('uncertainty='):
            uncertainty=line.split('=',1)[1].strip()
        else:
            cells=[x.strip() for x in line.split('|')]
            if len(cells)!=5 or not all(cells):
                raise ValueError(f'p{len(pages)+1}: expected seconds|refs|title|body or visual|notes')
            pages.append(cells)
    name=_template(root,case)
    pres=template.open_deck(media.source(root,name))
    layout_ids={x.part.partname:i for i,x in enumerate(l for m in pres.slide_masters for l in m.slide_layouts)}
    roles=case.get('roles') or ['evidence']*len(pages)
    if not pages or len(roles)!=len(pages) or len(pres.slides)!=len(pages) or case.get('slide_count',len(pages))!=len(pages):
        raise ValueError('Brief mode requires one line per template example and requested page. Use --plan for remapping.')
    if not uncertainty:raise ValueError('Provide uncertainty=... before the page rows')
    sources={}
    tables={}
    def grid_for(file):
        if file not in tables:
            if not file.lower().endswith(('.csv','.tsv')):raise ValueError('Use a CSV or TSV file')
            raw=media.source(root,file).read_text('utf-8-sig')
            grid=list(csv.reader(io.StringIO(raw),delimiter='\t' if file.lower().endswith('.tsv') else ',',strict=True))
            if len(grid)<2 or not grid[0] or len(set(grid[0]))!=len(grid[0]) or any(len(r)!=len(grid[0]) for r in grid):
                raise ValueError(f'Check shape and unique headers in {file}')
            tables[file]=grid
        return tables[file]
    rows=[]
    for num,(fields,role,slide) in enumerate(zip(pages,roles,pres.slides),1):
        seconds,refs,title,body,notes=fields
        if not seconds.isdecimal() or int(seconds)<1:raise ValueError(f'p{num}: use positive integer seconds')
        cites=[]
        def cite(file,loc=None):
            if not file:raise ValueError(f'p{num}: set source=... first')
            path=media.source(root,file)
            if file not in sources:sources[file]=evidence._read(path)[0]
            blocks=sources[file]
            if not loc:
                if path.suffix.lower() not in ('.csv','.tsv') or not blocks:
                    raise ValueError(f'p{num}: supply a locator for {file}')
                loc='L1-L'+str(len(blocks))
            if any(e['file']==file and e['loc']==loc for e in cites):return
            quote=evidence._block(blocks,loc).strip()
            if not quote:raise ValueError(f'p{num}: empty evidence {file} {loc}')
            cites.append(dict(file=file,loc=loc,quote=quote,supports=title))
        for ref in refs.split():
            if '@' in ref:
                file,loc=ref.rsplit('@',1)
                cite(file,loc)
            elif ref.lower().endswith(('.csv','.tsv')):cite(ref)
            else:cite(default,ref)
        picked=[]
        def bind_cell(m):
            parts=m[1].split('#')
            if len(parts) not in (3,4):raise ValueError(f'p{num}: use file#row key#column[#sign]')
            file,key,col=parts[:3]
            data=grid_for(file)
            hits=[(j,r) for j,r in enumerate(data[1:],2) if r[0]==key and key.strip()]
            if len(hits)!=1 or not col.strip() or col not in data[0][1:]:
                raise ValueError(f'p{num}: missing or ambiguous reference {m[1]}')
            j,r=hits[0]
            value=r[data[0].index(col)].strip()
            if not re.fullmatch(r'[+\-]?\d+(?:\.\d+)?(?:[Ee][+\-]?\d+)?',value):
                raise ValueError(f'p{num}: expected numeric cell {m[1]}')
            if len(parts)==4 and parts[3]!=('+' if Decimal(value)>0 else '-' if Decimal(value)<0 else '0'):
                raise ValueError(f'p{num}: sign changed for {m[1]}. Revisit the conclusion.')
            picked.append((file,key,col,j,value))
            return value
        def substitute(text):
            result=re.sub(r'\{\{([^{}]+)\}\}',bind_cell,text)
            if '{{' in result or '}}' in result:raise ValueError(f'p{num}: incomplete cell reference')
            return result
        title,body,notes=map(substitute,(title,body,notes))
        for c in cites:c['supports']=title
        for f,*_ in picked: cite(f)
        row=dict(role=role,title=title,claim=title,notes=notes,evidence=cites,seconds=int(seconds),
                 layout=layout_ids[slide.slide_layout.part.partname],body=[],
                 change='Authored from cited material using the corresponding sample layout.')
        if picked:row['cell_trace']=[dict(file=f,key=k,field=h,record=j,value=v) for f,k,h,j,v in picked]
        if body.startswith('@delta '):
            from source_checks import differences
            args=[x.strip() for x in body[7:].split('#')]
            if len(args)!=3 or not args[0].lower().endswith(('.csv','.tsv')):
                raise ValueError('Use @delta file#baseline#target')
            file=args[0]
            cite(file)
            grid_for(file)
            quote=next(x['quote'] for x in cites if x['file']==file and x['loc']=='L1-L'+str(len(sources[file])))
            row['difference_input']=args
            row['differences'],row['body']=differences(*args,quote)
            row['style']=dict(comparison=True,body=[22,21,20,19])
        elif body.startswith('@'):
            directive,*args=body.split(maxsplit=2)
            if directive not in ('@line','@column','@pair','@table') or len(args)!=2:
                raise ValueError(f'p{num}: use @pair FILE CAPTION, @line, @column or @table')
            file,cap=args
            cite(file)
            grid=grid_for(file)
            header=grid[0]
            data=dict(file=file,category=header[0],columns=header[1:])
            tab=dict(kind='table',data=dict(data),pt=17,caption=cap,alt=title)
            if directive=='@table':
                row['figure']=tab
            else:
                units=[re.search(r'[\(（\[]([^()（）\[\]]+)[\)）\]]$',x) for x in header[1:]]
                if not units or not all(units) or len({x[1] for x in units})!=1:
                    raise ValueError(f'p{num}: chart series need the same explicit header unit. Use --plan to select columns.')
                if directive in ('@pair','@line'):
                    try:keys=[Decimal(x[0]) for x in grid[1:] if x]
                    except ArithmeticError:raise ValueError(f'p{num}: use --plan for nonnumeric time axes')
                    if len(keys)<2 or any(not x.is_finite() for x in keys) or keys[1]<=keys[0] or len({b-a for a,b in zip(keys,keys[1:])})!=1:
                        raise ValueError(f'p{num}: line requires increasing evenly spaced keys. Use @column or --plan.')
                row['figure']=dict(kind='column' if directive=='@column' else 'line',data=data,
                                   category_title=header[0],unit=units[0][1],caption=cap,alt=title,chart_pt=15)
                if directive=='@pair':
                    tab['caption']=file
                    row['extra_figures']=[tab]
        else:
            row['body']=[x.strip() for x in body.split('~') if x.strip()]
            if not row['body']:raise ValueError(f'p{num}: empty body')
        if fit:
            row.setdefault('style',{}).update(wide=True,east_asian='Microsoft YaHei',font='Calibri',title_color='193857',body_color='213D53')
            for item in ([row['figure']] if row.get('figure') else [])+row.get('extra_figures',[]):
                item['wide']=True
                if item['kind']=='table':
                    item['pt']=16 if row.get('extra_figures') else 21
        primary=cites[0]
        row['footer']=Path(primary['file']).name+'   '+primary['loc']+'      /      {n}   ·   {N}'
        if num==len(pages):row['uncertainty']=uncertainty
        rows.append(row)
    seconds=sum(r['seconds'] for r in rows)
    if case.get('seconds',seconds)!=seconds:
        raise ValueError(f"Script totals {seconds}s; reconcile with {case['seconds']}s in case.json")
    plan=dict(template=name,case_id=case.get('case_id',case.get('id')),count=len(rows),seconds=seconds,
              slides=rows,uncertainty=uncertainty,version='authored-brief',audience=case.get('audience',''),
              style=dict(reading=True,accent_title=True,title=[31,29,27,26],body=[23,22,21,20,19],footer=[14]),
              result=dict(deck='$deck',preview='$pdf',sources='$evidence',uncertainty=uncertainty))
    starter=case.get('starter') or case.get('start')
    if starter:
        raise ValueError('Provide an explicit migration map via --plan for a starter deck')
    return plan



def _native_bar(row, grid, fragments, title, body, label, file, digest, pres, source_words):
    """Convert a single unambiguous excerpt only, preserving all PDF rows."""
    from data_link import bar_source, paper_axis
    from layout import measure
    excerpt=row.get('figure',{}).get('table')
    # Rendering uses visible claims, never a 2–4 row excerpt deduced from the spoken notes.
    text=' '.join([title,*body])
    def named(phrase):
        return [r[0] for r in grid[1:] if len(r[0])>=2 and not r[0].isdigit() and
                re.search(r'(?<![A-Za-z0-9_-])'+re.escape(r[0])+r'(?![A-Za-z0-9_-])',phrase)]
    visible=named(text)
    grounded=[k for k in named(source_words) if k in visible]
    key=grid[0][0]
    if excerpt and len(excerpt[0])==2:
        key,name=excerpt[0]
    else:
        # No guess from a coincident number or an ambiguous unit. A named indicator and
        # at least two named groups present both in the source result and on the slide are needed.
        columns=[h for h in grid[0][1:] if len(re.split(r'[（(\[]',h)[0].strip())>=2
                 and re.split(r'[（(\[]',h)[0].strip() in text]
        if len(columns)!=1 or len(grounded)<2:
            raise ValueError('need a single named measure and at least two source-supported groups')
        name=columns[0]
        j=grid[0].index(name)
        excerpt=[[key,name]]+[[r[0],r[j]] for r in grid[1:] if r[0] in grounded]
    unit,fmt=bar_source(grid,name)
    metric=re.split(r'[（(\[]',name)[0].strip()
    # A repeated number alone is insufficient to identify the intended series.
    direct=any(re.search(r'(?<![\d.+−-])'+re.escape(r[1])+r'\s*'+re.escape(unit)+r'(?![a-zA-Z%])',text)
               for r in excerpt[1:])
    if not (direct or len(metric)>=2 and metric in text):
        raise ValueError('measure or unit not identified on slide')
    W,H=pres.slide_width/12700,pres.slide_height/12700
    box=[.05*W,.23*H,.376*W,.62*H]
    chart=[.448*W,.216*H,.502*W,.661*H]
    if measure(body,box,19,True)>box[3] or chart[3] < 86+24*(len(grid)-1) or chart[2]<325:
        raise ValueError('insufficient room for text and all labels')
    caption=label+'    '+name+'    ·    全部组别'
    data=dict(file=file,sha256=digest,pdf_table=fragments[0]['number'],category=key,columns=[name])
    fig=dict(kind='bar',data=data,category_title=key,unit=unit,caption=caption,alt=title,
             chart_pt=15 if len(grid)<=7 else 13,numeric_format=fmt,min=0,wide=True)
    lo,hi=paper_axis(grid,name)
    if lo<0:
        if chart[2]<385 or max(len(v[0]) for v in grid[1:])>12:
            raise ValueError('not enough room for signed labels')
        fig.update(min=lo,max=hi)
    # Only mark names literally visible on the slide. Keep all groups, source order and zero.
    focus=grounded if len(grounded)>=2 else visible
    if 0<len(focus)<len(grid)-1:
        fig['paper_focus']=focus
        fig['caption']=label+'   '+name+'   ·   深色标出主要结果组'
    row.update(figure=fig, boxes=dict(body=box,figure=chart),panel_grid=False)
    j=grid[0].index(name)
    return dict(status='bar',source=data,unit=unit,named_on_slide=visible,source_groups=grounded,highlight=fig.get('paper_focus',[]),axis=[lo,hi],rows=[[r[0],r[j]] for r in grid[1:]],
                fragments=[dict(loc=t['loc'],region=t['region']) for t in fragments])


def table_request(root,work,docs,explicit):
    """Resolve a table only from a direct instruction or a structured ID. Never rank by size."""
    import media,unicodedata
    root=root.resolve()
    task=root/'task.md'
    cfg=_load(root/'case.json')
    report=dict(status='checking',explicit=explicit,requests=[],ignored=[],candidates={})
    for page in docs.values():
        for t in page['regions']:
            if t['kind']!='table':continue
            ident=t.get('number') or 'unlabelled'
            report['candidates'].setdefault(ident,[]).append(dict(page=t['loc'],region=t['region'],
                 caption=t.get('caption',''),columns=t['grid'][0],records=len(t['grid'])-1))
    def fail(message):
        report.update(status='blocked',reason=message)
        _write(work/'task-table.json',report)
        raise ValueError(message+' See task-table.json. Check task and provide --table-id without auto selection.')
    fmt=r'[Ss]?\d+[a-zA-Z]?'
    def use(v,source):
        v=str(v).upper().strip()
        if not re.fullmatch(fmt,v):fail('Use a single numeric table identifier.')
        report['requests'].append(dict(number=v,source=source))
    def caption_match(title,source,negated=False):
        norm=lambda x:re.sub(r'\s+','',unicodedata.normalize('NFKC',x)).casefold()
        candidates=[]
        for page in docs.values():
            for p in page['regions']:
                if p['kind']!='table' or not p['number'] or p['continuation']:continue
                body=re.sub(r'^(?:表|table)\s*[sS]?\d+[a-z]?(?![a-z0-9])[\s.:：、—-]*','',p['caption'],flags=re.I)
                if norm(body)==norm(title):candidates.append((p['number'],p['loc'],p['region']))
        report.setdefault('caption_matches',[]).append(dict(title=title,source=source,negated=negated,matches=candidates))
        if not norm(title) or len(candidates)!=1:fail('Need exactly one full caption match.')
        if negated:report['ignored'].append(candidates[0][0])
        else:use(candidates[0][0],source)
    if explicit is not None:use(explicit,'--table-id')
    if cfg.get('table_caption'):caption_match(cfg['table_caption'],'case.json/table_caption')
    if cfg.get('table_id') is not None:use(cfg['table_id'],'case.json')
    if task.exists():
        raw=unicodedata.normalize('NFKC',media.source(root,'task.md').read_text('utf-8-sig'))
        for line_no,line in enumerate(raw.splitlines(),1):
            for piece in re.split(r'[。！？;\n]|(?<=[a-zA-Z0-9])\.(?=\s|$)',line):
                titles=list(re.finditer(r'(?i)(?:表题|表名|table\s+(?:title|caption))\s*(?:为|是|[:=]|is)?\s*[《"“]([^》"”\n]+)[》"”]',piece))
                if titles:
                    neg=bool(re.search(r'(?i)忽略|排除|不选|不使用|不要|禁止|不应|无需|不用|\b(?:not|ignore|skip|omit|avoid|except|exclude)\b',piece))
                    if not neg and not re.search(r'(?i)合并|使用|整理|展示|选取|提取|保留|重建|目标|\b(?:use|select|combine|include|show|extract)\b',piece):
                        fail('Caption reference without a clear instruction.')
                    for m in titles:caption_match(m[1],'task.md#L'+str(line_no),neg)
                    for m in reversed(titles):piece=piece[:m.start()]+piece[m.end():]
                    if neg and re.search(r'(?i)(?:表|table)\s*[sS]?\d+',piece):fail('Mixed caption and number exclusions need review.')
                hits=list(re.finditer(r'(?i)(?:表格?|(?<![a-z])tables?)\s*('+fmt+r')(?![0-9a-z])',piece))
                if not hits:continue
                if re.search(r'(?i)不要|不使用|忽略|排除|不选|无需|不含|不可|禁止|舍弃|不应|\b(?:ignore|skip|exclude|not|except|omit|avoid)\b',piece):
                    if len(hits)>1:fail('Mixed positive and negative instructions in one clause.')
                    report['ignored'].append(hits[0][1].upper())
                    continue
                if not re.search(r'(?i)合并|保留|按|使用|提取|重建|整理|复现|展示|绘制|选取|选用|引用|比较|汇报|制作|还原|目标表|\b(?:select|use|show|combine|extract|reproduce|merge|plot|include)\b',piece):
                    fail('Table mention without a clear action.')
                for hit in hits:
                    tail=piece[hit.end():]
                    if re.match(r'(?i)\s*(?:[.、,/\-–—~和与及到至]|and\b|or\b)\s*[sS]?\d',tail):
                        fail('Table ranges and combined IDs need review.')
                    use(hit[1],'task.md#L'+str(line_no))
    if not report['requests'] and len(report['candidates'])==1 and 'unlabelled' not in report['candidates']:
        use(next(iter(report['candidates'])),'single numbered table')
    requested={r['number'] for r in report['requests']}
    if len(requested)!=1:fail('One unambiguous target table is required.')
    selected=next(iter(requested))
    if selected in report['ignored']:fail('The requested table is also excluded.')
    if selected not in report['candidates']:fail('Target table missing from PDF.')
    import scholar
    try:grid,fragments=scholar.journal_table(docs,selected)
    except ValueError as exc:fail(str(exc))
    report.update(status='resolved',selected=selected,rows=len(grid)-1,pages=[t['loc'] for t in fragments])
    _write(work/'task-table.json',report)
    return selected


def journal(root, work, file, number=None, edit=None, native_bars=False, claim_check=False, task_table=False, theme_fit=False, speaker=False):
    """Prepare an extractive draft or expand an explicitly edited outline against the same PDF."""
    import scholar,template,media,evidence
    root=root.resolve()
    case=scholar.constraints(_load(root/'case.json'))
    if any(case.get(k) for k in ('locked_pages','protected_pages','starter','start')) or 'allowed_pages' in case:
        raise ValueError('Use in-place editing or a migration plan for protected or existing decks')
    path=media.source(root,file)
    if path.suffix.lower()!='.pdf':raise ValueError('Specify a relative PDF filename')
    docs=scholar.journal_regions(path)
    _write(work/'regions.json',docs)
    if task_table:
        if 'table' in case.get('roles',['table']):number=table_request(root,work,docs,number)
        elif number or case.get('table_id') or case.get('table_caption'):
            raise ValueError('No table role assigned. Use an explicit page map.')
    buckets=scholar.journal_sections(docs)
    name=_template(root,case)
    pres=template.open_deck(media.source(root,name))
    palette={}
    if theme_fit:
        report=dict(schema='theme-fit/v1',template=name,template_sha256=media.digest(media.source(root,name)))
        try:
            if any(case.get(k) for k in ('preserve_format','strict_style','preserve_typography','preserve_colors')):
                raise ValueError('Template style is locked. Use a reviewed plan.')
            palette=template.journal_palette(pres,report)
        except Exception as exc:
            report.update(status='unsupported',error=str(exc))
            raise
        finally:
            _write(work/'theme-fit.json',report)
    ids={lay.part.partname:i for i,lay in enumerate(l for m in pres.slide_masters for l in m.slide_layouts)}
    roles=case.get('roles') or ['question','methods','table','results','discussion','limits']
    if len(roles)!=len(pres.slides) or len(roles)!=case.get('slide_count',len(roles)):
        raise ValueError('Use --plan to map template slides and explicit roles')
    if roles.count('table')>1:raise ValueError('Use --plan to assign multiple distinct tables')
    total=case.get('seconds',len(roles)*35)
    if type(total)!=int or total<len(roles):raise ValueError('Supply a positive time budget in whole seconds')
    names={'question':'研究问题','methods':'研究设计','table':'原始数据','results':'主要发现','secondary':'次要发现','discussion':'解释与验证','limits':'研究边界','conclusion':'结论'}
    bridges={'question':'先明确要回答的问题。','methods':'为理解结果，先看比较条件。','results':'回到研究问题，先看主要发现。','secondary':'再看另一个指标。','discussion':'这些观察可以支持怎样的解释？','limits':'最后，需要限定结论的适用范围。','conclusion':'综合以上证据。'}
    if 'table' in roles:
        grid,fragments=scholar.journal_table(docs,number)
        label=re.match(r'(?:表|table)\s*[sS]?\d+[a-z]?',fragments[0]['caption'],re.I)[0]
        if len(grid)>10 or len(grid[0])>7:raise ValueError('Split this large table over slides with a reviewed --plan')
    else:
        grid,fragments=[],[]
    custom=[]
    if edit:
        custom=[line.split('|') for line in edit.read_text('utf-8-sig').splitlines() if line.strip()]
        if len(custom)!=len(roles) or any(len(a)!=3 or not all(w.strip() for w in a) for a in custom):
            raise ValueError('One title|body~detail|notes line per page, @table for native table')
    outline=[]
    bars=[]
    if native_bars and (case.get('preserve_figures') or case.get('allow_redraw') is False or case.get('native_charts') is False):
        native_bars=False
        _write(work/'native-bars.json',dict(status='disabled',pages=[],reason='source forbids redraw'))
    if native_bars:
        digest=media.digest(path)
    def located(p,quote):
        return dict(file=file,loc=p['loc'],quote=quote,region=p['region'])
    rows=[]
    def shorten(s):
        return s.strip().rstrip('。.!；;')
    for n,(role,example) in enumerate(zip(roles,pres.slides),1):
        if role not in names:raise ValueError('Review unsupported section '+role)
        row=dict(role=role,layout=ids[example.slide_layout.part.partname],seconds=total//len(roles)+int(n<=total%len(roles)),
                 change='Rebuilt from page-local PDF regions in original example layout.',section=names[role])
        if role=='table':
            title=label+'  '+grid[0][0]+'与'+'、'.join(re.split(r'[（(\[]',x)[0] for x in grid[0][1:4])
            body=['@table']
            notes='请先看行名，再按列比较'+ '、'.join(grid[0][1:])+'。各页沿用同一组表头，表中保留各行原始读数。'
            refs=[located(t,t['text']) for t in fragments]
            row.update(journal_table=dict(file=file,number=fragments[0]['number']),
                       figure=dict(kind='table',table=grid,pt=19 if len(grid)<=7 and len(grid[0])<=4 else 16,wide=True,
                                   caption=label+'    '+file+'   '+' · '.join(t['loc'] for t in fragments),alt=title))
        else:
            items=buckets.get(role,[])
            if not items:raise ValueError(f'No supported section for {role}. Inspect regions.json and provide a reviewed --plan')
            def score(z):
                text=z[0]
                return (2 if re.search(r'\d|[？?]|未|不能|无法|下一步|建议|不等|统一|[Ll]imit',text) else 0)+(1 if len(text)<55 else -1)
            picked=sorted(sorted(range(len(items)),key=lambda i:-score(items[i]))[:3])
            facts=[items[i] for i in picked]
            refs=[located(p,s) for s,p in facts]
            lines=[shorten(s) for s,p in facts]
            title=lines[0]
            body=lines[1:]
            if len(title)>31 or not body:
                clauses=re.split(r'[，；]|, (?=[A-Za-z])',title,maxsplit=1)
                if len(clauses)==2 and len(clauses[0])>=6 and len(clauses[1])>=5 and not re.search(r'不能|未能|没有|尚未',clauses[0]):
                    title=clauses[0]
                    body.insert(0,clauses[1])
            if not body:
                title=names[role]
                body=lines
            if role in ('results','secondary') and 'table' in roles:
                # Only show source rows explicitly named by a finding. Keep the table scale.
                text=' '.join(lines)
                keys=[r for r in grid[1:] if len(r[0])>=2 and not r[0].isdigit() and
                      re.search(r'(?<![A-Za-z0-9_-])'+re.escape(r[0])+r'(?![A-Za-z0-9_-])',text)]
                if 2<=len(keys)<=3 and len(body)<=2:
                    hits=[]
                    for idx,head in enumerate(grid[0][1:],1):
                        base=re.split(r'[(（\[]',head)[0]
                        if base in text and len(base)>1:hits.append(idx)
                    if len(hits)==1:
                        col=hits[0]
                        detail=grid[0][col]+'    '+'，  '.join(r[0]+'  '+r[col] for r in keys)
                        if len(detail)<62:
                            body.append(detail)
                            refs.extend(located(t,t['text']) for t in fragments)
            if len(body)==1 and len(body[0])>13:
                pieces=re.split(r'[；，]',body[0],maxsplit=1)
                if len(pieces)==2 and min(map(len,pieces))>=6 and not re.search(r'尽管|虽|如果|若|除非|只要|不是|不仅|没有|不但',pieces[0]):
                    body=pieces
            if len(title)>52 or any(len(v)>110 for v in body):
                raise ValueError('Long passage, condense the located evidence via a reviewed --plan.')
            notes=bridges[role]+''.join(s if re.search(r'[。！？.!?]$',s) else s+'。' for s,p in facts)
        if custom:
            title,words,notes=(x.strip() for x in custom[n-1])
            body=[x.strip() for x in words.split('~')]
            if (role=='table')!=(body==['@table']) or not all(body):raise ValueError('Keep @table on its original page')
        corpus=' '.join([title,*body,notes])
        if role!='table' and 'table' in roles:
            key_pattern=lambda x:len(x)>=2 and not x.isdigit() and re.search(
                r'(?<![A-Za-z0-9_-])'+re.escape(x)+r'(?![A-Za-z0-9_-])',corpus)
            for t in fragments:
                if role not in ('results','secondary') and not any(key_pattern(r[0]) for r in t['grid'][1:]):
                    continue
                if not any(e['loc']==t['loc'] and e['region']==t['region'] for e in refs):
                    refs.append(located(t,t['text']))
        if role in ('results','secondary') and 'table' in roles:
            # Link only named groups. Preserve original row order and exact column labels.
            picked_rows=[r for r in grid[1:] if key_pattern(r[0])]
            score=[]
            for col,h in enumerate(grid[0][1:],1):
                base=re.split(r'[（(\[]',h)[0]
                m=re.search(r'[(（\[]([^()（）\[\]]+)',h)
                words=' '.join([title,*body])
                count=sum(1 for v in set(r[col] for r in picked_rows) if re.search(r'(?<![A-Za-z0-9.+-])'+re.escape(v)+r'(?![\d.])',words))
                score.append((count*3+(2 if len(base)>=2 and base in title else 0)+(1 if m and m[1] in title else 0),col))
            score.sort(reverse=True)
            if score and 2<=len(picked_rows)<=4 and score[0][0]>=3 and len(''.join(body))<=96:
                col=score[0][1]
                cols=sorted(j for val,j in score if val==score[0][0])
                small=[[r[0]]+[r[j] for j in cols] for r in [grid[0],*picked_rows]]
                if len(cols)<=2 and max(len(v) for r in small for v in r)<=16:
                    W,H=pres.slide_width/12700,pres.slide_height/12700
                    cut=.505 if len(cols)==2 else .604
                    row.update(figure=dict(kind='table',table=small,pt=16 if len(cols)==2 else 18,wide=True,caption=label+'   原始读数',alt=title),
                               boxes=dict(body=[.05*W,.235*H,(cut-.09)*W,.58*H],figure=[cut*W,.275*H,(.95-cut)*W,.52*H]),panel_grid=False)
                    if not custom and len(body)>1 and body[-1].startswith(grid[0][col]+'    '):body.pop()
        if native_bars and role in ('results','secondary'):
            try:
                if 'table' not in roles:raise ValueError('no full table page')
                decision=_native_bar(row,grid,fragments,title,body,label,file,digest,pres,' '.join(s for s,p in facts))
            except ValueError as exc:
                decision=dict(status='fallback',reason=str(exc))
            bars.append(dict(page=n,role=role,**decision))
        for r in refs:r['supports']=title
        outline.append('|'.join([title,'~'.join(body),notes]))
        row.update(title=title,claim=title,notes=notes,evidence=refs,body=[] if role=='table' else body,
                   footer=file+'    '+' · '.join(sorted({e['loc'] for e in refs},key=lambda z:int(z[1:])))+'     /     {n}   ·   {N}')
        rows.append(row)
    uncertainty=' '.join(s for s,p in buckets.get('limits',[])[:2])
    if not uncertainty:raise ValueError('Source limits required. Review PDF boundaries.')
    work.mkdir(parents=True,exist_ok=True)
    (work/'outline.txt').write_text('\n'.join(outline),encoding='utf8')
    if native_bars:
        _write(work/'native-bars.json',dict(file=file,sha256=digest,pages=bars))
    if speaker:
        speaker_flow(dict(slides=rows,seconds=total),work,bool(custom),grounded=True)
    if claim_check:
        from source_checks import journal_claims
        report=journal_claims(rows,file,grid,fragments,whole=True)
        # Cite all comparison rows for ranks, including an omitted competitor on a later page.
        for row in rows:
            if grid:row['claim_basis']=dict(file=file,number=fragments[0]['number'])
        for c in report['checks']:
            if c['status']!='verified':continue
            row=rows[c['slide']-1]
            refs=row['evidence']
            need={(x['loc'],x['region']) for x in c.get('cells',[])}
            got={(x['loc'],x.get('region')) for x in refs}
            for p in fragments:
                key=(p['loc'],p['region'])
                if key in need and key not in got:
                    ref=located(p,p['text']);ref['supports']=c['original'];refs.append(ref)
            row['footer']=file+'    '+' · '.join(sorted({r['loc'] for r in refs},key=lambda x:int(x[1:])))+'     /     {n}   ·   {N}' 
        # Expand a confirmed shared unit only in the internal measurement scan.
        for c in report['checks']:
            if (c['status']=='verified' and c['rule']=='ordered_values' and
                c.get('unit') and 2<=len(c.get('displayed',[]))<=9):
                rows[c['slide']-1].setdefault('verified_pairs',[]).append(
                    dict(text=c['text'],values=c['displayed'],unit=c['unit']))
        dest=work/'claim-check.json'
        _write(dest,report)
        print('Claim check:',report['status'],report['counts'],dest,file=sys.stderr)
        if report['status']=='blocked':
            first=next(c for c in report['checks'] if c['status']=='contradiction')
            raise ValueError(f"Table claim contradiction on slide {first['slide']} {first['field']}: "
                             f"{first['text']} ({first['reason']}). Inspect {dest}")
    return dict(template=name,case_id=case.get('case_id',case.get('id')),count=len(rows),slides=rows,seconds=total,
                draft_only=not bool(custom),uncertainty=uncertainty,version='journal',audience=case.get('audience',''),
                style=dict(reading=True,wide=True,journal=True,east_asian='Microsoft YaHei',font='Calibri',
                           title_color='14354B',body_color='183449',title=[31,29,27,26],body=[23,22,21,20,19],footer=[14]) | palette,
                result=dict(deck='$deck',preview='$pdf',sources='$evidence',uncertainty=uncertainty))



def speaker_flow(plan, work, edited=False, grounded=False):
    """Budget for reading a table and explaining evidence, with no invented interpretations."""
    from narrative import _estimate_seconds
    from math import ceil
    rows=plan['slides']
    seconds=plan['seconds']
    cues={'question':'接下来明确要回答的问题。','methods':'接下来先看比较条件，哪些记录可以放在一起看？',
          'table':'接下来请看原表，先认清行名和单位。','results':'接下来回到研究问题，看记录支持什么判断。',
          'secondary':'接下来换一个指标，核对同一组的另一项读数。','discussion':'接下来要区分观察到的差异和可能的解释。',
          'limits':'最后，哪些情况还需要补测？','conclusion':'最后把结论放回本次研究的范围。'}
    pages=[]
    for i,r in enumerate(rows):
        role=r['role']
        table=r.get('figure',{}).get('table') or []
        readings=[]
        if not edited:
            if i and role!='table':
                # The previous slide already introduces this section.
                r['notes']=re.sub(r'^(?:为理解结果，先看比较条件。|回到研究问题，先看主要发现。|再看另一个指标。|这些观察可以支持怎样的解释？|最后，需要限定结论的适用范围。|综合以上证据。)','',r['notes'])
            # Keep the findings verbatim. For the table choose examples mentioned on result pages.
            if role=='table' and table and len(table[0])>=2:
                text=' '.join(' '.join([s['title'],*s['body']]) for s in rows if s['role'] in ('results','secondary'))
                examples=[a for a in table[1:] if a[0] and re.search(
                    r'(?<![A-Za-z0-9_-])'+re.escape(a[0])+r'(?![A-Za-z0-9_-])',text)]
                if len(examples)<2:examples=table[1:3]
                head=table[0]
                metrics=[j for j,h in enumerate(head[1:],1) if re.split('[（(]',h)[0] in text]
                j=metrics[0] if len(metrics)==1 else 1
                for a in examples[:2]:
                    if len(a[0])<=18 and re.fullmatch(r'[+\-−]?\d+(?:\.\d+)?',a[j]):
                        readings.append(dict(key=a[0],field=head[j],value=a[j],source_row=table.index(a)+1))
                if len(readings)==2:
                    r['notes']='请沿着“'+head[j]+'”这一列往下看。'+'。'.join(
                        v['key']+' 这一行的读数为 '+v['value'] for v in readings)+'。再沿这两行横向核对其他记录，单位以每一列的表头为准。'
                    if grounded:
                        # Name the field for each reading, and keep the exact column unit.
                        label=head[j]
                        match=re.fullmatch(r'(.+?)[(（\[]([^()（）\[\]]+)[)）\]]',label)
                        metric,unit=(match[1],match[2]) if match else (label,'')
                        if sum(re.split(r'[（(\[]',h)[0]==metric for h in head[1:])!=1:
                            metric,unit=label,''
                        lines=[v['key']+' 的'+metric+'为 '+v['value']+(' '+unit if unit else '') for v in readings]
                        r['notes']='请看表中“'+label+'”这一列。'+'。'.join(lines)+'。核对两行的组名和读数，再看同一行的其他记录。'
            if i+1<len(rows):
                r['transition']=cues[rows[i+1]['role']]
                r['notes']+=r['transition']
        speech=ceil(_estimate_seconds(r['notes']))
        visual=min(22,2+len(table)*2) if table else (6 if role in ('results','secondary','discussion') else 3)
        pages.append(dict(page=i+1,role=role,spoken=speech,inspection=visual,weight=max(1,speech+visual),
                          readings=readings,transition=r.get('transition','')))
    weight=sum(p['weight'] for p in pages)
    info=dict(total=seconds,estimated_minimum=weight,edited_notes_preserved=edited,pages=pages,
              status='tight' if weight>seconds else 'rehearse')
    if seconds<sum(p['spoken'] for p in pages):
        info['status']='blocked'
        _write(work/'speaker-flow.json',info)
        raise ValueError('Speech exceeds available time. Shorten the script or confirm a larger time budget.')
    # Integer largest-remainder apportionment with a speech floor.
    floor='spoken' if weight>seconds else 'weight'
    spare=seconds-sum(p[floor] for p in pages)
    shares=[divmod(spare*p['weight'],weight) for p in pages]
    winners=sorted(range(len(rows)),key=lambda j:-shares[j][1])[:spare-sum(u for u,v in shares)]
    for i,(r,p) in enumerate(zip(rows,pages)):
        r['seconds']=p['seconds']=p[floor]+shares[i][0]+int(i in winners)
        p['pause_and_discussion']=p['seconds']-p['spoken']
    assert sum(p['seconds'] for p in pages)==seconds
    _write(work/'speaker-flow.json',info)
    if not edited:
        (work/'outline.txt').write_text('\n'.join('|'.join([r['title'],'~'.join(r['body']) or '@table',r['notes']]) for r in rows),encoding='utf8')
    return plan



def prepare_paper(a):
    """In the absence of a manifest, stage only the specified new-deck inputs outside the source tree."""
    import media,shutil,template
    src=a.root.resolve()
    if (src/'case.json').exists():
        if a.case_id or a.seconds is not None or a.roles:
            raise ValueError('Existing case.json takes precedence. Omit --case-id, --seconds and --roles.')
        return src
    if not (a.case_id and a.case_id.strip() and a.seconds and a.seconds>0):
        raise ValueError('No case.json. For a new deck supply --case-id ID and --seconds N from the brief.')
    if Path(a.journal).is_absolute() or '..' in Path(a.journal).parts:
        raise ValueError('Use a relative journal path.')
    pdf=media.source(src,a.journal)
    if pdf.suffix.lower()!='.pdf':raise ValueError('Expected a text PDF.')
    name=_template(src,{})
    tpl=media.source(src,name)
    if sum(1 for p in src.rglob('*') if p.is_file() and p.suffix.lower() in ('.pptx','.potx','.pptm','.ppt','.potm'))!=1:
        raise ValueError('For multiple or protected decks use the original case and a reviewed plan.')
    roles=[x.strip() for x in a.roles.split(',')] if a.roles else ['question','methods','table','results','discussion','limits']
    if len(roles)!=len(template.open_deck(tpl).slides):
        raise ValueError('Use --roles with one explicit role per template slide.')
    dest=a.work.resolve()/'prepared'
    dest.mkdir(parents=True,exist_ok=False)
    hashes={}
    for n in [a.journal,name]+(['task.md'] if (src/'task.md').is_file() else []):
        p=media.source(src,n)
        q=dest/n
        q.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,q)
        hashes[n]=media.digest(p)
        if hashes[n]!=media.digest(q):raise ValueError('Input changed while preparing the case.')
    _write(dest/'case.json',dict(case_id=a.case_id,template=name,roles=roles,slide_count=len(roles),seconds=a.seconds,
                output_contract=dict(deck='file',preview='file',sources='array',uncertainty='string')))
    _write(a.work/'prepared-input.json',dict(original=str(src),review_root=str(dest),sha256=hashes,roles=roles,seconds=a.seconds))
    return dest


def review_index(a,plan):
    """Small, auditable navigation aid. Never assert that human review was done."""
    def optional(name):
        f=a.work/(name+'.json')
        return _load(f) if f.is_file() else {}
    checks=optional('claim-check').get('checks',[])
    bars=optional('native-bars')
    table=optional('task-table')
    theme=optional('theme-fit')
    entries=[]
    for i,r in enumerate(plan['slides'],1):
        entries.append(dict(page=i,role=r['role'],title=r['title'],seconds=r['seconds'],
            locations=[dict(file=v['file'],loc=v['loc'],region=v.get('region')) for v in r['evidence']],
            graphic=r.get('figure',{}).get('kind'),chart_decision=next((z for z in bars.get('pages',[]) if z['page']==i),None),
            claims=[dict(text=c['text'],field=c['field'],status=c['status'],reason=c.get('reason','')) for c in checks if c['slide']==i]))
    _write(a.work/'review-index.json',dict(case_id=plan['case_id'],review_root=str(a.root.resolve()),source_table=table.get('selected'),
         table_pages=table.get('pages',[]),theme=theme.get('palette'),claim_status=optional('claim-check').get('status'),
         timing=optional('speaker-flow').get('status'),needs_visual_review=True,slides=entries))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--plan", type=Path)
    p.add_argument("--journal", help="relative text PDF path for section and table reconstruction")
    p.add_argument("--theme-fit", action="store_true", help="fit --journal colors to one light template theme")
    p.add_argument("--native-bars", action="store_true", help="chart unambiguous PDF result excerpts with all source groups")
    p.add_argument("--table-id", help="requested source table number, without prefix")
    p.add_argument("--edit",type=Path,help="reviewed outline for --journal")
    p.add_argument("--claim-check", action="store_true",
                   help="check explicit Chinese result statements against the full numbered PDF table before production")
    p.add_argument("--extract-only",action="store_true",help="stop after extracting PDF regions and writing outline")
    p.add_argument("--brief", type=Path, help="expand an authored five-field script and produce a review copy")
    p.add_argument("--bindings", type=Path, help="auto-plan page to CSV mapping JSON")
    p.add_argument("--auto-plan", action="store_true", help="generate and run a conservative evidence-located draft")
    p.add_argument("--pdf", type=Path, help="optional supplied real PDF for build/check mode")
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument('--speaker-flow',action='store_true',help='budget speaking and reading time for --journal')
    p.add_argument('--task-table',action='store_true',help='resolve one table from task.md or case.json table_id')
    p.add_argument('--case-id',help='new deck ID, available only for a paper without case.json')
    p.add_argument('--seconds',type=int,help='total integer seconds for a paper without case.json')
    p.add_argument('--roles',help='comma-separated slide roles for a paper without case.json')
    p.add_argument('--study','--integrated',action='store_true',help='select table, bind claims, create native charts, apply theme and pace notes')
    a = p.parse_args(argv)
    if (a.case_id or a.seconds is not None or a.roles) and not a.study:p.error('new-deck options require --integrated')
    if a.study:
        if not a.journal:p.error('use --study with --journal')
        if any(path.exists() and any(path.iterdir()) for path in (a.work,a.out)):p.error('use new work and output directories')
        if a.out.resolve().is_relative_to(a.root.resolve()) or a.out.resolve().is_relative_to(a.work.resolve()):p.error('separate source, work and output directories')
        a.native_bars=a.claim_check=a.task_table=a.theme_fit=a.speaker_flow=True
    if (a.edit or a.table_id or a.extract_only or a.native_bars or a.claim_check or a.task_table or a.theme_fit or a.speaker_flow) and not a.journal:p.error("provide --journal SOURCE.pdf")
    if a.journal and (a.auto_plan or a.plan or a.brief or a.bindings):p.error("choose a single planning mode")
    if a.work.resolve().is_relative_to(a.root.resolve()) or a.work.resolve().is_relative_to(a.out.resolve()):
        p.error("work must be outside input and output")
    if a.plan and (a.auto_plan or a.bindings):
        p.error("choose a reviewed plan or auto-plan with optional bindings")
    if a.bindings and not a.auto_plan:
        p.error("--bindings requires --auto-plan")
    if a.brief and (a.plan or a.auto_plan or a.bindings):
        p.error("--brief cannot be combined with another planning mode")
    try:
        if a.journal:
            a.plan=a.work/'journal.json'
            if a.plan.exists():raise ValueError('Use a new work directory for each revision')
            if a.claim_check and (a.work/'claim-check.json').exists():raise ValueError('Use a fresh directory for claim checks')
            if a.study:a.root=prepare_paper(a)
            draft=journal(a.root,a.work,a.journal,a.table_id,a.edit,a.native_bars,a.claim_check,a.task_table,a.theme_fit,a.speaker_flow)
            if a.study:review_index(a,draft)
            _write(a.plan,draft)
            if a.extract_only:
                print('Review',a.work/'regions.json',a.work/'outline.txt')
                return 0
        if a.brief:
            a.plan=a.work/'authored.json'
            if a.plan.exists():raise ValueError("Use a new work directory for each revision")
            _write(a.plan,compile_brief(a.root,a.brief))
        report, rc = run(a.root, a.work, a.out, a.plan, a.auto_plan, a.pdf, a.timeout, _load(a.bindings) if a.bindings else None)
        if a.journal and not a.edit and not rc:
            report['next_actions']=['Review regions and edit work/outline.txt. Rebuild with --journal and --edit in new directories.']
        if a.journal and a.native_bars and (a.work/'native-bars.json').is_file():
            missing=[v for v in _load(a.work/'native-bars.json').get('pages',[]) if v.get('status')=='fallback']
            if missing:
                report['native_chart_fallbacks']=missing
                report.setdefault('next_actions',[]).extend('Page '+str(v['page'])+': chart not created. '+v['reason']+'. Review the task before finalizing.' for v in missing)
        if (a.brief or a.journal) and rc and report.get('producer'):
            report['error']=report['producer']['issues'][:6]
    except Exception as exc:
        report = dict(schema="workflow-report/v1", status="failed", error=f"{type(exc).__name__}: {exc}")
        rc = 2
    # A failed runtime is a result too. Never replace an existing output or invent missing artifacts.
    if rc and a.study and not a.extract_only and not (a.out/'result.json').exists():
        try:
            from output_rules import required
            meta=_load(a.root/'case.json')
            missing=required(meta.get('output_contract',{}))
            reason=report.get('error') or report.get('next_actions') or 'See workflow-report.json'
            fail={key:None for key in missing}
            fail.update(case_id=meta.get('case_id',meta.get('id')),status='failed',
                        sources=[],uncertainty='Generation failed. '+str(reason))
            report['unfulfilled_fields']=[k for k in missing if fail.get(k) is None]
            _write(a.out/'result.json',fail)
        except Exception as ex:
            report['failure_record_error']=str(ex)
    _write(a.work/"workflow-report.json", report)
    print(json.dumps(dict(status=report.get("status"), stages={k: v.get("rc") for k, v in report.get("stages", {}).items()},
                          next_actions=report.get("next_actions", []), error=report.get("error")), ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
