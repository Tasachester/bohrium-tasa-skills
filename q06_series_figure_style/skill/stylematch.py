"""Read explicit, approved SVG style roles into a *new* stage-diagram layout."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from xml.etree import ElementTree as ET


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    obj = dict(items)
    require(len(items) == len(obj), "duplicate JSON key")
    return obj


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fields(obj, name):
    items = obj.get(name, [])
    require(isinstance(items, list) and all(isinstance(k, str) and k for k in items),
            name + " must be a string list")
    return set(items)


def color(value):
    if re.fullmatch("#[0-9A-Fa-f]{3}", value):
        return "#" + "".join(c * 2 for c in value[1:].upper())
    if re.fullmatch("#[0-9A-Fa-f]{6}", value):
        return value.upper()
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", value, re.I)
    if m and all(int(n) <= 255 for n in m.groups()):
        return "#" + "".join(f"{int(n):02X}" for n in m.groups())
    raise ValueError("need explicit opaque #RGB, #RRGGBB or rgb(r,g,b), got " + value)


def pixels(value):
    require(re.fullmatch(r"(\d+(?:\.\d*)?|\.\d+)(px)?", value), "need pixel units: " + value)
    n = float(value.removesuffix("px"))
    require(math.isfinite(n) and n > 0, "invalid size")
    return n


def tag(el):
    return el.tag.rsplit("}", 1)[-1]


class Reference:
    def __init__(self, raw):
        text = raw.decode("utf-8-sig")
        require(not re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", text, re.I),
                "external declarations or stylesheet unsupported")
        self.root = ET.fromstring(text)
        require(tag(self.root) == "svg", "expected SVG")
        self.parent = {c: p for p in self.root.iter() for c in p}
        self.by_id = {}
        for el in self.root.iter():
            require(tag(el) not in ("style", "script", "set", "link", "discard")
                    and not tag(el).startswith("animate")
                    and not any(k.lower().startswith("on") for k in el.attrib),
                    "use static inline styles only")
            key = el.get("id")
            if key:
                require(key not in self.by_id, "ambiguous SVG id " + key)
                self.by_id[key] = el

    def cascade(self, key, prop):
        require(key in self.by_id, "missing SVG id " + key)
        chain = []
        el = self.by_id[key]
        while el is not None:
            chain.append(el)
            el = self.parent.get(el)
        result = {}
        for el in reversed(chain):
            require(el is self.root or tag(el) in
                    ("g", "text", "tspan", "path", "line", "rect", "circle",
                     "ellipse", "polygon", "polyline"), "sample visible, direct SVG elements only")
            attrs = dict(el.attrib)
            for entry in attrs.get("style", "").split(";"):
                if not entry.strip():
                    continue
                k, sep, v = entry.partition(":")
                require(sep and k.strip() and v.strip() and "!" not in v and "/*" not in entry,
                        "unsupported inline CSS at " + key)
                attrs[k.strip().lower()] = v.strip()
            require(not set(attrs).intersection({"filter", "mask", "mix-blend-mode", "font", "all"}),
                    "complex styling at " + key)
            require(attrs.get("display", "inline") != "none" and
                    attrs.get("visibility", "visible") not in ("hidden", "collapse"),
                    "invisible sample " + key)
            require(float(attrs.get("opacity", 1)) == 1, "transparent group at " + key)
            if prop in ("font-size", "stroke-width"):
                require("transform" not in attrs and "scale" not in attrs and "vector-effect" not in attrs,
                        "check transformed size manually at " + key)
            for k, v in attrs.items():
                if v.strip() != "inherit":
                    result[k] = v.strip()
        require(prop in result, key + " missing explicit " + prop)
        channel = prop.split("-")[0]
        if channel in ("stroke", "fill"):
            require(float(result.get(channel + "-opacity", 1)) == 1 and result.get(channel) != "none",
                    "transparent or missing paint at " + key)
        return result[prop]

    def sample(self, role, selector):
        require(isinstance(selector, str), "expected SVG id for " + role)
        key, _, mode = selector.partition("@")
        if role.startswith("colors."):
            require(mode in ("", "stroke", "fill"), "bad color selector " + selector)
            prop = mode or "fill"
        else:
            require(not mode or (role == "stroke" and mode == "shaft"), "bad selector " + selector)
            prop = {"font": "font-family", "px": "font-size", "weight": "font-weight",
                    "stroke": "stroke-width"}[role]
        raw = self.cascade(key, prop)
        if role.startswith("colors."):
            val = color(raw)
        elif role in ("stroke", "px"):
            n = pixels(raw)
            if mode == "shaft":
                n = round(n / 1.45, 10)
            require(n > 0, "invalid shaft width")
            val = int(n) if n.is_integer() else n
        elif role == "weight":
            require(re.fullmatch(r"normal|bold|[1-9]00", raw), "use absolute weight")
            val = raw
        else:
            val = raw[1:-1] if raw[:1] in ("'", '"') and raw[0] == raw[-1] else raw
            require(re.fullmatch(r"[\w -]+", val) and val.strip() and
                    val.lower() not in ("inherit", "unset", "revert", "initial"), "use one font family")
        return dict(selector=selector, property=prop, raw=raw, value=val)


def transfer(plan_path, spec_path, out):
    require(plan_path.parent.resolve() == out.parent.resolve(), "keep layout beside the original")
    plan_raw, spec_raw = plan_path.read_bytes(), spec_path.read_bytes()
    plan, spec = [json.loads(b.decode("utf-8-sig"), object_pairs_hook=unique)
                  for b in (plan_raw, spec_raw)]
    require(not plan.get("lock") and not plan.get("update"), "locked series: reuse original style")
    require(set(spec) <= {"file", "roles", "locked", "protected_colors", "sha256"},
            "unknown reference property")
    rel = Path(spec["file"])
    root = spec_path.resolve().parent
    path = (root / rel).resolve()
    require(not rel.is_absolute() and path.is_relative_to(root) and path.is_file(), "invalid SVG path")
    raw = path.read_bytes()
    require(spec.get("sha256", sha(raw)) == sha(raw), "reference digest changed")
    svg = Reference(raw)
    style = plan["style"]
    locked = set()
    for obj in (spec, plan, style):
        locked |= fields(obj, "locked")
        locked |= {"colors." + k.removeprefix("colors.") for k in fields(obj, "protected_colors")}
    roles = spec["roles"]
    require(isinstance(roles, dict) and roles, "empty roles")
    samples = {}
    for role, selectors in roles.items():
        require(role not in locked and "style." + role not in locked and "style" not in locked,
                "locked or protected role " + role)
        target, key = style, role
        if role.startswith("colors."):
            target, key = style["colors"], role[7:]
            require(key in target, "unknown palette key " + key)
            require(not locked.intersection({"colors", "style.colors", key}),
                    "locked or protected color " + key)
        else:
            require(role in ("font", "px", "weight", "stroke"), "unknown style role " + role)
        if not isinstance(selectors, list):
            selectors = [selectors]
        values = [svg.sample(role, s) for s in selectors]
        require(values and len({v["value"] for v in values}) == 1,
                "conflicting or empty reference samples for " + role)
        value = values[0]["value"]
        samples[role] = dict(before=target.get(key), after=value, evidence=values)
        target[key] = value
    data = (json.dumps(plan, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    with out.open("xb") as stream:
        stream.write(data)
    return dict(input_sha256=sha(plan_raw), spec_sha256=sha(spec_raw), reference_sha256=sha(raw),
                output_sha256=sha(data), roles=samples)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan", type=Path)
    cli.add_argument("reference", type=Path)
    cli.add_argument("--out", required=True, type=Path)
    a = cli.parse_args()
    try:
        print(json.dumps(transfer(a.plan, a.reference, a.out), ensure_ascii=True))
    except (OSError, KeyError, TypeError, ValueError, ET.ParseError, AttributeError) as exc:
        cli.error(str(exc))
