"""AI War Room - backend API.

Run:   uvicorn api.main:app --host 0.0.0.0 --port 8000
Docs:  http://localhost:8000/docs   (interactive, try every endpoint in the browser)
"""
import base64
import json
import os
from pydantic import BaseModel, Field
import queue

import requests
import tempfile
import threading
import time
from typing import List, Optional

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from wr import autocal, chat, critic, live, economy, framepick, llm, memory, raid, render, scout, vision_tagger, tournament
from wr.coc_api import fetch_player, summarise, war_windows
from wr.gamedata import N
from wr.geometry import MapGrid
from wr.warroom import run_attack

from .schemas import (Building, CalloutRequest, ConvertRequest, Corners, PlanRequest, PlayerRef, ScheduleRequest,
                      ScoutRequest, WarRequest, gamedata_out)

VERSION = "2.0.1"
from os import environ as _os_env  # noqa: E402
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_VIDEO_BYTES = int(_os_env.get("WR_MAX_VIDEO_MB", "200")) * 1024 * 1024

app = FastAPI(title="AI War Room API", version=VERSION,
              description="Multi-agent Clash of Clans war planner: Scout, Tactician, Critic, Economy, Chief Reviewer. "
                          "All game facts are computed by code; the local LLM only proposes and explains.")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("WR_CORS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


# ---------------------------------------------------------------- helpers
@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"error": "invalid_input", "detail": str(exc)})


@app.exception_handler(Exception)
async def any_error(_: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"error": "internal_error", "detail": str(exc)[:300]})


def _jsonable(o):
    if isinstance(o, np.ndarray):
        return o.round(2).tolist()
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items() if not str(k).startswith("_")}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    return o


def _player(ref: Optional[PlayerRef]):
    if ref is None:
        return None, "none"
    raw, src = fetch_player(ref.tag, ref.token)
    p = summarise(raw, ref.heroes_upgrading)
    if ref.rules:
        p["rules"] = ref.rules
    if ref.army:
        p["army_fixed"], p["spells_fixed"] = ref.army, ref.spells
        p["troops"] = sorted(set(p["troops"]) | {a.get("unit") for a in ref.army})
        p["spells"] = sorted(set(p["spells"]) | {x.get("spell") for x in ref.spells})
    return p, src


async def _read_image(f: UploadFile):
    data = await f.read()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "image larger than 15 MB")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "could not decode image (use PNG or JPG)")
    return img


def _grid(c: Corners):
    g = MapGrid(*c.as_list())
    if not np.isfinite(g.Minv).all():
        raise HTTPException(422, "corners are degenerate")
    return g


def _result_payload(r, pinfo, include_coverage):
    out = {"scout": r["scout"], "plan": r["plan"], "verdict": r["verdict"], "brief": r["brief"],
           "debate": [{"agent": m["agent"], "t": m["t"], "text": m["text"]} for m in r["log"]],
           "player_source": pinfo, "run_id": r.get("run_id"), "usage": r.get("usage"),
           "lessons": r.get("lessons", "")}
    src = str(r["plan"].get("_source", "rule-based"))
    out["plan_source"] = "llm" if src == "llm" else ("fallback" if "unavailable" in src else "rule-based")
    if out["plan_source"] == "fallback":
        out["fallback_reason"] = src
    if include_coverage:
        out["coverage"] = {"ground": r["ground"], "air": r["air"]}
    return _jsonable(out)


# ---------------------------------------------------------------- caches (demo speed)
import hashlib as _hashlib  # noqa: E402
from collections import OrderedDict as _OD  # noqa: E402

_CACHE = {"plan": _OD(), "scan": _OD()}
_CACHE_MAX = 24


def _ckey(*parts):
    return _hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def _cget(kind, key):
    c = _CACHE[kind]
    if key in c:
        c.move_to_end(key)
        return c[key]
    return None


def _cput(kind, key, val):
    c = _CACHE[kind]
    c[key] = val
    c.move_to_end(key)
    while len(c) > _CACHE_MAX:
        c.popitem(last=False)


