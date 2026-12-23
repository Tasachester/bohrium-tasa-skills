"""Resolve title selectors against the pinned version and check withdrawn literals after writing."""
from copy import deepcopy
import media, revision, template


def expand(root, plan):
    result = deepcopy(plan)
    edits = result.get("edits", [])
    lookups = []
    if not any("page_title" in op for op in edits):
        return result, lookups
    path = media.source(root, result["starter"])
    if result.get("starter_sha256") != media.digest(path):
        raise ValueError("title lookup requires a pinned original SHA-256")
    titles = {}
    for n, slide in enumerate(template.open_deck(path).slides, 1):
        heading = slide.shapes.title
        if heading is not None and heading.text.strip():
            titles.setdefault(heading.text, []).append(n)
    for index, op in enumerate(edits, 1):
        if "page_title" not in op:
            continue
        title = op.pop("page_title")
        if not isinstance(title, str) or len(titles.get(title, [])) != 1:
            raise ValueError(f"edit {index}: title absent or ambiguous. Use a verified page number.")
        n, = titles[title]
        if "page" in op and (type(op["page"]) is not int or op["page"] != n):
            raise ValueError(f"edit {index}: title and page disagree")
        op["page"] = n
        lookups.append(dict(edit=index, page=n, original_title=title))
    return result, lookups


def check(path, rules):
    slides = list(template.open_deck(path).slides)
    hits = []
    for rule in rules:
        n, token = rule["page"], rule["text"]
        if type(n) is not int or not 1 <= n <= len(slides) or not isinstance(token, str) or not token.strip():
            raise ValueError("specify a page and a nonempty withdrawn phrase")
        fields = rule.get("fields", ["body", "table", "notes"])
        if not isinstance(fields, list) or not fields or set(fields) - {"body", "table", "notes"}:
            raise ValueError("fields must select body, table or notes")
        slide = slides[n-1]
        def test(field, address, text):
            if field in fields and token in text:
                hits.append(dict(page=n, field=field, address=address, text=token))
        for obj in revision.flatten(slide.shapes):
            if obj.has_text_frame:
                test("body", obj.shape_id, obj.text)
            if obj.has_table:
                for i, row in enumerate(obj.table.rows, 1):
                    for j, cell in enumerate(row.cells, 1):
                        test("table", [obj.shape_id, i, j], cell.text)
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            if frame is not None:
                test("notes", "speaker", frame.text)
    return dict(hits=hits, issues=[f"p{h['page']} retired literal remains in {h['field']} {h['address']}" for h in hits],
                warnings=[])
