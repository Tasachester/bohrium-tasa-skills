"""Compare explicit statements to located text. Absence of a flag never proves entailment."""
from decimal import Decimal, InvalidOperation
import re
import zh_claims as zh
from source_checks import canon, named_pairs, quantities

NEG = re.compile(r"\b(?:not|no|never|cannot|can't|without|unless|may|might|could|if|whether|hypothe\w*|would|unlikely|fail(?:ed)? to|unclear)\b|未|不|无|否|不能|可能|假设|若|无法|并非|尚难|尚待",re.I)
SIG = re.compile(r"\bstatistically significant(?:ly)?\b|\bsignificant(?:\s+(?:difference|effect|result)|ly\s+(?:higher|lower|increased|decreased))\b|(?:差异|结果|效应)(?:具有|达到|有)?(?:统计(?:学)?意义|显著性)|有统计学意义|显著(?:高于|低于|增加|降低|提高|下降|差异)",re.I)
NONSIG = re.compile(r"\b(?:not|never)\s+(?:statistically\s+)?significant\b|\bno\s+(?:statistically\s+)?significant\b|non[- ]?significant|差异不显著|未达(?:到)?显著|无统计(?:学)?意义|不具(?:有)?统计(?:学)?意义",re.I)
NONCAUSAL = re.compile(r"observational (?:study|design|analysis)|correlat(?:ed|ion|ional)\b|associated with|association (?:only|between)|cannot (?:infer|establish|prove) causa|观察性研究|相关(?:性|关系)|无法推断因果|不能证明因果",re.I)
CAUSAL = re.compile(r"\b(?:proves?|demonstrates?|establishes?|confirms?|show(?:s|ed)?)\s+(?:a\s+|the\s+)?causa(?:lity|l\s+(?:link|effect|relationship))\b|\b(?:directly )?causes?\b|\bcaused\b|(?:证明|证实|表明|确定)(?:存在|了)?因果|直接导致",re.I)
P_VALUE = re.compile(r"(?<![A-Za-z0-9_])p(?:[- ]?value|值)?\s*(<=|>=|≤|≥|[=<>])\s*((?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?)(?![\dA-Za-z%]|[.]\d|\s*(?:[kMG]?Pa|m?bar|torr|atm|mmHg|[°%]))",re.I)
DIRECTION = r"(?P<dir>higher|lower|shorter|longer|greater|smaller|larger|高于|低于|小于|大于|更高|更低|更短|更长|较高|较低)"
LINK = (r"(?:\s+(?:group|mode|arm|condition|value|median|mean|average|response|time|latency|delay|"
        r"was|is|had|a|the|showed|recorded|than|significantly|statistically|in|with|for)\b|"
        r"\s*(?:中位数|中位|延迟|平均值|均值|数值|组|的|显著|明显|值|为)){0,9}\s*")

def pvalues(text):
    for op,number in P_VALUE.findall(canon(text)):
        try:value=Decimal(number)
        except InvalidOperation:continue
        if 0<=value<=1:yield ({"≤":"<=", "≥":">="}.get(op,op),value)

def incompatible(statement,source):
    """Check an explicitly reported point p against a claimed value or threshold."""
    op,y=statement
    if source[0]!="=":return False
    x=source[1]
    if op!="=":return {"<":x>=y,"<=":x>y,">":x<=y,">=":x<y}[op]
    prec=y.as_tuple().exponent
    if prec<x.as_tuple().exponent or not -30<=prec<=0:return x!=y
    return abs(x-y)>Decimal("0.5").scaleb(prec)

