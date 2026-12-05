"""Battle Tactician Agent: proposes army, entry, funnel, spells, hero timings.
LLM first (constrained JSON); a rule-based planner is the fallback and the baseline."""
import json

from .gamedata import DATA, SPELLS, TROOPS, capacity, norm
from .llm import chat_json
from .scout import DEPLOY, SIDES

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "strategy_name": {"type": "string"},
        "army": {"type": "array", "items": {"type": "object", "properties": {
            "unit": {"type": "string"}, "share": {"type": "number"}}, "required": ["unit", "share"]}},
        "spells": {"type": "array", "items": {"type": "object", "properties": {
            "spell": {"type": "string"}, "count": {"type": "integer"}}, "required": ["spell", "count"]}},
        "heroes": {"type": "array", "items": {"type": "string"}},
        "entry_side": {"type": "string", "enum": list(SIDES)},
        "steps": {"type": "array", "items": {"type": "object", "properties": {
            "order": {"type": "integer"},
            "action": {"type": "string", "enum": ["deploy", "spell", "ability"]},
            "unit": {"type": "string"},
            "target_u": {"type": "number"}, "target_v": {"type": "number"},
            "target_id": {"type": "string"},
            "timing": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["order", "action", "unit", "target_u", "target_v", "timing", "reason"]}},
        "summary": {"type": "string"},
    },
    "required": ["strategy_name", "army", "spells", "heroes", "entry_side", "steps", "summary"],
}

SYSTEM = """You are the Battle Tactician in a Clash of Clans war room.
Plan ONE attack using ONLY the player's available troops, spells and heroes listed.
Rules:
- Total troop housing space must be <= army capacity; spell space <= spell capacity.
- Use the Scout's weakest entry side unless you justify otherwise.
- Tile coordinates are (u, v), 0..44. Put spells ON their target (use the target building's u, v and target_id).
- Freeze/poison/rage go where they matter: freeze key threats (inferno, scattershot, eagle, monolith) along the path.
- Deploy troops and heroes ONLY outside the base, at or near the edge entry points (u, v) given below. Never deploy on a building.
- ARMY: give each troop's SHARE of housing space (0-1, all shares summing to 1). Do NOT compute counts - code converts shares to exact counts that fill the camps. Build around ONE clear win condition (e.g. hogs+miners, dragon riders, pekka+bowlers); use at most 5 troop types.
- SPELLS: list the spells you want with counts, most important first. Code trims the list to the spell capacity.
- Steps in time order: funnel first, then main push, then spells, then hero abilities.
- Unit names use snake_case exactly as given. Output JSON only."""


