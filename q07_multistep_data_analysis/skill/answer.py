"""Lead with each planned result, then the evidence. Never rank by significance."""
from handoff import dump,read,need
from brief import label,num,ptext

def make(folder):
    r=read(folder/'report.json')
    cfg=read(folder/'recipe.json')
    q=r['quality'];pop=r.get('population') or {}
    values={'purpose':cfg['purpose'],'status':r['status'],'case_id':r['case'].get('case_id'),
            'source':r['input']['file'],'basis':r['basis'],'summaries':[],'estimates':[],
            'limitations':list(r['limitations']),'charts':[],'queries':[],
            'counts':dict(input=q['input'],kept=q['output'],excluded=q['excluded'],
                          selected=pop.get('selected'),analysis_rows=pop.get('analysis_rows'))}
    lines=['# '+label(cfg['title']),'',label(cfg['purpose']),'']
    for i,t in enumerate(r['tests']):
        ref=f'report.json#/tests/{i}'
        obj={k:t.get(k) for k in ('outcome','method','group','stratum','x','levels','n','excluded','effect_name',
            'effect','effect_unit','interval_level','ci','family','adjust','p','p_adjusted','alpha','reason')}
        obj.update(pointer=ref,row_pointer=ref+'/rows' if 'rows' in t else None)
        values['estimates'].append(obj)
        if t.get('status')=='not_estimable':
            obj['decision']='unavailable';lines.append(f"- {label(t['outcome'])} 无法估计。{label(t['reason'])}。见 {ref}。")
            continue
        m=t['method'];unit=label(t['effect_unit']);name=label(t['outcome'])
        scope='';levels=t.get('levels',[])
        if m in ('welch','student','paired'):
            scope=f"{label(levels[0])} 减 {label(levels[1])} 的"+('配对' if m=='paired' else '')+'均值差'
        elif m in ('pearson','spearman','slope','ols'):
            scope=f"相对于 {label(t['x'])} 的 {label(t['effect_name'])}"
            if t.get('stratum') is not None: scope+=f"（{label(t['group'])}={label(t['stratum'])}）"
        else:scope=label(t['effect_name'])+'，组序 '+ ' / '.join(map(label,levels))
        ci=t['ci']
        hit=t['p_adjusted']<t['alpha']
        obj['decision']='reject' if hit else 'insufficient'
        band='逐项区间无法估计' if ci is None else f"{t['interval_level']:.1%} 逐项区间 [{num(ci[0])}, {num(ci[1])}]"
        n=num(t['n'])+(' 对' if m=='paired' else '')
        lines += [f"- **{name}**，{scope}为 {num(t['effect'])} {unit}，{band}。有效 n 为 {n}，未纳入 {t['excluded']} 行。"
                  f"{label(m)} 检验按 {label(t['adjust'])} 处理，判定 p 为 {ptext(t['p_adjusted'])}，α 为 {num(t['alpha'])}。"
                  +('有反对预设原假设的证据。' if hit else '现有证据不足以拒绝原假设，不能判定等效。')+f" 见 {ref}。"]
        if m in ('anova','kruskal','welch_anova'):lines.append('  总体检验不能定位到具体组对。')
        if m=='mannwhitney':lines.append('  此处比较秩分布，不能直接解释为中位数差。')
        if m=='paired' and t.get('unmatched'):lines.append(f"  仅单侧有有效值的配对键共 {len(t['unmatched'])} 个。")
        if t['p']<t['alpha']<=t['p_adjusted']:lines.append('  校正改变了判断，逐项区间不能代替校正后的判定。')
    for i,d in enumerate(r['summary']):
        ref=f'report.json#/summary/{i}'
        group='、'.join(label(k)+'='+(label(v) or '空白') for k,v in d['group'].items()) or '全体'
        values['summaries'].append(dict({k:d.get(k) for k in ('field','group','n','missing','unit','mean','median','sd')},
            pointer=ref,row_pointer=ref+'/source_rows'))
        estimate=f"均值 {num(d['mean'])}，中位数 {num(d['median'])}" if d['n'] else '没有有效读数'
        lines.append(f"- {group} 的 {label(d['field'])}（{label(d.get('unit') or '单位未声明')}）{estimate}。有效 {d['n']} 行，缺失 {d['missing']} 行。见 {ref}。")
    if cfg.get('strata_checks'):
        values['strata']=[]
        for i,t in enumerate(read(folder/'strata.json')):
            item={k:t[k] for k in ('pooled_r','centered_r','opposite_signs','n','status','reason')}
            item['pointer']=f'strata.json#/{i}';values['strata'].append(item)
            lines.append(f"- {label(t['spec']['x'])} 与 {label(t['spec']['y'])} 的总体相关为 {num(t['pooled_r'])}，组内去均值相关为 {num(t['centered_r'])}。"
                +('方向翻转，需检查组间构成。' if t['opposite_signs'] else label(t.get('reason') or '仅作描述。'))+f" 见 {item['pointer']}。")
    for c in r['charts']:
        values['charts'].append({k:c[k] for k in ('name','ledger','caption')})
        lines.append(f"- [{label(c['name'])}]({c['name']}.png)　{label(c['caption'])}　图元对应 {label(c['ledger'])}。")
    for c in r['queries']:
        values['queries'].append({k:c[k] for k in ('purpose','file','count')})
        lines.append(f"- {label(c['purpose'])} 得到 {c['count']} 行，见 {label(c['file'])}。")
    if not r['tests'] and r['summary']:lines+=['','仅有描述性结果，不作显著性推断。']
    if r['tests']:lines+=['','区间为逐项估计。上述结果不能单独确定因果或实际重要性。方法与诊断见 brief.zh.md。']
    lines+=['',f"原表 {label(values['source'])} 共 {q['input']} 行，清洗保留 {q['output']} 行，排除 {q['excluded']} 行。"]
    if pop:lines.append(f"筛选后 {pop['selected']} 行，分析表 {pop['analysis_rows']} 行。分析行数不代表独立个体数。")
    lines+=['- '+label(s) for s in values['limitations']]
    lines+=['',f"状态 {label(r['status'])}。按任务书复核交付字段。源表依据见 references.json，逐行去向见 quality.json。"]
    return values,'\n'.join(lines)+'\n'

def run(folder,verify=False):
    obj,body=make(folder)
    j=folder/'answer.json';s=folder/'answer.zh.md'
    if verify:
        need({j.name,s.name}<=set(read(folder/'hashes.json')) and read(j)==obj and s.read_text(encoding='utf8')==body,
             'answer differs from planned results')
    else:
        dump(j,obj);s.write_text(body,encoding='utf8')
