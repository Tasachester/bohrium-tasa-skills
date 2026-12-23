"""Join a source register to the whole series, then to actual SVG groups and the mapping."""
from collections import Counter
from hashlib import sha256
from xml.etree import ElementTree as ET
from handoff import need, read, inside
from integrity import reuse, by_id

def check(brief, plan, rules, previous=None, out=None):
    if not brief or 'instances' not in brief:
        return None
    rows=brief['instances']
    need(isinstance(rows,list) and rows,'empty instance register')
    idx={}
    for row in rows:
        key=(row['panel'],row['id'])
        need(all(isinstance(x,str) and x.strip() for x in (*key,row['layer'],row['asset'],row['source'])),
             'incomplete instance identity')
        need(type(row['stage']) is int and row['stage']>0,'positive stage ordinal required')
        need(key not in idx,'duplicate instance in register')
        idx[key]=row
    figures=reuse(previous,plan,rules)[0] if previous else plan['figures']
    by_id(figures)
    seen=set()
    mapped=by_id(read(out/'mapping.json')) if out else None
    if mapped is not None:
        need(set(mapped)==set(by_id(figures)),'ledger panel set changed')
    counts=Counter()
    evidence=[]
    for f in figures:
        panel=f['id']
        nodes=f['nodes']
        need(len(nodes)==f['count'],'ledger count mismatch')
        if mapped is not None:
            entry=mapped[panel]
            need(entry['nodes']==nodes and entry['count']==len(nodes),'ledger mapping mismatch')
            svg=ET.parse(inside(out,entry['svg'])).getroot()
            groups=[e for e in svg if 'data-asset' in e.attrib]
            need(len(groups)==len(nodes)==sum('data-asset' in e.attrib for e in svg.iter()),
                 'ledger nested or missing object group')
        for stage,n in enumerate(nodes,1):
            key=(panel,n['id'])
            need(key in idx and key not in seen,'ledger absent or duplicate object '+str(key))
            seen.add(key)
            row=idx[key]
            actual_stage=n.get('stage',stage)
            need(type(actual_stage) is int and row['stage']==actual_stage==stage,'ledger stage mismatch '+str(key))
            asset=rules['assets'][n['asset']]
            actual={'asset':n['asset'],'label':n['label'],'layer':n.get('layer','objects'),'source':asset['source']}
            for k,v in actual.items():
                need(v==row[k],'ledger '+k+' mismatch '+str(key))
            raw=row.get('file_sha256')
            fragment=row.get('fragment_sha256')
            need(raw or fragment,'independent file or fragment digest required')
            if raw:
                need(raw==asset.get('sha256') and (asset.get('file') or asset.get('svg_file') or fragment),
                     'ledger source digest mismatch '+str(key))
            if fragment:
                need(fragment==sha256(asset['fragment'].encode('utf8')).hexdigest(),'ledger fragment mismatch '+str(key))
            if out:
                g=groups[stage-1]
                need(g.get('id')=='node-'+n['id'] and g.get('data-asset')==row['asset']
                     and g.get('data-source')==row['source'] and len(g)>0 and g[0].tag.split('}')[-1]=='g',
                     'ledger SVG parent mismatch '+str(key))
                need([t.text for t in g.findall('./{*}text')]==[s for s in row['label'].split('\n') if s],
                     'ledger SVG label mismatch '+str(key))
            counts[(panel,row['layer'],n['asset'])]+=1
            evidence.append(dict(panel=panel,stage=stage,id=n['id'],**actual,
                                 group='node-'+n['id'],file_sha256=raw,fragment_sha256=fragment))
    need(seen==set(idx),'ledger missing registered instance')
    return dict(instances=evidence,counts=[dict(panel=p,layer=l,asset=a,count=c)
                 for (p,l,a),c in sorted(counts.items())],svg_checked=bool(out))
