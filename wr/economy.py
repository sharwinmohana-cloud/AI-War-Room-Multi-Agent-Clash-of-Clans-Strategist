"""Upgrade & Economy Agent: schedules builder/lab upgrades. Hard rule: no hero upgrade
overlaps a war window (heroes would be unavailable on war day). Times in hours from now."""
from dataclasses import dataclass, field


@dataclass
class Upgrade:
    name: str
    hours: float
    priority: int = 3            # 1 (highest) .. 5
    kind: str = "builder"        # builder | lab
    is_hero: bool = False
    cost: float = 0.0            # loot needed to START the upgrade
    res: str = "gold"            # gold | elixir | dark


@dataclass
class Plan:
    rows: list = field(default_factory=list)
    deferred: list = field(default_factory=list)
    alerts: list = field(default_factory=list)


HERO_WORDS = ("king", "queen", "warden", "champion", "minion prince")


def normalise(up):
    """Heroes are recognised by name; lab upgrades are never hero upgrades (guards against wrong ticks)."""
    name = up.name.lower()
    up.is_hero = up.kind != "lab" and (up.is_hero or any(w in name for w in HERO_WORDS))
    return up


def overlaps(a0, a1, wins):
    return any(a0 < w1 and w0 < a1 for w0, w1 in wins)


def earliest_start(t, hours, wins, is_hero):
    if not is_hero:
        return t
    # push the start past any war window it would overlap
    for _ in range(50):
        clash = [(w0, w1) for w0, w1 in wins if t < w1 and w0 < t + hours]
        if not clash:
            return t
        t = max(w1 for _, w1 in clash)
    return None


RES_NAME = {"gold": "Gold", "elixir": "Elixir", "dark": "Dark Elixir"}


def _fmt(x):
    x = float(x)
    return f"{x / 1e6:.2f}M" if x >= 1e6 else (f"{x / 1e3:.0f}k" if x >= 1e3 else f"{x:.0f}")


