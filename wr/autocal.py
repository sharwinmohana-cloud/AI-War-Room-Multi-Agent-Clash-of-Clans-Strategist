"""Automatic map calibration - no corner clicks.
- Isometric angle: measured from wall lines (Hough). CoC is ~36.5 deg (ratio ~0.74); fallback 0.74.
- Scale: Town Hall is 4x4 tiles, so its on-screen width = 4 tile-widths (fallback: 3x3 defenses).
- Origin: defenses are centred in the 44x44 map (midpoint of their extent = tile 22, 22).
Accuracy is good enough for ranges/coverage; the user can still fine-tune corners manually."""
import math

import cv2
import numpy as np

from .gamedata import DEF, N
from .geometry import MapGrid

DEFAULT_R = 0.74


def iso_ratio(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    e = cv2.Canny(g, 60, 160)
    L = cv2.HoughLinesP(e, 1, np.pi / 360, 60, minLineLength=max(30, img.shape[1] // 12), maxLineGap=6)
    angs = []
    if L is not None:
        for x1, y1, x2, y2 in L.reshape(-1, 4):
            a = abs(math.degrees(math.atan2(y2 - y1, x2 - x1)))
            a = min(a, 180 - a)
            if 25 < a < 48:
                angs.append(a)
    if len(angs) < 5:
        return DEFAULT_R
    return math.tan(math.radians(float(np.median(angs))))


def tile_width(dets):
    """Screen width of one tile's diamond, from building bounding-box widths. Vision boxes tend to be TIGHT
    (too small), so take the larger of the Town Hall estimate and the median over all key buildings."""
    ests = [d["w"] / DEF[d["type"]]["size"] for d in dets if DEF[d["type"]]["size"] >= 2 and d["w"] > 0]
    th = [d["w"] / DEF["town_hall"]["size"] for d in dets if d["type"] == "town_hall"]
    cand = ([float(np.median(ests))] if ests else []) + th
    return max(cand) if cand else None


VILLAGE_TILES = 41.0   # buildings occupy ~41 of the 44 tiles across a typical war base


def from_village(img, box, r, dets=None):
    """Grid from the vision model's box around the whole village (much more stable than one building).
    Width -> scale. Vertical centre: from the box if the whole village is visible; otherwise (top cut off, or the
    bottom hidden by the troop bar) from the middle of the detected key defenses, which sit around the core."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = box
    D = (x1 - x0) * N / VILLAGE_TILES            # screen width of the full 44-tile diamond
    H = D * r
    visible_h = (y1 - y0) >= 0.85 * H
    cx = (x0 + x1) / 2
    if visible_h:
        cy = (y0 + y1) / 2 + 0.03 * H           # sprites stick up above their footprint
    elif dets and len(dets) >= 3:
        ys = [d["cy"] for d in dets]
        cy = (min(ys) + max(ys)) / 2
    elif y0 <= 0.03 * h and y1 < 0.97 * h:
        cy = y1 - H / 2
    else:
        cy = y0 + H / 2
    return MapGrid((cx, cy - H / 2), (cx + D / 2, cy), (cx, cy + H / 2), (cx - D / 2, cy)), D / N


def _grid_from_dets(dets, tw, r):
    half = tw / 2
    B = np.array([[half, -half], [r * half, r * half]])      # (u, v) tiles -> screen offset
    Binv = np.linalg.inv(B)
    uv = np.array([Binv @ np.array([d["cx"], d["cy"]]) for d in dets])
    centre_uv = (uv.min(0) + uv.max(0)) / 2
    origin = B @ (centre_uv - N / 2)                         # screen point of tile (0, 0)
    corner = lambda u, v: tuple(origin + B @ np.array([u, v]))  # noqa
    return MapGrid(corner(0, 0), corner(N, 0), corner(N, N), corner(0, N))


def _span(grid, dets):
    uvs = [grid.to_tile(d["cx"], d["cy"]) for d in dets]
    return max(max(u for u, _ in uvs) - min(u for u, _ in uvs), max(v for _, v in uvs) - min(v for _, v in uvs))


def _inside(grid, dets):
    if not dets:
        return 0.0
    ok = 0
    for d in dets:
        u, v = grid.to_tile(d["cx"], d["cy"])
        ok += (-1 <= u <= N + 1 and -1 <= v <= N + 1)
    return ok / len(dets)


def calibrate(img, dets, village=None):
    """dets: [{type, cx, cy, w, h}] in image pixels; village: [x0, y0, x1, y1] box of the whole village (optional).
    Returns (MapGrid, info) or (None, reason)."""
    r = iso_ratio(img)
    tw = tile_width(dets) if dets else None
    grid_v = None
    if village:
        grid_v, tw_v = from_village(img, village, r, dets)
        plausible = 0.25 * img.shape[1] < tw_v * N < 2.5 * img.shape[1]
        if not plausible:
            grid_v = None
    grid_d = None
    if tw and tw > 2 and len(dets) >= 3:
        grid_d = _grid_from_dets(dets, tw, r)
        span = _span(grid_d, dets)
        # physics check: a base is 44 tiles wide and its key defenses never span more than ~40 tiles.
        # Tight vision boxes (low-res video) make tiles too small -> span explodes. Rescale so it's ~34.
        if span > 40 or (span < 12 and len(dets) >= 6):
            tw = tw * span / 34.0
            grid_d = _grid_from_dets(dets, tw, r)
    if grid_v is None and grid_d is None:
        return None, "too few detections to calibrate" if len(dets) < 3 else "could not estimate tile size"
    grid, src = (grid_v, "village outline") if grid_v is not None else (grid_d, "building sizes")
    if grid_v is not None and grid_d is not None and _inside(grid_d, dets) > _inside(grid_v, dets) + 0.25:
        grid, src = grid_d, "building sizes"
    tpx = abs(grid.to_px(1, 0)[0] - grid.to_px(0, 0)[0]) * 2
    uvs = [grid.to_tile(d["cx"], d["cy"]) for d in dets] or [(22, 22)]
    span = max(max(u for u, _ in uvs) - min(u for u, _ in uvs), max(v for _, v in uvs) - min(v for _, v in uvs))
    return grid, {"ratio": round(r, 3), "tile_px": round(tpx, 1), "base_span_tiles": round(float(span), 1),
                  "source": src, "inside": round(_inside(grid, dets), 2)}
