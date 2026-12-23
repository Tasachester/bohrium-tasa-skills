"""Check unambiguous group-size pairs against located quotes before a deck is built."""
import re
import unicodedata
from pathlib import Path

import evidence


_COUNT = re.compile(
    r"(?:\bn\s*=|样本量(?:为|是|=|:)?|共纳入|共(?=\s*\d+\s*(?:例|人|名|份|个样本)))"
    r"\s*(\d{1,12})(?!\d|[.,]\d|[eE][+-]?\d|\s*%)", re.I)
_LABEL = re.compile(
    r"(?:(?<![a-z0-9_-])([a-z][a-z0-9_-]{0,39})(?:\s+(?:arm|group|cohort)|组)?"
    r"|(干预组|对照组|实验组|试验组|治疗组|安慰剂组|观察组|暴露组|甲组|乙组|丙组|丁组)"
    r"|(?<![一-鿿])([一-鿿]{1,8}组))\s*[:=,]?\s*[\[(]?\s*$", re.I)
_GENERIC = set(("in the at on of and was were is are had has with or for to total "
                "overall subjects participants patients cases group arm cohort groups "
                "sample size baseline followup follow-up dose after before all").split())
_CAUTION = re.compile(
    r"\b(?:not|if|incorrect|wrong|hypothetical|assume|planned|target|instead)\b"
    r"|并非|不是|误写|错误|假设|若|计划|预计|目标|[?]", re.I)


def _normal(text):
    return evidence._fold(unicodedata.normalize("NFKC", text))

def _full_label(head, label, last):
    """Give multiword proper names their own identity, while retaining plain single labels."""
    if not last or not last.isascii() or not label:return last
    part=head[-84:][:label.start()]
    previous=re.search(r'((?:[A-Za-z][A-Za-z0-9_-]{0,32}\s+){1,4})$',part)
    if not previous:return last
    names=[]
    for token in reversed(previous[1].split()):
        if token.casefold() in _GENERIC or token.casefold() in {
                'both','size','sampled','included','assigned','received','enrolled',
                'tested','from','tested','counts','while','versus','vs','but','among','this','that','we'}:break
        if not token[0].isupper() and last[0].isupper():break
        names.insert(0,token)
    return ' '.join([*names,last])


def _sizes(text):
    """Keep fields and list items separate so labels never bridge unrelated claims."""
    text = _normal(text)
    for m in _COUNT.finditer(text):
        head = text[:m.start()]
        label = _LABEL.search(head[-84:])
        name = next(filter(None, label.groups()), "") if label else ""
        if name.casefold() in _GENERIC:
            name = ""
        if name and re.search(r"(?i)[a-z]\s+(?:and|or|&)\s+$|组[与和及、]$", head[:-len(label[0])]):
            name = ""  # A combined sample is not attributable to the last group alone.
        name=_full_label(head,label,name)
        yield name.casefold(), int(m[1]), bool(_CAUTION.search(text))


def _claims(row):
    for key in ("title", "claim", "body", "notes", "transition", "qa", "uncertainty"):
        value = row.get(key)
        if isinstance(value, list):
            for index, line in enumerate(value, 1):
                if isinstance(line, str):
                    yield f"{key}[{index}]", line
        elif isinstance(value, str):
            yield key, value
    for j, fig in enumerate([row.get("figure"), *row.get("extra_figures", [])], 1):
        if isinstance(fig, dict):
            yield f"figure[{j}].caption", str(fig.get("caption", ""))
            for i, cells in enumerate(fig.get("table") or [], 1):
                if isinstance(cells, list) and len(cells) == 2:
                    yield f"figure[{j}].table[{i}]", " ".join(map(str, cells))


def _sources(row, root, pages, cache):
    groups = {}
    for ref, item in enumerate(row.get("evidence", []), 1):
        literal = evidence._fold(item.get("quote", ""))
        if not literal or not _COUNT.search(_normal(literal)):
            continue
        name, loc = item["file"], item["loc"]
        path = (root / name).resolve()
        if Path(name).is_absolute() or ".." in Path(name).parts or root not in path.parents:
            raise ValueError("sample attribution requires a relative input file")
        rel = path.relative_to(root).as_posix().casefold()
        if rel in {"case.json", "task.md"} or rel.startswith("environment/"):
            continue
        if path not in cache:
            cache[path] = evidence._cited(path, pages.get(path))[0]
        source = evidence._fold(evidence._block(cache[path], loc))
        start, repeats = evidence._locate(source, literal, item.get("occurrence"))
        if start is None:
            raise ValueError(f"sample quote not found in {name} at {loc} (evidence {ref})")
        for group, count, caution in _sizes(source[start:start+len(literal)]):
            if not group:
                continue
            ambiguous = (repeats and "occurrence" not in item) or caution
            if start and literal[0].isalnum() and source[start-1].isalnum():
                ambiguous = True
            groups.setdefault(group, []).append(dict(
                ref=ref, file=name, loc=loc, n=count, ambiguous=ambiguous))
    return groups


def process(p, root, case):
    root = Path(root).resolve()
    pages = evidence._physical_pages(root, p["slides"])
    cache = {}
    for i, row in enumerate(p["slides"], 1):
        row.pop("sample_attribution", None)
        claims = [(field, *pair) for field, line in _claims(row) for pair in _sizes(line)]
        if not claims:
            continue
        groups = _sources(row, root, pages, cache)
        checks = row["sample_attribution"] = []
        for field, group, count, caution in claims:
            matches = groups.get(group, [])
            sizes = {x["n"] for x in matches}
            status = "review"
            if len(sizes) == 1 and not caution and not any(x["ambiguous"] for x in matches):
                expected = next(iter(sizes))
                if count != expected:
                    origin = matches[0]
                    raise ValueError(
                        f"p{i} sample attribution conflict in {field}: {group} n={count}, "
                        f"expected n={expected} from evidence {origin['ref']} "
                        f"({origin['file']} {origin['loc']}). Check group, time and population.")
                status = "consistent"
            checks.append(dict(field=field, group=group, n=count, status=status, sources=matches))
    return p
