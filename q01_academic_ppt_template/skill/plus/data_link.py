"""Bind named CSV/TSV cells to native PowerPoint objects and read them back independently."""
import csv
import hashlib
import io
import math
import re
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def _targets(plan):
    for page, row in enumerate(plan.get("slides", []), 1):
        figures = ([row["figure"]] if row.get("figure") else []) + row.get("extra_figures", [])
        for i, fig in enumerate(figures, 1):
            if "data" in fig:
                yield fig, dict(page=page, ordinal=i)
    for i, op in enumerate(plan.get("edits", []), 1):
        action = op.get("op")
        fig = op if action == "chart" else op.get("figure") if action == "add_figure" else None
        if fig and "data" in fig:
            yield fig, dict(page=op.get("page"), edit=i, op=action)


def _letters(n):
    s = ""
    while n:
        n, d = divmod(n - 1, 26)
        s = chr(65 + d) + s
    return s


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _names(values, what):
    _check(isinstance(values, list) and values and
           all(isinstance(x, str) and x.strip() for x in values), "empty or invalid " + what)
    _check(len(set(values)) == len(values), "duplicate " + what)
    return values


def _number(text, loc):
    # Do not strip unit suffixes, multiply percentages, impute, or silently round.
    token = text.strip().replace("−", "-")
    _check(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token),
           f"{loc} expected a finite decimal, got {text!r}")
    v = float(token)
    # str(float) is the shortest round-tripping decimal and preserves lexical
    # values such as 85.1 without accepting values that lose float precision.
    _check(math.isfinite(v) and Decimal(str(v)) == Decimal(token),
           f"{loc} would overflow or lose precision in chart, use original table")
    # Keep whole-number source labels intact for the slide's literal evidence checks.
    return int(v) if re.fullmatch(r"[+-]?[0-9]+", token) else v


def bar_source(grid, name):
    """One source unit and one lossless, signed decimal column. Keep the printed scale."""
    header = _names(grid[0], "source headers")
    _check(name in header[1:], "unknown measure")
    m = re.fullmatch(r"([^()（）\[\]]+?)(?:\(([^()]+)\)|（([^（）]+)）|\[([^\[\]]+)\])", name)
    _check(m and m[1].strip(), "missing or ambiguous unit")
    unit = next(x for x in m.groups()[1:] if x)
    _check(unit.strip() == unit and re.fullmatch(r"[\w%‰％°℃μµΩ·⁻²³⁴/^.−+-]{1,12}",unit)
           and not unit.isdecimal(), "unsupported or ambiguous unit")
    keys = _names([row[0] for row in grid[1:]], "category labels")
    _check(2 <= len(keys) <= 9 and len({s.strip().casefold() for s in keys}) == len(keys),
           "need 2-9 distinct groups")
    _check(all(len(x)<=16 and not x.strip().startswith(("=", "{=", "@", "+", "-")) and
               not re.search(r"[\r\n]|://", x) for x in keys+[name]), "long or unsafe label")
    values = [row[header.index(name)] for row in grid[1:]]
    _check(all(re.fullmatch(r"[-−]?(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,5})?", v) and len(v)<=9
               for v in values), "ambiguous or long numeric cell")
    points = [_number(v, name) for v in values]
    _check(any(points) and all(not (x == 0 and v.startswith(("-", "−"))) for v,x in zip(values,points)), "all-zero series or ambiguous negative zero")
    places = {len(v.partition('.')[2]) for v in values}
    _check(len(places)==1, "mixed printed precision")
    digits = places.pop()
    return unit, "0" + ("." + "0"*digits if digits else "")


def paper_axis(grid, name):
    values=[_number(row[grid[0].index(name)],name) for row in grid[1:]]
    if min(values)>=0:return (0,None)
    required=1.38*max(abs(x) for x in values)
    base=10**math.floor(math.log10(required))
    extent=next(v*base for v in (1,1.5,2,2.5,3,4,5,6,8,10) if v*base>=required)
    return (-extent,extent if max(values)>0 else 0)

