"""Reconcile a local edit request with the actual saved objects and immutable source."""
from copy import deepcopy
from pathlib import Path
import json
from pptx.enum.shapes import MSO_SHAPE_TYPE
import media, template

def scope(request):
    ops=request["edits"]
    if not isinstance(ops,list) or not ops or not request.get("starter"):
        raise ValueError("edits requires a starter and non-empty operations")
    assigned=[o.get("page") for o in ops]
    allowed=request.get("allowed_pages",assigned)
    if not isinstance(allowed,list) or not all(type(n) is int and 1<=n<=len(request["slides"]) for n in assigned+allowed):
        raise ValueError("edit page out of range or not an integer")
    if set(assigned)-set(allowed):
        raise ValueError("operation targets a protected page")
    return sorted(set(assigned))

def preserve_inputs(plan,root):
    names={plan.get("template"),plan.get("starter")}
    for row in plan.get("slides",[]):
        names.update(e.get("file") for e in row.get("evidence",[]))
        for art in [row.get("figure",{}),*row.get("extra_figures",[])]:
            names.update([art.get("file"),art.get("data",{}).get("file")])
    for op in plan.get("edits",[]):
        fig=op.get("figure",{})
        names.update([op.get("file"),op.get("data",{}).get("file"),fig.get("file"),fig.get("data",{}).get("file")])
    if (root/"case.json").is_file():names.add("case.json")
    return {name:media.digest(media.source(root,name)) for name in sorted(n for n in names if n and not n.startswith("@"))
            if (root/name).is_file()}

def flatten(shapes):
    for s in shapes:
        if s.shape_type==MSO_SHAPE_TYPE.GROUP:yield from flatten(s.shapes)
        else:yield s

def extract_page(slide,row,layout_id):
    """Derive material for evidence checks from the file, not the proposed replacements."""
    texts=[]; values=[];notes=""
    row["_native_tables"]=[]
    title=slide.shapes.title
    heading=title.text.strip() if title is not None else ""
    for obj in flatten(slide.shapes):
        if obj.has_text_frame and (title is None or title.shape_id!=obj.shape_id):
            texts.extend(t for t in obj.text.splitlines() if t.strip())
        elif obj.has_table:
            row["_native_tables"].append([[c.text for c in r.cells] for r in obj.table.rows])
            values.extend(", ".join(c.text for c in r.cells) for r in obj.table.rows)
        elif obj.has_chart:
            try:
                chart=obj.chart
                unit=chart.value_axis.axis_title.text_frame.text if chart.value_axis.has_title else ""
                labels=[c.label for c in chart.plots[0].categories]
                for series in chart.series:
                    cache={int(x.get("idx")):x.xpath("./c:v")[0].text
                           for x in series._ser.xpath("./c:val/c:numRef/c:numCache/c:pt[c:v]")}
                    values.extend(f"{label}: {cache.get(j,v)} {unit}" for j,(label,v) in enumerate(zip(labels,series.values)))
            except Exception:
                values.append("[review chart axes manually]")
    if slide.has_notes_slide:
        f=slide.notes_slide.notes_text_frame
        if f is not None:notes=f.text.strip()
    if not heading and texts: heading=texts.pop(0)
    if not heading and values:heading=values[0]
    for key,actual in (("title",heading),("notes",notes),("layout",layout_id)):
        if key in row and row[key]!=actual:raise ValueError(f"explicit {key} differs from edited file")
        row[key]=actual
    if "body" in row and row["body"]!=texts:raise ValueError("explicit body differs from edited file")
    row["body"]=texts
    row["saved_values"]=values
    return notes

def apply(request,root,work,dest):
    import edit
    allowed=scope(request)
    starter=media.source(root,request["starter"])
    if not request.get("starter_sha256"):
        raise ValueError("pin starter_sha256 from sources.json before a local edit")
    if media.digest(starter)!=request["starter_sha256"]:raise ValueError("wrong starter version")
    resolved=deepcopy(request)
    resolved.setdefault("template",request["starter"])
    if len(template.open_deck(starter).slides)!=len(request["slides"]):
        raise ValueError("local editing requires metadata for each original slide in order")
    logs=edit.apply(starter,dest,request,root,work)
    # Materialize the full field delta, not just op.new. A partial digit/unit
    # replacement must be audited in its text context. Collapse multiple edits
    # on one field to its original and delivered states and ignore untouched text.
    fields={}
    for record in logs:
        if record["op"] in ("text","cell","notes"):
            key=tuple(record.get(k) for k in ("page","op","shape","row","col"))
            fields[key]=(fields.get(key,[record["before"]])[0],record["after"])
    for page,row in enumerate(resolved["slides"],1):
        row["_changed_text"]=[[before,after] for key,(before,after) in fields.items() if key[0]==page]
        for op in resolved["edits"]:
            if op["page"]==page and op["op"]=="add_figure":
                from source_checks import prose
                row["_changed_text"].extend([["",t] for t in prose({"figure":op["figure"]})])
    prs=template.open_deck(dest)
    original=template.open_deck(starter)
    # Include the actual row header when testing a two-column edited table.
    # The cell-only delta is still kept for partial replacements and unit loss.
    for key in fields:
        page,action,sid,r,c=key
        if action!='cell':
            continue
        def labelled(deck):
            obj=edit._shape(deck.slides[page-1],sid)
            cells=obj.table.rows[r-1].cells
            return f"{cells[0].text}: {cells[1].text}" if len(cells)==2 else None
        before,after=labelled(original),labelled(prs)
        delta=resolved["slides"][page-1]["_changed_text"]
        if after and [before,after] not in delta:
            delta.append([before,after])
    for op,record in zip(resolved["edits"],logs):
        if op["op"]=="chart" and not op.get("data"):
            from source_checks import prose
            row=resolved["slides"][op["page"]-1]
            before=prose({"figure":record["before"]})
            for text in prose({"figure":record["after"]}):
                if text not in before:
                    row["_changed_text"].append(["",text])
    index={l.part:k for k,(_,l) in enumerate(template._layouts(prs))}
    elapsed=0
    pages=[]
    for n,(slide,row) in enumerate(zip(prs.slides,resolved["slides"]),1):
        try: notes=extract_page(slide,row,index[slide.slide_layout.part])
        except Exception as exc:raise ValueError(f"p{n}: {exc}") from exc
        seconds=row.get("seconds",0)
        pages.append(dict(page=n,title=row["title"],layout=row["layout"],layout_name=slide.slide_layout.name,
                     start_s=elapsed,end_s=elapsed+seconds,delivered_notes=notes,
                     changes=[r["reason"] for r in logs if r["page"]==n],figures=[]))
        elapsed+=seconds
    changes=dict(starter=dict(file=request["starter"],sha256=media.digest(starter)),
                 template=resolved["template"],template_sha256=media.digest(media.source(root,resolved["template"])),
                 mode="edit",edits=logs,allowed=allowed,pages=pages,seconds=elapsed,budget=request.get("seconds"),
                 audience=request.get("audience"),deck_sha256=media.digest(dest))
    return resolved,changes