def pair(row, refs):
    """Use only one homogeneous endpoint. For more than two groups require two named comparators."""
    options=[]
    for k,ev in refs:
        if ev.get("owner")!="paper" or ev.get("kind")!="measurement":continue
        quote=ev["quote"]
        if not quantities(quote):continue
        labels=list(named_pairs([quote]))
        if len(labels)!=sum(quantities(quote).values()) and row.get("bindings"):
            labels=zh.bound_labels(row,k,canon(quote))
        if not 2<=len(labels)<=128 or sum(quantities(quote).values())!=len(labels):return
        if len({name for name,v,u in labels})!=len(labels) or len({u for name,v,u in labels})!=1:return
        if any("±" in v for name,v,u in labels):return
        try: options.append((k,{name:Decimal(v) for name,v,u in labels},labels[0][2]))
        except InvalidOperation:return
    if len(options)!=1:return
    k,values,unit=options[0]
    aliases={a:a for a in values}
    for binding in row.get("bindings",[]):
        if binding.get("ref")!=k:continue
        orig=canon(binding.get("source_key",binding["key"])).casefold()
        key=canon(binding["key"]).casefold()
        if orig not in values or not key:continue
        if key in aliases and aliases[key]!=orig:return
        aliases[key]=orig
    group=re.compile(r"(?<![a-z0-9_])(?:"+"|".join(map(re.escape,sorted(aliases,key=lambda x:(-len(x),x))))+r")(?![a-z0-9_])",re.I)
    return group,aliases,values,unit,k

def contrast(clause,context):
    if not context:return
    group,aliases,values,unit,index=context
    names=list(group.finditer(clause))
    if not names or len(names)>2:return
    # Exclude "relative to control, treatment ..." and comparisons to a third group.
    first=names[0]
    subject=aliases[first.group().casefold()]
    if len(names)==1:
        if len(values)!=2:return
        other=next(k for k in values if k!=subject)
    else:
        other=aliases[names[1].group().casefold()]
        if other==subject:return
    if re.search(r"\b(?:vs|versus|than|compared to|relative to|unlike)\s*$|相比|与|比",clause[:first.start()],re.I):return
    middle=clause[first.end():names[-1].start() if len(names)==2 else len(clause)]
    if len(middle)>150:return
    # Do not run adjacent repeated word groups on long, punctuation-heavy free text.
    if not re.search(DIRECTION,middle,re.I):return
    m=re.fullmatch(LINK+DIRECTION+LINK,middle,re.I)
    if not m:return
    high=m['dir'].casefold() in ("higher","longer","greater","larger","高于","大于","更高","更长","较高")
    expected=values[subject]>values[other] if high else values[subject]<values[other]
    return expected,dict(subject=subject,other=other,unit=unit,direction=m["dir"],ref=index,
                         values={k:str(values[k]) for k in [subject,other]})

def unmeasured(quotes):
    # Only take complete short names, never an isolated word from a longer endpoint.
    names=set()
    for quote in quotes:
        for match in re.finditer(r"(?:did not|never|could not)\s+(?:measure|assess|evaluate|test)\s+(?:the\s+)?([a-z][a-z-]{2,})(?=\s+(?:or|and)\b|[.,;]|$)",quote,re.I):
            names.add(match[1].casefold())
        for match in re.finditer(r"(?:没有|未)(?:测量|评估|测试)([\u3400-\u9fff]{2,8}?)(?=[，。、,;]|$)",quote):
            names.add(match[1])
    for name in sorted(names):
        token=re.escape(name)
        if name.isascii():
            change=r"(?:improved|increased|reduced|decreased|rose|fell|doubled|measured|tested|evaluated)"
            pattern=rf"\b(?:{change}\s+(?:the\s+)?{token}|{token}\s+(?:(?:was|has|had|is)\s+)?{change})\b"
        else:
            change=r"(?:提高|提升|上升|下降|增加|降低|减少|翻倍|改善|测量|测试|评估)"
            pattern=rf"(?:{change}了?{token}|{token}(?:已|显著)?{change})"
        if not any(re.search(pattern,s,re.I) and not NEG.search(s) for s in quotes):
            yield name,re.compile(pattern,re.I)

