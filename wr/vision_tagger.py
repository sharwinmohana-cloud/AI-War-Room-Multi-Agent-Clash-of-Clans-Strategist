"""AI auto-tagging with a local vision model (Ollama, e.g. qwen3-vl:8b).
The image is stretched to 1000x1000 so pixel and 0-1000 relative bbox conventions coincide.
Everything it returns is a SUGGESTION: the user verifies/edits in the table before the agents run."""
import base64
import json
import os
import re
import time

import cv2
import requests

from . import llm as _llm
from .gamedata import DEF, N

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

TARGETS = {
    "town hall": "town_hall", "inferno tower": "inferno_tower", "scattershot": "scattershot",
    "eagle artillery": "eagle_artillery", "air defense": "air_defense", "x-bow": "x_bow",
    "clan castle": "clan_castle", "monolith": "monolith", "wizard tower": "wizard_tower",
    "cannon": "cannon", "archer tower": "archer_tower", "mortar": "mortar", "bomb tower": "bomb_tower",
    "air sweeper": "air_sweeper",
}
SYN = {"inferno": "inferno_tower", "xbow": "x_bow", "x bow": "x_bow", "eagle": "eagle_artillery",
       "air defence": "air_defense", "wizard": "wizard_tower", "townhall": "town_hall", "cc": "clan_castle",
       "sweeper": "air_sweeper", "archer": "archer_tower", "scatter": "scattershot"}

SCHEMA = {"type": "object", "properties": {"objects": {"type": "array", "items": {"type": "object", "properties": {
    "label": {"type": "string", "enum": list(TARGETS)},
    "bbox_2d": {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4}},
    "required": ["label", "bbox_2d"]}, "maxItems": 35}}, "required": ["objects"]}

VILLAGE_ASK = ("FIRST output ONE box labelled \"village\" around the WHOLE village: every building and wall, from "
               "the outermost building on the left to the outermost on the right. Then ")
PROMPT = ("This is a Clash of Clans base screenshot. " + VILLAGE_ASK + "detect ONLY these key buildings: " + ", ".join(TARGETS) +
          ". List each building exactly once (a base has 1 town hall, 1 clan castle, at most 4 air defenses, "
          "3 inferno towers, 2 scattershots, 1 eagle artillery, 4 x-bows, 1 monolith, 5 wizard towers, up to 7 cannons, "
          "8 archer towers, 4 mortars, 2 bomb towers, 2 air sweepers). "
          "Stop when done. Ignore everything else. "
          "Output ONLY a JSON list like "
          "[{\"bbox_2d\": [x1, y1, x2, y2], \"label\": \"inferno tower\"}, ...] "
          "with pixel coordinates in this 1000x1000 image. No other text.")


def _label(raw):
    r = raw.lower().strip().replace("_", " ")
    if r in TARGETS:
        return TARGETS[r]
    for k, v in SYN.items():
        if k in r:
            return v
    for k, v in TARGETS.items():
        if k in r:
            return v
    return None


OBJ = re.compile(r'"label"\s*:\s*"([^"]+)"\s*,\s*"bbox_2d"\s*:\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,'
                 r'\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]')


CHUNK = re.compile(r"\{[^{}]*\}")
LABEL = re.compile(r'"label"\s*:\s*"([^"]+)"')
BOX = re.compile(r'"bbox(?:_2d)?"\s*:\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]')


def parse_objects(text):
    """Accepts {"objects":[...]}, a bare list, markdown fences, either key order, and truncated output."""
    objs = []
    for chunk in CHUNK.findall(text or ""):
        lab, box = LABEL.search(chunk), BOX.search(chunk)
        if lab and box:
            objs.append({"label": lab.group(1), "bbox_2d": [float(x) for x in box.groups()]})
    return objs


