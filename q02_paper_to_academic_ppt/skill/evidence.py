"""Source index and per-slide provenance. Matches locate text, never prove meaning."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def _sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _pdf(path):
    errors = []
    try:
        import fitz
        with fitz.open(path) as pdf:
            return 'PyMuPDF', [p.get_text() for p in pdf]
    except Exception as exc:
        errors.append(str(exc))
    if shutil.which('pdftotext'):
        try:
            p = subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', str(path), '-'],
                               capture_output=True, timeout=45, check=True)
            pages = p.stdout.decode().split('\f')
            if pages and not pages[-1].strip():
                pages.pop()
            return 'pdftotext', pages
        except Exception as exc:
            errors.append(str(exc))
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            # Tight text columns often have <3 pt word spaces. Respect the PDF
            # content stream order so margin notices do not split paragraphs.
            return 'pdfplumber', [p.extract_text(x_tolerance=1, use_text_flow=True) or '' for p in pdf.pages]
    except Exception as exc:
        raise ValueError('PDF extraction failed: ' + ', '.join(errors + [str(exc)])) from exc


def _shape_text(shapes):
    for shape in shapes:
        if hasattr(shape, 'shapes'):
            yield from _shape_text(shape.shapes)
        elif shape.has_table:
            for row in shape.table.rows:
                yield '\t'.join(c.text for c in row.cells)
        elif shape.has_text_frame and shape.text:
            yield shape.text


def _read(path):
    ext = path.suffix.lower()
    fields = {}
    if ext == '.pdf':
        backend, parts = _pdf(path)
        prefix = 'p'
    elif ext in ('.pptx', '.pptm'):
        from pptx import Presentation
        backend, parts, prefix = 'python-pptx', [], 's'
        for slide in Presentation(str(path)).slides:
            text = list(_shape_text(slide.shapes))
            if slide.has_notes_slide:
                frame = slide.notes_slide.notes_text_frame
                if frame and frame.text:
                    text.append('\n[NOTES]\n' + frame.text)
            parts.append('\n'.join(text))
    elif ext == '.docx':
        with ZipFile(path) as z:
            doc = ET.fromstring(z.read('word/document.xml'))
        parts = [''.join(t.text or '' for t in p.iterfind('.//{*}t'))
                 for p in doc.iterfind('.//{*}p')]
        backend, prefix = 'document.xml', 'd'
    elif ext in ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.gif', '.webp', '.svg'):
        if ext == '.svg':
            if ET.parse(path).getroot().tag.split('}')[-1] != 'svg':
                raise ValueError('invalid SVG root')
        else:
            from PIL import Image
            with Image.open(path) as im:
                fields['pixels'] = list(im.size)
                im.verify()
        return {'image': ''}, {'backend': 'visual only', **fields}
    elif ext in ('.txt', '.md', '.rst', '.csv', '.tsv', '.json', '.jsonl', '.yaml',
                 '.yml', '.tex', '.bib', '.xml', '.html', '.log', '.dat'):
        parts = path.read_text(encoding='utf-8-sig').splitlines()
        backend, prefix = 'UTF-8', 'L'
    else:
        raise ValueError('no text adapter; inspect original with an appropriate reader')
    return {prefix + str(i): text for i, text in enumerate(parts, 1)}, {'backend': backend}


def index(root, work):
    """Create compact work/sources.json and readable, located work/sources/Fnnn.txt."""
    root, work = Path(root).resolve(), Path(work).resolve()
    if not root.is_dir() or root == work:
        raise ValueError('provide separate input and work directories')
    (work / 'sources').mkdir(parents=True, exist_ok=True)
    report = {'files': [], 'warnings': []}
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or not path.is_file() or work in path.parents:
            continue
        rel = path.relative_to(root).as_posix()
        if root not in path.resolve().parents:
            report['warnings'].append(f'{rel}: outside input, skipped')
            continue
        key = f"F{len(report['files'])+1:03}"
        item = {'id': key, 'file': rel, 'locators': None, 'text_file': None}
        report['files'].append(item)
        try:
            item['sha256'] = _sha(path)
            blocks, info = _read(path)
            item.update(info)
            locs = list(blocks)
            if not locs and path.suffix.lower()=='.pptx':
                item["note"]="No sample slides, inspect template layouts"
                continue
            if not locs:
                raise ValueError('empty source')
            item['locators'] = locs[0] if len(locs) == 1 else locs[0] + '..' + locs[-1]
            item['locator_count'] = len(blocks)
            if 'image' in blocks:
                continue
            output = work / 'sources' / f'{key}.txt'
            with output.open('w', encoding='utf-8') as f:
                for loc, block in blocks.items():
                    f.write(f'[{loc}]\t{block}\n')
            item['text_file'] = output.relative_to(work).as_posix()
            blanks = [k for k, v in blocks.items() if k.startswith('p') and not v.strip()]
            if blanks:
                item['blank_pages'] = blanks
                report['warnings'].append(f'{rel}: render/OCR these pages before use: {blanks}')
        except Exception as exc:
            item['error'] = str(exc)
            report['warnings'].append(f'{rel}: {exc}')
    (work / 'sources.json').write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
    return report


def _fold(text):
    return ' '.join(text.split())


def _block(blocks, loc):
    if loc in blocks:
        return blocks[loc]
    match = re.fullmatch(r'L([1-9]\d*)-L([1-9]\d*)', loc)
    if match:
        start, end = map(int, match.groups())
        if f'L{start}' in blocks and start <= end <= len(blocks):
            return '\n'.join(blocks[f'L{i}'] for i in range(start, end + 1))
    raise ValueError('unknown source locator ' + loc)


def _locate(block, literal, occurrence):
    """Count only complete occurrences, not a substring of a signed decimal or unit."""
    if occurrence is not None and (type(occurrence) is not int or occurrence < 1):
        raise ValueError('occurrence must be a positive integer')
    start, count, chosen = -1, 0, None
    while True:
        start = block.find(literal, start + 1)
        if start < 0:
            break
        left = block[max(0,start-24):start]
        right = block[start+len(literal):start+len(literal)+24]
        if literal[0].isdigit() and re.search(r'(?:\d[.,]?|[−±+\-]\s*|\d[eE]|[.])$', left):
            continue
        if literal[-1].isdigit() and re.match(r'(?:\d|[.,]\d|[eE][−+\-]?\d|\s*[%％])', right):
            continue
        if re.search(r'\d\s*[a-zA-Zµμ°]+$', literal) and re.match(
                r'[A-Za-zµμ²³]|\s*(?:[/·⋅^∕⁄]|per\b|[−-]\d)', right):
            continue
        count += 1
        if count == (occurrence or 1):
            chosen = start
        if count >= max(2, occurrence or 1):
            break
    if not count and literal in block:
        raise ValueError('numeric boundary cuts a value, sign or unit; quote the complete expression')
    if count and chosen is None:
        raise ValueError('no such complete occurrence in this locator')
    return chosen, count > 1


def _numbers(text):
    return set(re.findall(r'[−+-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?%?', text))


def _physical_pages(root, rows):
    """Gather requested PDF pages by actual file so aliases share the same lookup."""
    requests={}
    for slide in rows:
        if not isinstance(slide,dict) or not isinstance(slide.get('evidence'),list):continue
        for ref in slide['evidence']:
            if not isinstance(ref,dict):continue
            name=ref.get('file')
            if not isinstance(name,str) or not name.lower().endswith('.pdf'):continue
            try:
                path=Path(name)
                if path.is_absolute() or '..' in path.parts:continue
                source=(root/path).resolve()
                if root not in source.parents:continue
                ids=requests.setdefault(source,set())
                m=re.fullmatch(r'p([1-9]\d{0,8})',str(ref.get('loc')))
                if m:ids.add(int(m[1]))
            except (OSError,ValueError,RuntimeError):continue
    return requests

def _cited(path,requested):
    # Full scan still reads every page. Always read directly from the original
    # for the later audit, with the same text extraction settings.
    if requested:
        try:
            import fitz
            with fitz.open(path) as pdf:
                total=len(pdf)
                if not pdf.needs_pass:
                    blocks={'p'+str(n):pdf[n-1].get_text() for n in sorted(requested) if n<=total}
                    return blocks,{'backend':'PyMuPDF'},total
        except Exception:
            pass  # The original adapter supplies fallbacks and a detailed error.
    blocks,info=_read(path)
    return blocks,info,len(blocks)

def audit(plan, root, work):
    """Re-read each cited original once. Half-open offsets refer to whitespace-folded units."""
    root, work = Path(root).resolve(), Path(work)
    issues, warnings, pages, cache = [], [], [], {}
    inventory = work / 'sources.json'
    prior, items, cited = {}, [], {}
    if inventory.exists():
        try:
            items = json.loads(inventory.read_text(encoding='utf-8'))['files']
            prior = {x['file']: x.get('sha256') for x in items}
        except Exception:
            warnings.append('Unreadable index; inspected originals without a version comparison')
    slides = plan.get('slides')
    if not isinstance(slides, list) or not slides:
        issues.append('no slide plan to check')
        slides = []
    requested=_physical_pages(root,slides)
    normalized={}
    for n, slide in enumerate(slides, 1):
        page = {'slide': n, 'title': slide.get('title'), 'evidence': []}
        pages.append(page)
        refs = slide.get('evidence')
        if not isinstance(refs, list) or not refs:
            issues.append(f'slide {n}: missing evidence array')
            continue
        matched = []
        for j, ref in enumerate(refs, 1):
            key = f'slide {n}, evidence {j}'
            row = {'status': 'unverified'}
            page['evidence'].append(row)
            try:
                if not isinstance(ref, dict):
                    raise ValueError('expected {file, loc, quote or visual}')
                row.update({k: ref[k] for k in ('file', 'loc', 'quote', 'visual', 'supports') if k in ref})
                name, loc = ref.get('file'), ref.get('loc')
                if not isinstance(name, str) or not name.strip() or not isinstance(loc, str):
                    raise ValueError('file and loc must be strings')
                path = Path(name)
                if path.is_absolute() or '..' in path.parts:
                    raise ValueError('use relative input paths')
                source = (root / path).resolve()
                if root not in source.parents or not source.is_file():
                    raise ValueError(f'missing or out-of-root source {name}')
                rel = source.relative_to(root).as_posix()
                if rel not in cache:
                    cache[rel] = (_sha(source), *_cited(source,requested.get(source)))
                digest, blocks, info, total = cache[rel]
                row.update(sha256=digest, resolved_file=rel, **info)
                if rel.casefold() in ('case.json','task.md') or rel.casefold().startswith('environment/'):
                    row['metadata'] = True
                    warnings.append(f'{key}: task metadata cannot certify paper findings')
                if prior.get(rel) and prior[rel] != digest:
                    raise ValueError('source changed since inspection; re-index and review ' + rel)
                if (rel,loc) not in normalized:normalized[rel,loc]=_fold(_block(blocks, loc))
                block=normalized[rel,loc]
                quote, visual = ref.get('quote', ''), ref.get('visual', '')
                if not isinstance(quote, str) or not isinstance(visual, str):
                    raise ValueError('quote and visual must be text')
                if quote.strip():
                    literal = _fold(quote)
                    start, repeated = _locate(block, literal, ref.get('occurrence'))
                    if start is None:
                        raise ValueError(f'quote not found in {rel} at {loc}')
                    end = start + len(literal)
                    row.update(status='text_located', span=[start, end],
                               before=block[max(0,start-95):start], after=block[end:end+95])
                    if not row.get('metadata'):
                        matched.append(literal)
                    if 'occurrence' in ref:
                        row['occurrence'] = ref['occurrence']
                    elif repeated:
                        warnings.append(f'{key}: repeated span; quote more context or specify occurrence')
                        row['ambiguous'] = True
                elif not visual.strip():
                    raise ValueError('provide a literal quote or describe a specific visual observation')
                if visual.strip():
                    row['visual_check'] = 'manual'
                    if not quote.strip():
                        row['status'] = 'visual_locator_only'
                    warnings.append(f'{key}: visually verify {rel} {loc}, axes, legend and units')
                cited.setdefault(rel, {}).setdefault(loc, []).append([n,j])
            except Exception as exc:
                row.update(status='unverified', error=str(exc))
                issues.append(f'{key}: {exc}')
        body = slide.get('body', [])
        values = [slide.get('title'), *(body if isinstance(body, list) else [body]),
                  slide.get('notes'), slide.get('uncertainty'), slide.get('qa'), slide.get('transition'),slide.get('claim')]
        for fig in [slide.get('figure'), *slide.get('extra_figures', [])]:
            if not isinstance(fig,dict):
                continue
            values.extend([fig.get('caption'), fig.get('categories'), fig.get('table'),
                           fig.get('series'), fig.get('unit')])
            if fig.get('file','').lower().endswith('.pdf') and not any(
                    e.get('file')==fig['file'] and e.get('loc')=='p'+str(fig.get('page'))
                    for e in page['evidence']):
                warnings.append(f"slide {n}: cite PDF visual {fig['file']} p{fig.get('page')} explicitly")
        delta = _numbers(' '.join(str(v) for v in values if v)) - _numbers(' '.join(matched))
        if delta:
            page['review_numbers'] = sorted(delta)
            warnings.append(f'slide {n}: check numbers absent from located quotes (including labels): {sorted(delta)}')
    # Physical pages are coverage cues, never a claim that someone read a page.
    coverage = []
    for item in items or [{'file': rel, 'sha256': data[0]} for rel,data in cache.items()]:
        rel = item['file']
        if rel.casefold() in ('case.json','task.md') or rel.casefold().startswith('environment/'):
            continue
        links = cited.get(rel,{})
        record = {k:item[k] for k in ('file','locators','sha256','blank_pages','error') if k in item}
        record['locator_to_slide_ref'] = links
        if rel.lower().endswith('.pdf'):
            total = item.get('locator_count') or (cache[rel][3] if rel in cache else 0)
            if total:
                record['uncited_pages'] = [p for p in range(1,total+1) if f'p{p}' not in links]
        coverage.append(record)
    return {'pages': pages, 'issues': issues, 'warnings': warnings, 'coverage': coverage,
            'coverage_basis': 'scan inventory' if items else 'cited sources only',
            'limits': 'Spans are [start,end) within whitespace-folded locators. Check meaning, numeric ownership, units, figure identity, uncertainty and full-source coverage manually.'}