BOUNDARY=re.compile(
    r"(?:\bonly\b[^.!?;\n]{1,90}\b(?:tested|included|observed|measured|assessed|evaluated|sampled|studied)\b|"
    r"\b(?:one|a single)\s+(?:[\w-]+\s+){0,2}(?:station|context|environment|experiment|platform|unit|instrument|testbed)\b|"
    r"\b(?:may (?:differ|change)|has yet to be replicated|not verified|remains unknown|requires? replication)\b|"
    r"仅(?:对|在|测试|考察|验证|包括|纳入|选取|采集)|尚未(?:验证|测量|评估)|仅有|只在|单一)|"
    r"\b(?:single[- ](?:site|center|centre|institution|device)|(?:one|a single|only one|1)\s+(?:[\w-]+\s+){0,2}"
    r"(?:case|trial|site|school|building|library|region|location|city|centre|center|device|specimen|dataset|cohort|hospital|institution|sample|facility|batch|machine|time point|laboratory|lab|country)|"
    r"(?:restricted|limited|confined)\s+to|(?:external validity|generali[sz]ability)\s+(?:is|was)\s+(?:uncertain|limited|unknown)|"
    r"(?:cannot|may not|does not)\s+(?:be\s+)?generali[sz]e\w*)\b|仅限|局限于|单中心|仅(?:使用|研究|涉及|在)?一[所个座台种家例组]|外推性(?:未知|有限)|不能推广",re.I)
UNIVERSAL=re.compile(
    r"\b(?:(?:generali[sz](?:e[sd]?|able)|appl(?:y|ies|icable)|extend[s]?|valid|transfer(?:s|able)?|extrapolat\w*)\s+"
    r"(?:directly\s+)?(?:to|across|for|in|beyond)|(?:true|holds?|works?|effective|consistent|proven|safe)\s+(?:across|for|in|on)\s+(?:all|any|every)|"
    r"universally|without exception|in every (?:setting|population|context)|worldwide)\b|"
    r"推广到|推广至|适用于(?:全部|任意|所有|各类)|普遍适用|放之四海|对所有.{1,15}均|可外推",re.I)
CAUTION=re.compile(r"\b(?:should|need(?:s|ed)? to|pending|test whether|uncertain|unknown|uncertainty|future|unproven|speculat\w*|further|before|beyond the evidence|insufficient)\b|需(?:要)?验证|有待|不宜|尚需|仍需|谨慎|待检验|须验证|能否|若要",re.I)

HEDGE=re.compile(r"\b(?:if|unless|might|could|conditional(?:ly)?|subject to|pending|provided that|requires?|preliminary|uncertain)\b|仍需|初步|可能|若|有望|取决于|前提|尚待",re.I)
CERTAIN=re.compile(r"\b(?:guarantee[sd]?|certain(?:ly)?|inevitab(?:le|ly)|definitely|unconditionally|must always|always|will unquestionably|prove[sd]? beyond doubt)\b|保证|必然|一定会|毫无疑问|无条件|绝对|必定",re.I)

