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
            return 'pdfplumber', [p.extract_text() or '' for p in pdf.pages]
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
            if 'image' in blocks:
                continue
            output = work / 'sources' / f'{key}.txt'
            with output.open('w', encoding='utf-8') as f:
                for loc, block in blocks.items():
                    f.write(f'[{loc}]\t{block}\n')
            item['text_file'] = output.relative_to(work).as_posix()
            blanks = [k for k, v in blocks.items() if k.startswith('p') and not v.strip()]
            if blanks:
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


def _quote_start(block, literal):
    """Reject numeric substrings while accepting a later whole occurrence."""
    start = block.find(literal)
    if start < 0:
        return -1
    while start >= 0:
        left = block[:start]
        right = block[start+len(literal):]
        cut_left = literal[0].isdigit() and re.search(r"(?:\d[.,]?|[−±+\-]|\d[eE])$",left)
        cut_right = literal[-1].isdigit() and re.match(r"(?:\d|[.,]\d|[eE][−+\-]?\d|%)",right)
        if not cut_left and not cut_right:
            return start
        start = block.find(literal, start+1)
    raise ValueError("numeric boundary cuts a number or sign; quote the full value and context")


def _numbers(text):
    values = re.findall(r'[−+-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?%?', text)
    grouped = re.compile(r'[−+-]?(?:(?:\d{1,3}(?:,\d{3})+)|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?$')
    result = set()
    for value in values:
        percent = value.endswith('%')
        token = value[:-1] if percent else value
        if grouped.fullmatch(token): token = token.replace(',', '')
        result.add(token + ('%' if percent else ''))
    return result


def audit(plan, root, work):
    """Re-read each cited original once. Half-open offsets refer to whitespace-folded units."""
    root, work = Path(root).resolve(), Path(work)
    issues, warnings, pages, cache = [], [], [], {}
    inventory = work / 'sources.json'
    prior = {}
    if inventory.exists():
        try:
            prior = {x['file']: x.get('sha256') for x in json.loads(
                inventory.read_text(encoding='utf-8'))['files']}
        except Exception:
            warnings.append('Unreadable index; inspected originals without a version comparison')
    slides = plan.get('slides')
    if not isinstance(slides, list) or not slides:
        issues.append('no slide plan to check')
        slides = []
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
                    cache[rel] = (_sha(source), *_read(source))
                digest, blocks, info = cache[rel]
                row.update(sha256=digest, **info)
                if prior.get(rel) and prior[rel] != digest:
                    raise ValueError('source changed since inspection; re-index and review ' + rel)
                block = _fold(_block(blocks, loc))
                quote, visual = ref.get('quote', ''), ref.get('visual', '')
                if not isinstance(quote, str) or not isinstance(visual, str):
                    raise ValueError('quote and visual must be text')
                if quote.strip():
                    literal = _fold(quote)
                    start = _quote_start(block, literal)
                    if start < 0:
                        raise ValueError(f'quote not found in {rel} at {loc}')
                    row.update(status='text_located', span=[start, start + len(literal)])
                    matched.append(literal)
                    if block.find(literal, start+1) >= 0:
                        warnings.append(f'{key}: repeated span; quote more context')
                        row['ambiguous'] = True
                elif not visual.strip():
                    raise ValueError('provide a literal quote or describe a specific visual observation')
                if visual.strip():
                    row['visual_check'] = 'manual'
                    if not quote.strip():
                        row['status'] = 'visual_locator_only'
                    warnings.append(f'{key}: visually verify {rel} {loc}, axes, legend and units')
                if rel in ('case.json', 'task.md') or rel.startswith('environment/'):
                    warnings.append(f'{key}: task metadata cannot certify paper findings')
            except Exception as exc:
                row.update(status='unverified', error=str(exc))
                issues.append(f'{key}: {exc}')
        body = slide.get('body', [])
        values = [slide.get('title'), *(body if isinstance(body, list) else [body]),
                  slide.get('notes'), slide.get('uncertainty'), slide.get('qa'), slide.get('transition'),slide.get('claim'),
                  *slide.get("saved_values",[])]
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
    return {'pages': pages, 'issues': issues, 'warnings': warnings,
            'limits': 'Spans are [start,end) within whitespace-folded locators. Check meaning, numeric ownership, units, figure identity, uncertainty and full-source coverage manually.'}
