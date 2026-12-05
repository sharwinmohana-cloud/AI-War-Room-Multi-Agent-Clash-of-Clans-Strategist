"""Ask the War Room: a chat assistant grounded ONLY in facts the code computed (plan, Critic verdict, verified
timeline, scout report, tournament, memory, upgrade schedule). Every AI answer is fact-checked by grounding.check;
an answer that names anything not in the facts is regenerated once, then replaced by a rule-based answer.
Also understands one command: 'attack from the left' etc. (returned as an action for the Critic to re-check)."""
import json
import re

from . import grounding, raid
from .llm import chat_text

SYSTEM = """You are the War Room assistant for a Clash of Clans player.
Answer ONLY from the FACTS JSON. Rules:
- Never invent troops, spells, buildings, building ids, counts or times. Use the exact ids (e.g. INF2) and the
  exact times from the verified timeline.
- If the facts don't contain the answer, say "I don't have that in this plan" and suggest what to check.
- Plain, friendly English, at most 80 words. No markdown tables."""

SIDE_WORDS = {"top right": "top_right", "top left": "top_left", "bottom right": "bottom_right",
              "bottom left": "bottom_left", "top": "top", "right": "right", "bottom": "bottom", "left": "left"}


def facts(R, tour=None, schedule_text=None):
    """Compact, verified facts the assistant may use."""
    p, v = R["plan"], R["verdict"]
    co = raid.callouts(p, R.get("scout"))
    f = {"strategy": p.get("strategy_name"), "entry_side": p.get("entry_side"),
         "army": [{"unit": a["unit"], "count": a["count"]} for a in p.get("army", [])],
         "spells": [{"spell": s["spell"], "count": s["count"]} for s in p.get("spells", [])],
         "heroes": p.get("heroes", []),
         "verified_timeline": [f"{int(c['t'] // 60)}:{int(c['t'] % 60):02d} {c['text']}" for c in co["timeline"]],
         "critic": {"approved": v["ok"], "warnings": v["warnings"], "housing": v.get("housing"),
                    "spell_space": v.get("spell_space")},
         "base": {"key_defenses": [f"{t['id']} {t['type']}" for t in R["scout"]["key_threats"]],
                  "counts": R["scout"]["counts"],
                  "weakest_ground_sides": [s for s, _ in R["scout"]["ground_entries"][:3]],
                  "weakest_air_sides": [s for s, _ in R["scout"]["air_entries"][:3]],
                  "clan_castle_lurable_from_edge": (R["scout"].get("clan_castle") or {}).get("reachable_from_edge")},
         "drop_rule": "troops and heroes are dropped on the border strip outside the base, never inside a red zone"}
    if R.get("lessons"):
        f["past_raids"] = R["lessons"]
    if tour:
        f["tournament"] = [{"plan": r["label"], "score": r["score"], "entry": r["plan"]["entry_side"],
                            "army": [f"{a['count']} {a['unit']}" for a in r["plan"]["army"]]} for r in tour["results"]]
    if schedule_text:
        f["upgrade_schedule"] = schedule_text
    return f


def command(question):
    """'attack from the left' / 'go from top right instead' -> {'entry_side': 'left'}"""
    q = question.lower()
    if re.search(r"\b(attack|go|enter|come|start|switch|change|hit)\b.*\bfrom\b", q) or q.startswith("from "):
        for words, side in SIDE_WORDS.items():
            if re.search(r"\bfrom (the )?" + words + r"\b", q):
                return {"entry_side": side}
    return None


def rule_answer(question, F):
    """No-AI answers for the common questions (used offline, or when the AI's answer fails the fact check)."""
    q = question.lower()
    army = ", ".join(f"{a['count']} {a['unit'].replace('_', ' ')}" for a in F["army"])
    spells = ", ".join(f"{s['count']} {s['spell']}" for s in F["spells"])
    tl = F["verified_timeline"]
    ids = set(re.findall(r"\b[A-Z]{2,4}\d{1,2}\b", question.upper()))
    if ids:
        hits = [x for x in tl if any(i in x for i in ids) and "Get ready" not in x]
        if hits:
            return "From the verified timeline: " + "; ".join(h.rstrip(".!") + "!" if h.endswith("!") else h for h in hits[:4])
    for word in re.findall(r"[a-z]+", q):
        hits = [x for x in tl if word in x.lower() and len(word) > 3 and word not in ("when", "what", "should")
                and "Get ready" not in x]
        if hits and any(k in q for k in ("when", "time", "cast", "drop", "use")):
            return "From the verified timeline: " + "; ".join(h.rstrip(".!") + "!" if h.endswith("!") else h for h in hits[:4])
    if any(k in q for k in ("army", "troop", "bring", "train")):
        return f"Bring {army}." + (f" Spells: {spells}." if spells else "")
    if "spell" in q:
        return f"Spells: {spells or 'none'}."
    if any(k in q for k in ("where", "side", "entry", "attack from", "drop")):
        return (f"Attack from the {F['entry_side'].replace('_', ' ')}. Weakest ground sides: "
                f"{', '.join(F['base']['weakest_ground_sides'])}. {F['drop_rule'].capitalize()}.")
    if any(k in q for k in ("risk", "danger", "warn", "watch", "careful")):
        w = F["critic"]["warnings"]
        return "The Critic flagged: " + ("; ".join(w) if w else "nothing. The plan is clean.")
    if any(k in q for k in ("timeline", "step", "order", "how do i")):
        return "Step by step: " + "; ".join(tl[:6]) + "."
    if any(k in q for k in ("score", "tournament", "best", "compare")) and F.get("tournament"):
        return "Tournament: " + "; ".join(f"{t['plan']} {t['score']}/100 from {t['entry']}" for t in F["tournament"]) + "."
    if any(k in q for k in ("past", "memory", "last time", "before")):
        return F.get("past_raids") or "No saved raid results yet. Save one after your next attack."
    if any(k in q for k in ("upgrade", "builder", "hero", "lab", "loot")) and F.get("upgrade_schedule"):
        return F["upgrade_schedule"]
    return (f"Plan: {F['strategy']}, from the {F['entry_side'].replace('_', ' ')}. Army: {army}. "
            "Ask me about timings, spells, risks, the tournament or past raids.")


