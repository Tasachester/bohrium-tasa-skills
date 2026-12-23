"""交付复核页按完整行而非单元格解释排除原因。按来源分表分别统计输入、保留、排除和保留待核数，支持追踪重复冲突、缺失及删失上限。另存 disposition-summary.json。"""
import collections,csv,html
from handoff import read,need
def assemble(path):
 q=read(path/'quality.json');tabs=collections.defaultdict(collections.Counter)
 with (path/'decisions.csv').open(encoding='utf-8-sig',newline='') as stream:
  for row in csv.DictReader(stream):
   label=row['row'].rsplit(':',1)[0] if ':' in row['row'] else '(single)'
   counts=tabs[label];counts['input']+=1;counts[row['disposition']]+=1
   if row['review'] and row['disposition']=='kept':counts['review']+=1
 groups=[dict(source=k,**{tag:v[tag] for tag in ('input','kept','excluded','review')}) for k,v in sorted(tabs.items())]
 for field,total in [('input',q['input']),('kept',q['output']),('excluded',q['excluded']),('review',len(q['unresolved']))]:
  need(sum(x[field] for x in groups)==total,'partition accounting mismatch: '+field)
 return dict(by_source=groups,duplicate_groups=q['duplicate_groups'],conflicts=q['conflict_groups'],exclusions=q['exclusion_reasons'],alerts=q['alerts'])
def render(path):
 s=assemble(path)
 e=lambda x:html.escape(str(x))
 body=['<h2>按来源核对行数</h2><table><tr><th>来源</th><th>输入</th><th>保留</th><th>排除</th><th>保留待核</th></tr>']
 for x in s['by_source']:body.append('<tr>'+''.join('<td>'+e(v)+'</td>' for v in x.values())+'</tr>')
 body+=['</table>',f"<p>同值重复 {s['duplicate_groups']} 组，冲突 {s['conflicts']} 组。排除原因可重叠，不能加总。</p>"]
 body+=['<p>'+e(k)+' · '+str(v)+' 行</p>' for k,v in s['exclusions'].items()]
 impact=read(path/'impact.json')
 if 'by_field' in impact:
  body+=['<h2>版本变化</h2>',
         '<p>每个旧版与同键胜出行比较一次。有效指通过该字段的数值检查。整行是否保留见下方明细。</p>',
         '<p>有变化的键 '+str(impact['affected_keys'])+' 个，旧行 '+str(impact['superseded_rows'])+' 条，胜出后仍被隔离 '+str(impact['selected_excluded'])+' 条。</p>',
         '<table><tr><th>量值</th><th>等值</th><th>值改变</th><th>由有效转无效</th><th>恢复有效</th><th>均无效</th><th>最新待核 ID</th></tr>']
  for f,info in impact['by_field'].items():
   vals=[f]+[info['transitions'][k] for k in ('same','changed','lost','restored','unusable')]+[info['review_text']]
   body.append('<tr>'+''.join('<td>'+e(v)+'</td>' for v in vals)+'</tr>')
  body.append('</table><p>逐行版本与单位见 version_cells.csv。缺测、删失和无效值均不作实测值，也不沿用旧值。</p>')
 limits=read(path/'limits.json')
 if limits:
  body+=['<details><summary>删失界限 '+str(len(limits))+' 条（不可作为实测值）</summary><table><tr><th>源行</th><th>字段</th><th>原值</th><th>界限</th><th>目标单位</th></tr>']
  for x in limits:
   body.append('<tr>'+''.join('<td>'+e(v)+'</td>' for v in [x['row'],x['field'],x['before'],x.get('operator','')+x.get('threshold','待核'),x.get('target_unit','')])+'</tr>')
  body.append('</table></details>')
 return '\n'.join(body)
