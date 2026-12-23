"""Read planned family decisions and diagnostics without choosing a result by p-value."""
from handoff import read,dump,need
from decisions import expanded
from brief import label,num,ptext
from collections import defaultdict
from math import isclose

def audit(folder,verify):
    cfg=read(folder/'recipe.json')
    specs=expanded(cfg);tests=read(folder/'report.json')['tests']
    families=defaultdict(list)
    need(len(specs)==len(tests),'interpretation plan coverage')
    for i,c in enumerate(specs):families[c.get('family','main')].append(i)
    group=[];rows=[];signals={}
    body=['','## 研究设计与检验族复核','',
          '比较同一检验族的原始判断与预定校正判断。逐项区间用于描述估计精度，不能替代校正后的判定。']
    if not tests and "extensions" in cfg:
        body+=["主分析未配置 tests。附加分析的推断和适用条件见各模块。"]
    elif not tests:body+=['任务未请求推断。没有显著性或等效性结论。']
    for fam,idx in families.items():
        n=len(idx);mode=cfg.get('adjust','holm') if n>1 else 'none'
        order=sorted(idx,key=lambda j:1 if tests[j]['p'] is None else tests[j]['p'])
        raw=[1. if tests[j]['p'] is None else tests[j]['p'] for j in order]
        if mode=='holm':
            from itertools import accumulate
            ref=list(accumulate([(n-j)*p for j,p in enumerate(raw)],max))
        elif mode=='bh':
            from itertools import accumulate
            ref=list(accumulate([n*p/(j+1) for j,p in enumerate(raw)][::-1],min))[::-1]
        elif mode=='bonferroni':ref=[p*n for p in raw]
        else:need(mode=='none','unknown adjustment');ref=raw
        for j,v in zip(order,ref):
            t=tests[j]
            need(t['family_size']==n and t['family']==fam and t['adjust']==mode,'family declaration mismatch')
            if t['p'] is not None:need(isclose(min(v,1),t['p_adjusted'],rel_tol=1e-10,abs_tol=1e-14),'family decision mismatch')
        alpha=cfg.get('alpha',.05)
        r=set(j for j in idx if tests[j]['p'] is not None and tests[j]['p']<alpha)
        q=set(j for j in idx if tests[j]['p_adjusted'] is not None and tests[j]['p_adjusted']<alpha)
        null=[j for j in idx if tests[j]['p'] is None]
        goal={'none':'unadjusted','holm':'FWER','bonferroni':'FWER','bh':'FDR'}[mode]
        group.append(dict(family=fam,adjust=mode,planned=n,alpha=alpha,goal=goal,indices=idx,
                          estimated=n-len(null),unavailable=null,raw_rejected=sorted(r),adjusted_rejected=sorted(q),
                          changed=sorted(r^q)))
        body.append(f"- {label(fam)} 族预设 {n} 项，无法估计 {len(null)} 项。按 {label(mode)} 处理，原始 p 低于阈值的有 {len(r)} 项，判定时有 {len(q)} 项。")
        if mode=='bh':body.append('  BH 控制错误发现率，须核查独立或适当正相关等条件。')
        if n>1 and mode=='none':body.append('  本族未做多重校正，不能声称控制了族错误率。')
        if null:body.append('  不可估计项保留在计划分母内，未报告实测 p。')
    for i,(t,c) in enumerate(zip(tests,specs)):
        m=t['method'];idx=f'report.json#/tests/{i}';f=t['family']
        result=dict(index=i,pointer=idx,method=m,outcome=t['outcome'],family=f,adjust=t['adjust'],alpha=t['alpha'],
                   p=t['p'],p_adjusted=t['p_adjusted'],selection=c.get('rationale'),design=c.get('design'),
                   decision='unavailable',raw_decision='unavailable',changed=False,risks=[],reason=t.get('reason'))
        rows.append(result)
        if t['p'] is None:
            result['risks'].append('unavailable')
            body.append(f"- 第 {i+1} 项无法估计。{label(t['reason'])}。见 {idx}。")
            continue
        alpha=t['alpha'];sig=t['p_adjusted']<alpha
        result.update(raw_decision='reject' if t['p']<alpha else 'insufficient',decision='reject' if sig else 'insufficient',
                      changed=(t['p']<alpha)!=sig,n=t['n'],effect=t['effect'],effect_unit=t['effect_unit'],ci=t['ci'],
                      scope=t['scope'],interval_scope='pointwise',threshold=t.get('practical_threshold'))
        notes=[]
        def signal(code,reason):
            result['risks'].append(code);notes.append(reason)
        min_n=min(t['n']) if isinstance(t['n'],list) else t['n']
        if min_n<5:signal('small_sample','存在少于 5 个独立观测或配对的估计，诊断效力有限，核查原始分布与设计。')
        if t['scope']['missing']:signal('complete_cases',f"因所需字段缺失而排除 {t['scope']['missing']} 行，核查缺失机制。")
        if m=='paired':
            result['unmatched']=t['unmatched']
            if t['unmatched']:signal('unmatched_ids',f"仅单侧有有效读数的标识共 {len(t['unmatched'])} 个，按完整配对估计。")
        elif not c.get('subject'):signal('independence_unverified','未提供独立个体键，请核查聚类和重复测量。')
        if result['changed']:signal('adjustment_changes_decision','校正改变了判断，不能把原始显著性写入主结论。')
        if t['adjust']=='none' and t['family_size']>1:signal('unadjusted_family','多项检验未校正，复核预设计划。')
        if any(z['values'].get('p',1)<alpha for z in t['diagnostics'] if 'normality' in z['check']):
            signal('distribution','分布诊断提示偏离，核查异常值及模型假定，不按这一结果自动换检验。')
        if m in ('student','anova') and (t.get('brown_forsythe') or {}).get('p',1)<alpha:
            signal('variance','异方差诊断提示风险，应按预设计划评估不等方差方法。')
        if t['ci'] is None:signal('interval_unavailable','区间不可估计，精度尚不明确。')
        if m in ('ols','pearson','spearman','slope'):notes.append('关联无法单独支持因果解释。')
        if m in ('anova','welch_anova','kruskal'):notes.append('总体检验不能定位特定组对。')
        if not sig:notes.append('未拒绝原假设不能证明等效。')
        if t.get('importance_ref'):notes.append('预设实际意义界值及其核对状态见 extension.json。')
        elif not t.get('practical_threshold'):notes.append('没有预设实际意义阈值。')
        elif t.get('practical'):notes.append(t['practical'])
        result['notes']=notes
        body.append(f"- 第 {i+1} 项 {label(t['outcome'])}，判定 p 为 {ptext(t['p_adjusted'])}。"+label(''.join(notes))+f" 见 {idx}。")
    data=dict(families=group,tests=rows,unavailable_policy='Unestimable planned tests remain in the family. No p-value is reported for them.')
    p=folder/'interpretation.json'
    if verify:need(p.name in read(folder/'hashes.json') and read(p)==data,'interpretation drift')
    else:dump(p,data)
    return '\n'.join(body)+'\n'
