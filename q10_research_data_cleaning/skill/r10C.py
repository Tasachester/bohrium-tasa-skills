"""交接前复算。即使 files 只交付清洗 CSV 或报告，也识别其所在的运行目录，核验来源、处置台账与交付件；目标文件被篡改或记录不全会阻止交接。"""
def reconcile(src,files,root):
 from handoff import inside,read
 from verify import check
 checked=set()
 for f in files:
  p=inside(src,f);d=p.parent
  if not any((d/k).is_file() for k in ('recipe.json','progress.json','hashes.json')):continue
  if not (d/'hashes.json').is_file():
   # Older orders place recipe.json beside the adapter's projected files.
   # Only accept this layout with the original, verified nested run.
   def occupied(name):
    x=d/name
    return x.exists() or x.is_symlink()
   markers=('hashes.json','progress.json','versions.json','rules.json','input-lock.json',
            'decisions.csv','cells.csv','quality.json','snapshot.csv')
   if (d!=src.resolve() or p.name=='recipe.json' or (d/'recipe.json').is_symlink()
       or any(occupied(name) for name in markers) or not (d/'run'/'hashes.json').is_file()
       or (d/'run').is_symlink() or (d/'run').resolve().parent!=d):
    raise ValueError('unfinished cleaning run')
   child=inside(src,'run/hashes.json').parent
   if read(d/'recipe.json')!=read(inside(child,'recipe.json')):
    raise ValueError('workspace recipe differs from nested cleaning run')
   if child not in checked:
    check(child,root,rerun=True);checked.add(child)
   continue
  if p.name!='hashes.json' and p.name not in read(d/'hashes.json'):raise ValueError('untracked cleaning file '+f)
  if d not in checked:
   check(d,root,rerun=True);checked.add(d)
