"""一键复算。在可交付代码的任务中，把完整运行目录复制给接收者，在目录内运行 python -B reproduce.py --root 原始输入目录。核对源摘要，隔离重算，并比较清洗、推断、图件原始标记与报告数值。不得运行未知来源的脚本。"""
import tempfile,subprocess,sys,argparse,json
from pathlib import Path
from handoff import sha,read,inside
def reproduce(base,root):
 cp=read(base/'checkpoint.json')
 for name,digest in cp['inputs'].items():
  if sha(inside(root,name))!=digest:raise ValueError('source digest changed '+name)
 for name,digest in read(base/'hashes.json').items():
  if sha(inside(base,name))!=digest:raise ValueError('delivery digest changed '+name)
 with tempfile.TemporaryDirectory() as tmp:
  out=Path(tmp)/'fresh'
  subprocess.run([sys.executable,'-B',str(base/'run.py'),str(base/'recipe.json'),'--root',str(root),'--out',str(out)],check=True)
  subprocess.run([sys.executable,'-B',str(base/'verify.py'),str(out),'--root',str(root)],check=True)
  for name in ('clean.csv','excluded.csv','cohort.csv','tests.json','descriptive.json','changes.csv'):
   if (base/name).exists() or (out/name).exists():
    if sha(base/name)!=sha(out/name):raise ValueError('numeric replay mismatch '+name)
  def semantic(p):
   r=read(p/'report.json')
   return [r['quality'],r['tests'],r['summary'],[(a['caption'],read(p/a['ledger']).get('series'),read(p/a['ledger']).get('cells')) for a in r['charts']]]
  if semantic(base)!=semantic(out):raise ValueError('report or marks mismatch')
 print('Reproduced tables, estimates, report and figure data')
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True)
 reproduce(Path(__file__).resolve().parent,ap.parse_args().root.resolve())
