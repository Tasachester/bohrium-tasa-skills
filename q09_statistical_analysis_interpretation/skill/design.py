"""Check the declared design and dictionary against original files before computing estimates."""
import csv, re, math
from pathlib import Path
from decimal import Decimal
from collections import Counter
from handoff import read, dump, need, sha, inside
from records import table, clean, save

def known(v):
    return isinstance(v,str) and v.strip().casefold() not in ("","?","unknown","tbd","待确认","未知","不明","na","n/a")

def margins(cfg,task):
    extra=cfg.get("extensions",{}).get("E",cfg.get("extension",{}))
    problems=[]
    for group in (cfg.get("equivalence_margins",{}),extra.get("equivalence",{}) if isinstance(extra,dict) else {}):
        for outcome,s in group.items():
            try:
                val=s.get("delta",s.get("value"))
                quote=s.get("quote",s.get("source",""))
                unit=s["unit"]
                lines=[line for line in re.split(r"[。\n]",task) if re.search(r"等效|equivalen",line,re.I)]
                number=r"(?<![\d.])"+re.escape(format(Decimal(str(val)).normalize(),"f"))+r"(?:\.0+)?\s*"+re.escape(unit)+r"(?![a-zA-Z])"
                valid=any(re.search(number,line)
                          and ((quote.rstrip("。") in task and line.strip() in quote and outcome in line)
                               or ("study" not in cfg and len({c["y"] for c in cfg.get("tests",[])})==1 and
                                   re.search(r"等效界值(?:为|是)?\s*±?\s*"+number,line)))
                          and re.search(r"预设|预定|事先|prespecif|pre.?set|容差|允许",line,re.I)
                          and not re.search(r"不做|禁止|未预设|不设|未给|不得|事后|post.?hoc|not prespecif",line,re.I) for line in lines)
                if not (known(quote) and known(unit) and isinstance(val,(int,float)) and not isinstance(val,bool) and math.isfinite(val) and val>0
                        and valid):
                    problems.append(outcome)
            except (TypeError,KeyError,ValueError,ArithmeticError,AttributeError):
                problems.append(outcome)
    return problems

