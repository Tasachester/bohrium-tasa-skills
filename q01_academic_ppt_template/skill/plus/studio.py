"""Use native indices, one-based slides, dimensions in points."""
import csv,io,hashlib,json,math,sys
from pathlib import Path
from pptx.util import Pt
import template,layout,media,data_link
def need(cond,msg):
 if not cond:raise ValueError(msg)
def inventory(path):
 p=template.open_deck(path)
 def describe(s):
  item=dict(id=s.shape_id,name=s.name,box=layout.bounds(s))
  if s.is_placeholder:item.update(idx=s.placeholder_format.idx,kind=str(s.placeholder_format.type).split()[0])
  if s.has_text_frame:item['text']=s.text
  if s.has_table:item['table']=[[c.text for c in r.cells] for r in s.table.rows]
  if s.has_chart:item['series']=[dict(name=x.name,values=list(x.values)) for x in s.chart.series]
  if hasattr(s,'shapes'):item['children']=[describe(x) for x in s.shapes]
  return item
 return dict(size=[p.slide_width/12700,p.slide_height/12700],sha256=media.digest(Path(path)),
  layouts=[dict(name=l.name,slots=[describe(x) for x in l.placeholders]) for m in p.slide_masters for l in m.slide_layouts],
  pages=[dict(page=i,objects=[describe(x) for x in s.shapes],notes=s.notes_slide.notes_text_frame.text if s.has_notes_slide and s.notes_slide.notes_text_frame else '') for i,s in enumerate(p.slides,1)])
def dataset(path,key,columns,order=None,delimiter=',',encoding='utf-8-sig',partial=False):
 path=Path(path);blob=path.read_bytes()
 rows=csv.reader(io.StringIO(blob.decode(encoding),newline=''),delimiter=delimiter,strict=True)
 header=next(rows);fields=[key,*columns]
 need(columns and len(set(fields))==len(fields) and all(header.count(x)==1 for x in fields),'ambiguous data headers')
 found={};indices=[header.index(x) for x in fields]
 last=rows.line_num
 for record,r in enumerate(rows,2):
  start=last+1;last=rows.line_num
  need(len(r)==len(header),'row width changed at '+str(rows.line_num))
  cells=[r[i] for i in indices];label=cells[0]
  need(label.strip()==label and label and label not in found,'blank or duplicate key at '+str(rows.line_num))
  found[label]=(cells,rows.line_num,start,record)
 order=list(found) if order is None else list(order)
 need(order and len(order)==len(set(order)) and set(order)<=set(found) and (partial or set(order)==set(found)),'check changed category set')
 return dict(table=[fields]+[found[k][0] for k in order],source=path.name,sha256=hashlib.sha256(blob).hexdigest(),lines=[found[k][1] for k in order],omitted=sorted(set(found)-set(order)),records=[found[k][3] for k in order],line_spans=[[found[k][2],found[k][1]] for k in order])
