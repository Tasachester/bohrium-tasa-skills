"""Optional publication supplement. Rebuild from the verified cohort and inspect final files."""
import csv, re, math, statistics as st
from xml.etree import ElementTree as ET
from handoff import read, dump, sha, need, inside
from pathlib import Path

def reconcile(out,filename,value,verify):
    p=out/filename
    if isinstance(value,str):
        if not verify:p.write_text(value,encoding='utf8')
        need(p.read_text(encoding='utf8')==value,'supplement text drift '+filename)
    else:
        if not verify:dump(p,value)
        need(read(p)==value,'supplement values drift '+filename)

def build(out,cfg,report,verify=False):
    if not enabled(cfg):return
    with (out/'cohort.csv').open(encoding='utf8',newline='') as f:rows=list(csv.DictReader(f))
    configs={c['id']:c for c in cfg['charts']}
    files=produce(out,cfg,configs,rows,verify)
    need(files and len(set(files))==len(files),'no matching charts or duplicate supplements')
    meta={'scope':SCOPE,'files':{n:sha(inside(out,n)) for n in files}}
    if verify:
        need(report.get('supplement_D')==meta,'supplement index drift')
        hashes=read(out/'hashes.json')
        need(set(files+['supplement_D.json','extra_D.py'])<=hashes.keys(),'incomplete supplement manifest')
    else:
        report['supplement_D']=meta
        if 'press.json' in files:
            for d in read(out/'press.json'):
                if d['action']=='relayout' and d.get('reflow')!='verified':
                    alt=d['id']+'.tiles.pdf'
                    info='Inspect the separate matrix tiles.' if (out/alt).is_file() else 'Use a wider column or split the figure.'
                    report['limitations'].append(d['id']+': requested single-column scaling below the minimum font size. '+info)
        try:import fitz
        except ImportError:
            if any(k.endswith('.pdf') for k in files):report['limitations'].append('Supplement PDF rendering not independently checked. Install PyMuPDF and rerun.')
    reconcile(out,'supplement_D.json',meta,verify)


