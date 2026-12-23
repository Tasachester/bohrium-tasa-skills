"""Extend stylematch with approved square icon envelopes and portable, digest-pinned role profiles."""
import argparse, json, re
from pathlib import Path
from tempfile import TemporaryDirectory
from stylematch import transfer, Reference, pixels, sha, require, fields, tag, unique

def load(path):
    return json.loads(path.read_text('utf-8-sig'),object_pairs_hook=unique)
def save(path,obj):
    with path.open('x',encoding='utf8') as fp:
        json.dump(obj,fp,ensure_ascii=False,indent=2,allow_nan=False)
def measure(svg,key):
    require(key in svg.by_id,'unknown icon box')
    box=svg.by_id[key]
    require(tag(box)=='rect','select the approved square mounting rectangle, not ink bounds')
    elem=box
    while elem is not None:
        require(not any(k in elem.attrib for k in ('transform','clip-path','mask','filter','vector-effect','scale'))
                and not re.search(r'(?i)(transform|scale|width|height|clip-path|translate|rotate)\s*:',elem.get('style','')),
                'transformed icon needs explicit measurement')
        elem=svg.parent.get(elem)
    svg.cascade(key,'width')
    w,h=[pixels(box.get(k,'')) for k in ('width','height')]
    require(w==h,'icon envelope must be square')
    return int(w) if w.is_integer() else w
def extract(plan,specfile,out,profile=None,reuse=None):
    require(plan.resolve().parent==out.resolve().parent,'keep layouts together')
    spec=load(specfile)
    base=specfile.resolve().parent
    original=load(plan)
    require(not out.exists() and (not profile or (not profile.exists() and profile.resolve()!=out.resolve())),
            'use fresh filenames')
    keys=spec.pop('icon_boxes')
    require(isinstance(keys,list) and keys and len(keys)==len(set(keys)),'unique icon box ids required')
    locked=set()
    for d in (spec,original,original['style']):
        locked|=fields(d,'locked')
    require(not {'style','icon','style.icon'}.intersection(locked),'locked icon size')
    src=(base/spec['file']).resolve()
    require(src.is_relative_to(base) and src.is_file(),'invalid reference')
    raw=src.read_bytes()
    require(sha(raw)==spec['sha256'],'reference digest changed')
    svg=Reference(raw)
    view=svg.root.get('viewBox')
    if view:
        x,y,w,h=map(float,re.split(r'[\s,]+',view.strip()))
        require([w,h]==[pixels(svg.root.get(k,'')) for k in ('width','height')],
                'normalize visual scale before sampling sizes')
    dims=[measure(svg,k) for k in keys]
    require(len(set(dims))==1,'conflicting reference icon sizes')
    # Run the original transfer, including its cascade, lock, opacity and conflict checks.
    with TemporaryDirectory(dir=plan.parent) as td:
        td=Path(td)
        # The reference specification stays beside its SVG via a local staging copy.
        (td/'sample.svg').write_bytes(raw)
        save(td/'roles.json',{**spec,'file':'sample.svg'})
        save(td/'draft.json',original)
        result=transfer(td/'draft.json',td/'roles.json',td/'layout.json')
        ready=load(td/'layout.json')
        require((td/'sample.svg').read_bytes()==raw,'reference changed during sampling')
    ready['style']['icon']=dims[0]
    roles={k:dict(value=v['after'],samples=v['evidence']) for k,v in result['roles'].items()}
    roles['icon']=dict(value=dims[0],samples=keys,unit='px',basis='approved square cell')
    bundle=dict(reference_sha256=sha(raw),spec_sha256=sha(specfile.read_bytes()),roles=roles,
                protected_colors=spec.get('protected_colors',[]),selectors=load(specfile))
    if reuse:
        require(load(reuse)==bundle,'approved profile drift')
    if profile:save(profile,bundle)
    save(out,ready)
    print(json.dumps(dict(roles={k:v['value'] for k,v in roles.items()},output=sha(out.read_bytes()),
                          approved_profile_checked=bool(reuse)),ensure_ascii=True))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('plan',type=Path)
    p.add_argument('reference',type=Path)
    p.add_argument('--out',required=True,type=Path)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--profile',type=Path)
    g.add_argument('--reuse',type=Path)
    a=p.parse_args()
    extract(a.plan,a.reference,a.out,a.profile,a.reuse)
