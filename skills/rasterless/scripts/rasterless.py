#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy", "potracer", "resvg-py", "scipy"]
# ///
"""Convert a flat icon (PNG/JPG/WebP) to a clean SVG.

usage: rasterless.py IN [IN ...] [-o OUT] [--colors N] [--design] [--keep-bg] [--by-color] [--preview]

  IN           an image, or a folder of images
  -o OUT       output file, or a folder (required form for several inputs); default: next to IN
  --colors N   force exactly N icon colors instead of auto-detecting
  --design     exact colors + width/height (for Figma/Illustrator); default is web-ready
  --keep-bg    keep a solid background instead of dropping it
  --by-color   one path per color (the 0.1 output) instead of one path per object
  --preview    also write a preview PNG (original | SVG render | mismatches in red) to a temp folder,
               plus a numbered layer map for naming the layers
"""
import argparse
import colorsys
import io
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

try:
    import potrace
except ImportError:  # no pip in web sandboxes: use the bundled copy
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
    import potrace
try:
    from scipy import ndimage, spatial
except ImportError:  # optional: only needed for object layers
    ndimage = None
try:
    import resvg_py
except ImportError:  # optional: only needed for the check
    resvg_py = None

WORK_SIZE = 1024   # upscale target, for sub-pixel edges
MERGE_DIST = 20    # same-color distance, lossy inputs
MERGE_CLEAN = 12   # same, clean inputs above SMALL_SIDE
MIN_SHARE = 0.001  # min share of flat pixels per color
MAX_COLORS = 24    # past this, the smallest colors merge
GROW_DIST = 24     # unexplained-pixel distance
GROW_DIST_JPEG = 0  # off: JPEG bleed fakes colors
GROW_DIST_WEBP = 40  # WebP bleeds less
JPEG_BLUR = 0.4   # pre-snap blur, in source pixels
WEBP_BLUR = 0.0   # same for lossy WebP
GRID = 1024      # coordinate steps across the icon
SPECK = 2.0       # min shape area, in source pixels
MODE_CLEAN = 5    # mode filter size, removes slivers
MODE_LOSSY = 5    # same for JPEG/lossy WebP
SMALL_SIDE = 64   # gentler cleanup at or below this size
MODE_SMALL = 3
SPECK_SMALL = 0.5
MAX_UPSCALE = 4   # more adds nodes, not accuracy
OPT_TOL = 0.2     # potrace curve tolerance
MIN_OBJECT = 0.0005  # smaller parts of a color share one layer (share of the image)
SNAP = 0.025      # how far a plan point may miss its object (share of the image side)


def load(path):
    im = Image.open(path)
    lossy = "jpeg" if im.format == "JPEG" else "webp" if im.format == "WEBP" and _webp_lossy(Path(path).read_bytes()) else None
    return ImageOps.exif_transpose(im).convert("RGBA"), lossy


def _webp_lossy(data):
    """Lossy WebP has a 'VP8 ' chunk, lossless 'VP8L'."""
    pos = 12
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        if tag in (b"VP8 ", b"VP8L"):
            return tag == b"VP8 "
        pos += 8 + size + (size & 1)
    return False


def detect_background(rgba):
    """Return (transparent, bg_rgb)."""
    a = rgba[..., 3]
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    # see-through corners: a rounded app icon
    if (border < 250).mean() > 0.5 or (a < 250).mean() > 0.05 or min(a[0, 0], a[0, -1], a[-1, 0], a[-1, -1]) < 128:
        return True, None
    rgb = rgba[..., :3].astype(np.float32)
    # corners first, then the border
    k = max(1, min(rgb.shape[:2]) // 32)
    corners = [rgb[:k, :k], rgb[:k, -k:], rgb[-k:, :k], rgb[-k:, -k:]]
    corners = [c.reshape(-1, 3).mean(0) for c in corners]
    for c in corners:
        agree = [o for o in corners if np.linalg.norm(o - c) < 30]
        if len(agree) >= 3:
            return False, np.mean(agree, axis=0)
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    return False, np.median(edge, axis=0)


def estimate_palette(rgba, transparent, bg, n_colors=None, lossy=None):
    """Flat colors from interior pixels."""
    small = Image.fromarray(rgba)
    small.thumbnail((512, 512), Image.LANCZOS)
    px = np.asarray(small).astype(np.float32)
    rgb, a = px[..., :3], px[..., 3]
    # flat: the 3x3 neighborhood barely varies
    pad = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (3, 3), axis=(0, 1))
    flat = (win.max(axis=(-1, -2)) - win.min(axis=(-1, -2))).max(axis=-1) < 24
    opaque = a >= 250 if transparent else np.ones(a.shape, bool)
    pts = rgb[flat & opaque]
    merge = merge_dist(lossy, max(rgba.shape[:2]))
    # shares count icon pixels only; bg stays in pts to absorb halos
    icon_n = len(pts) if bg is None else int((((pts - bg) ** 2).sum(-1) >= merge ** 2).sum())
    if len(pts) < 16:  # nothing flat: use all solid pixels
        pts = rgb[a >= 128] if transparent else rgb.reshape(-1, 3)
    solid = rgb[a >= 128] if transparent else rgb.reshape(-1, 3)
    if bg is not None:
        solid = solid[((solid - bg) ** 2).sum(-1) >= merge ** 2]
    if not len(solid):  # empty image
        return np.zeros((0, 3)), 0.0

    if n_colors:  # forced count: plain k-means, icon pixels only
        icon = pts if bg is None else pts[((pts - bg) ** 2).sum(-1) >= merge ** 2]
        centers = _peaks(icon if len(icon) else solid, merge=0)[:n_colors]
    else:
        centers, counts = _peaks(pts, merge=merge, min_count=MIN_SHARE * icon_n, with_counts=True,
                                 step=8 if merge < MERGE_DIST else 16)
        if bg is not None:
            # drop backdrop halos
            centers = _drop_bg_halos(centers, counts, bg, MIN_SHARE * len(pts))
    # k-means on nearby pixels only, so shades don't drift
    for _ in range(4):
        idx = _nearest(pts, centers)
        near = ((pts - centers[idx]) ** 2).sum(-1) < (MERGE_DIST / 2) ** 2
        centers = np.array([pts[(idx == k) & near].mean(0) if ((idx == k) & near).any() else c
                            for k, c in enumerate(centers)])
    if not n_colors:  # merge peaks that converged
        merged = []
        for c in centers:
            if all(np.linalg.norm(c - o) >= merge for o in merged):
                merged.append(c)
        centers = np.array(merged)
        grow = {"jpeg": GROW_DIST_JPEG, "webp": GROW_DIST_WEBP}.get(lossy, GROW_DIST)
        if grow:
            centers = _grow(rgb[opaque], centers, bg, grow)
    # unexplained share: high means gradients
    d = np.min([((pts - c) ** 2).sum(-1) for c in list(centers) + ([bg] if bg is not None else [])], axis=0)
    if len(pts) < 500:  # too few interior pixels to judge
        return centers, 0.0
    return centers, (d > 6 ** 2).mean()  # flat < 16%, gradients > 45%


