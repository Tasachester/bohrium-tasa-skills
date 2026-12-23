"""Authorize a delta before an image call. Reconcile independent tool receipts before use."""
import argparse, json, math
from pathlib import Path
from xml.etree import ElementTree as ET
from handoff import read, need, inside, sha
from integrity import by_id

def authorize(plan,case,order):
    need(case and order.get('case_id')==case['case_id'] and order.get('revision'),'scope case/revision mismatch')
    rows=by_id(plan['figures'])
    changes=plan.get('update',{})
    need(not set(changes)-{'add','replace'},'unknown change operation')
    ops={k:op for op in ('add','replace') for k in changes.get(op,[])}
    if changes:
        need(set(ops)==set(rows) and len(rows)==sum(len(v) for v in changes.values()),'scope delta mismatch')
    else:
        ops={k:('region' if 'edit_boxes' in f or 'edit_mask' in f else 'create') for k,f in rows.items()}
    approved=order['panels']
    need(rows and set(rows)==set(approved),'scope panel mismatch')
    for k,f in rows.items():
        job=approved[k]
        need(job['operation']==ops[k],'scope operation mismatch '+k)
        if ops[k]=='region':
            need('edit_boxes' in job or 'edit_mask' in job,'missing authorized selection')
            for field in ('source','edit_boxes','edit_mask','protected_regions'):
                need(f.get(field)==job.get(field),'scope region mismatch '+field)
            need(job['source'] in job['references'],'unbound source')
            if 'edit_mask' in job:need(job['edit_mask'] in job['references'],'unbound mask')
            if 'edit_box' in case:need(job.get('edit_boxes')==[case['edit_box']],'case edit scope mismatch')
        else:
            need('edit_boxes' not in f and 'edit_mask' not in f,'raster selection requires region workflow')
    return rows

def bind(plan,root,case,order,proof=False):
    rows=authorize(plan,case,order)
    guard=plan.get('guard',{})
    prompts=read(inside(root,guard['prompts'])) if guard.get('prompts') else None
    if prompts is not None:
        need(prompts['case_id']==case['case_id'] and set(prompts['prompts'])==set(rows),'prepared prompt panel mismatch')
    if proof:
        need(set(guard.get('receipts',{}))==set(rows),'missing or unexpected independent receipt')
    result=[]
    for k,f in rows.items():
        job=order['panels'][k]
        request=inside(root,job['request'])
        msg=request.read_text('utf-8-sig').strip()
        need(msg,'empty model request')
        if job['operation']!='region':
            need(prompts and msg.endswith(prompts['prompts'][k].strip()),'request does not contain approved panel prompt')
        refs=job['references']
        need(refs and all(sha(inside(root,path))==digest for path,digest in refs.items()),'scope reference changed')
        captured=dict(case_id=case['case_id'],revision=order['revision'],panel=k,
                      prompt_sha256=sha(request),references=refs)
        if proof:
            rec=read(inside(root,guard['receipts'][k]))
            need(all(rec.get(key)==v for key,v in captured.items()),'independent receipt context mismatch')
            model=f.get('model',{})
            need(model.get('review') and all(isinstance(rec.get(a),str) and rec[a].strip() and model.get(a)==rec[a]
                 for a in ('artifact','tool','prompt_sha256','sha256')),'model record mismatch '+k)
            need(sha(inside(root,model['file']))==rec['sha256'],'scope model bytes mismatch')
            captured.update(artifact=rec['artifact'],sha256=rec['sha256'])
        result.append(captured)
    return result

def verify_plan(plan,root,case,brief):
    permit=(brief or {}).get('authorization')
    if permit is None and 'guard' not in plan:return
    need(permit is not None,'independent authorization required')
    bind(plan,root,case,permit,True)

def confirm(out,case,brief):
    auth=(brief or {}).get('authorization')
    if not auth:return None
    audit=by_id(read(out/'mapping.json'))
    need(case['case_id']==auth['case_id'],'scope case mismatch')
    expected=by_id(brief['figures'])
    need(set(audit)==set(expected) and set(auth['panels'])<=set(audit),'scope incomplete series')
    for k,f in expected.items():
        if 'edges' in f:need(sorted(audit[k]['edges'])==sorted(f['edges']),'scope edge mismatch')
        if 'nodes' in f:
            actual=by_id(audit[k]['nodes'])
            need(set(actual)==set(by_id(f['nodes'])),'scope nodes changed')
            for n in f['nodes']:
                for role in ('label','asset','xy','label_xy'):
                    if role in n:need(actual[n['id']].get(role)==n[role],'scope '+role+' mismatch')
        if 'anchor_pairs' in f:
            svg=ET.parse(inside(out,audit[k]['svg'])).getroot()
            edges={(e.get('data-from'),e.get('data-to')):e for e in svg.iter() if 'data-from' in e.attrib}
            for pin in f['anchor_pairs']:
                edge=edges[tuple(pin['edge'])]
                first=edge.find('./{*}line')
                last=edge.find('./{*}polygon')
                values=[float(first.get(a)) for a in ('x1','y1')]+[float(z) for z in last.get('points').split()[0].split(',')]
                need(len(values)==len(pin['start_tip'])==4 and all(math.isclose(a,b,rel_tol=0,abs_tol=1e-5)
                     for a,b in zip(values,pin['start_tip'])),'scope locked arrow endpoint mismatch')
    return dict(revision=auth['revision'],changed=list(auth['panels']),checked=list(audit))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path)
    parser.add_argument('--case',type=Path,required=True)
    parser.add_argument('--order',type=Path,required=True)
    parser.add_argument('--verify',action='store_true')
    a=parser.parse_args()
    rows=bind(read(a.plan),a.plan.resolve().parent,read(a.case),read(a.order),a.verify)
    print(json.dumps({'status':'records reconciled' if a.verify else 'authorized only; no model called','panels':rows},ensure_ascii=True))
