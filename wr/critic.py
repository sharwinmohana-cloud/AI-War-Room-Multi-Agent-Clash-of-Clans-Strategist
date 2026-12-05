"""Critic Agent: deterministic checks on the Tactician's plan. Errors force a revision."""
from .gamedata import DEF, N, SPELLS, TROOPS, capacity
from .geometry import dist
from .scout import BORDER, DEPLOY, SIDES, is_legal_drop, red_zone_clearance


WIN_TROOPS = {"hog_rider", "miner", "dragon_rider", "electro_dragon", "dragon", "pekka", "bowler", "balloon",
              "yeti", "electro_titan", "root_rider", "lava_hound", "golem", "witch", "valkyrie", "headhunter"}


def review(plan, scout, buildings, th, player=None):
    errors, warnings = [], []
    cap = capacity(th)
    by_id = {b["id"]: b for b in buildings}

    # 1. units exist and are unlocked
    for a in plan.get("army", []):
        if a["unit"] not in TROOPS:
            errors.append(f"Unknown troop '{a['unit']}'.")
        elif player and a["unit"] not in player["troops"]:
            errors.append(f"Player has not unlocked '{a['unit']}'.")
        if a.get("count", 0) <= 0:
            errors.append(f"Troop '{a['unit']}' has count {a.get('count')}.")
    for s in plan.get("spells", []):
        if s["spell"] not in SPELLS:
            errors.append(f"Unknown spell '{s['spell']}'.")
        elif player and s["spell"] not in player["spells"]:
            errors.append(f"Player has not unlocked '{s['spell']}' spell.")

    # 1b. the user's own rules
    r = (player or {}).get("rules") or {}
    bt, bs, home = set(r.get("banned_troops") or []), set(r.get("banned_spells") or []), set(r.get("heroes_home") or [])
    for a in plan.get("army", []):
        if a["unit"] in bt:
            errors.append(f"Breaks your rule: no {a['unit'].replace('_', ' ')}.")
    for x in plan.get("spells", []):
        if x["spell"] in bs:
            errors.append(f"Breaks your rule: no {x['spell']} spell.")
    used_heroes = set(plan.get("heroes", [])) | {st_["unit"] for st_ in plan.get("steps", [])}
    for h in sorted(used_heroes & home):
        errors.append(f"Breaks your rule: {h.replace('_', ' ')} stays home.")

    # 1c. the tags themselves: more of a building than any base can have means the map is mis-tagged
    from .vision_tagger import MAX_COUNT
    seen = {}
    for b in buildings:
        seen[b["type"]] = seen.get(b["type"], 0) + 1
    for t, n in seen.items():
        if n > MAX_COUNT.get(t, 99):
            warnings.append(f"Tags look wrong: {n} {t.replace('_', ' ')}s tagged, but a base has at most "
                            f"{MAX_COUNT[t]}. Fix the tags before attacking.")

    # 2. capacity
    housing = sum(TROOPS[a["unit"]]["space"] * a["count"] for a in plan.get("army", []) if a["unit"] in TROOPS)
    sp = sum(SPELLS[s["spell"]]["space"] * s["count"] for s in plan.get("spells", []) if s["spell"] in SPELLS)
    if housing > cap["army"]:
        errors.append(f"Army uses {housing} housing space but capacity is {cap['army']}.")
    elif housing < 0.9 * cap["army"] and plan.get("_fixed_army"):
        warnings.append(f"Your army fills {housing}/{cap['army']} housing: train a full army if you can.")
    elif housing < 0.9 * cap["army"]:
        errors.append(f"Army only uses {housing}/{cap['army']} housing space. Fill the camps (>= {int(0.9 * cap['army'])}).")
    if sp > cap["spells"]:
        errors.append(f"Spells use {sp} space but capacity is {cap['spells']}.")

    # 3. heroes available (not upgrading)
    upgrading = set((player or {}).get("heroes_upgrading", []))
    for h in plan.get("heroes", []):
        if h in upgrading:
            errors.append(f"Hero '{h}' is upgrading and cannot attack.")
    for st_ in plan.get("steps", []):
        if st_.get("unit") in upgrading and st_.get("unit") not in plan.get("heroes", []):
            errors.append(f"Step {st_['order']}: deploys '{st_['unit']}', but that hero is upgrading and cannot attack.")

    # 4. steps consistent with army/spells, targets on the map, spells reach their target
    army_units = {a["unit"] for a in plan.get("army", [])} | set(plan.get("heroes", []))
    spell_counts = {s["spell"]: s["count"] for s in plan.get("spells", [])}
    used_spells = {}
    for st in plan.get("steps", []):
        u, v = st.get("target_u", -99), st.get("target_v", -99)
        lim = BORDER if st["action"] == "deploy" else 0
        if not (-lim <= u <= N + lim and -lim <= v <= N + lim):
            errors.append(f"Step {st['order']}: target ({u}, {v}) is off the map.")
        if st["action"] == "deploy" and st["unit"] not in army_units:
            errors.append(f"Step {st['order']}: deploys '{st['unit']}', which is not in the army.")
        if st["action"] == "spell":
            name = st["unit"]
            used_spells[name] = used_spells.get(name, 0) + 1
            if name not in spell_counts:
                errors.append(f"Step {st['order']}: casts '{name}', which is not in the spell list.")
            tid = st.get("target_id")
            if tid and tid in by_id and name in SPELLS:
                b = by_id[tid]
                gap = dist((u, v), (b["u"], b["v"]))
                if gap > SPELLS[name]["radius"]:
                    errors.append(f"Step {st['order']}: {name} lands {gap:.1f} tiles from {tid}, "
                                  f"outside its {SPELLS[name]['radius']}-tile radius. Place it at ({b['u']}, {b['v']}).")
    for name, n in used_spells.items():
        if n > spell_counts.get(name, 0):
            errors.append(f"Casts {name} {n} times but only brings {spell_counts.get(name, 0)}.")

    # 4b. in-game rule: troops/heroes can't be dropped inside any building's red zone (footprint + 1 tile)
    entry_pt = DEPLOY.get(plan.get("entry_side"))
    for st in plan.get("steps", []):
        if st["action"] != "deploy":
            continue
        p = (st.get("target_u", -99), st.get("target_v", -99))
        if not is_legal_drop(p, buildings):
            errors.append(f"Step {st['order']}: {st['unit']} at ({p[0]}, {p[1]}) is inside a building's red "
                          f"no-deploy zone, so the game won't allow it. Drop it on the border strip at {entry_pt}.")
        elif entry_pt and dist(p, entry_pt) > 14:
            warnings.append(f"Step {st['order']}: {st['unit']} deployed far from the {plan.get('entry_side')} entry.")

    # 4c. army quality: a win condition, and not mostly low-tier units at high TH
    WIN = WIN_TROOPS
    LOW = {"barbarian", "archer", "goblin", "giant", "minion"}
    if housing:
        win_share = sum(TROOPS[a["unit"]]["space"] * a["count"] for a in plan.get("army", [])
                        if a["unit"] in WIN) / housing
        low_share = sum(TROOPS[a["unit"]]["space"] * a["count"] for a in plan.get("army", [])
                        if a["unit"] in LOW) / housing
        if win_share < 0.4:
            errors.append(f"No clear win condition: only {win_share:.0%} of housing is a main attacking troop "
                          f"(e.g. {', '.join(sorted(WIN)[:6])}...).")
        if th >= 11 and low_share > 0.25:
            warnings.append(f"{low_share:.0%} of the army is low-tier troops at TH{th}.")

    # 5. entry side vs scout
    air_share = (sum(TROOPS[a["unit"]]["space"] * a["count"] for a in plan.get("army", [])
                     if TROOPS.get(a["unit"], {}).get("air")) / housing) if housing else 0
    entries = dict(scout["air_entries"] if air_share > 0.5 else scout["ground_entries"])
    side = plan.get("entry_side")
    if side not in SIDES:
        errors.append(f"Entry side '{side}' is not valid.")
    else:
        best = min(entries.values())
        if entries[side] > best * 1.5 + 0.5:
            warnings.append(f"Entry '{side}' faces {entries[side]:.1f} coverage vs {best:.1f} on the weakest side.")

    # 6. key threats left unanswered
    freezes = [st for st in plan.get("steps", []) if st["action"] == "spell" and st["unit"] == "freeze"]
    for st in plan.get("steps", []):
        if st["action"] == "spell" and st["unit"] == "poison" and st.get("target_id") in by_id \
                and by_id[st["target_id"]]["type"] != "clan_castle":
            warnings.append(f"Step {st['order']}: Poison only damages troops, not {st['target_id']}. "
                            f"Use it on the Clan Castle troops instead.")
    for t in scout["key_threats"]:
        if t["type"] in ("inferno_tower", "scattershot", "monolith") and \
                not any(dist((f["target_u"], f["target_v"]), (t["u"], t["v"])) <= SPELLS[f["unit"]]["radius"]
                        for f in freezes if f["unit"] in SPELLS):
            warnings.append(f"No freeze covers {t['id']} ({t['type']}).")
    if air_share > 0.5 and scout["counts"].get("air_defense", 0) >= 3 and \
            not any(st["unit"] in ("lightning", "earthquake") for st in plan.get("steps", [])):
        warnings.append("Air-heavy army but no Lightning/Earthquake on Air Defenses.")

    # 7. trap pockets on the path (heuristic)
    for z in scout.get("risk_zones", []):
        for st in plan.get("steps", []):
            if st["action"] == "deploy" and dist((st["target_u"], st["target_v"]), (z["u"], z["v"])) < 2:
                warnings.append(f"Step {st['order']} deploys next to a suspected trap pocket at ({z['u']}, {z['v']}).")

    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "housing": housing, "spell_space": sp, "air_share": round(air_share, 2)}


