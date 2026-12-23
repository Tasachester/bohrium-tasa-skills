"""Geometry and provenance compiler for approved, model-assisted series diagrams."""
import argparse, math, re, copy, json
from tempfile import TemporaryDirectory
from integrity import audit, digest, reuse, prompt_checks
from xml.etree import ElementTree as ET
from pathlib import Path
from handoff import read,dump,sha,need,inside
def add(p,tag,**kw):
    return ET.SubElement(p,tag,{k.replace("_","-"):str(v) for k,v in kw.items()})
def render(svg,png,width,height):
    try:
        import cairosvg
        cairosvg.svg2png(url=str(svg),write_to=str(png),output_width=width,output_height=height)
        engine="CairoSVG"
    except Exception:
        import fitz
        with fitz.open(stream=svg.read_bytes(),filetype="svg") as doc:
            page=doc[0];page.get_pixmap(matrix=fitz.Matrix(width/page.rect.width,height/page.rect.height)).save(str(png))
        engine="PyMuPDF"
    from PIL import Image,ImageChops
    with Image.open(png) as im:
        need(im.size==(width,height),"wrong rendered size")
        im=im.convert("RGB")
        bbox=ImageChops.difference(im,Image.new("RGB",im.size,im.getpixel((0,0)))).getbbox()
        need(bbox and min(bbox[0],bbox[1],width-bbox[2],height-bbox[3])>0,"blank or clipped preview")
    return dict(engine=engine,content_bbox=bbox,sha256=sha(png))
def safe_shape(s,colors,stage=None):
    for key,value in colors.items():s=s.replace("{"+key+"}",value)
    need("{" not in s and "<!" not in s,"unresolved palette or non-vector asset")
    base=ET.fromstring("<g>"+s+"</g>")
    for index,v in enumerate(base.iter()):
        v.tag=v.tag.split("}")[-1]
        need(v.tag in ("g","circle","path","line","ellipse","rect","polygon","polyline"),"use local vector primitives")
        for k,val in v.attrib.items():
            need(not k.lower().startswith("on") and "href" not in k.lower() and "url(" not in val.lower(),"external or active shape")
        if stage is not None and "id" in v.attrib:
            # Static fragments never refer to IDs. Repeated source IDs must not collide.
            v.set("id",f"part-{index}-{stage}")
    return base
def import_static_svg(path):
    """Import only a self-contained, approved primitive SVG; keep the original viewBox aspect."""
    raw=path.read_text(encoding="utf-8-sig")
    need("<!" not in raw,"standalone asset must be static XML without declarations")
    svg=ET.fromstring(raw)
    need(svg.tag.split("}")[-1]=="svg","svg_file must be standalone SVG")
    need(set(svg.attrib)<={"width","height","viewBox","version","id","fill","stroke","stroke-width",
         "stroke-linecap","stroke-linejoin","fill-rule","opacity","preserveAspectRatio"},"unsupported SVG root style")
    need(svg.get("preserveAspectRatio","xMidYMid meet").strip() in ("xMidYMid","xMidYMid meet"),
         "nonstandard SVG fitting requires manual review")
    x,y,w,h=map(float,re.split(r"[ ,\t\n]+",svg.get("viewBox","").strip()))
    need(all(math.isfinite(a) for a in (x,y,w,h)) and min(w,h)>0,"invalid asset viewBox")
    scale=100/max(w,h)
    tx,ty=(100-w*scale)/2-x*scale,(100-h*scale)/2-y*scale
    svg.tag="g"
    for key in ("id","width","height","viewBox","version","preserveAspectRatio"):svg.attrib.pop(key,None)
    # A complete source has its own SVG defaults; don't invent outlines on it.
    svg.attrib.setdefault("stroke","none")
    svg.set("transform",f"matrix({scale} 0 0 {scale} {tx} {ty})")
    for v in svg.iter():
        v.tag=v.tag.split("}")[-1]
        need(not (v.text or "").strip(),"only vector primitives in standalone artwork")
    return ET.tostring(svg,encoding="unicode")


