"""Annotated attack blueprint: defenses, ranges, coverage heat, entry, spells, numbered steps."""
import cv2
import numpy as np

from .gamedata import DEF, N, SPELLS
from .scout import DEPLOY as SIDES

SPELL_COLORS = {"freeze": (255, 220, 120), "rage": (200, 60, 200), "healing": (80, 230, 255),
                "poison": (60, 200, 120), "lightning": (60, 220, 255), "earthquake": (40, 120, 200)}


def _poly(img, pts, color, thick=1, fill_alpha=0.0):
    p = np.array(pts, dtype=np.int32)
    if fill_alpha:
        ov = img.copy()
        cv2.fillPoly(ov, [p], color)
        cv2.addWeighted(ov, fill_alpha, img, 1 - fill_alpha, 0, img)
    cv2.polylines(img, [p], True, color, thick, cv2.LINE_AA)


def heat(img, grid, coverage, color=(0, 0, 255), alpha=0.35):
    if coverage is None or coverage.max() <= 0:
        return
    ov = img.copy()
    m = coverage.max()
    for u in range(N):
        for v in range(N):
            c = coverage[u, v]
            if c <= 0:
                continue
            pts = [grid.to_px(u, v), grid.to_px(u + 1, v), grid.to_px(u + 1, v + 1), grid.to_px(u, v + 1)]
            k = c / m
            col = tuple(int(x * k) for x in color)
            cv2.fillPoly(ov, [np.array(pts, dtype=np.int32)], col)
    cv2.addWeighted(ov, alpha, img, 1, 0, img)


def label(img, text, xy, color=(255, 255, 255), scale=0.45):
    x, y = int(xy[0]), int(xy[1])
    cv2.putText(img, text, (x + 1, y + 1), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def blueprint(img_bgr, grid, buildings, scout=None, plan=None, coverage=None, show_ranges=True):
    img = img_bgr.copy()
    corners = [grid.to_px(0, 0), grid.to_px(N, 0), grid.to_px(N, N), grid.to_px(0, N)]
    _poly(img, corners, (255, 255, 255), 1)
    if coverage is not None:
        heat(img, grid, coverage)
    for b in buildings:
        d = DEF[b["type"]]
        col = tuple(int(c) for c in d["color"])
        cx, cy = grid.to_px(b["u"], b["v"])
        if show_ranges and d["max"] > 0 and d["max"] < 30 and d["priority"] >= 4:
            _poly(img, grid.ring(b["u"], b["v"], d["max"]), col, 1)
            if d["min"] > 0:
                _poly(img, grid.ring(b["u"], b["v"], d["min"]), col, 1)
        cv2.circle(img, (int(cx), int(cy)), 6, col, -1, cv2.LINE_AA)
        label(img, b["id"], (cx + 7, cy - 4), (255, 255, 255), 0.4)
    if scout:
        for z in scout.get("risk_zones", []):
            x, y = grid.to_px(z["u"], z["v"])
            cv2.drawMarker(img, (int(x), int(y)), (0, 0, 255), cv2.MARKER_TILTED_CROSS, 12, 2)
    if plan:
        su, sv = SIDES.get(plan.get("entry_side"), (0, 0))
        cu, cv_ = scout["core"] if scout else (N / 2, N / 2)
        a, b = grid.to_px(su, sv), grid.to_px(cu, cv_)
        cv2.arrowedLine(img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (0, 255, 0), 4, cv2.LINE_AA, tipLength=0.06)
        lx, ly = a[0] + (b[0] - a[0]) * 0.12, a[1] + (b[1] - a[1]) * 0.12
        label(img, "DROP HERE", (lx - 40, ly - 14), (0, 255, 0), 0.55)
        placed = []
        for st in plan.get("steps", []):
            x, y = grid.to_px(st["target_u"], st["target_v"])
            k = sum(1 for (px, py) in placed if abs(px - x) < 20 and abs(py - y) < 20)
            placed.append((x, y))
            x, y = x - 24 * k, y
            if st["action"] == "spell" and st["unit"] in SPELLS and k == 0:
                col = SPELL_COLORS.get(st["unit"], (255, 255, 255))
                _poly(img, grid.ring(st["target_u"], st["target_v"], SPELLS[st["unit"]]["radius"]), col, 2, 0.25)
            cv2.circle(img, (int(x), int(y)), 11, (20, 20, 20), -1, cv2.LINE_AA)
            cv2.circle(img, (int(x), int(y)), 11, (0, 255, 255), 2, cv2.LINE_AA)
            label(img, str(st["order"]), (x - 5 if st["order"] < 10 else x - 9, y + 5), (0, 255, 255), 0.5)
    return img


def blank_base(size=900):
    """A plain diamond board for demos/tests when no screenshot is loaded."""
    img = np.full((size, size, 3), (40, 90, 40), np.uint8)
    pts = np.array([(size // 2, 40), (size - 40, size // 2), (size // 2, size - 40), (40, size // 2)], np.int32)
    cv2.fillPoly(img, [pts], (60, 140, 60))
    return img, [tuple(p) for p in pts]