SCOPE='中文独立图注和源行索引。仅描述实际入图观测，不自动宣称显著性。'
def enabled(cfg):return cfg.get('caption_book') is True
def produce(out,cfg,configs,rows,verify):
    from collections import Counter
    from recompute import ranks
    data=[];files=[]
    source=read(out/'source.json');info=read(out/'quality.json')
    for name,c in configs.items():
        marks=read(out/(name+'.marks.json'))
        kind=c['kind']
        title={'mean':'组均值','bar':'均值柱形图','box':'箱线与观测值','scatter':'散点图','hist':'直方图','line':'有序观测','time':'时间序列','corr':'相关矩阵'}[kind]
        rec=dict(id=name,source=source['file'],source_sha256=source['sha256'],kind=kind,cohort_n=len(rows))
        text=[f"图 {name}　{title}。"+c['caption'],f"数据来自 {source['file']}，原始 {info['input']} 行，清洗时排除 {info['excluded']} 行，本图候选 {len(rows)} 行。"]
        if kind=='corr':
            cells=[];valid=[]
            method=c.get('method','pearson')
            for cell in marks['cells']:
                x,y=cell['x'],cell['y']
                rr=[r for r in rows if r[x] and r[y]]
                a,b=([float(r[k]) for r in rr] for k in (x,y))
                if method=='spearman':a,b=ranks(a),ranks(b)
                reason='样本不足' if len(a)<c.get('min_pairs',3) else '常量' if min(len(set(a)),len(set(b)))<2 else None
                val=None if reason else st.correlation(a,b)
                d=dict(x=x,y=y,n=len(rr),rows=[r['_row'] for r in rr],r=val,reason=reason)
                cells.append(d)
                if x!=y and not reason:valid.append(d)
            pairs=[q for q in cells if q['x']!=q['y']]
            ns=[q['n'] for q in pairs]
            text.append(('Pearson 相关系数' if method=='pearson' else 'Spearman 秩相关系数')+f"按两列均有记录的行计算，色标范围为 −1 至 1。{len(pairs)} 对不同指标中有 {len(valid)} 对可估计，每对有效 n 为 {min(ns)} 至 {max(ns)}。常量或有效配对数小于 {c.get('min_pairs',3)} 时记为 NA。")
            if valid:
                m=max(valid,key=lambda q:abs(q['r']))
                text.append(f"按绝对值排序，首位为 {m['x']} 与 {m['y']}，系数 {m['r']:.4g}，n={m['n']}。该排序仅作描述，不能据此推断因果或显著性。")
            rec.update(cells=cells,method=method)
        else:
            req=[k for k in [c.get('x'),c['y'],c.get('group')] if k]
            valid=[r for r in rows if all(r[k] for k in req)]
            missing=[dict(row=r['_row'],fields=[k for k in req if not r[k]]) for r in rows if any(not r[k] for k in req)]
            text.append(f"横轴为 {c['xlabel']}，纵轴为 {c['ylabel']}。共绘入 {len(valid)} 条观测，另有 {len(missing)} 条因所需字段缺失而省略。")
            if c.get('log_x') or c.get('log_y'):text.append('、'.join(k for k,v in [('横轴',c.get('log_x')),('纵轴',c.get('log_y'))] if v)+'采用对数刻度。')
            if kind in ('mean','bar'):
                text.append({'ci95':'各组均值的误差棒表示独立观测的双侧 95% Student t 置信区间。','sem':'误差棒为均值上下各一个标准误。','sd':'误差棒为均值上下各一个样本标准差。','none':'仅显示均值，未绘制误差棒。'}[c['error']])
            if kind=='box':text.append('箱体表示第 1 至第 3 四分位数，中线为中位数，须延伸到 1.5 倍四分位距范围内的最远观测。')
            if kind=='hist':text.append('各组共用分箱，频数包含最后一个分箱的右端点。')
            if kind in ('time','line'):text.append('按横坐标排序，明确缺测处断线。')
            groups=[]
            for s in marks['series']:
                label=s['series'] or '全体'
                rr=[r for r in valid if not c.get('group') or r[c['group']]==s['series']]
                y=[float(r[c['y']]) for r in rr]
                part=dict(label=label,n=len(y),rows=[r['_row'] for r in rr],median=st.median(y))
                msg=f"{label}（n={len(y)}）"
                if kind in ('mean','bar'):
                    part.update(mean=st.mean(y),low=s['lower'],high=s['upper'],error=c['error'])
                    msg+=f"的均值为 {part['mean']:.5g}"
                    if c['error']!='none':msg+=f"，误差棒端点为 {s['lower']:.5g} 和 {s['upper']:.5g}"
                elif kind=='scatter' and c.get('association_check'):
                    x=[float(r[c['x']]) for r in rr]
                    part['r']=st.correlation(x,y) if len(y)>=3 and min(len(set(x)),len(set(y)))>1 else None
                    msg+=f"的原始尺度 Pearson r 为 {part['r']:.4g}" if part['r'] is not None else '因配对不足或变量恒定而无法估计相关'
                else:msg+=f"的观测中位数为 {part['median']:.5g}"
                groups.append(part);text.append(msg+'。')
            rec.update(groups=groups,missing=missing,n=len(valid))
            if kind=='scatter':
                counts=Counter((float(r[c['x']]),float(r[c['y']])) for r in valid)
                rec['positions']=len(counts)
                text.append(f"共 {len(counts)} 个不同坐标，其中 {sum(v>1 for v in counts.values())} 处存在重合。图示关联不代表因果关系。")
        rec['caption']=''.join(text).replace('.数据来自','. 数据来自')
        data.append(rec)
        reconcile(out,name+'.zh.txt',rec['caption'],verify)
        files.append(name+'.zh.txt')
    reconcile(out,'captions.json',data,verify)
    reconcile(out,'captions.md','# 图注\n\n'+'\n\n'.join(k['caption'] for k in data)+'\n',verify)
    return files+['captions.json','captions.md']