def ask(question, F, history=None, use_llm=True):
    """Returns {answer, source: llm|rules, checked: bool, removed: [problems found in a rejected AI draft]}."""
    removed = []
    if use_llm:
        hist = "\n".join(f"{m['role']}: {m['text']}" for m in (history or [])[-6:])
        user = f"FACTS:\n{json.dumps(F)}\n\nCONVERSATION SO FAR:\n{hist}\n\nQUESTION: {question}"
        for attempt in range(2):
            ans = chat_text(SYSTEM, user, timeout=90)
            if ans is None:
                break
            ans = re.sub(r"<think>.*?</think>", "", ans, flags=re.S).strip()
            problems = grounding.check(ans, F, question)
            if not problems:
                return {"answer": ans, "source": "llm", "checked": True, "removed": removed}
            removed += problems
            user += (f"\n\nYOUR DRAFT WAS REJECTED BY THE FACT CHECKER: {'; '.join(problems)}. "
                     "Answer again using ONLY the facts.")
    return {"answer": rule_answer(question, F), "source": "rules", "checked": True, "removed": removed}


# ---------------------------------------------------------------- general, personalised advisor
from .gamedata import DATA, DEF as _DEF, SPELLS as _SPELLS, TROOPS as _TROOPS, capacity as _capacity  # noqa: E402

SYSTEM_GENERAL = """You are the War Room advisor inside a Clash of Clans planning app, talking to one player.
Rules:
- Every number, stat, troop, spell, building or building id you mention MUST come from the FACTS JSON
  (game_data, player, plan, upgrades, past_raids). Never invent stats, costs, levels or times: if a number
  isn't in FACTS, say you don't have it.
- General strategy advice (funnels, timing, spell placement, why a side is weaker) is welcome, in plain words.
- Personalise: use the player's Town Hall, troops, heroes, rules, trained army, plan and past raids.
- Friendly and direct, at most 100 words. No tables."""

APP_HELP = ("Attack: load a scouting video or screenshot (AI scouts it) or the demo base, fix tags, then Make my plan "
            "or Tournament; Raid mode calls spells live. Defend: finds your base's weak side. Village: plans upgrades "
            "around war and loot. Memory: past raids. Commander: your Town Hall, tag, trained army and house rules.")


def general_facts(player=None, th=13, plan_facts=None, schedule_text=None, lessons=None, history=None):
    p = player or {}
    cap = _capacity(th)
    f = {"player": {"town_hall": th, "army_camps": cap["army"], "spell_space": cap["spells"],
                    "name": p.get("name"), "troops_unlocked": p.get("troops"), "spells_unlocked": p.get("spells"),
                    "heroes_ready": p.get("heroes_available"), "heroes_upgrading": p.get("heroes_upgrading"),
                    "house_rules": p.get("rules"), "trained_army": p.get("army_fixed"),
                    "trained_spells": p.get("spells_fixed")},
         "game_data": {"troops": {k: {"housing": v["space"], "flies": bool(v.get("air"))} for k, v in _TROOPS.items()},
                       "spells": {k: {"space": v["space"], "radius_tiles": v.get("radius")} for k, v in _SPELLS.items()},
                       "defenses": {k: {"size_tiles": v["size"], "range_tiles": v.get("max"), "hits": v.get("targets")}
                                    for k, v in _DEF.items()},
                       "heroes": DATA["heroes"], "map": "44x44 tiles; troops are dropped on the border strip outside"},
         "app": APP_HELP}
    if plan_facts:
        f["plan"] = plan_facts
    if schedule_text:
        f["upgrades"] = schedule_text
    if lessons:
        f["past_raids"] = lessons
    if history:
        f["recent_raids"] = history
    return f