def merge_dist(lossy, side):
    """Tight merging only for large clean inputs."""
    return MERGE_CLEAN if not lossy and side > SMALL_SIDE else MERGE_DIST


def _drop_bg_halos(centers, counts, bg, min_count):
    keep = []
    for c, count in zip(centers, counts):
        if count < min_count and keep:
            seg_d = []
            for o in keep:
                seg = o - bg
                t = np.clip((c - bg) @ seg / max(seg @ seg, 1e-6), 0, 1)
                seg_d.append(np.linalg.norm(c - bg - t * seg))
            if min(seg_d) < 16:
                continue
        keep.append(c)
    return np.array(keep)


def semi_levels(rgba):
    """Flat semi-transparent fills as (rgb, alpha)."""
    small = Image.fromarray(rgba)
    small.thumbnail((512, 512), Image.LANCZOS)
    px = np.asarray(small).astype(np.float32)
    pad = np.pad(px, ((1, 1), (1, 1), (0, 0)), mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (3, 3), axis=(0, 1))
    rng = win.max(axis=(-1, -2)) - win.min(axis=(-1, -2))
    a = px[..., 3]
    semi = (rng[..., :3].max(-1) < 24) & (rng[..., 3] < 12) & (a >= 20) & (a < 235)
    pts = px[semi]
    need = max(50, 0.005 * (a >= 20).sum())
    levels = []
    while len(pts) >= need and len(levels) < 3:
        bins = (pts[:, 3] // 24).astype(int)
        top = np.bincount(bins).argmax()
        mid = np.median(pts[bins == top, 3])
        grp = pts[np.abs(pts[:, 3] - mid) <= 16]
        if len(grp) < need:
            break
        levels.append((np.median(grp[:, :3], axis=0), float(np.median(grp[:, 3]))))
        pts = pts[np.abs(pts[:, 3] - mid) > 16]
    return levels


def _blend_dist(pts, centers):
    """Distance to the nearest color or two-color blend, and its label."""
    best = np.full(len(pts), np.inf, np.float32)
    lab = np.zeros(len(pts), np.int32)
    for i, c in enumerate(centers):
        d = np.sqrt(((pts - c) ** 2).sum(-1))
        better = d < best
        best[better], lab[better] = d[better], i
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            seg = centers[j] - centers[i]
            t = np.clip(((pts - centers[i]) @ seg) / max(seg @ seg, 1e-6), 0, 1)
            d = np.sqrt(((pts - centers[i] - t[:, None] * seg) ** 2).sum(-1))
            better = d < best
            best[better] = d[better]
            lab[better] = np.where(t[better] < 0.5, i, j)
    return best, lab


def _grow(pts, centers, bg, dist):
    """Add colors that are neither a palette color nor a blend (thin details)."""
    if len(pts) > 60000:
        pts = pts[np.random.default_rng(0).choice(len(pts), 60000, replace=False)]
    centers = list(centers)
    anchors = centers + ([bg] if bg is not None else [])
    need = max(4, 0.003 * len(pts))
    while len(centers) < MAX_COLORS + 1:
        d, _ = _blend_dist(pts, np.array(anchors))
        resid = pts[d > dist]
        if len(resid) < need:
            break
        c = _peaks(resid, merge=0, min_share=0)[0]
        near = resid[((resid - c) ** 2).sum(-1) < dist ** 2]
        if len(near) < need:
            break
        c = near.mean(0)
        centers.append(c)
        anchors.insert(len(centers) - 1, c)
    return np.array(centers)


def _peaks(pts, merge, min_share=MIN_SHARE, min_count=None, with_counts=False, step=16):
    q = (pts // step).astype(np.int32)  # step 8 separates near-whites
    n = 256 // step
    keys = (q[:, 0] * n + q[:, 1]) * n + q[:, 2]
    uniq, inv, counts = np.unique(keys, return_inverse=True, return_counts=True)
    need = min_share * len(pts) if min_count is None else min_count
    chosen, sizes = [], []
    for b in np.argsort(-counts):
        if counts[b] < need and chosen:
            break
        c = pts[inv == b].mean(0)
        if all(np.linalg.norm(c - o) >= merge for o in chosen):
            chosen.append(c)
            sizes.append(counts[b])
    return (np.array(chosen), sizes) if with_counts else np.array(chosen)


def _nearest(pts, centers):
    best = np.full(len(pts), np.inf, np.float32)
    idx = np.zeros(len(pts), np.int32)
    for k, c in enumerate(centers):
        d = ((pts - c) ** 2).sum(-1)
        better = d < best
        best[better], idx[better] = d[better], k
    return idx


def label_pixels(img, palette, transparent, bg, lossy=None, semi=()):
    """Snap upscaled pixels to palette indices; -1 is background."""
    w, h = img.size
    scale = min(WORK_SIZE / max(w, h), MAX_UPSCALE)
    big = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    blur = {"jpeg": JPEG_BLUR, "webp": WEBP_BLUR}.get(lossy, 0)
    if blur:
        big = big.filter(ImageFilter.GaussianBlur(blur * scale))
    big = np.asarray(big).astype(np.float32)
    rgb, a = big[..., :3].reshape(-1, 3), big[..., 3].reshape(-1)
    centers = palette if bg is None else np.vstack([palette, bg])
    idx = _nearest(rgb, centers)
    # edge blends go to the nearer end, never a third color
    far = np.sqrt(((rgb - centers[idx]) ** 2).sum(-1)) > 12
    if far.any() and len(centers) > 1:
        idx[far] = _blend_dist(rgb[far], centers)[1]
    if bg is not None:
        idx[idx == len(palette)] = -1
    if transparent and semi:
        # nearest opacity level
        levels = np.array([0.0] + [s[1] for s in semi] + [255.0])
        lvl = np.abs(a[:, None] - levels[None]).argmin(1)
        idx[lvl == 0] = -1
        for j, (c, _) in enumerate(semi):
            idx[lvl == j + 1] = len(palette) + (0 if bg is None else 1) + j
    elif transparent:
        idx[a < 128] = -1
    lab = idx.reshape(big.shape[:2])
    # mode filter removes noise and slivers
    size = int(MODE_SMALL if max(w, h) <= SMALL_SIDE else MODE_LOSSY if lossy else MODE_CLEAN)
    if size > 1:
        lab = np.asarray(Image.fromarray((lab + 1).astype(np.uint8)).filter(ImageFilter.ModeFilter(size))).astype(np.int32) - 1
    if bg is not None:  # close the gap left by the bg slot
        lab[lab > len(palette)] -= 1
    return lab, scale


def border_connected(mask):
    """Mask pixels connected to the image border."""
    m = Image.fromarray(np.pad(mask, 1, constant_values=True).astype(np.uint8) * 255).copy()
    ImageDraw.floodfill(m, (0, 0), 128)
    return (np.asarray(m) == 128)[1:-1, 1:-1]


def objects(lab, order, alpha, band, crumb):
    """Split colors into objects and stack them the way a designer draws them.

    Returns (oid, layers). oid maps each pixel to its object (-1 is backdrop). layers runs
    bottom to top as (color, origin, mask, object), where mask also covers the parts of the
    object hidden under the objects above it, so no shape has holes cut for its details.
    """
    oid, color, merged = _split(lab, order, crumb, MIN_OBJECT)
    parts = _parts(oid, color, merged, alpha)
    rank = {k: r for r, k in enumerate(order)}
    return oid, _complete(oid, _order(parts, range(len(color)), rank), parts, band)


def planned(lab, order, alpha, band, crumb, plan, scale, drop=()):
    """Layers from an object plan the agent wrote after looking at the numbered layer map.

    The plan lists objects back to front. Each names the map layers it is made of ("layers":
    ["l3", "l7"]) and may add points (input pixels) to split a layer that holds two objects with
    no edge between them, like ears and a face in one skin color: the layer is split between the
    objects that list it, each pixel to the nearest point. An object with only points takes the
    nearest unclaimed layer within SNAP of each point. A layer the plan leaves out joins the nearest
    planned object of its own color, if one is close, or else the planned object it touches most
    (a highlight joins its ball); these are reported as guesses. Layers in drop are background seen
    through a gap (white inside a ring on a white image) and become see-through. Within an object, its layers stack
    by the usual outline rule. Returns (oid, layers, owner, guessed): owner[i] is the plan index of
    layer object i, and guessed lists the objects the plan left out.
    """
    oid, color, merged = _split(lab, order, crumb, MIN_OBJECT)  # the same layers as the map the agent saw
    rank = {k: i for i, k in enumerate(order)}
    lnum = {f"l{k + 1}": r for k, r in enumerate(_order(_parts(oid, color, merged, alpha), range(len(color)), rank))}
    for l in drop:  # background seen through a gap: no shape at all
        if l in lnum:
            oid[oid == lnum[l]] = -1
    h, w = oid.shape
    r_snap = max(2, round(SNAP * max(h, w)))
    claims = {}  # region -> {plan index: [(y, x), ...]}
    point_only = []
    for o, item in enumerate(plan):
        named = [lnum[l] for l in item.get("layers", []) if l in lnum]
        for r in named:
            claims.setdefault(r, {}).setdefault(o, [])
        for x, y in item.get("points", []):
            y, x = min(h - 1, max(0, round(y * scale))), min(w - 1, max(0, round(x * scale)))
            inside = [r for r in named if oid[y, x] == r]
            if named:  # a point marks where this object sits inside one of its layers
                r = inside[0] if inside else int(oid[y, x]) if oid[y, x] in named else None
                r = r if r is not None else min(named, key=lambda q: _dist2(oid, q, y, x))
                claims[r][o].append((y, x))
            else:
                point_only.append((o, y, x))
    for o, y, x in point_only:  # no layers named: the nearest layer no one claims, within SNAP
        win = oid[max(0, y - r_snap):y + r_snap + 1, max(0, x - r_snap):x + r_snap + 1]
        cand = sorted({int(r) for r in win[win >= 0].ravel()}, key=lambda q: _dist2(oid, q, y, x))
        free = [r for r in cand if not set(claims.get(r, {})) - {o}]
        if free or cand:
            claims.setdefault((free or cand)[0], {}).setdefault(o, []).append((y, x))
    owner = [-1] * len(color)
    boxes = ndimage.find_objects(oid + 1, max_label=len(color))
    for r, by in claims.items():
        objs = list(by)
        owner[r] = objs[0]
        located = [(o, y, x) for o in objs for y, x in by[o]]
        if len(objs) == 1 or len({o for o, _, _ in located}) < 2:
            continue  # nothing to split by: the first object in the plan keeps it
        # two objects in one layer with no edge between them: split it, each pixel to the nearest point
        sl = boxes[r]
        block = oid[sl]  # a view: writes go to oid
        yy, xx = np.nonzero(block == r)
        dist = [(yy + sl[0].start - y) ** 2 + (xx + sl[1].start - x) ** 2 for _, y, x in located]
        near = np.array([located[k][0] for k in np.argmin(dist, axis=0)])
        owner[r] = near[0]
        for o in dict.fromkeys(near.tolist()):
            if o == owner[r]:
                continue
            sel = near == o
            block[yy[sel], xx[sel]] = len(color)
            color.append(color[r])
            merged.append(merged[r])
            owner.append(o)
    n = len(color)
    area = np.bincount(oid[oid >= 0], minlength=n)
    guessed = [r for r in range(n) if owner[r] < 0 and area[r]]
    # a left-out layer joins the nearest planned object of its own color, when that is close
    for k in set(color[r] for r in guessed):
        mine = np.isin(oid, [r for r in range(n) if owner[r] >= 0 and color[r] == k])
        if not mine.any():
            continue
        dist, (iy, ix) = ndimage.distance_transform_edt(~mine, return_indices=True)
        for r in guessed:
            if color[r] == k and owner[r] < 0:
                j = np.argmin(np.where(oid == r, dist, np.inf))
                if dist.flat[j] <= 4 * r_snap:
                    owner[r] = owner[oid[iy.flat[j], ix.flat[j]]]
    nb = _neighbors(oid, n)
    area = np.bincount(oid[oid >= 0], minlength=n)
    changed = True
    while changed:  # the rest join the planned object they touch most, repeated for chains
        changed = False
        for r in range(n):
            if owner[r] < 0:
                cand = [j for j in nb[r] if owner[j] >= 0]
                if cand:
                    owner[r] = owner[max(cand, key=lambda j: area[j])]
                    changed = True
    parts = _parts(oid, color, merged, alpha)
    z = []
    for o in sorted(set(owner), key=lambda o: (o < 0, o)):  # plan order; parts touching nothing go on top
        z += _order(parts, [r for r in range(n) if owner[r] == o], rank)
    return oid, _complete(oid, z, parts, band), owner, guessed


def _dist2(oid, r, y, x):
    """Squared distance from (y, x) to the nearest pixel of region r."""
    yy, xx = np.nonzero(oid == r)
    return int(((yy - y) ** 2 + (xx - x) ** 2).min()) if len(yy) else 1 << 60


def _split(lab, order, crumb, min_object):
    """Connected parts of each color. Parts under min_object share one layer per color; specks join a neighbor."""
    h, w = lab.shape
    min_px = min_object * h * w
    oid = np.full(lab.shape, -1, np.int32)
    color, merged = [], []
    for k in order:
        comp, n = ndimage.label(lab == k)
        if not n:
            continue
        sizes = np.bincount(comp.ravel())[1:]
        remap = np.full(n + 1, -1, np.int32)
        remap[np.flatnonzero(sizes < crumb) + 1] = -2  # specks potrace would drop, folded in below
        big = np.flatnonzero(sizes >= max(min_px, crumb)) + 1
        remap[big] = len(color) + np.arange(len(big))
        color += [k] * len(big)
        merged += [False] * len(big)
        small = np.flatnonzero((sizes >= crumb) & (sizes < min_px)) + 1
        if len(small):  # small parts of one color share a layer
            remap[small] = len(color)
            color.append(k)
            merged.append(True)
        oid[comp > 0] = remap[comp[comp > 0]]
    crumbs = oid == -2
    oid[crumbs] = -1
    if crumbs.any() and (oid >= 0).any():  # a crumb joins the nearest layer, so it leaves no hole
        iy, ix = ndimage.distance_transform_edt(oid < 0, return_distances=False, return_indices=True)
        oid[crumbs] = oid[iy[crumbs], ix[crumbs]]
    return oid, color, merged


def _parts(oid, color, merged, alpha):
    """What ordering and completion need to know about each object."""
    n = len(color)
    boxes = ndimage.find_objects(oid + 1, max_label=n)
    return dict(oid=oid, color=color, boxes=boxes, area=np.bincount(oid[oid >= 0], minlength=n),
                # scattered small parts have no meaningful hull
                hulls=[None if sl is None else oid[sl] == i if merged[i] else _hull(oid[sl] == i) for i, sl in enumerate(boxes)],
                solid=[alpha[c] >= 250 for c in color], nb=_neighbors(oid, n))


def _order(parts, ids, rank):
    """Stack objects: the one that sits inside the other's outline is on top (eyes in a face, an arm across a body)."""
    oid, boxes, hulls, area, solid, color = (parts[k] for k in ("oid", "boxes", "hulls", "area", "solid", "color"))
    ids = [i for i in ids if boxes[i] is not None]
    pick = set(ids)

    def inside(i, j):  # share of object j within the hull of object i
        return (hulls[i] & (oid[boxes[i]] == j)).sum() / area[j]

    under = {i: set() for i in ids}
    for i in ids:
        for j in parts["nb"][i]:
            if i < j and j in pick and solid[i] and solid[j]:
                d = inside(i, j) - inside(j, i)
                if d > 0.05:
                    under[j].add(i)
                elif d < -0.05:
                    under[i].add(j)
    # see-through first, then by color order (largest first) and size; a cycle drops its largest object
    left, z = set(ids), []
    while left:
        free = [i for i in left if not under[i] & left]
        i = min(free, key=lambda i: (solid[i], rank[color[i]], -area[i])) if free else max(left, key=lambda i: area[i])
        z.append(i)
        left.remove(i)
    return z


def _complete(oid, z, parts, band):
    """Layers bottom to top; each grows under the solid objects above it, so no shape has holes cut for details."""
    h, w = oid.shape
    boxes, hulls, solid, color = parts["boxes"], parts["hulls"], np.array(parts["solid"]), parts["color"]
    pos = np.full(len(color), -1, np.int32)
    pos[z] = np.arange(len(z))
    layers = []
    for i in z:
        sl = boxes[i]
        y0, y1 = max(0, sl[0].start - band), min(h, sl[0].stop + band)
        x0, x1 = max(0, sl[1].start - band), min(w, sl[1].stop + band)
        o = oid[y0:y1, x0:x1]
        own = o == i
        hull = np.zeros_like(own)
        hull[sl[0].start - y0:sl[0].stop - y0, sl[1].start - x0:sl[1].stop - x0] = hulls[i]
        # grow under the solid objects above: inside the hull, plus a band so seams never show
        above = (o >= 0) & (pos[o] > pos[i]) & solid[o]
        reach = hull | ndimage.binary_dilation(own, iterations=band)
        full, _ = ndimage.label(own | (above & reach))
        # only growth that connects to the object: a dot floating in its hole stays the dot's own
        layers.append((color[i], (y0, x0), np.isin(full, np.unique(full[own])), i))
    return layers


def _neighbors(oid, n):
    """Pairs of objects that touch."""
    nb = [set() for _ in range(n)]
    for a, b in ((oid[:, :-1], oid[:, 1:]), (oid[:-1], oid[1:])):
        m = (a != b) & (a >= 0) & (b >= 0)
        for i, j in np.unique(np.sort(np.stack([a[m], b[m]], 1), 1), axis=0):
            nb[i].add(j)
            nb[j].add(i)
    return nb


def _hull(mask):
    """Filled convex hull of a mask."""
    pts = np.argwhere(mask & ~ndimage.binary_erosion(mask))
    try:
        v = pts[spatial.ConvexHull(pts).vertices]
    except (spatial.QhullError, ValueError):  # under 3 points, or all on a line
        return mask
    im = Image.new("1", mask.shape[::-1])
    ImageDraw.Draw(im).polygon([(int(x), int(y)) for y, x in v], fill=1, outline=1)
    return np.asarray(im) | mask


def layer_map(lid, labels, path, marks=()):
    """Each layer tinted its own color with its label, so an agent can check and name the layers.

    lid holds the visible layer number per pixel (0 for backdrop); labels[n - 1] is layer n's label.
    """
    pal = np.array([(235, 235, 235)] + [[int(v * 255) for v in colorsys.hsv_to_rgb((n * 0.618) % 1, 0.55, 0.95)]
                                        for n in range(1, len(labels) + 1)], np.uint8)
    im = Image.fromarray(pal[lid])
    f = 640 / max(im.size)
    im = im.resize((round(im.width * f), round(im.height * f)), Image.NEAREST)
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=13)
    except TypeError:  # Pillow before 10.1
        font = ImageFont.load_default()
    for n, sl in enumerate(ndimage.find_objects(lid), 1):
        if sl is None:  # fully hidden under other layers
            continue
        dist = ndimage.distance_transform_edt(np.pad(lid[sl] == n, 1))[1:-1, 1:-1]
        y, x = np.unravel_index(dist.argmax(), dist.shape)
        at = (min(max((x + sl[1].start) * f, 14), im.width - 14), min(max((y + sl[0].start) * f, 9), im.height - 9))
        draw.text(at, labels[n - 1], fill="black", font=font, anchor="mm", stroke_width=2, stroke_fill="white")
    for y, x in marks:  # parts the plan did not point at: their object was guessed
        draw.text((x * f, y * f), "?", fill=(230, 0, 60), font=font, anchor="mm", stroke_width=2, stroke_fill="white")
    path.parent.mkdir(exist_ok=True)
    im.save(path)


def grid_image(img, path):
    """The input on a coordinate grid, in input pixels, so an agent can point at objects for a plan."""
    w, h = img.size
    f = 800 / max(w, h)
    base = Image.new("RGBA", img.size, (205, 205, 205, 255))
    base.alpha_composite(img)
    im = base.convert("RGB").resize((round(w * f), round(h * f)), Image.LANCZOS)
    pad = 36
    out = Image.new("RGB", (im.width + 2 * pad, im.height + 2 * pad), "white")
    out.paste(im, (pad, pad))
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.load_default(size=12)
    except TypeError:
        font = ImageFont.load_default()
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000) if max(w, h) / s <= 16)
    for v in range(0, max(w, h) + 1, step):
        if v <= w:
            x = pad + v * f
            draw.line([(x, pad), (x, pad + im.height)], fill=(255, 0, 80), width=1)
            draw.text((x, pad / 2), str(v), fill="black", font=font, anchor="mm")
        if v <= h:
            y = pad + v * f
            draw.line([(pad, y), (pad + im.width, y)], fill=(255, 0, 80), width=1)
            draw.text((pad / 2, y), str(v), fill="black", font=font, anchor="mm")
    path.parent.mkdir(exist_ok=True)
    out.save(path)


