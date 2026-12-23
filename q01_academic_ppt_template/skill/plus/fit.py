"""Resolve opt-in auto layouts against real master placeholders without editing the input."""
from itertools import product
import media,template
from layout import measure

def overlap(a,b):
    x,y,w,h=a;u,v,m,n=b
    return min(x+w,u+m)-max(x,u)>1 and min(y+h,v+n)-max(y,v)>1

def choices(row,style,number,info,allowed):
    visual=([row['figure']] if row.get('figure') else [])+row.get('extra_figures',[])
    if row.get('boxes') or any('box' in f for f in visual):
        raise ValueError("choose an explicit layout when using explicit boxes")
    lines=row.get("body",[])
    if isinstance(lines,str):lines=[lines]
    need={'title':('CENTER_TITLE','TITLE')}
    if lines:need['body']=('BODY','OBJECT','SUBTITLE')
    for n,v in enumerate(visual,1):
        kind="TABLE" if "table" in v else "CHART" if "series" in v else "PICTURE"
        need['figure' if n==1 else 'figure'+str(n)]=(kind,'OBJECT')
    pins=row.get("slots",{})
    for k,v in pins.items():
        if k not in need or (type(v)!=int and v!="auto"):
            raise ValueError("auto requires active named slots, with integer idx or auto")
    if len(need)>6:raise ValueError("for dense panels choose explicit layout and slots")
    def size(role):
        value=style.get(role,{'title':32,'body':22,'caption':15}[role])
        return value[0] if isinstance(value,list) else value
    for design in info['layouts']:
        if allowed is not None and design['id'] not in allowed:continue
        W,H=info['width'],info['height']
        fixed=design['fixed']+info['masters'][design['master']]['fixed']
        obstacles=[f['box'] for f in fixed if f['box'] and 0<f['box'][2]*f['box'][3]<W*H*.25]
        options=[]
        for role,types in need.items():
            pool=[]
            for slot in design['placeholders']:
                if slot['type'] not in types or pins.get(role,'auto') not in ('auto',slot['idx']):continue
                box=slot['box']
                if not box:continue
                x,y,w,h=box
                if min(x,y)<-.1 or min(w,h)<=0 or x+w>W+.1 or y+h>H+.1:continue
                if any(overlap(box,ob) for ob in obstacles):continue
                pool.append(slot)
            options.append(pool)
        if not all(options):continue
        limit=1
        for pool in options:limit*=len(pool)
        if limit>10000:continue
        for combo in product(*options):
            if len(set(x['idx'] for x in combo))<len(combo):continue
            boxes=[x['box'] for x in combo]
            if any(overlap(a,b) for i,a in enumerate(boxes) for b in boxes[i+1:]):continue
            # Prefer ordinary horizontal headings and a consistent reading order.
            score=0;issues=[]
            if combo[0]['type']=='CENTER_TITLE':score+=22 if number==1 and not visual else -50
            if combo[0]['box'][1]>.29*H and combo[0]['type']!='CENTER_TITLE':score-=12
            if combo[0]['box'][2]<.45*W:score-=8
            for k,slot in zip(need,combo):
                box=slot['box'];w,h=box[2:]
                if k in ('body','title'):
                    text=lines if k=='body' else [row['title']]
                    height=measure(text,box,size(k),k=='body')
                    if height>h:
                        score-=30+min(50,(height-h)/h*30)
                        issues.append(f"{k} needs about {height:.0f} pt at {size(k)} pt, has {h:.0f}")
                    score+=w/W*(5 if k=='title' else 1)
                    if k=='body':score-=box[0]/W
                else:
                    idx=0 if k=='figure' else int(k[6:])-1
                    art=visual[idx];caption=art.get('caption','')
                    ch=art.get('caption_h',40) if caption else 0
                    if h-ch<36 or w<48:break
                    if caption and measure([caption],box,size('caption'),False)>ch:
                        score-=10;issues.append(f"{k} review caption height")
                    if slot['type']==need[k][0]:score+=3
                    score+=w*(h-ch)/(W*H)*40
                    score+=(box[0]/W)*idx
            else:
                score-=.3*sum(s['type'] in ('BODY','OBJECT','SUBTITLE','PICTURE','TABLE','CHART') and s not in combo for s in design["placeholders"])
                yield dict(layout=design['id'],name=design['name'],master=design['master'],
                           slots={k:v['idx'] for k,v in zip(need,combo)},fit=round(score,4),check=issues)

def assign(plan,root,report):
    auto=[(i,row) for i,row in enumerate(plan.get('slides',[]),1) if row.get('layout')=='auto']
    if not auto:return
    inventory=template.inspect(media.source(root,plan['template']))
    report['layout_choices']=[]
    for i,row in auto:
        try:
            allowed=row.get('layout_ids',plan.get('layout_ids'))
            if allowed is not None and (not isinstance(allowed,list) or not all(type(v)==int and 0<=v<len(inventory['layouts']) for v in allowed)):
                raise ValueError("layout_ids must list existing integer layout IDs")
            candidates=sorted(choices(row,{**plan.get('style',{}),**row.get('style',{})},i,inventory,allowed),
                              key=lambda r:-r['fit'])
            if not candidates:raise ValueError("no compatible native layout. Choose explicit layout and boxes or narrow the material")
            best=candidates[0]
            row.update(layout=best['layout'],slots=best['slots'])
            report['layout_choices'].append(dict(page=i,selected=best,alternatives=candidates[1:4]))
            report['warnings'].extend(f"p{i} {s}" for s in best['check'])
        except Exception as exc:report['issues'].append(f"p{i} layout: {exc}")