def _plan_key(req, p):
    blds = sorted((b.type, round(b.u, 1), round(b.v, 1)) for b in req.buildings)
    pl = {k: p.get(k) for k in ("troops", "spells", "heroes_available", "rules", "army_fixed", "spells_fixed")}
    return _ckey(blds, req.th, pl, req.use_llm, req.max_rounds, req.model or llm.current_model(), memory.version())


@app.on_event("startup")
def _warm_on_start():
    llm.warm()   # planner model loads in the background while the UI opens


class WarmRequest(BaseModel):
    kind: str = Field("planner", pattern="^(planner|vision)$")
    model: Optional[str] = None


@app.post("/warm", tags=["meta"])
def warm(req: WarmRequest):
    """Start loading a model into GPU memory in the background. Returns immediately."""
    if req.kind == "vision":
        vision_tagger.warm(req.model or "qwen3-vl:8b-instruct")
    else:
        llm.warm(req.model)
    return {"ok": True, "warming": req.kind}


# ---------------------------------------------------------------- meta
@app.get("/health", tags=["meta"])
def health():
    """Backend + Ollama status. Call on app start; show a banner if ollama.ok is false (planner falls back to rules)."""
    return {"ok": True, "version": VERSION, "cloud": llm.OFF, "ollama": llm.status(), "default_model": llm.current_model()}


@app.get("/gamedata", tags=["meta"])
def gamedata():
    """Defense types (with ranges/colors), troops, spells, heroes, capacities, plus the most of each building a base
    can have (max_count) and which types the AI vision scan looks for (ai_scans). Use for dropdowns and legends."""
    out = dict(gamedata_out())
    out["max_count"] = vision_tagger.MAX_COUNT
    out["ai_scans"] = vision_tagger.SCANNED
    out["id_prefix"] = vision_tagger.ID_PREFIX
    return out


@app.get("/demo/base", tags=["meta"])
def demo_base():
    """A ready-made TH13 base (tile coordinates) for testing the UI without a screenshot."""
    from wr.gamedata import ROOT
    return json.loads((ROOT / "data" / "sample_base.json").read_text())


# ---------------------------------------------------------------- player
@app.post("/player", tags=["player"])
def player(ref: PlayerRef):
    """Real troop/spell/hero levels from the official API (falls back to cache, then the sample player)."""
    p, src = _player(ref)
    return {"player": p, "source": src}


# ---------------------------------------------------------------- map / geometry
@app.post("/map/convert", tags=["map"])
def convert(req: ConvertRequest):
    """Convert screenshot clicks to tile coordinates (and back), given the 4 corner clicks.
    Frontend flow: user clicks 4 corners -> each later click is converted here -> becomes a Building."""
    g = _grid(req.corners)
    return {"fit_error_px": round(g.fit_error_px(), 2),
            "tiles": [[round(c, 2) for c in g.to_tile(*p)] for p in req.pixels],
            "pixels": [[round(c, 1) for c in g.to_px(*t)] for t in req.tiles],
            "on_map": [bool(-0.5 <= u <= N + 0.5 and -0.5 <= v <= N + 0.5)
                       for u, v in (g.to_tile(*p) for p in req.pixels)]}


