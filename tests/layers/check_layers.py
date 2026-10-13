#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy", "potracer", "resvg-py", "scipy"]
# ///
"""Compare rasterless layers with the layers a designer drew.

usage: uv run tests/layers/check_layers.py [DIR] [--size N] [--format png|jpg|webp] [--by-color | --oracle | --plans DIR] [-v]

Each SVG in DIR (default: test/) is rendered to an N px image (default 512 px PNG; jpg is
quality 85 on white, webp is lossy quality 80) and converted back. Scores, over all icons:

  matched        designer shapes whose visible area matches one of our layers (IoU 0.8 or more)
  pixel-visible  the same, leaving out shapes that touch a same-colored designer shape:
                 their boundary is not in the pixels, so only meaning (the AI step) can find it
  over-split     designer shapes cut into 2+ of our layers
  under-split    designer shapes swallowed by a bigger layer of ours
  hidden parts   mean IoU of whole shapes (hidden parts included) for matched pairs
  z-order        matched pairs that overlap and are stacked in the designer's order
  exact shapes   designer circles, ellipses, and rects that came back as the same element
  points         our coordinates against the designer's (lower is simpler)

--oracle measures the plan flow (--objects) with a flawless agent: the plan is built from the
designer's own shapes, listing the map layers each shape covers, plus a point where a layer holds
two shapes. It shows how far the flow can go when the agent's plan is right. --plans DIR scores
plans a real agent wrote (DIR/NAME.json, made from the numbered layer map of the first pass);
only icons with a plan are scored.

Fails if a mismatch reaches 0.5%. -v prints a row per icon.
"""
import io
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent.parent / "skills/rasterless/scripts/rasterless.py"
SIZE = 512
SHAPES = {"path", "circle", "ellipse", "rect", "polygon", "polyline", "line"}
PRIMITIVES = {"circle", "ellipse", "rect"}
SKIP = {"defs", "clipPath", "mask", "symbol", "pattern", "title", "desc", "metadata"}
POINTS = 4  # points a flawless agent gives per shape in a shared layer
GEOMETRY = ("d", "points", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "x1", "y1", "x2", "y2")


def render(svg, size=SIZE):
    png = resvg_py.svg_to_bytes(svg_string=svg, width=size, height=size)
    return Image.open(io.BytesIO(bytes(png))).convert("RGBA")


def _paint(el):
    """fill and stroke an element sets itself, from attributes or style."""
    own = {k: el.get(k) for k in ("fill", "stroke") if el.get(k) is not None}
    for part in (el.get("style") or "").split(";"):
        k, _, v = part.partition(":")
        if k.strip() in ("fill", "stroke"):
            own[k.strip()] = v.strip()
    return own


def shapes(svg_text):
    """Parse an SVG; return its root and its drawable shapes in paint order."""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg_text)
    out = []

    def walk(el, paint):
        for c in el:
            tag = c.tag.split("}")[-1]
            if tag in SKIP:
                continue
            p = {**paint, **_paint(c)}
            if tag in SHAPES:
                out.append((c, tag, p))
            walk(c, p)

    walk(root, {"fill": "#000", "stroke": "none", **_paint(root)})
    return root, out


def code_map(svg_text, only=None):
    """Per pixel, the index of the topmost shape (-1 for none). With only, just that shape is drawn."""
    root, items = shapes(svg_text)
    for n, (el, tag, paint) in enumerate(items, 1):
        col = f"#{n >> 16:02x}{(n >> 8) & 255:02x}{n & 255:02x}"
        for a in ("style", "opacity", "fill-opacity", "stroke-opacity", "class"):
            el.attrib.pop(a, None)
        draw = only is None or only == n - 1
        el.set("fill", col if draw and paint["fill"] != "none" else "none")
        el.set("stroke", col if draw and paint["stroke"] not in ("none", "") else "none")
    root.set("shape-rendering", "crispEdges")
    a = np.asarray(render(ET.tostring(root, encoding="unicode"))).astype(np.int32)
    code = (a[..., 0] << 16) + (a[..., 1] << 8) + a[..., 2]
    return np.where(a[..., 3] > 127, code - 1, -1), [(tag, el) for el, tag, _ in items]