def audit(cfg,root):
    from stages import originals
    from decisions import expanded
    tests=expanded(cfg)
    plan=cfg.get("study")
    task=inside(root,"task.md").read_text(encoding="utf-8-sig") if (root/"task.md").is_file() else ""
    result=dict(stage="before_estimation",inputs=originals(cfg,root),basis=cfg["basis"],status="ready",
                plan=plan,tests=tests,alpha=cfg.get("alpha",.05),adjust=cfg.get("adjust","holm"),
                missing_margin_evidence=margins(cfg,task),checks=[],issues=[])
    def issue(code,why,rows=()):
        result["issues"].append(dict(code=code,reason=why,source_rows=list(rows)))
        result["status"]="blocked"
    if not plan:
        result["mode"]="legacy_recipe"
        if tests and ((root/"dictionary.json").is_file() or "study" in cfg):
            issue("meaning","发现结构化字典或空计划，请先据原件填写 study 的设计、字段和组序。")
        for t in tests:
            if not known(t.get("design")) or not known(t.get("unit")):
                issue("unit","请补充观测单位、研究设计及结局量纲。")
        return result
    result["mode"]="documented"
    try:
        for key in ("quote","policy"):
            if not known(plan.get(key)) or plan[key] not in task:
                issue("source","请在 task.md 中定位设计原句和预先声明的分析口径。")
        if "dictionary" in plan:
            need(plan["dictionary"] in cfg.get("references",[]),"请在 references 登记字典来源")
            d=read(inside(root,plan["dictionary"]))
        else:
            d=plan["definition"]
            need(known(plan.get("source")) and plan["source"] in cfg.get("references",[]),"手录字段说明须给出 references 内的原始字典")
        result["dictionary"]=d
        kind=d["structure"]
        if kind not in ("independent","paired"):
            issue("cluster","重复多时点、聚类或其他依赖结构不能直接套两组检验。请提供簇键、时点、相关结构和适用的模型。")
            return result
        uid,group,levels=d["id"],d["group"],d["levels"]
        if not known(d.get("unit_of_analysis")) or not known(uid) or uid==group:
            issue("independent","请明确相互独立的观测单位和唯一编号字段。")
        if not known(group) or len(levels)!=2 or len(set(levels))!=2 or any(not known(d.get("labels",{}).get(k)) for k in levels):
            issue("group","请提供两组编码的含义及预先规定的比较方向。")
        if cfg.get("melt") or cfg.get("filter_in"):
            issue("population","严格模式需先提交目标总体的长表及筛选依据，不在核查后另行筛选或重塑。")
        if [c["y"] for c in tests]!=d["outcomes"] or result["alpha"]!=d["alpha"] or result["adjust"]!=d["adjust"] or len({c.get("family","main") for c in tests})>1:
            issue("family","请核对工单规定的结局、检验族、校正和 α。")
        if kind=="paired" and (set(cfg.get("extensions",{}))-{"E"} or (cfg.get("extension") and set(cfg["extension"])-{"importance","equivalence"})):
            issue("paired","关联、独立组界限和独立多组模块不能把配对行当作独立观测。")
        rows,_=table(root,cfg["source"])
        keys=d["duplicate_key"]
        need(keys and all(k in rows[0] for k in [*keys,uid,group]),"缺少观测编号、组别或上传键列")
        from collections import defaultdict
        uploads=defaultdict(list)
        for r in rows:uploads[tuple(r[k] for k in keys)].append(r)
        unique=[]
        for k,rr in uploads.items():
            if not all(x.strip() for x in k):
                issue("duplicate","缺少可追溯的原始记录键。",[x["_row"] for x in rr])
            if len(rr)>1:
                same=all(all(x[c]==rr[0][c] for c in x if c!="_row") for x in rr)
                if not (same and d["duplicate_policy"]=="first" and cfg.get("key")==keys and cfg.get("duplicates")=="first"):
                    issue("duplicate","重复上传或键值冲突，请确认唯一记录和有据可查的去重规则。",[x["_row"] for x in rr])
            unique.append(rr[0])
        if cfg.get("key") and cfg["key"]!=keys:
            issue("duplicate","清洗主键和字典中的记录键不一致，请核对。")
        bad=[r["_row"] for r in unique if r[group] not in levels or not known(r[uid])]
        if bad:issue("group","分组或独立单位 ID 缺失或不在字典，请确认编码。",bad)
        ids=Counter((r[uid].strip(),r[group] if kind=="paired" else None) for r in unique)
        if max(ids.values())>1:
            issue("independent","同一独立单位或同一时点有多行，请确认聚类、配对或重复读数处理。",[r["_row"] for r in unique if ids[(r[uid].strip(),r[group] if kind=="paired" else None)]>1])
        for c in tests:
            y=c["y"]
            f=d["fields"][y]
            rule=cfg["rules"][y]
            # A cleaning recipe may not silently rescale, relabel, censor or discard real observations.
            for option in ("scale","offset","missing","min","max","map","actions","strip_suffix","decimal_comma","minus"):
                if rule.get(option)!=f.get(option):
                    issue("unplanned_rules",f"请核对 {y} 的 {option}。配方与字典规定的换算、缺失编码或纳排操作不一致。")
            if not known(f.get("meaning")) or y not in rows[0] or y in (uid,group) or rule.get("type")!="number":
                issue("meaning",f"请补充 {y} 的测量定义、字段类型及对应列。")
            if not known(f.get("unit")) or not (f.get("unit")==c.get("unit")==rule.get("target_unit")):
                issue("unit",f"请核对 {y} 的原始量纲、目标单位与检验单位。")
            if c.get("levels")!=levels or c.get("group")!=group:
                issue("group","比较组序或分组列与字典不一致。")
            if kind=="paired" and (c["method"]!="paired" or c.get("pair_id")!=uid):
                issue("paired","同一对象重复测量，请按字典中的对象键配对，不能作为独立两组。")
            if kind=="independent" and (c["method"] not in ("welch","student","mannwhitney") or c.get("subject",uid)!=uid):
                issue("independent","请按独立单位选取两组方法并核对 subject 键。")
            selected_method=f.get("method",d.get("method"))
            if selected_method is None and kind=="independent" and re.search(r"\bWelch\b",task,flags=re.I):
                selected_method="welch"
            if selected_method is not None and c["method"]!=selected_method:
                issue("method",f"请核对 {y} 的预定方法 {selected_method}，不得事后切换检验。")
            if c.get("alternative","two-sided")!=d.get("alternative","two-sided") or c.get("max_missing",1)<d.get("max_incomplete",0):
                issue("method","配方方向或缺失阈值与计划冲突，请重新核对。")
            u=f.get("unit_column")
            if u:
                factors=f["factors"]
                bad=[r["_row"] for r in rows if r[y].strip() and r.get(u,"").strip() not in factors]
                if bad:issue("unit",f"{y} 出现无换算依据的单位，请确认 {u} 的量纲或更正源行。",bad)
                if any(not Decimal(str(v)).is_finite() or Decimal(str(v))<=0 for v in factors.values()) or Decimal(str(factors[f["unit"]]))!=1:
                    issue("unit","请核对正的单位换算系数及目标单位基准。")
                if rule.get("unit_column")!=u:
                    if any(r[y].strip() and r[u].strip()!=f["unit"] for r in rows):
                        issue("unit","原单位与目标单位不同，须按字典显式配置换算列。")
                elif rule.get("factors")!=factors:
                    issue("unit","配方换算表与字典不一致。")
            elif rule.get("unit_column"):
                issue("unit","请先在字典注明换算列和系数。")
        if result["issues"]:return result
        prepared,lost,journal,q=clean(rows,cfg)
        need(len(prepared)==len(unique) and not q["unresolved"] and not q["unresolved_keys"],"存在尚未说明的丢行、冲突或清洗标记")
        seen={r[uid] for r in prepared}
        need(len(seen)==len({r[uid] for r in unique}) and all(known(r[uid]) and r[group] in levels for r in prepared),"清洗改变了独立单位或分组身份")
        for c in tests:
            y=c["y"]
            by=[{r[uid] for r in prepared if r[group]==k and r[y]!=""} for k in levels]
            valid=by[0]&by[1] if kind=="paired" else by[0]|by[1]
            excluded=seen-valid
            ratio=len(excluded)/len(seen)
            limit=d.get("max_incomplete")
            result["checks"].append(dict(outcome=y,structure=kind,independent_units=len(seen),eligible_by_level=list(map(len,by)),
                  complete_units=len(valid),incomplete_ids=sorted(excluded),incomplete_fraction=ratio,limit=limit,uploads=len(rows),duplicates=len(lost)))
            if limit is not None:
                need(0<=limit<=1,"请确认工单预先规定的缺失比例上限")
                if ratio>limit:
                    issue("incomplete" if kind=="paired" else "missing",f"{y} 按独立单位缺失 {len(excluded)}/{len(seen)}（{ratio:.1%}），超过预设 {limit:.1%}。请补齐记录或说明处理依据。",[r["_row"] for r in prepared if r[uid] in excluded])
    except (KeyError,TypeError,ValueError,ArithmeticError,IndexError,AttributeError) as e:
        issue("materials","字典、设计或记录信息不足，请核对 "+str(e))
    return result

