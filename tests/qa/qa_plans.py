"""Every combination of Town Hall x army mode x house rules x hero state x base shape -> each plan must obey
the game rules (checked independently of the Critic)."""
import itertools, json, os, random, sys
from pathlib import Path
os.environ.setdefault("WR_DB", "/tmp/qa_plans.db")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from wr import tournament
from wr.coc_api import fetch_player, summarise
from wr.gamedata import DATA, SPELLS, TROOPS, capacity
from wr.scout import is_legal_drop
from wr.warroom import run_attack

BASE = json.loads((Path(__file__).resolve().parents[2] / "data" / "sample_base.json").read_text())["buildings"]
rnd = random.Random(3)
shapes = {"full": BASE, "no TH": [b for b in BASE if b["type"] != "town_hall"],
          "no CC": [b for b in BASE if b["type"] != "clan_castle"], "small": rnd.sample(BASE, 6),
          "no air defense": [b for b in BASE if b["type"] != "air_defense"]}
rules = {"none": {}, "no hogs": {"banned_troops": ["hog_rider"]}, "no freeze": {"banned_spells": ["freeze"]},
         "queen home": {"heroes_home": ["archer_queen"]},
         "no main troops": {"banned_troops": ["hog_rider", "miner", "dragon_rider", "pekka", "bowler", "balloon", "dragon"]}}
armies = {"AI picks": None, "hog army": ([{"unit": "hog_rider", "count": 30}, {"unit": "miner", "count": 20}],
                                        [{"spell": "freeze", "count": 3}, {"spell": "healing", "count": 3}]),
          "air army": ([{"unit": "balloon", "count": 20}, {"unit": "minion", "count": 30}], [{"spell": "lightning", "count": 5}])}
heroes_up = {"all heroes": [], "king+queen upgrading": ["barbarian_king", "archer_queen"]}
base_p = summarise(fetch_player("#SAMPLE", None)[0], [])
problems, n = [], 0


def check(tag, plan, verdict, th, p, blds):
    cap = capacity(th)
    house = sum(TROOPS[a["unit"]]["space"] * a["count"] for a in plan["army"])
    spell = sum(SPELLS[s["spell"]]["space"] * s["count"] for s in plan["spells"])
    r = p.get("rules") or {}
    bad = []
    if house > cap["army"]: bad.append(f"army {house}>{cap['army']}")
    if spell > cap["spells"]: bad.append(f"spells {spell}>{cap['spells']}")
    for a in plan["army"]:
        if a["unit"] in set(r.get("banned_troops", [])): bad.append(f"banned {a['unit']}")
    for s in plan["spells"]:
        if s["spell"] in set(r.get("banned_spells", [])): bad.append(f"banned {s['spell']}")
    brought = {s["spell"]: s["count"] for s in plan["spells"]}
    used = {}
    for st in plan["steps"]:
        if st["action"] == "deploy" and not is_legal_drop((st["target_u"], st["target_v"]), blds): bad.append(f"illegal drop {st['unit']}")
        if st["action"] == "spell": used[st["unit"]] = used.get(st["unit"], 0) + 1
        if st["unit"] in DATA["heroes"] and (st["unit"] in p.get("heroes_upgrading", []) or st["unit"] in r.get("heroes_home", [])):
            bad.append(f"uses unavailable hero {st['unit']}")
    for k, c in used.items():
        if c > brought.get(k, 0): bad.append(f"casts {c} {k} but brought {brought.get(k, 0)}")
    if not verdict["ok"]: bad.append("Critic rejected: " + "; ".join(verdict["errors"][:2]))
    if bad: problems.append(f"{tag}: " + ", ".join(bad))


for th, (sn, blds), (rn, rl), (an, army), (hn, hu) in itertools.product(range(9, 18), shapes.items(), rules.items(), armies.items(), heroes_up.items()):
    p = dict(base_p, rules=rl, heroes_upgrading=hu, heroes_available=[h for h in base_p["heroes"] if h not in hu])
    if army:
        p["army_fixed"], p["spells_fixed"] = army
        p["troops"] = sorted(set(p["troops"]) | {a["unit"] for a in army[0]})
        p["spells"] = sorted(set(p["spells"]) | {s["spell"] for s in army[1]})
        if any(a["unit"] in rl.get("banned_troops", []) for a in army[0]) or any(s["spell"] in rl.get("banned_spells", []) for s in army[1]):
            continue   # contradictory input (trained a banned troop): the Critic rejects it on purpose
        if sum(TROOPS[a["unit"]]["space"] * a["count"] for a in army[0]) > capacity(th)["army"]:
            continue   # impossible input (army bigger than the camps): the Critic rejects it on purpose
    tag = f"TH{th}/{sn}/{rn}/{an}/{hn}"
    r = run_attack(blds, th, p, use_llm=False)
    check(tag, r["plan"], r["verdict"], th, p, blds); n += 1
    if th in (13, 17) and sn == "full":
        for x in tournament.run(blds, th, p)["results"]:
            if x["verdict"]["ok"]:
                check(tag + "/tournament", x["plan"], x["verdict"], th, p, blds); n += 1
print(f"{n} plans checked against the game rules")
print("\n".join(problems[:25]) if problems else "every plan obeys the rules")
if problems: print(f"... {len(problems)} problems total")
