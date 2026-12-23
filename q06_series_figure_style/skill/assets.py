"""Flatten reviewed, local SVG prototypes before series.py prepares prompts."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from handoff import inside, need, read
from series import safe_shape

XLINK = "{http://www.w3.org/1999/xlink}href"
SVG = "{http://www.w3.org/2000/svg}"
PAINT = set(("fill fill-opacity fill-rule stroke stroke-width stroke-linecap "
             "stroke-linejoin stroke-miterlimit stroke-opacity stroke-dasharray "
             "stroke-dashoffset opacity color").split())
GEOMETRY = {
    "circle":"cx cy r", "ellipse":"cx cy rx ry", "line":"x1 y1 x2 y2",
    "polygon":"points", "polyline":"points", "path":"d",
    "rect":"x y width height rx ry", "g":"", "defs":"",
    "svg":"viewBox width height version preserveAspectRatio",
    "symbol":"viewBox preserveAspectRatio", "use":"x y width height href"
}
NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"

def length(value):
    need(value and re.fullmatch(NUM+r"(?:px)?", value.strip()), "expected absolute SVG length")
    number = float(value.strip().removesuffix("px"))
    need(math.isfinite(number), "nonfinite length")
    return number

def fit(element, width, height):
    need(width>0 and height>0, "empty viewport")
    need(element.get("preserveAspectRatio","xMidYMid meet").strip() in ("xMidYMid","xMidYMid meet"),
         "only xMidYMid meet is supported")
    vals = re.split(r"[,\s]+", element.get("viewBox","").strip())
    need(len(vals)==4,"a four-number viewBox is required")
    x,y,w,h = [float(n) for n in vals]
    need(w>0 and h>0 and all(math.isfinite(n) for n in (x,y,w,h)), "invalid viewBox")
    k = min(width/w,height/h)
    tx,ty = (width-k*w)/2-k*x, (height-k*h)/2-k*y
    need(k>0 and all(math.isfinite(n) for n in (k,tx,ty)), "invalid scale")
    return f"matrix({k} 0 0 {k} {tx} {ty})"

def normalize(node):
    tag = node.tag.removeprefix(SVG)
    need(tag in GEOMETRY, "unsupported SVG element: "+tag)
    node.tag = tag
    if XLINK in node.attrib:
        need("href" not in node.attrib,"ambiguous use href")
        node.set("href",node.attrib.pop(XLINK))
    for declaration in node.attrib.pop("style","").split(";"):
        if not declaration.strip():
            continue
        prop,sep,value = declaration.partition(":")
        need(sep and prop.strip() in PAINT and value.strip(),"unsupported inline style")
        node.set(prop.strip(),value.strip())
    allowed = PAINT | {"id","transform"} | set(GEOMETRY[tag].split())
    need(set(node.attrib)<=allowed, f"unsupported {tag} properties {sorted(set(node.attrib)-allowed)}")
    need(not (node.text or "").strip() and not (node.tail or "").strip(), "text requires separate editing")
    if tag in ("svg","symbol"):
        need("transform" not in node.attrib,"transform the inner group instead")
    for key,val in node.attrib.items():
        if key in ("href","id"):
            continue
        need(not re.search(r"(?i)url\s*\(|var\s*\(|!|[\\{}%;]|/[*]",val),"external or relative style")
        if key in PAINT:
            need(not re.search(r"(?i)\b(inherit|unset|revert|initial|currentcolor|context-\w+)\b",val),
                 "unresolved style on "+tag)
            if key in ("stroke-width","stroke-dashoffset"):
                length(val)
        elif key in ("x","y","width","height","r","rx","ry","cx","cy","x1","x2","y1","y2"):
            length(val)

def flatten(raw):
    need(len(raw)<=2_000_000,"prototype too large")
    xml = raw.decode("utf-8-sig")
    need("<!" not in xml and "<?xml-stylesheet" not in xml,"no declarations, comments or stylesheets")
    root = ET.fromstring(xml)
    index = {}
    for el in root.iter():
        normalize(el)
        need((el.tag=="svg") == (el is root),"expected one standalone SVG")
        if "id" in el.attrib:
            key = el.get("id")
            need(key and key not in index, "empty or duplicate SVG id")
            index[key] = el
        if el.tag not in ("svg","g","defs","symbol"):
            need(len(el)==0,"unexpected child of "+el.tag)
    for el in root.iter("use"):
        ref = el.get("href","")
        need(ref.startswith("#") and ref[1:] in index, "use needs a resolvable local #id")
        need(index[ref[1:]].tag not in ("defs","svg"), "invalid use target")
    stats = {"instances":0,"primitives":0,"nodes":0}
    size = {el:sum(len(v) for v in el.attrib.values()) for el in root.iter()}
    expanded_chars = 0
    def expand(el, refs=(), depth=0, viewport=None):
        nonlocal expanded_chars
        stats["nodes"] += 1
        expanded_chars += size[el]
        need(depth<=64 and stats["nodes"]<=8192 and expanded_chars<=4_000_000,
             "excessive SVG expansion")
        tag = el.tag
        attrs = {k:v for k,v in el.attrib.items() if k in PAINT or k=="transform"}
        if tag=="use":
            key = el.get("href")[1:]
            need(key not in refs,"cyclic SVG use "+key)
            target = index[key]
            stats["instances"] += 1
            group = ET.Element("g",attrs)
            x,y = [length(el.get(k,"0")) for k in ("x","y")]
            offset = ET.SubElement(group,"g",transform=f"translate({x} {y})")
            box = None
            if target.tag=="symbol" and "viewBox" in target.attrib:
                box = (length(el.get("width")),length(el.get("height")))
            offset.append(expand(target,refs+(key,),depth+1,box))
            return group
        if tag in ("svg","symbol","g"):
            if tag=="svg":
                # Don't inherit series.py's default round outline and scaled stroke.
                attrs={"stroke":"none","stroke-width":"1","stroke-linecap":"butt",
                       "stroke-linejoin":"miter","fill":"#000000",**attrs}
                viewport = (100,100)
            if viewport:
                attrs["transform"] = fit(el,*viewport)
            out = ET.Element("g",attrs)
            for child in el:
                if child.tag not in ("defs","symbol"):
                    out.append(expand(child,refs,depth+1))
            return out
        stats["primitives"] += 1
        return ET.Element(tag,{k:v for k,v in el.attrib.items() if k!="id"})
    fragment = ET.tostring(expand(root),encoding="unicode")
    need(stats["primitives"]>0 and len(fragment)<=4_000_000,"empty or excessive expansion")
    safe_shape(fragment, {})
    return fragment,stats

def prepare(plan,out):
    need(out.parent.resolve()==plan.parent.resolve() and not out.exists(),
         "choose an unused filename beside the input plan")
    data = read(plan)
    report = {}
    for key,item in data["assets"].items():
        if "svg_file" not in item:
            continue
        need(not {"fragment","origin_svg","file"} & set(item), key+": conflicting asset sources")
        path = item["svg_file"]
        source = inside(plan.parent,path)
        need(source.stat().st_size<=2_000_000,"prototype too large")
        raw = source.read_bytes()
        checksum = hashlib.sha256(raw).hexdigest()
        need(item.get("sha256",checksum)==checksum,key+": source digest changed")
        fragment,stats = flatten(raw)
        item.update(origin_svg=path,sha256=checksum,fragment=fragment)
        del item["svg_file"]
        report[key] = {"origin_svg":path,"sha256":checksum,**stats,
                       "fragment_sha256":hashlib.sha256(fragment.encode()).hexdigest()}
    payload = json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)
    with out.open("x",encoding="utf-8",newline="\n") as fh:
        fh.write(payload)
    print(json.dumps(report,ensure_ascii=True))

if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan",type=Path)
    cli.add_argument("--out",type=Path,required=True)
    args=cli.parse_args()
    prepare(args.plan,args.out)