def safe_raw(plan,cfg,rows):
    # A disagreement about method must not discard a separately required raw-value plot.
    # No summary statistic, inferred unit, row exclusion, imputation or modified value is used here.
    d=plan.get("dictionary",{})
    codes={v["code"] for v in plan["issues"]}
    if not codes or codes-{"family","method","unplanned_rules"} or d.get("structure")!="independent":return []
    if len(set(r[d["id"]] for r in rows))!=len(rows):return []
    charts=[]
    for spec in cfg.get("charts",[]):
        y=spec["y"]
        f=d.get("fields",{}).get(y,{})
        if not f or spec.get("kind")!="box" or spec.get("group")!=d["group"] or spec.get("levels")!=d["levels"]:continue
        if f["unit"] not in spec.get("ylabel","") or not known(f.get("meaning")):continue
        if any(r[d["group"]] not in d["levels"] or r[y] in f.get("missing",{}) or
               (f.get("unit_column") and r[f["unit_column"]]!=f["unit"]) for r in rows):continue
        try:
            if not all(math.isfinite(float(r[y])) for r in rows):continue
        except (ValueError,OverflowError):continue
        if {r[d["group"]] for r in rows}==set(d["levels"]):charts.append(spec)
    return charts

def pause(plan,cfg,root,out,case,history):
    rows,source=table(root,cfg["source"])
    save(out/"snapshot.csv",rows)
    save(out/"changes.csv",[],["row","field","reason","before","after","action"])
    limits=[x["reason"] for x in plan["issues"]]
    report=dict(case=case,status="partial",input=source,basis=cfg["basis"],summary=[],tests=[],limitations=limits,
                evidence="design.json",quality=dict(input=len(rows),analyzed=0),charts=[],queries=[])
    for spec in safe_raw(plan,cfg,rows):
        from chart import chart
        report["charts"].append(chart(rows,spec,out))
    dump(out/"report.json",report)
    dump(out/"tests.json",[])
    (out/"brief.zh.md").write_text(message(plan,report["charts"]),encoding="utf8")
    dump(out/"progress.json",dict(state="partial",stages=history,reason=limits))
    dump(out/"hashes.json",{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
    print("partial",limits)

def message(plan,charts):
    return "# 设计核对未通过\n\n保留原表，未进行推断或等效分析。请核对以下事项。\n\n"+"\n".join("- "+v["reason"]+(" 原行 "+", ".join(v["source_rows"]) if v["source_rows"] else "") for v in plan["issues"])+"\n\n依据见 design.json 与 snapshot.csv。\n"+"".join("\n仅展示原表的分布，不作推断。\n\n![原始读数]("+c["name"]+".png)\n" for c in charts)

def verify_plan(folder,root,files):
    cfg=read(folder/"recipe.json")
    need("design.json" in files,"missing design ledger")
    plan=read(folder/"design.json")
    if root is not None:need(audit(cfg,root)==plan,"independent-unit or dictionary replay failed")
    if plan["status"]!="blocked":return False
    need(root is not None,"supply --root to verify a blocked plan against original materials")
    r=read(folder/"report.json")
    rows,source=table(root,cfg["source"])
    with (folder/"snapshot.csv").open(encoding="utf8",newline="") as f:need(list(csv.DictReader(f))==rows,"source mismatch")
    need(r["status"]=="partial" and r["tests"]==read(folder/"tests.json")==[] and not r["summary"] and
         r["limitations"]==[x["reason"] for x in plan["issues"]] and r["input"]==source and r["quality"]==dict(input=len(rows),analyzed=0)
         and (folder/"brief.zh.md").read_text(encoding="utf8")==message(plan,r["charts"]),"incorrect refusal")
    expected=safe_raw(plan,cfg,rows)
    need(len(expected)==len(r["charts"]),"raw chart coverage")
    for spec,rec in zip(expected,r["charts"]):
        from verify_more import verify_marks
        verify_marks(folder,rec["ledger"],rec)
        info=read(inside(folder,rec["ledger"]))
        need(spec==info["config"] and not info["omitted"] and [s["series"] for s in info["series"]]==spec["levels"],"raw chart specification")
        for series in info["series"]:
            kept=[r for r in rows if r[spec["group"]]==series["series"]]
            need(series["rows"]==[r["_row"] for r in kept] and series["values"]==[float(r[spec["y"]]) for r in kept],"unverified raw marks")
    need(read(folder/"progress.json")["state"]=="partial","incorrect status")
    need(not any((folder/k).exists() for k in ("extension.json","equivalence.json","conclusions.json","influence.json")),"inference after block")
    if "case.json" in plan["inputs"]:
        case=read(inside(root,"case.json"))
        need(r["case"]["case_id"]==case["case_id"] and r["case"]["output_contract"]==case.get("output_contract",{}),"case mismatch")
    print("Verified blocked plan and raw records",len(rows))
    return True
