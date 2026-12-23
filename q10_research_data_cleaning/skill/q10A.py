"""检出界限。limits.json 从删失观测提取开闭方向、阈值和单位换算，保留原始字符串。仅报告界限，不将其作为定量结果；未知单位或非正比例单列。"""
import csv,re
from decimal import Decimal as D
def run(cfg,out,r):
 from records import compiled_rules,numstr
 with (out/'snapshot.csv').open(encoding='utf-8-sig',newline='') as f:cols=csv.DictReader(f).fieldnames
 rules=compiled_rules(cfg,cols);ans=[]
 with (out/'cells.csv').open(encoding='utf-8-sig',newline='') as f:
  for x in csv.DictReader(f):
   if x['reason']!='censored':continue
   rule=rules.get(x['metric'],cfg.get('rules',{}))[x['field']]
   rec={k:x[k] for k in ('row','field','before','unit','target_unit','basis')};ans.append(rec)
   match=re.fullmatch(r'\s*(<=|>=|<|>|≤|≥)\s*(.+)',x['token'])
   t=numstr(match[2],rule) if match else None
   u=x['unit'];factor=rule.get('factors',{}).get(u) if rule.get('unit_column') else 1
   offset=rule.get('unit_offsets',{}).get(u,0) if rule.get('unit_column') else 0
   if t is None or factor is None or D(str(factor))<=0:rec['review']='ambiguous limit or unit';continue
   scale=D(str(rule.get('scale',1)));shift=D(str(rule.get('offset',0)))
   threshold=(D(t)*D(str(factor))+D(str(offset)))*scale+shift
   rec.update(operator=match[1],threshold=str(threshold),unit_factor=str(factor),unit_offset=str(offset),scale=str(scale),offset=str(shift))
 return ans