def _slug(name, used):
    s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-") or "part"
    s = s if s[0].isalpha() else "o-" + s
    out, n = s, 2
    while out in used:
        out, n = f"{s}-{n}", n + 1
    used.add(out)
    return out


def trace(mask, scale, decimals, speck, origin=(0, 0)):
    """Trace a mask into SVG path data."""
    # potracer treats False as ink, hence ~mask
    args = dict(turdsize=max(2, int(scale * scale * speck)), turnpolicy=potrace.POTRACE_TURNPOLICY_MINORITY,
                alphamax=1.0, opttolerance=OPT_TOL * max(1, scale / 2))
    try:
        plist = potrace.Bitmap(~mask).trace(opticurve=True, **args)
    except ValueError:  # potracer bug in curve merging
        plist = potrace.Bitmap(~mask).trace(opticurve=False, **args)
    cmds = []  # (command, numbers), relative
    cur = (0.0, 0.0)

    def pt(p):
        return (round((p.x + origin[1]) / scale, decimals), round((p.y + origin[0]) / scale, decimals))

    for curve in plist:
        start = pt(curve.start_point)
        cmds.append(("m", [start[0] - cur[0], start[1] - cur[1]]))
        cur = start
        for seg in curve.segments:
            if seg.is_corner:
                for q in (pt(seg.c), pt(seg.end_point)):
                    cmds.append(("l", [q[0] - cur[0], q[1] - cur[1]]))
                    cur = q
            else:  # relative to rounded absolutes: no drift
                c1, c2, e = pt(seg.c1), pt(seg.c2), pt(seg.end_point)
                cmds.append(("c", [v for q in (c1, c2, e) for v in (q[0] - cur[0], q[1] - cur[1])]))
                cur = e
        cmds.append(("z", []))
    return serialize(cmds, decimals), sum(len(c.segments) for c in plist)


