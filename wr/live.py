"""Live raid adaptation: the player taps what happens during the attack ("Inferno down", "Queen died",
"push stalled", "Castle troops out") and the remaining callouts are re-planned on the spot.
Every change is applied to the plan and re-checked by the Critic, so a live change can't break the rules."""
import copy

from . import critic

OFFENSIVE = {"freeze", "lightning", "earthquake"}
SUPPORT = ("rage", "haste", "healing", "jump", "invisibility")
HERO_NAME = {"barbarian_king": "King", "archer_queen": "Queen", "grand_warden": "Warden",
             "royal_champion": "Champion", "minion_prince": "Minion Prince"}


def _steps_of(item):
    if item.get("steps"):
        return list(item["steps"])
    return [item["step"]] if item.get("step") is not None else []


def adapt(plan, scout, buildings, timeline, now, event, target=None, destroyed=(), th=13, player=None):
    """Returns {timeline, plan, changes, say, verdict}. `timeline` is the current callout list; only items at or after
    `now` are changed. `destroyed` = ids already reported down earlier in this raid."""
    plan = copy.deepcopy(plan)
    tl = [dict(i) for i in timeline]
    steps = {s["order"]: s for s in plan.get("steps", [])}
    down = set(destroyed) | ({target} if event == "defense_down" and target else set())
    future = [i for i in tl if i["t"] >= now]
    changes, say = [], []

    def items_for(order, kinds=("spell", "ability", "deploy", "ready")):
        return [i for i in future if order in _steps_of(i) and i["kind"] in kinds]

    def drop_step(order):
        for i in items_for(order):
            if len(_steps_of(i)) > 1:                       # merged cue: keep the other parts
                st = steps[order]
                i["steps"] = [x for x in _steps_of(i) if x != order]
                i["text"] = " + ".join(p for p in i["text"].replace(" now!", "").split(" + ")
                                       if st.get("target_id", "~") not in p and st["unit"].split("_")[0] not in p.lower()) + (
                    " now!" if i["kind"] in ("spell", "ability") else "")
            else:
                tl.remove(i)
        plan["steps"] = [s for s in plan["steps"] if s["order"] != order]

    def pull(order, t_new, label):
        for i in items_for(order):
            if i["kind"] == "ready":
                if t_new - 2.5 >= now:
                    i["t"] = round(t_new - 2.5, 1)
                else:
                    tl.remove(i)
            else:
                i["t"] = round(t_new, 1)
        changes.append(label)

    def next_future(pred):
        cands = sorted((i for i in future if i["kind"] in ("spell", "ability") and any(pred(steps[o]) for o in _steps_of(i)
                                                                                      if o in steps)), key=lambda i: i["t"])
        for i in cands:
            for o in _steps_of(i):
                if o in steps and pred(steps[o]):
                    return o, i
        return None, None

    if event == "defense_down" and target:
        hit = [o for o, s in steps.items() if s["action"] == "spell" and s.get("target_id") == target and s["unit"] in OFFENSIVE
               and items_for(o, ("spell",))]
        if not hit:
            say.append(f"{target} down. Nothing in the plan was aimed at it, so carry on.")
        frozen_next = {s.get("target_id") for s in steps.values() if s["action"] == "spell" and s["unit"] == "freeze"}
        for o in hit:
            s = steps[o]
            spare = next((t for t in scout.get("key_threats", []) if t["id"] not in down and t["id"] not in frozen_next
                          and (s["unit"] != "lightning" or t["type"] == "air_defense")), None)
            if spare:
                old = s["target_id"]
                s["target_id"], s["target_u"], s["target_v"] = spare["id"], spare["u"], spare["v"]
                s["reason"] = f"{old} went down early: spell moved to {spare['id']}"
                for i in items_for(o):
                    i["text"] = i["text"].replace(old, spare["id"])
                frozen_next.add(spare["id"])
                changes.append(f"{s['unit'].title()} moved from {old} to {spare['id']}")
                say.append(f"{old} is down! Save the {s['unit']} for {spare['id']}.")
            else:
                drop_step(o)
                changes.append(f"{s['unit'].title()} on {target} cancelled (it's already down)")
                say.append(f"{target} is down! Keep that {s['unit']} for later.")
    elif event == "hero_down" and target:
        name = HERO_NAME.get(target, target.replace("_", " ").title())
        for o, s in list(steps.items()):
            if s["action"] == "ability" and s["unit"] == target and items_for(o):
                drop_step(o)
                changes.append(f"{name} ability removed (hero is down)")
        o, i = next_future(lambda s: s["unit"] in ("healing", "rage") and s["action"] == "spell")
        if o:
            pull(o, now + 2, f"{steps[o]['unit'].title()} pulled to {int((now + 2) // 60)}:{int((now + 2) % 60):02d} to save the push")
            say.append(f"{name} is down! {steps[o]['unit'].title()} on the push in 2 seconds.")
        else:
            say.append(f"{name} is down. No support spell left: commit the rest of your army behind the push now.")
    elif event == "push_stalled":
        o, i = next_future(lambda s: s["action"] == "spell" and s["unit"] in SUPPORT)
        if o:
            pull(o, now + 2, f"{steps[o]['unit'].title()} pulled earlier to restart the push")
            say.append(f"Push stalled! {steps[o]['unit'].title()} in 2 seconds.")
        o2, _ = next_future(lambda s: s["action"] == "ability")
        if o2:
            pull(o2, now + 3, f"{HERO_NAME.get(steps[o2]['unit'], steps[o2]['unit'])} ability pulled earlier")
            say.append(f"Then {HERO_NAME.get(steps[o2]['unit'], 'hero')} ability.")
        if not o and not o2:
            say.append("Push stalled and nothing is left to pull forward: drop your remaining troops behind the push now.")
    elif event == "cc_out":
        o, i = next_future(lambda s: s["action"] == "spell" and s["unit"] == "poison")
        if o:
            pull(o, now + 2, "Poison pulled forward onto the Clan Castle troops")
            say.append("Castle troops are out! Poison them in 2 seconds.")
        else:
            say.append("Castle troops are out and you have no Poison: keep heroes and the push together, don't chase them.")
    else:
        say.append("I didn't recognise that event.")

    tl.sort(key=lambda i: i["t"])
    for k, s in enumerate(sorted(plan["steps"], key=lambda s: s["order"]), 1):
        s["order"] = s["order"]  # orders kept stable so timeline references stay valid
    verdict = critic.review(plan, scout, buildings, th, player)
    return {"timeline": tl, "plan": plan, "changes": changes, "say": " ".join(say), "verdict": verdict,
            "destroyed": sorted(down)}


