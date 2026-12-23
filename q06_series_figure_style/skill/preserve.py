"""Compose reviewed PNG edits and audit the result against both immutable inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops
from PIL.PngImagePlugin import PngInfo


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def load_png(root, name, size=None, mask=False):
    path = (root / name).resolve()
    require(path.is_relative_to(root) and path.is_file(), f"invalid local file: {name}")
    with path.open("rb") as src:
        header = src.read(25)
        require(header[:8] == b"\x89PNG\r\n\x1a\n" and len(header) == 25
                and header[24] <= 8, "expected PNG with at most 8 bits per channel")
        src.seek(0)
        checksum = hashlib.sha256()
        for chunk in iter(lambda: src.read(1048576), b""):
            checksum.update(chunk)
        src.seek(0)
        with Image.open(src) as image:
            require(image.format == "PNG" and image.n_frames == 1, "single-frame PNG required")
            require(image.width * image.height <= 40000000, "image exceeds 40 MP")
            require(size is None or image.size == size, f"canvas mismatch: {name}")
            require(image.getexif().get(274, 1) == 1, "resolve EXIF orientation first")
            if mask:
                require(image.mode == "L" and header[24] == 8 and "transparency" not in image.info,
                        "mask must be 8-bit L without transparency")
                require(sum(image.histogram()[1:255]) == 0, "binary mask must use 0/255")
                return image.copy(), checksum.hexdigest()
            return image.convert("RGBA"), checksum.hexdigest()


def box(coords, size):
    require(isinstance(coords, list) and len(coords) == 4 and
            all(type(v) is int for v in coords), "integer box required")
    x, y, u, v = coords
    require(0 <= x < u <= size[0] and 0 <= y < v <= size[1], "invalid box bounds")
    return tuple(coords)


def delta(a, b):
    """Count a change on ANY channel, including RGB when both alphas are zero."""
    changes = Image.new("L", a.size, 0)
    for chan in "RGBA":
        diff = ImageChops.difference(a.getchannel(chan), b.getchannel(chan))
        changes = ImageChops.lighter(changes, diff)
    return changes.point([0] + [255] * 255)


def save_png(image, src, path):
    # Keep known display metadata, without copying tRNS or EXIF into the RGBA output.
    info = PngInfo()
    if "gamma" in src.info:
        info.add(b"gAMA", round(src.info["gamma"] * 100000).to_bytes(4, "big"))
    if "srgb" in src.info:
        info.add(b"sRGB", bytes([src.info["srgb"]]))
    if "chromaticity" in src.info:
        info.add(b"cHRM", b"".join(round(v * 100000).to_bytes(4, "big")
                                   for v in src.info["chromaticity"]))
    options = {k: src.info[k] for k in ("icc_profile", "dpi") if k in src.info}
    image.info.clear()
    with path.open("xb") as dest:
        image.save(dest, format="PNG", pnginfo=info, **options)


def compose(f, root, output, path, writing):
    name, model = f["id"], f["model"]
    require(all(isinstance(model.get(k), str) and model[k].strip() for k in ("tool", "review")),
            "record the tool and actual review")
    source, sh = load_png(root, f["source"])
    require(f.get("canvas", list(source.size)) == list(source.size), "plan canvas mismatch")
    require(f.get("source_sha256", sh) == sh, "source digest changed")
    raw, mh = load_png(root, model["file"], source.size)
    require(model.get("sha256", mh) == mh, "model digest changed")
    for key in ("icc_profile", "gamma", "chromaticity", "srgb"):
        require(key not in source.info or key not in raw.info or source.info[key] == raw.info[key],
                "conflicting color metadata: " + key)
    allowed = Image.new("L", source.size, 255 if "edit_boxes" not in f else 0)
    if "edit_boxes" in f:
        require(isinstance(f["edit_boxes"], list) and f["edit_boxes"], "empty edit_boxes")
        for rect in f["edit_boxes"]:
            allowed.paste(255, box(rect, source.size))
    mask_hash = None
    if "edit_mask" in f:
        mask, mask_hash = load_png(root, f["edit_mask"], source.size, mask=True)
        allowed = ImageChops.darker(allowed, mask)
    locks = []
    require(isinstance(f.get("protected_regions", []), list), "expected protected_regions array")
    for lock in f.get("protected_regions", []):
        region = box(lock["box"], source.size)
        if lock["source"] == f["source"]:
            checksum = sh
        else:
            ref, checksum = load_png(root, lock["source"], source.size)
            require(ref.crop(region).tobytes() == source.crop(region).tobytes(),
                    "protected reference conflicts with source")
        locks.append(checksum)
        allowed.paste(0, region)
    count = allowed.histogram()[255]
    require(count, "no authorized pixels")
    if writing:
        merged = Image.composite(raw, source, allowed)
        save_png(merged, source, path)
        del merged
    actual, ah = load_png(root, path, source.size)
    changed = delta(source, actual)
    missed = ImageChops.darker(delta(raw, actual), allowed).histogram()[255]
    outside = ImageChops.subtract(changed, allowed).histogram()[255]
    require(outside == 0, f"{name} changed {outside} pixels outside authorized region")
    require(missed == 0, f"{name} differs from model inside authorized region")
    total = changed.histogram()[255]
    require(total > 0, f"{name} no pixel changed within approved edit")
    result = dict(file=output, sha256=ah, source_sha256=sh, model_sha256=mh,
                  mask_sha256=mask_hash, protected_sources_sha256=locks,
                  authorized_pixels=count, changed_pixels=total, outside_changed_pixels=outside,
                  model_outside_changes_discarded=delta(source, raw).histogram()[255] - total,
                  changed_bbox=list(changed.getbbox()),
                  selection_sha256=digest(allowed.tobytes()))
    if writing:
        f["composite"] = result
    else:
        require(f.get("composite") == result, name + " composite record mismatch")
    print(name, "changed", total, "authorized", count, "outside", outside, ah)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan", type=Path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    root = args.plan.resolve().parent
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if "guard" in plan:
        import scope
        from handoff import read, inside
        guard=plan["guard"]
        scope.bind(plan,root,read(inside(root,guard["case"])),read(inside(root,guard["order"])),True)
    target = args.plan if args.verify else args.out
    require(target.parent.resolve() == root and target.suffix.lower() == ".json",
            "use a JSON filename beside the plan")
    folder = root / (target.stem + "-edits")
    require(not folder.is_symlink(), "invalid output folder")
    if not args.verify:
        require(not target.exists() and not target.is_symlink() and not folder.exists(),
                "choose a fresh output name")
    edited = []
    seen = set()
    for f in plan["figures"]:
        name = f["id"]
        require(isinstance(name, str) and name.casefold() not in seen, "duplicate figure id")
        seen.add(name.casefold())
        if "edit_boxes" in f or "edit_mask" in f:
            require(re.fullmatch(r"[\w-]+", name) and
                    not re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name), "invalid panel filename")
            require(args.verify or "composite" not in f, "use unmodified input or --verify")
            edited.append(f)
        else:
            require("composite" not in f, "composite missing edit specification")
    require(edited, "no designated edit panels")
    if args.verify:
        for f in edited:
            path = folder / (f["id"] + ".png")
            compose(f, root, path.relative_to(root).as_posix(), path, False)
        return
    with TemporaryDirectory(dir=root, prefix=".composite-") as tmp:
        stage = Path(tmp) / "edits"
        stage.mkdir()
        for f in edited:
            filename = f["id"] + ".png"
            compose(f, root, (folder.name + "/" + filename), stage / filename, True)
        payload = json.dumps(plan, indent=2, ensure_ascii=False, allow_nan=False)
        stage.rename(folder)
        with target.open("x", encoding="utf-8") as handle:
            handle.write(payload)


if __name__ == "__main__":
    main()
