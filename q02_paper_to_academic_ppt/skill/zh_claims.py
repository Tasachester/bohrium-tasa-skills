"""Conservative, source-scoped checks for Chinese assertions. No domain-specific answer keys."""
import re
from source_checks import canon, quantities

HAN = re.compile(r"[\u3400-\u9fff]")
CAREFUL = re.compile(
    r"如果|倘若|假如|一旦|假定|前提|设想|或许|也许|假说|推测|有望|有待|尚需|仍需|还需|需(?:要)?(?:另行|进一步)?(?:复测|检验|确认|评估|验证)|"
    r"将(?:另行|进一步)?(?:检验|探讨|测试|评估|考察|验证)|拟(?:开展|推广|验证)|有必要|值得探讨|还要验证|暂难|缺少证据|不能确定|这一说法.{0,4}(?:错误|有误)|"
    r"难以|不足以|缺乏|尚待|有待|存疑|待验证|有可能|尚难|假想|待观察|何以|能否|是否|为何|为什么|会不会|吗$|呢$|错误说法|误读|误解|误以为")
OBS = re.compile(
    r"观察性|观察研究|回顾性|横断面|自然分组|非随机|未(?:进行)?随机|自(?:由|主)?选|自行选择|关联|相关性|相关关系|存在相关|仅相关|呈.{0,3}相关|"
    r"(?:不能|无法|不足以|不代表|尚难).{0,12}(?:因果|导致|归因于)|"
    r"\b(?:observational|non[- ]?randomi[sz]ed|self[- ]selected|correlational|association only)\b", re.I)
CAUSE = re.compile(
    r"导致|造成|引起|致使|归因于|源自|起因于|是.{1,24}(?:的原因|所致)|(?:就|会|能|可|让|使|将|直接|必然)(?:显著|直接|有效|明显)?"
    r"(?:提高|降低|缩短|延长|减少|增加|改善|加快|减缓|消除)|(?:证明|确定|证实|表明|存在|具有|具备).{0,8}(?:因果|净效应)|使.{1,16}(?:提高|降低|缩短|延长|减少|增加|改善)")
NARROW = re.compile(
    r"(?:仅|只)(?:有|对|于|限|为|含|在|涵盖|取自|来自|纳入|记录|调查|涉及|覆盖|包括|采集|采样|代表|选择|考察|收集|观察|适用|测试|测量|分析|针对|研究|比较)|"
    r"单(?:个|一|站|点|中心|校|厂|院|城市|次|日|时段)|同一(?:所|处|个|家|台|座|地点|季节|站点)|"
    r"(?:尚未|没有|未)(?:涵盖|纳入|测量|验证|包含|涉及|考察)|(?:不能|难以|不可|无法|不足以).{0,8}(?:推广|推及|推断|代表|外推|推至)|"
    r"(?:在|为|覆盖|来自|调查|观察|限定于|样本为)一(?:座|个|家|所|处|台|批|条|项|次)")
WIDE = re.compile(
    r"(?:适用|推广|扩展|外推|推及|泛化|沿用|拓展)(?:到|至|于)?(?:所有|任何|全部|任意|各类|不同|每|其他|更多|其它|全国|全市|全年|整个|一切|各)|"
    r"(?:对|在)?(?:所有|任何|全部|任意|各类|不同|每个|其他|全国|全市|全年|各地|一切).{1,25}(?:均|都|皆|一概|也|同样|同样适用|成立|适用|相同|一致)|"
    r"(?:适用|通用)(?:于)?(?:全国|全年|各地|全体|全球)|适用范围.{0,10}(?:全国|所有|全球|全年)|"
    r"普遍(?:适用|成立|有效|规律)|放之四海|无需复测|可直接(?:推广|外推|扩展)|(?:无论|不论|不管).{1,26}(?:都|均|皆)")
