"""读取 Excel 时检查选中工作表的公式缓存与错误单元格。仅当任务允许且缓存完整时使用 accept_cached_formulas=true，仍需核实缓存时效。"""
def inspect(path,sheet,accept):
 import openpyxl
 from handoff import need
 formulas=[];errors=[]
 wb=openpyxl.load_workbook(path,read_only=True,data_only=False)
 try:
  for row in wb[sheet]:
   for c in row:
    if c.data_type=='f':formulas.append(c.coordinate)
    if c.data_type=='e':errors.append(c.coordinate)
 finally:wb.close()
 need(not errors,'Excel error cells: '+str(errors[:8]))
 need(not formulas or accept is True,'verify formula caches before using: '+str(formulas[:8]))
 if formulas:
  wb=openpyxl.load_workbook(path,read_only=True,data_only=True)
  try:
   present={c.coordinate for row in wb[sheet] for c in row if c.value is not None and c.data_type!='e'}
   missing=[k for k in formulas if k not in present]
   need(not missing,'missing or invalid Excel formula cache: '+str(missing[:8]))
  finally:wb.close()
 return formulas