def schedule(builders_free_at, lab_free_at, upgrades, war_windows, horizon_h=24 * 14,
             loot=None, income=None, caps=None):
    """builders_free_at: hours until each builder is free (0 = idle now).
    loot / income / caps: {gold, elixir, dark} = what you have now, what you earn per hour, storage limits.
    An upgrade starts only when its builder is free, it is affordable, and (for heroes) it won't overlap war.
    Spending is booked conservatively, so the balance can never go negative (re-checked by verify())."""
    plan = Plan()
    loot = {k: float(v) for k, v in (loot or {}).items()}
    income = {k: float(v) for k, v in (income or {}).items()}
    spent = {k: 0.0 for k in RES_NAME}
    plan.loot = {"start": dict(loot), "income": dict(income), "caps": dict(caps or {})}

    def afford_at(res, cost):
        if cost <= 0 or res not in RES_NAME or not loot:
            return 0.0
        have = loot.get(res, 0.0) - spent[res]
        if have >= cost:
            return 0.0
        rate = income.get(res, 0.0)
        return (cost - have) / rate if rate > 0 else None
    free = list(builders_free_at)
    lab = lab_free_at
    for i, f in enumerate(free):
        if f == 0:
            plan.alerts.append(f"Builder {i + 1} is idle now.")
    if lab == 0:
        plan.alerts.append("Laboratory is idle now.")
    soon = [i for i, f in enumerate(free) if 0 < f <= 3]
    if soon:
        plan.alerts.append(f"{len(soon)} builder(s) finish within 3 hours: queue the next upgrade.")

    for up in sorted((normalise(u) for u in upgrades), key=lambda u: (u.priority, u.hours)):
        wait = afford_at(up.res, up.cost)
        if wait is None:
            plan.deferred.append((up.name, f"not enough {RES_NAME.get(up.res, up.res)} and no income to save it"))
            continue
        loot_note = f"waits {wait:.0f} h to save {_fmt(up.cost)} {RES_NAME.get(up.res, up.res)}" if wait > 0.5 else ""
        if up.kind == "lab":
            start = earliest_start(max(lab, wait), up.hours, war_windows, False)
            if start is None or start > horizon_h:
                plan.deferred.append((up.name, "beyond planning horizon"))
                continue
            plan.rows.append({"upgrade": up.name, "who": "Laboratory", "start_h": start, "end_h": start + up.hours,
                              "hero": False, "note": loot_note if start <= wait + 1e-9 and wait > 0.5 else "",
                              "cost": up.cost, "res": up.res})
            lab = start + up.hours
            if up.cost > 0 and up.res in spent:
                spent[up.res] += up.cost
            continue
        best = None
        for i, f in enumerate(free):
            s = earliest_start(max(f, wait), up.hours, war_windows, up.is_hero)
            if s is None:
                continue
            # earliest start first; on a tie, the builder that would sit idle the least (keeps free builders working)
            key = (s, s - f)
            if best is None or key < best[2]:
                best = (i, s, key)
        if best is None or best[1] > horizon_h:
            plan.deferred.append((up.name, "no slot avoids war days within horizon"))
            continue
        i, s, _ = best
        notes = []
        if up.is_hero and s > max(free[i], wait) + 1e-9:
            notes.append(f"delayed {s - max(free[i], wait):.0f} h so the hero is available for war")
        if wait > 0.5 and wait > free[i]:
            notes.append(loot_note)
        plan.rows.append({"upgrade": up.name, "who": f"Builder {i + 1}", "start_h": s, "end_h": s + up.hours,
                          "hero": up.is_hero, "note": "; ".join(notes), "cost": up.cost, "res": up.res})
        free[i] = s + up.hours
        if up.cost > 0 and up.res in spent:
            spent[up.res] += up.cost
    # storage-cap alerts: loot you are about to waste
    for r, cap in (caps or {}).items():
        rate, have = income.get(r, 0.0), loot.get(r, 0.0)
        if cap and rate > 0 and have < cap:
            first_spend = min((x["start_h"] for x in plan.rows if x.get("res") == r and x.get("cost")), default=None)
            full_in = (cap - have) / rate
            if full_in < 24 and (first_spend is None or first_spend > full_in):
                plan.alerts.append(f"{RES_NAME[r]} storage fills in {full_in:.0f} h and nothing spends it before then: "
                                   f"queue a {RES_NAME[r]} upgrade or you'll waste loot.")
        elif cap and have >= cap:
            plan.alerts.append(f"{RES_NAME[r]} storage is FULL: you're wasting loot right now.")
    return plan


def verify(plan, war_windows):
    """Chief Reviewer check: independent re-check of the hard rule."""
    bad = [r["upgrade"] for r in plan.rows if r["hero"] and overlaps(r["start_h"], r["end_h"], war_windows)]
    by_who = {}
    for r in plan.rows:
        by_who.setdefault(r["who"], []).append((r["start_h"], r["end_h"], r["upgrade"]))
    double = []
    for who, js in by_who.items():
        js.sort()
        for (a0, a1, n1), (b0, b1, n2) in zip(js, js[1:]):
            if b0 < a1 - 1e-9:
                double.append(f"{who}: {n1} and {n2} overlap")
    # loot ledger: at every start, money on hand (start + income x time - earlier spends) must cover the cost
    broke = []
    L = getattr(plan, "loot", None) or {}
    if L.get("start"):
        for r in RES_NAME:
            events = sorted((x["start_h"], x["cost"], x["upgrade"]) for x in plan.rows
                            if x.get("res") == r and x.get("cost"))
            paid = 0.0
            for t, c, n in events:
                paid += c
                if L["start"].get(r, 0.0) + L["income"].get(r, 0.0) * t - paid < -1e-6:
                    broke.append(f"{n} starts before you can afford it")
    return {"hero_conflicts": bad, "double_booked": double, "unaffordable": broke,
            "ok": not bad and not double and not broke}


