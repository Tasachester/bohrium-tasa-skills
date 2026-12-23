"""Optional publication supplement. Rebuild from the verified cohort and inspect final files."""
import csv, re, math, statistics as st
from xml.etree import ElementTree as ET
from handoff import read, dump, sha, need, inside
from pathlib import Path

def reconcile(out,filename,value,verify):
    p=out/filename
    if isinstance(value,str):
        if not verify:p.write_text(value,encoding='utf8')
        need(p.read_text(encoding='utf8')==value,'supplement text drift '+filename)
    else:
        if not verify:dump(p,value)
        need(read(p)==value,'supplement values drift '+filename)

def build(out,cfg,report,verify=False):
    if not enabled(cfg):return
    with (out/'cohort.csv').open(encoding='utf8',newline='') as f:rows=list(csv.DictReader(f))
    configs={c['id']:c for c in cfg['charts']}
    files=produce(out,cfg,configs,rows,verify)
    need(files and len(set(files))==len(files),'no matching charts or duplicate supplements')
    meta={'scope':SCOPE,'files':{n:sha(inside(out,n)) for n in files}}
    if verify:
        need(report.get('supplement_B')==meta,'supplement index drift')
        hashes=read(out/'hashes.json')
        need(set(files+['supplement_B.json','extra_B.py'])<=hashes.keys(),'incomplete supplement manifest')
    else:
        report['supplement_B']=meta
        if 'press.json' in files:
            for d in read(out/'press.json'):
                if d['action']=='relayout' and d.get('reflow')!='verified':
                    alt=d['id']+'.tiles.pdf'
                    info='Inspect the separate matrix tiles.' if (out/alt).is_file() else 'Use a wider column or split the figure.'
                    report['limitations'].append(d['id']+': requested single-column scaling below the minimum font size. '+info)
        try:import fitz
        except ImportError:
            if any(k.endswith('.pdf') for k in files):report['limitations'].append('Supplement PDF rendering not independently checked. Install PyMuPDF and rerun.')
    reconcile(out,'supplement_B.json',meta,verify)

def indexed(p):
    root=ET.parse(p).getroot()
    elements=[e for e in root.iter() if e.get('id')]
    idx={e.get('id'):e for e in elements}
    need(len(idx)==len(elements),'duplicate SVG identifiers')
    return idx
def words(e):return [x.text for x in e.findall('.//{*}text')]
def close(a,b):return math.isclose(a,b,abs_tol=0.002,rel_tol=1e-8)
def frame(e):
    from svgproof import points
    (left,bottom),_,(right,top),*rest=points(e)
    need(right>left and bottom>top,'invalid axes')
    return left,bottom,right,top
def setup(c,labels):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from publication import setup as init
    init({**c,'font_pt':max(9,c.get('font_pt',9),c.get('min_font_pt',7))},labels)
    plt.rcParams.update({'axes.spines.right':False,'axes.spines.top':False,'axes.labelcolor':'#173046','axes.edgecolor':'#607487','text.color':'#173046','xtick.color':'#33485B','ytick.color':'#33485B'})
    return plt
def plates(out,stem,fig,size,labels,dpi=300):
    from PIL import Image
    from publication import normalized
    import warnings
    paths=[stem+'.'+x for x in ('svg','png','pdf')]
    if fig is not None:
        import matplotlib.pyplot as plt
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter('always')
            for name,meta in zip(paths,[{'Date':None},{},{'CreationDate':None,'ModDate':None}]):
                fig.savefig(out/name,dpi=dpi,facecolor='white',metadata=meta)
            plt.close(fig)
            need(not any('Glyph' in str(s.message) or 'constrained_layout' in str(s.message) for s in w),'supplement font or layout failure')
    svg=ET.parse(out/paths[0]).getroot()
    text=normalized(' '.join(''.join(e.itertext()) for e in svg.findall('.//{*}text')))
    need(all(normalized(x) in text for x in labels),'missing supplementary labels')
    with Image.open(out/paths[1]) as im:
        need(all(abs(a-b*dpi)<1.1 for a,b in zip(im.size,size)) and abs(im.info['dpi'][0]-dpi)<.1,'supplement raster size')
        need(im.convert('L').getextrema()[0]<150,'blank supplement')
    try:import fitz
    except ImportError:return paths
    with fitz.open(out/paths[2]) as doc:
        need(len(doc)==1 and doc[0].get_fonts() and all(doc.extract_font(f[0])[3] for f in doc[0].get_fonts()),'supplement PDF font embedding')
        page=doc[0]
        need(all(abs(a-b*72)<.02 for a,b in zip([page.rect.width,page.rect.height],size)),'supplement PDF bounds')
        need(all(normalized(x) in normalized(page.get_text()) for x in labels),'supplement PDF text')
        need(min(page.get_pixmap(colorspace=fitz.csGRAY).samples)<180,'blank PDF')
    return paths