def points(items):
    return sum(len(re.findall(r"-?[\d.]+(?:e-?\d+)?", el.get(a) or "")) for _, el in items for a in GEOMETRY) / 2


def score_icon(text, ours_text, image):
    """Raw counts for one icon."""
    theirs, t_items = code_map(text)
    ours, o_items = code_map(ours_text)
    rgb = np.asarray(image).astype(float)[..., :3]
    min_px = 0.001 * SIZE * SIZE
    mean = {i: rgb[theirs == i].mean(0) for i in range(len(t_items)) if (theirs == i).any()}
    touch = {}
    for a, b in ((theirs[:, :-1], theirs[:, 1:]), (theirs[:-1], theirs[1:])):
        m = (a != b) & (a >= 0) & (b >= 0)
        for i, j in set(zip(a[m].tolist(), b[m].tolist())):
            touch.setdefault(i, set()).add(j)
            touch.setdefault(j, set()).add(i)
    c = dict(shapes=0, matched=0, invisible=0, invisible_matched=0, over=0, under=0, hidden=[], pairs=[],
             prims=0, prims_kept=0, ours=len(o_items), theirs=len(t_items),
             points_ours=points(o_items), points_theirs=points(t_items))
    for i in range(len(t_items)):
        t = theirs == i
        n = t.sum()
        if n < min_px:
            continue
        c["shapes"] += 1
        cand, cnt = np.unique(ours[t], return_counts=True)
        cover = {int(j): k for j, k in zip(cand, cnt) if j >= 0}
        iou = {j: k / (n + (ours == j).sum() - k) for j, k in cover.items()}
        best = max(iou, key=iou.get, default=-1)
        hit = best >= 0 and iou[best] >= 0.8
        invisible = any(j in mean and np.linalg.norm(mean[i] - mean[j]) < 12 for j in touch.get(i, ()))
        c["invisible"] += invisible
        c["invisible_matched"] += invisible and hit
        c["matched"] += hit
        if not hit:
            c["over"] += sum(k >= 0.2 * n for k in cover.values()) >= 2
            c["under"] += best >= 0 and cover[best] >= 0.6 * n and (ours == best).sum() > 1.25 * n
        if t_items[i][0] in PRIMITIVES:
            c["prims"] += 1
            c["prims_kept"] += hit and o_items[best][0] == t_items[i][0]
        if hit:
            whole_t, whole_o = code_map(text, i)[0] == i, code_map(ours_text, best)[0] == best
            c["hidden"].append((whole_t & whole_o).sum() / max(1, (whole_t | whole_o).sum()))
            c["pairs"].append((i, best, whole_t, whole_o))
    # matched pairs whose whole shapes overlap: same stacking order as the designer?
    ok = total = 0
    for x in range(len(c["pairs"])):
        for y in range(x + 1, len(c["pairs"])):
            (i1, j1, t1, _), (i2, j2, t2, _) = c["pairs"][x], c["pairs"][y]
            if j1 != j2 and (t1 & t2).sum() >= min_px:
                total += 1
                ok += (i1 < i2) == (j1 < j2)
    c["z_ok"], c["z_total"] = ok, total
    del c["pairs"]
    return c


def oracle_plan(text, auto_svg, size):
    """The plan a flawless agent would write: each designer shape, back to front, with its map layers."""
    theirs, t_items = code_map(text)
    ours, _ = code_map(auto_svg)
    plan, claims = [], {}
    for L in range(ours.max() + 1):
        px = ours == L
        if not px.any():
            continue
        ids, cnt = np.unique(theirs[px], return_counts=True)
        keep = [(int(i), c) for i, c in zip(ids, cnt) if i >= 0 and (c >= 0.2 * px.sum() or c == cnt[ids >= 0].max())]
        for i, _ in keep:
            claims.setdefault(i, []).append((L, len(keep) > 1))
    f = size / SIZE
    for i in sorted(claims):
        item = {"name": f"s{i}", "layers": [f"l{L + 1}" for L, _ in claims[i]], "points": []}
        for L, shared in claims[i]:
            if shared:  # say where in the shared layer this shape sits: up to POINTS spread-out points
                m = (theirs == i) & (ours == L)
                depth = ndimage.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1]
                yy, xx = np.nonzero(depth >= max(1, depth.max() / 3))  # well inside the shape
                picked = [int(np.argmax(depth[yy, xx]))]
                for _ in range(POINTS - 1):  # farthest-point sampling
                    d = np.min([(yy - yy[k]) ** 2 + (xx - xx[k]) ** 2 for k in picked], axis=0)
                    if d.max() < (0.05 * SIZE) ** 2:
                        break
                    picked.append(int(np.argmax(d)))
                item["points"] += [[round(float(xx[k]) * f, 1), round(float(yy[k]) * f, 1)] for k in picked]
        plan.append(item)
    return {"objects": plan}