# ---------------------------------------------------------------- guardrail self-test
def guardrail_test(scout, buildings, th, player):
    """Sends the Critic a plan with six deliberate rule breaks and reports which were caught, auto-fixed or rejected.
    Proves the guardrails work without relying on the language model making a mistake on stage."""
    from . import tactician
    from .gamedata import TROOPS
    p = dict(player or {})
    heroes = list(p.get("heroes") or ["barbarian_king", "archer_queen", "grand_warden"])
    p["heroes_upgrading"] = ["archer_queen"]
    p["heroes_available"] = [h for h in heroes if h != "archer_queen"]
    base_rules = dict(p.get("rules") or {})
    p["rules"] = {}
    good = tactician.baseline_plan(scout, th, p)
    p["rules"] = dict(base_rules, banned_troops=sorted(set(base_rules.get("banned_troops", [])) | {"miner"}))
    plan = copy.deepcopy(good)
    locked = next((u for u in ("electro_titan", "root_rider", "dragon_rider", "yeti", "headhunter") if u not in (p.get("troops") or [])), None)
    entry = next(s for s in plan["steps"] if s["action"] == "deploy")
    core = scout.get("key_threats", [{}])[0]
    nxt = max(s["order"] for s in plan["steps"]) + 1
    defects = []
    plan["army"].append({"unit": "hog_rider", "count": 40}); defects.append(("Army bigger than the camps", "capacity"))
    if locked:
        plan["army"].append({"unit": locked, "count": 1}); defects.append((f"{locked.replace('_', ' ').title()} that isn't unlocked", locked))
    if not any(a["unit"] == "miner" for a in plan["army"]):
        plan["army"].append({"unit": "miner", "count": 2})
    defects.append(("Miner, which your house rules ban", "rule"))
    entry["target_u"], entry["target_v"] = core.get("u", 22), core.get("v", 22)
    defects.append(("Troops dropped inside the base (red zone)", "red no-deploy zone"))
    plan["steps"].append({"order": nxt, "action": "deploy", "unit": "archer_queen", "target_u": -1.5, "target_v": 22,
                          "timing": "0:10", "reason": "injected"})
    defects.append(("Archer Queen deployed while she's upgrading", "upgrading"))
    plan["steps"].append({"order": nxt + 1, "action": "spell", "unit": "earthquake", "target_u": 22, "target_v": 22,
                          "target_id": core.get("id"), "timing": "0:20", "reason": "injected"})
    defects.append(("Earthquake cast but never brought", "earthquake"))
    first = critic.review(plan, scout, buildings, th, p)
    errs = " | ".join(first["errors"]).lower()
    report = []
    for label, key in defects:
        caught = key.lower().replace("_", " ") in errs.replace("_", " ") or key.lower() in errs
        report.append({"defect": label, "caught": caught})
    fixed = copy.deepcopy(plan)
    fixes = critic.autofix_structure(fixed, scout, buildings)
    after = critic.review(fixed, scout, buildings, th, p)
    replacement = tactician.baseline_plan(scout, th, p)
    critic.autofix_structure(replacement, scout, buildings)
    rv = critic.review(replacement, scout, buildings, th, p)
    return {"defects": report, "caught": sum(r["caught"] for r in report), "total": len(report),
            "critic_errors": first["errors"], "autofixes": fixes, "still_rejected_after_fixes": not after["ok"],
            "replacement_ok": rv["ok"], "replacement": replacement}
