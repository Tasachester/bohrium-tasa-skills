"""Inspect real model renders before accepting them. Read-only; never generates the artwork."""
import argparse, json, math
from pathlib import Path
from PIL import Image,ImageChops,ImageColor
from handoff import need,inside,read,dump,sha

def box(im,xy):
    need(isinstance(xy,list) and len(xy)==4 and all(type(x)==int for x in xy),'pixel box needs four integers')
    l,t,r,b=xy
    need(0<=l<r<=im.width and 0<=t<b<=im.height,'pixel box outside image')
    return im.crop(xy)

def picture(path):
    with Image.open(path) as im:
        need(getattr(im,'n_frames',1)==1,'use one complete still per panel')
        im.load()
        return im.convert('RGBA')

def fingerprint(sample,paper):
    bg=Image.new('RGB',sample.size,paper)
    bg.paste(sample,mask=sample.getchannel('A'))
    channels=ImageChops.difference(bg,Image.new('RGB',sample.size,paper)).split()
    edge=ImageChops.lighter(channels[0],ImageChops.lighter(*channels[1:])).point(lambda v:255 if v>32 else 0)
    area=edge.getbbox()
    need(area is not None,'empty asset window')
    edge=edge.crop(area)
    ink=bg.crop(area)
    # Quantized colour histogram over ink only. A common grid avoids palette reordering.
    counts={}
    scale=min(1,160/max(ink.size))
    dims=tuple(max(1,round(n*scale)) for n in ink.size)
    for px,alpha in zip(ink.resize(dims).getdata(),edge.resize(dims).getdata()):
        if alpha<128:continue
        k=tuple(c//32 for c in px)
        counts[k]=counts.get(k,0)+1
    need(counts,'asset too thin or too faint for pixel comparison')
    sig=list(edge.resize((24,24),Image.Resampling.BOX if hasattr(Image,'Resampling') else Image.BOX).getdata())
    return dict(rgb=list(ink.resize((24,24),Image.Resampling.BOX if hasattr(Image,"Resampling") else Image.BOX).getdata()),bbox=area,aspect=edge.width/edge.height,fill=sum(sig)/(255*len(sig)),grid=sig,
                colors={k:v/sum(counts.values()) for k,v in counts.items()})

def compare(a,b):
    # Histogram intersection with one-bin neighbours handled by comparing marginals via CDFs.
    def diff(axis):
        return sum(abs(sum(v for k,v in a['colors'].items() if k[axis]<=i)-
                       sum(v for k,v in b['colors'].items() if k[axis]<=i)) for i in range(7))/7
    scores=dict(shape=sum(abs(x-y) for x,y in zip(a['grid'],b['grid']))/(255*576),
                color=sum(diff(i) for i in range(3))/3,
                aspect=abs(math.log(a['aspect']/b['aspect'])))
    return {k:round(v,5) for k,v in scores.items()}

def inspect(plan,root,ref):
    need(bool(plan['figures']),'empty series')
    series={};alerts=[];panels=[];seen=set()
    paper=ImageColor.getrgb(plan['style']['colors']['paper'])
    need(set(ref['panels'])=={p['id'] for p in plan['figures']},'incomplete panels')
    for f in plan['figures']:
        ident=f['id'];arg=ref['panels'][ident];nodes=f['nodes']
        need(ident not in seen and len(nodes)==f['count'] and [n['asset'] for n in nodes]==f['order'],'count/order or panel id')
        seen.add(ident)
        model=f['model'];path=inside(root,model['file'])
        img=picture(path)
        actual=sha(path)
        need(model.get('sha256',actual)==actual and arg.get('sha256',actual)==actual,'wrong model version')
        need(len({n['id'] for n in nodes})==len(nodes) and set(arg['boxes'])=={n['id'] for n in nodes},'map every instance exactly once')
        result=dict(id=ident,model_sha256=actual,dimensions=img.size,objects=[],protected=[])
        used=set()
        for node in nodes:
            label=node['id'];asset=node['asset'];xy=arg['boxes'][label]
            sample=box(img,xy)
            need(tuple(xy) not in used,'one region used twice')
            used.add(tuple(xy))
            need(asset in plan['assets'],'unknown asset')
            sig=fingerprint(sample,paper)
            if asset not in series:
                anchor=ref.get('references',{}).get(asset)
                if anchor:
                    source=inside(root,anchor['file'])
                    data=picture(source)
                    group=fingerprint(box(data,anchor['box']),paper)
                    series[asset]=(group,dict(file=anchor['file'],box=anchor['box'],sha256=sha(source)))
                else:
                    series[asset]=(sig,dict(panel=ident,node=label,box=xy,sha256=actual))
            base,loc=series[asset]
            delta=compare(base,sig)
            deviations=[k for k,threshold in [('shape',.13),('color',.12),('aspect',.20)] if delta[k]>threshold]
            meta={}
            from registration import position
            meta["position"]=position(arg,node,xy,sig,img,f)
            if meta["position"]["review"]:deviations.append("position")
            from appearance import compare_local
            local=compare_local(base,sig)
            delta["local_color"]=local
            if local is not None and local>.2:deviations.append("local_color")
            result['objects'].append(dict(**meta,node=label,asset=asset,box=xy,reference=loc,distance=delta,review=list(deviations)))
            if deviations:
                alerts.append(dict(panel=ident,node=label,asset=asset,box=xy,check=deviations,
                      instruction='对照原稿检查提示的实例、位置和局部配色。保留周围图例、标签、其他节点与全部连线，核实后再局部编辑。'))
        for lock in arg.get('unchanged',[]):
            source=inside(root,lock['file']);orig=picture(source)
            old=box(orig,lock['box']);new=box(img,lock.get('target',lock['box']))
            need(old.size==new.size and old.tobytes()==new.tobytes(),ident+' protected pixels changed')
            result['protected'].append(dict(source=lock['file'],source_sha256=sha(source),box=lock['box'],target=lock.get('target',lock['box'])))
        from registration import orientation
        orientation(f,result,alerts)
        from appearance import links
        links(img,f,arg,paper,result,alerts)
        panels.append(result)
    need(set(ref.get('references',{}))<=set(series),'unused asset reference')
    return dict(status='review_drift' if alerts else 'review_content',panels=panels,alerts=alerts,
                manual=['source and instance count','arrow endpoints','all text and units','scientific colors and legends','font and scale','actual tool record'])

def main():
    a=argparse.ArgumentParser()
    a.add_argument('plan',type=Path);a.add_argument('regions',type=Path);a.add_argument('report',type=Path)
    opts=a.parse_args()
    need(not opts.report.exists(),'choose a new report name')
    doc=inspect(read(opts.plan),opts.plan.parent,read(opts.regions))
    dump(opts.report,dict(doc,plan_sha256=sha(opts.plan),regions_sha256=sha(opts.regions)))
    print(doc['status'],len(doc['alerts']))
if __name__=='__main__':main()