IN_SAMPLE = re.compile(r"所有(?:被试|受试|受访|入组|参试|参测|纳入|样本内|本次|接受调查|被测)|(?:本次|受试|实测|所测|参与调查|样本内|研究中)的?所有")
DIRECT = re.compile(r"高于|大于|多于|长于|超过|超出|低于|小于|少于|短于")
AFTER = re.compile(r"(?:更|较|还|略|稍|偏|明显|显著|远)?(高|低|长|短|大|小|多|少|久)(?=了|出|得多|约|\d|一些|一点|得很|$|[，,])")
HIGH = {"高于","大于","多于","长于","超过","超出","高","大","长","多","久"}
EXCLUDE = re.compile(r"增长率|变化率|标准差|方差|误差|变异|波动|离散|绝对值|增幅|降幅|变化量|差值|区间|上限|下限|风险|斜率|比值|置信|样本量|人数")
def evidence_refs(refs):
    obs=[];limited=[]
    for n,e in refs:
        s=canon(e["quote"])
        key=(n,e.get("loc",""))
        if OBS.search(s):obs.append(key)
        if NARROW.search(s):limited.append(key)
    return obs,limited

# Bound the trigger to a locally cited exclusion, not to a domain vocabulary.
# A proposal to repeat a test or a question is not an assertion of transfer.
ABSENT=re.compile(
    r"(?:(?:尚未|并未|未曾|未|没有|不曾|不)(?:在|对|就|包含|包括|涵盖|纳入|涉及|考察|测试|覆盖|记录|观测|观察|采集|收集|调查|比较|验证|测量|评估|检验|走访|招募|选取|研究|分析|获得|提供|报告|安排|采样|取得|统计|开展|有)|没有|未含|未做|缺少|缺乏|排除了?)"
    r"([^。！？,，；;\n]{2,64})")
ASSERTS=re.compile(
    r"适用[于到]?|推广[到至]|推及|外推|照搬|沿用|可用于|同样有效|"
    r"(?:也|仍然?|同样|依然|均|照样|一定|必定|肯定|完全|保持|继续|照旧|毫无疑问).{0,15}"
    r"(?:成立|相同|一样|一致|不变|有效|为首|最高|最低|最多|最少|更高|更低|领先|保持|出现|得到|复现|占优)|"
    r"(?:证明|证实|确定|可以断定|可知).{0,32}(?:结果|结论|效应|排序|关系|排名|趋势|差异|更高|更低|更快|更慢)")
PROPOSAL=re.compile(
    r"待(?:测|定|查|验|评估|验证|检验)|需要|还需|仍须|尚须|须先|还得|有待|可能|"
    r"(?:如果|假如|只有|要是|待到|倘若|若|除非|在.+之后)|再(?:看|查|测|问|判断|确认|验证|决定)|"
    r"能否|有无|是否|怎样|如何|不得|有待|并非|不(?:可|能|应|宜|会|适用|代表|足|意味着|等于|一定)|"
    r"尚未|无法|没有|未必|难以|暂缓|缺乏|暂无|拟|计划|打算|应当|仅是|假说|错误|存疑|要检验|要验证")
def exclusions(refs):
    for i,e in refs:
        q=canon(e['quote'])
        for m in ABSENT.finditer(q):
            for raw in re.split(r"以及|或者|或是|[、和及与或的]",m[1]):
                text=re.sub(r"^(?:进行|来自|在|对|从|过|到|相关|任何|针对|包括|有关|采集|观察|覆盖|测试)+","",raw)
                text=re.sub(r"(?:进行|开展|接受|参加|安排|进行过)?(?:测试|的记录|观测|采样|记录|采集|测量|调查|验证|试验|复测|研究|行程|数据|样本)$","",text)
                if not 2<=len(text)<=24 or not HAN.search(text):continue
                if re.fullmatch(r"(?:情况|表现|测量|结果|时间|人群|观察|方法|证据|场景|样本|数据|记录|信息|条件|对象|指标|变量|试验|研究|检验|调查|比较|排序|排名|范围|趋势|测试|背景|结论|关系|人群|报告|不同|验证|原因|显著|实际|随机|之间|问题|关联|因此)",text):continue
                yield i,e.get('loc',''),text