def serialize(cmds, decimals):
    """Compact path data."""
    out, prev_cmd, prev = [], None, ""
    for c, vals in cmds:
        if c != prev_cmd or c in "mz":
            out.append(c)
            prev = c
        prev_cmd = c
        for v in vals:
            n = num(v, decimals)
            # separator only where numbers would merge
            if prev and prev[-1] not in "mlcz" and not n.startswith("-") and not (n.startswith(".") and "." in prev):
                out.append(" ")
            out.append(n)
            prev = n
    return "".join(out)


def num(v, decimals):
    s = f"{v:.{decimals}f}"
    if "." in s:  # keep "120" intact
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        return "0"
    return s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s


def hexc(c):
    return "#{:02x}{:02x}{:02x}".format(*(int(round(min(255, max(0, v)))) for v in c))


def is_dark_neutral(c):
    return max(c) < 90 and max(c) - min(c) < 30


def convert(src, dst, n_colors=None, design=False, keep_bg=False, preview=False, by_color=False, plan=None, drop=()):
    img, lossy = load(src)
    rgba = np.asarray(img)
    transparent, bg = detect_background(rgba)
    bg_color = bg
    if keep_bg:
        bg = None
    palette, unexplained = estimate_palette(rgba, transparent, bg, n_colors, lossy)
    if bg is not None:  # drop the background color
        palette = np.array([c for c in palette if np.linalg.norm(c - bg) >= merge_dist(lossy, max(rgba.shape[:2]))])
    if not len(palette):
        print(f"{src}: skipped, no artwork found")
        return
    warn = ""
    if unexplained > 0.3:
        warn = f"gradient or shading detected ({unexplained:.0%} of pixels between flat colors): approximated with flat bands"
    semi = semi_levels(rgba) if transparent else []
    lab, scale = label_pixels(img, palette, transparent, bg, lossy, semi)
    alpha = [255.0] * len(palette) + [s[1] for s in semi]
    if semi:
        palette = np.vstack([palette] + [s[0][None] for s in semi])
    if bg is not None:
        # border-connected bg is backdrop; enclosed bg is a shape
        enclosed = (lab == -1) & ~border_connected(lab == -1)
        if enclosed.any() and len(np.unique(lab[lab >= 0])) > 1:
            palette = np.vstack([palette, bg])
            alpha.append(255.0)
            lab[enclosed] = len(palette) - 1
    areas = [(lab == k).sum() for k in range(len(palette))]
    order = [k for k in np.argsort(areas)[::-1] if areas[k] > 0]
    cap = max(MAX_COLORS, n_colors or 0)  # --colors can exceed the cap
    if len(order) > cap:  # merge extras into the nearest kept color
        kept, dropped = order[:cap], order[cap:]
        for k in dropped:
            near = kept[int(np.argmin([np.linalg.norm(palette[k] - palette[j]) for j in kept]))]
            lab[lab == k] = near
        order = kept
    if len(order) >= cap and not n_colors:  # hitting the cap means not flat
        warn = f"{cap}+ colors: gradients or shading, approximated with flat bands"
    order = [k for k in order if alpha[k] < 250] + [k for k in order if alpha[k] >= 250]  # see-through layers go underneath
    if keep_bg and bg_color is not None:  # kept background goes at the bottom
        b = int(np.argmin([np.linalg.norm(c - bg_color) for c in palette]))
        order = [b] + [k for k in order if k != b]

    w, h = img.size
    decimals = max(0, int(np.ceil(np.log10(GRID / max(w, h)))))
    # mono: one color, maybe at several opacities
    mono = all(np.linalg.norm(palette[k] - palette[order[0]]) < MERGE_DIST for k in order)
    speck = SPECK_SMALL if max(w, h) <= SMALL_SIDE else SPECK
    owner = None
    if by_color:  # one path per color, each extended under later solid colors so no gaps
        oid = None
        layers = [(k, (0, 0), (lab == k) | np.isin(lab, [j for j in order[i + 1:] if alpha[j] >= 250]), None)
                  for i, k in enumerate(order)]
    elif plan is not None:
        oid, layers, owner, guessed = planned(lab, order, alpha, max(2, round(scale)), scale * scale * speck, plan, scale, drop)
        layers = _merge_same(layers, owner)
    else:
        oid, layers = objects(lab, order, alpha, max(2, round(scale)), scale * scale * speck)
    # ids: l1, l2, ... or, with a plan, the object names (a group when an object has several colors)
    used, ids = set(), []
    if owner is None:
        ids = [None if by_color else f"l{n}" for n in range(1, len(layers) + 1)]
        runs = [[n] for n in range(len(layers))]
    else:
        runs = []
        for n, (_, _, _, i) in enumerate(layers):
            if runs and owner[layers[runs[-1][0]][3]] == owner[i]:
                runs[-1].append(n)
            else:
                runs.append([n])
        ids = [None] * len(layers)
        names = []
        group_ids = {g: _slug(g, used) for g in dict.fromkeys(item.get("group") for item in plan) if g}
        for run in runs:
            o = owner[layers[run[0]][3]]
            names.append(_slug(plan[o].get("name") if o >= 0 else "unplanned", used))
            for k, n in enumerate(run):
                ids[n] = names[-1] if len(run) == 1 else _slug(f"{names[-1]}-{k + 1}", used)
    paths, nodes = [], 0
    for n_layer, (k, origin, mask, _) in enumerate(layers):
        d, n = trace(mask, scale, decimals, speck, origin)
        nodes += n
        fill = "currentColor" if mono and not design and is_dark_neutral(palette[k]) else hexc(palette[k])
        op = f' fill-opacity="{num(alpha[k] / 255, 2)}"' if alpha[k] < 250 else ""
        lid = f' id="{ids[n_layer]}"' if ids[n_layer] else ""
        paths.append(f'<path{lid} fill="{fill}"{op} fill-rule="evenodd" d="{d}"/>')
    if owner is not None:  # wrap multi-color objects, then plan groups, in <g>
        objs, group_of = [], []
        for run, name in zip(runs, names):
            body = "".join(paths[n] for n in run)
            objs.append(body if len(run) == 1 else f'<g id="{name}">{body}</g>')
            o = owner[layers[run[0]][3]]
            group_of.append(plan[o].get("group") if o >= 0 else None)
        paths, seen = [], set()
        for g, members in _runs_by(group_of, objs):
            gid = group_ids[g] if g and g not in seen else _slug(g, used) if g else None
            seen.add(g)
            paths.append("".join(members) if not g else f'<g id="{gid}">{"".join(members)}</g>')

    size = f' width="{w}" height="{h}"' if design else ""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"{size}>{"".join(paths)}</svg>\n'
    Path(dst).write_text(svg)

    # gray backdrop for transparent inputs exposes holes
    backdrop = tuple(int(v) for v in bg_color) if bg_color is not None else (128, 128, 128)
    check = verify_note(img, svg, dst, preview, backdrop)
    if oid is not None and preview:
        map_path = Path(tempfile.gettempdir()) / "rasterless-previews" / (Path(dst).stem + ".layers.png")
        num_of = np.zeros(oid.max() + 2, np.int32)  # visible object per pixel -> map number
        if owner is None:
            for n, (_, _, _, i) in enumerate(layers, 1):
                num_of[i + 1] = n
            labels = ids
        else:
            for n, run in enumerate(runs, 1):
                for m in run:
                    num_of[layers[m][3] + 1] = n
            labels = names
        marks = []
        if owner is not None:
            for r in guessed:
                m = np.pad(oid == r, 1)
                if m.any():
                    y, x = np.unravel_index(ndimage.distance_transform_edt(m).argmax(), m.shape)
                    marks.append((y - 1, x - 1))
        layer_map(num_of[oid + 1], labels, map_path, marks)
        check += f", layer map {map_path}"
    kind = "mono" if mono else f"{len(order)} colors"
    if owner is not None:
        kind += f", {len(runs)} objects, {len(layers)} paths"
        if guessed:
            kind += f", {len(guessed)} parts not in the plan (marked ? on the layer map)"
    elif not by_color:
        kind += f", {len(layers)} layer" + "s" * (len(layers) != 1)
    cols = " ".join(hexc(palette[k]) + (f"@{alpha[k] / 255:.0%}" if alpha[k] < 250 else "") for k in order)
    print(f"{dst}: {kind} [{cols}], {nodes} segments, "
          f"{len(svg.encode()) / 1024:.1f} KB, {check}" + (f"  WARNING: {warn}" if warn else ""))