def autofix_spells(plan, scout, th, player=None):
    """Fill spare spell space with Freezes on uncovered key threats (Infernos, Scattershots, Monolith, Eagle).
    Returns a list of human-readable changes."""
    cap = capacity(th)["spells"]
    if player and "freeze" not in player.get("spells", {}):
        return []
    used = sum(SPELLS[s["spell"]]["space"] * s["count"] for s in plan.get("spells", []) if s["spell"] in SPELLS)
    order = {"inferno_tower": 0, "scattershot": 1, "monolith": 2, "eagle_artillery": 3}
    covered = lambda t: any(st["action"] == "spell" and st["unit"] == "freeze" and  # noqa
                            dist((st["target_u"], st["target_v"]), (t["u"], t["v"])) <= SPELLS[st["unit"]]["radius"]
                            for st in plan.get("steps", []))
    targets = sorted([t for t in scout["key_threats"] if t["type"] in order and not covered(t)],
                     key=lambda t: order[t["type"]])
    changes = []
    for t in targets:
        if used + SPELLS["freeze"]["space"] > cap:
            break
        used += SPELLS["freeze"]["space"]
        fr = next((s for s in plan["spells"] if s["spell"] == "freeze"), None)
        if fr:
            fr["count"] += 1
        else:
            plan["spells"].append({"spell": "freeze", "count": 1})
        plan["steps"].append({"order": len(plan["steps"]) + 1, "action": "spell", "unit": "freeze",
                              "target_u": t["u"], "target_v": t["v"], "target_id": t["id"],
                              "timing": "when troops reach its range", "reason": f"Auto-fix: neutralise {t['type']}"})
        changes.append(f"Freeze on {t['id']} ({t['type']})")
    return changes


