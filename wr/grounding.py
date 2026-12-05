"""Hallucination guard: checks AI-written text against the facts the code computed.
Anything the AI names (troop, spell, hero, defense, building id like INF2, a time like 0:15, or a count like
'27 hog riders') must appear in the facts (or in the user's own question). Otherwise the text is rejected."""
import json
import re

from .gamedata import DATA, DEF, SPELLS, TROOPS

GENERIC = {"giant bomb", "air bomb", "seeking air mine", "spring trap", "skeleton trap", "tornado trap", "bomb",
           "wall", "walls", "trap", "traps"}


def _vocab():
    names = set(TROOPS) | set(SPELLS) | set(DATA["heroes"]) | set(DEF)
    return sorted((n.replace("_", " ") for n in names), key=len, reverse=True)


VOCAB = _vocab()
ID_RE = re.compile(r"\b([A-Z]{2,4}\d{1,2})\b")
TIME_RE = re.compile(r"\b(\d:[0-5]\d)\b")


def _pattern(name):
    return re.compile(r"\b" + re.escape(name).replace(r"\ ", r"[\s_]+") + r"(?:s|es)?\b", re.I)


PATTERNS = [(n, _pattern(n)) for n in VOCAB]
GEN_PATTERNS = [_pattern(g) for g in sorted(GENERIC, key=len, reverse=True)]


def mentions(text):
    """Game names mentioned in text (longest match wins: 'archer queen' is not also 'archer')."""
    t = text
    for g in GEN_PATTERNS:
        t = g.sub(" ", t)
    found = set()
    for name, pat in PATTERNS:
        if pat.search(t):
            found.add(name)
            t = pat.sub(" ", t)
    return found


def counts(text):
    """'27 Hog Riders' / '3x Freeze' -> {('hog rider', 27), ('freeze', 3)}"""
    out = set()
    for name, _ in PATTERNS:
        for m in re.finditer(r"\b(\d{1,3})\s*x?\s*" + re.escape(name).replace(r"\ ", r"[\s_]+") + r"(?:s|es)?\b",
                             text, re.I):
            out.add((name, int(m.group(1))))
    return out


NUM_RE = re.compile(r"(?<![\w.:#])(\d+(?:\.\d+)?)(?![\w:])")


def _nums(text):
    out = set()
    for m in NUM_RE.findall(text or ""):
        try:
            out.add(float(m))
        except ValueError:
            pass
    return out


def check(text, facts, question="", numbers=True):
    """Returns a list of problems (empty = every claim is backed by the facts).
    numbers=True: every number above 5 in the text (a stat, cost, range, count, level) must also appear in the
    facts or the question, so the AI can't invent game statistics."""
    if not text:
        return ["empty answer"]
    ftxt = json.dumps(facts, default=str) if not isinstance(facts, str) else facts
    allowed = mentions(ftxt.replace("_", " ")) | mentions(question)
    problems = [f"mentions {n}, which isn't in the facts" for n in sorted(mentions(text) - allowed)]
    fids = set(ID_RE.findall(ftxt)) | set(ID_RE.findall(question))
    problems += [f"mentions {i}, which isn't on this base" for i in sorted(set(ID_RE.findall(text)) - fids)]
    ftimes = set(TIME_RE.findall(ftxt)) | set(TIME_RE.findall(question))
    problems += [f"gives a time {t} that isn't in the verified timeline" for t in sorted(set(TIME_RE.findall(text)) - ftimes)]
    if numbers:
        known = _nums(ftxt) | _nums(question)
        for n in sorted(_nums(TIME_RE.sub(" ", text))):
            if n > 5 and n not in known:
                problems.append(f"states the number {n:g}, which isn't in the game data or your plan")
    fcounts = counts(ftxt.replace("_", " ")) | counts(question)
    if isinstance(facts, dict):   # also accept structured counts, e.g. {"unit": "hog_rider", "count": 27}
        for k in ("army", "spells"):
            for a in facts.get(k, []) or []:
                n = (a.get("unit") or a.get("spell") or "").replace("_", " ")
                fcounts.add((n, int(a.get("count", -1))))
    for name, n in counts(text):
        known = {c for (nm, c) in fcounts if nm == name}
        if known and n not in known:
            problems.append(f"says {n} {name}, but the plan has {', '.join(map(str, sorted(known)))}")
    return problems
