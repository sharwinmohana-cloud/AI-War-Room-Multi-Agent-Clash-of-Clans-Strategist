"""Strategy Tournament: the War Room drafts one plan per army style, the Critic verifies each,
and a transparent score picks the winner. Deterministic and instant (no LLM needed)."""
from . import critic, memory, scout, tactician
from .gamedata import DATA, N, TROOPS
from .raid import SPEED

STYLES = {"hybrid": "Hog + Miner hybrid", "dragon_rider": "Dragon Rider air", "pekka_smash": "PEKKA + Bowler smash"}


def _score(plan, verdict, rep, best_cost):
    style = DATA["army_templates"].get(plan["_style"], {}).get("style", "ground")
    entries = dict(rep["air_entries"] if style == "air" else rep["ground_entries"])
    cost = float(entries.get(plan["entry_side"], best_cost))
    parts = []
    path = round(45 * best_cost / max(cost, 1e-6))
    parts.append(("Safest path in", path, 45))
    threats = [t["id"] for t in rep["key_threats"]]
    frozen = {s.get("target_id") for s in plan["steps"] if s["action"] == "spell" and s["unit"] == "freeze"}
    cover = round(25 * (len(frozen & set(threats)) / len(threats))) if threats else 25
    parts.append(("Key threats frozen", cover, 25))
    n_ad = rep["counts"].get("air_defense", 0)
    matchup = 20 - (max(0, n_ad - 2) * 4 if style == "air" else 0)
    c = rep["counts"]
    if plan["_style"] == "hybrid":      # hogs & miners hate splash traps and bomb towers
        matchup -= 2 * c.get("bomb_tower", 0) + 1 * c.get("wizard_tower", 0) // 2
    if plan["_style"] == "pekka_smash":  # slow tanks melt under many infernos / x-bows
        matchup -= 2 * max(0, c.get("inferno_tower", 0) - 1) + c.get("x_bow", 0)
    parts.append(("Matchup vs this base", max(0, matchup), 20))
    parts.append(("Clean plan (no warnings)", max(0, 10 - 3 * len(verdict["warnings"])), 10))
    total = sum(p[1] for p in parts) if verdict["ok"] else 0
    return total, parts


def _entry(rep, buildings, th, player, style, side, best_cost, label, L=None):
    plan = tactician.baseline_plan(rep, th, player, style, side)
    plan["_style"] = style
    critic.autofix_structure(plan, rep, buildings)
    if not plan.get("_fixed_army"):
        critic.autofix_spells(plan, rep, th, player)
    verdict = critic.review(plan, rep, buildings, th, player)
    score, parts = _score(plan, verdict, rep, float(best_cost))
    if L is not None:
        pts, why = memory.memory_points(L, plan)
        parts.append((f"Past raids ({why})", pts, 10))
        if verdict["ok"]:
            score = max(0, min(100, score + pts))
    lead = [a["unit"] for a in sorted(plan["army"], key=lambda a: -a["count"] * TROOPS[a["unit"]]["space"])[:2]]
    label = label or " + ".join(u.replace("_", " ").title() for u in lead) or STYLES[style]
    return {"style": f"{style}:{plan['entry_side']}", "label": label, "plan": plan, "verdict": verdict,
            "score": score, "parts": parts}


def run(buildings, th, player=None):
    rep, ground, air = scout.analyse(buildings)
    best_cost = min([c for _, c in rep["ground_entries"]] + [c for _, c in rep["air_entries"]])
    results = []
    try:
        L = memory.lessons(buildings)
    except Exception:  # noqa
        L = None
    f_army, _ = tactician.fixed_army(player)
    if f_army:   # army already trained: compare the 3 best ways in for THAT army
        flying = tactician.is_air(f_army)
        style = "dragon_rider" if flying else "hybrid"
        for side, _cost in (rep["air_entries"] if flying else rep["ground_entries"])[:3]:
            results.append(_entry(rep, buildings, th, player, style, side, best_cost,
                                  f"Your army from the {side.replace('_', ' ').upper()}", L))
    else:
        for style in STYLES:
            results.append(_entry(rep, buildings, th, player, style, None, best_cost, None, L))
    results.sort(key=lambda r: -r["score"])
    return {"results": results, "winner": results[0]["style"] if results[0]["score"] > 0 else None,
            "scout": rep, "ground": ground, "air": air, "lessons": memory.lesson_text(L) if L else ""}


# ------------------------------------------------------------------ Defend Mode
MOVABLE_MIN_PRIORITY = 3


def _weakest(buildings):
    rep, _, _ = scout.analyse(buildings)
    g, a = rep["ground_entries"][0], rep["air_entries"][0]
    return rep, g, a


def defend(buildings, max_moves=2):
    """Find the side an attacker will pick, then test moving defenses toward it and keep the moves that
    make the weakest side strongest. Every suggestion is re-scouted (verified), not guessed."""
    from .gamedata import DEF
    from .scout import SIDES
    base = [dict(b) for b in buildings if b.get("type") in DEF]
    rep, g0, a0 = _weakest(base)
    before = {"ground": (g0[0], float(g0[1])), "air": (a0[0], float(a0[1]))}
    moves, cur = [], base
    for _ in range(max_moves):
        rep, g, a = _weakest(cur)
        target_side = g[0]
        su, sv = SIDES[target_side]
        cu, cv = rep["core"]
        cands = []
        for f in (0.35, 0.5, 0.65):
            for off in (-3, 0, 3):
                u = su + (cu - su) * f + off * 0.7
                v = sv + (cv - sv) * f - off * 0.7
                if 3 <= u <= N - 3 and 3 <= v <= N - 3:
                    cands.append((round(u), round(v)))
        best = None
        score0 = min(float(g[1]), float(a[1]) * 0.8)
        for i, b in enumerate(cur):
            d = DEF[b["type"]]
            if b["type"] in ("town_hall", "clan_castle") or d["priority"] < MOVABLE_MIN_PRIORITY:
                continue
            for (u, v) in cands:
                if any(abs(o["u"] - u) < 3 and abs(o["v"] - v) < 3 for j, o in enumerate(cur) if j != i):
                    continue
                trial = [dict(o) for o in cur]
                trial[i]["u"], trial[i]["v"] = u, v
                _, g2, a2 = _weakest(trial)
                sc = min(float(g2[1]), float(a2[1]) * 0.8)
                if sc > score0 + 0.3 and (best is None or sc > best[0]):
                    best = (sc, i, (u, v), trial, g2, a2)
        if not best:
            break
        sc, i, (u, v), trial, g2, a2 = best
        moves.append({"id": cur[i]["id"], "type": cur[i]["type"], "from": (cur[i]["u"], cur[i]["v"]),
                      "to": (u, v), "side": target_side,
                      "ground_after": (g2[0], float(g2[1])), "air_after": (a2[0], float(a2[1]))})
        cur = trial
    rep_after, g_end, a_end = _weakest(cur)
    return {"before": before, "after": {"ground": (g_end[0], float(g_end[1])), "air": (a_end[0], float(a_end[1]))},
            "moves": moves, "buildings_after": cur, "scout": rep_after}
