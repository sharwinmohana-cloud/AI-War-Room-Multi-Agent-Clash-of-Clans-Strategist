"""Scout Agent: everything here is computed, not guessed.
Input: tagged buildings in tile coords. Output: coverage grids, threats, entry-side ranking, risk zones."""
import math

import numpy as np

from .gamedata import DEF, N
from .geometry import dist

# Where troops are actually DROPPED: the border strip just outside the 44x44 build area. Nothing can be built
# there, so it is always outside every building's red no-deploy zone (VERIFY in game: drop on the grass edge).
DEPLOY = {
    "top": (-1.5, -1.5), "top_right": (22, -1.5), "right": (45.5, -1.5), "bottom_right": (45.5, 22),
    "bottom": (45.5, 45.5), "bottom_left": (22, 45.5), "left": (-1.5, 45.5), "top_left": (-1.5, 22),
}
BORDER = 3  # the deploy strip extends this many tiles outside the build area


def red_zone_clearance(p, buildings):
    """Tiles between point p and the nearest building's no-deploy zone (footprint + 1 tile). < 0 = illegal."""
    best = 99.0
    for b in buildings:
        half = DEF[b["type"]]["size"] / 2 + 1.0
        gap = max(abs(p[0] - b["u"]), abs(p[1] - b["v"])) - half   # square footprint in tile space
        best = min(best, gap)
    return best


def is_legal_drop(p, buildings):
    on_map = -BORDER <= p[0] <= N + BORDER and -BORDER <= p[1] <= N + BORDER
    outside_build_area = not (0 <= p[0] <= N and 0 <= p[1] <= N)
    return on_map and (outside_build_area or red_zone_clearance(p, buildings) >= 0.5)


SIDES = {  # entry points on the map edge (tile coords), as seen on screen
    "top": (2, 2), "top_right": (22, 1), "right": (42, 2), "bottom_right": (43, 22),
    "bottom": (42, 42), "bottom_left": (22, 43), "left": (2, 42), "top_left": (1, 22),
}


def _covers(b, tile, kind):
    d = DEF[b["type"]]
    if d["targets"] not in (kind, "both") or d["max"] <= 0:
        return False
    r = dist((b["u"], b["v"]), tile)
    return d["min"] <= r <= d["max"]


def coverage(buildings, kind):
    """kind = 'ground' | 'air'. Returns N x N grid of (priority-weighted) defense count covering each tile."""
    g = np.zeros((N, N))
    for b in buildings:
        d = DEF[b["type"]]
        if d["targets"] not in (kind, "both") or d["max"] <= 0 or b["type"] == "clan_castle":
            continue
        uu, vv = np.meshgrid(np.arange(N) + 0.5, np.arange(N) + 0.5, indexing="ij")
        r = np.hypot(uu - b["u"], vv - b["v"])
        g += ((r >= d["min"]) & (r <= d["max"])) * d["priority"]
    return g


def _path_cost(grid, start, goal, samples=40):
    cost = 0.0
    for k in range(samples):
        t = k / (samples - 1)
        u = start[0] + t * (goal[0] - start[0])
        v = start[1] + t * (goal[1] - start[1])
        cost += grid[min(N - 1, max(0, int(u))), min(N - 1, max(0, int(v)))]
    return cost / samples


def core(buildings):
    th = [b for b in buildings if b["type"] == "town_hall"]
    if th:
        return th[0]["u"], th[0]["v"]
    if buildings:
        return (float(np.mean([b["u"] for b in buildings])), float(np.mean([b["v"] for b in buildings])))
    return N / 2, N / 2


def rank_entries(grid, goal):
    return sorted(((s, round(_path_cost(grid, p, goal), 2)) for s, p in SIDES.items()), key=lambda x: x[1])


def risk_zones(buildings, limit=6):
    """Heuristic trap-risk pockets: untagged tiles inside the base close to 2+ high-priority defenses."""
    occupied = set()
    for b in buildings:
        s = DEF[b["type"]]["size"] / 2
        for du in np.arange(-s, s, 1):
            for dv in np.arange(-s, s, 1):
                occupied.add((int(b["u"] + du), int(b["v"] + dv)))
    key = [b for b in buildings if DEF[b["type"]]["priority"] >= 4 and b["type"] != "town_hall"]
    zones = []
    for u in range(N):
        for v in range(N):
            if (u, v) in occupied:
                continue
            near = [b for b in key if dist((b["u"], b["v"]), (u + 0.5, v + 0.5)) <= 3]
            if len(near) >= 2:
                zones.append({"u": u + 0.5, "v": v + 0.5, "near": sorted({b["id"] for b in near})})
    # keep spread-out zones
    picked = []
    for z in zones:
        if all(dist((z["u"], z["v"]), (p["u"], p["v"])) > 3 for p in picked):
            picked.append(z)
        if len(picked) >= limit:
            break
    return picked


def analyse(buildings):
    ground, air = coverage(buildings, "ground"), coverage(buildings, "air")
    goal = core(buildings)
    cc = [b for b in buildings if b["type"] == "clan_castle"]
    threats = sorted([b for b in buildings if DEF[b["type"]]["priority"] >= 4 and b["type"] != "town_hall"],
                     key=lambda b: -DEF[b["type"]]["priority"])
    report = {
        "core": goal,
        "counts": {t: sum(1 for b in buildings if b["type"] == t) for t in sorted({b["type"] for b in buildings})},
        "key_threats": [{"id": b["id"], "type": b["type"], "u": round(b["u"], 1), "v": round(b["v"], 1),
                         "range": [DEF[b["type"]]["min"], DEF[b["type"]]["max"]], "targets": DEF[b["type"]]["targets"]}
                        for b in threats],
        "ground_entries": rank_entries(ground, goal),
        "air_entries": rank_entries(air, goal),
        "clan_castle": ({"id": cc[0]["id"], "u": cc[0]["u"], "v": cc[0]["v"], "radius": DEF["clan_castle"]["max"],
                         "reachable_from_edge": min(dist((cc[0]["u"], cc[0]["v"]), p) for p in SIDES.values())
                         <= DEF["clan_castle"]["max"]} if cc else None),
        "risk_zones": risk_zones(buildings),
        "max_ground_coverage": float(ground.max()) if buildings else 0.0,
        "max_air_coverage": float(air.max()) if buildings else 0.0,
    }
    return report, ground, air


def summary_text(rep):
    lines = [f"Core (Town Hall) at tile {tuple(round(c, 1) for c in rep['core'])}."]
    lines.append("Defense counts: " + ", ".join(f"{k} x{v}" for k, v in rep["counts"].items()) + ".")
    if rep["key_threats"]:
        lines.append("Key threats: " + "; ".join(f"{t['id']} ({t['type']}) at ({t['u']},{t['v']})"
                                                for t in rep["key_threats"]) + ".")
    lines.append(f"Weakest ground entry: {rep['ground_entries'][0][0]} (cost {rep['ground_entries'][0][1]}); "
                 f"strongest: {rep['ground_entries'][-1][0]}.")
    lines.append(f"Weakest air entry: {rep['air_entries'][0][0]}.")
    cc = rep["clan_castle"]
    if cc:
        lines.append(f"Clan Castle {cc['id']} radius {cc['radius']} tiles; "
                     f"{'can' if cc['reachable_from_edge'] else 'cannot'} be lured from the edge.")
    if rep["risk_zones"]:
        lines.append(f"{len(rep['risk_zones'])} suspected trap pockets near key defenses (heuristic).")
    return " ".join(lines)