def edit_evidence(plan):
    """Connect changed visuals to their actual page and source references."""
    report=dict(issues=[],warnings=[])
    for page,row in enumerate(plan["slides"],1):
        for art in [row.get("figure") or {},*row.get("extra_figures",[])]:
            file=art.get("data",{}).get("file")
            if file and not any(e.get("file")==file for e in row.get("evidence",[])):
                report["warnings"].append(f"p{page} include a direct source row locator for {file} alongside data.json")
    for op in plan.get("edits",[]):
        page=op["page"]
        refs=plan["slides"][page-1].get("evidence",[])
        art=op.get("figure",op)
        data=art.get("data",{})
        file=art.get("file") or data.get("file")
        if not file:continue
        if file.startswith("@"):
            report["warnings"].append(f"p{page} review derived file and generation record: {file}")
            continue
        loc=None
        if file.lower().endswith(".pdf"):
            loc="p"+str(op.get("source_page") if op["op"]=="picture" else art.get("page"))
        elif not data:loc="image"
        if not any(e.get("file")==file and (not loc or e.get("loc")==loc) for e in refs):
            report["issues"].append(f"p{page}: cite the edited object source {file} {loc or ''}")
    return report

def notes_md(changes):
    return "\n\n".join(f"## {r['page']}  {r['title']}  ({r['start_s']}–{r['end_s']} s)\n\n"+r.get("delivered_notes","")
                      for r in changes["pages"])

def diff(root,path,request,changes):
    import versions
    if request.get("starter"):
        before=media.source(root,request["starter"])
        allowed=scope(request) if "edits" in request else None
        report=versions.compare(before,path,allowed=allowed)
        if allowed is not None:
            missing=set(allowed)-set(report["changed_pages"])
            if missing:report["issues"].append(f"requested edits have no detected effect on {sorted(missing)}")
        return report
    return dict(issues=[],warnings=[],mode="new",before_sha256=None,after_sha256=media.digest(path),
        changed_pages=[s["page"] for s in changes["pages"]],pages=[
        dict(page=s["page"],changed=True,added=s["title"],layout=s["layout"]) for s in changes["pages"]])


def render_pair(root, work, deck, plan, changes, rendered, supplied):
    """Compare same-engine slide images without carrying an extra deliverable in the final bundle."""
    import tempfile, render, versions
    report = dict(issues=[], warnings=[], status="not_applicable")
    if "edits" not in plan:
        return report
    report["status"] = "unverified"
    if not rendered.get("pdf") or supplied:
        report["warnings"].append("Need same-engine exports for protected-page visual comparison; "
                                  "use versions.py diff with both actual PDF paths.")
        return report
    try:
        import fitz
        if not hasattr(fitz, "VersionBind"):
            raise ImportError("PyMuPDF required")
        before = media.source(root, plan["starter"])
        if media.digest(before) != changes["starter"]["sha256"]:
            report["issues"].append("starter changed before visual comparison")
            return report
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            engine = {}
            original_pdf = render._pdf(before, Path(tmp).resolve(), None, engine)
            report = versions.compare(before, deck, allowed=scope(plan),
                                      before_pdf=original_pdf, after_pdf=deck.parent/rendered["pdf"])
            report.update(renderer=engine.get("renderer"), status="blocked" if report["issues"] else "compared")
            report["warnings"].extend(engine.get("warnings", []))
            if report["issues"]:
                return report
            for row in report["pages"]:
                page = row["page"]
                if any(o["page"] == page and o["op"] != "notes" for o in plan["edits"]):
                    if not row.get("visual", {}).get("pixels"):
                        report["warnings"].append(f"p{page}: visible edit requested but no pixel change; check overlays")
    except Exception as exc:
        report["warnings"].append(f"Cannot compare exports automatically: {type(exc).__name__}: {exc}. "
                                  "Inspect protected pages and compare actual versions manually.")
    return report