def _army_from_template(name, cap_army, cap_spells, available_troops, available_spells):
    """Template shares -> counts. Shares are re-normalised over the troops the player owns, and leftover
    space goes to the main troop, so the camps are always (nearly) full."""
    t = DATA["army_templates"][name]
    owned = {u: f for u, f in t["troops"].items() if f > 0 and (not available_troops or u in available_troops)}
    total = sum(owned.values()) or 1
    army, used = [], 0
    for unit, frac in owned.items():
        n = int((frac / total) * cap_army // TROOPS[unit]["space"])
        if n > 0:
            army.append({"unit": unit, "count": n})
            used += n * TROOPS[unit]["space"]
    WIN_ORDER = ["electro_dragon", "dragon", "yeti", "root_rider", "electro_titan", "pekka", "bowler", "witch",
                 "valkyrie", "balloon", "golem", "lava_hound", "headhunter", "hog_rider", "miner", "dragon_rider"]
    if not any(a["unit"] in WIN_ORDER for a in army):   # rules/unlocks removed every main troop: use the best one left
        alt = next((u for u in WIN_ORDER if (not available_troops or u in available_troops) and u in TROOPS), None)
        if alt:
            n_alt = max(1, int(cap_army * 0.7 // TROOPS[alt]["space"]))
            room = cap_army - n_alt * TROOPS[alt]["space"]
            if used > room:   # shrink the support troops to fit
                k = room / used
                for a in army:
                    a["count"] = int(a["count"] * k)
                army = [a for a in army if a["count"] > 0]
            army.insert(0, {"unit": alt, "count": n_alt})
            used = sum(a["count"] * TROOPS[a["unit"]]["space"] for a in army)
    for a in army:  # top up with the main troop
        extra = (cap_army - used) // TROOPS[a["unit"]]["space"]
        if extra > 0:
            a["count"] += extra
            used += extra * TROOPS[a["unit"]]["space"]
    spells, sused = [], 0
    for sp, n in t["spells"].items():
        if available_spells and sp not in available_spells:
            continue
        while n > 0 and sused + n * SPELLS[sp]["space"] > cap_spells:
            n -= 1
        if n > 0:
            spells.append({"spell": sp, "count": n})
            sused += n * SPELLS[sp]["space"]
    return army, spells


def rules_of(player):
    """User rules: banned troops/spells, heroes to keep home, AI cost limits."""
    r = (player or {}).get("rules") or {}
    return {"banned_troops": set(r.get("banned_troops") or []), "banned_spells": set(r.get("banned_spells") or []),
            "heroes_home": set(r.get("heroes_home") or []), "max_ai_rounds": int(r.get("max_ai_rounds") or 3),
            "ai_budget_s": float(r.get("ai_budget_s") or 0)}


def rules_text(player):
    R = rules_of(player)
    bits = []
    if R["banned_troops"]:
        bits.append("never use these troops: " + ", ".join(sorted(R["banned_troops"])))
    if R["banned_spells"]:
        bits.append("never use these spells: " + ", ".join(sorted(R["banned_spells"])))
    if R["heroes_home"]:
        bits.append("keep these heroes at home: " + ", ".join(sorted(R["heroes_home"])))
    return "; ".join(bits)


def fixed_army(player):
    """The army the player has trained right now, if they entered one: (army, spells) or (None, None)."""
    if player and player.get("army_fixed"):
        army = [{"unit": a["unit"], "count": int(a["count"])} for a in player["army_fixed"]
                if a.get("unit") in TROOPS and int(a.get("count") or 0) > 0]
        spells = [{"spell": x["spell"], "count": int(x["count"])} for x in player.get("spells_fixed", [])
                  if x.get("spell") in SPELLS and int(x.get("count") or 0) > 0]
        if army:
            return army, spells
    return None, None


def is_air(army):
    tot = sum(TROOPS[a["unit"]]["space"] * a["count"] for a in army) or 1
    return sum(TROOPS[a["unit"]]["space"] * a["count"] for a in army if TROOPS[a["unit"]].get("air")) / tot > 0.5


def apply_fixed(plan, player):
    """Force the player's real army onto a plan: keep only steps that use troops/spells they actually have."""
    army, spells = fixed_army(player)
    if not army:
        return plan
    plan["army"], plan["spells"] = [dict(a) for a in army], [dict(x) for x in spells]
    have_t = {a["unit"] for a in army} | set(DATA["heroes"])
    left = {x["spell"]: x["count"] for x in spells}
    steps = []
    for st in plan.get("steps", []):
        if st["action"] == "deploy" and st["unit"] not in have_t:
            continue
        if st["action"] == "spell":
            if left.get(st["unit"], 0) <= 0:
                continue
            left[st["unit"]] -= 1
        steps.append(st)
    main = max(army, key=lambda a: TROOPS[a["unit"]]["space"] * a["count"])["unit"]
    du, dv = DEPLOY.get(plan.get("entry_side"), (22, -1.5))
    for a in army:  # every troop you brought gets a drop
        if not any(st["action"] == "deploy" and st["unit"] == a["unit"] for st in steps):
            steps.insert(0 if a["unit"] == main else 1, {"order": 0, "action": "deploy", "unit": a["unit"],
                         "target_u": du, "target_v": dv, "timing": "0:00" if a["unit"] == main else "with the push",
                         "reason": "Your army: deploy at the entry"})
    for i, st in enumerate(steps, 1):
        st["order"] = i
    plan["steps"] = steps
    plan["_fixed_army"] = True
    return plan


def baseline_plan(scout, th, player=None, style=None, side=None):
    """Deterministic plan: always valid, used when the LLM fails and as a sanity baseline."""
    cap = capacity(th)
    R = rules_of(player)
    avail_t = (set(player["troops"]) if player else set(TROOPS)) - R["banned_troops"]
    avail_s = (set(player["spells"]) if player else set(SPELLS)) - R["banned_spells"]
    n_ad = scout["counts"].get("air_defense", 0)
    f_army, f_spells = fixed_army(player)
    if f_army:
        template = style or ("dragon_rider" if is_air(f_army) else "hybrid")
        army, spells = sorted(f_army, key=lambda a: -TROOPS[a["unit"]]["space"] * a["count"]), f_spells
    else:
        template = style or ("dragon_rider" if n_ad <= 3 and (not avail_t or "dragon_rider" in avail_t) else "hybrid")
        army, spells = _army_from_template(template, cap["army"], cap["spells"], avail_t, avail_s)
    air = is_air(army) if army else DATA["army_templates"][template]["style"] == "air"
    side_list = scout["air_entries"] if air else scout["ground_entries"]
    side = side or side_list[0][0]
    su, sv = DEPLOY[side]
    cu, cv = scout["core"]
    mid = ((su + cu) / 2, (sv + cv) / 2)
    steps, k = [], 1
    main = army[0]["unit"] if army else "barbarian"
    steps.append({"order": k, "action": "deploy", "unit": main, "target_u": su, "target_v": sv,
                  "timing": "0:00", "reason": f"Main push from weakest {side} side"}); k += 1
    freezes = next((s["count"] for s in spells if s["spell"] == "freeze"), 0)
    for t in scout["key_threats"][:freezes]:
        steps.append({"order": k, "action": "spell", "unit": "freeze", "target_u": t["u"], "target_v": t["v"],
                      "target_id": t["id"], "timing": "when troops reach its range",
                      "reason": f"Neutralise {t['type']}"}); k += 1
    n_light = next((s["count"] for s in spells if s["spell"] == "lightning"), 0)
    n_quake = next((s["count"] for s in spells if s["spell"] == "earthquake"), 0)
    if air and (n_light or n_quake):   # air armies: take out the Air Defenses nearest the entry first
        ads = sorted((t for t in scout["key_threats"] if t["type"] == "air_defense"),
                     key=lambda t: (t["u"] - su) ** 2 + (t["v"] - sv) ** 2)
        per_ad = 3
        for t in ads:
            if n_light < 1:
                break
            for _ in range(min(per_ad, n_light)):
                steps.append({"order": k, "action": "spell", "unit": "lightning", "target_u": t["u"],
                              "target_v": t["v"], "target_id": t["id"], "timing": "before the air army arrives",
                              "reason": f"Destroy {t['id']} so the air push survives"}); k += 1
            n_light -= min(per_ad, n_light)
            if n_quake:
                steps.append({"order": k, "action": "spell", "unit": "earthquake", "target_u": t["u"],
                              "target_v": t["v"], "target_id": t["id"], "timing": "with the lightning",
                              "reason": f"Finish {t['id']}"}); k += 1
                n_quake -= 1
    if any(s["spell"] == "rage" for s in spells):
        steps.append({"order": k, "action": "spell", "unit": "rage", "target_u": mid[0], "target_v": mid[1],
                      "timing": "as main group enters the core", "reason": "Boost push through mid-base"}); k += 1
    heroes = [h for h in ((player or {}).get("heroes_available") or ["barbarian_king", "archer_queen", "grand_warden"])
              if h not in R["heroes_home"]]
    for h in heroes[:3]:
        steps.append({"order": k, "action": "deploy", "unit": h, "target_u": su, "target_v": sv,
                      "timing": "behind main push", "reason": "Heroes follow the funnel"}); k += 1
    if "grand_warden" in heroes[:3]:
        steps.append({"order": k, "action": "ability", "unit": "grand_warden", "target_u": cu, "target_v": cv,
                      "timing": "when entering Inferno/Scattershot range", "reason": "Eternal Tome to absorb burst"}); k += 1
    name = "your army" if f_army else template
    plan = {"strategy_name": f"{name} from {side}", "army": army, "spells": spells, "heroes": heroes[:4],
            "entry_side": side, "steps": steps,
            "summary": f"{template.replace('_', ' ').title()} attack entering from the {side}, "
                       f"freezing the top {freezes} threats on the path.", "_source": "rule-based"}
    return apply_fixed(plan, player) if f_army else plan


def materialize(plan, th):
    """Shares -> exact counts that fill the camps; spells trimmed to capacity. The LLM never does arithmetic."""
    cap = capacity(th)
    army = plan.get("army", [])
    if army and all("share" in a for a in army):
        known = [a for a in army if a["unit"] in TROOPS and a["share"] > 0]
        total = sum(a["share"] for a in known) or 1
        out, used = [], 0
        for a in known:
            n = int((a["share"] / total) * cap["army"] // TROOPS[a["unit"]]["space"])
            if n > 0:
                out.append({"unit": a["unit"], "count": n})
                used += n * TROOPS[a["unit"]]["space"]
        # fill leftover space with the smallest troop already in the army
        if out:
            small = min(out, key=lambda a: TROOPS[a["unit"]]["space"])
            extra = (cap["army"] - used) // TROOPS[small["unit"]]["space"]
            small["count"] += max(0, extra)
        out += [{"unit": a["unit"], "count": 1} for a in army if a["unit"] not in TROOPS]  # let the Critic flag these
        plan["army"] = out
    spells, used = [], 0
    for s in plan.get("spells", []):
        if s["spell"] not in SPELLS:
            spells.append(s)
            continue
        n = max(0, int(s.get("count", 1)))
        while n > 0 and used + n * SPELLS[s["spell"]]["space"] > cap["spells"]:
            n -= 1
        if n > 0:
            spells.append({"spell": s["spell"], "count": n})
            used += n * SPELLS[s["spell"]]["space"]
    plan["spells"] = spells
    return plan


def _clean(plan):
    for a in plan.get("army", []):
        a["unit"] = norm(a["unit"])
    for s in plan.get("spells", []):
        s["spell"] = norm(s["spell"]).replace("_spell", "")
    plan["heroes"] = [norm(h) for h in plan.get("heroes", [])]
    for st in plan.get("steps", []):
        st["unit"] = norm(st["unit"]).replace("_spell", "")
    return plan


def propose(scout, scout_text, th, player=None, feedback=None, previous=None, use_llm=True, header=None):
    if not use_llm:
        return baseline_plan(scout, th, player), {"source": "rule-based", "ms": 0}
    cap = capacity(th)
    R = rules_of(player)
    avail = {
        "troops": sorted((set(player["troops"]) if player else set(TROOPS)) - R["banned_troops"]),
        "spells": sorted((set(player["spells"]) if player else set(SPELLS)) - R["banned_spells"]),
        "heroes_available": [h for h in (player or {}).get("heroes_available",
                             ["barbarian_king", "archer_queen", "grand_warden", "royal_champion"])
                             if h not in R["heroes_home"]],
    }
    user = (f"Town Hall {th}. Army capacity {cap['army']}, spell capacity {cap['spells']}.\n"
            f"Housing space per troop: {json.dumps({t: TROOPS[t]['space'] for t in avail['troops'] if t in TROOPS})}\n"
            f"Spell space: {json.dumps({s: SPELLS[s]['space'] for s in avail['spells'] if s in SPELLS})}\n"
            f"Available: {json.dumps(avail)}\n\nSCOUT REPORT:\n{scout_text}\n"
            f"Key threats JSON: {json.dumps(scout['key_threats'])}\n"
            f"Ground entries (lower = weaker): {scout['ground_entries']}\nAir entries: {scout['air_entries']}\n"
            f"LEGAL DROP POINTS (u, v) on the border strip outside the base - deploy troops and heroes ONLY "
            f"at the one for your entry side: {json.dumps(DEPLOY)}\n"
            f"Proven army archetypes (housing share): {json.dumps({k: v['troops'] for k, v in DATA['army_templates'].items()})}")
    if rules_text(player):
        user += f"\n\nUSER RULES (must obey): {rules_text(player)}"
    f_army, f_spells = fixed_army(player)
    if f_army:
        user += (f"\n\nTHE PLAYER'S ARMY IS ALREADY TRAINED - use EXACTLY this army and these spells, do not "
                 f"change them; choose only the entry side and the steps: army {json.dumps(f_army)}, "
                 f"spells {json.dumps(f_spells)}")
    if feedback:
        user += (f"\n\nYOUR PREVIOUS PLAN:\n{json.dumps(previous)}\n\n{header or 'THE CRITIC REJECTED IT'}:\n- "
                 + "\n- ".join(feedback) + "\nFix every issue and return the full corrected plan.")
    plan, ms = chat_json(SYSTEM, user, PLAN_SCHEMA)
    if "_error" in plan:
        fb = baseline_plan(scout, th, player)
        fb["_source"] = f"rule-based (LLM unavailable: {plan['_error'][:80]})"
        return fb, {"source": "fallback", "ms": ms}
    plan = _clean(plan)
    have = {a["unit"] for a in plan.get("army", [])}
    heroes = set(DATA["heroes"])
    for st in plan.get("steps", []):
        u = st.get("unit")
        if st.get("action") == "deploy" and u in TROOPS and u not in heroes and u not in have \
                and (not player or u in player["troops"]):
            plan.setdefault("army", []).append({"unit": u, "share": 0.05})
            have.add(u)
    plan = materialize(plan, th)
    plan = apply_fixed(plan, player)
    plan["_source"] = "llm"
    return plan, {"source": "llm", "ms": ms}
