"""Convert in a fresh Office profile. Compare each rendered page with its source slide."""
from collections import Counter
from io import BytesIO
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import unicodedata

from PIL import Image, ImageChops, ImageStat, ImageDraw
from pptx import Presentation


def _run(args, seconds=45):
    posix = os.name == "posix"
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          start_new_session=posix) as proc:
        try:
            data = proc.communicate(timeout=seconds)[0]
        except subprocess.TimeoutExpired:
            if posix:
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.communicate()
            raise
    text = data.decode("utf-8", "replace").strip()
    if proc.returncode:
        raise RuntimeError(f"{Path(args[0]).name} exit {proc.returncode} {text[-800:]}")
    return text


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wps(deck, work, report):
    """Automatic local Windows fallback using the already installed WPS COM server."""
    script=Path(__file__).with_name("wps_export.ps1")
    shell=shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not shell or not script.is_file():
        raise RuntimeError("LibreOffice absent and no PowerShell/WPS fallback available; provide a real Office export.")
    pdf=work/(deck.stem+".pdf")
    out=_run([shell,"-NoProfile","-File",str(script),
              "-Deck",str(deck),"-Pdf",str(pdf)],105)
    report["log"]=out[-1500:]
    proof=json.loads(out.strip().splitlines()[-1])
    engine=proof["engine"]
    if not pdf.is_file() or proof["source"]!=_sha(deck) or proof["pdf"]!=_sha(pdf):
        raise RuntimeError("Office export receipt does not match deck/PDF")
    report.update(office_receipt=proof,renderer=engine+" "+str(proof["version"]),filter=engine+" SaveAs PDF (32)")
    return pdf


def _pdf(deck, work, supplied, report):
    if supplied is not None:
        report["renderer"] = "supplied PDF, conversion provenance unverified"
        report["warnings"].append("Independently confirm supplied PDF is the export of this deck.")
        return Path(supplied)
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        if os.name=="nt":
            return _wps(deck,work,report)
        raise RuntimeError("LibreOffice absent. Locate soffice on PATH or provide a real Office export.")
    options = [office, "-env:UserInstallation=" + (work / "profile").as_uri(), "--headless",
               "--nologo", "--nodefault", "--norestore", "--nofirststartwizard"]
    report["renderer"] = Path(office).name
    try:
        report["renderer"] = _run(options + ["--version"], 10)
    except Exception as exc:
        report["warnings"].append(f"Office version unavailable: {exc}")
    report["filter"] = "pdf:impress_pdf_Export"
    report["log"] = _run(options + ["--convert-to", report["filter"], "--outdir",
                                    str(work), str(deck)], 105)[-1500:]
    path = work / (deck.stem + ".pdf")
    if not path.is_file():
        raise RuntimeError("Office produced no PDF. " + report["log"])
    return path


def _pages(pdf, work, report):
    try:
        import fitz
        if not hasattr(fitz, "VersionBind"):
            raise ImportError()
    except ImportError:
        yield from _poppler(pdf, work, report)
        return
    report["inspection"] = f"PyMuPDF {fitz.VersionBind}"
    with fitz.open(pdf) as doc:
        report["pdf_pages"] = len(doc)
        for page in doc:
            w, h = page.rect.width, page.rect.height
            scale = min(1600 / w, 1600 / h)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            spans = [s for block in page.get_text("dict", flags=0)["blocks"]
                     for line in block.get("lines", []) for s in line["spans"]]
            images = [img["bbox"] for img in page.get_image_info()]
            yield im, page.get_text(), (w, h), spans, images


