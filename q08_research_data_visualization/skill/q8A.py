"""印刷核对。contrast.json 从实际 PNG 核对非白像素范围、边缘留白和灰度分布，生成最终栏宽的一半大小的灰度打样 *.proof.png。贴边须查看原图，不能据此断定裁切。"""
from PIL import Image,ImageChops,ImageOps
def run(cfg,out,r):
 ans=[]
 for chart in r['charts']:
  k=chart['name']
  with Image.open(out/(k+'.png')) as img:
   bg=Image.new('RGB',img.size,'white');im=img.convert('RGBA');bg.paste(im,mask=im.getchannel('A'))
   gray=ImageOps.grayscale(bg);mask=gray.point(lambda v:255 if v<245 else 0)
   box=mask.getbbox()
   if not box:raise ValueError('no visible printed content in '+k)
   x,y,a,b=box;w,h=gray.size;edge=[x,y,w-a,h-b]
   proof=gray.resize((max(w//2,1),max(h//2,1)),Image.Resampling.LANCZOS)
   proof.save(out/(k+'.proof.png'),dpi=img.info.get('dpi',(300,300)))
   ans.append(dict(name=k,ink_box=box,margin_px=edge,edge_review=min(edge)==0,proof=k+'.proof.png',gray_histogram=gray.histogram()))
 return ans
