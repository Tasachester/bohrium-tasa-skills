"""打开 quality-review.html，按指标查看保留、隔离、缺失和复核清单。每条保留原表行号、原值、原单位、处置理由与可用值，空值不代填。"""
import html,csv,collections
def make(out):
 def e(x):return html.escape(str(x))
 with (out/'eligibility.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
 groups=collections.defaultdict(list)
 for x in rows:groups[x['metric'] or x['field']].append(x)
 buf=['''<!doctype html><html lang="zh"><meta charset="utf-8"><title>汇总表核对</title>
 <style>body{margin:3em auto;padding:0 3%;max-width:1350px;font:15px/1.7 system-ui;color:#193349}table{width:100%;border-collapse:collapse}td,th{border-bottom:1px solid #d5dee5;padding:.6em;text-align:left;overflow-wrap:anywhere}th{background:#e9f2f3}h2{margin-top:2em;border-top:2px solid #117969;padding-top:.6em}.excluded{background:#fff2df}.unavailable{color:#744518}.review{background:#fceeed}tr{break-inside:avoid}</style><h1>汇总表核对</h1><p>按数值单元格计数。空白不代表零。隔离行与待核数据不能直接参与分析。</p>''']
 import panel10
 buf.append(panel10.render(out))
 for k,items in sorted(groups.items()):
  tally=collections.Counter(x['status'] for x in items)
  buf+=['<h2>'+e(k)+'</h2><p>'+ '　'.join(label+' '+str(tally[z]) for z,label in [('eligible','可用'),('unavailable','缺失或删失'),('excluded','隔离'),('review','待核')])+'</p>','<div style="overflow:auto"><table style="min-width:980px"><tr><th>原行</th><th>记录键</th><th>字段</th><th>原始值</th><th>原单位</th><th>可用值</th><th>目标单位</th><th>状态</th><th>原因</th><th>留用行</th><th>规则依据</th></tr>']
  for x in sorted(items,key=lambda x:{'review':0,'excluded':1,'unavailable':2}.get(x['status'],3)):
   cols=[x[f] for f in ('row','key','field','source_token','source_unit','value','unit','status')]+[' · '.join(filter(None,[x['cell_reason'],x['row_reason'],x['review']]))]
   cols+=[x['selected_row'],x['basis']]
   buf.append('<tr class="'+e(x['status'])+'">'+''.join('<td>'+e(t)+'</td>' for t in cols)+'</tr>')
  buf.append('</table></div>')
 return '\n'.join(buf+['<p>逐格证据见 cells.csv，保留和排除原因见 decisions.csv。请按原工单核对。</p></html>'])
