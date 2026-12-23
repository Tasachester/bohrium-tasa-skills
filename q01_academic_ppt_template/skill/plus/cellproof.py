"""核对原生表格和导出件中的行列归属，避免同一页换位后全页数字仍全部出现。"""
import unicodedata,re
from itertools import accumulate
def flat(t):
 return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(t)).replace('−','-').replace('\xad',''))
def inspect(slide,spans,record):
 results=record['table_cells']=[]
 for obj in slide.shapes:
  if not obj.has_table:continue
  if obj.rotation or None in (obj.left,obj.top,obj.width,obj.height) or not spans or not all('text' in s for s in spans):
   record['warnings'].append('Cannot locate table in export: '+str(obj.shape_id));continue
  tab=obj.table;xs=list(accumulate([obj.left]+[c.width for c in tab.columns]));ys=list(accumulate([obj.top]+[r.height for r in tab.rows]))
  if abs(xs[-1]-xs[0]-obj.width)>25400 or abs(ys[-1]-ys[0]-obj.height)>25400:
   record['warnings'].append('Table extent differs from cell grid. Check '+obj.name);continue
  def take(i,j,cell):
   a,b,c,d=[v/12700 for v in [xs[j],ys[i],xs[j+cell.span_width],ys[i+cell.span_height]]]
   parts=[]
   for span in spans:
    x,y,u,v=span['bbox']
    if a<=(x+u)/2<c and b<=(y+v)/2<d:parts.append(span['text'])
   return flat(''.join(parts))
  entries=[]
  for i,r in enumerate(tab.rows):
   for j,c in enumerate(r.cells):
    if c.is_spanned:continue
    entries.append((i+1,j+1,flat(c.text),take(i,j,c)))
  if not entries:continue
  digits=lambda s:re.findall(r'[+\-]?\d+(?:[.,]\d+)*(?:[eE][+\-]?\d+)?%?',s)
  for i,j,expected,seen in entries:
   state='match'
   if expected!=seen:
    state='inspect'
    swapped=bool(seen and any(other==seen and actual!=other for _,_,other,actual in entries))
    if (digits(expected) or digits(seen)) and swapped and digits(expected)!=digits(seen):
     state='wrong cell'
     record['issues'].append(f'{obj.name} R{i}C{j} value at wrong cell in PDF: {expected[:60]} vs {seen[:60]}')
    else:record['warnings'].append(f'{obj.name} R{i}C{j}: check cell location, line breaks or glyphs')
   results.append(dict(shape=obj.shape_id,row=i,col=j,native=expected,pdf=seen,state=state))