def _pdf_records(path, data, link):
    import scholar
    grid, parts = scholar.journal_table(scholar.journal_regions(path), data["pdf_table"])
    _check(data["category"] == grid[0][0] and len(data["columns"]) == 1, "PDF chart needs the first key and a single measure")
    measure = data["columns"][0]
    unit, fmt = bar_source(grid, measure)
    link["source_axis"]=list(paper_axis(grid,measure))
    records = []
    for part in parts:
        anchor = f"{part['loc']}#{part['region']}"
        for i, row in enumerate(part["grid"][1:], 2):
            records.append((len(records)+2, f"{anchor}/r{i}", row))
    link.update(pdf_table=data["pdf_table"], header_line=records[0][1].split("/")[0]+"/r1",
                source_rows=len(records), category=grid[0][0], columns=[measure],
                unit=unit, numeric_format=fmt)
    return grid[0], records


def _read(root, data, link):
    rel = data["file"]
    _check(isinstance(rel, str) and not Path(rel).is_absolute(), "expected relative CSV or TSV path")
    root = Path(root).resolve()
    path = (root / rel).resolve()
    _check(path.is_relative_to(root) and path.is_file(), f"missing input file under root: {rel}")
    ext = path.suffix.lower()
    if "pdf_table" in data:
        _check(ext == ".pdf", "PDF table source required")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        _check(data.get("sha256") == digest, "stale PDF table source")
        link.update(file=rel, sha256=digest)
        return _pdf_records(path, data, link)
    _check(ext in (".csv", ".tsv"), "data must be CSV or TSV, cite the original image if no data")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    link.update(file=rel, sha256=digest)
    _check(data.get("sha256", digest) == digest, "stale data.sha256, source has changed")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""),
                        delimiter="," if ext == ".csv" else "\t", strict=True)
    # Record both physical line spans and logical record numbers for quoted newlines.
    records = []
    start = 1
    for row in reader:
        if row:
            records.append((f"L{start}" + (f"-L{reader.line_num}" if start != reader.line_num else ""), row))
        start = reader.line_num + 1
    _check(len(records) > 1, "no source data rows")
    header_loc, header = records[0]
    _names(header, "source headers")
    cat = data["category"]
    cols = _names(data["columns"], "data.columns")
    unit_col = data.get("unit_column")
    _check(cat not in cols and cat != unit_col, "category must be separate from value or unit columns")
    for name in [cat, *cols] + ([unit_col] if "unit_column" in data else []):
        _check(name in header, f"unknown column {name!r}")
    index = header.index(cat)
    lookup = {}
    for n, (loc, row) in enumerate(records[1:], 2):
        _check(len(row) == len(header), f"{loc} source row width differs from header")
        label = row[index]
        _check(label.strip() and label not in lookup, f"{loc} empty or duplicate category {label!r}")
        lookup[label] = (n, loc, row)
    labels = _names(data.get("rows", list(lookup)), "data.rows")
    missing = [label for label in labels if label not in lookup]
    _check(not missing, f"unknown category labels {missing!r}")
    link.update(header_line=header_loc, source_rows=len(lookup), category=cat, columns=cols)
    return header, [lookup[label] for label in labels]


