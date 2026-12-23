"""Reconcile input constraints with decoded, editable series geometry (offline)."""
import hashlib
import json
import math
import re
import shutil
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from handoff import inside, need, read, sha


def digest(value):
    # Dict order is not a style; list order is a real design decision.
    blob = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf8")).hexdigest()


def by_id(rows):
    indexed = {r["id"]: r for r in rows}
    need(len(indexed) == len(rows), "repeated figure ID")
    return indexed


def reuse(previous, plan, rules, out=None):
    """Use verified old bytes for all panels outside the explicit delta."""
    old = read(inside(previous, "series.json"))
    rows = read(inside(previous, "mapping.json"))
    need(rules == read(inside(previous, "style.json")), "previous style or assets drift")
    if (previous/"audit.json").exists():
        pinned=read(inside(previous,"audit.json"))
        need(all(pinned[k]==digest(v) for k,v in (("style_sha256",rules),("mapping_sha256",rows),
                ("replay_sha256",old))),"previous ledger changed after approval")
    before, meta = by_id(old["figures"]), by_id(rows)
    need(before.keys() == meta.keys(), "incomplete previous mapping")
    changes = plan.get("update", {})
    added, replaced = changes.get("add", []), changes.get("replace", [])
    delta = by_id(plan["figures"])
    need(len(added + replaced) == len(delta) and set(added + replaced) == set(delta),
         "update.add and update.replace must name exactly the supplied delta")
    need(not set(added).intersection(before) and set(replaced) <= before.keys(), "wrong add/replace IDs")
    untouched = {}
    for key, orig in before.items():
        if key in replaced:
            continue
        row = meta[key]
        need(re.fullmatch(r"[\w-]+", key), "invalid previous ID")
        for ext, expected in [("svg", row["svg_sha256"]), ("png", row["preview"]["sha256"])]:
            name = key + "." + ext
            src = inside(previous, name)
            need(row[ext] == name and sha(src) == expected, key + " prior artifact changed: " + ext)
            if out is not None:
                shutil.copyfile(src, out/name)
                need(sha(out/name) == expected, key + " copy changed: " + ext)
        untouched[key] = row
    # Replacing a key leaves its original position intact.
    before.update(delta)
    return list(before.values()), untouched


def close(a, b):
    return math.isclose(a, b, abs_tol=1e-5, rel_tol=1e-8)


def shape_signature(el):
    return [el.tag.split("}")[-1], dict(el.attrib), [shape_signature(x) for x in el]]


def layout_fields(panel, index, style):
    """Derive the anchor positions independently of the SVG and its ledger."""
    n = panel["nodes"][index]
    w,h = panel["canvas"]
    d = panel["direction"]
    need(d in ("LR","RL","TB","BT","custom"),"unknown direction")
    need(d!="custom" or "xy" in n,"custom stage needs xy")
    vertical = d in ("TB","BT")
    offset = (index+.5)/panel["count"]
    if d in ("RL","BT"): offset=1-offset
    x,y=n.get("xy",[w*.32,h*offset] if vertical else [w*offset,h*.42])
    r,px=style["icon"],style["px"]
    label=n.get("label_xy",[x+r*.72,y+px*.32] if vertical else [x,y+r*.5+px*1.55])
    return dict(xy=[x,y],label_xy=label,align=n.get("align","start" if vertical else "middle"))