def free_gpu(keep):
    """Unload every other Ollama model so the vision model runs 100% on the GPU."""
    try:
        for m in requests.get(f"{HOST}/api/ps", timeout=5).json().get("models", []):
            if m["name"] != keep:
                requests.post(f"{HOST}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=30)
    except Exception:  # noqa
        pass


def detect(img_bgr, model="qwen3-vl:8b-instruct", timeout=180, precise=True, verify=True):
    """Returns pixel detections [{type, cx, cy, w, h, votes, verified}] in img_bgr coordinates, plus info.
    1. FIND      full frame (letterboxed, never squashed) -> village box + first candidates
    2. ZOOM      the village split into 4 overlapping close-up tiles, each scanned again (finds what pass 1 missed)
    3. VERIFY    every candidate cropped and shown to the model: "which building is this?" -> wrong ones dropped
                 or relabelled (the Vision Critic)
    4. RULES     impossible straight-line patterns removed; counts capped to what the game allows (to_buildings)"""
    if _llm.OFF:
        raise RuntimeError("Auto-Scout needs the local vision AI, which is off in this cloud demo. "
                           "Use the demo base, or click the 4 corners and tag buildings by hand.")
    from .llm import LOCK
    with LOCK:
        free_gpu(model)
        t0 = time.time()
        h, w = img_bgr.shape[:2]
        dets1, village, raw1, txt1 = _scan(img_bgr, model, timeout)
        if village is None:
            village = _village_only(img_bgr, model, timeout)
        cands = [dict(d, votes=1, src="full") for d in dets1]
        tiles_info = []
        if precise and village:
            x0, y0, x1, y1 = village
            mx, my = 0.06 * (x1 - x0), 0.06 * (y1 - y0)
            X0, Y0 = max(0, x0 - mx), max(0, y0 - my)
            X1, Y1 = min(w, x1 + mx), min(h, y1 + my)
            tw_, th_ = (X1 - X0) * 0.58, (Y1 - Y0) * 0.58
            for fx in (0, 1):
                for fy in (0, 1):
                    tx0 = int(X0 + fx * ((X1 - X0) - tw_)); ty0 = int(Y0 + fy * ((Y1 - Y0) - th_))
                    tx1, ty1 = int(tx0 + tw_), int(ty0 + th_)
                    if tx1 - tx0 < 40 or ty1 - ty0 < 40:
                        continue
                    try:
                        d2, _, raw2, txt2 = _scan(img_bgr[ty0:ty1, tx0:tx1], model, timeout, want_village=False)
                    except Exception as e:  # noqa  one bad tile must not sink the scan
                        tiles_info.append({"tile": [tx0, ty0, tx1, ty1], "error": str(e)[:120]})
                        continue
                    tiles_info.append({"tile": [tx0, ty0, tx1, ty1], "found": len(d2), "raw": raw2, "preview": txt2[:160]})
                    for d in d2:
                        cands.append(dict(d, cx=d["cx"] + tx0, cy=d["cy"] + ty0, votes=1, src="tile"))
        cands = _merge(cands)
        n_cands = len(cands)
        vinfo = {"checked": 0, "kept": n_cands, "relabelled": 0, "dropped": 0}
        if verify and cands:
            sure = [dict(d, verified=True) for d in cands if d.get("votes", 1) >= 2]   # seen by 2+ scans
            todo = [d for d in cands if d.get("votes", 1) < 2]
            checked, vinfo = _verify(img_bgr, todo, model, timeout) if todo else ([], vinfo)
            vinfo = dict(vinfo, confirmed_by_votes=len(sure))
            cands = sure + checked
        dets, dropped = _drop_columns(cands, w)
        return dets, {"ms": int((time.time() - t0) * 1000), "raw": raw1, "skipped": dropped, "village": village,
                      "pass1": len(dets1), "tiles": tiles_info, "candidates": n_cands, "verify": vinfo,
                      "suspicious_dropped": dropped, "used": "find + zoom + verify" if precise else "full frame",
                      "pass2": sum(t.get("found", 0) for t in tiles_info), "preview": txt1[:300]}


def _merge(cands):
    """Same building seen by several passes -> one candidate with a vote count (centre averaged).
    Different labels at the same spot are kept apart: the verifier decides."""
    out = []
    for d in sorted(cands, key=lambda d: -d["w"]):
        m = next((o for o in out if o["type"] == d["type"] and
                  abs(o["cx"] - d["cx"]) < 0.6 * max(o["w"], d["w"], 8) and
                  abs(o["cy"] - d["cy"]) < 0.6 * max(o["h"], d["h"], 8)), None)
        if m:
            n = m["votes"]
            m["cx"] = (m["cx"] * n + d["cx"]) / (n + 1)
            m["cy"] = (m["cy"] * n + d["cy"]) / (n + 1)
            m["votes"] = n + 1
        else:
            out.append(dict(d))
    return out


VERIFY_LABELS = list(TARGETS) + ["other"]


def _verify(img_bgr, cands, model, timeout, batch=16):
    """The Vision Critic: crop every candidate, upscale it, and ask 'which building is this?'.
    Naming one zoomed building is far easier for a small model than finding it in a whole base."""
    h, w = img_bgr.shape[:2]
    kept, relabelled, dropped, checked = [], 0, 0, 0
    for i in range(0, len(cands), batch):
        part = cands[i:i + batch]
        imgs = []
        for d in part:
            side = max(d["w"], d["h"], 12) * 1.8
            x0, y0 = int(max(0, d["cx"] - side / 2)), int(max(0, d["cy"] - side / 2))
            x1, y1 = int(min(w, d["cx"] + side / 2)), int(min(h, d["cy"] + side / 2))
            crop = img_bgr[y0:max(y1, y0 + 2), x0:max(x1, x0 + 2)]
            crop = cv2.resize(crop, (160, 160), interpolation=cv2.INTER_CUBIC)
            imgs.append(base64.b64encode(cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 92])[1]).decode())
        prompt = (f"You see {len(imgs)} numbered close-up images, each centred on ONE building from a Clash of Clans "
                  f"base (image 1 to image {len(imgs)}, in order). For each image, name the building in the CENTRE, "
                  f"choosing only from: {', '.join(VERIFY_LABELS)}. Use \"other\" for anything else (walls, "
                  f"collectors, storages, troops, decorations) or if unsure. Output ONLY a JSON list "
                  f"of {len(imgs)} strings in order, e.g. [\"inferno tower\", \"other\", ...]. /no_think")
        body = {"model": model, "stream": False, "think": False, "keep_alive": "10m",
                "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 400},
                "messages": [{"role": "user", "content": prompt, "images": imgs}]}
        answers = None
        try:
            r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
            if r.status_code == 400 and "think" in r.text:
                body.pop("think")
                r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
            txt = (r.json().get("message") or {}).get("content", "")
            m = re.search(r"\[.*\]", txt, re.S)
            if m:
                answers = [str(a) for a in json.loads(m.group(0))]
        except Exception:  # noqa
            answers = None
        if not answers or len(answers) != len(part):      # verifier unusable: keep this batch unverified
            kept += [dict(d, verified=False) for d in part]
            continue
        checked += len(part)
        for d, a in zip(part, answers):
            t = _label(a) if "other" not in a.lower() else None
            if t is None:
                dropped += 1
                continue
            if t != d["type"]:
                relabelled += 1
            kept.append(dict(d, type=t, verified=True))
    return kept, {"checked": checked, "kept": len(kept), "relabelled": relabelled, "dropped": dropped}


