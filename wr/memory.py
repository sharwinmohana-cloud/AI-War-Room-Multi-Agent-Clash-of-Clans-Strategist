"""War Room memory: every plan and every real raid result, stored in SQLite (data/warroom.db, built into Python).
The agents read it back: the Tactician gets 'lessons' in its prompt, and the Tournament scores
strategies with what actually happened in your past raids."""
import hashlib
import json
import os
import sqlite3
import time

from .gamedata import ROOT


def _db():
    path = os.environ.get("WR_DB") or str(ROOT / "data" / "warroom.db")
    con = sqlite3.connect(path, timeout=10, check_same_thread=False)
    con.execute("""CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, base_fp TEXT,
                   th INTEGER, strategy TEXT, style TEXT, entry_side TEXT, army TEXT, source TEXT, ok INTEGER,
                   warnings INTEGER, ai_calls INTEGER, seconds REAL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS results (run_id INTEGER, ts REAL, stars INTEGER, percent REAL,
                   note TEXT)""")
    return con


def fingerprint(buildings):
    """Same base -> same id, even if tags moved by a tile (key defenses only, positions rounded to 3 tiles)."""
    key = sorted((b["type"], round(b["u"] / 3), round(b["v"] / 3)) for b in buildings
                 if b["type"] in ("town_hall", "inferno_tower", "scattershot", "eagle_artillery", "air_defense",
                                  "x_bow", "clan_castle", "monolith"))
    return hashlib.sha1(json.dumps(key).encode()).hexdigest()[:12]


def style_of(plan):
    """A short label for the kind of attack, e.g. 'hog_rider+miner'."""
    from .gamedata import TROOPS
    top = sorted(plan.get("army", []), key=lambda a: -a["count"] * TROOPS.get(a["unit"], {}).get("space", 1))[:2]
    return "+".join(a["unit"] for a in top) or "unknown"


def log_run(buildings, th, plan, verdict, source="", ai_calls=0, seconds=0.0):
    with _db() as con:
        cur = con.execute("INSERT INTO runs (ts, base_fp, th, strategy, style, entry_side, army, source, ok, warnings,"
                          " ai_calls, seconds) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          (time.time(), fingerprint(buildings), th, plan.get("strategy_name", ""), style_of(plan),
                           plan.get("entry_side", ""), json.dumps(plan.get("army", [])), source,
                           int(bool(verdict.get("ok"))), len(verdict.get("warnings", [])), ai_calls, seconds))
        return cur.lastrowid


def log_result(run_id, stars, percent, note=""):
    stars, percent = int(max(0, min(3, stars))), float(max(0, min(100, percent)))
    with _db() as con:
        if not con.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone():
            raise ValueError(f"unknown run {run_id}")
        con.execute("INSERT INTO results VALUES (?,?,?,?,?)", (run_id, time.time(), stars, percent, note[:300]))


def history(limit=50):
    with _db() as con:
        rows = con.execute("""SELECT r.id, r.ts, r.strategy, r.style, r.entry_side, r.source, r.ok, r.ai_calls,
                              r.seconds, s.stars, s.percent, s.note FROM runs r LEFT JOIN results s ON s.run_id = r.id
                              ORDER BY r.id DESC LIMIT ?""", (limit,)).fetchall()
    keys = ["run", "ts", "strategy", "style", "entry_side", "source", "approved", "ai_calls", "seconds", "stars",
            "percent", "note"]
    return [dict(zip(keys, r)) for r in rows]


def lessons(buildings):
    """What memory knows that matters for THIS base: past results here, and how each attack style has done."""
    fp = fingerprint(buildings)
    with _db() as con:
        here = con.execute("""SELECT r.style, r.entry_side, s.stars, s.percent, s.note FROM runs r JOIN results s
                              ON s.run_id = r.id WHERE r.base_fp = ? ORDER BY s.ts DESC LIMIT 8""", (fp,)).fetchall()
        styles = con.execute("""SELECT r.style, COUNT(*), AVG(s.stars), AVG(s.percent) FROM runs r JOIN results s
                                ON s.run_id = r.id GROUP BY r.style""").fetchall()
    return {"base_fp": fp,
            "this_base": [{"style": a, "entry_side": b, "stars": c, "percent": d, "note": e} for a, b, c, d, e in here],
            "by_style": {a: {"raids": n, "avg_stars": round(s, 2), "avg_percent": round(p, 1)} for a, n, s, p in styles}}


def lesson_text(L):
    """Plain sentences for the agents (and the debate log). Empty string when memory has nothing useful."""
    parts = []
    for x in L["this_base"][:4]:
        parts.append(f"on THIS base, {x['style'].replace('+', ' + ')} from the {x['entry_side']} got "
                     f"{x['stars']} star(s), {x['percent']:.0f}%" + (f" ({x['note']})" if x["note"] else ""))
    for st_, v in sorted(L["by_style"].items(), key=lambda kv: -kv[1]["raids"])[:3]:
        parts.append(f"{st_.replace('+', ' + ')}: {v['avg_stars']} stars on average over {v['raids']} raid(s)")
    return "; ".join(parts)


def memory_points(L, plan):
    """-10..+10 tournament adjustment from real results (0 when memory has nothing on this style)."""
    style, side = style_of(plan), plan.get("entry_side")
    here = [x for x in L["this_base"] if x["style"] == style and x["entry_side"] == side]
    if here:
        avg = sum(x["stars"] for x in here) / len(here)
        return round((avg - 1.5) / 1.5 * 10), f"{len(here)} past raid(s) on this base"
    g = L["by_style"].get(style)
    if g:
        return round((g["avg_stars"] - 1.5) / 1.5 * 5), f"{g['raids']} past raid(s) with this army"
    return 0, "no past raids yet"


def version():
    """Changes whenever a raid result is saved (used to invalidate cached plans)."""
    try:
        with _db() as con:
            return con.execute("SELECT COUNT(*) FROM results").fetchone()[0]
    except Exception:  # noqa
        return -1
