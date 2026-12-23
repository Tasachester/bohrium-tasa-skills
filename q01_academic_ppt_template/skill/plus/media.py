"""Recover editable data from an input deck and fit original visuals to slide slots."""
from pathlib import Path
import hashlib, io, json, subprocess, tempfile
from pptx.enum.shapes import MSO_SHAPE_TYPE as S
from pptx.enum.chart import XL_CHART_TYPE as CT, XL_LEGEND_POSITION
from pptx.chart.data import CategoryChartData
from pptx.util import Pt
from PIL import Image

def east_asian_font(font, family):
    """Set the East Asian typeface separately from the Latin slot used by font.name."""
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement
    props=font._element
    face=props.find(qn("a:ea"))
    if face is None:
        face=OxmlElement("a:ea")
        props.insert_element_before(face,"a:cs","a:sym","a:hlinkClick","a:hlinkMouseOver","a:extLst")
    face.set("typeface",family)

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
                    if spec.get("font"):para.font.name=spec["font"]
                    if spec.get("east_asian"):
                        from pptx.oxml.xmlchemy import OxmlElement
                        from pptx.oxml.ns import qn
                        props=para.font._element
                        el=props.find(qn("a:ea"))
                        if el is None:
                            el=OxmlElement("a:ea")
                            props.insert_element_before(el,"a:cs","a:sym","a:hlinkClick","a:hlinkMouseOver","a:extLst")
                        el.set("typeface",spec["east_asian"])
        import r1A
        r1A.fit(obj,spec,w,h,size,issues)
        if spec.get('wide'):
            from pptx.dml.color import RGBColor
            palette=spec.get('journal_palette',{})
            fills=(palette.get('header','193857'),palette.get('stripe','E8F0F6'),'FFFFFF' if palette else 'F6F9FB')
            for i,line in enumerate(grid):
                for j,_ in enumerate(line):
                    cell=obj.table.cell(i,j)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb=RGBColor.from_string(fills[0 if not i else 1 if i%2 else 2])
                    for p in cell.text_frame.paragraphs:
                        p.font.bold=not i or not j
                        p.font.color.rgb=RGBColor.from_string('FFFFFF' if not i else palette.get('body','18374F'))
        saved=native(obj,inserted)
        descr=spec.get("alt") or spec.get("caption")
        if descr:
            try:obj._element.xpath(".//p:cNvPr")[0].set("descr",str(descr))
            except Exception:warnings.append("could not set native table description")
        return {"type":"native table",**saved}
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
        points=[x for series in spec["series"].values() for x in series if x is not None]
        if points and min(points)<0:
            from pptx.enum.chart import XL_TICK_LABEL_POSITION
            chart.category_axis.tick_label_position=XL_TICK_LABEL_POSITION.LOW
        if spec.get("category_title"):
            chart.category_axis.has_title=True
            chart.category_axis.axis_title.text_frame.text=str(spec["category_title"])
        if spec["kind"]=="line" and len(spec["series"])>1:
            from pptx.enum.chart import XL_MARKER_STYLE as M
            styles=(M.CIRCLE,M.SQUARE,M.DIAMOND,M.TRIANGLE,M.X,M.PLUS)
            for i,series in enumerate(chart.series):
                series.marker.style=styles[i%len(styles)]
                series.marker.size=7
        chart.has_legend=len(spec["series"])>1
        if spec.get('wide') and spec["kind"]=="line":
            from pptx.dml.color import RGBColor
            for j,series in enumerate(chart.series):
                color=RGBColor.from_string(('145CA4','B84C20','007567','69458B')[j%4])
                series.format.line.color.rgb=color
                series.format.line.width=Pt(2.6)
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb=color
                series.marker.format.line.color.rgb=color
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
        if "pdf_table" in (spec.get("data") or {}):
            from pptx.enum.chart import XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
            from pptx.dml.color import RGBColor
            plot=chart.plots[0]
            plot.vary_by_categories=False
            plot.gap_width=60
            chart.category_axis.reverse_order=True
            chart.value_axis.tick_label_position=XL_TICK_LABEL_POSITION.LOW
            if min(points)<0:
                chart.value_axis.minimum_scale=spec["min"]
                chart.value_axis.maximum_scale=spec["max"]
                chart.value_axis.major_unit=abs(spec["min"])/(2 if spec["max"] else 4)
                chart.value_axis.crosses_at=0
                chart.category_axis.tick_label_position=XL_TICK_LABEL_POSITION.LOW
            else:
                chart.value_axis.maximum_scale=max(points)*1.30
            chart.font.name="Microsoft YaHei"
            palette=spec.get('journal_palette',{})
            chart.font.color.rgb=RGBColor.from_string(palette.get('title','14354B'))
            fill=chart.series[0].format.fill
            fill.solid()
            fill.fore_color.rgb=RGBColor.from_string(palette.get('section','126E75'))
            if spec.get('paper_focus'):
                for idx,key in enumerate(spec['categories']):
                    if key in spec['paper_focus']:continue
                    muted=chart.series[0].points[idx].format.fill
                    muted.solid()
                    muted.fore_color.rgb=RGBColor.from_string("A3B6C4")
            plot.has_data_labels=True
            labels=plot.data_labels
            labels.show_value=True
            labels.position=XL_LABEL_POSITION.OUTSIDE_END
            labels.number_format=spec["numeric_format"]
            labels.font.size=Pt(spec["chart_pt"])
            labels.font.bold=True
            labels.font.color.rgb=RGBColor.from_string(palette.get('title','14354B'))
        if spec.get("chart_pt"):
            size=Pt(spec["chart_pt"])
            chart.font.size=size
            if chart.has_legend:chart.legend.font.size=size
            for axis in [chart.category_axis,chart.value_axis]:
                axis.tick_labels.font.size=size
                if axis.has_title:
                    for para in axis.axis_title.text_frame.paragraphs:
                        para.font.size=size
                        for run in para.runs:run.font.size=size
        if spec.get('journal_palette') and spec.get('kind')=='bar':
            # Charts have their own text tree. A latin typeface alone may leave CJK labels
            # to a different application default even when slide text is correct.
            family=spec.get('east_asian') or 'Microsoft YaHei'
            east_asian_font(chart.font,family)
            for axis in [chart.category_axis,chart.value_axis]:
                east_asian_font(axis.tick_labels.font,family)
                if axis.has_title:
                    for para in axis.axis_title.text_frame.paragraphs:
                        east_asian_font(para.font,family)
                        for run in para.runs:
                            east_asian_font(run.font,family)
        saved=native(obj,inserted)
        descr=spec.get("alt") or spec.get("caption")
        if descr:
            try:obj._element.xpath(".//p:cNvPr")[0].set("descr",str(descr))
            except Exception:warnings.append("could not set native chart description")
        return {"type":"native chart",**saved}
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
