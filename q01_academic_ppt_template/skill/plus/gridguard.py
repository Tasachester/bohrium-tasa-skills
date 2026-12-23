"""逐行校对。对于逐行照录的表格，在 figure 中加 row_evidence（从 1 起的本页证据序号，证据含每行原文）。行内各字段应按表格顺序连续出现，分隔符可为逗号、竖线或制表符。仅用于逐字转录，不用于推导、换算或重排字段。"""
import re,unicodedata
def check(row):
 def norm(t):return ' '.join(unicodedata.normalize('NFKC',str(t)).strip().split())
 for f in [row.get('figure') or {},*row.get('extra_figures',[])]:
  if 'row_evidence' not in f:continue
  idx=f['row_evidence'];refs=row.get('evidence',[])
  if type(idx)!=int or idx<1 or idx>len(refs) or len(f.get('table',[]))<2:raise ValueError('missing table source')
  src=unicodedata.normalize('NFKC',refs[idx-1]['quote'])
  chunks=[norm(x.replace('\t','|')) for x in re.split(r'[;。\r\n]',src)]
  for j,record in enumerate(f['table'][1:],2):
   cells=list(map(norm,record))
   if not all(cells) or any(re.search(r'[,|\t]',x) for x in cells):raise ValueError('ambiguous table field')
   pattern=r'(?<![\w.+-])'+r'\s*[,|\t]\s*'.join(map(re.escape,cells))+r'(?![\w./%])'
   matched=[k for k,s in enumerate(chunks) if re.search(pattern,s.replace('  ',' '))]
   if len(matched)!=1:raise ValueError('table row not supported in order: '+str(j))
   chunks.pop(matched[0])
