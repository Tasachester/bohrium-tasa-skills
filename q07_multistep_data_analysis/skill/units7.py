"""量纲核对。核查单位字典、换算目标、分组汇总、推断、缺失界与纵横坐标显式单位声明，检查长表重塑的量纲一致性。在 unit-paths.json 中列出来源，缺少声明时不从自然语言猜测。"""
def audit(cfg):
 from handoff import need
 sources={}
 def record(field,unit,where):
  if unit is None:return
  need(isinstance(unit,str) and unit.strip(),'blank unit declaration '+field)
  log=sources.setdefault(field,[])
  if log:need(log[0]['unit']==unit,'unit conflict '+field+' between '+log[0]['at']+' and '+where)
  log.append(dict(at=where,unit=unit))
 for k,v in cfg.get('units',{}).items():record(k,v,'units')
 for k,d in cfg.get('rules',{}).items():
  record(k,d.get('target_unit'),'rules.target_unit')
  if d.get('unit_column'):
   from records import decimal
   for u,f in d['factors'].items():
    need(decimal(f)>0 and (u!=d['target_unit'] or decimal(f)==1),'nonpositive factor or nonidentity target '+k)
 for i,d in enumerate(cfg.get('describe',[])):
  for k in d['fields']:record(k,d.get('units',{}).get(k),'describe '+str(i))
 for key in ('tests','charts'):
  for i,d in enumerate(cfg.get(key,[])):
   for axis,term in [('x','x_unit'),('y','unit' if key=='tests' else 'y_unit')]:
    if axis in d:record(d[axis],d.get(term),key+' '+str(i))
 for k,d in cfg.get('outcome_bounds',{}).items():record(k,d.get('unit'),'outcome_bounds')
 melt=cfg.get('melt')
 if melt:
  for k in melt['columns']:
   if k in sources:record(melt['value'],sources[k][0]['unit'],'melt '+k)
 return sources
