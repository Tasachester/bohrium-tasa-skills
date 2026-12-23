"""Find only unique literal references marked for search. No guess on a near match."""
import argparse
from pathlib import Path
import json
from evidence import _read,_sha,_fold,_locate
from deck import load

def resolve(plan,root,inventory):
    outstanding={}
    rows=[]
    for n,slide in enumerate(plan["slides"],1):
        for j,e in enumerate(slide.get("evidence",[]),1):
            if e.get("loc")!="find":continue
            note=dict(page=n,ref=j)
            rows.append(note)
            try:
                name=Path(e["file"])
                if name.is_absolute() or ".." in name.parts:raise ValueError("input path must be relative")
                path=(root/name).resolve()
                if root not in path.parents or not path.is_file():raise ValueError("source not in input")
                rel=path.relative_to(root).as_posix()
                if rel.casefold() in ("case.json","task.md") or rel.casefold().startswith('environment/'):
                    raise ValueError("task material is not a paper reference")
                if "occurrence" in e:raise ValueError("set the locator explicitly for a repeated occurrence")
                q=e.get("quote","")
                if not isinstance(q,str) or not q.strip():raise ValueError("provide exact text, visually locate image-only evidence")
                note.update(file=rel)
                outstanding.setdefault(path,[]).append((e,note,_fold(q)))
            except Exception as ex:note.update(error=str(ex))
    for path,entries in outstanding.items():
        try:
            h=_sha(path)
            if inventory.get(entries[0][1]['file'])!=h:raise ValueError("source absent or changed since scan")
            blocks,meta=_read(path)
            folded=[(loc,_fold(s)) for loc,s in blocks.items()]
            if h!=_sha(path):raise ValueError("source changed during read")
        except Exception as ex:
            for e,note,q in entries:note.update(error=str(ex))
            continue
        for e,note,q in entries:
            matches=[]
            for loc,block in folded:
                if q not in block:continue
                try:start,repeat=_locate(block,q,None)
                except ValueError:continue
                if start is None:continue
                matches.append(dict(loc=loc,repeat=repeat,excerpt=block[max(0,start-60):start+len(q)+60]))
                if len(matches)>=4:break
            note.update(matches=matches,sha256=h,backend=meta['backend'])
            if len(matches)==1 and not matches[0]['repeat']:
                e["loc"]=note["located"]=matches[0]["loc"]
            else:note["error"]="ambiguous locator" if matches else "no literal hit"
    return rows

def run(root,work,draft,target):
    root,work,draft,target=[Path(x).resolve() for x in (root,work,draft,target)]
    if root==work or root in work.parents or target==draft or work not in target.parents:
        raise ValueError("use a fresh file under a separate work directory")
    evidence_log=target.with_name(target.name+".locations.json")
    if target.exists() or evidence_log.exists():raise ValueError("choose a fresh target")
    plan=load(draft)
    indexed={x['file']:x.get('sha256') for x in load(work/'sources.json')['files']}
    rows=resolve(plan,root,indexed)
    bad=[r for r in rows if 'error' in r]
    with evidence_log.open('x',encoding='utf8') as f:json.dump(rows,f,ensure_ascii=False,indent=2)
    print(f"{len(rows)-len(bad)}/{len(rows)} unique refs. See {evidence_log}. Check scope and signs manually.")
    if bad:return 1
    with target.open('x',encoding='utf8') as f:json.dump(plan,f,ensure_ascii=False,indent=2)
    return 0
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k,v in dict(root='/input',work='/app/work',draft='/app/work/draft.json',target='/app/work/plan.json').items():
        p.add_argument('--'+k,default=v)
    raise SystemExit(run(**vars(p.parse_args())))