@app.post("/map/autocalibrate", tags=["map"])
async def autocalibrate(image: UploadFile = File(...), model: str = Form("qwen3-vl:8b-instruct"),
                        mode: str = Form("precise")):
    """Vision model finds the village and key defenses; corners are computed automatically.
    mode=fast: one scan (~40 s). mode=precise: find + 4 zoomed tiles + per-building verification (1-3 min).
    Same image + model + mode again -> cached answer instantly. Returns corners + buildings for the user to review."""
    data = await image.read()
    if not data:
        raise HTTPException(400, "empty image")
    if mode not in ("fast", "precise"):
        raise HTTPException(422, "mode must be 'fast' or 'precise'")
    key = _ckey(_hashlib.sha1(data).hexdigest(), model, mode)
    hit = _cget("scan", key)
    if hit:
        return dict(hit, cached=True)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "could not read that image (use PNG or JPG)")
    precise = mode == "precise"
    try:
        dets, info = vision_tagger.detect(img, model, timeout=120, precise=precise, verify=precise)
    except requests.exceptions.ConnectionError:
        raise HTTPException(503, "The local AI (Ollama) isn't running. Start Ollama, or click the 4 corners and tag by hand.")
    except requests.exceptions.HTTPError as e:
        msg = str(e)
        if "404" in msg:
            raise HTTPException(503, f"The vision model '{model}' isn't installed. Run:  ollama pull {model}")
        raise HTTPException(502, f"The vision model failed: {msg[:200]}")
    except requests.exceptions.Timeout:
        raise HTTPException(504, "The vision model took too long. Try Fast mode, or click the 4 corners.")
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    grid, cinfo = autocal.calibrate(img, dets, info.get("village"))
    if grid is None:
        raise HTTPException(422, f"auto-calibration failed: {cinfo}. Ask the user to click the 4 corners.")
    corners = {k: [round(c, 1) for c in grid.to_px(*t)]
               for k, t in zip(("top", "right", "bottom", "left"), [(0, 0), (N, 0), (N, N), (0, N)])}
    out = {"corners": corners, "buildings": vision_tagger.to_buildings(dets, grid), "calibration": cinfo, "mode": mode,
           "vision": {k: v for k, v in info.items() if k in ("ms", "raw", "skipped", "candidates", "verify",
                                                                "suspicious_dropped", "pass1", "pass2")}}
    out = _jsonable(out)
    _cput("scan", key, out)
    return out


@app.post("/map/tag", tags=["map"])
async def tag(image: UploadFile = File(...), corners: str = Form(..., description="JSON Corners object"),
              model: str = Form("qwen3-vl:8b-instruct")):
    """EXPERIMENTAL. Vision-model tagging with user-provided corners."""
    img = await _read_image(image)
    g = _grid(Corners(**json.loads(corners)))
    found, info = vision_tagger.autotag(img, g, (0, 0), model)
    return {"buildings": found, "vision": {k: v for k, v in info.items() if k in ("ms", "raw", "skipped")}}


@app.post("/video/best", tags=["map"])
async def video_best(video: UploadFile = File(...)):
    """Auto-pick the steadiest, sharpest, fully zoomed-out view (about 1 s, no AI) and return it as a clean PNG
    (median of up to 5 steady neighbouring frames). Feed the PNG to /map/autocalibrate to finish auto-scouting."""
    data = await video.read()
    if len(data) > MAX_VIDEO_BYTES:
        raise HTTPException(413, f"video larger than {MAX_VIDEO_BYTES // (1024 * 1024)} MB: trim it to the part where you scroll over the base")
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(video.filename or ".mp4")[1])
    tmp.write(data)
    tmp.close()
    try:
        frames = framepick.read_video(tmp.name)
    finally:
        os.unlink(tmp.name)
    if not frames:
        raise HTTPException(400, "could not read any frames from the video")
    img, info = framepick.best(frames)
    ok, buf = cv2.imencode(".png", img)
    return _jsonable({"t": round(info["t"], 2), "score": info["score"], "blended": info["blended"],
                      "zoomed_out": info["zoomed_out"], "png_base64": base64.b64encode(buf).decode(),
                      "width": img.shape[1], "height": img.shape[0]})


@app.post("/video/frames", tags=["map"])
async def video_frames(video: UploadFile = File(...), per_second: float = Form(1.0), max_frames: int = Form(30),
                       thumb_width: int = Form(320)):
    """Extract frames from a scouting video. Returns small JPEG thumbnails (base64) + timestamps.
    Let the user pick a fully zoomed-out frame, then fetch it full size with /video/frame."""
    data = await video.read()
    if len(data) > MAX_VIDEO_BYTES:
        raise HTTPException(413, f"video larger than {MAX_VIDEO_BYTES // (1024 * 1024)} MB: trim it to the part where you scroll over the base")
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(video.filename or ".mp4")[1])
    tmp.write(data)
    tmp.close()
    try:
        cap = cv2.VideoCapture(tmp.name)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        step = max(1, int(fps / max(per_second, 0.1)))
        idxs = list(range(0, max(total, 1), step))[:max_frames]
        frames = []
        for i in idxs:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, fr = cap.read()
            if not ok:
                continue
            h = int(thumb_width * fr.shape[0] / fr.shape[1])
            ok, buf = cv2.imencode(".jpg", cv2.resize(fr, (thumb_width, h)), [cv2.IMWRITE_JPEG_QUALITY, 75])
            frames.append({"t": round(i / fps, 2), "jpeg_base64": base64.b64encode(buf).decode()})
        cap.release()
    finally:
        os.unlink(tmp.name)
    if not frames:
        raise HTTPException(400, "could not read any frames from the video")
    return {"fps": fps, "duration_s": round(total / fps, 2), "frames": frames}


