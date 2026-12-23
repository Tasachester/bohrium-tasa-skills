"""Run only the predeclared supplements. Preserve legacy one-module documents."""
import importlib
import json
from collections import defaultdict
from handoff import need, dump, read

TITLES = dict(A="合并和分层相关", B="异方差多组比较", C="同样本回归对照",
              D="缺失范围和离群点", E="差异、实际意义和等效")
NAMES = dict(A="stratified", B="games_howell", C="slopes", D="bounds", E="meaning")


def blocked(message):
    return dict(status="blocked", results=[], reason=message, summary="附加分析暂停。"+message)


def legacy(spec):
    need(isinstance(spec,dict), "extension 必须为单项对象")
    if not spec or set(spec) <= {"importance","equivalence"}:
        return "E"
    keys=[]
    if "fields" in spec:
        keys.append("A")
    if spec.get("method") == "games_howell":
        keys.append("B")
    if "covariates" in spec or "x" in spec:
        keys.append("C")
    if not keys and {"group","levels","y"} <= set(spec):
        keys.append("D")
    need(len(keys)==1 and not set(spec).intersection({"importance","equivalence"}),
         "单项配方不明确，按 EXTRA.md 使用 extensions 分别指定方法")
    return keys[0]


def units(cfg,plan):
    # An explicit dictionary/summary/test takes precedence over a supplement.
    known=defaultdict(set)
    def add(key,value):
        if isinstance(key,str) and isinstance(value,str) and value:
            known[key].add(value)
    for name,rule in cfg.get("rules",{}).items():
        add(name,rule.get("target_unit"))
    for item in cfg.get("describe",[]):
        for name in item["fields"]:
            add(name,item.get("units",{}).get(name))
    for item in cfg.get("tests",[]):
        add(item.get("y"),item.get("unit"))
        add(item.get("x"),item.get("x_unit"))
    declared=defaultdict(list)
    for key,s in plan.items():
        if key not in ("A","B","C","D") or not isinstance(s,dict):
            continue
        if key=="A":
            pairs=s["units"].items() if isinstance(s.get("units"),dict) else []
        else:
            pairs=[(s.get("y"),s.get("unit"))]
            if key=="C":
                pairs.append((s.get("x"),s.get("x_unit")))
                if isinstance(s.get("covariate_units"),dict):
                    pairs.extend(s["covariate_units"].items())
        for name,value in pairs:
            if isinstance(name,str) and isinstance(value,str) and value:
                declared[name].append((key,value))
    errors={}
    for field,claims in declared.items():
        allowed=known[field] or {v for _,v in claims}
        for key,value in claims:
            if allowed!={value}:
                errors[key]=f"{field} 单位声明冲突，请核准数据字典与各模块单位。"
    return errors


def run_one(key,spec,cfg,out,report):
    try:
        need(key in NAMES and isinstance(spec,dict),"模块名须为 A 至 E，参数须为对象")
        if key=="A":
            need(not set(spec)-{"fields","group","levels","units","subject","design","max_missing",
                                 "method","adjust","alternative","missing"},"分层相关有未知参数，请核对 A 配方")
        job={k:v for k,v in cfg.items() if k!="extensions"}
        job["extension"]=spec
        doc=importlib.import_module(NAMES[key]).run(job,out,report)
        need(doc["status"] in ("ok","partial","blocked") and doc["summary"],"invalid supplementary analysis")
        return json.loads(json.dumps(doc,allow_nan=False,ensure_ascii=False))
    except Exception as exc:
        # The primary analysis has already been recorded. Never infer success for a failed branch.
        return blocked(f"{type(exc).__name__} {exc}")


def calculate(cfg,out,report):
    if "extensions" not in cfg:
        try:
            key=legacy(cfg["extension"])
        except (ValueError,TypeError) as exc:
            return blocked(str(exc))
        return run_one(key,cfg["extension"],cfg,out,report)
    plan=cfg["extensions"]
    if "extension" in cfg or not isinstance(plan,dict) or not plan:
        return dict(blocked("extensions 需为非空对象，不能与 extension 并用。"),modules={})
    modules={}
    errors=units(cfg,plan)
    for key in sorted(plan):
        doc=blocked(errors[key]) if key in errors else run_one(key,plan[key],cfg,out,report)
        if key=="B":
            doc["summary"]=doc["summary"].replace("extension.json#/results/","extension.json#/modules/B/results/")
        modules[key]=doc
    states={doc["status"] for doc in modules.values()}
    state="ok" if states=={"ok"} else "blocked" if states=={"blocked"} else "partial"
    lines=["仅按预设问题解读各项。各方法的检验族分别控制，未对所有模块联合校正。"
           "配对、完整行和逐对可用行的分母可能不同，请按源行核对。",""]
    index=[]
    for key,doc in modules.items():
        name=TITLES.get(key,"未知配置")
        path="/modules/"+key.replace("~","~0").replace("/","~1")
        index.append(dict(module=key,status=doc["status"],pointer=path,items=len(doc["results"])))
        lines.append(f"- {key if key in TITLES else '?'} {name}（{doc['status']}），{len(doc['results'])} 项")
    from links import connect
    cross=connect(cfg,modules)
    if cross["conflict"]:
        state="partial"
    if cross["notes"]:
        lines.extend(["","### 同一问题的交叉核对","",*cross["notes"]])
    lines.extend(["","以下模块正文中的 results 指向对应模块内部的结果列表，见 extension.json 的 modules。"])
    for key,doc in modules.items():
        lines.extend(["",f"### {key if key in TITLES else '?'}　{TITLES.get(key,'配置错误')}（{doc['status']}）",
                      "",doc["summary"]])
    return dict(status=state,modules=modules,results=index,cross_checks=cross,summary="\n".join(lines))


def attach(cfg,out,report,verify=False):
    doc=calculate(cfg,out,report)
    name=out/"extension.json"
    md=out/"extension.zh.md"
    body="\n\n## 附加分析（"+doc["status"]+"）\n\n"+doc["summary"]+"\n\n完整记录见 extension.json。\n"
    ref=dict(file=name.name,status=doc["status"],summary=doc["summary"])
    if "modules" in doc:
        ref["modules"]=doc["results"]
    if verify:
        need(read(name)==doc and md.read_text(encoding="utf8")==body and report.get("extension")==ref,
             "supplementary analysis or interpretation changed")
        need(doc["status"]=="ok" or report["status"]=="partial","partial status missing")
    else:
        dump(name,doc)
        md.write_text(body,encoding="utf8")
        report["extension"]=ref
        if doc["status"]!="ok":
            report["status"]="partial"
            report["limitations"].append("附加分析未全部完成，原因见 extension.zh.md。")
    return body