def autofix_structure(plan, scout, buildings):
    """Deterministic repairs before review:
    - a hero ability with no deploy step -> insert the hero deploy at the entry, right before it
    - a spell with no target_id -> name the nearest key building inside its radius
    Returns human-readable changes."""
    from .gamedata import DATA
    changes = []
    steps = sorted(plan.get("steps", []), key=lambda st: st.get("order", 0))
    entry = DEPLOY.get(plan.get("entry_side"), (22, -1.5))
    heroes = set(DATA["heroes"])
    deployed, fixed = set(), []
    for st in steps:
        if st["action"] == "deploy":
            deployed.add(st["unit"])
        if st["action"] == "ability" and st["unit"] in heroes and st["unit"] not in deployed:
            fixed.append({"order": 0, "action": "deploy", "unit": st["unit"], "target_u": entry[0],
                          "target_v": entry[1], "timing": "behind the main push",
                          "reason": "Auto-fix: hero must be deployed before its ability"})
            deployed.add(st["unit"])
            if st["unit"] not in plan.setdefault("heroes", []):
                plan["heroes"].append(st["unit"])
            changes.append(f"deploy {st['unit']} before its ability")
        fixed.append(st)
    moved = []
    for st in fixed:  # illegal drop spots -> the legal border strip at the chosen entry
        if st["action"] == "deploy" and not is_legal_drop((st.get("target_u", -99), st.get("target_v", -99)), buildings):
            st["target_u"], st["target_v"] = entry
            moved.append(st["unit"])
    if moved:
        changes.append(f"moved {', '.join(sorted(set(moved)))} to a legal drop spot on the border strip")
    offensive = {"freeze", "poison", "lightning", "earthquake"}  # spells cast ON defenses
    for st in fixed:
        if st["action"] == "spell" and not st.get("target_id") and st["unit"] in offensive and st["unit"] in SPELLS:
            p = (st["target_u"], st["target_v"])
            r = SPELLS[st["unit"]]["radius"] + 0.5
            near = sorted((b for b in buildings if dist(p, (b["u"], b["v"])) <= r),
                          key=lambda b: (dist(p, (b["u"], b["v"])), -DEF[b["type"]]["priority"]))
            if near:
                st["target_id"] = near[0]["id"]
                changes.append(f"{st['unit']} target named {near[0]['id']}")
    for i, st in enumerate(fixed, 1):
        st["order"] = i
    plan["steps"] = fixed
    return changes
