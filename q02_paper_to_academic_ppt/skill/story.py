"""Locate paper cues and check scientific storyboard invariants before a costly export."""
import json
import re
from pathlib import Path
from collections import defaultdict
from difflib import SequenceMatcher
import unicodedata
from source_checks import check_quantities, check_owners
from inference import audit as audit_inference

LABEL=re.compile(r"(?<![a-zA-Z])(?P<tag>fig(?:ure)?s?|tab(?:le)?s?|eq(?:uation)?s?|图|表|式)\.?\s*[(（]?\s*(?P<num>S?\d+(?:[.-]\d+)*)(?:\s*[(（]([a-z])[)）]|([a-z])(?![a-z]))?",re.I)
ROLES={"question","method","result","limit"}
def ids(text):
    result=[]
    text=canon(text)
    for m in LABEL.finditer(text):
        tag=m["tag"].lower()
        key="F" if tag.startswith("fig") or tag=="图" else "T" if tag.startswith("tab") or tag=="表" else "E"
        main=m["num"].upper()
        panel=(m[3] or m[4] or "").lower()
        result.append(key+main+panel)
        if panel:
            # Grouped panel references such as Fig. 2a–c, Fig. 2(a) and (b).
            for p in re.finditer(r"\s*(?P<sep>[–—-]|,|、|&|及|和|and\b)\s*\(?(?P<end>[a-z])\)?(?![a-z\d])", text[m.end():],re.I):
                if p.start()!=0:break
                last=p['end'].lower()
                chars=range(ord(panel)+1,ord(last)+1) if p['sep'] in '–—-' and panel<last else [ord(last)]
                result.extend(key+main+chr(c) for c in chars)
                break
        if tag.endswith('s') and re.fullmatch(r'\d+-\d+',main):
            start,end=map(int,main.split('-'))
            if start<end<=start+50:
                result.pop()
                result.extend(key+str(i) for i in range(start,end+1))
        elif main.isdigit():
            more=re.match(r'\s*[–—]\s*(\d+)',text[m.end():])
            if more and int(main)<int(more[1])<=int(main)+50:
                result.extend(key+str(i) for i in range(int(main)+1,int(more[1])+1))
        if tag.endswith("s") or tag in ("图","表","式") or m[3] or m[4]:
            rest=text[m.end():]
            while True:
                part=re.match(r"[ \t]*(?:,|，|、|和|及|and\b|&)[ \t]*(S?\d+)([a-z]?)(?![\dA-Za-z]|\.\d)",rest,re.I)
                if not part:break
                if re.match(r"\s*(%|°|ms\b|s\b|kg\b|mg\b|Hz\b|mL\b|mm\b|µ|μ|秒|倍)",rest[part.end():]):break
                result.append(key+part[1].upper()+part[2].lower())
                rest=rest[part.end():]
    return result

def catalog(root,work,ix):
    """Short list of candidate lines + PDF positions. Never use cues as proof."""
    lines=[]
    positions={}
    for item in ix["files"]:
        file=item["file"]
        if not item.get("text_file") or file in ("case.json","task.md"):continue
        loc=None
        for s in (work/item["text_file"]).read_text(encoding="utf8").splitlines():
            match=re.match(r"^\[([psLd]\d+)\]\t",s)
            if match:
                loc=match[1];s=s[match.end():]
            keywords=ids(s)
            if not keywords and not re.search(r'\b(methods?|results?|discussion|summary|limitation\w*|conclusion\w*|abstract|objective|we (show|present|propose|find|report))\b|摘要|目的|局限|结果|方法|结论|讨论',s,re.I):continue
            lines.append(f"{item['id']} {file} {loc} {','.join(keywords)}  {s.strip()[:250]}")
        if not file.lower().endswith(".pdf"): continue
        try:
            import fitz
            with fitz.open(root/file) as pdf:
                for page in pdf:
                    w,h=page.rect.width,page.rect.height
                    def box(r):
                        return [round(k/v,4) for k,v in zip(r,(w,h,w,h))]
                    hits=[dict(text=b[4][:200],box=box(b),ids=ids(b[4])) for b in page.get_text("blocks") if ids(b[4])]
                    images=[box(x["bbox"]) for x in page.get_image_info() if x["width"]>70 and x["height"]>70]
                    positions[f"{file} p{page.number+1}"]={"labels":hits,"raster_boxes":images,"rotation":page.rotation}
        except Exception as e:
            positions[file]={"manual":str(e)}
    (work/"cues.txt").write_text("\n".join(lines),encoding="utf8")
    (work/"regions.json").write_text(json.dumps(positions,ensure_ascii=False,indent=1),encoding="utf8")
    print("Check candidates in cues.txt and regions.json against originals.",len(lines),"lines")

def canon(s):
    return unicodedata.normalize("NFKC",s).replace("−","-").replace("μ","µ")
def compact(s):
    return re.sub(r"[\W_]+","",canon(s)).casefold()