def load_rules(p,root,previous):
    if previous:
        for key,value in read(inside(previous,"style.json")).items():
            p.setdefault(key,value)
    else:
        need(not p.get("update"),"an update requires --previous")
    style=p["style"];colors=style["colors"];size=style["px"];dim=style["icon"];stroke=style["stroke"]
    need(min(stroke,size,dim)>0 and all(re.fullmatch("#[0-9a-fA-F]{6}",s) for s in colors.values()),"invalid style")
    assets=copy.deepcopy(p["assets"])
    for key,a in assets.items():
        need(not ("file" in a and "svg_file" in a),"choose one asset source")
        filename=a.get("svg_file") or a.get("file")
        if filename and not ("fragment" in a and "sha256" in a and previous):
            src=inside(root,filename)
            checksum=sha(src)
            need("sha256" not in a or checksum==a["sha256"],"asset source digest changed: "+key)
            a["sha256"]=checksum
            a["fragment"]=import_static_svg(src) if "svg_file" in a else src.read_text(encoding="utf8")
        need(a["source"] and a["meaning"],"missing asset provenance")
        safe_shape(a["fragment"],colors)
    rules={"style":style,"assets":assets,"revision":p["revision"],"authority":p["authority"]}
    if p.get("lock"):
        old=read(inside(root,p["lock"]))
        need(rules==old,"locked style or asset definition drift")
    return rules