def _poppler(pdf, work, report):
    if not shutil.which("pdftoppm"):
        raise RuntimeError("Need PyMuPDF or pdftoppm to render PDF pages")
    report["inspection"] = _run(["pdftoppm", "-v"]).splitlines()[0]
    _run(["pdftoppm", "-scale-to", "1450", "-png", str(pdf), str(work / "p")], 95)
    paths = sorted(work.glob("p-*.png"), key=lambda x: int(x.stem[2:]))
    try:
        import pdfplumber
    except ImportError:
        report["warnings"].append("No pdfplumber or PyMuPDF. Check fonts and pictures visually.")
        report["pdf_pages"] = len(paths)
        texts = []
        if shutil.which("pdftotext"):
            texts = _run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"]).split("\f")
        else:
            report["issues"].append("No PDF text extractor. Compare page text manually.")
        for i, path in enumerate(paths):
            with Image.open(path) as im:
                yield im.convert("RGB"), texts[i] if i < len(texts) else None, None, [], None
        return
    report["inspection"] += f", pdfplumber {pdfplumber.__version__}"
    with pdfplumber.open(pdf) as doc:
        report["pdf_pages"] = len(doc.pages)
        for path, page in zip(paths, doc.pages):
            spans = [{"text": c["text"], "font": c["fontname"], "size": c["size"],
                      "bbox": (c["x0"], c["top"], c["x1"], c["bottom"])}
                     for c in page.chars if c["text"].strip()]
            images = [(c["x0"], c["top"], c["x1"], c["bottom"]) for c in page.images]
            with Image.open(path) as im:
                yield im.convert("RGB"), page.extract_text() or "", (page.width, page.height), spans, images


def _normalize(s):
    return unicodedata.normalize("NFKC", s).replace("−", "-").replace("\xad", "")


def _flat(s):
    return "".join(_normalize(s).split()).casefold()


def _numbers(s):
    return Counter(re.findall(r"[+\-±]?\d+(?:[.,]\d+)*(?:[eE][+\-]?\d+)?%?",
                             re.sub(r"(?<=\d)\s+%", "%", _normalize(s))))


def _objects(slide, size):
    texts, names, pics, charts = [], set(), [], []

    def visit(shapes, grouped=False):
        for s in shapes:
            if hasattr(s, "shapes"):
                visit(s.shapes, True)
                continue
            frames = [s.text_frame] if s.has_text_frame else []
            if s.has_table:
                frames += [c.text_frame for c in s.table.iter_cells() if not c.is_spanned]
            if s.has_chart:
                charts.append(s.name)
            if s._element.tag.endswith("}pic"):
                box = None
                if not grouped and None not in (s.left, s.top, s.width, s.height):
                    w, h = size
                    box = (s.left/w, s.top/h, (s.left+s.width)/w, (s.top+s.height)/h)
                pics.append((s, box))
            for frame in frames:
                for p in frame.paragraphs:
                    if p.text.strip():
                        texts.append((s.name, p.text.strip()))
                    for run in p.runs:
                        if run.font.name and not run.font.name.startswith("+"):
                            names.add(run.font.name)
    visit(slide.shapes)
    return texts, names, pics, charts


def _compare_picture(shape, crop):
    """Unrotated, uncropped opaque rasters only. Mean RGB error after low-pass filtering."""
    try:
        if shape.rotation or any(abs(c) > 1e-5 for c in (
                shape.crop_top, shape.crop_bottom, shape.crop_left, shape.crop_right)):
            return None
        with Image.open(BytesIO(shape.image.blob)) as original:
            if "A" in original.getbands() or "transparency" in original.info:
                return None
            expected = original.convert("RGB").resize((48, 48))
            diff = ImageChops.difference(expected, crop.resize(expected.size))
            return round(sum(ImageStat.Stat(diff).mean) / 3, 2)
    except (OSError, ValueError, KeyError, AttributeError, Image.DecompressionBombError):
        return None



def _lost_lines(texts, pdf_text):
    """Flag major lost/replaced prose; tolerate line wrapping, hyphenation and reordered columns.

    Very short labels, formulas, tables and text converted to paths still need a
    direct visual check. Do not use OCR or a missing font as proof of authorship.
    """
    flatten=lambda s: re.sub(r"[\W\d_]+","",_normalize(s).casefold())
    page=flatten(pdf_text)
    if not page:
        return []
    lost=[]
    for name,line in texts:
        terms=flatten(line)
        # Character trigrams survive changes to whitespace, punctuation, layout
        # order between otherwise intact text boxes, and common substitutions.
        limit=7 if re.search(r"[\u3400-\u9fff]",terms) else 14
        if len(terms)<limit or terms in page: continue
        grams={terms[i:i+3] for i in range(len(terms)-2)}
        hits=sum(g in page for g in grams)
        if len(grams)>=5 and hits/len(grams) < .30:
            lost.append({'shape':name,'text':line[:120],'coverage':round(hits/len(grams),3)})
    return lost