def binding(lines,b,side):
    """Compare exact named quantities, including sign and unit. Refuse ambiguous contexts."""
    key=b["key"] if side=="slide" else b.get("source_key",b["key"])
    value=b["value"]
    if not key.strip() or not value.strip() or not re.search(r"\d",value):return False
    prefix=r"(?<![A-Za-z0-9_])" if key[0].isascii() and key[0].isalnum() else ""
    sep=r"\s*(?:[:=,]|was\b|is\b|为)?\s*"
    label=prefix+re.escape(canon(key))+r"(?![a-zA-Z])"+sep
    number=(r"\s*".join(re.escape(x) for x in canon(value).split())+
            r"(?![\dA-Za-zµ%]|\.\d|\s*(?:[/·⋅×^∕⁄]|per\b|[-+]\d))")
    hit=False
    for line in lines:
        text=canon(line)
        for m in re.finditer(label,text):
            rest=text[m.end():]
            if re.match(number,rest):hit=True
            elif re.match(r"[-+±]?\d",rest):return False
    return hit

def audit(plan,src):
    rows=plan["slides"]
    issues=list(src["issues"]); warnings=list(src["warnings"])
    pages=[]; roles=defaultdict(list); elapsed=0; seen={}; scripts={}
    if not plan.get("audience"):warnings.append("record audience and prerequisites")
    if len(rows)!=plan.get("count",len(rows)) or len(rows)>plan.get("max_count",len(rows)):
        issues.append("slide budget mismatch")
    for n,r in enumerate(rows,1):
        bad=[];warn=[]
        role=r.get("role","")
        for k in role.split("+"):roles[k].append(n)
        title=r.get("title","").strip()
        body=r.get("body",[])
        if isinstance(body,str):body=[body]
        claim=r.get("claim",title)
        if not compact(title) or not claim.strip():bad.append("missing claim")
        if compact(claim) in seen:warn.append(f"same claim as page {seen[compact(claim)]}")
        seen[compact(claim)]=n
        notes=r.get("notes","").strip()
        bridge=r.get("transition","")
        speaker=[notes,bridge,r.get("uncertainty",""),r.get("qa","")]
        if not compact(notes) or compact(notes) in {compact(t) for t in [title,*body," ".join(body)," ".join([title,*body])]}:
            bad.append("missing notes or reading the slide verbatim")
        elif compact(notes) in scripts:
            warn.append(f"same speaker notes as p{scripts[compact(notes)]}; verify page-specific reasoning")
        elif SequenceMatcher(None,compact(notes),compact(" ".join(body))).ratio()>.8:
            warn.append("notes close to body; add interpretation")
        scripts[compact(notes)]=n
        if not bridge and n<len(rows):warn.append("verify spoken handoff to next page")
        duration=r.get("seconds",0)
        if type(duration) not in (float,int) or not duration>0:
            bad.append("assign positive speaking seconds");duration=0
        spoken=notes+" "+bridge
        pace=len(re.findall(r"[\u3400-\u9fff]",spoken))/4+len(re.findall(r"[A-Za-z0-9]+",spoken))/2.1
        if pace>1.12*duration:warn.append("rehearse: notes likely over time")
        if len(body)>5 or sum(len(compact(v)) for v in body)>265:warn.append("dense body; move subordinate evidence to notes")
        refs=r.get("evidence",[])
        checked=src["pages"][n-1]["evidence"]
        valid=[(e,c) for e,c in zip(refs,checked) if c["status"]!="unverified"]
        usable=[e for e,c in valid if not c.get("metadata") and e["file"] not in ("task.md","case.json") and not e["file"].startswith("environment/")]
        if not usable:bad.append("no located scientific source")
        quantities=check_quantities(r,usable,bad,warn)
        owners=check_owners(r,usable,bad,warn)
        inferences=audit_inference(r,usable,checked,bad,warn)
        if "result" in role.split("+"):
            if not any(e.get("owner")=="paper" and e.get("kind") in ("measurement","analysis","demonstration","theory","synthesis") for e in usable):
                bad.append("result needs a paper-owned finding, proof, synthesis or demonstration")
            if r.get("finding")=="measurement" and not any(e.get("owner")=="paper" and e.get("kind")=="measurement" for e in usable):
                bad.append("no measured result for empirical assertion")
        for e in usable:
            if e.get("kind")=="measurement":
                passage=e.get("quote","") or e.get("visual","")
                if re.search(r"\b(?:illustrative (?:example|schematic)|simulation only|schematic (?:diagram|illustration)|not (?:measured|experimental) data)\b|仅供示意|示意图|非实测",passage,re.I):
                    bad.append("measurement source marked as schematic or illustrative; cite measured data separately")
                elif re.search(r"\b(schematic|illustrative)\b",passage,re.I):
                    warn.append("caption suggests a schematic; confirm evidence class")
                if e.get("owner")=="paper" and re.match(r"\s*(?:the )?(?:(?:prior|earlier|previous) (?:team|study|work|studies|authors?) (?:reported|found|measured)|(?:前人|既往研究|此前研究)(?:报道|报告|发现))",passage,re.I):
                    bad.append("prior work tagged as paper measurement; split prior and current evidence")
            if not e.get("supports"):warn.append("specify claim supported by each source")
        figs=([r["figure"]] if r.get("figure") else [])+r.get("extra_figures",[])
        visible=[title,*body,*r.get("saved_values",[])]
        for f in figs:
            cap=f.get("caption","")
            visible.append(cap)
            if not cap:warn.append("missing figure caption")
            file=f.get("file","")
            if file and not file.startswith("@") and not file.lower().endswith(".pdf"):
                if not any(e["file"]==file and e["loc"]=="image" for e in usable):
                    bad.append("standalone picture needs its own image evidence: "+file)
            if file.startswith("@"):
                warn.append("verify derived visual against cited original and record transformation: "+file)
            if file.lower().endswith(".pdf") and not file.startswith("@"):
                local=[e for e in usable if e["file"]==file and e["loc"]==f"p{f.get('page')}"]
                if not local:bad.append("PDF crop lacks same-file, same-page reference")
                for ident in ids(cap):
                    if not any(ident in ids(e.get("quote","")+" "+e.get("visual","")) for e in local):
                        bad.append(f"{ident} caption not anchored to crop page")
            if "table" in f:visible.extend(", ".join(str(x) for x in line) for line in f["table"])
            if "series" in f:
                visible.extend(f"{k}: {v} {f.get('unit','')}" for vv in f["series"].values() for k,v in zip(f["categories"],vv))
        lines=visible+speaker+[claim]
        mentioned={tag for line in lines for tag in ids(line)}
        labels=[]
        for tag in sorted(mentioned):
            literal=[i for i,e in enumerate(refs,1) if e in usable and tag in ids(e.get("quote",""))]
            manual=[i for i,e in enumerate(refs,1) if e in usable and tag in ids(e.get("visual",""))]
            if not literal and manual:
                warn.append(f"{tag}: visual-only label; check panel, page and capture manually")
            labels.append(dict(label=tag,text_refs=literal,visual_refs=manual))
        located={x["label"] for x in labels if x["text_refs"] or x["visual_refs"]}
        if mentioned-located:bad.append(f"unlocated figure/table/equation labels {sorted(mentioned-located)}")
        for b in r.get("bindings",[]):
            idx=b.get("ref")
            if type(idx)!=int or not 1<=idx<=len(refs) or checked[idx-1]["status"]!="text_located" or refs[idx-1] not in usable:
                bad.append(f"binding requires valid textual reference {idx}");continue
            if not binding(visible,b,"slide"):bad.append(f"missing visible pair {b['key']} / {b['value']}")
            for side,text in (("source",[refs[idx-1]["quote"]]),("slide",lines)):
                if not binding(text,b,side):bad.append(f"{side} quantity mismatch for {b['key']} / {b['value']}")
        if not r.get("bindings") and any(re.search(r"\d\s*(?:%|ms\b|µ|kg\b|°|mg\b|Hz\b|秒|倍)",x) for x in lines):
            warn.append("verify numerical ownership and unit; add literal bindings if possible")
        for text in lines:
            if len(compact(text))>80 and any(compact(text) in compact(e.get("quote","")) for e in usable):
                warn.append("long extract; compress without losing qualifications")
        facts=[{**c,**{key:e[key] for key in ("owner","kind","supports") if key in e}} for e,c in zip(refs,checked) if isinstance(e,dict)]
        pages.append(dict(page=n,role=role,claim=claim,story_to_next=bridge,range_s=[elapsed,elapsed+duration],
                          notes_estimate_s=round(pace,1),references=facts,labels=sorted(mentioned),
                          quantity_checks=quantities,owner_checks=owners,label_checks=labels,inference_checks=inferences,
                          bindings=r.get("bindings",[]),uncertainty=r.get("uncertainty",""),
                          acceptance=r.get("accept",""),issues=bad,warnings=list(dict.fromkeys(warn))))
        elapsed+=duration
        issues.extend(f"p{n}: {m}" for m in bad)
        warnings.extend(f"p{n}: {m}" for m in pages[-1]["warnings"])
    if elapsed>plan.get("seconds",elapsed):issues.append("total time over budget")
    if not plan.get("excerpt",False):
        for k in sorted(ROLES-set(roles)):issues.append(f"missing narrative function {k}")
        if all(k in roles for k in ROLES) and not (roles["question"][0]<=roles["result"][0] and roles["method"][0]<=roles["result"][0]<=roles["limit"][-1]):
            warnings.append("nonlinear order: check that previews, method and scope are intelligible")
    return dict(issues=issues,warnings=warnings,pages=pages,roles=dict(roles),seconds=elapsed,
                limits="Literal matches, selected units and explicit named pairs only. Check inference, owner, units, panel identity, visual observations and spoken pace manually.")
