"""Regenerate a Chinese evidence brief and precise endpoint table from the run."""
import math,json
from handoff import dump,read,need
from html import escape

def label(x):
    return escape(str(x)).replace('|','&#124;').replace('\n',' ').replace('\r',' ')

def num(x):
    if isinstance(x,list):return ' / '.join(map(num,x))
    if x is None:return '—'
    if isinstance(x,int):return str(x)
    if not isinstance(x,float):return label(x)
    return f'{x:.6g}'

def ptext(p):
    return '低于机器可报告精度' if p==0 else num(p)

def render(cfg,r):
    q=r['quality']
    data={'case_id':(r.get('case') or {}).get('case_id'),'status':r['status'],
          'input':r['input']['file'],'summary':[],'estimates':[]}
    lines=['# '+label(cfg['title']),'',label(cfg['purpose']),'',
           '## 数据与分析范围','',
           f"来源 {label(r['input']['file'])}。读取 {q['input']} 行，保留 {q['output']} 行，隔离或排除 {q['excluded']} 行。"
           f"发现 {len(q['duplicates'])} 组重复键。保留内容相同的记录组 {len(q['repeated_content'])} 组。",
           '',label(cfg['basis'])]
    pop=r.get('population')
    if pop:
        lines+=['',f"筛选保留 {pop['selected']} 行，筛除 {len(pop['filtered'])} 行。分析表共 {pop['analysis_rows']} 行，行数不能直接当作独立个体数。"]
    mirror=r.get('mirror') or r.get('reconciliation')
    if mirror:
        lines+=['','源表与镜像按重复次数比较，'+('一致。' if mirror['match'] else '有差异，见 reconcile.json。')]
    if r.get('check_failure'):
        f=r['check_failure']
        lines+=['',f"数据库镜像核对未完成：{label(f['file'])} 在 {label(f['operation'])} 阶段失败，原因：{label(f['reason'])}。主源分析保留，未用镜像补造观测。"]
    for query in r['queries']:
        lines+=['',f"查询「{label(query['purpose'])}」返回 {query['count']} 行，见 {label(query['file'])}。"]
    if r['tests']:
        lines+=['','## 估计与解释','','按计划顺序报告全部检验。下列区间为逐项区间，未按检验族同时校正。诊断不能单独证明独立性、正态性或等方差。']
    for i,t in enumerate(r['tests']):
        loc=f"report.json#/tests/{i}"
        fields=('method','outcome','x','levels','group','stratum','n','excluded','statistic','df','effect_name','effect','effect_unit','ci',
                'interval_level','p','p_adjusted','family','adjust','alpha','practical_threshold','reason')
        e={k:t[k] for k in fields if k in t}
        data['estimates'].append(e)
        e.update(pointer=loc,source_rows=loc+'/rows' if 'rows' in t else None)
        m=t['method']
        scope=label(t['outcome'])
        if t.get('x'):scope+=' 与 '+label(t['x'])
        if 'stratum' in t:scope+=' · '+label(t['group'])+'='+label(t['stratum'])
        if t.get('levels'):scope+=' · '+' / '.join(map(label,t['levels']))
        lines+=['',f'### {i+1}. {scope}（{label(m)}）','']
        if t.get('status')=='not_estimable':
            e['decision']='unavailable'
            lines+=[f"无法估计。{label(t['reason'])}。保留在原检验族中，无可报告的 p 值。见 {loc}。"]
            continue
        sig=t['p_adjusted']<t['alpha'];e['decision']='reject' if sig else 'insufficient'
        ci='不可用' if t['ci'] is None else '['+', '.join(map(num,t['ci']))+']'
        lines+=[f"{label(t['effect_name'])} 为 **{num(t['effect'])} {label(t['effect_unit'])}**，{num(100*t['interval_level'])}% 置信区间 {ci}。"
                +('按预设标准有反对原假设的证据。' if sig else '证据不足，不能据此认定等效。')]
        if m in ('pearson','spearman','slope','ols'):
            lines+=['相关或回归估计不能单独支持因果解释。']
        elif m in ('kruskal','anova','welch_anova'):
            lines+=['总体检验无法确定哪两组有差异，效应区间不用于替代总体检验。']
        elif m=='mannwhitney':
            lines+=['按列出的组序计算秩效应，分布形状不同时不能直接解释为中位数差。']
        elif len(t.get('levels',[]))==2:
            lines+=[('完整配对的' if m=='paired' else '')+f"均值差方向为 {label(t['levels'][0])} 减 {label(t['levels'][1])}。"]
        lines+=['',f"- 有效 n 为 {num(t['n'])}"+(' 对' if m=='paired' else '')+f"，统计量 {num(t['statistic'])}，自由度 {num(t.get('df'))}。"
                  f"原始 p 为 {ptext(t['p'])}，族 {label(t['family'])}，校正方式 {label(t['adjust'])}，判定用 p 为 {ptext(t['p_adjusted'])}，α 为 {num(t['alpha'])}。",
                  f"- 设计与方法依据为 {label(t['design'])}。{label(t['selection'])}。"]
        if 'practical_threshold' in t:lines+=['- '+label(t['practical'])]
        elif t.get('importance_ref'):lines+=['- 实际意义界值、单位核对及同时区间的判定状态见附加分析。']
        else:lines+=['- 未指定实际意义阈值，不能只按 p 值判断重要性。']
        for k in ['normality','residual_normality','brown_forsythe']:
            if k not in t:continue
            ds=t[k] if isinstance(t[k],list) else [t[k]]
            vals=[]
            for d in ds:
                if d and 'p' in d:
                    z='F' if 'F' in d else 'W'
                    vals.append(f"{z}={num(d.get(z))}, p={ptext(d['p'])}"+('，需核查偏离' if d['p']<t['alpha'] else '，未拒绝'))
                else:vals.append('不可估计')
            lines+=['- '+k+'，'+' / '.join(vals)]
        for w in [t.get('warning'),*t.get('warnings',[])]:
            if w:lines+=['- '+label(w)]
        lines+=['- 估计和原行可查 '+loc+'。']
    if r['summary']:
        lines+=['','## 分组描述','','标准差以 n−1 为分母。四分位数采用线性插值。标记仅供复核，未自动删除。短横线表示无法估计或未声明。','',
               '|指标|组别|单位|有效 n|缺失|均值|标准差|中位数|Q1 至 Q3|范围|1.5 IQR 标记数|证据|',
               '|---|---|---|---:|---:|---:|---:|---:|---|---|---:|---|']
    for i,d in enumerate(r['summary']):
        grp='、'.join(f"{label(k)}={label(v) or '空白'}" for k,v in d['group'].items()) or '总体'
        loc=f'report.json#/summary/{i}'
        fields=('field','group','unit','n','missing','mean','sd','median','q1','q3','min','max','iqr')
        data['summary'].append(dict({k:d.get(k) for k in fields},pointer=loc,source_rows=loc+'/source_rows'))
        span=lambda x,y:num(d.get(x))+' 至 '+num(d.get(y))
        row=[label(d['field']),grp,label(d.get('unit') or '—')]+[num(d.get(k)) for k in ('n','missing','mean','sd','median')]
        row+=[span('q1','q3'),span('min','max'),str(len(d['outlier_rows'])) if d.get('outlier_rows') is not None else '—',loc]
        lines+=['|'+'|'.join(row)+'|']
    for c,v in zip(cfg.get('charts',[]),r['charts']):
        lines+=['',f"![{v['name']}]({v['name']}.png)",'',label(v['caption'])+'。'+label(c['rationale'])+'。图元与原行见 '+label(v['ledger'])+'。']
    lines+=['','## 限制与复算','']
    lines+=['- '+label(x) for x in r['limitations']]
    lines+=['- 状态 '+label(r['status'])+'。交付前须按任务核对单位、有效数字、来源及实际图件。',
            '- 逐行去向与更正见 quality.json 和 changes.csv。保留原始输入目录，用同一环境执行 `python -B run.py recipe.json --root /input --out rerun`，再执行 `python -B verify.py rerun --root /input`。']
    return {'brief.zh.md':'\n'.join(lines)+'\n','endpoints.json':json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'}

def output(folder,verify=False):
    files=render(read(folder/'recipe.json'),read(folder/'report.json'))
    from sensitivity import extension
    files['brief.zh.md']+=extension(folder,verify)
    import robustness
    files["brief.zh.md"]+=robustness.audit(folder,verify)
    import interpretation
    files["brief.zh.md"]+=interpretation.audit(folder,verify)
    if {"extension","extensions"} & read(folder/"recipe.json").keys():
        files["brief.zh.md"]+=(folder/"extension.zh.md").read_text(encoding="utf8")
    import conclusions
    files["brief.zh.md"]+=conclusions.audit(folder,verify)
    import influence
    files["brief.zh.md"]+=influence.audit(folder,verify)
    for name,value in files.items():
        p=folder/name
        if verify:need(p.read_text(encoding='utf8')==value,'regenerated brief differs '+name)
        else:p.write_text(value,encoding='utf8')