def rule_general(question, F):
    """No-AI answers for game questions, straight from the facts. Most specific intent first."""
    q = question.lower()
    gd, pl = F["game_data"], F["player"]
    plan = F.get("plan")
    has_id = bool(re.search(r"\b[A-Z]{2,4}\d{1,2}\b", question.upper())) and plan and any(
        i in json.dumps(plan) for i in re.findall(r"\b[A-Z]{2,4}\d{1,2}\b", question.upper()))
    if any(k in q for k in ("army space", "camp", "capacity", "spell space", "how many troops", "how much army",
                            "how much space", "housing do i")):
        return f"At Town Hall {pl['town_hall']} you have {pl['army_camps']} army housing space and {pl['spell_space']} spell space."
    if "hero" in q and not has_id and "when" not in q:
        nice = lambda xs: ", ".join(x.replace("_", " ").title() for x in (xs or [])) or "none"  # noqa
        return f"Ready: {nice(pl.get('heroes_ready'))}. Upgrading: {nice(pl.get('heroes_upgrading'))}."
    if plan and (has_id or any(k in q for k in ("when", "my plan", "this plan", "side", "risk", "step", "drop", "why",
                                                 "timeline", "order", "tournament", "army should", "bring"))):
        return rule_answer(question, plan)
    names = grounding.mentions(question)
    lines = []
    for n in sorted(names):
        key = n.replace(" ", "_")
        if key in gd["troops"]:
            t = gd["troops"][key]
            lines.append(f"{n.title()}: {t['housing']} housing space, {'air' if t['flies'] else 'ground'} troop.")
        elif key in gd["spells"]:
            sp = gd["spells"][key]
            lines.append(f"{n.title()} spell: {sp['space']} spell space" + (f", radius {sp['radius_tiles']} tiles." if sp["radius_tiles"] else "."))
        elif key in gd["defenses"]:
            d = gd["defenses"][key]
            lines.append(f"{n.title()}: {d['size_tiles']}x{d['size_tiles']} tiles" + (f", range {d['range_tiles']} tiles" if d["range_tiles"] else "")
                         + (f", hits {d['hits']} targets." if d["hits"] and d["hits"] != "none" else "."))
    if lines:
        return " ".join(lines)
    if plan and any(k in q for k in ("freeze", "spell", "army", "hero")):
        return rule_answer(question, plan)
    if any(k in q for k in ("upgrade", "builder", "lab", "loot", "war")) and F.get("upgrades"):
        return F["upgrades"]
    if any(k in q for k in ("past", "last time", "memory", "before", "went wrong")):
        return F.get("past_raids") or ("Recent raids: " + "; ".join(F["recent_raids"]) if F.get("recent_raids") else
                                       "No saved raid results yet. After an attack, save how it went under your plan.")
    if "hero" in q:
        nice = lambda xs: ", ".join(x.replace("_", " ").title() for x in (xs or [])) or "none"  # noqa
        return f"Ready: {nice(pl.get('heroes_ready'))}. Upgrading: {nice(pl.get('heroes_upgrading'))}."
    if any(k in q for k in ("what army", "army fits", "which army", "what troops")):
        return (f"At Town Hall {pl['town_hall']} you have {pl['army_camps']} housing. Run the 🏆 Tournament on a base: it builds "
                "three armies from your own troops and lets the Critic score them.")
    if any(k in q for k in ("defenses matter", "most dangerous", "biggest threat")):
        top = [k.replace("_", " ") for k, v in gd["defenses"].items() if (v.get("range_tiles") or 0) and k in
               ("inferno_tower", "scattershot", "eagle_artillery", "monolith", "x_bow", "air_defense")]
        return "The big threats the Scout ranks highest: " + ", ".join(top) + ". Plans freeze these first."
    return "I can answer about troops, spells, defenses, your army space, your plan, upgrades and past raids. " + APP_HELP


def ask_general(question, F, history=None, use_llm=True):
    removed = []
    if use_llm:
        hist = "\n".join(f"{m['role']}: {m['text']}" for m in (history or [])[-6:])
        user = f"FACTS:\n{json.dumps(F)}\n\nCONVERSATION SO FAR:\n{hist}\n\nQUESTION: {question}"
        for _ in range(2):
            ans = chat_text(SYSTEM_GENERAL, user, timeout=90)
            if ans is None:
                break
            ans = re.sub(r"<think>.*?</think>", "", ans, flags=re.S).strip()
            problems = grounding.check(ans, F, question)
            if not problems:
                return {"answer": ans, "source": "llm", "checked": True, "removed": removed}
            removed += problems
            user += (f"\n\nYOUR DRAFT WAS REJECTED BY THE FACT CHECKER: {'; '.join(problems)}. "
                     "Answer again using ONLY facts; leave out any number you can't find in FACTS.")
    return {"answer": rule_general(question, F), "source": "rules", "checked": True, "removed": removed}