@app.post("/video/frame", tags=["map"])
async def video_frame(video: UploadFile = File(...), t: float = Form(...)):
    """Full-resolution PNG of the frame at time t (seconds)."""
    data = await video.read()
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
    tmp.write(data)
    tmp.close()
    try:
        cap = cv2.VideoCapture(tmp.name)
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        cap.release()
    finally:
        os.unlink(tmp.name)
    if not ok:
        raise HTTPException(400, "no frame at that time")
    return Response(cv2.imencode(".png", fr)[1].tobytes(), media_type="image/png")


# ---------------------------------------------------------------- agents
@app.post("/scout", tags=["agents"])
def scout_only(req: ScoutRequest):
    """Instant (<50 ms) code-only analysis: threats, entry ranking, CC lure check, trap pockets."""
    rep, ground, air = scout.analyse([b.model_dump() for b in req.buildings])
    out = {"scout": rep, "summary": scout.summary_text(rep)}
    if req.include_coverage:
        out["coverage"] = {"ground": ground, "air": air}
    return _jsonable(out)


class TournamentRequest(BaseModel):
    buildings: List[Building] = Field(..., min_length=3)
    th: int = Field(13, ge=9, le=17)
    player: Optional[PlayerRef] = PlayerRef()


@app.post("/tournament", tags=["agents"])
def tournament_ep(req: TournamentRequest):
    """Strategy Tournament (<100 ms, no LLM): one Critic-verified plan per army style, scored 0-100 with a
    breakdown, best first. The score compares plans; it is not a star prediction."""
    p, src = _player(req.player)
    T = tournament.run([b.model_dump() for b in req.buildings], req.th, p)
    return _jsonable({"winner": T["winner"], "player_source": src,
                      "results": [{"style": r["style"], "label": r["label"], "score": r["score"],
                                   "breakdown": [{"name": n, "points": g, "max": m} for n, g, m in r["parts"]],
                                   "plan": {k: v for k, v in r["plan"].items() if not k.startswith("_")},
                                   "verdict": r["verdict"]} for r in T["results"]]})


@app.post("/defend", tags=["agents"])
def defend_ep(req: ScoutRequest):
    """Defend Mode (~1 s): the attacker's easiest ground/air path into YOUR base, plus up to 2 defense moves
    that make it harder, each re-verified by the Scout. Danger = defense coverage summed along the path."""
    D = tournament.defend([b.model_dump() for b in req.buildings])
    return _jsonable({k: D[k] for k in ("before", "after", "moves", "buildings_after")})


class ReviewRequest(BaseModel):
    plan: dict
    buildings: List[Building] = Field(..., min_length=3)
    th: int = Field(13, ge=9, le=17)
    player: Optional[PlayerRef] = PlayerRef()
    remember: bool = True


@app.post("/review", tags=["agents"])
def review_ep(req: ReviewRequest):
    """Human override: send a plan the user edited. The Critic auto-fixes what it safely can (illegal drop spots,
    hero order, spell targets) and returns the verdict. Approved versions are saved to memory."""
    p, _ = _player(req.player)
    blds = [b.model_dump() for b in req.buildings]
    rep, _, _ = scout.analyse(blds)
    plan = dict(req.plan)
    fixes = critic.autofix_structure(plan, rep, blds)
    v = critic.review(plan, rep, blds, req.th, p)
    rid = memory.log_run(blds, req.th, plan, v, "human override") if (v["ok"] and req.remember) else None
    return _jsonable({"plan": plan, "verdict": v, "autofixes": fixes, "run_id": rid,
                      "callouts": raid.callouts(plan, rep) if v["ok"] else None})


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    plan: dict
    buildings: List[Building] = Field(..., min_length=3)
    th: int = Field(13, ge=9, le=17)
    history: List[dict] = Field(default_factory=list, description='[{"role": "user"|"assistant", "text": "..."}]')
    schedule_text: Optional[str] = None
    use_llm: bool = True