def _check(record, source, image, text, dimensions, spans, images):
    texts, names, pics, charts = source
    errors, warnings = record["issues"], record["warnings"]
    record.update(text_blocks=len(texts), pictures=len(pics), native_charts=charts,
                  explicit_fonts=sorted(names), pdf_images=len(images) if images is not None else None)
    if text is not None:
        flat = _flat(text)
        # Mixed baselines can move Latin letters to a separate extracted line.
        # Require an exact match in PDF drawing order before overriding that miss.
        drawn = _flat("".join(s["text"] for s in spans)) if spans else ""
        reordered = [name for name,t in texts if _flat(t) not in flat and _flat(t) in drawn]
        if reordered:
            record["verified_in_drawing_order"] = reordered
        pending = [(name,t) for name,t in texts if _flat(t) not in drawn]
        suspect = [{"shape": name, "text": t[:120]} for name, t in pending if _flat(t) not in flat]
        missing = _numbers("\n".join(t for _, t in texts)) - _numbers(text)
        if missing:
            errors.append(f"Check missing or reformatted numeric tokens {dict(missing)}")
        if suspect:
            record["text_review"] = suspect
            lost=_lost_lines(pending,text)
            if lost:
                record["missing_text"]=lost
                errors.append("missing editable content in PDF: "+", ".join(x["shape"] for x in lost))
            if texts and not flat:
                errors.append("No PDF text extracted for editable slide text")
            else:
                warnings.append("Inspect unmatched text for clipping or extraction reordering.")
        if "\ufffd" in text:
            errors.append("PDF extraction contains replacement characters. Check glyphs.")
    if ImageStat.Stat(image.convert("L")).stddev[0] < .2:
        errors.append("Rendered page appears blank")
    if not dimensions:
        return
    w, h = dimensions
    record["pdf_size_pt"] = [round(w, 2), round(h, 2)]
    fonts = sorted({s["font"].split("+")[-1] for s in spans})
    record["pdf_fonts"] = fonts
    key = lambda s: re.sub(r"[\s_-]", "", s.casefold())
    absent = [f for f in sorted(names) if not any(key(f) in key(g) for g in fonts)]
    if absent:
        warnings.append("Possible font substitution or aliases: " + ", ".join(absent))
    if spans:
        record["min_pdf_size_pt"] = round(min(s["size"] for s in spans), 1)
        if record["min_pdf_size_pt"] < 10:
            warnings.append("Review small glyphs. Distinguish labels, scripts and footer from body.")
        if any(x < -3 or y < -3 or a > w+3 or b > h+3 for x, y, a, b in (s["bbox"] for s in spans)):
            warnings.append("Rendered text approaches or crosses the page boundary.")
    for shape, box in pics:
        name = shape.name
        if not box:
            warnings.append(f"Check grouped or unresolved image {name} manually")
            continue
        x, y, a, b = box
        area = (a-x)*(b-y)
        hit = max((max(0, min(a, r/w)-max(x, l/w)) * max(0, min(b, d/h)-max(y, t/h))
                   for l, t, r, d in images), default=0)
        if hit < .45 * area:
            warnings.append(f"No matching raster at {name}. Check vector conversion or missing figure.")
        if 0 <= x < a <= 1 and 0 <= y < b <= 1 and area > .005:
            crop = image.crop(tuple(round(v*n) for v, n in zip(box, image.size*2)))
            if hit < .45 * area and ImageStat.Stat(crop.convert("L")).stddev[0] < .2:
                errors.append(f"Blank image region at {name}")
            delta = _compare_picture(shape, crop)
            record.setdefault("figure_checks", []).append({"shape": name, "mean_rgb_error_255": delta})
            if delta is not None and delta > 15:
                warnings.append(f"Image mismatch at {name}. Check substitution, overlays or effects.")