def _square(img):
    """Letterbox to a square (pad, don't stretch) and resize to 1000x1000. Returns (image, scale, pad_x, pad_y)."""
    h, w = img.shape[:2]
    s = max(h, w)
    px, py = (s - w) // 2, (s - h) // 2
    sq = cv2.copyMakeBorder(img, py, s - h - py, px, s - w - px, cv2.BORDER_CONSTANT, value=(40, 40, 40))
    return cv2.resize(sq, (1000, 1000), interpolation=cv2.INTER_AREA), s / 1000.0, px, py


def _scan(img_bgr, model, timeout, want_village=True):
    sq, k, px, py = _square(img_bgr)
    ok, buf = cv2.imencode(".jpg", sq, [cv2.IMWRITE_JPEG_QUALITY, 92])
    prompt = PROMPT if want_village else PROMPT.replace(VILLAGE_ASK, "")
    body = {"model": model, "stream": False, "think": False,
            "options": {"temperature": 0, "num_ctx": 6144, "num_predict": 2200, "repeat_penalty": 1.05},
            "keep_alive": "10m",
            "messages": [{"role": "user", "content": prompt + " /no_think", "images": [base64.b64encode(buf).decode()]}]}
    r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
    if r.status_code == 400 and "think" in r.text:
        body.pop("think")
        r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
    r.raise_for_status()
    msg = r.json().get("message", {})
    content = msg.get("content") or ""
    thinking = msg.get("thinking") or ""
    objs = parse_objects(content) or parse_objects(thinking)
    if not objs and thinking and not content:
        raise RuntimeError(f"'{model}' is a thinking model: it used all its tokens reasoning and gave no answer. "
                           f"Use the instruct version instead:  ollama pull qwen3-vl:8b-instruct")
    h, w = img_bgr.shape[:2]
    to_img = lambda x, y: (x * k - px, y * k - py)  # noqa
    dets, village = [], None
    for o in objs:
        lab = str(o.get("label", "")).lower()
        bb = o.get("bbox_2d") or []
        if len(bb) != 4:
            continue
        x1, y1 = to_img(*bb[:2])
        x2, y2 = to_img(*bb[2:])
        x1, x2 = sorted((max(0, x1), min(w, x2)))
        y1, y2 = sorted((max(0, y1), min(h, y2)))
        if "village" in lab or lab.strip() in ("base", "whole base"):
            if (x2 - x1) > 0.25 * w and (village is None or (x2 - x1) > (village[2] - village[0])):
                village = [x1, y1, x2, y2]
            continue
        t = _label(lab)
        if t not in DEF:
            continue
        d = {"type": t, "cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2, "w": abs(x2 - x1), "h": abs(y2 - y1)}
        if d["w"] <= 1 or any(e["type"] == t and abs(e["cx"] - d["cx"]) < d["w"] * 0.5 and
                              abs(e["cy"] - d["cy"]) < d["h"] * 0.5 for e in dets):
            continue
        dets.append(d)
    return dets, village, len(objs), content


def _village_only(img_bgr, model, timeout):
    """Short extra call when the main answer ran out before the village box. Returns [x0, y0, x1, y1] or None."""
    sq, k, px, py = _square(img_bgr)
    ok, buf = cv2.imencode(".jpg", sq, [cv2.IMWRITE_JPEG_QUALITY, 90])
    body = {"model": model, "stream": False, "think": False, "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 120},
            "messages": [{"role": "user", "images": [base64.b64encode(buf).decode()], "content":
                          "This is a Clash of Clans base. Output ONLY one JSON object "
                          "{\"bbox_2d\": [x1, y1, x2, y2], \"label\": \"village\"} boxing the WHOLE village (all buildings "
                          "and walls, outermost building to outermost building), in this 1000x1000 image. /no_think"}]}
    try:
        r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
        if r.status_code == 400 and "think" in r.text:
            body.pop("think")
            r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
        objs = parse_objects((r.json().get("message") or {}).get("content", ""))
    except Exception:  # noqa
        return None
    h, w = img_bgr.shape[:2]
    for o in objs:
        bb = o.get("bbox_2d") or []
        if len(bb) == 4:
            x1, y1, x2, y2 = bb[0] * k - px, bb[1] * k - py, bb[2] * k - px, bb[3] * k - py
            x1, x2 = sorted((max(0, x1), min(w, x2)))
            y1, y2 = sorted((max(0, y1), min(h, y2)))
            if (x2 - x1) > 0.25 * w:
                return [x1, y1, x2, y2]
    return None


def _drop_columns(dets, width):
    """Small vision models 'list' buildings along a straight line (a column, a row or a diagonal, evenly spaced)
    when they can't really find them. Real bases never look like that: keep the middle one, drop the rest."""
    out, dropped = [], 0
    for t in dict.fromkeys(d["type"] for d in dets):
        sure = [d for d in dets if d["type"] == t and d.get("verified")]   # the Vision Critic confirmed these
        out.extend(sure)
        group = [d for d in dets if d["type"] == t and not d.get("verified")]
        if len(group) >= 3 and _fake_line(group, width):
            group.sort(key=lambda d: (d["cx"], d["cy"]))
            out.append(group[len(group) // 2])
            dropped += len(group) - 1
            continue
        out.extend(group)
    return out, dropped


def _fake_line(group, width):
    """True when 3+ boxes lie on one straight line with (nearly) equal spacing."""
    import numpy as np
    P = np.array([[d["cx"], d["cy"]] for d in group], float)
    c = P.mean(0)
    _, sv, vt = np.linalg.svd(P - c)
    along = (P - c) @ vt[0]
    off = np.abs((P - c) @ vt[1])
    straight = off.max() < 0.012 * width                      # all on one line
    order = np.sort(along)
    gaps = np.diff(order)
    even = len(gaps) >= 2 and (gaps.max() - gaps.min()) < 0.35 * gaps.mean() + 1e-9
    return bool(straight and (even or len(group) >= 4))


# Most of each key building a base can have (TH13-17 maxima). Extra detections are AI mistakes.
MAX_COUNT = {"town_hall": 1, "clan_castle": 1, "eagle_artillery": 1, "monolith": 1, "inferno_tower": 3,
             "scattershot": 2, "air_defense": 4, "x_bow": 4, "wizard_tower": 5, "cannon": 7, "archer_tower": 8,
             "mortar": 4, "bomb_tower": 2, "air_sweeper": 2, "hidden_tesla": 5, "spell_tower": 3,
             "multi_archer_tower": 3, "ricochet_cannon": 2}
SCANNED = sorted(set(TARGETS.values()))
ID_PREFIX = {"town_hall": "TH", "clan_castle": "CC", "inferno_tower": "INF", "scattershot": "SCT", "eagle_artillery": "EAG",
             "air_defense": "AD", "x_bow": "XB", "wizard_tower": "WIZ", "air_sweeper": "SWP", "mortar": "MOR",
             "bomb_tower": "BT", "archer_tower": "ARC", "cannon": "CAN", "hidden_tesla": "TES", "monolith": "MON",
             "spell_tower": "SPT", "multi_archer_tower": "MAT", "ricochet_cannon": "RIC"}
CORE_TYPES = {"town_hall", "clan_castle", "eagle_artillery", "monolith", "inferno_tower", "scattershot", "x_bow"}


def sanity(buildings):
    """Merge duplicate detections (same type within 2 tiles) and cap counts at what the game allows, keeping
    the ones nearest the base centre (key defenses sit inside). Returns (clean, notes)."""
    notes, merged = [], []
    for b in buildings:
        dup = next((m for m in merged if m["type"] == b["type"]
                    and abs(m["u"] - b["u"]) < 2 and abs(m["v"] - b["v"]) < 2), None)
        if dup:
            dup["u"], dup["v"] = round((dup["u"] + b["u"]) / 2, 1), round((dup["v"] + b["v"]) / 2, 1)
            notes.append(f"merged a duplicate {b['type'].replace('_', ' ')}")
        else:
            merged.append(dict(b))
    if merged:
        cu = sum(b["u"] for b in merged) / len(merged)
        cv = sum(b["v"] for b in merged) / len(merged)
    out = []
    for t in dict.fromkeys(b["type"] for b in merged):
        core = t in CORE_TYPES   # core defenses sit inside: prefer central; outer ones (cannons...) don't
        group = sorted([b for b in merged if b["type"] == t],
                       key=lambda b: (b.get("_rank", (0, 0)), ((b["u"] - cu) ** 2 + (b["v"] - cv) ** 2) if core else 0))
        cap = MAX_COUNT.get(t, 99)
        if len(group) > cap:
            notes.append(f"dropped {len(group) - cap} extra {t.replace('_', ' ')} (max {cap})")
        for k, b in enumerate(group[:cap], 1):
            b["id"] = f"{ID_PREFIX.get(t, t[:3].upper())}{k}"
            b.pop("_rank", None)
            out.append(b)
    return out, notes


def to_buildings(dets, grid, offset=(0, 0), with_notes=False):
    out = []
    for d in dets:
        u, v = grid.to_tile(d["cx"] + offset[0], d["cy"] + offset[1])
        if not (-1 <= u <= N + 1 and -1 <= v <= N + 1):
            continue
        u, v = min(N, max(0.0, u)), min(N, max(0.0, v))   # just off the edge -> on the edge, so the plan uses it
        conf = "verified" if d.get("verified") else ("seen twice" if int(d.get("votes", 1)) > 1 else "unsure")
        out.append({"id": "", "type": d["type"], "u": round(u, 1), "v": round(v, 1), "source": "vision-AI",
                    "conf": conf, "_rank": (0 if d.get("verified", True) else 1, -int(d.get("votes", 1)))})
    clean, notes = sanity(out)
    return (clean, notes) if with_notes else clean


def autotag(img_bgr, grid, offset=(0, 0), model="qwen3-vl:8b-instruct", timeout=180):  # noqa
    dets, info = detect(img_bgr, model, timeout)
    return to_buildings(dets, grid, offset), info


def warm(model="qwen3-vl:8b-instruct"):
    """Load the vision model into GPU memory in the background, so the first AUTO-SCOUT skips the 30-60 s
    load time. Safe to call repeatedly; never raises."""
    import threading
    if _llm.OFF:
        return

    def _go():
        from .llm import LOCK
        try:
            with LOCK:
                free_gpu(model)
                requests.post(f"{HOST}/api/generate", json={"model": model, "keep_alive": "15m"}, timeout=180)
        except Exception:  # noqa
            pass
    threading.Thread(target=_go, daemon=True).start()