def inspect_svg(path, panel, row, rules, make_shape):
    """Read the exported XML itself: data-from alone cannot prove arrow direction."""
    svg = ET.parse(path).getroot()
    name = panel["id"]
    style, assets = rules["style"], rules["assets"]
    colors, dim, stroke = style["colors"], style["icon"], style["stroke"]
    need(row["style_hash"]==digest(rules),name+" mismatched style fingerprint")
    need(all(row["model"].get(k)==v for k,v in panel["model"].items()) and
         re.fullmatch("[a-f0-9]{64}",row["model"]["sha256"]),name+" model ledger mismatch")
    need(svg.tag=="{http://www.w3.org/2000/svg}svg" and
         [e.tag.split("}")[-1] for e in svg]==["title","rect","g"]+["g"]*panel["count"] and
         svg[0].text==panel["title"] and not len(svg[0]) and not len(svg[1]) and
         svg[2].get("id")=="connections",name+" unexpected SVG composition")
    for e in svg.iter():
        need(e.tag.startswith("{http://www.w3.org/2000/svg}") and
             all("href" not in k.lower() and not k.lower().startswith("on") and
                 "url(" not in v.lower() for k,v in e.attrib.items()),name+" nonlocal SVG content")
    w,h=map(str,panel["canvas"])
    need(set(svg.attrib)=={"width","height","viewBox"} and svg.get("width")==w and svg.get("height")==h
         and svg[1].attrib==dict(x="0",y="0",width=w,height=h,fill=colors["paper"]),name+" canvas or paper drift")
    ids = [e.get("id") for e in svg.iter() if e.get("id")]
    need(len(set(ids)) == len(ids), name + " duplicate SVG ID")
    need(svg.get("viewBox") == "0 0 %s %s" % tuple(panel["canvas"]), name + " canvas drift")
    need(svg.find("{*}rect").get("fill") == colors["paper"], name + " background drift")
    groups = [g for g in svg.findall("{*}g") if "data-asset" in g.attrib]
    need(len(groups) == row["count"] == panel["count"] == len(panel["nodes"]), name + " node count")
    need(row["nodes"] == panel["nodes"] and row["orientation"] == panel["direction"], name + " ledger drift")
    need(row["source"] == panel["source"], name + " source drift")
    pos, usage = {}, []
    for g, node in zip(groups, panel["nodes"]):
        key, asset = node["id"], node["asset"]
        layout=layout_fields(panel,len(usage),style)
        need(set(g.attrib)=={"id","data-asset","data-source"} and len(g)>0 and
             [e.tag.split("}")[-1] for e in g]==["g"]+["text"]*(len(g)-1), key+" unexpected overlay")
        ref = assets[asset]
        need(g.get("id") == "node-" + key and g.get("data-asset") == asset
             and g.get("data-source") == ref["source"], name + ":" + key + " wrong asset")
        shape = g.find("{*}g")
        m = re.fullmatch(r"translate\(([^ ]+) ([^ )]+)\) scale\(([^ )]+)\)", shape.get("transform", ""))
        need(m, key + " invalid transform")
        x, y, scale = map(float, m.groups())
        center = [x + dim/2, y + dim/2]
        need(close(scale, dim/100) and row["coordinates"][key]==layout["xy"]
             and all(close(a, b) for a, b in zip(center, layout["xy"])),
             key + " geometry drift")
        pos[key] = center
        expected = make_shape(ref["fragment"], colors, key)
        expected.attrib.update({"transform": shape.get("transform"), "stroke": colors["ink"],
                                "stroke-width": str(100*stroke/dim), "stroke-linejoin": "round",
                                "stroke-linecap": "round"})
        need(shape_signature(shape) == shape_signature(expected), key + " wrong icon or style")
        texts = g.findall("{*}text")
        need([t.text for t in texts] == [s for s in node["label"].split("\n") if s], key + " label drift")
        lines=[i for i,s in enumerate(node["label"].split("\n")) if s]
        for text,line in zip(texts,lines):
            tx,ty=layout["label_xy"]
            need(not len(text) and set(text.attrib)=={"x","y","text-anchor","fill","font-family",
                 "font-size","font-weight"} and text.get("text-anchor")==layout["align"] and
                 close(float(text.get("x")),tx) and close(float(text.get("y")),ty+line*style["px"]*1.28),
                 key+" label anchor drift")
            need(text.get("fill") == colors["ink"] and text.get("font-family") == style["font"]
                 and text.get("font-size") == str(style["px"])
                 and text.get("font-weight") == str(style.get("weight", "normal")), key + " font drift")
        usage.append(dict(stage=key, asset=asset, meaning=ref["meaning"], label=node["label"],
                          source=ref["source"], asset_sha256=digest(ref), center=center, **layout))
    need([x["asset"] for x in usage] == panel["order"], name + " stage order drift")
    direction = panel["direction"]
    if direction != "custom":
        axis = 0 if direction in ("LR", "RL") else 1
        v = [pt[axis] for pt in pos.values()]
        sign = 1 if direction in ("LR", "TB") else -1
        need(all(sign*(b-a) > 0 for a, b in zip(v, v[1:])), name + " layout reversed")
    connections = svg.find("{*}g[@id='connections']")
    need(set(connections.attrib)=={"id","fill"} and len(connections)==len(panel["edges"]),name+" connector layer")
    need(connections.get("fill") == colors["arrow"], name + " arrow color")
    edges = []
    if panel.get("routing")=="orthogonal":
        import routes
        edges=routes.verify(panel,style,connections)
    else:
        for group in connections.findall("{*}g"):
            src, dst = group.get("data-from"), group.get("data-to")
            line, tri = group.find("{*}line"), group.find("{*}polygon")
            need(set(group.attrib)=={"id","data-from","data-to"} and list(group)==[line,tri] and
                 set(line.attrib)=={"x1","x2","y1","y2","stroke","stroke-width"} and
                 set(tri.attrib)=={"points"} and not len(line) and not len(tri),name+" unexpected connector content")
            start = [float(line.get(k)) for k in ("x1", "y1")]
            end = [float(line.get(k)) for k in ("x2", "y2")]
            tip, left, right = [list(map(float, s.split(","))) for s in tri.get("points").split()]
            base = [(a+b)/2 for a,b in zip(left, right)]
            vec = [a-b for a,b in zip(pos[dst], pos[src])]
            distance = math.hypot(*vec)
            unit = [z/distance for z in vec]
            def along(p):
                delta = [p[i]-pos[src][i] for i in range(2)]
                need(close(delta[0]*unit[1], delta[1]*unit[0]), name + " off-axis connector")
                return sum(a*b for a,b in zip(delta, unit))
            gap = dim/2 + stroke*1.5
            need(close(along(start), gap) and close(along(tip), distance-gap)
                 and along(start) < along(end) and along(start) < along(base) < along(tip),
                 name + " arrow geometry reversed")
            height=min(4*stroke,(distance-2*gap)*.46)
            need(close(along(base),distance-gap-height) and close(along(end),along(base)+1)
                 and close(left[0],base[0]-.65*height*unit[1]) and close(left[1],base[1]+.65*height*unit[0]),
                 name+" arrowhead size or angle drift")
            need(line.get("stroke") == colors["arrow"] and close(float(line.get("stroke-width")), 1.45*stroke),
                 name + " connector style")
            edges.append([src, dst])
    need(edges == panel["edges"] == row["edges"], name + " directed edges differ")
    return dict(id=name, direction=direction, canvas=panel["canvas"], count=len(usage), stages=usage, edges=edges,
                asset_counts=dict(Counter(x["asset"] for x in usage)), svg_sha256=sha(path),
                png_sha256=row["preview"]["sha256"])


