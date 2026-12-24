"""Independent raster-domain tests. Compare a freshly rendered source with a decoded file."""
from PIL import Image,ImageFilter,ImageChops
import numpy as np,math

def strokes(image,m,targets):
    """Sample FWHM of transverse color profiles at known straight segments. No nominal widths as results."""
    w,h=image.size
    scale=m.get("dpi",0)/72
    if not scale:return
    rows=[]
    for a,b,c,d,nominal in sorted(targets,key=lambda t:t[4])[:90]:
        x=a*w;y=b*h;dx=c*w-x;dy=d*h-y;length=math.hypot(dx,dy)
        if length<10:continue
        r=int(math.ceil(max(7,nominal*scale*1.5+3)))
        counts=[]
        for t in (.19,.34,.46,.63,.81):
            col=x+t*dx;row=y+t*dy
            u=np.arange(-r,r+.05,.25)
            ix=np.floor(col-dy/length*u).astype(int);iy=np.floor(row+dx/length*u).astype(int)
            if ix.min()<0 or ix.max()>=w or iy.min()<0 or iy.max()>=h:continue
            pix=np.array([image.getpixel((int(i),int(j))) for i,j in zip(ix,iy)],dtype=float)
            left=pix[:4].mean(0);right=pix[-4:].mean(0)
            if np.linalg.norm(left-right)>65:continue
            amp=np.linalg.norm(pix-(left+right)/2,axis=1)
            if amp.max()<30:continue
            mask=amp>=amp.max()*.5
            center=int(np.argmin(np.abs(u)))
            if not any(mask[center-3:center+4]):continue
            ids=np.flatnonzero(mask)
            if len(ids)<2 or np.max(np.diff(ids))>1 or ids[0]==0 or ids[-1]==len(u)-1:continue
            counts.append(len(ids)*.25)
        if len(counts)>=2:rows.append(float(np.median(counts)))
    if rows:
        m.update(min_line_width_pt=min(rows)/scale,stroke_count=len(rows),stroke_min_px=min(rows),
                 linewidth_method="Minimum of median pixel FWHM per sampled segment, lines and spines only. Sampling uncertainty ±1 pixel.")
    else:m["linewidth_method"]="No unambiguous cross-sections. Cannot verify stroke width."

def ink(im):
    im=im.convert("RGB")
    w,h=im.size
    bg=tuple(int(x) for x in np.median([im.getpixel((a,b)) for a in (0,w-1) for b in (0,h-1)],axis=0))
    delta=ImageChops.difference(im,Image.new("RGB",im.size,bg))
    r,g,b=delta.split()
    return ImageChops.lighter(ImageChops.lighter(r,g),b).point(lambda x:255 if x>24 else 0)

def compare(im,ref,record,m,work):
    full=ink(im)
    bbox=full.getbbox();m["ink_box_px"]=bbox
    w,h=im.size
    m["render_size_px"]=[w,h]
    if not bbox:m["nonblank"]=False;return
    m["nonblank"]=True
    a,b,c,d=bbox
    m["min_margin_mm"]=min(a*m["width_mm"]/w,(w-c)*m["width_mm"]/w,b*m["height_mm"]/h,(h-d)*m["height_mm"]/h)
    m["edge_touch"]=a==0 or b==0 or c==w or d==h
    size=ref.size
    orig=ref.convert("L")
    dec=im.resize(size,Image.Resampling.LANCZOS)
    if work:
        work.mkdir(exist_ok=True,parents=True)
        ref.save(work/"source.png");dec.save(work/"decoded.png")
        ImageChops.difference(orig,dec.convert("L")).save(work/"difference.png")
    def edge(img):
        g=img.convert("L")
        return ImageChops.difference(g.filter(ImageFilter.MaxFilter(3)),g.filter(ImageFilter.MinFilter(3))).point(lambda x:255 if x>=32 else 0)
    first=edge(ref);second=edge(dec)
    def coverage(a,b):
        return np.asarray(a)>0,np.asarray(b.filter(ImageFilter.MaxFilter(9)))>0
    x,y=coverage(first,second)
    def ratio(x,y):return float((x&y).sum()/max(1,x.sum()))
    m["source_edge_recall"]=round(ratio(x,y),5)
    m["file_edge_precision"]=round(ratio(*coverage(second,first)),5)
    m["aspect_error"]=abs(w/h/(m["width_mm"]/m["height_mm"])-1)
    m["source_mae_gray"]=round(float(np.abs(np.asarray(orig,dtype=float)-np.asarray(dec.convert("L"))).mean()),4)
    missing=[];checked=0
    for label in record["labels"]:
        i,j,k,l=[int(round(max(0,min(1,t))*s)) for t,s in zip(label["box"],size*2)]
        p=x[j:l,i:k]
        if p.sum()<12:continue
        checked+=1;f=ratio(p,y[j:l,i:k])
        if f<.55:missing.append({"text":label["text"],"recall":round(f,3)})
    m["label_regions_checked"]=checked;m["suspect_labels"]=missing
    m["outside_labels"]=record.get("outside_labels",[])
    m["geometry_ok"]=m["aspect_error"]<=max(.01,3/min(w,h))
    m["visual_match"]=bool(m["source_edge_recall"]>=.76 and m["file_edge_precision"]>=.70 and m["source_mae_gray"]<=32 and not missing)
    m["no_clipping"]=not(m["edge_touch"] or m.get("text_beyond_page") or m["outside_labels"])
    if m.get("format")=="TIFF":strokes(im,m,record["stroke_targets"])