SCOPE='同单位独立组均值图的共享纵轴比较，保留每幅原图。'
def enabled(cfg):return 'panel_set' in cfg
def produce(out,cfg,configs,rows,verify):
    from svgproof import points
    from publication import PALETTE,MARKERS
    ids=cfg['panel_set']
    need(isinstance(ids,list) and 2<=len(ids)<=4 and len(set(ids))==len(ids),'choose 2 to 4 different mean panels')
    charts=[configs[i] for i in ids]
    c=charts[0];g=c.get('group');mode=c.get('error')
    need(g and mode in ['sd','sem','ci95'],'declare group and uncertainty')
    def unit(t):return cfg.get('rules',{}).get(t['y'],{}).get('target_unit') or cfg.get('units',{}).get(t['y'])
    u=unit(c)
    need(u and all(t['kind']=='mean' and not t.get('log_y') and t.get('group')==g and unit(t)==u and mode==t['error'] and t.get('xlabel')==c['xlabel'] for t in charts),'incompatible units, scales, groups or error definitions')
    need(all('limits' not in t for t in charts),'explicit limits require a custom panel design')
    order=c.get('levels',sorted({r[g] for r in rows if r[g] and r[c['y']]}))
    need(len(order)<=5 and all(len(k)<=24 for k in order),'use up to five concise group labels')
    panels=[];low=[];high=[]
    for i,t in enumerate(charts):
        available={r[g] for r in rows if r[g] and r[t['y']]}
        need(set(order)==available and order==t.get('levels',sorted(available)),'incompatible group order')
        groups=[]
        for k in order:
            rr=[r for r in rows if r[g]==k and r[t['y']]]
            yy=[float(r[t['y']]) for r in rr];n=len(yy)
            need(n>1,'singleton interval')
            m=st.mean(yy);half=st.stdev(yy)
            if mode!='sd':half/=math.sqrt(n)
            if mode=='ci95':
                from scipy.stats import t as student
                half*=float(student.isf(.025,n-1))
            groups.append(dict(label=k,n=n,rows=[r['_row'] for r in rr],mean=m,low=m-half,high=m+half))
            low.append(m-half);high.append(m+half)
        panels.append(dict(id=t['id'],letter='ABCD'[i],title=t['ylabel'],groups=groups))
    pad=(max(high)-min(low))*.15 or max(1,abs(max(high))*.1)
    lo,hi=min(low)-pad,max(high)+pad
    err={'sd':'sample SD','sem':'SEM','ci95':'95% t CI'}[mode]
    size=(7.1,4.15 if len(ids)==2 else 7.8)
    labels=['Mean ('+u+')',c['xlabel'],err,*[s['letter']+'   '+s['title'] for s in panels],*order]
    fig=None
    if not verify:
        plt=setup(c,labels)
        fig,axes=plt.subplots((len(ids)+1)//2,2,sharey=True,squeeze=False,figsize=size,layout='constrained')
        fig.suptitle('Group means   /   '+err,fontsize=11,fontweight='bold')
        for ax,p in zip(axes.flat,panels):
            letter=p['letter']
            ax.patch.set_gid('frame-'+letter)
            ax.set_title(letter+'   '+p['title'],loc='left',fontsize=10,fontweight='bold',pad=10)
            ax.set_ylim(lo,hi);ax.set_xlim(-.5,len(order)-.5)
            ax.grid(axis='y',color='#d9e1e7',linewidth=.55)
            ax.set_axisbelow(True)
            for j,b in enumerate(p['groups']):
                ax.plot([j,j],[b['low'],b['high']],color='#1e374b',lw=1.3,gid=f'err-{letter}-{j}',zorder=2)
                ax.plot([j,j],[b['low'],b['high']],marker='_',ms=8,ls='none',color='#1e374b')
                ax.plot(j,b['mean'],marker=MARKERS[j],ms=4.5,ls='none',color=PALETTE[j],gid=f'mu-{letter}-{j}',zorder=4)
            rot=45 if max(map(len,order))>7 or len(order)>3 else 0
            ax.set_xticks(range(len(order)),[f"{b['label']}\n(n={b['n']})" for b in p['groups']],rotation=rot,ha='right' if rot else 'center',fontsize=8)
            ax.tick_params(axis='y',labelleft=True)
            ax.set_xlabel(c['xlabel'])
        if len(ids)%2:axes.flat[-1].set_visible(False)
        fig.supylabel(labels[0],fontsize=10)
        fig.canvas.draw()
        for ax in list(axes.flat)[:len(ids)]:
            boxes=[t.get_window_extent() for t in ax.get_xticklabels()]
            need(not any(a.overlaps(b) for a,b in zip(boxes,boxes[1:])),'abbreviate overlapping panel labels')
    files=plates(out,'panels',fig,size,labels,max(t.get('dpi',350) for t in charts))
    idx=indexed(out/'panels.svg')
    for panel in panels:
        k=panel['letter'];left,bottom,right,top=frame(idx['frame-'+k])
        def coord(j,v):return left+(j+.5)*(right-left)/len(order),bottom+(v-lo)*(top-bottom)/(hi-lo)
        for j,b in enumerate(panel['groups']):
            actual=points(idx[f'err-{k}-{j}'])
            target=[coord(j,b[key]) for key in ['low','high']]
            need(len(actual)==2 and all(close(a,bv) for pt,tr in zip(actual,target) for a,bv in zip(pt,tr)),'interval SVG coordinates')
            mark=idx[f'mu-{k}-{j}'].find('.//{*}use')
            need(all(close(float(mark.get(axis)),v) for axis,v in zip('xy',coord(j,b['mean']))),'mean SVG coordinates')
    cap='Independent group means with '+err+'. Shared vertical scale in '+u+'. Group names and effective n appear under each point. '+' '.join(p['letter']+' = '+p['title']+'.' for p in panels)
    reconcile(out,'panels.json',dict(panels=panels,unit=u,ylim=[lo,hi],error=mode,caption=cap),verify)
    reconcile(out,'panels.txt',cap,verify)
    return files+['panels.json','panels.txt']

