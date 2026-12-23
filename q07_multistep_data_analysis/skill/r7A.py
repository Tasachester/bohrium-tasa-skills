"""离线简报。运行后打开 briefing.html 查看组别、分母、均值、个别检验区间、原图及局限。图像内嵌，无需服务器。报告仅作审阅，主合同另按题意交付。"""
def make(out):
 from handoff import read,inside
 import html,base64
 r=read(out/'report.json');cfg=read(out/'recipe.json');q=r['quality']
 def e(x):return html.escape(str(x)) if x!=None else '—'
 def fmt(v):return '—' if v is None else format(v,'.7g')
 body=['''<!doctype html><html lang="zh"><meta charset="utf-8"><title>分析简报</title>
 <style>body{font:16px/1.6 system-ui;color:#17344c;max-width:950px;margin:4% auto;padding:0 3%}h1{font-size:32px}h2{margin:2em 0 .5em;border-top:2px solid #13716c;padding-top:.45em}th{background:#edf5f4}td,th{padding:8px;border-bottom:1px solid #ccd5db;text-align:right}td:first-child,th:first-child{text-align:left}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}figure{margin:1em 0;break-inside:avoid}img{max-width:100%}figcaption,small{color:#395568}strong{color:#086862}p{overflow-wrap:anywhere}</style>''',
 '<small>'+e((r.get('case') or {}).get('case_id'))+' · '+e(r['status'])+'</small><h1>'+e(cfg['title'])+'</h1><p>'+e(cfg['purpose'])+'</p>',
 f"<p>查询提取或导入 <strong>{q['input']}</strong>　保留 {q['output']}　排除 {q['excluded']}</p>"]
 if r['input'].get('sql'):
  body.append('<details><summary>提取范围和参数</summary><pre style="white-space:pre-wrap">'+e(r['input']['sql'])+'</pre><p>'+e(r['input'].get('parameters',[]))+'</p></details>')
 if cfg.get('population_query'):
  audit=read(out/'population-proof.json')
  body.append('<p>独立查询应纳入 '+str(audit['expected'])+' 个键，实际提取 '+str(audit['actual'])+' 个。已逐键核对，无缺漏、额外键或重复。</p>')
 if r.get('population'):
  pop=r['population']
  body.append(f"<p>筛选后保留 {pop['selected']} 行，排除 {len(pop['filtered'])} 行。重塑后的分析表有 {pop['analysis_rows']} 行，行数不能直接视作独立样本量。</p>")
 for qry in r['queries']:body.append('<p>'+e(qry['purpose'])+' · '+str(qry['count'])+' 行 · '+e(qry['file'])+'</p>')
 if r['summary']:
  body+=['<h2>各组数据</h2><table><tr><th>分组</th><th>指标</th><th>单位</th><th>有效</th><th>缺失</th><th>均值</th><th>中位数</th><th>样本标准差</th></tr>']
  for s in r['summary']:
   group=' / '.join(k+'='+str(v) for k,v in s['group'].items()) or '总体'
   cells=[group,s['field'],s['unit'],s['n'],s['missing']]+[fmt(s.get(k)) for k in ['mean','median','sd']]
   body.append('<tr>'+''.join('<td>'+e(x)+'</td>' for x in cells)+'</tr>')
  body.append('</table>')
 for i,t in enumerate(r['tests']):
  body.append('<h2>'+e(t.get('outcome'))+' · '+e(t.get('method'))+'</h2>')
  if t.get('n_pairs') is not None:body.append('<p>配对前有效数 '+e(t['eligible_n'])+'，完整配对 '+e(t['n_pairs'])+' 对，未匹配 '+e(t['unmatched'])+'</p>')
  if 'stratum' in t:body.append('<p>'+e(t.get('group'))+' = '+e(t['stratum'])+'</p>')
  if t.get('effect') is None:body.append('<p>无法估计。'+e(t.get('reason'))+'</p>');continue
  body.append('<p>'+e(t['effect_name'])+' '+e(' / '.join(map(str,t.get('levels',[]))))+'　<strong>'+fmt(t['effect'])+' '+e(t['effect_unit'])+'</strong></p>')
  if t.get('ci'):body.append('<p>逐项 '+format(t['interval_level'],'.1%')+' 区间 ['+', '.join(map(fmt,t['ci']))+']</p>')
  if t.get('n') is not None:body.append('<p>分析样本量 '+e(t['n'])+'　原始 p = '+fmt(t.get('p'))+'</p>')
  for warning in t.get('warnings',[]):body.append('<p>'+e(warning)+'</p>')
  body.append('<p>'+e(t.get('adjust'))+' · p = '+fmt(t.get('p_adjusted'))+' · '+e(t.get('interpretation'))+'</p><small>report.json#/tests/'+str(i)+'</small>')
 for fig in r['charts']:
  png=base64.b64encode(inside(out,fig['name']+'.png').read_bytes()).decode('ascii')
  body.append('<figure><img alt="'+e(fig['caption'])+'" src="data:image/png;base64,'+png+'"><figcaption>'+e(fig['caption'])+'</figcaption></figure>')
 body+=['<h2>范围与局限</h2><p>'+e(cfg['basis'])+'</p>']+['<p>'+e(x)+'</p>' for x in r['limitations']]
 return '\n'.join(body+['<small>'+e(r['input'].get('file'))+' · report.json / cohort.csv / changes.csv</small></html>'])