def subset(expected, actual, key, checks, manual):
    """Match recognized constraints; leave prose and unknown structures to the agent."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for k, value in expected.items():
            if k in actual:
                subset(value, actual[k], key + "." + k, checks, manual)
            else:
                manual.append(key+"."+k)
    else:
        need(expected == actual, key + " differs from source")
        checks.append(key)


def evidence(source, reports, rules, label):
    """Accept simple per-figure lists/maps, including an independent reviewed brief."""
    checks, manual = [], []
    figures = by_id(reports)
    for path, data in [(label, source)] + [(label+"."+k, source.get(k))
                                         for k in ("requirements", "input", "inputs", "constraints")]:
        if not isinstance(data, dict):
            continue
        def check(k, expected, observed):
            need(expected == observed, path + "." + k + " differs from source")
            checks.append(path + "." + k)
        for k in ("style", "style_rules"):
            if isinstance(data.get(k), dict):
                subset(data[k], rules["style"], path+"."+k, checks, manual)
        if "style_sha256" in data:
            check("style_sha256",data["style_sha256"],digest(rules))
        for asset,wanted in data.get("asset_sha256",{}).items() if isinstance(data.get("asset_sha256"),dict) else ():
            check("asset_sha256."+asset,wanted,digest(rules["assets"][asset]))
        if "figure_count" in data and type(data["figure_count"]) is int:
            check("figure_count", data["figure_count"], len(figures))
        if isinstance(data.get("allowed_assets"), list) and all(isinstance(a,str) for a in data["allowed_assets"]):
            used = {a for r in reports for a in r["asset_counts"]}
            need(used <= set(data["allowed_assets"]), path + " non-whitelisted asset")
            checks.append(path+".allowed_assets")
        if isinstance(data.get("asset_counts"), dict) and all(type(n) is int for n in data["asset_counts"].values()):
            used = sum((Counter(r["asset_counts"]) for r in reports), Counter())
            for k, n in data["asset_counts"].items():
                check("asset_counts."+k, n, used[k])
        rows = data.get("figures", [])
        if isinstance(rows, dict):
            rows = [dict(v, id=k) for k,v in rows.items() if isinstance(v,dict)]
        if not isinstance(rows, list):
            manual.append(path+".figures")
            continue
        seen = set()
        for i, f in enumerate(rows):
            key = (f.get("id") or f.get("figure_id")) if isinstance(f, dict) else None
            if not key:
                manual.append(f"{path}.figures[{i}]")
                continue
            need(key not in seen, path+" duplicate source figure "+str(key))
            seen.add(key)
            need(key in figures, path + " missing figure " + str(key))
            r = figures[key]
            checks.append(path+".figures."+key)
            expected = {s["stage"]: s for s in r["stages"]}
            fields = {"node_count": r["count"], "count": r["count"], "direction": r["direction"],
                      "orientation": r["direction"], "order": [s["asset"] for s in r["stages"]],
                      "labels": [s["label"] for s in r["stages"]]}
            for k,v in f.items():
                item = key+"."+k
                if k in ("id","figure_id"):
                    continue
                if k in ("direction","orientation") and v not in ("LR","RL","TB","BT","custom"):
                    manual.append(path+"."+item)
                elif k=="canvas" and isinstance(v,list) and len(v)==2 and all(type(n) is int for n in v):
                    check(item,v,r["canvas"])
                elif k in fields:
                    check(item, v, fields[k])
                elif k in ("edges","expected_edges") and isinstance(v,list) and all(isinstance(e,list) and len(e)==2 for e in v):
                    check(item, sorted(v), sorted(r["edges"]))
                elif k=="asset_counts" and isinstance(v,dict):
                    for a,n in v.items():
                        check(item+"."+a,n,r[k].get(a,0))
                elif k=="asset_mapping" and isinstance(v,dict) and all(isinstance(a,str) for a in v.values()):
                    for stage,a in v.items():
                        check(item+"."+stage,a,expected.get(stage,{}).get("asset"))
                elif k=="nodes" and isinstance(v,list) and all(isinstance(n,dict) and "id" in n for n in v):
                    check(item, [n["id"] for n in v],list(expected))
                    for n in v:
                        for attr in ("label","asset","meaning","xy","label_xy","align","asset_sha256"):
                            if attr in n:
                                check(item+"."+n["id"]+"."+attr, n[attr],expected[n["id"]][attr])
                        manual.extend(path+"."+item+"."+n["id"]+"."+attr for attr in n
                                      if attr not in ("id","label","asset","meaning","xy","label_xy","align","asset_sha256"))
                else:
                    manual.append(path+"."+item)
    return {"verified_fields":checks, "unparsed_figure_or_style_fields":manual,
            "scope":"Only named fields checked. Compare source artwork, free text and other constraints manually."}


def audit(out, case, brief, make_shape, previous_ids=()):
    from PIL import Image, ImageChops
    from tempfile import TemporaryDirectory
    from series import render
    rules = read(out/"style.json")
    plan = read(out/"series.json")
    need(rules == {k:plan[k] for k in rules}, "style and replay disagree")
    rows = by_id(read(out/"mapping.json"))
    need(list(rows) == list(by_id(plan["figures"])), "mapping incomplete or reordered")
    reports = []
    for panel in plan["figures"]:
        key = panel["id"]
        row = rows[key]
        need(re.fullmatch(r"[\w-]+",key) and row["svg"] == key+".svg" and row["png"] == key+".png",
             "invalid artifact identity")
        svg, png = inside(out,row["svg"]), inside(out,row["png"])
        rec = inspect_svg(svg, panel, row, rules, make_shape)
        need(rec["svg_sha256"] == row["svg_sha256"] and sha(png) == rec["png_sha256"], key + " artifact hash")
        with Image.open(png) as im:
            need(im.format == "PNG" and list(im.size) == panel["canvas"], key + " wrong preview")
            im.verify()
        rec["visible"] = visibility(png, svg, rules["style"], rec)
        # Even a consistent PNG digest cannot detect a preview from a different revision.
        with TemporaryDirectory() as scratch:
            comparison=Path(scratch)/"replay.png"
            replay=render(svg,comparison,*panel["canvas"])
            with Image.open(png) as src, Image.open(comparison) as again:
                diff=ImageChops.difference(src.convert("RGBA"),again.convert("RGBA"))
                need(all(hi==0 for lo,hi in diff.getextrema()),key+" preview differs from SVG replay")
            rec["replay_engine"]=replay["engine"]
        reports.append(rec)
    report = dict(style_sha256=digest(rules), mapping_sha256=digest(list(rows.values())),
                  replay_sha256=digest(plan), figures=reports, unchanged=list(previous_ids))
    if case is not None:
        report.update(case_id=case["case_id"], case_sha256=digest(case),
                      output_contract_sha256=digest(case.get("output_contract",{})),
                      case_checks=evidence(case,reports,rules,"case"))
    if brief is not None:
        need(brief.get("source") and brief.get("figures"), "independent brief needs source and figures")
        if case is not None and "case_id" in brief:
            need(brief["case_id"] == case["case_id"], "brief for another case")
        report.update(brief_source=brief["source"], brief_sha256=digest(brief),
                      brief_checks=evidence(brief,reports,rules,"brief"))
        need(report["brief_checks"]["verified_fields"], "no checkable brief fields")
    return report


def visibility(png, svg, style, decoded):
    """Local ink witnesses, not an OCR or scientific-content judgement."""
    from PIL import Image, ImageChops, ImageColor
    # im.verify() discards the decoder; inspect a freshly decoded, composited copy.
    with Image.open(png) as src:
        background = ImageColor.getrgb(style["colors"]["paper"])
        if src.mode=="RGB" and "transparency" not in src.info:
            actual=src.copy()
        else:
            actual = Image.new("RGB", src.size, background)
            rgba = src.convert("RGBA")
            actual.paste(rgba, (0, 0), rgba.getchannel("A"))
            rgba.close()
    w,h = actual.size

    def ink(box,what):
        l,t,r,b = box
        crop=(max(0,math.floor(l)),max(0,math.floor(t)),min(w,math.ceil(r)),min(h,math.ceil(b)))
        need(crop[2]>crop[0] and crop[3]>crop[1],"outside preview: "+what)
        part=actual.crop(crop)
        diff=ImageChops.difference(part,Image.new("RGB",part.size,background))
        box=diff.getbbox()
        need(box, decoded["id"]+" invisible "+what)
        return [box[0]+crop[0],box[1]+crop[1],box[2]+crop[0],box[3]+crop[1]]

    icons,labels,arrows={},{},{}
    radius = style["icon"]/2
    for stage in decoded["stages"]:
        x,y = stage["center"]
        ident = stage["stage"]
        icons[ident]=ink((x-radius,y-radius,x+radius,y+radius),"icon "+ident)
    root=ET.parse(svg).getroot()
    for group in root.findall("{*}g"):
        if "data-asset" not in group.attrib:continue
        for line,t in enumerate(group.findall("{*}text")):
            if not (t.text or "").strip():continue
            x,y,px = (float(t.get(k)) for k in ("x","y","font-size"))
            width=sum(1 if ord(ch)>255 else .62 for ch in t.text)*px
            left=x-width*{"start":0,"middle":.5,"end":1}[t.get("text-anchor")]
            key=group.get("id")+":"+str(line)
            labels[key]=ink((left,y-px,left+width,y+px*.25),"label "+key)
    for group in root.find("{*}g[@id='connections']").findall("{*}g"):
        for index,line in enumerate(group.findall("{*}line")):
            x,y,u,v=(float(line.get(k)) for k in ("x1","y1","x2","y2"))
            cx,cy=(x+u)/2,(y+v)/2
            pad=max(1.5,float(line.get("stroke-width")))
            key=group.get("id")+(f":{index}" if index else "")
            arrows[key]=ink((cx-pad,cy-pad,cx+pad,cy+pad),"connector "+key)
    return {"icons":icons,"labels":labels,"connectors":arrows,
            "scope":"Bounds of non-paper pixels in geometry windows; not a semantic or OCR check."}


def prompt_checks(plan, rules, case, brief, previous):
    """Validate the full intended series before spending any image calls on the delta."""
    panels = reuse(previous,plan,rules)[0] if previous else plan["figures"]
    need(previous or not plan.get("update"),"an update requires --previous")
    need(panels,"no panels to prepare")
    reports=[]
    for panel in panels:
        rows=panel["nodes"]
        ids=[row["id"] for row in rows]
        order=[row["asset"] for row in rows]
        need(len(set(ids))==len(ids)==panel["count"]>0,"duplicate or wrong node count")
        need(order==panel["order"] and set(order)<=rules["assets"].keys(),"wrong asset order before generation")
        links=panel["edges"]
        need(all(len(e)==2 and e[0] in ids and e[1] in ids and e[0]!=e[1] for e in links),
             "invalid relation")
        target=panel.get("expected_edges")
        if target is None:
            need(panel.get("linear_chain") is True,"record expected_edges independently, or declare linear_chain")
            target=[list(pair) for pair in zip(ids,ids[1:])]
        need(sorted(links)==sorted(target),"missing, extra or reversed relation")
        stages=[dict(stage=n["id"],label=n["label"],asset=n["asset"],
                     meaning=rules["assets"][n["asset"]]["meaning"],asset_sha256=digest(rules["assets"][n["asset"]]),
                     **layout_fields(panel,i,rules["style"])) for i,n in enumerate(rows)]
        reports.append(dict(id=panel["id"],direction=panel["direction"],canvas=panel["canvas"],
                            count=len(rows),stages=stages,edges=links,asset_counts=dict(Counter(order))))
    result={}
    if case is not None:
        result["case"]=evidence(case,reports,rules,"case")
    if brief is not None:
        need(brief.get("source") and brief.get("figures"),"independent brief needs source and figures")
        if case is not None and "case_id" in brief:
            need(brief["case_id"]==case["case_id"],"brief for another case")
        result["brief"]=evidence(brief,reports,rules,"brief")
        need(result["brief"]["verified_fields"],"no checkable brief fields")
    return result