"""Second check for horizontal, single-series value charts. Unknown when no unique match."""
def bar_geometry(page,shape):
    import re,statistics,math
    from pptx.enum.chart import XL_CHART_TYPE
    ch=shape.chart
    out={'shape':shape.name,'status':'review'}
    def skip(msg):
        out['reason']=msg
        return out
    if ch.chart_type!=XL_CHART_TYPE.BAR_CLUSTERED or len(ch.series)!=1:
        return skip('Only simple single-series horizontal bars are supported')
    x,y,w,h=[v/12700 for v in (shape.left,shape.top,shape.width,shape.height)]
    area=page.crop((max(0,x-1),max(0,y-1),min(page.width,x+w+1),min(page.height,y+h+1)))
    words=area.extract_words()
    keys=[x.label for x in ch.plots[0].categories]
    values=list(ch.series[0].values)
    if len(set(keys))!=len(values) or not all(v is not None and math.isfinite(v) for v in values):
        return skip('Ambiguous category or empty value')
    cy=lambda t:(t['top']+t['bottom'])/2
    cx=lambda t:(t['x0']+t['x1'])/2
    rows=[]
    for k in keys:
        hits=[a for a in words if a['text']==k]
        if len(hits)!=1:return skip('Need unique, unwrapped category text')
        rows.append(cy(hits[0]))
    if len(rows)<2 or min(b-a for a,b in zip(sorted(rows),sorted(rows)[1:]))<10:
        return skip('Ambiguous category spacing')
    ticks=[]
    for t in words:
        label=t['text'].replace('−','-')
        if re.fullmatch(r'[+-]?\d+(?:[.]\d+)?',label) and min(abs(cy(t)-v) for v in rows)>6:
            ticks.append((cy(t),cx(t),float(label)))
    lines=[]
    for yp,_,_ in ticks:
        seq=sorted((x1,v) for y1,x1,v in ticks if abs(yp-y1)<2.2)
        if len(seq)>=3 and seq not in lines and any(v==0 for x1,v in seq):lines.append(seq)
    if len(lines)!=1:return skip('No unique linear axis with a labelled zero')
    labels=lines[0]
    zero=next(x1 for x1,v in labels if v==0)
    slopes=[(b-a)/(v-u) for (a,u),(b,v) in zip(labels,labels[1:]) if v>u]
    if len(slopes)!=len(labels)-1:return skip('Non-linear or reversed value scale')
    scale=(labels[-1][0]-labels[0][0])/(labels[-1][1]-labels[0][1])
    if max(abs(x1-zero-scale*v) for x1,v in labels)>3.0:return skip('Ambiguous label positions')
    out.update(axis_ticks=labels,zero_pt=round(zero,2),pt_per_unit=round(scale,4),bars=[])
    tol=max(3.0,.012*(labels[-1][0]-labels[0][0]))
    gap=statistics.median(b-a for a,b in zip(sorted(rows),sorted(rows)[1:]))
    mismatches=[]
    for k,yp,v in zip(keys,rows,values):
        marks=[a for a in area.rects if a.get('fill') and 3<a['height']<gap*.96 and a['width']>.4 and abs(cy(a)-yp)<min(.22*gap,5)]
        if len(marks)>1 or (not marks and abs(v*scale)>tol):
            return skip('Cannot identify an unambiguous rectangle for every nonzero row')
        left,right=sorted([zero,zero+v*scale])
        interval=[marks[0]['x0'],marks[0]['x1']] if marks else [zero,zero]
        delta=max(abs(a-b) for a,b in zip(interval,[left,right]))
        out['bars'].append(dict(category=k,value=v,expected_pt=[round(left,2),round(right,2)],
                                observed_pt=[round(a,2) for a in interval] if marks else None,error_pt=round(delta,2)))
        if delta>tol:mismatches.append(k)
    out.update(tolerance_pt=round(tol,2),mismatches=mismatches,status='mismatch' if mismatches else 'matched')
    return out