def pct(a, b):
    return f"{a / b:.0%}" if b else "n/a"


def main():
    args = sys.argv[1:]
    size = int(args.pop(args.index("--size") + 1)) if "--size" in args else SIZE
    fmt = args.pop(args.index("--format") + 1) if "--format" in args else "png"
    verbose, oracle = "-v" in args, "--oracle" in args
    plans = Path(args.pop(args.index("--plans") + 1)) if "--plans" in args else None
    args = [a for a in args if a not in ("--size", "--format", "-v", "--oracle", "--plans")]
    folder = Path(args.pop(0)) if args and not args[0].startswith("--") else HERE / "test"
    flags = args
    rows, failed = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for f in sorted(folder.glob("*.svg")):
            if plans and not (plans / (f.stem + ".json")).exists():
                continue
            text = f.read_text()
            src, out = Path(tmp) / f"{f.stem}.{fmt}", Path(tmp) / (f.stem + ".svg")
            im = render(text, size)
            if fmt == "jpg":
                flat = Image.new("RGBA", im.size, "white")
                flat.alpha_composite(im)
                flat.convert("RGB").save(src, quality=85)
            else:
                im.save(src, **({"quality": 80} if fmt == "webp" else {}))
            r = subprocess.run([sys.executable, str(SCRIPT), str(src), "-o", str(out), *flags],
                               capture_output=True, text=True)
            if oracle or plans:  # second pass with a plan: a flawless agent's, or a real one's
                plan = plans / (f.stem + ".json") if plans else Path(tmp) / (f.stem + ".plan.json")
                if oracle:
                    plan.write_text(json.dumps(oracle_plan(text, out.read_text(), size)))
                r = subprocess.run([sys.executable, str(SCRIPT), str(src), "-o", str(out), "--objects", str(plan)],
                                   capture_output=True, text=True)
            m = re.search(r"mismatch ([\d.]+)%", r.stdout)
            mismatch = float(m.group(1)) if m else 100.0
            failed += mismatch >= 0.5
            c = score_icon(text, out.read_text(), render(text))
            rows.append((f.stem, mismatch, c))
            if verbose:
                print(f"{f.stem[:44]:44} {mismatch:5.2f}%  layers {c['ours']:3} vs {c['theirs']:3}  "
                      f"matched {c['matched']}/{c['shapes']}")
    s = {k: sum(r[2][k] for r in rows) for k in rows[0][2] if k != "hidden"}
    hidden = [h for r in rows for h in r[2]["hidden"]]
    visible_shapes = s["shapes"] - s["invisible"]
    print(f"{len(rows)} icons, {s['shapes']} designer shapes, {fmt} {size} px{' ' + ' '.join(flags) if flags else ''}"
          + (" --oracle" if oracle else f" --plans {plans}" if plans else ""))
    print(f"  matched        {pct(s['matched'], s['shapes'])}")
    print(f"  pixel-visible  {pct(s['matched'] - s['invisible_matched'], visible_shapes)} "
          f"({s['invisible']} shapes have a boundary the pixels do not show)")
    print(f"  over-split     {pct(s['over'], s['shapes'])}")
    print(f"  under-split    {pct(s['under'], s['shapes'])}")
    print(f"  hidden parts   {np.mean(hidden):.0%}" if hidden else "  hidden parts   n/a")
    print(f"  z-order        {pct(s['z_ok'], s['z_total'])} of {s['z_total']} overlapping pairs")
    print(f"  exact shapes   {s['prims_kept']}/{s['prims']}")
    print(f"  points         {s['points_ours'] / s['points_theirs']:.1f}x the designer's; layers {s['ours']} vs {s['theirs']}")
    print(f"  mismatch       max {max(r[1] for r in rows):.2f}%, {failed} at 0.5% or more")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