def _bind(fig, root, link):
    data = fig["data"]
    _check(isinstance(data, dict), "data must be an object")
    extra = set(data) - {"file", "sha256", "category", "columns", "rows", "unit_column"}
    if "pdf_table" in data:
        _check(fig.get("kind") == "bar" and set(data) == {"file", "sha256", "category", "columns", "pdf_table"}
               and data["pdf_table"], "PDF bars require a numbered full table and no row filters")
        extra.discard("pdf_table")
    _check(not extra, f"unsupported data fields {sorted(extra)}")
    edit = link.get("op") == "chart"
    kind = fig.get("kind", "chart" if edit else None)
    allowed = {"line", "bar", "column"} | ({"chart"} if edit else {"table"})
    _check(kind in allowed, "specify a supported native chart or table kind")
    table = kind == "table"
    _check("file" not in fig and not ({"categories", "series"} if table else {"table"}) & fig.keys(),
           "linked data conflict with manual visual fields")
    header, records = _read(root, data, link)
    if "pdf_table" in data:
        _check([fig.get("min"),fig.get("max")] == link["source_axis"] and fig.get("unit") == link["unit"]
               and fig.get("category_title") == data["category"] and fig.get("numeric_format") == link["numeric_format"],
               "changed PDF chart baseline, unit, category or label format")
    cat, cols = data["category"], data["columns"]
    unit_col = data.get("unit_column")
    names = [cat, *cols]
    if unit_col:
        if table and unit_col not in names:
            names.append(unit_col)
        _check(table or unit_col not in cols, "cannot plot the unit column")
    units = set()
    for name in cols:
        match = re.search(r"(?:\(([^()]+)\)|\[([^\[\]]+)\]|（([^（）]+)）)\s*$", name)
        if name != unit_col and match:
            units.add(next(val for val in match.groups() if val).strip())
    if unit_col:
        units.update(row[header.index(unit_col)] for _, _, row in records)
    _check(all(unit.strip() for unit in units), "missing units")
    if not table or "unit" in fig or unit_col:
        _check(len(units) <= 1, f"conflicting source units {sorted(units)}")
    unit = fig.get("unit", next(iter(units)) if len(units) == 1 else "")
    _check(isinstance(unit, str) and (not units or (table and "unit" not in fig) or units == {unit}),
           f"unit {unit!r} differs from source {sorted(units)}")
    if not table and not unit_col and not all(
            name.rstrip().endswith(("(" + unit + ")", "[" + unit + "]", "（" + unit + "）")) for name in cols):
        link["warnings"].append("unit not explicit for every value column, check the paper and axis")
    indexes = [header.index(name) for name in names]
    link.update(kind=kind, unit=unit, rows=[], headers=names,
                source_columns={k: _letters(header.index(k) + 1) for k in names + ([unit_col] if unit_col else [])})
    grid = [names]
    for i, (record, loc, row) in enumerate(records, 2):
        cells = [row[j] for j in indexes]
        for name, text in zip(names, cells):
            _check(text.strip() and not re.fullmatch(r"[-+]?(?:nan|inf(?:inity)?|∞)", text.strip(), re.I),
                   f"{loc} {name!r} blank or nonfinite source value")
        link["rows"].append(dict(line=loc, source_record=record, target_row=i, values=cells))
        grid.append(cells)
    if table:
        fields = dict(table=grid)
    else:
        labels = [r[0] for r in grid[1:]]
        for label in [*cols, *labels]:
            _check(not label.startswith(("=", "{=")) and len(label) <= 32767,
                   "category/series text incompatible with literal workbook cells")
        series = {name: [_number(row[j], f"{row_link['line']} {name!r}")
                         for row, row_link in zip(grid[1:], link["rows"])]
                  for j, name in enumerate(cols, 1)}
        for boundary in ("min", "max"):
            if boundary in fig:
                _check(type(fig[boundary]) in (float, int) and math.isfinite(fig[boundary]),
                       "invalid axis bound")
        lo, hi = fig.get("min", -math.inf), fig.get("max", math.inf)
        _check(lo < hi and all(lo <= v <= hi for vs in series.values() for v in vs),
               "axis bounds would conceal data")
        fields = dict(categories=labels, series=series)
        if unit:
            fields["unit"] = unit
    for key, value in fields.items():
        if key in fig:
            _check(fig[key] == value, "manual or stale " + key + " differs from source")
            if key == "series":
                _check(list(fig[key]) == cols and all(type(v) in (int, float) for vs in fig[key].values()
                                                       for v in vs), "manual series order/type differs")
    fig.update(fields)
    data["sha256"] = link["sha256"]


def _label(link):
    return f"p{link['page']} " + (f"edit {link['edit']}" if "edit" in link else f"visual {link['ordinal']}")


