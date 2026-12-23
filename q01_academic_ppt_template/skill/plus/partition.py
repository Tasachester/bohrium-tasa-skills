"""多个图共用一个区域时，按原图比例和表格最小需求试排；显式槽位、坐标、单图按原计划。"""
from layout import measure
def arrange(figs,area,gap,root,work,style,log):
 from media import source
 from PIL import Image
 from typography import adjust_caption
 x,y,w,h=area;n=len(figs)
 if n<2 or n>6 or any(f.get('box') for f in figs):return
 ratios=[]
 for f in figs:
  r=None
  if f.get('file'):
   p=f['file'];file=source(work,p[1:]) if p.startswith('@') else source(root,p)
   if file.suffix.lower()!='.pdf':
    with Image.open(file) as g:
     l,t,u,b=f.get('crop',[0,0,1,1]);r=(u-l)*g.width/((b-t)*g.height)
  ratios.append(r)
 opts=[]
 for cols in range(1,n+1):
  rows=(n+cols-1)//cols
  if rows*cols>n+1:continue
  cw=(w-(cols-1)*gap)/cols;rh=(h-(rows-1)*gap)/rows
  if cw<48 or rh<50:continue
  score=[];boxes=[]
  for i,(f,aspect) in enumerate(zip(figs,ratios)):
   trial=dict(f)
   try:cap=adjust_caption(trial,cw,rh,style) if trial.get('caption') else 0
   except ValueError:break
   ah=rh-cap
   if ah<36:break
   if 'table' in f:
    from r1A import width
    size=f.get('pt',16);grid=f['table']
    need=sum(max(width(v,size) for v in col)+12 for col in zip(*grid))
    if ah<size*1.5*len(grid):break
    score.append(min(1,cw/max(1,need))**2*cw*ah)
   elif aspect:
    score.append(min(cw,ah*aspect)*min(ah,cw/aspect))
   else:score.append(min(cw,ah*1.5)*min(ah,cw/1.5))
   boxes.append([x+i%cols*(cw+gap),y+i//cols*(rh+gap),cw,rh])
  else:opts.append((sum(score)+min(score),cols,boxes))
 if opts:
  _,cols,boxes=max(opts)
  log['panel_grid']=dict(columns=cols,boxes=boxes,possible=[v[1] for v in opts])
  return boxes