def decimal_value(text):
 from decimal import Decimal
 import re
 token=str(text).strip().replace("−","-")
 need(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",token),"missing or ambiguous decimal value")
 v=Decimal(token)
 need(v.is_finite() and len(v.as_tuple().digits)<=512 and abs(v.as_tuple().exponent)<=512,"decimal outside supported precision")
 return v
def chart(grid,kind='column',**options):
 h,*rows=grid
 need(len(h)>1 and len(set(h))==len(h) and rows and all(len(x)==len(h) for x in rows),'invalid grid')
 result=dict(categories=[str(x[0]) for x in rows],series={str(name):[data_link._number(str(r[j]), str(name)) for r in rows] for j,name in enumerate(h[1:],1)},kind=kind,**options)
 need(len(set(result['categories']))==len(rows),'ambiguous category')
 data_link.check_chart(result)
 return result

def compare(saved,expect,where):
 need(len(saved)==len(expect),where+' length')
 for i,(x,y) in enumerate(zip(saved,expect)):
  if isinstance(y,(int,float)):
   wanted=decimal_value(y)
   ok=x is not None and decimal_value(x)==wanted
   if not ok and x is not None and where=="worksheet series":
    ok=decimal_value(x)==decimal_value(format(float(wanted),".16G"))
  else:ok=x==y
  need(ok,f'{where} item {i+1} expected {y!r}, observed {x!r}')
def verify(path,bindings):
 p=template.open_deck(path);results=[]
 for page,sid,spec in bindings:
  need(1<=page<=len(p.slides),'page out of range')
  def walk(shapes):
   for s in shapes:
    yield s
    if hasattr(s,'shapes'):yield from walk(s.shapes)
  obj,=[s for s in walk(p.slides[page-1].shapes) if s.shape_id==sid]
  entry=dict(page=page,shape=sid)
  if 'table' in spec:
   a=[[c.text for c in r.cells] for r in obj.table.rows]
   need(a==[[str(t) for t in r] for r in spec['table']],f'p{page} table changed')
   entry.update(table=a)
  else:
   ch=obj.chart;labels=list(map(str,spec['categories']));names=list(spec['series'])
   data_link.check_chart(spec)
   compare([str(c.label) for c in ch.plots[0].categories],labels,'chart categories')
   compare([s.name for s in ch.series],names,'chart series')
   book=ch.part.chart_workbook.xlsx_part.blob;sheet,values=data_link._workbook(book)
   def value(i,j):return values.get(data_link._letters(j)+str(i),(None,None))[0]
   compare([value(i+2,1) for i in range(len(labels))],labels,'workbook categories')
   compare([value(1,i+2) for i in range(len(names))],names,'workbook headers')
   for j,s in enumerate(ch.series):
    target=spec['series'][s.name]
    compare(s.values,target,'native series')
    compare([value(i+2,j+2) for i in range(len(labels))],target,'worksheet series')
   lo=ch.value_axis.minimum_scale;hi=ch.value_axis.maximum_scale
   data_link.check_chart({**spec,**{k:v for k,v in [('min',lo),('max',hi)] if v is not None}})
   entry.update(references=links(ch,spec,sheet),sheet=sheet,workbook_sha256=hashlib.sha256(book).hexdigest(),categories=labels,series=spec['series'])
  results.append(entry)
 return dict(pages=len(p.slides),sha256=media.digest(Path(path)),objects=results)
if __name__=='__main__':
 for f in sys.argv[1:]:print(json.dumps(inventory(f),ensure_ascii=False))

def new(template_path):
 p=template.open_deck(template_path)
 ids=p.slides._sldIdLst
 for el in list(ids):p.part.drop_rel(el.rId);ids.remove(el)
 for el in p._element.xpath("./p:custShowLst|./p:extLst/p:ext[*[local-name()='sectionLst']]"):el.getparent().remove(el)
 return p
def add(p,design,notes,fields=None):
 ls=[l for m in p.slide_masters for l in m.slide_layouts]
 if isinstance(design,str):
  chosen,=[l for l in ls if l.name==design]
 else:chosen=ls[design]
 s=p.slides.add_slide(chosen)
 for idx,t in (fields or {}).items():s.placeholders[idx].text=str(t)
 s.notes_slide.notes_text_frame.text=notes
 return s
def visual(slide,spec,idx=None,box=None,root=Path('.')):
 ph=slide.placeholders[idx] if idx!=None else None
 box=box or layout.bounds(ph)
 need(box and min(box[2:])>0,'specify an existing slot or [x,y,w,h] pt')
 errors=[];warnings=[]
 item=media.put(slide,spec,box,ph,Path(root),Path(root),errors,warnings)
 need(not errors,' | '.join(errors));item['warnings']=warnings
 return item


def links(chart,spec,sheet):
 """Check native category links separately from the visible cache and cell values."""
 from xml.etree import ElementTree as ET
 from pptx.enum.chart import XL_CHART_TYPE as CT
 kinds={'column':(CT.COLUMN_CLUSTERED,), 'line':(CT.LINE,CT.LINE_MARKERS),'bar':(CT.BAR_CLUSTERED,)}
 kind=spec.get('kind','chart')
 if kind in kinds:need(chart.chart_type in kinds[kind],'chart type differs from request')
 if spec.get('unit'):
  ax=chart.value_axis
  need(ax.has_title and ax.axis_title.text_frame.text==spec['unit'],'value-axis unit differs')
 ser=ET.fromstring(chart.part.blob).findall('./{*}chart/{*}plotArea/*/{*}ser')
 need(len(ser)==len(spec['series']),'series count')
 correct=[]
 count=len(spec['categories'])
 for j,series in enumerate(ser,2):
  for tag,c,r,n in [('tx',j,1,1),('cat',1,2,count),('val',j,2,count)]:
   refs=series.findall('{*}'+tag+'/*')
   need(len(refs)==1 and refs[0].tag.rsplit('}',1)[-1] in ('strRef','numRef'),'missing series reference '+tag)
   ref=refs[0]
   col=data_link._letters(c)
   region=col+str(r)
   if tag!='tx':region+=':'+col+str(r+n-1)
   want=sheet.replace("'","''")
   fs=ref.findall('{*}f')
   need(len(fs)==1 and fs[0].text,'missing cell reference')
   f=fs[0].text
   name,_,reg=f.rpartition('!')
   need(name in (sheet,"'"+want+"'") and reg.replace('$','')==region and all(a in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:$' for a in reg),
        f'series {j-1} {tag} expects {sheet}!{region}, observed {f}')
   cache=ref.find('{*}numCache')
   if cache is None:cache=ref.find('{*}strCache')
   need(cache is not None,'missing native cache '+region)
   pts=cache.findall('{*}pt');total=cache.find('{*}ptCount')
   need(total is not None and total.get('val')==str(n) and sorted(int(p.get('idx')) for p in pts)==list(range(n)),'bad cache indices '+region)
   if tag=="val":
    key=list(spec["series"])[j-2]
    for point in pts:
     index=int(point.get("idx"))
     expected=spec["series"][key][index]
     need(decimal_value(point.findtext("{*}v"))==decimal_value(expected),
          f"changed native cache {key}, point {index+1}")
   correct.append(f)
 return correct

def endpoint(data,first,second,*,key,places,unit):
 """Make one signed comparison from lexical source cells. Explicit group order and key."""
 from decimal import Decimal,localcontext,ROUND_HALF_UP
 head,*rows=data['table']
 need(first!=second and head[0] not in (first,second) and 0<=places<=12,'review metric and precision')
 matches=[i for i,r in enumerate(rows) if r[0]==key]
 need(len(matches)==1,'unresolved category')
 i=matches[0];r=rows[i]
 a,b=[decimal_value(r[head.index(k)]) for k in (first,second)]
 need(a.is_finite() and b.is_finite(),'missing or nonfinite endpoint')
 with localcontext() as ctx:
  ctx.prec=1600
  delta=b-a
  disp=delta.quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP)
  need(not delta or disp,'nonzero difference rounded to zero, increase precision')
  sign='高' if delta>0 else '低' if delta<0 else '持平'
  value=f'{abs(disp):.{places}f}'
  text=f'{second}比{first}{sign}{value}{unit}' if delta else f'{second}与{first}持平（相差{value}{unit}）'
  return dict(source=data['source'],line=data['lines'][i],record=data['records'][i] if 'records' in data else None,sha256=data['sha256'],key=key,
         first=first,second=second,first_value=str(a),second_value=str(b),delta=str(delta),
         direction=sign,display=value,unit=unit,text=text)