def _report(links):
    return dict(links=links, **{key: [f"{_label(link)}: {msg}" for link in links for msg in link[key]]
                                for key in ("issues", "warnings")})


def check_chart(fig):
    cats,series=fig["categories"],fig["series"]
    _check(isinstance(cats,list) and cats and isinstance(series,dict) and series, "missing categories or series")
    _check(all(str(k).strip() and not str(k).lstrip().startswith(("=", "{=")) for k in [*cats,*series]),
           "use nonempty literal chart labels")
    finite=lambda v:type(v) in (int,float) and math.isfinite(v)
    _check(all(finite(fig[k]) for k in ("min","max") if k in fig),"invalid chart limits")
    lo,hi=fig.get("min",-math.inf),fig.get("max",math.inf)
    _check(lo<hi,"inverted or empty axis range")
    for name,values in series.items():
        _check(isinstance(values,list) and len(values)==len(cats),"category/series length mismatch")
        _check(any(v is not None for v in values),"all values missing in "+name)
        for v in values:
            if v is not None:
                _check(finite(v) and lo<=v<=hi,"invalid or clipped chart value in "+name)

def expand(plan, root):
    """Expand into a copy, pin source digests, and leave rejected entries unchanged."""
    new = deepcopy(plan)
    import typography,json
    case=Path(root)/'case.json'
    typography.prepare(new,json.loads(case.read_text(encoding='utf-8-sig')) if case.exists() else {})
    links = []
    for fig, link in _targets(new):
        link.update(issues=[], warnings=[])
        links.append(link)
        try:
            _bind(fig, root, link)
        except Exception as exc:
            link["issues"].append(f"data binding failed: {type(exc).__name__} {exc}")
    report=_report(links)
    for page,row in enumerate(new.get("slides",[]),1):
        for fig in [row.get("figure") or {},*row.get("extra_figures",[])]:
            if "series" not in fig:continue
            try: check_chart(fig)
            except Exception as exc: report["issues"].append(f"p{page}: {exc}")
            if not fig.get("data"):report["warnings"].append(f"p{page}: verify manually entered chart values against source")
            if fig.get("kind") in ("column","bar") and ((fig.get("min") or 0)>0 or (fig.get("max") or 0)<0):
                report["warnings"].append(f"p{page}: nonzero bar baseline, use zero unless explicitly justified")
    if any(row.get('layout')=='auto' for row in new.get('slides',[])):
        import fit
        fit.assign(new,root,report)
    if new.get('responsive_layout',True):
        import responsive
        new,layout_report=responsive.enhance(new,root)
        report['responsive']=layout_report
        report['issues'].extend(layout_report['issues'])
        report['warnings'].extend(layout_report['warnings'])
    return new, report


def _workbook(blob):
    """Read the single flat worksheet emitted by python-pptx. Never evaluate formulas."""
    with ZipFile(io.BytesIO(blob)) as z:
        sheets = ET.fromstring(z.read("xl/workbook.xml")).findall("./{*}sheets/{*}sheet")
        _check(len(sheets) == 1, "expected one embedded chart worksheet")
        rid = sheets[0].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = [r.get("Target") for r in rels if r.get("Id") == rid and r.get("Type", "").endswith("/worksheet")]
        _check(len(targets) == 1, "missing or ambiguous worksheet relationship")
        path = targets[0]
        sheet = ET.fromstring(z.read(path[1:] if path.startswith("/") else "xl/" + path))
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            strings = ["".join(t.text or "" for t in si.findall(".//{*}t"))
                       for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("{*}si")]
    result = {}
    for cell in sheet.findall("./{*}sheetData/{*}row/{*}c"):
        coord, kind = cell.get("r"), cell.get("t", "n")
        _check(coord not in result, f"duplicate workbook cell {coord}")
        _check(cell.find("{*}f") is None, f"unexpected formula at {coord}")
        value = cell.findtext("{*}v")
        if kind == "s":
            _check(0 <= int(value) < len(strings), f"invalid shared string at {coord}")
            value = strings[int(value)]
        elif kind == "inlineStr":
            value = "".join(t.text or "" for t in cell.findall(".//{*}t"))
        elif kind not in ("n", "str"):
            raise ValueError(f"unsupported cell type at {coord}")
        if value is not None:
            result[coord] = (value, kind == "n")
    return sheets[0].get("name"), result