def _merge_same(layers, owner):
    """One path for neighboring parts of one object in one color (both sides of the hair)."""
    out = []
    for k, (y0, x0), m, i in layers:
        if out and out[-1][0] == k and owner[out[-1][3]] == owner[i]:
            _, (py, px), pm, pi = out[-1]
            ty, tx = min(py, y0), min(px, x0)
            big = np.zeros((max(py + pm.shape[0], y0 + m.shape[0]) - ty, max(px + pm.shape[1], x0 + m.shape[1]) - tx), bool)
            big[py - ty:py - ty + pm.shape[0], px - tx:px - tx + pm.shape[1]] |= pm
            big[y0 - ty:y0 - ty + m.shape[0], x0 - tx:x0 - tx + m.shape[1]] |= m
            out[-1] = (k, (ty, tx), big, pi)
        else:
            out.append((k, (y0, x0), m, i))
    return out


def _runs_by(keys, items):
    """Consecutive items that share a key, as (key, [items])."""
    out = []
    for k, it in zip(keys, items):
        if out and out[-1][0] == k:
            out[-1][1].append(it)
        else:
            out.append((k, [it]))
    return out


def verify_note(img, svg, dst, preview, backdrop, fallback=True):
    """Check, save the preview, return the report text.

    Without resvg-py (web sandboxes often lack it and have no network), our own flat SVGs are drawn
    by render_simple; shaded SVGs use filters it cannot draw, so they pass fallback=False.
    """
    if resvg_py is None and not fallback:
        return "not verified (install resvg-py for the check and preview)"
    mismatch, pv = verify(img, svg, preview, backdrop)
    note = f"mismatch {mismatch:.2%}" + (" (built-in renderer)" if resvg_py is None else "")
    if preview:
        pv_path = Path(tempfile.gettempdir()) / "rasterless-previews" / (Path(dst).stem + ".preview.png")
        pv_path.parent.mkdir(exist_ok=True)
        pv.save(pv_path)
        note += f", preview {pv_path}"
    return note


