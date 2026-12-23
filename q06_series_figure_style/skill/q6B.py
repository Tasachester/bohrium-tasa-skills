"""样式取证。style_samples 数组按 file、box、color 指明参考图纯色样块和色板键。用中位数取色，按每通道明示 tolerance 比对，避免把文字或背景当作主色。仅适合已选定的均匀色块。"""
def check(p,root):
 from PIL import Image,ImageColor,ImageStat
 from handoff import inside
 for s in p.get('style_samples',[]):
  with Image.open(inside(root,s['file'])) as im:
   x,y,r,b=s['box'];limit=s.get('tolerance',0)
   if not (0<=x<r<=im.width and 0<=y<b<=im.height and 0<=limit<=255):raise ValueError('style sample bounds')
   patch=im.convert('RGBA').crop((x,y,r,b))
   if patch.getchannel('A').getextrema()[0]<255:raise ValueError('transparent style sample')
   rgb=ImageStat.Stat(patch.convert('RGB')).median
   target=ImageColor.getrgb(p['style']['colors'][s['color']])
   if max(abs(a-b) for a,b in zip(rgb,target))>limit:raise ValueError('style sample disagrees with '+s['color'])