def _compare(link, layer, col, row, actual, numeric=False):
    """A1 coordinates refer to the destination table or embedded worksheet."""
    name = link["headers"][col-1]
    rec = link["rows"][row-2] if row > 1 else None
    expected = rec["values"][col-1] if rec else name
    value, number = actual
    match = value == expected and not numeric and not number
    if numeric and number and value is not None:
        try:
            wanted = Decimal(expected.strip().replace("−", "-"))
            actual = Decimal(str(value))
            match = actual.is_finite() and actual == wanted
            # XlsxWriter emits .16G. Do not apply this exception to the chart cache.
            if not match and layer == "workbook" and actual.is_finite() and wanted.is_finite():
                match = actual == Decimal(format(float(wanted), ".16G"))
        except InvalidOperation:
            match = False
    if not match:
        cell = f"{_letters(col)}{row}"
        line = rec["line"] if rec else link["header_line"]
        link["outliers"].append(dict(layer=layer, cell=cell, line=line, column=name,
                                     expected=expected, actual=value, numeric=number))
        link["issues"].append(f"{layer} {cell} differs from source {line} {name!r}")


def _chart(chart, fig, link):
    from pptx.enum.chart import XL_CHART_TYPE as CT
    if link["kind"] != "chart":
        kinds = {"line": (CT.LINE, CT.LINE_MARKERS), "bar": (CT.BAR_CLUSTERED,), "column": (CT.COLUMN_CLUSTERED,)}
        if chart.chart_type not in kinds[link["kind"]]:
            link["issues"].append("saved chart type changed")
    axis = chart.value_axis
    if "pdf_table" in link:
        _check(math.isclose(axis.minimum_scale,link["source_axis"][0],abs_tol=1e-10) and (link["source_axis"][1] is None or math.isclose(axis.maximum_scale,link["source_axis"][1],abs_tol=1e-10)) and chart.category_axis.has_title and
               chart.category_axis.axis_title.text_frame.text == link["category"], "PDF chart axis changed")
        plot = chart.plots[0]
        _check(plot.has_data_labels and plot.data_labels.show_value and
               plot.data_labels.number_format == link["numeric_format"], "missing or changed PDF data labels")
    if link["unit"] and (not axis.has_title or axis.axis_title.text_frame.text != link["unit"]):
        link["issues"].append("missing or conflicting saved value-axis unit")
    for vs in fig["series"].values():
        if ((axis.minimum_scale is not None and min(vs) < axis.minimum_scale) or
                (axis.maximum_scale is not None and max(vs) > axis.maximum_scale)):
            link["issues"].append("saved axis hides source values")
            break
    last = len(link["rows"]) + 1
    sheet = None
    try:
        part = chart.part.chart_workbook.xlsx_part
        link.update(workbook=str(part.partname), workbook_sha256=hashlib.sha256(part.blob).hexdigest())
        sheet, cells = _workbook(part.blob)
        link["worksheet"] = sheet
        for col in range(1, len(link["headers"]) + 1):
            for row in range(2 if col == 1 else 1, last + 1):
                key = f"{_letters(col)}{row}"
                _compare(link, "workbook", col, row, cells.pop(key, (None, False)), col > 1 and row > 1)
        if cells:
            link["issues"].append(f"unexpected populated workbook cells {sorted(cells)[:10]}")
    except Exception as exc:
        link["issues"].append(f"embedded workbook inspection failed: {type(exc).__name__} {exc}")
    series = ET.fromstring(chart.part.blob).findall("./{*}chart/{*}plotArea/*/{*}ser")
    _check(len(series) == len(link["columns"]), "chart cache series count differs")
    for j, ser in enumerate(series, 2):
        for tag, col, first, end in (("tx", j, 1, 1), ("cat", 1, 2, last), ("val", j, 2, last)):
            prefix = "num" if tag == "val" else "str"
            ref = ser.find(f"{{*}}{tag}/{{*}}{prefix}Ref")
            _check(ref is not None, f"missing {tag} reference for series {j-1}")
            formula = ref.findtext("{*}f", "").replace("$", "")
            column = _letters(col)
            coord = f"{column}{first}" + ("" if tag == "tx" else f":{column}{end}")
            if sheet and formula not in (f"{sheet}!{coord}", f"'{sheet}'!{coord}"):
                link["issues"].append(f"chart formula {formula!r} does not reference {sheet}!{coord}")
            cache = ref.find(f"{{*}}{prefix}Cache")
            _check(cache is not None, f"missing cache for {coord}")
            points = cache.findall("{*}pt")
            count = end - first + 1
            _check(cache.find("{*}ptCount").get("val") == str(count) and len(points) == count and
                   {int(p.get("idx")) for p in points} == set(range(count)),
                   f"ambiguous or incomplete cache indices for {coord}")
            for point in points:
                row = first + int(point.get("idx"))
                numeric = tag == "val"
                _compare(link, f"cache series {j-1}", col, row, (point.findtext("{*}v"), numeric), numeric)