def _compile(p,root,out,previous):
    from PIL import Image
    out.mkdir(parents=True,exist_ok=True)
    rules=load_rules(p,root,previous)
    style=rules["style"];assets=rules["assets"]
    colors=style["colors"];font=style["font"];size=style["px"];dim=style["icon"];stroke=style["stroke"]
    style_hash=digest(rules)
    figs=p["figures"];need(figs and len({f["id"] for f in figs})==len(figs),"duplicate or empty panels")
    unchanged={}
    if previous:
        figs,unchanged=reuse(previous,p,rules,out)
    manifest=[]
    for f in figs:
        name=f["id"];need(re.fullmatch(r"[\w-]+",name),"invalid id")
        if name in unchanged:
            manifest.append(unchanged[name])
            continue
        model=f["model"];raw=inside(root,model["file"])
        need("sha256" not in model or model["sha256"]==sha(raw), name+" wrong model reference")
        with Image.open(raw) as im:im.verify()
        need(model["tool"] and model["review"],"review actual model artwork")
        need(f.get("source") and f.get("title"), "record original source and title")
        nodes=f["nodes"];links=f["edges"];keys=[r["id"] for r in nodes]
        expected=f.get("expected_edges")
        if expected is None:
            need(f.get("linear_chain") is True,"record expected_edges independently, or explicitly declare linear_chain")
            expected=[list(pair) for pair in zip(keys,keys[1:])]
        need(sorted(expected)==sorted(links),"missing, extra or reversed relation")
        need(type(f["count"]) is int and len(set(keys))==len(nodes)==f["count"]>0,"wrong node count/identity")
        need(all(len(e)==2 and e[0] in keys and e[1] in keys and e[0]!=e[1] for e in links), "invalid endpoints")
        need(len(set(tuple(sorted(e)) for e in links))==len(links),"parallel or bidirectional edges need separate routing")
        need(all(n.get("asset") in assets for n in nodes),"unknown asset")
        need([r["asset"] for r in nodes]==f["order"],"stage-to-asset mismatch")
        direction=f["direction"];W,H=f["canvas"]
        need(all(type(v) is int and v>0 for v in (W,H)) and W*H<=40000000, "invalid or excessive preview size")
        need(direction in ("LR","RL","TB","BT","custom"),"orientation")
        vertical=direction in ("TB","BT")
        root_svg=ET.Element("svg",dict(xmlns="http://www.w3.org/2000/svg",width=str(W),height=str(H),viewBox=f"0 0 {W} {H}"))
        add(root_svg,"title").text=f["title"]
        add(root_svg,"rect",x=0,y=0,width=W,height=H,fill=colors["paper"])
        g=add(root_svg,"g",id="connections",fill=colors["arrow"])
        coords={};boxes=[];flat=[];labels=[];text_boxes=[]
        for i,row in enumerate(nodes):
            j=(i+.5)/len(nodes)
            if direction in ("RL","BT"):j=1-j
            if direction=="custom":need("xy" in row,"give explicit centers")
            x,y=row.get("xy",[W*.32,H*j] if vertical else [W*j,H*.42])
            coords[row["id"]]=(x,y);flat.append(y if vertical else x)
            a=assets[row["asset"]]
            need(re.fullmatch(r"[\w-]+",row["id"]),"invalid node identifier")
            group=add(root_svg,"g",id="node-"+row["id"],data_asset=row["asset"],data_source=a["source"])
            shape=safe_shape(a["fragment"],colors,row["id"])
            shape.set("transform",f"translate({x-dim/2} {y-dim/2}) scale({dim/100})")
            shape.set("stroke",colors["ink"]);shape.set("stroke-width",str(100*stroke/dim))
            shape.set("stroke-linecap","round");shape.set("stroke-linejoin","round");group.append(shape)
            boxes.append((x-dim/2,y-dim/2,x+dim/2,y+dim/2))
            lines=row["label"].split("\n");labels+=lines
            tx,ty=row.get("label_xy",[x+dim*.72,y+size*.32] if vertical else [x,y+dim*.5+size*1.55])
            for k,s in enumerate(lines):
                if not s:continue
                est=sum(1 if ord(ch)>255 else .62 for ch in s)*size
                anchor=row.get("align","start" if vertical else "middle")
                left=tx-est*{"start":0,"middle":.5,"end":1}[anchor];baseline=ty+k*size*1.28
                boxes.append((left,baseline-size,left+est,baseline+size*.25))
                text_boxes.append(boxes[-1])
                add(group,"text",x=tx,y=baseline,font_family=font,font_size=size,font_weight=style.get("weight","normal"),fill=colors["ink"],text_anchor=anchor).text=s
        if direction!="custom":need(all((b-a)*(1 if direction in ("LR","TB") else -1)>0 for a,b in zip(flat,flat[1:])),"orientation changed")
        for i,(x,y,u,v) in enumerate(boxes):
            need(min(x,y,W-u,H-v)>=1,"boundary overflow")
            for q,r,s,t in boxes[:i]:need(x>=s or y>=t or u<=q or v<=r,"object/label collision")
        if f.get("routing")=="orthogonal":
            import routes
            routes.draw(f,style,g)
        else:
            for i,(src,dst) in enumerate(links):
                x,y=coords[src];u,v=coords[dst];length=math.hypot(u-x,v-y)
                need(length>dim+stroke*7,"insufficient space between nodes")
                dx=(u-x)/length;dy=(v-y)/length;off=dim*.5+stroke*1.5
                a,b=x+off*dx,y+off*dy;c,d=u-off*dx,v-off*dy
                for ident,(px,py) in coords.items():
                    if ident in (src,dst):continue
                    t=max(0,min(length-2*off,(px-a)*dx+(py-b)*dy))
                    need(math.hypot(px-a-t*dx,py-b-t*dy)>off,"edge crosses third node")
                h=min(4*stroke,(length-2*off)*.46);e=c-dx*h;l=d-dy*h
                for left,top,right,bottom in text_boxes:
                    low,high=0.,length-2*off
                    for origin,vector,lo,hi in [(a,dx,left,right),(b,dy,top,bottom)]:
                        pad=.65*h+stroke
                        if abs(vector)<1e-9:
                            if origin<lo-pad or origin>hi+pad:high=-1
                        else:
                            m,n=sorted(((lo-pad-origin)/vector,(hi+pad-origin)/vector))
                            low=max(low,m);high=min(high,n)
                    need(low>high,"connector crosses label")
                edge=add(g,"g",id=f"edge-{i}",data_from=src,data_to=dst)
                add(edge,"line",x1=a,y1=b,x2=e+dx,y2=l+dy,stroke=colors["arrow"],stroke_width=stroke*1.45)
                add(edge,"polygon",points=f"{c},{d} {e-.65*h*dy},{l+.65*h*dx} {e+.65*h*dy},{l-.65*h*dx}")
        svg=out/(name+".svg");png=out/(name+".png")
        ET.ElementTree(root_svg).write(svg,encoding="utf-8",xml_declaration=True)
        parsed=ET.parse(svg)
        need([r.text for r in parsed.findall(".//{*}text")]==[l for l in labels if l],"label drift")
        need([r.get("data-asset") for r in parsed.iter() if "data-asset" in r.attrib]==f["order"],"asset mismatch")
        need([[e.get("data-from"),e.get("data-to")] for e in parsed.iter() if "data-from" in e.attrib]==links,"connection mismatch")
        rec=dict(id=name,svg=svg.name,png=png.name,svg_sha256=sha(svg),style_hash=style_hash,orientation=direction,
                 nodes=nodes,coordinates=coords,edges=links,count=len(nodes),source=f["source"],model={**model,"sha256":sha(raw)},
                 preview=render(svg,png,W,H))
        manifest.append(rec)
    dump(out/"mapping.json",manifest)
    dump(out/"style.json",rules)
    dump(out/"series.json",{**rules, "figures":figs})
    return unchanged


