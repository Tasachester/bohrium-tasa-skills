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
        need(report.get('supplement_C')==meta,'supplement index drift')
        hashes=read(out/'hashes.json')
        need(set(files+['supplement_C.json','extra_C.py'])<=hashes.keys(),'incomplete supplement manifest')
    else:
        report['supplement_C']=meta
        if 'press.json' in files:
            for d in read(out/'press.json'):
                if d['action']=='relayout' and d.get('reflow')!='verified':
                    alt=d['id']+'.tiles.pdf'
                    info='Inspect the separate matrix tiles.' if (out/alt).is_file() else 'Use a wider column or split the figure.'
                    report['limitations'].append(d['id']+': requested single-column scaling below the minimum font size. '+info)
        try:import fitz
        except ImportError:
            if any(k.endswith('.pdf') for k in files):report['limitations'].append('Supplement PDF rendering not independently checked. Install PyMuPDF and rerun.')
    reconcile(out,'supplement_C.json',meta,verify)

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


SCOPE='较大的相关矩阵按原顺序分页，每格给出配对样本数和不可估标记。'
def enabled(cfg):return any('matrix_tiles' in c for c in cfg.get('charts',[]))
def produce(out,cfg,configs,rows,verify):
    from matplotlib.colors import LinearSegmentedColormap,to_hex,Normalize
    from matplotlib.cm import ScalarMappable
    from matplotlib.patches import Rectangle
    from publication import luminance
    from recompute import ranks
    from svgproof import points
    files=[]
    for name,c in configs.items():
        if 'matrix_tiles' not in c:continue
        n=c['matrix_tiles']
        need(c['kind']=='corr' and type(n)==int and 3<=n<=6,'matrix_tiles requires a correlation chart and 3 to 6 cells per side')
        fields=c['fields'];N=len(fields)
        narrow=cfg.get('press',{}).get('width_mm')==85
        if narrow:n=min(n,4)
        parts=math.ceil(N/n)
        chunks=[range(i*N//parts,(i+1)*N//parts) for i in range(parts)]
        keys=[c.get('labels',{}).get(f,f) for f in fields]
        need(max(map(len,keys))<=14,'provide shorter unique matrix labels')
        method=c.get('method','pearson')
        metric='Pearson r' if method=='pearson' else 'Spearman rho'
        cmap=LinearSegmentedColormap.from_list('r',['#8C3610','#FAFAF6','#064970'])
        scale=Normalize(vmin=-1,vmax=1)
        cells=[];size=(85/25.4,86/25.4) if narrow else (5.9,4.95)
        for a,I in enumerate(chunks):
            for b,J in enumerate(chunks):
                stem=f'{name}.tile-{a+1}-{b+1}'
                labels=[metric,*[keys[i] for i in list(I)+list(J)]]
                subset=[]
                for i in I:
                    for j in J:
                        rr=[r for r in rows if r[fields[i]] and r[fields[j]]]
                        u,v=([float(r[fields[k]]) for r in rr] for k in (i,j))
                        reason='insufficient' if len(rr)<c.get('min_pairs',3) else 'constant' if min(len(set(u)),len(set(v)))<2 else None
                        if method=='spearman':u,v=ranks(u),ranks(v)
                        val=None if reason else max(-1.,min(1.,st.correlation(u,v)))
                        color='#d6d9de' if reason else to_hex(cmap(scale(val)))
                        subset.append(dict(i=i,j=j,n=len(rr),r=val,reason=reason,rows=[r['_row'] for r in rr],tile=stem+'.svg',color=color))
                cells+=subset
                fig=None
                if not verify:
                    plt=setup(c,labels)
                    if narrow:plt.rcParams.update({'font.size':8,'axes.titlesize':9})
                    fig,ax=plt.subplots(figsize=size,layout='constrained')
                    ax.set(xlim=(0,len(J)),ylim=(len(I),0))
                    ax.set_xticks([x+.5 for x in range(len(J))],[keys[j] for j in J],rotation=32,ha='right')
                    ax.set_yticks([y+.5 for y in range(len(I))],[keys[i] for i in I])
                    ax.set_title(f'Rows {I.start+1}–{I.stop}    /    Columns {J.start+1}–{J.stop}',loc='left',fontsize=9,fontweight='bold',pad=10)
                    ax.patch.set_gid('tile-frame')
                    for d in subset:
                        i=d['i'];j=d['j'];x=j-J.start;y=i-I.start
                        ax.add_patch(Rectangle((x,y),1,1,fc=d['color'],ec='white',lw=1,gid=f'fill-{i}-{j}'))
                        ink='#ffffff' if luminance(d['color'])<.179 else '#000000'
                        val='NA' if d['r'] is None else format(d['r'],'z.2f')
                        ax.text(x+.5,y+.5,val+'\nn='+str(d['n']),ha='center',va='center',fontsize=8 if narrow else 9,color=ink,gid=f'coef-{i}-{j}')
                    for side in ax.spines.values():side.set_visible(False)
                    ax.tick_params(length=0,pad=5)
                    cb=fig.colorbar(ScalarMappable(norm=scale,cmap=cmap),ax=ax,shrink=.85,pad=.04,ticks=[-1,-.5,0,.5,1])
                    cb.set_label(metric)
                    fig.canvas.draw()
                    for seq in (ax.get_xticklabels(),ax.get_yticklabels()):
                        boxes=[t.get_window_extent() for t in seq]
                        need(not any(g.overlaps(f) for g,f in zip(boxes,boxes[1:])),'shorten tile labels')
                    need(all(t.get_window_extent().width<ax.bbox.width/len(J) and t.get_window_extent().height<ax.bbox.height/len(I) for t in ax.texts),'matrix tile overflow')
                files+=plates(out,stem,fig,size,labels,c.get('dpi',350))
                idx=indexed(out/(stem+'.svg'))
                l,bt,r,t=frame(idx['tile-frame'])
                for d in subset:
                    i,j=d['i'],d['j']
                    key=f'{i}-{j}'
                    val='NA' if d['r'] is None else format(d['r'],'z.2f')
                    need(words(idx['coef-'+key])==[val,'n='+str(d['n'])],'tile coefficient or n')
                    e=idx['fill-'+key]
                    need('fill: '+d['color'] in e.find('.//{*}path').get('style',''),'matrix tile color')
                    x,y=points(e)[0]
                    need(close(x,l+(r-l)*(j-J.start)/len(J)) and close(y,t+(bt-t)*(i-I.start)/len(I)),'matrix tile coordinates')
        cap=metric+' on pairwise complete observations. Fixed range [-1, 1]. Each n counts measured pairs. NA marks insufficient pairs or constant values. '+' '.join(f'{k} = {f}.' for k,f in zip(keys,fields))
        try:import fitz
        except ImportError:fitz=None
        if fitz is not None:
            pdfs=[f for f in files if f.startswith(name+'.tile-') and f.endswith('.pdf')]
            book=name+'.tiles.pdf'
            if not verify:
                with fitz.open() as doc:
                    for pdf in pdfs:
                        with fitz.open(out/pdf) as page:doc.insert_pdf(page)
                    doc.set_toc([[1,pdf[len(name)+1:-4],i+1] for i,pdf in enumerate(pdfs)])
                    doc.save(out/book,garbage=3,deflate=True,no_new_id=True)
            with fitz.open(out/book) as doc:
                need(len(doc)==len(pdfs),'tile book coverage')
                for page,pdf in zip(doc,pdfs):
                    with fitz.open(out/pdf) as src:
                        need(page.get_pixmap().samples==src[0].get_pixmap().samples,'tile book order or render')
            files.append(book)
        elif verify and (out/(name+'.tiles.pdf')).is_file():
            raise ValueError('PyMuPDF required to verify existing matrix book')
        reconcile(out,name+'.tiles.json',dict(fields=fields,keys=keys,method=method,limits=[-1,1],cells=cells,caption=cap),verify)
        reconcile(out,name+'.tiles.txt',cap,verify)
        files.extend([name+'.tiles.json',name+'.tiles.txt'])
    return files