def _object(slides, plan, fig, link, changes):
    n = link["page"]
    _check(type(n) is int and 1 <= n <= len(slides), "missing target slide")
    slide = slides[n-1]
    sid = None
    if link.get("op") == "chart":
        sid = fig["shape"]
        _check(type(sid) is int and sid > 0, "invalid chart shape id")
    elif link.get("op") == "add_figure":
        if changes and changes.get("edits"):
            sid = changes["edits"][link["edit"]-1]["shape"]
        else:
            # Added figures are appended in edit order. Count unlinked additions too.
            pending = plan["edits"][link["edit"]-1:]
            pos = -sum(op.get("op") == "add_figure" and op.get("page") == n for op in pending)
    else:
        pos = link["ordinal"] - 1
        if changes and changes.get("pages"):
            saved = changes["pages"][n-1].get("figures", [])
            if saved:
                sid = saved[pos]["shape"]
    if sid is not None:
        def walk(shapes):
            for obj in shapes:
                yield obj
                if hasattr(obj, "shapes"):
                    yield from walk(obj.shapes)
        matches = [o for o in walk(slide.shapes) if o.shape_id == sid]
        _check(len(matches) == 1, f"missing or ambiguous shape {sid}")
        return matches[0]
    return [o for o in slide.shapes if o.has_table or o.has_chart or o._element.tag.endswith("}pic")][pos]


def verify(deck, expanded, root, changes=None):
    """Re-read authoritative source bytes and the saved PPTX, never relying on the build report."""
    plan, report = expand(expanded, root)
    links = report["links"]
    if not any(not link["issues"] for link in links):
        return report
    try:
        from pptx import Presentation
        slides = Presentation(str(deck)).slides
    except Exception as exc:
        report["issues"].append(f"cannot open deck for data inspection: {type(exc).__name__} {exc}")
        return report
    for (fig, _), link in zip(_targets(plan), links):
        if link["issues"]:
            continue
        link["outliers"] = []
        try:
            obj = _object(slides, plan, fig, link, changes)
            link["shape"] = obj.shape_id
            if link["kind"] == "table":
                _check(obj.has_table, "native table absent")
                tbl = obj.table
                _check(len(tbl.rows) == 1 + len(link["rows"]) and len(tbl.columns) == len(link["headers"]),
                       "saved table dimensions differ")
                for i, row in enumerate(tbl.rows, 1):
                    for j, cell in enumerate(row.cells, 1):
                        _compare(link, "table", j, i, (cell.text, False))
            else:
                _check(obj.has_chart, "native chart absent")
                _chart(obj.chart, fig, link)
        except Exception as exc:
            link["issues"].append(f"native data inspection failed: {type(exc).__name__} {exc}")
        link["verified"] = not link["issues"]
    return _report(links)
