"""Honor explicit typography constraints and flag missing faces before revising an entire deck."""
import re,shutil,subprocess,math
from functools import lru_cache
from layout import measure

@lru_cache(maxsize=1)
def families():
    if not shutil.which('fc-list'):return None
    try:
        r=subprocess.run(['fc-list','--format=%{family}\n'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5,check=True)
        return set(k.strip().casefold() for line in r.stdout.decode('utf8','replace').splitlines() for k in line.split(',') if k.strip()) or None
    except (OSError,subprocess.SubprocessError):return None
def prepare(plan,case):
    scopes=[case,case.get('constraints',{}),plan]
    for r in plan['slides']:
        # Never silently shrink past the specified minimum. Report if it cannot fit.
        style={**plan.get('style',{}),**r.get('style',{})}
        updates={}
        for role,default in [('title',[32,30,28,26,24]),('body',[22,20,18]),('caption',[15,14]),('footer',[12])]:
            sizes=style.get(role,default)
            if not isinstance(sizes,list):sizes=[sizes]
            if not sizes or any(type(x) not in (int,float) or not math.isfinite(x) or x<1 or x>400 for x in sizes):
                raise ValueError(f'invalid {role} font ladder')
            minimum=0
            for scope in scopes:
                if not isinstance(scope,dict):continue
                for key in ('min_font_pt','min_font_size','min_'+role+'_pt'):
                    m=scope.get(key)
                    if isinstance(m,dict):m=m.get(role)
                    if type(m) in (int,float) and m>0:minimum=max(m,minimum)
            if minimum and min(sizes)<minimum:
                eligible=[x for x in sizes if x>=minimum]
                if not eligible and role in style:raise ValueError(f'explicit {role} font below minimum {minimum} pt')
                updates[role]=eligible or [minimum]
        if updates:r['style']={**r.get('style',{}),**updates}
def adjust_caption(f,w,h,style):
    if 'caption_h' in f or not f.get('caption'):return f.get('caption_h',40)
    ladder=style.get('caption',15)
    pt=ladder[0] if isinstance(ladder,list) else ladder
    need=measure([f['caption']],[0,0,w,h],pt,False)
    return max(40,min(math.ceil(need)+2,h*.32,h-48))
def audit(deck,plan,changes,report):
    if not changes:return
    types=[]
    for page,slide,row,log in zip(report['pages'],deck.slides,plan['slides'],changes['pages']):
        style={**plan.get('style',{}),**row.get('style',{})}
        info=dict(page=page['page'],script_runs=[],manual_checks=[])
        types.append(info)
        for field in log.get('text',[]):
            s=next((s for s in slide.shapes if s.shape_id==field['shape']),None)
            if not s or not s.has_text_frame:continue
            scripts=[]
            if re.search('[a-zA-Z]',s.text):scripts.append('font')
            if re.search(r'[\u3400-\u9fff]',s.text):scripts.append('east_asian')
            faces={}
            for key in scripts:
                face=style.get(key)
                if not face:
                    faces[key]='theme'
                    continue
                known=families()
                faces[key]=dict(name=face,available=(face.casefold() in known if known else None))
                if not known:info['manual_checks'].append(f'font inventory unavailable, verify {face} on export')
                elif face.casefold() not in known:info['manual_checks'].append(f'font missing or aliased: {face}')
            info['script_runs'].append(dict(shape=s.shape_id,role=field['role'],size=field['pt'],scripts=faces,
                                            clearance_pt=round(field['box'][3]-field['estimated_height'],1)))
            if len(scripts)>1 and 'theme' in faces.values():info['manual_checks'].append(f'mixed scripts on shape {s.shape_id}, check theme fallback')
            if field['estimated_height']>field['box'][3]+1:info['manual_checks'].append(f'inspect shape {s.shape_id} for clipped lines')
        info['manual_checks']=list(dict.fromkeys(info['manual_checks']))
        page['warnings'].extend(info['manual_checks'])
        report['warnings'].extend(f"p{page['page']} {m}" for m in info['manual_checks'])
    report['typography']=types