@app.post("/chat", tags=["agents"])
def chat_ep(req: ChatRequest):
    """Ask the War Room about a plan. AI answers are fact-checked against the verified plan; anything unbacked is
    blocked (`removed` lists what was caught) and a rule-based answer is used. 'attack from the left' returns
    `action` plus a Critic-checked `plan` for that side."""
    from wr.scout import DEPLOY
    import copy
    blds = [b.model_dump() for b in req.buildings]
    rep, _, _ = scout.analyse(blds)
    cmd = chat.command(req.question)
    if cmd:
        q = copy.deepcopy(req.plan)
        q["entry_side"] = cmd["entry_side"]
        for st_ in q.get("steps", []):
            if st_.get("action") == "deploy":
                st_["target_u"], st_["target_v"] = DEPLOY[cmd["entry_side"]]
        critic.autofix_structure(q, rep, blds)
        v = critic.review(q, rep, blds, req.th, None)
        return _jsonable({"answer": "Switched and re-checked by the Critic." if v["ok"] else
                          "The Critic rejected that side: " + "; ".join(v["errors"]),
                          "action": cmd, "plan": q if v["ok"] else None, "verdict": v, "source": "critic"})
    verdict = critic.review(req.plan, rep, blds, req.th, None)
    F = chat.facts({"plan": req.plan, "verdict": verdict, "scout": rep}, None, req.schedule_text)
    return _jsonable(chat.ask(req.question, F, req.history, req.use_llm))


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    th: int = Field(13, ge=9, le=17)
    player: Optional[PlayerRef] = PlayerRef()
    plan: Optional[dict] = None
    buildings: List[Building] = Field(default_factory=list)
    history: List[dict] = Field(default_factory=list)
    schedule_text: Optional[str] = None
    use_llm: bool = True


@app.post("/ask", tags=["agents"])
def ask_ep(req: AskRequest):
    """The War Room advisor, on every screen. Personalised with the player's Town Hall, troops, heroes, rules,
    trained army, plan, upgrades and past raids. Every number or name in an AI answer must exist in those facts
    (otherwise it is regenerated, then replaced by a rule-based answer). 'attack from the left' changes the plan
    side through the Critic, like /chat."""
    blds = [b.model_dump() for b in req.buildings]
    if req.plan and len(blds) >= 3 and chat.command(req.question):
        return chat_ep(ChatRequest(question=req.question, plan=req.plan, buildings=req.buildings, th=req.th,
                                   history=req.history, use_llm=req.use_llm))
    p, _ = _player(req.player)
    plan_facts = None
    if req.plan and len(blds) >= 3:
        rep, _, _ = scout.analyse(blds)
        verdict = critic.review(req.plan, rep, blds, req.th, p)
        plan_facts = chat.facts({"plan": req.plan, "verdict": verdict, "scout": rep})
    try:
        hist = [f"{h['strategy']} from {h['entry_side']}: {h['stars']} star(s), {h['percent']:.0f}%"
                + (f" ({h['note']})" if h.get("note") else "") for h in memory.history(20) if h.get("stars") is not None][:5]
        lessons = memory.lesson_text(memory.lessons(blds)) if blds else ""
    except Exception:  # noqa
        hist, lessons = [], ""
    F = chat.general_facts(p, req.th, plan_facts, req.schedule_text, lessons, hist)
    return _jsonable(chat.ask_general(req.question, F, req.history, req.use_llm))


class ResultRequest(BaseModel):
    run_id: int
    stars: int = Field(..., ge=0, le=3)
    percent: float = Field(..., ge=0, le=100)
    note: str = ""


@app.post("/memory/result", tags=["memory"])
def memory_result(req: ResultRequest):
    """Record how a real raid went. Future /plan and /tournament calls learn from it."""
    try:
        memory.log_result(req.run_id, req.stars, req.percent, req.note)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