def audit(row, sources, checked, issues, warnings):
    refs=[(i,x) for i,x in enumerate(row.get("evidence",[]),1) if x in sources and x.get("quote") and
          x.get("owner")!="prior" and x.get("kind")!="schematic"]
    if not refs:return []
    records=[]
    for i,e in refs:
        before=checked[i-1].get("before","")
        if re.search(r"(?:\bnot\s+|\bno\s+|不|未|无)$",before,re.I) and re.match(
                r"(?:statistically )?significant\b|associated with\b|caused\b|显著|具有统计学意义|支持因果",e["quote"],re.I):
            issues.append(f"reference {i}: clipped negation, preserve the original negative statement")
    quotes=[canon(ev["quote"]) for _,ev in refs]
    sig=any(SIG.search(NONSIG.sub("",q)) and not NEG.search(q) for q in quotes)
    nonsig=any(NONSIG.search(q) for q in quotes)
    association=any(NONCAUSAL.search(q) for q in quotes)
    causal=any(CAUSAL.search(q) and not NEG.search(q) for q in quotes)
    values={v for q in quotes for v in pvalues(q)}
    context=pair(row,refs)
    observed,restricted=zh.evidence_refs(refs)
    excluded=list(zh.exclusions(refs))
    source_quote=canon(row["evidence"][context[-1]-1]["quote"]) if context else ""
    limits=[(i,e.get('loc','')) for i,e in refs if BOUNDARY.search(canon(e['quote']))]
    conditions=[(i,e.get('loc','')) for i,e in refs if HEDGE.search(canon(e['quote']))]
    omitted=list(unmeasured(quotes))
    items=[(k,row.get(k,"")) for k in ("title","claim","notes","qa","transition","uncertainty")]
    body=row.get("body",[])
    items.extend((f"body[{i}]",t) for i,t in enumerate([body] if isinstance(body,str) else body,1))
    items.extend((f"caption[{i}]",f.get("caption","")) for i,f in enumerate(
                 [row.get("figure") or {},*row.get("extra_figures",[])],1))
    for field,text in items:
        if not isinstance(text,str) or not text:continue
        def flag(rule,severity,detail):
            records.append(dict(field=field,rule=rule,status=severity,detail=detail,text=text[:180]))
            if severity!="consistent":
                target=issues if severity=="contradiction" else warnings
                target.append(f"{field}: {rule} ({severity}): {detail}")
        for v in pvalues(text):
            if v not in values:
                certain=(len(values)==1 and incompatible(v,next(iter(values))) and not NEG.search(text)
                         and not re.search(r"threshold|criterion|alpha|cutoff|would require|阈值|标准|[?？]",text,re.I))
                flag("p-value mismatch","contradiction" if certain else "review",
                     "check exact value, comparator, rounding and test. Located "+str(sorted(op+str(x) for op,x in values)))
        for clause in re.findall(r".+?(?:[?!。！？;；\n]|[.](?!\d)|$)",canon(text)):
            polarity=re.sub(r"(?:不同|不论|无论|不管)","",clause)
            if clause.endswith(("?","？")):continue
            if NEG.search(polarity):
                # “不变” can assert stability. Never discard a separate negation.
                if not NEG.search(polarity.replace("不变","")) and not zh.CAREFUL.search(clause):
                    anchors=zh.outside(clause,excluded)
                    if anchors:flag("scope extrapolation","review",f"核对原文明确未覆盖的条件 {anchors}。另列所需的验证证据。")
                continue
            clause=clause.strip(" ,.:;!，。；！\n")
            chinese=zh.HAN.search(clause)
            if chinese:
                clause=re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])","",clause)
                if zh.CAREFUL.search(clause):continue
            if (conditions or limits) and CERTAIN.search(clause) and not CAUTION.search(clause):
                flag("conditional statement rewritten as certainty","review",
                     f"Check original qualifications {conditions or limits}. Retain the relevant prerequisite, replication or test boundary.")
            anchors=zh.outside(clause,excluded) if chinese else []
            if anchors:
                flag("scope extrapolation","review",f"核对原文明确未覆盖的条件 {anchors}。另列所需的验证证据。")
            elif ((limits and UNIVERSAL.search(clause)) or
                (chinese and (limits or restricted) and zh.WIDE.search(clause))) and not (CAUTION.search(clause) or zh.IN_SAMPLE.search(clause)):
                flag("scope extrapolation","review",
                     f"Compare the population and conditions with restricted source refs {limits or restricted}. "
                     "State the observed domain and distinguish a proposed extension from a verified result.")
            if SIG.search(clause) and not NONSIG.search(clause) and not sig:
                flag("statistical significance","contradiction" if nonsig else "review",
                     "preserve the reported test outcome, check sample and multiplicity")
            for metric,pattern in omitted:
                if pattern.search(clause):
                    flag("unmeasured outcome","contradiction",f"{metric} excluded by source, verify endpoint and scope")
            if CAUSAL.search(clause) and not causal:
                flag("causal overstatement","contradiction" if association else "review",
                     "check whether design and original wording permit causal inference")
            elif chinese and (observed or association) and zh.CAUSE.search(clause) and not causal:
                flag("causal attribution","review",
                     f"核对观察性或非随机来源 {observed}。保留相关性与选择偏差，不能由组间差异直接推断因果。")
            comparison=zh.compare(clause,context,source_quote) if chinese else None
            if comparison:
                ok,firm,details=comparison
                flag("comparison direction","consistent" if ok else "contradiction" if firm else "review",details)
                continue
            result=contrast(clause,context)
            if result:
                ok,details=result
                flag("comparison direction","consistent" if ok else "contradiction",details)
    return records
