"""单次交付。python -B flow.py recipe.json ship.json --root /input --work /app/work --out /app/output。仅在计划、工单均确认且允许直接交付时使用。保留 run、inventory.json、timing.json。失败则检查运行日志，另选新工作目录。"""
import argparse,time
from pathlib import Path
from handoff import read,dump,need,inspect,versions,sha,finish
import run

def execute(recipe,ship,root,work,dest):
 root,work,dest=(p.resolve() for p in (root,work,dest))
 need(work!=dest and not work.is_relative_to(root) and not dest.is_relative_to(root) and not root.is_relative_to(work) and not root.is_relative_to(dest),'use separate inputs and outputs')
 work.mkdir(parents=True,exist_ok=True)
 need(not dest.exists() or not list(dest.iterdir()),'choose an empty delivery directory')
 folder=work/'run';need(not folder.exists() and not (work/'timing.json').exists() and not (work/'inventory.json').exists(),'choose unused workspace')
 begin=time.perf_counter();times={};label='scan';state='failed'
 try:
  case=read(root/'case.json')
  todo=read(ship);cfg=read(recipe)
  items=inspect(root);dump(work/'inventory.json',dict(case_id=case['case_id'],files=items,versions=versions(),output_contract=case.get('output_contract',{})))
  need(read(root/'case.json')==case,'case changed during scan')
  times[label]=time.perf_counter()-begin
  start=time.perf_counter();label='run'
  run.main(cfg,root,folder);times[label]=time.perf_counter()-start
  start=time.perf_counter();label='verify_and_ship'
  need(case==read(root/'case.json') and all(sha(root/i['path'])==i['sha256'] for i in items),'input changed during execution')

  need(todo.get('run_dir','run')=='run','single-run flow requires run_dir=run')
  todo['run_dir']='run'
  finish(case,work,dest,todo,root)
  need(read(dest/'result.json')['case_id']==case['case_id'],'handoff identity')
  times[label]=time.perf_counter()-start
  state='delivered_pending_review'
 finally:
  dump(work/'timing.json',dict(stages_seconds=times,wall_seconds=time.perf_counter()-begin,last=label,state=state))
if __name__=='__main__':
 ap=argparse.ArgumentParser()
 ap.add_argument('recipe',type=Path);ap.add_argument('ship',type=Path)
 for key,default in [('root','/input'),('work','/app/work'),('out','/app/output')]:ap.add_argument('--'+key,type=Path,default=Path(default))
 args=ap.parse_args();execute(args.recipe,args.ship,args.root,args.work,args.out)
