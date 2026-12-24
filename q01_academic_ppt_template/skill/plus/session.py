"""一次进程执行扫描、生成和导出复核。--office 仅限用户在本机用真实 Office 导出，绝不将文件传出。"""
import argparse,time,json,sys
from pathlib import Path
import deck
def pairfile(work,root,path,plan,changes,seconds):
 import media
 pairs={'after':path}
 if 'edits' in plan:pairs['before']=media.source(root,plan['starter'])
 req={k:{'path':str(f.resolve()),'sha256':media.digest(f)} for k,f in pairs.items()}
 dest=work/'export';dest.mkdir(exist_ok=False)
 deck.write(dest/'request.json',req)
 print('Waiting for external Office export:',dest,flush=True)
 start=time.monotonic()
 while not (dest/'receipt.json').exists():
  if time.monotonic()-start>seconds:raise TimeoutError('external Office export timed out; use deck.py check with the matching PDF')
  if (dest/'failed.txt').is_file():raise ValueError('external export failed, read failed.txt')
  time.sleep(.08)
 receipt=deck.load(dest/'receipt.json')
 for k,f in pairs.items():
  if any(x!=req[k]['sha256'] for x in (receipt[k]['source'].lower(),media.digest(f))):raise ValueError('export source changed')
  if media.digest(dest/(k+'.pdf'))!=receipt[k]['pdf'].lower():raise ValueError('export pdf changed')
 for name,h in changes['inputs'].items():
  if media.digest(media.source(root,name))!=h:raise ValueError('input changed during export: '+name)
 return dest,receipt
def main():
 p=argparse.ArgumentParser(description=__doc__)
 for k in ('root','work','out','plan'):p.add_argument('--'+k,type=Path,required=True)
 p.add_argument('--office',action='store_true');p.add_argument('--timeout',type=int,default=180)
 a=p.parse_args();a.pdf=None;a.before_pdf=None
 if a.work.is_dir() and any(a.work.iterdir()):p.error('fresh work directory required')
 timeline={};start=time.perf_counter()
 for mode in ('scan','produce'):
  a.mode=mode;t=time.perf_counter();rc=deck.main(a)
  timeline[mode]=time.perf_counter()-t
  if rc:break
 timeline['total']=time.perf_counter()-start
 deck.write(a.work/'elapsed.json',timeline)
 return int(rc or 0)
if __name__=='__main__':sys.exit(main())
