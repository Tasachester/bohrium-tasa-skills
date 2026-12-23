"""Strict offline validation for result contracts and delivered artifacts.

Supports the JSON-Schema subset most often used by slide tasks (properties,
required, enum/const, numeric/string/array limits, oneOf/anyOf/allOf/not,
if/then/else, local $ref, patternProperties and additionalProperties). It also
checks required files, real formats, UTF-8 text, symlinks and accidental secrets.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import zipfile
from pathlib import Path
from urllib.parse import urlparse


TEXT_EXT = {".txt", ".md", ".rst", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
            ".py", ".ps1", ".sh", ".xml", ".html", ".svg", ".tex", ".bib", ".log"}
ZIP_EXT = {".pptx", ".potx", ".docx", ".xlsx", ".pptm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
FILE_GROUPS = ("required_files", "required_artifacts", "deliverables", "output_files")
SCHEMA_WRAPPERS = ("result_schema", "result_json_schema", "result_json", "result.json", "schema")
SCHEMA_KEYS = {"$schema", "$ref", "$defs", "definitions", "type", "properties", "required",
               "oneOf", "anyOf", "allOf", "not", "if", "then", "else", "enum", "const",
               "items", "prefixItems", "additionalProperties", "patternProperties"}
TYPES = {
    "null": lambda v: v is None,
    "boolean": lambda v: type(v) is bool,
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "number": lambda v: type(v) in (int, float) and math.isfinite(v),
    "integer": lambda v: type(v) is int,
}
SECRET_PATTERNS = (
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("bearer-token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{20,}={0,2}")),
    ("credential-assignment", re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|secret[_-]?key|password)\b\s*[:=]\s*['\"][A-Za-z0-9._~+/-]{16,}['\"]")),
)


def _load(path, reject_constant=False):
    def bad(value):
        raise ValueError("nonfinite JSON value: " + value)
    text = Path(path).read_text(encoding="utf-8-sig")
    return json.loads(text, parse_constant=bad if reject_constant else None)


def _pointer(document, ref):
    if not isinstance(ref, str) or not ref.startswith("#"):
        raise ValueError("only local JSON pointers are supported: " + repr(ref))
    node = document
    for raw in ref[2:].split("/") if ref != "#" else []:
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and key in node:
            node = node[key]
        elif isinstance(node, list) and key.isdigit() and int(key) < len(node):
            node = node[int(key)]
        else:
            raise ValueError("unresolved $ref " + ref)
    return node


def _schema_roots(contract):
    """Return (schema, root_document, wrapper_name) pairs that are true schemas."""
    found = []
    if isinstance(contract, dict) and any(k in contract for k in SCHEMA_KEYS):
        found.append((contract, contract, "output_contract"))
    if isinstance(contract, dict):
        for name in SCHEMA_WRAPPERS:
            schema = contract.get(name)
            if isinstance(schema, dict) and any(k in schema for k in SCHEMA_KEYS):
                found.append((schema, schema, name))
    unique = []
    seen = set()
    for schema, root, name in found:
        if id(schema) not in seen:
            seen.add(id(schema))
            unique.append((schema, root, name))
    return unique


def _err(errors, path, message):
    errors.append(f"{path}: {message}")


def _validate(value, schema, path, errors, manual, root, stack=()):
    if schema is True:
        return
    if schema is False:
        _err(errors, path, "value is forbidden by false schema")
        return
    if not isinstance(schema, dict):
        _err(errors, path, "schema must be an object or boolean")
        return
    if "$ref" in schema:
        ref = schema["$ref"]
        if ref in stack:
            _err(errors, path, "cyclic $ref cannot be evaluated without a finite guard: " + ref)
            return
        try:
            target = _pointer(root, ref)
        except Exception as exc:
            _err(errors, path, str(exc))
            return
        _validate(value, target, path, errors, manual, root, stack + (ref,))
        siblings = {k: v for k, v in schema.items() if k != "$ref"}
        if siblings:
            _validate(value, siblings, path, errors, manual, root, stack)
        return

    if "allOf" in schema:
        for sub in schema["allOf"]:
            _validate(value, sub, path, errors, manual, root, stack)
    if "anyOf" in schema:
        passed = False
        for sub in schema["anyOf"]:
            trial = []
            _validate(value, sub, path, trial, set(), root, stack)
            passed = passed or not trial
        if not passed:
            _err(errors, path, "does not match any anyOf alternative")
    if "oneOf" in schema:
        passed = 0
        for sub in schema["oneOf"]:
            trial = []
            _validate(value, sub, path, trial, set(), root, stack)
            passed += not trial
        if passed != 1:
            _err(errors, path, f"must match exactly one oneOf alternative (matched {passed})")
    if "not" in schema:
        trial = []
        _validate(value, schema["not"], path, trial, set(), root, stack)
        if not trial:
            _err(errors, path, "matches a forbidden 'not' schema")
    if "if" in schema:
        trial = []
        _validate(value, schema["if"], path, trial, set(), root, stack)
        branch = schema.get("then") if not trial else schema.get("else")
        if branch is not None:
            _validate(value, branch, path, errors, manual, root, stack)

    if "const" in schema and value != schema["const"]:
        _err(errors, path, f"expected constant {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        _err(errors, path, f"value {value!r} is outside enum")

    declared = schema.get("type")
    if declared is not None:
        choices = [declared] if isinstance(declared, str) else declared
        if not isinstance(choices, list) or not choices or any(t not in TYPES for t in choices):
            _err(errors, path, "invalid schema type declaration")
        elif not any(TYPES[t](value) for t in choices):
            _err(errors, path, "expected type " + "/".join(choices) + ", got " + type(value).__name__)
            return

    if type(value) in (int, float) and not isinstance(value, bool):
        if not math.isfinite(value):
            _err(errors, path, "number must be finite")
        if "minimum" in schema and value < schema["minimum"]:
            _err(errors, path, f"{value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            _err(errors, path, f"{value} > maximum {schema['maximum']}")
        if isinstance(schema.get("exclusiveMinimum"), (int, float)) and value <= schema["exclusiveMinimum"]:
            _err(errors, path, f"{value} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if isinstance(schema.get("exclusiveMaximum"), (int, float)) and value >= schema["exclusiveMaximum"]:
            _err(errors, path, f"{value} >= exclusiveMaximum {schema['exclusiveMaximum']}")
        if schema.get("exclusiveMinimum") is True and "minimum" in schema and value <= schema["minimum"]:
            _err(errors, path, f"{value} must be > {schema['minimum']}")
        if schema.get("exclusiveMaximum") is True and "maximum" in schema and value >= schema["maximum"]:
            _err(errors, path, f"{value} must be < {schema['maximum']}")
        if "multipleOf" in schema:
            step = schema["multipleOf"]
            if not isinstance(step, (int, float)) or step <= 0:
                _err(errors, path, "schema multipleOf must be positive")
            else:
                quotient = value / step
                if not math.isclose(quotient, round(quotient), rel_tol=1e-9, abs_tol=1e-9):
                    _err(errors, path, f"{value} is not a multiple of {step}")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            _err(errors, path, f"string shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            _err(errors, path, f"string longer than {schema['maxLength']}")
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], value) is None:
                    _err(errors, path, f"does not match pattern {schema['pattern']!r}")
            except re.error as exc:
                _err(errors, path, "invalid schema pattern: " + str(exc))
        fmt = schema.get("format")
        if fmt == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            _err(errors, path, "invalid email format")
        elif fmt in ("uri", "url"):
            parsed = urlparse(value)
            if not (parsed.scheme and (parsed.netloc or fmt == "uri")):
                _err(errors, path, f"invalid {fmt}")
        elif fmt in ("date", "date-time", "time"):
            from datetime import date, datetime, time
            try:
                if fmt == "date":
                    date.fromisoformat(value.replace("Z", "+00:00"))
                elif fmt == "time":
                    time.fromisoformat(value.replace("Z", "+00:00"))
                else:
                    datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                _err(errors, path, f"invalid {fmt}")
        elif fmt:
            manual.add(path + " format " + fmt)

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            _err(errors, path, f"array has {len(value)} items, minimum {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            _err(errors, path, f"array has {len(value)} items, maximum {schema['maxItems']}")
        if schema.get("uniqueItems"):
            keys = [json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False) for v in value]
            if len(keys) != len(set(keys)):
                _err(errors, path, "array items are not unique")
        items = schema.get("items")
        if isinstance(items, list):
            for i, sub in enumerate(items):
                if i < len(value):
                    _validate(value[i], sub, f"{path}[{i}]", errors, manual, root, stack)
            if schema.get("additionalItems") is False and len(value) > len(items):
                _err(errors, path, "additional array items are forbidden")
        elif items is not None:
            for i, item in enumerate(value):
                _validate(item, items, f"{path}[{i}]", errors, manual, root, stack)
        for i, sub in enumerate(schema.get("prefixItems", [])):
            if i < len(value):
                _validate(value[i], sub, f"{path}[{i}]", errors, manual, root, stack)
        if "contains" in schema:
            matched = False
            for i, item in enumerate(value):
                trial = []
                _validate(item, schema["contains"], f"{path}[{i}]", trial, set(), root, stack)
                if not trial:
                    matched = True
                    break
            if not matched:
                _err(errors, path, "array has no item matching contains")

    if isinstance(value, dict):
        props = schema.get("properties", {})
        patterns = schema.get("patternProperties", {})
        for key in schema.get("required", []):
            if key not in value:
                _err(errors, path, f"missing required property {key!r}")
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            _err(errors, path, f"object has {len(value)} properties, minimum {schema['minProperties']}")
        if "maxProperties" in schema and len(value) > schema["maxProperties"]:
            _err(errors, path, f"object has {len(value)} properties, maximum {schema['maxProperties']}")
        matched = set()
        for key, sub in props.items():
            if key in value:
                matched.add(key)
                _validate(value[key], sub, f"{path}.{key}", errors, manual, root, stack)
        for pattern, sub in patterns.items():
            try:
                rx = re.compile(pattern)
            except re.error as exc:
                _err(errors, path, "invalid patternProperties regex: " + str(exc))
                continue
            for key, item in value.items():
                if rx.search(str(key)):
                    matched.add(key)
                    _validate(item, sub, f"{path}.{key}", errors, manual, root, stack)
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key not in matched:
                if additional is False:
                    _err(errors, path, f"unrecognized property {key!r}")
                elif isinstance(additional, dict):
                    _validate(item, additional, f"{path}.{key}", errors, manual, root, stack)
        for key, needed_list in schema.get("dependentRequired", {}).items():
            if key in value:
                for needed in needed_list:
                    if needed not in value:
                        _err(errors, path, f"{key!r} requires {needed!r}")

    evaluated = {
        "$schema", "$id", "$anchor", "$comment", "title", "description", "default", "examples",
        "$ref", "$defs", "definitions", "type", "const", "enum", "allOf", "anyOf", "oneOf",
        "not", "if", "then", "else", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
        "multipleOf", "minLength", "maxLength", "pattern", "format", "minItems", "maxItems",
        "uniqueItems", "items", "prefixItems", "additionalItems", "contains", "properties",
        "patternProperties", "additionalProperties", "required", "minProperties", "maxProperties",
        "dependentRequired", "propertyNames", *FILE_GROUPS, *SCHEMA_WRAPPERS,
    }
    for key in schema:
        if key not in evaluated:
            manual.add(f"{path}: un-evaluated schema keyword {key}")


def required_paths(contract):
    out = []
    if not isinstance(contract, dict):
        return out
    for group in FILE_GROUPS:
        rows = contract.get(group)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, str):
                name = row
            elif isinstance(row, dict):
                if row.get("required") is False:
                    continue
                name = row.get("path") or row.get("filename") or row.get("file")
            else:
                continue
            if isinstance(name, str) and name:
                out.append(name)
    return list(dict.fromkeys(out))


def _inside(base, path):
    base, path = base.resolve(), path.resolve()
    return path == base or base in path.parents


def _artifact_checks(out, contract, errors):
    out = Path(out).resolve()
    checked = []
    for rel in required_paths(contract):
        safe = rel.removeprefix("./").removeprefix("/app/output/")
        if not safe or Path(safe).is_absolute() or ".." in Path(safe).parts or safe.startswith(("/", "\\")):
            errors.append(f"artifact {rel!r}: use a relative path inside the output directory")
            continue
        path = out / safe
        if path.is_symlink():
            errors.append(f"artifact {safe}: symlink is not accepted")
            continue
        if not _inside(out, path):
            errors.append(f"artifact {safe}: escapes output directory")
            continue
        if not path.is_file():
            errors.append(f"artifact {safe}: missing required file")
            continue
        size = path.stat().st_size
        if size == 0:
            errors.append(f"artifact {safe}: empty file")
            continue
        ext = path.suffix.lower()
        try:
            if ext in ZIP_EXT:
                with zipfile.ZipFile(path) as archive:
                    bad = archive.testzip()
                    names = set(archive.namelist())
                if bad:
                    raise ValueError("corrupt archive member " + bad)
                expected = {"pptx": "ppt/presentation.xml", "pptm": "ppt/presentation.xml",
                            "potx": "ppt/presentation.xml", "docx": "word/document.xml",
                            "xlsx": "xl/workbook.xml"}.get(ext[1:])
                if expected not in names:
                    raise ValueError("missing " + expected)
                if any(n.startswith("/") or ".." in Path(n).parts for n in names):
                    raise ValueError("unsafe archive member path")
            elif ext == ".pdf":
                raw = path.read_bytes()
                if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-2048:]:
                    raise ValueError("invalid PDF header or missing EOF marker")
            elif ext in IMAGE_EXT:
                from PIL import Image
                with Image.open(path) as im:
                    im.verify()
            elif ext == ".json":
                _load(path, reject_constant=True)
            elif ext == ".jsonl":
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("nonfinite " + x)))
            elif ext in TEXT_EXT:
                path.read_text(encoding="utf-8")
        except Exception as exc:
            errors.append(f"artifact {safe}: {type(exc).__name__}: {exc}")
            continue
        checked.append(dict(path=safe, bytes=size, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    return checked


def _secret_scan(out, errors):
    """Report file and line only; never echo the suspected secret."""
    out = Path(out).resolve()
    hits = []
    for path in sorted(out.rglob("*")):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in TEXT_EXT:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    rel = path.relative_to(out).as_posix()
                    hits.append(dict(path=rel, line=lineno, type=label))
                    errors.append(f"possible secret in {rel}:{lineno} ({label}); remove credential before delivery")
                    break
    return hits


def manifest(out):
    out = Path(out).resolve()
    rows = []
    for path in sorted(out.rglob("*")):
        if path.is_symlink() or not path.is_file() or path.name == "contract-report.json":
            continue
        raw = path.read_bytes()
        rows.append(dict(path=path.relative_to(out).as_posix(), bytes=len(raw),
                         sha256=hashlib.sha256(raw).hexdigest()))
    return rows


def audit(root, out, document=None, case=None):
    root, out = Path(root).resolve(), Path(out).resolve()
    errors, warnings, manual = [], [], set()
    if case is None:
        case = _load(root / "case.json") if (root / "case.json").is_file() else {}
    if document is None:
        path = out / "result.json"
        if not path.is_file():
            errors.append("result.json is missing")
            document = {}
        else:
            try:
                document = _load(path, reject_constant=True)
            except Exception as exc:
                errors.append(f"result.json unreadable: {type(exc).__name__}: {exc}")
                document = {}
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    roots = _schema_roots(contract)
    if roots:
        for schema, base, name in roots:
            _validate(document, schema, "$", errors, manual, base)
    else:
        warnings.append("output_contract uses descriptive field prose; strict JSON-Schema validation was not applicable")
    files = _artifact_checks(out, contract, errors)
    secrets = []
    if not isinstance(document, dict):
        errors.append("result document must be a JSON object")
    else:
        secrets = _secret_scan(out, errors)
        blob = json.dumps(document, ensure_ascii=False, allow_nan=False)
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(blob):
                hit = f"possible secret in result document ({label}); remove credential before delivery"
                if hit not in errors:
                    errors.append(hit)
    return dict(
        schema="delivery-contract-audit/v1",
        status="blocked" if errors else "passed",
        errors=list(dict.fromkeys(errors)),
        warnings=list(dict.fromkeys(warnings)),
        manual=sorted(manual),
        schemas=[name for _, _, name in roots],
        checked_artifacts=files,
        secret_hits=secrets,
        manifest=manifest(out),
        limits="Local schema/file diagnostics do not certify scientific correctness or official scoring.",
    )


def write_report(out, report):
    path = Path(out) / "contract-report.json"
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/input"))
    parser.add_argument("--out", type=Path, default=Path("/app/output"))
    parser.add_argument("--json", action="store_true", help="print the complete report")
    args = parser.parse_args(argv)
    report = audit(args.root, args.out)
    write_report(args.out, report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(dict(status=report["status"], errors=report["errors"],
                              warnings=report["warnings"], manual=report["manual"]), ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