def generate(p,root,out,case=None,brief=None,previous=None):
    out=Path(out)
    if previous is not None:
        previous=Path(previous)
        need(not out.resolve().is_relative_to(previous.resolve())
             and not previous.resolve().is_relative_to(out.resolve()),"do not overwrite previous series")
    import ledger
    if brief and "instances" in brief:ledger.check(brief,p,load_rules(copy.deepcopy(p),Path(root),previous),previous)
    import scope
    scope.verify_plan(p,Path(root),case,brief)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".series-",dir=out.parent) as tmp:
        stage=Path(tmp)
        unchanged=_compile(copy.deepcopy(p),Path(root),stage,previous)
        report=audit(stage,case,brief,safe_shape,unchanged)
        import ledger
        if brief and "instances" in brief:
            record=ledger.check(brief,read(stage/"series.json"),read(stage/"style.json"),out=stage)
            report["instance_check"]=record
        import scope
        if brief and "authorization" in brief:report["scope_check"]=scope.confirm(stage,case,brief)
        dump(stage/"audit.json",report)
        out.mkdir(exist_ok=True)
        # No stale panels when a changed specification is written to an old folder.
        need(not any(f.suffix.lower() in (".svg",".png") and not (stage/f.name).exists()
                     for f in out.iterdir()), "choose a new output directory; extra panels found")
        for f in stage.iterdir():
            f.replace(out/f.name)
    print("Verified",[(r["id"],r["direction"],r["asset_counts"]) for r in report["figures"]],
          "unchanged:",report["unchanged"])
    return report


def verify(out,case=None,brief=None):
    saved=read(out/"audit.json")
    if "brief_sha256" in saved:
        need(brief is not None,"supply the same --brief for verification")
    if "case_id" in saved:
        need(case is not None,"supply the same --case for verification")
    current=audit(out,case,brief,safe_shape,saved["unchanged"])
    import ledger
    if brief and "instances" in brief:
        record=ledger.check(brief,read(out/"series.json"),read(out/"style.json"),out=out)
        current["instance_check"]=record
    import scope
    if brief and "authorization" in brief:current["scope_check"]=scope.confirm(out,case,brief)
    need(saved==current,"audit/inputs differ from the exported series")
    return current


