"""Accuracy sweep for the map maths: known bases -> simulated vision output -> calibrate -> tiles.
Reports how far tags land from the truth across hundreds of combinations."""
import itertools, json, random, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from wr import autocal, vision_tagger
from wr.gamedata import DEF, N
from wr.geometry import MapGrid

BASE = json.loads((Path(__file__).resolve().parents[2] / "data" / "sample_base.json").read_text())["buildings"]
R = 0.74
rows = []
rnd = random.Random(7)
combos = itertools.product(
    [(848, 384), (1280, 720), (1920, 886), (2560, 1440), (1024, 768)],   # screen sizes / aspect ratios
    [0.55, 0.75, 0.95],          # how much of the screen width the village fills
    ["full", "top_cut", "bottom_cut"],
    [0.35, 0.6, 1.0],            # how tight the AI's boxes are (1 = exact)
    [True, False],               # village box returned?
    [True, False],               # town hall detected?
)
for (W, H), fill, cut, tight, has_village, has_th in combos:
    tw = W * fill / N                                   # true screen width of one tile
    cx = W / 2
    top_y = {"full": H / 2 - N * tw * R / 2, "top_cut": -0.18 * N * tw * R, "bottom_cut": H - 0.8 * N * tw * R}[cut]
    true = MapGrid((cx, top_y), (cx + N * tw / 2, top_y + N * tw * R / 2), (cx, top_y + N * tw * R), (cx - N * tw / 2, top_y + N * tw * R / 2))
    blds = [b for b in BASE if b["type"] in vision_tagger.SCANNED and (has_th or b["type"] != "town_hall")]
    dets, keep = [], []
    for b in blds:
        x, y = true.to_px(b["u"], b["v"])
        if not (0 <= x <= W and 0 <= y <= H):
            continue                                    # off screen: the AI can't see it
        x += rnd.gauss(0, tw * 0.35); y += rnd.gauss(0, tw * 0.35)   # AI position noise
        s = DEF[b["type"]]["size"] * tw * tight
        dets.append({"type": b["type"], "cx": x, "cy": y, "w": s, "h": s * R, "verified": True, "votes": 1})
        keep.append(b)
    if len(dets) < 3:
        continue
    village = None
    if has_village:
        xs = [true.to_px(u, v)[0] for u, v in ((1.5, 42.5), (42.5, 1.5))]
        ys = [true.to_px(u, v)[1] for u, v in ((1.5, 1.5), (42.5, 42.5))]
        village = [max(0, min(xs)), max(0, min(ys)), min(W, max(xs)), min(H, max(ys))]
    img = np.zeros((H, W, 3), np.uint8)
    grid, info = autocal.calibrate(img, dets, village)
    if grid is None:
        rows.append(dict(case=(W, fill, cut, tight, has_village, has_th), err=99, inside=0)); continue
    errs, inside = [], 0
    for d, b in zip(dets, keep):
        u, v = grid.to_tile(d["cx"], d["cy"])
        errs.append(((u - b["u"]) ** 2 + (v - b["v"]) ** 2) ** .5)
        inside += (-0.5 <= u <= 44.5 and -0.5 <= v <= 44.5)
    rows.append(dict(case=(W, fill, cut, tight, has_village, has_th), err=float(np.mean(errs)), worst=float(np.max(errs)),
                     inside=inside / len(dets), src=info["source"]))

errs = np.array([r["err"] for r in rows])
print(f"{len(rows)} combinations | mean tag error {errs.mean():.2f} tiles | median {np.median(errs):.2f} | "
      f"<=2 tiles in {np.mean(errs <= 2):.0%} | <=3 tiles in {np.mean(errs <= 3):.0%}")
for key, name in [(4, "village box"), (3, "box tightness"), (2, "view"), (1, "fill"), (5, "town hall seen")]:
    g = {}
    for r in rows:
        g.setdefault(r["case"][key], []).append(r["err"])
    print(f"  by {name:13s}: " + ", ".join(f"{k}={np.mean(v):.2f}" for k, v in g.items()))
for vb in (True, False):
    g = {}
    for r in rows:
        if r["case"][4] == vb:
            g.setdefault(r["case"][3], []).append(r["err"])
    print(f"  village box={vb}, by tightness: " + ", ".join(f"{k}={np.mean(v):.2f}" for k, v in g.items()))
# noise floor: the same AI position noise measured through the TRUE grid (no calibration error at all)
floor = []
for _ in range(2000):
    du, dv = rnd.gauss(0, .35), rnd.gauss(0, .35)          # px noise in tile-width units
    # px -> tile: u = x/tw + y/(tw R), v = -x/tw + y/(tw R)  (scaled by 1/2 * 2)
    u, v = du + dv / R, -du + dv / R
    floor.append((u * u + v * v) ** .5 / 2 * 2 / 2 ** .5 * 2 ** .5 / 2 * 2)
print(f"  noise floor (perfect calibration, same AI noise): {np.mean(floor):.2f} tiles")
bad = sorted(rows, key=lambda r: -r["err"])[:8]
print("worst cases (W, fill, view, tightness, village box, TH):")
for r in bad:
    print(f"  {r['case']}  error {r['err']:.1f} tiles, inside {r.get('inside', 0):.0%}, from {r.get('src')}")
