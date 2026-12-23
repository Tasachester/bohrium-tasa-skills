"""Recover editable data from an input deck and fit original visuals to slide slots."""
from pathlib import Path
import hashlib, io, json, subprocess, tempfile
from pptx.enum.shapes import MSO_SHAPE_TYPE as S
from pptx.enum.chart import XL_CHART_TYPE as CT, XL_LEGEND_POSITION
from pptx.chart.data import CategoryChartData
from pptx.util import Pt
from PIL import Image

def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda:f.read(524288), b""):
            h.update(block)
    return h.hexdigest()

def source(root, rel):
    root = Path(root).resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"File must exist under {root}: {rel}")
    return path

def extract(prs, work, key):
    """Starter inventory including groups, slide order, notes, images, tables and chart caches."""
    store = work / "media"
    store.mkdir(exist_ok=True)
    pages = []
    def walk(shapes):
        for obj in shapes:
            if obj.shape_type == S.GROUP:
                yield from walk(obj.shapes)
            else:
                yield obj
    for n,s in enumerate(prs.slides, 1):
        row = {"page": n, "objects": [], "notes": ""}
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            row["notes"] = s.notes_slide.notes_text_frame.text
            row["note_runs"] = [r.text for para in s.notes_slide.notes_text_frame.paragraphs for r in para.runs]
        for o in walk(s.shapes):
            item = {"id":o.shape_id, "name":o.name, "kind":str(o.shape_type)}
            try:
                if o.has_table:
                    item["table"] = [[c.text for c in r.cells] for r in o.table.rows]
                elif o.has_chart:
                    chart = o.chart
                    item["type"] = str(chart.chart_type)
                    item["series"] = {str(k.name):list(k.values) for k in chart.series}
                    item["categories"] = [c.label for c in chart.plots[0].categories]
                elif o.shape_type == S.PICTURE or hasattr(o,"image"):
                    img = o.image
                    name = store / (key+"-"+str(n)+"-"+str(o.shape_id)+"."+img.ext)
                    name.write_bytes(img.blob)
                    item.update(file="@"+name.relative_to(work).as_posix(),sha256=digest(name),
                                crop=[o.crop_left,o.crop_top,1-o.crop_right,1-o.crop_bottom])
                elif o.has_text_frame:
                    item["text"] = o.text
                    item["runs"] = [r.text for para in o.text_frame.paragraphs for r in para.runs]
            except Exception as e:
                item["review"] = str(e)
            row["objects"].append(item)
        pages.append(row)
    path = work / (key+"-starter.json")
    path.write_text(json.dumps(pages,ensure_ascii=False,indent=1,default=str),encoding="utf-8")
    return path.name

def picture(spec, root, work):
    rel = spec["file"]
    src = source(work,rel[1:]) if rel.startswith("@") else source(root,rel)
    meta = {"file":rel,"sha256":digest(src)}
    crop = spec.get("crop",[0,0,1,1])
    x0,y0,x1,y1 = map(float,crop)
    if not (0<=x0<x1<=1 and 0<=y0<y1<=1):
        raise ValueError("crop uses fractional left,top,right,bottom bounds, not margins")
    if src.suffix.lower()==".pdf":
        pnum = int(spec["page"])
        if pnum<1: raise IndexError("PDF pages start at 1")
        try:
            import fitz
            with fitz.open(src) as doc:
                if pnum>len(doc): raise IndexError("PDF page out of range")
                p = doc[pnum-1]
                w,h = p.rect.width,p.rect.height
                box = fitz.Rect(x0*w,y0*h,x1*w,y1*h)
                scale = min(4,2800/max(box.width,box.height))
                data = p.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=box,alpha=False).tobytes("png")
                meta["engine"]="PyMuPDF"
        except ImportError:
            with tempfile.TemporaryDirectory() as tmp:
                prefix=Path(tmp)/"page"
                subprocess.run(["pdftoppm","-cropbox","-f",str(pnum),"-l",str(pnum),
                                "-scale-to","2800","-singlefile","-png",str(src),str(prefix)],
                                capture_output=True,check=True,timeout=30)
                with Image.open(prefix.with_suffix(".png")) as im:
                    w,h=im.size
                    buf=io.BytesIO()
                    im.crop((x0*w,y0*h,x1*w,y1*h)).save(buf,"PNG")
                    data=buf.getvalue()
                meta["engine"]="pdftoppm"
        meta.update(page=pnum,crop=crop)
    else:
        data = src.read_bytes()
        if "crop" in spec:
            with Image.open(io.BytesIO(data)) as im:
                w,h = im.size
                buf = io.BytesIO()
                im.crop((x0*w,y0*h,x1*w,y1*h)).save(buf,"PNG")
                data=buf.getvalue()
            meta["crop"]=crop
    with Image.open(io.BytesIO(data)) as im:
        meta.update(pixels=list(im.size),image_sha256=hashlib.sha256(data).hexdigest())
        im.verify()
    return io.BytesIO(data),meta

