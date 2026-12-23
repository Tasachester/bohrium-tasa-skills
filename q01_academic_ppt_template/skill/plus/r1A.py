"""原生表格阅读版。默认依文字宽度分列、数值右齐、表头强调和垂直居中。表格内设 fit_columns=false 可保留原样。空间不足要求拆表，不降低指定字号。"""
from pptx.util import Pt
from pptx.enum.text import PP_ALIGN,MSO_ANCHOR
import unicodedata,re,math
def width(t,size):
 def u(c):
  if unicodedata.east_asian_width(c) in ('F','W'):return 1.
  if c in ' .,:il1':return .32
  if c.isupper() or c in 'MWm%':return .76
  return .56
 return max(sum(map(u,s))*size for s in str(t).split('\n'))
def fit(obj,spec,w,h,size,issues):
 if not spec.get('fit_columns',True):return
 grid=spec['table'];m=len(grid[0]);n=len(grid)
 def number(v):return bool(re.fullmatch(r'[−+\-<>≤≥~]?\s*\d[\d.,−+\-eE]*\s*(?:[%°μA-Za-z/²³]+)?',str(v)))
 # Reserve unbreakable tokens first, distribute spare width by outstanding demand.
 preferred=[];floor=[]
 for col in zip(*grid):
  preferred.append(max(width(x,size) for x in col)+16)
  floor.append(max([size+12]+[width(t,size)+12 for x in col for t in ([str(x)] if number(x) else re.findall(r'[!-~]+',str(x)))]))
 if sum(floor)>w:
  issues.append('table: unsplittable column values; widen or split')
  return
 residual=w-sum(floor);demands=[max(0,a-b) for a,b in zip(preferred,floor)]
 widths=[f+residual*(d/sum(demands) if sum(demands) else 1/m) for d,f in zip(demands,floor)]
 for j,col in enumerate(obj.table.columns):col.width=Pt(widths[j])
 heights=[]
 for i,row in enumerate(grid):
  lines=max(sum(max(1,math.ceil(width(s,size)/max(1,widths[j]-11))) for s in str(t).split('\n')) for j,t in enumerate(row))
  heights.append(size*1.28*lines+6)
  for j,t in enumerate(row):
   cell=obj.table.cell(i,j);cell.vertical_anchor=MSO_ANCHOR.MIDDLE
   cell.margin_left=cell.margin_right=Pt(5);cell.margin_top=cell.margin_bottom=Pt(2)
   for para in cell.text_frame.paragraphs:
    para.space_after=para.space_before=Pt(0)
    para.alignment=PP_ALIGN.RIGHT if (i and number(t)) or (not i and n>1 and all(number(x[j]) for x in grid[1:])) else PP_ALIGN.LEFT
    if not i:para.font.bold=True
 if sum(heights)>h:issues.append('table: row wrapping exceeds space; split or expand')
 else:
  for row,y in zip(obj.table.rows,heights):row.height=Pt(y+(h-sum(heights))/n)