NUMBER = re.compile(r"[mlcz]|-?(?:\d+(?:\.\d*)?|\.\d+)", re.I)


def render_simple(svg, w, h, ss=4):
    """Draw the flat SVGs this script writes (paths, fills, fill-opacity, even-odd) with Pillow alone."""
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    f = w * ss / vb[2]
    out = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    for attrs in re.findall(r"<path\b([^>]*)/>", svg):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        fill = "#000000" if a.get("fill", "#000") == "currentColor" else a.get("fill", "#000")
        if fill == "none":
            continue
        ink = np.zeros((h * ss, w * ss), bool)
        for poly in _subpaths(a.get("d", "")):
            if len(poly) > 2:
                im = Image.new("1", (w * ss, h * ss))
                ImageDraw.Draw(im).polygon([((x - vb[0]) * f, (y - vb[1]) * f) for x, y in poly], fill=1)
                ink ^= np.asarray(im)  # even-odd: overlapping subpaths cancel
        rgb = Image.new("RGBA", out.size, fill)
        rgb.putalpha(Image.fromarray((ink * 255 * float(a.get("fill-opacity", 1))).astype(np.uint8)))
        out.alpha_composite(rgb)
    return out.resize((w, h), Image.LANCZOS)


def _subpaths(d):
    """Path data (m, l, c, z, as serialize writes them, relative) as lists of absolute points."""
    tok = NUMBER.findall(d)
    polys, cur, start, i, cmd = [], (0.0, 0.0), (0.0, 0.0), 0, None
    while i < len(tok):
        if tok[i] in "mlczMLCZ" and len(tok[i]) == 1:
            cmd = tok[i]
            i += 1
            if cmd in "zZ":
                cur = start
                continue
        if cmd in "mM":
            cur = (cur[0] + float(tok[i]), cur[1] + float(tok[i + 1])) if cmd == "m" else (float(tok[i]), float(tok[i + 1]))
            start = cur
            polys.append([cur])
            cmd = "l" if cmd == "m" else "L"  # pairs after a move are lines
            i += 2
        elif cmd in "lL":
            cur = (cur[0] + float(tok[i]), cur[1] + float(tok[i + 1])) if cmd == "l" else (float(tok[i]), float(tok[i + 1]))
            polys[-1].append(cur)
            i += 2
        elif cmd in "cC":
            v = [float(t) for t in tok[i:i + 6]]
            p0 = cur
            p1, p2, p3 = [(cur[0] + v[k], cur[1] + v[k + 1]) if cmd == "c" else (v[k], v[k + 1]) for k in (0, 2, 4)]
            for t in np.linspace(0, 1, 13)[1:]:  # flatten the curve
                u = 1 - t
                polys[-1].append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                                  u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
            cur = p3
            i += 6
        else:
            i += 1
    return polys