@app.get("/memory", tags=["memory"])
def memory_list(limit: int = 30):
    """Past plans and their raid results, newest first."""
    return _jsonable({"runs": memory.history(max(1, min(limit, 200)))})


@app.post("/plan", tags=["agents"])
def plan(req: PlanRequest):
    """Full War Room: Scout -> Tactician -> Critic (revisions) -> Chief Reviewer. Blocking.
    use_llm=false: deterministic rule-based plan in <100 ms. use_llm=true: 20-90 s on a laptop GPU.
    For a live UI use /plan/stream instead."""
    if req.model:
        os.environ["WR_MODEL"] = req.model
    p, src = _player(req.player)
    t0 = time.time()
    key = _plan_key(req, p)
    hit = _cget("plan", key)
    if hit:
        return dict(hit, cached=True, elapsed_s=round(time.time() - t0, 2))
    r = run_attack([b.model_dump() for b in req.buildings], req.th, p, req.use_llm, req.max_rounds)
    out = _result_payload(r, src, True)
    if out["verdict"]["ok"]:
        _cput("plan", key, out)
    out = dict(out)
    if not req.include_coverage:
        out.pop("coverage", None)
    out["elapsed_s"] = round(time.time() - t0, 2)
    return out


@app.post("/plan/stream", tags=["agents"])
def plan_stream(req: PlanRequest):
    """Same as /plan, streamed as Server-Sent Events so the UI can show the debate live.
    Events:  `event: message` data={agent, t, text}   (one per agent turn)
             `event: result`  data=<same JSON as /plan>
             `event: error`   data={detail}"""
    if req.model:
        os.environ["WR_MODEL"] = req.model
    p, src = _player(req.player)
    q: "queue.Queue" = queue.Queue()
    key = _plan_key(req, p)
    hit = _cget("plan", key)

    def work():
        if hit:   # same base, same settings: replay the verified debate quickly
            for m in hit.get("debate", []):
                q.put(("message", m))
                time.sleep(0.12)
            q.put(("result", dict(hit, cached=True)))
            q.put(None)
            return
        try:
            r = run_attack([b.model_dump() for b in req.buildings], req.th, p, req.use_llm, req.max_rounds,
                           on_say=lambda m: q.put(("message", {"agent": m["agent"], "t": m["t"], "text": m["text"]})))
            out = _result_payload(r, src, True)
            if out["verdict"]["ok"]:
                _cput("plan", key, out)
            q.put(("result", out))
        except Exception as e:  # noqa
            q.put(("error", {"detail": str(e)[:300]}))
        q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def events():
        yield "event: open\ndata: {}\n\n"
        while True:
            try:
                item = q.get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if item is None:
                return
            kind, data = item
            yield f"event: {kind}\ndata: {json.dumps(_jsonable(data))}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/schedule", tags=["agents"])
def schedule(req: ScheduleRequest):
    """Upgrade & Economy agent + Chief Reviewer verification. Instant; `explanation` is built from the verified schedule."""
    wins = [tuple(w) for w in req.war_windows]
    items = [economy.Upgrade(u.name, u.hours, u.priority, u.kind, u.is_hero, u.cost, u.res) for u in req.upgrades]
    d = lambda x: x.model_dump() if x else None  # noqa
    p = economy.schedule(req.builders_free_h, req.lab_free_h, items, wins, loot=d(req.loot),
                         income=d(req.income_per_h), caps=d(req.storage_caps))
    chk = economy.verify(p, wins)
    out = {"rows": p.rows, "deferred": [{"name": n, "reason": r} for n, r in p.deferred], "alerts": p.alerts,
           "verified": chk}
    out["explanation"] = economy.explain(p, wins)   # deterministic, always included
    import copy as _copy
    out["comparison"] = economy.compare(req.builders_free_h, req.lab_free_h, _copy.deepcopy(items), wins, p,
                                        d(req.loot), d(req.income_per_h))
    return _jsonable(out)


