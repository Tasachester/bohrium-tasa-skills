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
        need(report.get('supplement_A')==meta,'supplement index drift')
        hashes=read(out/'hashes.json')
        need(set(files+['supplement_A.json','extra_A.py'])<=hashes.keys(),'incomplete supplement manifest')
    else:
        report['supplement_A']=meta
        if 'press.json' in files:
            for d in read(out/'press.json'):
                if d['action']=='relayout' and d.get('reflow')!='verified':
                    alt=d['id']+'.tiles.pdf'
                    info='Inspect the separate matrix tiles.' if (out/alt).is_file() else 'Use a wider column or split the figure.'
                    report['limitations'].append(d['id']+': requested single-column scaling below the minimum font size. '+info)
        try:import fitz
        except ImportError:
            if any(k.endswith('.pdf') for k in files):report['limitations'].append('Supplement PDF rendering not independently checked. Install PyMuPDF and rerun.')
    reconcile(out,'supplement_A.json',meta,verify)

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


SCOPE='连续坐标散点的二维频数图。保留原始散点，分组时附图合并各组。'
def enabled(cfg):return any('density_bins' in c for c in cfg.get('charts',[]))
def produce(out,cfg,configs,rows,verify):
    import numpy as np
    from matplotlib import colormaps,colors
    from matplotlib.patches import Rectangle
    from matplotlib.cm import ScalarMappable
    from svgproof import points
    files=[]
    for name,c in configs.items():
        if 'density_bins' not in c:continue
        need(c['kind']=='scatter' and not c.get('log_x') and not c.get('log_y'),'density requires a linear scatter')
        nx,ny=c['density_bins']
        need(all(type(n)==int and 2<=n<=60 for n in (nx,ny)),'use 2 to 60 bins per axis')
        valid=[r for r in rows if all(r[k] for k in (c['x'],c['y'],c.get('group')) if k)]
        x,y=([float(r[c[k]]) for r in valid] for k in ('x','y'))
        need(min(x)<max(x) and min(y)<max(y),'both axes must vary')
        counts,xe,ye=np.histogram2d(x,y,bins=(nx,ny))
        bins={}
        from bisect import bisect_right
        for r,a,b in zip(valid,x,y):
            idx=(min(nx-1,bisect_right(xe,a)-1),min(ny-1,bisect_right(ye,b)-1))
            bins.setdefault(idx,[]).append(r['_row'])
        cells=[dict(ix=i,iy=j,rows=ids,count=len(ids)) for (i,j),ids in sorted(bins.items())]
        need(counts.sum()==len(valid) and all(len(v)==counts[k] for k,v in bins.items()),'bin count mismatch')
        peak=int(counts.max())
        scale=colors.PowerNorm(.5,vmin=1 if peak>1 else 0,vmax=peak)
        cmap=colormaps['viridis']
        stem=name+'.density'
        size=(6.65,4.35);fig=None
        labels=[c['xlabel'],c['ylabel'],'Observations per bin',f'n = {len(valid)}']
        if not verify:
            plt=setup(c,labels)
            fig,ax=plt.subplots(figsize=size,layout='constrained')
            ax.patch.set_gid('grid-frame')
            ax.set(xlim=(xe[0],xe[-1]),ylim=(ye[0],ye[-1]),xlabel=labels[0],ylabel=labels[1])
            for (i,j),ids in bins.items():
                ax.add_patch(Rectangle((xe[i],ye[j]),xe[i+1]-xe[i],ye[j+1]-ye[j],fc=cmap(scale(len(ids))),lw=0,gid=f'bin-{i}-{j}'))
            ax.set_title('Binned observations',loc='left',fontweight='bold',pad=12)
            ax.set_title(labels[3],loc='right',fontsize=9,pad=12)
            cb=fig.colorbar(ScalarMappable(norm=scale,cmap=cmap),ax=ax,pad=.035,aspect=24)
            cb.set_ticks(sorted({1,peak,*[round(peak*(k/4)**2) for k in range(1,4) if round(peak*(k/4)**2)>1 and round(peak*(k/4)**2)<peak]}))
            cb.set_label(labels[2])
        files+=plates(out,stem,fig,size,labels,c.get('dpi',350))
        idx=indexed(out/(stem+'.svg'))
        left,bottom,right,top=frame(idx['grid-frame'])
        need(sum(k.startswith('bin-') for k in idx)==len(bins),'bin coverage')
        for (i,j),ids in bins.items():
            e=idx[f'bin-{i}-{j}']
            expected=[(left+(right-left)*(i+a)/nx,bottom+(top-bottom)*(j+b)/ny) for a,b in [(0,0),(1,0),(1,1),(0,1)]]
            xy=points(e)
            need(len(xy)>=4 and all(close(a,b) for u,v in zip(expected,xy) for a,b in zip(u,v)),'density SVG coordinates')
            need('fill: '+colors.to_hex(cmap(scale(len(ids)))) in e.find('.//{*}path').get('style',''),'density SVG count color')
        caption=f"{labels[1]} by {labels[0]}. All groups pooled. {len(valid)} observations in {len(cells)} occupied cells. {len(rows)-len(valid)} omitted. White = zero. Square-root color scale, labels show counts. Bins are left closed, last upper edge included."
        reconcile(out,stem+'.json',dict(x_edges=xe.tolist(),y_edges=ye.tolist(),cells=cells,n=len(valid),peak=peak,caption=caption),verify)
        reconcile(out,stem+'.txt',caption,verify)
        files.extend([stem+'.json',stem+'.txt'])
    return files