def verify(img, svg, want_preview, backdrop):
    """Render the SVG back and count visible misses."""
    w, h = img.size
    if resvg_py is not None:
        out = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h)))).convert("RGBA")
    else:
        out = render_simple(svg, w, h)
    white = Image.new("RGBA", (w, h), backdrop + (255,))
    a = np.asarray(Image.alpha_composite(white, img)).astype(np.int16)[..., :3]
    b = np.asarray(Image.alpha_composite(white, out)).astype(np.int16)[..., :3]
    bad = np.abs(a - b).max(-1) > 64
    # ignore the 1px anti-aliasing fringe
    core = bad & (np.roll(bad, 1, 0) | np.roll(bad, -1, 0)) & (np.roll(bad, 1, 1) | np.roll(bad, -1, 1))
    pv = None
    if want_preview:
        diff = np.asarray(Image.alpha_composite(white, img).convert("L").convert("RGB")).copy()
        diff = (diff * 0.35 + 165).astype(np.uint8)
        diff[core] = (230, 30, 30)
        tiles = [Image.alpha_composite(white, img).convert("RGB"), Image.alpha_composite(white, out).convert("RGB"),
                 Image.fromarray(diff)]
        t = 320
        pv = Image.new("RGB", (t * 3 + 16, t), "#888")
        for i, tile in enumerate(tiles):
            pv.paste(tile.resize((t, round(t * h / w)), Image.NEAREST if w < t else Image.LANCZOS), (i * (t + 8), 0))
    return core.mean(), pv


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out")
    ap.add_argument("--colors", type=int)
    ap.add_argument("--design", action="store_true")
    ap.add_argument("--keep-bg", action="store_true")
    ap.add_argument("--by-color", action="store_true")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--objects", metavar="PLAN.json")
    ap.add_argument("--grid", action="store_true")
    args = ap.parse_args()
    if args.grid:  # step 1 of the plan flow: the input on a coordinate grid, nothing converted
        for f in args.inputs:
            img = load(f)[0]
            g = Path(tempfile.gettempdir()) / "rasterless-previews" / (Path(f).stem + ".grid.png")
            grid_image(img, g)
            print(f"{f}: {img.width}x{img.height} px, grid {g}")
        return
    plan, drop = None, []
    if args.objects:
        if ndimage is None:
            sys.exit("--objects needs scipy (pip install scipy)")
        doc = json.loads(Path(args.objects).read_text())
        plan, drop = (doc["objects"], doc.get("drop", [])) if isinstance(doc, dict) else (doc, [])
    if not args.by_color and ndimage is None:
        print("scipy not installed: writing one path per color (pip install scipy for object layers)", file=sys.stderr)
    run_batch(args, lambda f, dst: convert(f, dst, args.colors, args.design, args.keep_bg, args.preview,
                                           args.by_color or ndimage is None, plan, drop))


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def run_batch(args, convert_one):
    """Convert each input, a folder counts as its images; a failed file doesn't stop the rest."""
    inputs = [str(p) for f in args.inputs for p in
              (sorted(q for q in Path(f).iterdir() if q.suffix.lower() in IMAGE_EXTS) if Path(f).is_dir() else [Path(f)])]
    out_dir = None
    if args.out and (len(inputs) > 1 or Path(args.out).is_dir() or args.out.endswith("/")):
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
    used, failed = set(), 0
    for f in inputs:
        if out_dir:  # same stem twice: add the extension
            name = Path(f).stem if Path(f).stem not in used else f"{Path(f).stem}-{Path(f).suffix.lstrip('.')}"
            used.add(name)
            dst = out_dir / (name + ".svg")
        else:
            dst = args.out or Path(f).with_suffix(".svg")
        try:
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            convert_one(f, dst)
        except Exception as e:
            failed += 1
            print(f"{f}: failed, {type(e).__name__}: {e}", file=sys.stderr)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