def put(slide, spec, box, ph, root, work, issues, warnings):
    x,y,w,h=box
    if w<30 or h<30:
        raise ValueError("unusable visual area")
    coords=[Pt(t) for t in box]
    def native(obj,inserted):
        """Keep a true OBJECT binding when the template uses a general content slot."""
        saved={"shape":obj.shape_id,"box":box}
        if inserted:
            obj.left,obj.top,obj.width,obj.height=coords
            saved["placeholder"]=obj.placeholder_format.idx
        elif ph is not None:
            idx=ph.placeholder_format.idx
            if str(ph.placeholder_format.type).split()[0]=="OBJECT":
                # Same placeholder-transfer primitive as python-pptx insert_picture.
                # Geometry stays local to preserve full axes and the caption gap.
                ph._replace_placeholder_with(obj._element)
                saved.update(placeholder=idx,placement="populated general content placeholder")
            else:
                saved.update(container_idx=idx,placement="separate native object in nonmatching slot")
                warnings.append(f"visual not bound to incompatible placeholder {idx}; check placement")
        return saved
    if "table" in spec:
        grid=spec["table"]
        if not grid or not grid[0] or any(len(r)!=len(grid[0]) for r in grid):
            raise ValueError("nonrectangular data table")
        inserted=hasattr(ph,"insert_table")
        obj=ph.insert_table(len(grid),len(grid[0])) if inserted else slide.shapes.add_table(len(grid),len(grid[0]),*coords)
        if inserted:
            for row in obj.table.rows:row.height=Pt(h/len(grid))
            for col in obj.table.columns:col.width=Pt(w/len(grid[0]))
        size=spec.get("pt",16)
        if h/len(grid)<size*1.45:
            issues.append("table rows too dense")
        for r,row in enumerate(grid):
            for c,value in enumerate(row):
                cell=obj.table.cell(r,c)
                cell.text=str(value)
                for para in cell.text_frame.paragraphs:
                    para.font.size=Pt(size)
        return {"type":"native table",**native(obj,inserted)}
    if "series" in spec:
        from data_link import check_chart
        check_chart(spec)
        data=CategoryChartData()
        data.categories=spec["categories"]
        for name,values in spec["series"].items():
            if len(values)!=len(spec["categories"]):
                raise ValueError("category/series length mismatch")
            data.add_series(name,values)
        kind={"line":CT.LINE_MARKERS,"bar":CT.BAR_CLUSTERED,"column":CT.COLUMN_CLUSTERED}[spec["kind"]]
        inserted=hasattr(ph,"insert_chart")
        obj=ph.insert_chart(kind,data) if inserted else slide.shapes.add_chart(kind,*coords,data)
        chart=obj.chart
        chart.has_legend=len(spec["series"])>1
        if chart.has_legend:
            chart.legend.position=XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout=False
        if spec.get("unit"):
            chart.value_axis.has_title=True
            chart.value_axis.axis_title.text_frame.text=spec["unit"]
        # Office may automatically truncate clustered-bar axes even for positive
        # data. Preserve explicit limits. Never apply this policy to lines.
        if spec["kind"] in ("column","bar"):
            points=[x for series in spec["series"].values() for x in series if x is not None]
            if min(points)>=0 and max(points)>0 and "min" not in spec:
                chart.value_axis.minimum_scale=0
            if max(points)<=0 and min(points)<0 and "max" not in spec:
                chart.value_axis.maximum_scale=0
        if "min" in spec: chart.value_axis.minimum_scale=spec["min"]
        if "max" in spec: chart.value_axis.maximum_scale=spec["max"]
        return {"type":"native chart",**native(obj,inserted)}
    data,meta=picture(spec,root,work)
    iw,ih=meta["pixels"]
    scale=min(w/iw,h/ih)
    rw,rh=iw*scale,ih*scale
    bounds=[x+(w-rw)/2,y+(h-rh)/2,rw,rh]
    coords=[Pt(t) for t in bounds]
    if ph is not None and hasattr(ph,"insert_picture"):
        obj=ph.insert_picture(data)
        obj.crop_left=obj.crop_top=obj.crop_right=obj.crop_bottom=0
        obj.left,obj.top,obj.width,obj.height=coords
        meta["placeholder"]=obj.placeholder_format.idx
    else:
        obj=slide.shapes.add_picture(data,*coords)
        meta.update(native(obj,False))
    if 72/scale<110:
        warnings.append("bitmap under 110 effective ppi; inspect labels or re-extract")
    obj.name=spec.get("label",spec.get("caption","Source image"))[:100]
    if spec.get("alt"):
        obj._element.nvPicPr.cNvPr.set("descr",spec["alt"])
    meta.update(type="image",shape=obj.shape_id,box=bounds,ppi=round(72/scale))
    return meta