def outside(clause,excluded):
    if not excluded or not ASSERTS.search(clause) or PROPOSAL.search(clause):return []
    if re.search(r"(?:测量|检验|统计|计算|研究|观察|记录|调查|采样|分析|取样)(?:的)?(?:方法|流程|步骤|工具|标准|方案|口径)",clause):return []
    return [(i,loc,x) for i,loc,x in excluded if x in clause][:4]

def bound_labels(row,k,quote):
    """For space-separated columns accept only unique, directly stated key/value matches."""
    cells=[]
    for b in row.get('bindings',[]):
        if b.get('ref')!=k:continue
        name=canon(b.get('source_key') or b.get('key','')).strip().casefold()
        val=canon(b.get('value','')).strip()
        data=quantities(val)
        if not name or not val or sum(data.values())!=1:return []
        raw=r"\s*".join(re.escape(x) for x in val.split())
        if not re.search(re.escape(name)+r"\s*(?:[:=为]|was\b|is\b)?\s*"+raw+r"(?![\da-zA-Z/]|\.\d)",quote,re.I):return []
        (num,unit),=data
        cells.append((name,num,unit))
    return cells

def compare(s,context,quote):
    """Resolve two explicit labels only. Reverse the grammatical order for 与…相比."""
    if not context:return
    group,names,values,unit,ref=context
    hits=list(group.finditer(s))
    if len(hits)!=2:return
    left,right=hits
    a,b=(names[x[0].casefold()] for x in hits)
    if a==b:return
    before=s[:left.start()]
    middle=s[left.end():right.start()]
    tail=s[right.end():]
    if max(len(middle),len(tail))>96 or any(x in middle for x in '?!。;'):return
    direction=None
    metric=''
    if re.search(r"(?:相比于?|相较于?|与|和|同|比起)$",before) and (
            re.match(r"(?:组)?(?:相比|相较|比较|对比)?[,，]",middle) or middle.startswith(("相比","相较"))):
        a,b=b,a
        m=AFTER.search(tail)
        if m:direction=m[1];metric=tail[:m.start()]
    elif re.search(r"(?:比|较|相比于|相较于)$",middle):
        m=AFTER.search(tail)
        if m:direction=m[1];metric=middle[:-1]+tail[:m.start()]
    else:
        signs=list(DIRECT.finditer(middle))
        if len(signs)!=1 or re.search(r"相比|相较|与|比起",before[-5:]):return
        m=signs[0]
        if not re.fullmatch(r"(?:了|该|另一|对比|同一阶段的|同期的)?",middle[m.end():]):return
        direction=m[0];metric=middle[:m.start()]
    if not direction or len(metric)>30:return
    if any(x not in quote for x in EXCLUDE.findall(metric)):return
    high=direction in HIGH
    ok=values[a]>values[b] if high else values[a]<values[b]
    # Unclear endpoint names invite review; they cannot justify an automatic rejection.
    stem=re.sub(r"的|组|平均值?|中位数?|均值|数值|明显|显著|相较于|相比于|水平|同期|总体|略|远|仍|[,，]","",metric)
    # Keep explicit bilingual bindings usable, but avoid treating a change of
    # statistic (e.g. median to mean) as a simple reversal.
    translated=(stem in ("延迟","时延","响应时间") and re.search(r"\b(delay|latency|response time)\b",quote,re.I))
    avg=bool(re.search(r"平均|均值|\b(?:mean|average)\b",quote,re.I))
    med=bool(re.search(r"中位|\bmedian\b",quote,re.I))
    mismatch=(("平均" in metric or "均值" in metric) and med or "中位" in metric and avg)
    firm=bool((not stem or stem in quote or translated) and not mismatch)
    return ok,firm,dict(subject=a,other=b,unit=unit,ref=ref,direction=direction,
                        values={k:str(values[k]) for k in (a,b)},modifier=metric)