@app.post("/raid/callouts", tags=["agents"])
def raid_callouts(req: CalloutRequest):
    """Timed callout script for the 3-minute battle, from a plan (the `plan` field of /plan).
    The frontend starts a timer when the attack starts and speaks each `text` at time `t`
    (browser speechSynthesis works offline). `ready` cues fire 3 s before each spell."""
    return raid.callouts(req.plan)


class AdaptRequest(BaseModel):
    plan: dict
    buildings: List[Building] = Field(..., min_length=3)
    timeline: List[dict]
    now: float = Field(..., ge=0, le=180)
    event: str = Field(..., pattern="^(defense_down|hero_down|push_stalled|cc_out)$")
    target: Optional[str] = None
    destroyed: List[str] = Field(default_factory=list)
    th: int = Field(13, ge=9, le=17)


class GuardRequest(BaseModel):
    buildings: List[Building] = Field(..., min_length=3)
    th: int = Field(13, ge=9, le=17)
    player: Optional[PlayerRef] = PlayerRef()


@app.post("/guardrails/test", tags=["agents"])
def guardrails_test(req: GuardRequest):
    """Guardrail self-test: a plan with six deliberate rule breaks (over capacity, locked troop, banned troop,
    red-zone drop, upgrading hero, spell not brought) is sent to the Critic. Returns what was caught, what the
    auto-fix repaired, and the verified replacement plan the War Room would use instead."""
    p, _ = _player(req.player)
    blds = [b.model_dump() for b in req.buildings]
    rep, _, _ = scout.analyse(blds)
    return _jsonable(live.guardrail_test(rep, blds, req.th, p))


@app.post("/raid/adapt", tags=["agents"])
def raid_adapt(req: AdaptRequest):
    """LIVE raid calls: the player reports what happened (a defense went down, a hero died, the push stalled,
    Clan Castle troops came out) and the remaining callouts are re-planned from `now`, then re-checked by the Critic."""
    blds = [b.model_dump() for b in req.buildings]
    rep, _, _ = scout.analyse(blds)
    return _jsonable(live.adapt(req.plan, rep, blds, req.timeline, req.now, req.event, req.target, req.destroyed, req.th))


@app.post("/war/schedule", tags=["agents"])
def war_schedule(req: WarRequest):
    """Real war windows from the official API (current war + Clan War League rounds), in hours from now.
    Feed `war_windows` straight into /schedule."""
    try:
        wins, info = war_windows(req.clan_tag, req.token)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # noqa
        raise HTTPException(502, f"Clash of Clans API error: {str(e)[:200]}")
    return {"war_windows": wins, "info": info}


# ---------------------------------------------------------------- rendering
@app.post("/render", tags=["render"], responses={200: {"content": {"image/png": {}}}})
async def render_png(image: Optional[UploadFile] = File(None),
                     payload: str = Form(..., description='JSON: {"corners": Corners|null, "buildings": [...], '
                                                         '"result": <response of /plan>|null, '
                                                         '"layer": "plan"|"ground"|"air"|"none"}')):
    """Annotated blueprint PNG. Without an image (or corners) it draws on a clean demo board."""
    try:
        p = json.loads(payload)
    except json.JSONDecodeError:
        raise HTTPException(400, "payload must be JSON")
    from .schemas import Building
    buildings = [Building(**b).model_dump() for b in p.get("buildings", [])]
    if image is not None and p.get("corners"):
        img = await _read_image(image)
        g = _grid(Corners(**p["corners"]))
    else:
        img, c = render.blank_base()
        g = MapGrid(*c)
    res = p.get("result") or {}
    layer = p.get("layer", "plan")
    cov = None
    if layer in ("ground", "air"):
        cov = np.array(res.get("coverage", {}).get(layer)) if res.get("coverage") else \
            scout.coverage(buildings, layer)
    bp = render.blueprint(img, g, buildings, res.get("scout"), res.get("plan") if layer == "plan" else None,
                          cov, show_ranges=layer == "plan")
    return Response(cv2.imencode(".png", bp)[1].tobytes(), media_type="image/png")


# ---------------------------------------------------------------- game frontend (web/)
_WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
if os.path.isdir(_WEB):
    app.mount("/play", StaticFiles(directory=_WEB, html=True), name="play")

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/play/")