def explain(plan, war_windows):
    """Plain-language summary built from the verified schedule (no LLM, so it cannot misstate a fact)."""
    def h(x):
        return f"{x:g}h"
    lines = []
    heroes = [r for r in plan.rows if r["hero"]]
    if war_windows:
        last_end = max(b for _, b in war_windows)
        lines.append(f"War runs {', '.join(h(a) + '-' + h(b) for a, b in war_windows)}.")
        if heroes:
            lines.append("Heroes stay available for every war attack: " + "; ".join(
                f"{r['upgrade']} starts at {h(r['start_h'])} on {r['who']}" for r in heroes) + ".")
        others = [r for r in plan.rows if not r["hero"] and r["start_h"] < last_end and r["who"] != "Laboratory"]
        if others:
            lines.append("Builders keep working during war: " + ", ".join(
                f"{r['upgrade']} ({r['who']}, from {h(r['start_h'])})" for r in others) + ".")
    lab = [r for r in plan.rows if r["who"] == "Laboratory"]
    if lab:
        lines.append("Laboratory: " + " then ".join(f"{r['upgrade']} ({h(r['start_h'])}-{h(r['end_h'])})" for r in lab) + ".")
    if plan.rows:
        done = max(r["end_h"] for r in plan.rows)
        lines.append(f"Everything finishes in {h(done)} (about {done / 24:.1f} days).")
    waits = [r for r in plan.rows if "save" in r.get("note", "")]
    if waits:
        lines.append("Waiting on loot: " + "; ".join(f"{r['upgrade']} ({r['note']})" for r in waits) + ".")
    for name, why in plan.deferred:
        lines.append(f"Deferred: {name} ({why}).")
    return " ".join(lines)


def naive_schedule(builders_free_at, lab_free_at, upgrades):
    """What most players do: start each upgrade (by priority) on the first free builder, ignoring war and loot."""
    free = list(builders_free_at) or [0.0]
    lab = float(lab_free_at)
    rows = []
    for up in sorted((normalise(u) for u in upgrades), key=lambda u: (u.priority, u.hours)):
        if up.kind == "lab":
            rows.append({"upgrade": up.name, "who": "Laboratory", "start_h": lab, "end_h": lab + up.hours, "hero": False,
                         "cost": up.cost, "res": up.res})
            lab += up.hours
            continue
        i = min(range(len(free)), key=lambda j: free[j])
        rows.append({"upgrade": up.name, "who": f"Builder {i + 1}", "start_h": free[i], "end_h": free[i] + up.hours,
                     "hero": up.is_hero, "cost": up.cost, "res": up.res})
        free[i] += up.hours
    return rows


def metrics(rows, war_windows, loot=None, income=None):
    """Scores a schedule: hero hours lost during war, upgrades started before they're affordable, finish time."""
    war_h = 0.0
    for r in rows:
        if r["hero"]:
            for w0, w1 in war_windows:
                war_h += max(0.0, min(r["end_h"], w1) - max(r["start_h"], w0))
    broke = 0
    if loot:
        for res in RES_NAME:
            paid = 0.0
            for r in sorted((r for r in rows if r.get("res") == res and r.get("cost")), key=lambda r: r["start_h"]):
                paid += r["cost"]
                if loot.get(res, 0) + (income or {}).get(res, 0) * r["start_h"] - paid < -1e-6:
                    broke += 1
    heroes_in_war = sorted({r["upgrade"] for r in rows if r["hero"] and overlaps(r["start_h"], r["end_h"], war_windows)})
    return {"hero_hours_lost_in_war": round(war_h, 1), "heroes_asleep_on_war_day": heroes_in_war,
            "started_before_affordable": broke, "finish_h": round(max((r["end_h"] for r in rows), default=0), 1)}


def compare(builders_free_at, lab_free_at, upgrades, war_windows, plan, loot=None, income=None):
    """Before/after proof: the naive schedule vs the War Room schedule, measured the same way."""
    naive = metrics(naive_schedule(builders_free_at, lab_free_at, upgrades), war_windows, loot, income)
    ours = metrics(plan.rows, war_windows, loot, income)
    return {"naive": naive, "war_room": ours,
            "saved_hero_hours": round(naive["hero_hours_lost_in_war"] - ours["hero_hours_lost_in_war"], 1),
            "avoided_unaffordable": naive["started_before_affordable"] - ours["started_before_affordable"],
            "finish_delta_h": round(ours["finish_h"] - naive["finish_h"], 1)}
