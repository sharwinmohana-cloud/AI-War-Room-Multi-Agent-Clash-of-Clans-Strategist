"""Live raid callouts: turns a verified plan into a timed script for the 3-minute battle.
Timings are estimated from distance to target and troop speed (code, not the LLM)."""
from .gamedata import DATA, SPELLS, TROOPS
from .geometry import dist
from .scout import DEPLOY as SIDES

BATTLE_S = 180
# rough walking speed in tiles/second (VERIFY): fast units ~2, average ~1.2, slow tanks ~0.8
SPEED = {"hog_rider": 2.0, "miner": 1.6, "balloon": 1.0, "dragon_rider": 1.3, "dragon": 1.0, "electro_dragon": 1.0,
         "golem": 0.7, "pekka": 0.9, "bowler": 0.9, "witch": 0.9, "yeti": 1.0, "lava_hound": 1.0,
         "electro_titan": 0.9, "root_rider": 0.9, "valkyrie": 1.6, "baby_dragon": 1.6, "wall_breaker": 2.0}
HERO_DELAY_S = 6


def _pretty(name):
    return str(name).replace("_", " ").title()


def callouts(plan, scout=None):
    """Returns [{t, text, step, kind}] sorted by time, plus a pre-battle checklist."""
    steps = plan.get("steps", [])
    entry = SIDES.get(plan.get("entry_side"), (22, 0))
    main = max(plan.get("army", []), key=lambda a: TROOPS.get(a["unit"], {}).get("space", 1) * a["count"],
               default={"unit": "barbarian"})["unit"]
    speed = SPEED.get(main, 1.2)
    out = []
    hero_names = set(DATA["heroes"])
    # 1) deploy times: army units every 3 s in plan order; heroes HERO_DELAY_S after the main unit lands
    t_cursor, t_main, deploy_at = 0.0, None, {}
    for st in steps:
        if st["action"] == "deploy" and st["unit"] not in hero_names:
            deploy_at[st["order"]] = t_cursor
            if st["unit"] == main and t_main is None:
                t_main = t_cursor
            t_cursor += 3
    t_main = t_main if t_main is not None else 0.0
    army_down = max(deploy_at.values(), default=0.0)
    hero_at = {}
    k = 0
    for st in steps:
        if st["action"] == "deploy" and st["unit"] in hero_names:
            deploy_at[st["order"]] = max(t_main + HERO_DELAY_S, army_down) + k
            hero_at[st["unit"]] = deploy_at[st["order"]]
            k += 1
    names = {t["id"]: t for t in (scout or {}).get("key_threats", [])}
    for st in steps:
        tgt = (st.get("target_u", entry[0]), st.get("target_v", entry[1]))
        who = _pretty(st["unit"])
        tid = st.get("target_id")
        where = f" on {tid}" if tid else ""
        if st["action"] == "deploy":
            t = deploy_at.get(st["order"], 0.0)
            text = (f"Deploy {who} behind the push" if st["unit"] in hero_names
                    else f"Deploy {who} at the {plan.get('entry_side', 'entry').replace('_', ' ')} edge")
            kind = "deploy"
        elif st["action"] == "spell":
            travel = dist(entry, tgt) / speed
            lead = 1.5 if st["unit"] in ("freeze", "rage", "healing", "invisibility") else 0
            t = max(t_main + 3, t_main + 3 + travel - lead)   # never before the army it supports
            text = f"{who}{where} now!"
            kind = "spell"
        else:  # ability
            t = max(hero_at.get(st["unit"], t_main) + 3, t_main + 3 + dist(entry, tgt) / speed)
            text = f"{who} ability now!"
            kind = "ability"
        out.append({"t": round(max(0.0, min(BATTLE_S - 5, t)), 1), "text": text, "step": st["order"], "kind": kind})
    out.sort(key=lambda c: (c["t"], c["step"]))
    # warn 3 s before each spell so the player can select it
    pre = [{"t": round(max(0.0, c["t"] - 3), 1), "text": f"Get ready: {c['text'].replace(' now!', '')}",
            "step": c["step"], "kind": "ready"} for c in out if c["kind"] in ("spell", "ability") and c["t"] >= 3]
    timeline = _merge(sorted(out + pre, key=lambda c: (c["t"], c["kind"] != "ready")))
    timeline.append({"t": 150.0, "text": "30 seconds left. Clean up remaining buildings.", "step": None, "kind": "info"})
    checklist = [f"Army: " + ", ".join(f"{a['count']} {_pretty(a['unit'])}" for a in plan.get("army", [])),
                 "Spells: " + ", ".join(f"{s['count']} {_pretty(s['spell'])}" for s in plan.get("spells", [])),
                 f"Entry: {plan.get('entry_side', '?').replace('_', ' ')}"]
    return {"timeline": timeline, "checklist": checklist, "battle_s": BATTLE_S, "pace_tiles_per_s": speed}


def _tidy(text):
    """'Lightning on AD2 + Lightning on AD2 now!' -> '2x Lightning on AD2 now!'"""
    pre = "Get ready: " if text.startswith("Get ready: ") else ""
    body = text[len(pre):]
    end = " now!" if body.endswith(" now!") else ""
    body = body[: len(body) - len(end)] if end else body
    parts, seen = body.split(" + "), {}
    for x in parts:
        seen[x] = seen.get(x, 0) + 1
    return pre + " + ".join(f"{n}x {x}" if n > 1 else x for x, n in seen.items()) + end


def _merge(items, window=1.0):
    """Combine cues of the same kind that fire within `window` seconds: one clear sentence each."""
    merged = []
    for c in items:
        last = merged[-1] if merged else None
        if last and last["kind"] == c["kind"] and c["t"] - last["t"] <= window:
            if c["kind"] in ("spell", "ready"):
                a, b = last["text"].replace(" now!", ""), c["text"].replace(" now!", "").replace("Get ready: ", "")
                last["text"] = f"{a} + {b}" + (" now!" if c["kind"] == "spell" else "")
            elif c["kind"] == "deploy" and "behind the push" in c["text"]:
                last["text"] = last["text"].replace(" behind the push", "") + " + " + \
                    c["text"].replace("Deploy ", "").replace(" behind the push", "") + " behind the push"
            else:
                merged.append(c)
                continue
            last.setdefault("steps", [last["step"]]).append(c["step"])
            last["text"] = _tidy(last["text"])
        else:
            merged.append(dict(c))
    return merged
