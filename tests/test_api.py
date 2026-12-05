"""API tests (no Ollama needed: use_llm=false, LLM calls mocked where used)."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from api.main import app  # noqa: E402

c = TestClient(app)
BASE = json.loads((Path(__file__).resolve().parent.parent / "data" / "sample_base.json").read_text())["buildings"]


def test_health_and_gamedata():
    r = c.get("/health")
    assert r.status_code == 200 and r.json()["ok"] is True and "ollama" in r.json()
    g = c.get("/gamedata").json()
    assert "inferno_tower" in g["defenses"] and g["map_tiles"] == 44
    assert len(c.get("/demo/base").json()["buildings"]) > 10


def test_player_sample():
    r = c.post("/player", json={"tag": "#SAMPLE"}).json()
    assert r["player"]["th"] == 13 and "hog_rider" in r["player"]["troops"]


def test_convert_roundtrip():
    corners = {"top": [450, 40], "right": [860, 450], "bottom": [450, 860], "left": [40, 450]}
    r = c.post("/map/convert", json={"corners": corners, "pixels": [[450, 450], [5000, 5000]],
                                     "tiles": [[22, 22]]}).json()
    assert abs(r["tiles"][0][0] - 22) < 0.01 and r["on_map"] == [True, False]
    assert abs(r["pixels"][0][0] - 450) < 0.5


def test_scout_fast():
    r = c.post("/scout", json={"buildings": BASE, "include_coverage": True}).json()
    assert r["scout"]["counts"]["inferno_tower"] == 3
    assert len(r["coverage"]["ground"]) == 44 and len(r["coverage"]["ground"][0]) == 44


def test_plan_rules_only():
    r = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": False}).json()
    assert r["verdict"]["ok"] and r["plan_source"] == "rule-based"
    assert r["debate"][0]["agent"] == "Scout" and r["debate"][-1]["agent"] == "Chief Reviewer"
    assert r["elapsed_s"] < 2


def test_plan_validation_errors():
    bad = [dict(b) for b in BASE]
    bad[0]["type"] = "laser_tower"
    assert c.post("/plan", json={"buildings": bad, "use_llm": False}).status_code == 422
    off = [dict(b) for b in BASE]
    off[0]["u"] = 99
    assert c.post("/plan", json={"buildings": off, "use_llm": False}).status_code == 422
    dup = [dict(b) for b in BASE]
    dup[1]["id"] = dup[0]["id"]
    assert c.post("/plan", json={"buildings": dup, "use_llm": False}).status_code == 422
    assert c.post("/plan", json={"buildings": BASE[:2], "use_llm": False}).status_code == 422
    assert c.post("/plan", json={"buildings": BASE, "th": 3, "use_llm": False}).status_code == 422


def test_plan_stream_events():
    with c.stream("POST", "/plan/stream", json={"buildings": BASE, "use_llm": False}) as r:
        body = "".join(r.iter_text())
    assert "event: open" in body and body.count("event: message") >= 3 and "event: result" in body
    result = json.loads(body.split("event: result\ndata: ")[1].split("\n\n")[0])
    assert result["verdict"]["ok"]


def test_plan_with_mocked_llm(monkeypatch):
    from wr import tactician, scout as sc
    from wr.coc_api import summarise
    rep, *_ = sc.analyse(BASE)
    P = summarise(json.loads((Path(__file__).resolve().parent.parent / "data" / "sample_player.json").read_text()))
    good = tactician.baseline_plan(rep, 13, P)
    monkeypatch.setattr(tactician, "chat_json", lambda *a, **k: (json.loads(json.dumps(good)), 5))
    monkeypatch.setattr("wr.warroom.chat_text", lambda *a, **k: "Briefing text")
    r = c.post("/plan", json={"buildings": BASE, "use_llm": True}).json()
    assert r["plan_source"] == "llm" and r["brief"].startswith("Briefing text") and "verified timeline" in r["brief"]


def test_schedule():
    req = {"builders_free_h": [0, 5], "lab_free_h": 0, "war_windows": [[20, 44]],
           "upgrades": [{"name": "Archer Queen", "hours": 48, "priority": 1, "is_hero": True},
                        {"name": "Cannon", "hours": 10}, {"name": "Barbs", "hours": 30, "kind": "lab"}]}
    r = c.post("/schedule", json=req).json()
    assert r["verified"]["ok"]
    q = next(x for x in r["rows"] if x["upgrade"] == "Archer Queen")
    assert q["start_h"] >= 44
    assert c.post("/schedule", json={**req, "war_windows": [[10, 5]]}).status_code == 422


def test_render_demo_board_and_image():
    plan = c.post("/plan", json={"buildings": BASE, "use_llm": False}).json()
    r = c.post("/render", data={"payload": json.dumps({"buildings": BASE, "result": plan, "layer": "plan"})})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and len(r.content) > 10000
    img = np.full((600, 900, 3), 80, np.uint8)
    png = cv2.imencode(".png", img)[1].tobytes()
    corners = {"top": [450, 20], "right": [880, 300], "bottom": [450, 580], "left": [20, 300]}
    r = c.post("/render", files={"image": ("b.png", png, "image/png")},
               data={"payload": json.dumps({"corners": corners, "buildings": BASE, "layer": "air"})})
    assert r.status_code == 200 and len(r.content) > 1000


def test_bad_image_rejected():
    r = c.post("/map/tag", files={"image": ("x.png", b"not an image", "image/png")},
               data={"corners": json.dumps({"top": [0, 0], "right": [1, 1], "bottom": [0, 2], "left": [-1, 1]})})
    assert r.status_code == 400


def test_video_frames(tmp_path):
    p = tmp_path / "v.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 90))
    for i in range(30):
        w.write(np.full((90, 160, 3), i * 8, np.uint8))
    w.release()
    r = c.post("/video/frames", files={"video": ("v.mp4", p.read_bytes(), "video/mp4")},
               data={"per_second": "2"}).json()
    assert len(r["frames"]) >= 5 and r["frames"][0]["jpeg_base64"]
    r2 = c.post("/video/frame", files={"video": ("v.mp4", p.read_bytes(), "video/mp4")}, data={"t": "1.0"})
    assert r2.status_code == 200 and r2.headers["content-type"] == "image/png"


def test_plan_source_is_enum_when_llm_down(monkeypatch):
    from wr import tactician
    monkeypatch.setattr(tactician, "chat_json", lambda *a, **k: ({"_error": "connection refused"}, 1))
    monkeypatch.setattr("wr.warroom.chat_text", lambda *a, **k: None)
    r = c.post("/plan", json={"buildings": BASE, "use_llm": True, "max_rounds": 1}).json()
    assert r["plan_source"] == "fallback" and "connection refused" in r["fallback_reason"]
    assert r["verdict"]["ok"] and r["brief"]


def test_raid_callouts():
    plan = c.post("/plan", json={"buildings": BASE, "use_llm": False}).json()["plan"]
    r = c.post("/raid/callouts", json={"plan": plan}).json()
    tl = r["timeline"]
    assert tl == sorted(tl, key=lambda x: x["t"])
    assert any(x["kind"] == "spell" for x in tl) and any(x["kind"] == "ready" for x in tl)
    assert all(0 <= x["t"] <= 180 for x in tl)
    assert c.post("/raid/callouts", json={"plan": {"steps": []}}).status_code == 422


def test_war_schedule_parsing(monkeypatch):
    from datetime import datetime, timezone
    from wr import coc_api
    now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    fake = {
        "/clans/%23ABC/currentwar": {"state": "notInWar"},
        "/clans/%23ABC/currentwar/leaguegroup": {"state": "inWar", "rounds": [{"warTags": ["#W1", "#W2"]},
                                                                              {"warTags": ["#0"]}]},
        "/clanwarleagues/wars/%23W1": {"startTime": "20261205T120000.000Z", "endTime": "20261206T120000.000Z",
                                        "clan": {"tag": "#ABC"}, "opponent": {"tag": "#X"}},
        "/clanwarleagues/wars/%23W2": {"startTime": "20261205T120000.000Z", "endTime": "20261206T120000.000Z",
                                        "clan": {"tag": "#Y"}, "opponent": {"tag": "#Z"}},
    }
    monkeypatch.setattr(coc_api, "_get", lambda path, token: fake.get(path))
    wins, info = coc_api.war_windows("abc", "tok", now=now)
    assert wins == [[24.0, 48.0]]
    assert c.post("/war/schedule", json={"clan_tag": "#ABC"}).status_code in (422, 502)


def test_tournament_ranks_three_verified_plans():
    r = c.post("/tournament", json={"buildings": BASE, "th": 13}).json()
    assert len(r["results"]) == 3 and r["winner"] == r["results"][0]["style"]
    scores = [x["score"] for x in r["results"]]
    assert scores == sorted(scores, reverse=True)
    assert all(x["verdict"]["ok"] for x in r["results"] if x["score"] > 0)


def test_defend_moves_make_weakest_side_harder():
    r = c.post("/defend", json={"buildings": BASE}).json()
    assert r["after"]["ground"][1] >= r["before"]["ground"][1]
    for m in r["moves"]:
        assert 0 <= m["to"][0] <= 44 and 0 <= m["to"][1] <= 44


def test_video_best(tmp_path):
    p = tmp_path / "b.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 20, (160, 90))
    f = np.zeros((90, 160, 3), np.uint8); f[:] = (40, 140, 60)
    for _ in range(40):
        w.write(f)
    w.release()
    r = c.post("/video/best", files={"video": ("b.mp4", p.read_bytes(), "video/mp4")}).json()
    assert r["png_base64"] and r["width"] == 160


def test_tournament_with_trained_army():
    r = c.post("/tournament", json={"buildings": BASE, "th": 13, "player": {
        "tag": "#SAMPLE", "army": [{"unit": "hog_rider", "count": 30}, {"unit": "miner", "count": 15}],
        "spells": [{"spell": "freeze", "count": 2}]}}).json()
    for x in r["results"]:
        assert {a["unit"] for a in x["plan"]["army"]} == {"hog_rider", "miner"}
        for s in x["plan"]["steps"]:
            if s["action"] == "deploy":
                assert not (0 <= s["target_u"] <= 44 and 0 <= s["target_v"] <= 44)


def test_memory_and_override_endpoints():
    r = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": False,
                              "player": {"tag": "#SAMPLE", "rules": {"banned_troops": ["hog_rider"]}}}).json()
    assert r["run_id"] and "hog_rider" not in {a["unit"] for a in r["plan"]["army"]}
    assert c.post("/memory/result", json={"run_id": r["run_id"], "stars": 2, "percent": 81, "note": "ok"}).json()["ok"]
    assert c.post("/memory/result", json={"run_id": 999999, "stars": 1, "percent": 1}).status_code == 404
    runs = c.get("/memory").json()["runs"]
    assert any(x["run"] == r["run_id"] and x["stars"] == 2 for x in runs)
    edited = r["plan"]
    edited["steps"][0]["target_u"], edited["steps"][0]["target_v"] = 22, 22       # illegal drop -> auto-fixed
    v = c.post("/review", json={"plan": edited, "buildings": BASE, "th": 13}).json()
    assert v["verdict"]["ok"] and v["autofixes"] and v["callouts"]["timeline"]


def test_chat_endpoint():
    r = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": False}).json()
    a = c.post("/chat", json={"question": "What army?", "plan": r["plan"], "buildings": BASE, "use_llm": False}).json()
    assert a["answer"].startswith("Bring") and a["checked"]
    b = c.post("/chat", json={"question": "attack from the top", "plan": r["plan"], "buildings": BASE}).json()
    assert b["action"] == {"entry_side": "top"}


def test_game_frontend_is_served():
    r = c.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/play/"
    page = c.get("/play/")
    assert page.status_code == 200 and "AI War Room" in page.text
    for f in ("app.js", "map.js", "game.css"):
        assert c.get(f"/play/{f}").status_code == 200


def test_ask_general_and_number_guard(monkeypatch):
    from wr import chat
    a = c.post("/ask", json={"question": "How much housing does a hog rider take?", "th": 13, "use_llm": False}).json()
    assert "Hog Rider" in a["answer"] and a["source"] == "rules"
    # AI invents a stat -> blocked by the number guard, rule answer used instead
    drafts = iter(["An inferno tower has a range of 37 tiles.", "Inferno tower range is 99 tiles."])
    monkeypatch.setattr(chat, "chat_text", lambda *a, **k: next(drafts))
    b = c.post("/ask", json={"question": "What's the inferno tower range?", "th": 13}).json()
    assert b["source"] == "rules" and any("37" in r for r in b["removed"])
    r = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": False}).json()
    d = c.post("/ask", json={"question": "attack from the top", "plan": r["plan"], "buildings": BASE}).json()
    assert d["action"] == {"entry_side": "top"}


def test_ask_intents_with_plan():
    r = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": False}).json()
    ask = lambda q: c.post("/ask", json={"question": q, "plan": r["plan"], "buildings": BASE, "use_llm": False}).json()["answer"]  # noqa
    assert "300 army housing" in ask("How much army space do I have at Town Hall 13?")
    assert "INF1" in ask("When do I freeze INF1?") and "0:" in ask("When do I freeze INF1?")
    assert ask("Which heroes are ready?").startswith("Ready:")
    assert "range" in ask("What does the Scattershot hit?")


def test_guardrail_selftest_catches_everything():
    r = c.post("/guardrails/test", json={"buildings": BASE, "th": 13}).json()
    assert r["caught"] == r["total"] >= 5 and r["still_rejected_after_fixes"] and r["replacement_ok"]


def test_live_raid_adaptation():
    p = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": False}).json()
    tl = c.post("/raid/callouts", json={"plan": p["plan"]}).json()["timeline"]
    frozen = next(s["target_id"] for s in p["plan"]["steps"] if s["unit"] == "freeze")
    r = c.post("/raid/adapt", json={"plan": p["plan"], "buildings": BASE, "timeline": tl, "now": 3,
                                    "event": "defense_down", "target": frozen}).json()
    assert r["verdict"]["ok"] and r["changes"] and frozen in r["destroyed"]
    assert not any(frozen in i["text"] and i["kind"] == "spell" for i in r["timeline"])
    for ev in ("push_stalled", "cc_out"):
        x = c.post("/raid/adapt", json={"plan": p["plan"], "buildings": BASE, "timeline": tl, "now": 5, "event": ev}).json()
        assert x["verdict"]["ok"] and x["say"]
    hero = next(s["unit"] for s in p["plan"]["steps"] if s["unit"] in ("archer_queen", "barbarian_king"))
    h = c.post("/raid/adapt", json={"plan": p["plan"], "buildings": BASE, "timeline": tl, "now": 5, "event": "hero_down", "target": hero}).json()
    assert h["verdict"]["ok"]
    assert c.post("/raid/adapt", json={"plan": p["plan"], "buildings": BASE, "timeline": tl, "now": 5, "event": "nuke"}).status_code == 422


def test_schedule_comparison_proves_optimisation():
    ups = [{"name": "Archer Queen", "hours": 168, "priority": 1, "kind": "builder", "cost": 250000, "res": "dark"},
           {"name": "Inferno Tower", "hours": 192, "priority": 2, "kind": "builder", "cost": 9000000, "res": "gold"}]
    r = c.post("/schedule", json={"builders_free_h": [0, 0], "lab_free_h": 0, "upgrades": ups, "war_windows": [[10, 100]],
                                  "loot": {"gold": 1e6, "elixir": 0, "dark": 300000},
                                  "income_per_h": {"gold": 100000, "elixir": 0, "dark": 1000}}).json()["comparison"]
    assert r["naive"]["hero_hours_lost_in_war"] > 0 and r["war_room"]["hero_hours_lost_in_war"] == 0
    assert r["war_room"]["started_before_affordable"] == 0 and r["naive"]["started_before_affordable"] >= 1


def test_cloud_mode_without_ollama(monkeypatch):
    """WR_LLM=off (cloud deploy, no GPU): health says so, AI plans fall back to verified rules, Auto-Scout
    explains itself with a clear 503 instead of hanging, and nothing ever touches the network."""
    import wr.llm as L
    monkeypatch.setattr(L, "OFF", True)
    monkeypatch.setattr(L.requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network call")))
    monkeypatch.setattr(L.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network call")))
    h = c.get("/health").json()
    assert h["cloud"] is True and h["ollama"]["ok"] is False
    r = c.post("/plan", json={"buildings": BASE, "th": 13, "use_llm": True})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"]["ok"] is True
    img = np.full((400, 600, 3), 90, np.uint8)
    ok, png = cv2.imencode(".png", img)
    r = c.post("/map/autocalibrate", files={"image": ("b.png", png.tobytes(), "image/png")})
    assert r.status_code == 503 and "cloud" in r.text
    assert c.post("/warm", json={"kind": "vision"}).status_code == 200