def compare_bar_pdf(prs,dest,report):
    from pptx.enum.chart import XL_CHART_TYPE
    candidates=[(i,s) for i,slide in enumerate(prs.slides) for s in slide.shapes
                if s.has_chart and s.chart.chart_type==XL_CHART_TYPE.BAR_CLUSTERED and len(s.chart.series)==1]
    if not candidates:return
    try:
        import pdfplumber
        with pdfplumber.open(dest) as pdf:
            for i,s in candidates:
                try:measure=bar_geometry(pdf.pages[i],s)
                except Exception as exc:measure=dict(status='review',reason=str(exc))
                row=report['pages'][i]
                row.setdefault('bar_geometry',[]).append(measure)
                if measure['status']=='matched':continue
                kind='issues' if measure['status']=='mismatch' else 'warnings'
                msg='Inspect horizontal bar origins and endpoints against their axis: '+str(measure.get('mismatches') or measure.get('reason'))
                row[kind].append(msg)
                report[kind].append('p'+str(i+1)+' '+msg)
    except Exception as exc:
        report['warnings'].append('Bar geometry unavailable. Check the baseline and lengths manually. '+str(exc))


def export(deck, out, *, pdf=None):
    """Use a clean per-build output directory. An explicitly supplied PDF is only for comparison."""
    deck, out = Path(deck).resolve(), Path(out).resolve()
    r = dict(issues=[], warnings=[], pages=[],
             limits="Text and image regions are diagnostics. Inspect all previews for clipping, "
                    "overlap, plotted values, legibility, missing glyphs and theme font substitutions.")
    try:
        r["pptx_sha256"] = _sha(deck)
        prs = Presentation(str(deck))
        size = prs.slide_width, prs.slide_height
        r["slides"] = len(prs.slides)
        (out / "pages").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            source = _pdf(deck, work, pdf, r)
            with source.open("rb") as stream:
                if b"%PDF-" not in stream.read(1024):
                    raise ValueError("No PDF header")
            dest = out / "deck.pdf"
            if source.resolve() != dest.resolve():
                shutil.copyfile(source, dest)
            r.update(pdf=dest.name, pdf_sha256=_sha(dest))
            for i, (im, text, dims, spans, images) in enumerate(_pages(dest, work, r), 1):
                preview = f"pages/{i:03d}.png"
                im.save(out / preview,compress_level=2)
                row = dict(page=i, preview=preview, issues=[], warnings=[])
                r["pages"].append(row)
                if i <= r["slides"]:
                    try:
                        if dims and any(abs(pt - emu/12700) > 1.5 for pt, emu in zip(dims, size)):
                            row["issues"].append("Page dimensions differ from template deck")
                        import cellproof
                        cellproof.inspect(prs.slides[i-1],spans,row)
                        _check(row, _objects(prs.slides[i-1], size), im, text, dims, spans, images)
                    except Exception as exc:
                        row["issues"].append(f"Page check failed: {exc}")
                for key in ("issues", "warnings"):
                    r[key].extend(f"p{i} {msg}" for msg in row[key])
            try:
                compare_bar_pdf(prs,dest,r)
            except Exception as exc:
                r['warnings'].append('Check plotted lengths manually. Diagnostic unavailable: '+str(exc))
            n = len(r["pages"])
            if not n or not n == r["slides"] == r["pdf_pages"]:
                r["issues"].append(f"Check counts: {r['slides']} slides, {r['pdf_pages']} PDF pages, {n} previews")
            if n:
                cols = min(3, n)
                sheet = Image.new("RGB", (cols*432, math.ceil(n/cols)*265), "#e2e5e9")
                for j, page in enumerate(r["pages"]):
                    x, y = j%cols*432+6, j//cols*265+6
                    with Image.open(out / page["preview"]) as thumb:
                        thumb.thumbnail((420, 235))
                        sheet.paste(thumb, (x, y))
                    ImageDraw.Draw(sheet).text((x, y+236), str(j+1), fill="#222222")
                sheet.save(out / "contact.png")
                r["contact"] = "contact.png"
    except Exception as exc:
        r["issues"].append(f"Export/inspection failed: {type(exc).__name__}: {exc}")
    return r
