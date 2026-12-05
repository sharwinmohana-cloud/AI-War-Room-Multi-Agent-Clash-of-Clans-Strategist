"""Orchestrates the agents and records the debate transcript.
Scout -> Tactician -> Critic (-> Tactician revises, up to N rounds) -> Chief Reviewer."""
import json
import time

from . import critic, grounding, memory, scout, tactician
from .gamedata import capacity
from .llm import chat_text

CHIEF_SYS = ("You are the Chief Reviewer of a Clash of Clans war room. Using ONLY the facts given, write a 2-sentence "
             "overview of the attack idea for the player (max 45 words). Do NOT give timings, step numbers or "
             "coordinates, and do not invent buildings, troops or spells.")


def run_attack(buildings, th, player=None, use_llm=True, max_rounds=3, on_say=None):
    from .gamedata import DEF, N
    buildings = [b for b in buildings if b.get("type") in DEF and -0.5 <= b["u"] <= N + 0.5 and -0.5 <= b["v"] <= N + 0.5]
    if len(buildings) < 3:
        raise ValueError("Need at least 3 valid on-map defenses")
    log = []
    t0 = time.time()

    def say(agent, text, data=None):
        msg = {"agent": agent, "t": round(time.time() - t0, 2), "text": text, "data": data}
        log.append(msg)
        if on_say:
            on_say(msg)

    rep, ground, air = scout.analyse(buildings)
    stext = scout.summary_text(rep)
    say("Scout", stext, rep)
    R = tactician.rules_of(player)
    max_rounds = max(1, min(max_rounds, R["max_ai_rounds"]))
    budget = R["ai_budget_s"]
    usage = {"ai_calls": 0, "budget_s": budget or None, "max_rounds": max_rounds, "limited": False}
    try:
        L = memory.lessons(buildings)
        lesson = memory.lesson_text(L)
    except Exception:  # noqa  memory must never break planning
        L, lesson = None, ""
    if lesson:
        say("Memory", f"Past raids: {lesson}.")
        stext = stext + "\nPAST RAID RESULTS (learn from them, don't repeat failures): " + lesson
    if tactician.rules_text(player):
        say("Chief Reviewer", f"House rules for this plan: {tactician.rules_text(player)}.")

    def over_budget():
        if use_llm and budget and time.time() - t0 > budget:
            if not usage["limited"]:
                usage["limited"] = True
                say("Chief Reviewer", f"Cost limit reached ({time.time() - t0:.0f}s of your {budget:.0f}s AI budget): "
                                      "stopping AI rounds and using what is verified.")
            return True
        return False

    plan, meta, verdict, feedback = None, {}, None, None
    for rnd in range(1, max_rounds + 1):
        if rnd > 1 and over_budget():
            break
        plan, meta = tactician.propose(rep, stext, th, player, feedback, plan, use_llm)
        usage["ai_calls"] += int(use_llm)
        say("Battle Tactician", f"Round {rnd} ({plan.get('_source')}, {meta.get('ms', 0)} ms): "
                                f"{plan.get('strategy_name')}. {plan.get('summary', '')}", plan)
        struct = critic.autofix_structure(plan, rep, buildings)
        if struct:
            say("Critic", "Structural auto-fix: " + "; ".join(struct) + ".")
        verdict = critic.review(plan, rep, buildings, th, player)
        if verdict["ok"]:
            fixes = critic.autofix_spells(plan, rep, th, player)
            if fixes:
                verdict = critic.review(plan, rep, buildings, th, player)
                say("Critic", "Spare spell space was unused while key threats were uncovered. Auto-fix added: "
                    + "; ".join(fixes) + ".")
            say("Critic", "Approved. " + (f"Warnings: {' | '.join(verdict['warnings'])}" if verdict["warnings"]
                                          else "No issues found."), verdict)
            spare = capacity(th)["spells"] - verdict["spell_space"]
            fixable = [w for w in verdict["warnings"] if not w.startswith("No freeze")]
            if verdict["warnings"] and not fixable:
                say("Critic", f"Remaining warnings are a spell-space trade-off ({verdict['spell_space']}/"
                              f"{capacity(th)['spells']} used). Accepting.")
            if use_llm and fixable and plan.get("_source") == "llm" and not over_budget():
                hints = list(fixable)
                for t in rep["key_threats"]:
                    if any(t["id"] in w for w in fixable):
                        hints.append(f"To cover {t['id']}: spell step with target_id {t['id']}, target_u {t['u']}, target_v {t['v']}.")
                hints.append(f"You have {spare} spell space free. Keep everything else the same.")
                usage["ai_calls"] += 1
                better, meta2 = tactician.propose(rep, stext, th, player, hints, plan, use_llm,
                                                  header="THE CRITIC APPROVED IT BUT RAISED THESE WARNINGS - IMPROVE IT")
                v2 = critic.review(better, rep, buildings, th, player)
                if v2["ok"] and len(v2["warnings"]) < len(verdict["warnings"]):
                    say("Battle Tactician", f"Improvement ({meta2.get('ms', 0)} ms): {better.get('summary', '')}", better)
                    say("Critic", "Improved plan approved. " + (f"Remaining warnings: {' | '.join(v2['warnings'])}"
                                                               if v2["warnings"] else "No issues left."), v2)
                    plan, verdict = better, v2
                else:
                    say("Critic", "Improvement attempt was not better; keeping the approved plan.", v2)
            break
        say("Critic", f"Rejected with {len(verdict['errors'])} error(s): " + " | ".join(verdict["errors"]), verdict)
        feedback = verdict["errors"]

    if verdict is None or not verdict["ok"]:
        plan = tactician.baseline_plan(rep, th, player)
        critic.autofix_structure(plan, rep, buildings)
        verdict = critic.review(plan, rep, buildings, th, player)
        say("Chief Reviewer", "Tactician could not fix all errors; switching to the verified rule-based plan.", plan)

    from . import raid
    timeline = raid.callouts(plan, rep)["timeline"]
    key = [c for c in timeline if c["kind"] in ("spell", "ability")][:4]
    cues = "; ".join(f"{int(c['t'] // 60)}:{int(c['t'] % 60):02d} {c['text']}" for c in key)
    army = ", ".join(f"{a['count']} {a['unit'].replace('_', ' ')}" for a in plan.get("army", []))
    overview = None
    if use_llm and not over_budget():
        usage["ai_calls"] += 1
        facts = {"strategy": plan.get("strategy_name"), "entry": plan.get("entry_side"), "army": plan.get("army"),
                 "spells": plan.get("spells"), "heroes": plan.get("heroes"), "scout": stext}
        overview = chat_text(CHIEF_SYS, json.dumps(facts))
        if overview:
            bad = grounding.check(overview, {**facts, "base": [f"{t['id']} {t['type']}" for t in rep["key_threats"]]})
            if bad:
                say("Critic", "Fact check: the Chief's draft " + "; ".join(bad[:3])
                    + ". Replaced it with the verified summary.")
                overview = None
    overview = overview or f"{plan['strategy_name']}: {plan.get('summary', '')}"
    risks = "; ".join(w.rstrip(".") for w in verdict["warnings"]) or "none flagged by the Critic"
    brief = (f"{overview}\n\n**Army:** {army}. **Entry:** {plan.get('entry_side', '?').replace('_', ' ')}.\n\n"
             f"**Key cues (verified timeline):** {cues or 'see Raid Mode'}.\n\n**Risks:** {risks}.")
    say("Chief Reviewer", brief)
    usage["seconds"] = round(time.time() - t0, 1)
    run_id = None
    try:
        run_id = memory.log_run(buildings, th, plan, verdict, plan.get("_source", ""), usage["ai_calls"],
                                usage["seconds"])
    except Exception:  # noqa
        pass
    return {"scout": rep, "ground": ground, "air": air, "plan": plan, "verdict": verdict, "log": log,
            "brief": brief, "usage": usage, "run_id": run_id, "lessons": lesson}
