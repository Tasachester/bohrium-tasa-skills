"""Reconcile stages from artifacts, denominator by denominator."""
import csv
from handoff import need,read,dump,sha,inside

def count(folder,name):
    with (folder/name).open(encoding='utf8',newline='') as f:
        return sum(1 for _ in csv.DictReader(f,strict=True))

def inspect(folder):
    cfg=read(folder/'recipe.json');r=read(folder/'report.json');q=r['quality']
    checkpoint=read(folder/'checkpoint.json')
    resumed=(folder/'resume.json').exists()
    if resumed:
        log=read(folder/'resume.json')
        need(log['checkpoint_sha256']==sha(folder/'checkpoint.json') and log['reused']==sorted(checkpoint['files']) and
             log['rerun']==['visualization','report'],'resume provenance mismatch')
    counts=dict(input=count(folder,'snapshot.csv'),kept=count(folder,'clean.csv'),excluded=count(folder,'excluded.csv'),
                changes=count(folder,'changes.csv'),summaries=len(r['summary']),tests=len(r['tests']),charts=len(r['charts']),
                queries=len(r['queries']))
    need(counts['input']==counts['kept']+counts['excluded'] and counts['input']==q['input'] and
         counts['kept']==q['output'] and counts['excluded']==q['excluded'],'workflow input/clean row mismatch')
    issues=[]
    def flag(stage,code,n,ref):
        if n:issues.append(dict(stage=stage,code=code,n=n,evidence=ref))
    flag('clean','rows_excluded',counts['excluded'],'excluded.csv')
    flag('clean','unresolved',len(q['unresolved']),'quality.json#/unresolved')
    if r.get('reconciliation') and not r['reconciliation']['match']:flag('import','mirror_discrepancy',1,'reconcile.json')
    pop=r.get('population')
    if pop:
        counts.update(selected=pop['selected'],filtered=len(pop['filtered']),analysis_rows=count(folder,'cohort.csv'))
        expected=pop['selected']*len(cfg['melt']['columns']) if cfg.get('melt') else pop['selected']
        need(counts['selected']+counts['filtered']==counts['kept']==pop['input'] and
             counts['analysis_rows']==expected==pop['analysis_rows'],'workflow filter or reshape mismatch')
        flag('cohort','rows_filtered',counts['filtered'],'population.json#/filtered')
    stage=[]
    def mark(name,active,*items):
        files={n:sha(inside(folder,n)) for n in items if active}
        stage.append(dict(name=name,status=('reused' if resumed and name not in ('visualization','report') else 'ran')
                          if active else 'not_requested',artifacts=files))
    mark('import',True,'source.json','snapshot.csv','references.json')
    mark('clean',True,'quality.json','clean.csv','changes.csv','excluded.csv')
    mark('queries',cfg.get('queries'),'queries.json',*[x['file'] for x in r['queries']])
    mark('cohort',bool(pop),'cohort.csv','population.json')
    mark('summary',bool(cfg.get('describe')),'descriptive.json','crosscheck.json')
    mark('inference',bool(cfg.get('tests')),'tests.json')
    for i,d in enumerate(r['summary']):
        flag('summary','missing_measurements',d['missing'],f'report.json#/summary/{i}')
    for i,t in enumerate(r['tests']):
        flag('inference','missing_interval',int(t['ci'] is None),f'report.json#/tests/{i}')
    plots=[]
    for c in r['charts']:
        marks=read(inside(folder,c['ledger']))
        n=len(marks['omitted'])+sum(len(g['rows']) for g in marks['series'])
        need(n==counts['analysis_rows'],'workflow chart denominator')
        flag('visualization','rows_omitted',len(marks['omitted']),c['ledger'])
        plots.extend([c['ledger'],*c['files']])
    mark('visualization',bool(plots),*plots)
    mark('report',True,'report.json','report.md','brief.zh.md','endpoints.json',*(['strata.json'] if cfg.get('strata_checks') else []))
    need(counts['tests']==len(cfg.get('tests',[])) and counts['charts']==len(cfg.get('charts',[])) and
         counts['queries']==len(cfg.get('queries',[])),'workflow planned item mismatch')
    return dict(stages=stage,counts=counts,issues=issues,status=r['status'],resumed=resumed,
                input_sha256=checkpoint['inputs'],case_id=r['case'].get('case_id'),
                contract_keys=(r['case'].get('output_contract') or {}).get('required_keys',[]),
                handoff='Review requested keys and paths against the case contract before handoff.')

def run(folder,verify=False):
    obj=inspect(folder);p=folder/'workflow.json'
    if verify:need(p.name in read(folder/'hashes.json') and read(p)==obj,'workflow ledger drift')
    else:dump(p,obj)

def failure(stage,cfg):
    upstream=stage not in ('visualization','report') or not any(x in cfg for x in ('tests','describe','charts'))
    return dict(step=stage,allow_resume=not upstream,
                next=('Correct the rule or inputs and recompute into a new directory.' if upstream else
                      'If only chart options, title or limits change, try --resume-from against the saved analysis. Otherwise recompute.'),
                required=['recipe.json','progress.json']+([] if upstream else ['checkpoint.json']))
