"""源图保护区。逐图 protected_regions 数组指定原图 source 和像素矩形 box=[左,上,右,下]。从原图和实际模型图解码，要求同画布、保护区逐像素一致，否则重做局部编辑。"""
def check(p,root):
 from PIL import Image,ImageChops
 from handoff import inside
 for f in p['figures']:
  for lock in f.get('protected_regions',[]):
   with Image.open(inside(root,lock['source'])) as a,Image.open(inside(root,f['model']['file'])) as b:
    x,y,r,t=lock['box']
    if a.size!=b.size or not all(type(k) is int for k in (x,y,r,t)) or not(0<=x<r<=a.width and 0<=y<t<=a.height):raise ValueError('protected region invalid')
    if a.convert('RGBA').crop((x,y,r,t)).tobytes()!=b.convert('RGBA').crop((x,y,r,t)).tobytes():raise ValueError('protected pixels changed in '+f['id'])