def prompts(plan,case,brief,destination,previous,root=None):
    """Prepare consistent instructions for an actual image tool, not substitute outputs."""
    rules=load_rules(copy.deepcopy(plan),root or destination.parent,previous)
    assets=rules["assets"]
    checks=prompt_checks(plan,rules,case,brief,previous)
    import ledger
    entry=ledger.check(brief,plan,rules,previous)
    if entry is not None:checks["instances"]=entry
    import scope
    if brief and "authorization" in brief:scope.authorize(plan,case,brief["authorization"])
    shared={"style":rules["style"],"authority":rules["authority"],"revision":rules["revision"],
            "assets":{k:{"meaning":v["meaning"],"source":v["source"],"asset_sha256":digest(v)}
                      for k,v in assets.items()}}
    def compact(obj):
        return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    block="全系列固定规则："+compact(shared)
    per_panel={}
    for f in plan["figures"]:
        key=f["id"]
        need(key not in per_panel and len(f["nodes"])==f["count"],"duplicate panel or wrong count")
        need([n["asset"] for n in f["nodes"]]==f["order"] and set(f["order"])<=assets.keys(),
             "check source asset order before generation")
        facts={k:f[k] for k in ("id","source","canvas","count","nodes","direction","edges")}
        facts["asset_counts"]={k:f["order"].count(k) for k in sorted(set(f["order"]))}
        for k in ("preserve","legend","protected_regions","notes"):
            if k in f:facts[k]=f[k]
        facts["placement"]={"direction":f["direction"],"canvas":f["canvas"],
             "locked_centres":{n["id"]:n["xy"] for n in f["nodes"] if "xy" in n},
             "instruction":"逐点核对原图中心与读图顺序，位置有含义时不得重新均分。指定中心按画布左上角坐标记录。"}
        facts["appearance"]={"reuse":{a:[n["id"] for n in f["nodes"] if n["asset"]==a] for a in sorted(set(f["order"]))},
             "instruction":"按素材逐一保持各子区域原有色彩与朝向，重复出现时复用本素材原型。沿每条边从源到终点核对，直实线不应中断。仅以原稿定义哪些颜色编码科学量值。"}
        if f.get("routing")=="orthogonal":facts["routing"]="orthogonal, route past occupied boxes in a clear lane"
        if f.get("protected_regions"):facts["preserve_pixels"]=f["protected_regions"]
        per_panel[key]=(block+"\n本图约束："+compact(facts)+"\n仅处理本张。以原稿为科学依据，"
                        "参考图只取样式。按指定位置、次数和原型复用素材，保留全文、单位和保护区域。"
                        "布局方向不是箭头方向；每条有向边由第一项指向第二项。不添加任何其他对象或关系。")
    dump(destination,{"preflight":checks,"case_id":case["case_id"] if case else None,"shared_sha256":digest(shared),
                      "style_sha256":digest(rules),
                      "brief_sha256":digest(brief) if brief else None,"prompts":per_panel})
    print("Prepared prompts only. Attach the actual references and use the image model:",list(per_panel))


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("plan",type=Path,nargs="?")
    cli.add_argument("--out",type=Path,default=Path("/app/work/figures"))
    cli.add_argument("--case",type=Path,help="defaults to /input/case.json when present")
    cli.add_argument("--brief",type=Path,help="independently transcribed source facts")
    cli.add_argument("--previous",type=Path,help="approved series directory; plan contains only changed figures")
    cli.add_argument("--verify",action="store_true",help="read back artifacts without redrawing")
    cli.add_argument("--prompts",type=Path,help="prepare shared style and per-panel instructions; no images generated")
    a=cli.parse_args()
    case=read(a.case) if a.case else (read("/input/case.json") if Path("/input/case.json").is_file() else None)
    brief=read(a.brief) if a.brief else None
    if a.prompts:
        if not a.plan or a.verify:cli.error("--prompts needs a plan and is separate from --verify")
        prompts(read(a.plan),case,brief,a.prompts,a.previous,a.plan.parent)
    elif a.verify:
        print("Read-back verified:",[r["id"] for r in verify(a.out,case,brief)["figures"]])
    else:
        if not a.plan:cli.error("supply layout.json or --verify")
        config=read(a.plan)
        import q6A
        q6A.check(config,a.plan.parent)
        import q6B
        q6B.check(config,a.plan.parent)
        import q6C
        q6C.check(config,a.plan.parent)
        generate(config,a.plan.parent,a.out,case,brief,a.previous)
