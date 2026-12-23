"""Seal reviewed material before publication; run an isolated recount on the preview."""
from pathlib import Path
import subprocess,sys
from handoff import sha,read,dump,need
def seal(w,case,notes):
    folder=w/'run'
    inputs=read(w/'inputs.json')
    tracked=['plan.json','values.json','run/cohort.csv','run/snapshot.csv','run/clean.csv','run/excluded.csv',
             'run/descriptive.json','run/recipe.json','run/population.json','run/crosscheck.json','run/report.json',
             'run/changes.csv','run/quality.json','run/source.json','run/versions.json']
    tracked += [x for x in ('lineage.json','join.json','join-rows.csv','disposition.csv') if (w/x).is_file()]
    snapshot=dict(version='reviewed-endpoints/1',case_id=case['case_id'],inputs=inputs,
                  files={k:sha(w/k) for k in tracked},review='run.verify + SQL crosscheck; no human sign-off implied',
                  values=read(w/'values.json'),notes=notes,units=read(w/'plan.json')['metrics'])
    dump(w/'snapshot.json',snapshot)
    return read(w/'snapshot.json')['values']
def check(root,w,out):
    proc=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(Path(__file__).with_name('recount.py')),
        '--root',str(root),'--work',str(w),'--out',str(out)],text=True,encoding='utf8',capture_output=True,timeout=100)
    dump(w/'recount-process.json',dict(rc=proc.returncode,stdout=proc.stdout,stderr=proc.stderr))
    need(proc.returncode==0,'independent report verification failed: '+proc.stderr[-600:])
    dump(w/'recount.json',__import__('json').loads(proc.stdout))
