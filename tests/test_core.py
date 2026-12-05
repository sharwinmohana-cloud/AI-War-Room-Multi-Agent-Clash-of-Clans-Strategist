import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wr import critic, economy, scout, tactician  # noqa: E402
from wr.coc_api import summarise  # noqa: E402
from wr.geometry import MapGrid  # noqa: E402
from wr.warroom import run_attack  # noqa: E402

BASE = json.loads((ROOT / "data" / "sample_base.json").read_text())["buildings"]
PLAYER = summarise(json.loads((ROOT / "data" / "sample_player.json").read_text()))


def test_grid_roundtrip():
    g = MapGrid((450, 40), (860, 450), (450, 860), (40, 450))
    for u, v in [(0, 0), (44, 44), (10, 30), (22, 22)]:
        x, y = g.to_px(u, v)
        uu, vv = g.to_tile(x, y)
        assert abs(uu - u) < 1e-6 and abs(vv - v) < 1e-6
    assert g.fit_error_px() < 1


def test_scout_finds_threats_and_ranks_entries():
    rep, ground, air = scout.analyse(BASE)
    assert rep["counts"]["inferno_tower"] == 3
    assert {t["type"] for t in rep["key_threats"]} >= {"inferno_tower", "scattershot", "eagle_artillery"}
    assert len(rep["ground_entries"]) == 8
    assert ground.max() > 0 and air.max() > 0


def test_baseline_plan_passes_critic():
    rep, *_ = scout.analyse(BASE)
    plan = tactician.baseline_plan(rep, 13, PLAYER)
    v = critic.review(plan, rep, BASE, 13, PLAYER)
    assert v["ok"], v["errors"]


def test_critic_catches_errors():
    rep, *_ = scout.analyse(BASE)
    bad = {"strategy_name": "x", "entry_side": "top", "heroes": ["archer_queen"], "summary": "",
           "army": [{"unit": "pekka", "count": 20}, {"unit": "super_wizard", "count": 2}],
           "spells": [{"spell": "freeze", "count": 1}],
           "steps": [{"order": 1, "action": "spell", "unit": "freeze", "target_u": 2, "target_v": 2,
                      "target_id": "INF1", "timing": "", "reason": ""},
                     {"order": 2, "action": "spell", "unit": "rage", "target_u": 60, "target_v": 2,
                      "timing": "", "reason": ""}]}
    player = dict(PLAYER, heroes_upgrading=["archer_queen"])
    v = critic.review(bad, rep, BASE, 13, player)
    text = " ".join(v["errors"])
    assert not v["ok"]
    for needle in ("housing space", "super_wizard", "upgrading", "outside its", "off the map", "not in the spell list"):
        assert needle in text, needle


def test_full_pipeline_without_llm():
    r = run_attack(BASE, 13, PLAYER, use_llm=False)
    assert r["verdict"]["ok"]
    assert [m["agent"] for m in r["log"]][0] == "Scout"
    assert r["log"][-1]["agent"] == "Chief Reviewer"


def test_tactician_revises_after_critic(monkeypatch):
    """Simulate an LLM that first breaks capacity, then fixes it after feedback."""
    rep, *_ = scout.analyse(BASE)
    good = tactician.baseline_plan(rep, 13, PLAYER)
    bad = json.loads(json.dumps(good))
    bad["army"][0]["count"] = 500
    answers = iter([(bad, 10), (good, 10), (good, 10)])
    monkeypatch.setattr(tactician, "chat_json", lambda *a, **k: next(answers))
    monkeypatch.setattr("wr.warroom.chat_text", lambda *a, **k: "brief")
    r = run_attack(BASE, 13, PLAYER, use_llm=True)
    critic_msgs = [m for m in r["log"] if m["agent"] == "Critic"]
    texts = [m["text"] for m in critic_msgs]
    first_rej = next(i for i, t in enumerate(texts) if "Rejected" in t)
    assert any("Approved" in t for t in texts[first_rej + 1:])


def test_scheduler_keeps_heroes_out_of_war():
    ups = [economy.Upgrade("Archer Queen", 48, 1, "builder", True),
           economy.Upgrade("Cannon", 10, 2, "builder", False),
           economy.Upgrade("Barbs (lab)", 30, 1, "lab", False)]
    wars = [(20, 44)]
    plan = economy.schedule([0, 5], 0, ups, wars)
    q = next(r for r in plan.rows if r["upgrade"] == "Archer Queen")
    assert q["start_h"] >= 44  # can't fit before war, so pushed after
    assert economy.verify(plan, wars)["ok"]
    assert any("idle" in a for a in plan.alerts)


def test_summarise_player():
    assert PLAYER["th"] == 13
    assert "hog_rider" in PLAYER["troops"] and "freeze" in PLAYER["spells"]
    assert "pekka" in PLAYER["troops"]


def test_critic_rejects_deploy_inside_base_and_weak_army():
    rep, *_ = scout.analyse(BASE)
    plan = tactician.baseline_plan(rep, 13, PLAYER)
    plan["steps"][0]["target_u"], plan["steps"][0]["target_v"] = 22, 22   # on the Town Hall
    plan["army"] = [{"unit": "giant", "count": 10}, {"unit": "archer", "count": 150}, {"unit": "golem", "count": 1}]
    text = " ".join(critic.review(plan, rep, BASE, 13, PLAYER)["errors"])
    assert "red no-deploy zone" in text and "win condition" in text


def test_autocal_recovers_grid():
    """Project a known base to the screen with a known grid, then recover the grid from detections."""
    import numpy as np
    from wr import autocal
    from wr.gamedata import DEF
    tw, r = 20.0, 0.74
    true = MapGrid((500, 50), (500 + 22 * tw, 50 + 22 * tw * r), (500, 50 + 44 * tw * r), (500 - 22 * tw, 50 + 22 * tw * r))
    dets = []
    for b in BASE:
        x, y = true.to_px(b["u"], b["v"])
        dets.append({"type": b["type"], "cx": x, "cy": y, "w": DEF[b["type"]]["size"] * tw, "h": 0})
    img = np.zeros((900, 1000, 3), np.uint8)   # no wall lines -> default ratio 0.74
    grid, info = autocal.calibrate(img, dets)
    us = [grid.to_tile(d["cx"], d["cy"]) for d in dets]
    # same base => tile distances preserved (translation may differ slightly)
    d_true = np.hypot(BASE[0]["u"] - BASE[5]["u"], BASE[0]["v"] - BASE[5]["v"])
    d_est = np.hypot(us[0][0] - us[5][0], us[0][1] - us[5][1])
    assert abs(d_true - d_est) < 0.3, (d_true, d_est, info)
    assert all(-1 <= u <= 45 and -1 <= v <= 45 for u, v in us)


def test_hero_detection_by_name_and_lab_never_hero():
    ups = [economy.Upgrade("Barbarian King", 48, 1, "builder", False),
           economy.Upgrade("Freeze Spell (lab)", 30, 1, "lab", True)]
    plan = economy.schedule([0], 0, ups, [(10, 30)])
    rows = {r["upgrade"]: r for r in plan.rows}
    assert rows["Barbarian King"]["hero"] and rows["Barbarian King"]["start_h"] >= 30
    assert not rows["Freeze Spell (lab)"]["hero"] and rows["Freeze Spell (lab)"]["start_h"] == 0


def test_hero_waits_on_the_builder_that_wastes_least_time():
    ups = [economy.Upgrade("Archer Queen", 100, 1, "builder"),
           economy.Upgrade("Inferno Tower", 50, 2, "builder")]
    plan = economy.schedule([0, 60], 0, ups, [(10, 68)])
    rows = {r["upgrade"]: r for r in plan.rows}
    assert rows["Archer Queen"]["who"] == "Builder 2" and rows["Archer Queen"]["start_h"] == 68
    assert rows["Inferno Tower"]["who"] == "Builder 1" and rows["Inferno Tower"]["start_h"] == 0
    assert economy.verify(plan, [(10, 68)])["ok"]



def test_structure_fix_hero_ability_and_unnamed_spell():
    rep, *_ = scout.analyse(BASE)
    plan = tactician.baseline_plan(rep, 13, PLAYER)
    plan["steps"] = [s for s in plan["steps"] if not (s["action"] == "deploy" and s["unit"] == "barbarian_king")]
    plan["steps"].append({"order": 99, "action": "ability", "unit": "barbarian_king", "target_u": 22, "target_v": 22,
                          "timing": "", "reason": ""})
    fr = next(s for s in plan["steps"] if s["unit"] == "freeze")
    fr.pop("target_id", None)
    changes = critic.autofix_structure(plan, rep, BASE)
    assert any("barbarian_king" in c for c in changes) and any("freeze target named" in c for c in changes)
    orders = [s["order"] for s in plan["steps"]]
    assert orders == list(range(1, len(orders) + 1))
    i_dep = next(s["order"] for s in plan["steps"] if s["action"] == "deploy" and s["unit"] == "barbarian_king")
    i_ab = next(s["order"] for s in plan["steps"] if s["action"] == "ability" and s["unit"] == "barbarian_king")
    assert i_dep < i_ab


def test_raid_spells_never_before_main_army():
    from wr import raid
    plan = {"entry_side": "right", "army": [{"unit": "wall_breaker", "count": 8}, {"unit": "pekka", "count": 8}],
            "spells": [{"spell": "haste", "count": 1}],
            "steps": [{"order": 1, "action": "deploy", "unit": "wall_breaker", "target_u": 42, "target_v": 2},
                      {"order": 2, "action": "spell", "unit": "haste", "target_u": 42, "target_v": 3},
                      {"order": 3, "action": "deploy", "unit": "hog_rider", "target_u": 42, "target_v": 2},
                      {"order": 4, "action": "deploy", "unit": "pekka", "target_u": 42, "target_v": 2},
                      {"order": 5, "action": "deploy", "unit": "barbarian_king", "target_u": 42, "target_v": 2},
                      {"order": 6, "action": "ability", "unit": "barbarian_king", "target_u": 40, "target_v": 4}]}
    tl = raid.callouts(plan)["timeline"]
    t = {c["text"]: c["t"] for c in tl}
    t_pekka = t["Deploy Pekka at the right edge"]
    assert t["Haste now!"] >= t_pekka + 3
    t_king = next(c["t"] for c in tl if "Barbarian King" in c["text"] and c["kind"] == "deploy")
    assert t["Barbarian King ability now!"] >= t_king + 3


def test_llm_plan_missing_army_unit_is_added_not_rejected(monkeypatch):
    rep, *_ = scout.analyse(BASE)
    llm_plan = {"strategy_name": "x", "entry_side": "right", "heroes": [], "summary": "",
                "army": [{"unit": "hog_rider", "share": 0.6}, {"unit": "miner", "share": 0.4}],
                "spells": [{"spell": "freeze", "count": 2}],
                "steps": [{"order": 1, "action": "deploy", "unit": "hog_rider", "target_u": 42, "target_v": 2,
                           "timing": "", "reason": ""},
                          {"order": 2, "action": "deploy", "unit": "healer", "target_u": 42, "target_v": 2,
                           "timing": "", "reason": ""}]}
    monkeypatch.setattr(tactician, "chat_json", lambda *a, **k: (json.loads(json.dumps(llm_plan)), 1))
    plan, _ = tactician.propose(rep, "", 13, PLAYER)
    assert "healer" in {a["unit"] for a in plan["army"]}
    assert not any("not in the army" in e for e in critic.review(plan, rep, BASE, 13, PLAYER)["errors"])


def test_poison_on_defense_warns_and_does_not_count_as_freeze():
    rep, *_ = scout.analyse(BASE)
    plan = tactician.baseline_plan(rep, 13, PLAYER)
    plan["steps"] = [s for s in plan["steps"] if s["unit"] != "freeze"]
    plan["spells"] = [s for s in plan["spells"] if s["spell"] != "freeze"] + [{"spell": "poison", "count": 1}]
    plan["spells"] = [s for s in plan["spells"] if s["spell"] != "poison"] + [{"spell": "poison", "count": 1}]
    plan["steps"].append({"order": 50, "action": "spell", "unit": "poison", "target_u": 28, "target_v": 22,
                          "target_id": "SCT1", "timing": "", "reason": ""})
    w = " ".join(critic.review(plan, rep, BASE, 13, PLAYER)["warnings"])
    assert "Poison only damages troops" in w and "No freeze covers SCT1" in w


def test_template_armies_fill_camps_with_owned_troops():
    from wr import tactician as T
    from wr.gamedata import TROOPS, capacity
    for style in ("hybrid", "dragon_rider", "pekka_smash"):
        army, _ = T._army_from_template(style, capacity(13)["army"], capacity(13)["spells"],
                                        {"hog_rider", "miner", "balloon", "minion", "pekka", "bowler", "wizard"}, set())
        used = sum(a["count"] * TROOPS[a["unit"]]["space"] for a in army)
        assert used >= 0.9 * capacity(13)["army"]


def test_framepick_prefers_steady_zoomed_out_view(tmp_path):
    import cv2
    import numpy as np
    from wr import framepick
    p = tmp_path / "s.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 20, (320, 180))
    rng = np.random.default_rng(0)
    base = np.zeros((180, 320, 3), np.uint8); base[:] = (40, 140, 60)            # grass (zoomed out)
    base[40:140, 100:220] = (60, 160, 200)                                         # village
    for k in range(0, 320, 8):
        cv2.line(base, (k, 40), (k, 140), (20, 20, 20), 1)                         # detail
    for i in range(80):
        if i < 40:   # zoomed-in pan: no grass, moving noise
            f = rng.integers(0, 255, (180, 320, 3), dtype=np.uint8)
        else:        # steady zoomed-out view
            f = base.copy()
        w.write(f)
    w.release()
    frames = framepick.read_video(str(p))
    img, info = framepick.best(frames)
    assert info["t"] >= 2.0 and info["zoomed_out"] and info["blended"] >= 3


def test_vision_sanity_merges_duplicates_and_caps_counts():
    from wr.vision_tagger import sanity
    b = [{"id": "", "type": "inferno_tower", "u": 20 + k * 5, "v": 20, "source": "x"} for k in range(4)]
    b += [{"id": "", "type": "scattershot", "u": 15, "v": 15, "source": "x"},
          {"id": "", "type": "scattershot", "u": 15.8, "v": 15.5, "source": "x"}]   # same building twice
    out, notes = sanity(b)
    assert sum(x["type"] == "inferno_tower" for x in out) == 3
    assert sum(x["type"] == "scattershot" for x in out) == 1
    assert {x["id"] for x in out} >= {"INF1", "INF2", "INF3", "SCT1"} and notes


def test_baseline_drops_are_legal_and_autofix_snaps_illegal_ones():
    from wr.scout import is_legal_drop
    rep, *_ = scout.analyse(BASE)
    plan = tactician.baseline_plan(rep, 13, PLAYER)
    assert all(is_legal_drop((s["target_u"], s["target_v"]), BASE) for s in plan["steps"] if s["action"] == "deploy")
    plan["steps"][0]["target_u"], plan["steps"][0]["target_v"] = 22, 22
    changes = critic.autofix_structure(plan, rep, BASE)
    assert any("legal drop spot" in c for c in changes)
    assert critic.review(plan, rep, BASE, 13, PLAYER)["ok"]


def test_fixed_army_is_used_exactly():
    rep, *_ = scout.analyse(BASE)
    p = dict(PLAYER, army_fixed=[{"unit": "hog_rider", "count": 30}, {"unit": "miner", "count": 15}],
             spells_fixed=[{"spell": "freeze", "count": 2}, {"spell": "healing", "count": 3}])
    plan = tactician.baseline_plan(rep, 13, p)
    assert {(a["unit"], a["count"]) for a in plan["army"]} == {("hog_rider", 30), ("miner", 15)}
    assert {(s["spell"], s["count"]) for s in plan["spells"]} == {("freeze", 2), ("healing", 3)}
    assert sum(1 for s in plan["steps"] if s["unit"] == "freeze") <= 2
    v = critic.review(plan, rep, BASE, 13, p)
    assert v["ok"], v["errors"]


def test_memory_learns_from_real_results():
    from wr import memory, tournament
    T = tournament.run(BASE, 13, PLAYER)
    top = T["results"][0]
    rid = memory.log_run(BASE, 13, top["plan"], top["verdict"], "test")
    memory.log_result(rid, 0, 22.0, "got wrecked by traps")
    memory.log_result(memory.log_run(BASE, 13, top["plan"], top["verdict"], "test"), 0, 30.0)
    T2 = tournament.run(BASE, 13, PLAYER)
    again = next(r for r in T2["results"] if r["label"] == top["label"])
    assert again["score"] < top["score"]                       # failures lower the score
    assert "traps" in T2["lessons"] and any("Past raids" in n for n, _, _ in again["parts"])


def test_user_rules_obeyed_and_enforced():
    rep, *_ = scout.analyse(BASE)
    p = dict(PLAYER, rules={"banned_troops": ["hog_rider"], "banned_spells": ["poison"],
                            "heroes_home": ["archer_queen"]})
    plan = tactician.baseline_plan(rep, 13, p)
    assert "hog_rider" not in {a["unit"] for a in plan["army"]}
    assert "poison" not in {s["spell"] for s in plan["spells"]}
    assert "archer_queen" not in {s["unit"] for s in plan["steps"]}
    assert critic.review(plan, rep, BASE, 13, p)["ok"]
    plan["army"].append({"unit": "hog_rider", "count": 1})
    assert any("Breaks your rule" in e for e in critic.review(plan, rep, BASE, 13, p)["errors"])


def test_ai_budget_limits_rounds(monkeypatch):
    import time as _t
    from wr import warroom
    calls = []

    def slow(*a, **k):
        calls.append(1)
        _t.sleep(0.3)
        return {"_error": "busy"}, 300
    monkeypatch.setattr(tactician, "chat_json", slow)
    monkeypatch.setattr("wr.warroom.chat_text", lambda *a, **k: None)
    p = dict(PLAYER, rules={"ai_budget_s": 0.1, "max_ai_rounds": 3})
    r = warroom.run_attack(BASE, 13, p, use_llm=True)
    assert r["verdict"]["ok"] and r["usage"]["ai_calls"] <= 2 and r["run_id"]


def test_chat_blocks_hallucinated_answers(monkeypatch):
    from wr import chat, warroom
    R = warroom.run_attack(BASE, 13, PLAYER, use_llm=False)
    F = chat.facts(R)
    drafts = iter(["Freeze INF9 at 0:59 with 40 hog riders.", "Use electro dragons."])
    monkeypatch.setattr(chat, "chat_text", lambda *a, **k: next(drafts))
    out = chat.ask("When do I freeze?", F, use_llm=True)
    assert out["source"] == "rules" and out["removed"] and "INF9" in " ".join(out["removed"])
    good = F["verified_timeline"][0]
    monkeypatch.setattr(chat, "chat_text", lambda *a, **k: f"First: {good}.")
    assert chat.ask("What first?", F, use_llm=True)["source"] == "llm"


def test_chief_overview_fact_checked(monkeypatch):
    from wr import warroom
    monkeypatch.setattr(tactician, "chat_json", lambda *a, **k: ({"_error": "offline"}, 1))
    monkeypatch.setattr("wr.warroom.chat_text", lambda *a, **k: "Lead with 50 electro dragons on INF9.")
    r = warroom.run_attack(BASE, 13, PLAYER, use_llm=True)
    assert "electro" not in r["brief"].lower() and any("Fact check" in m["text"] for m in r["log"])


def test_village_box_sets_map_scale_even_with_tight_building_boxes():
    """Vision boxes are often too tight (old bug: map came out ~1/3 size). The village outline must win."""
    import numpy as np
    from wr import autocal
    from wr.gamedata import DEF
    tw, r = 20.0, 0.74
    true = MapGrid((660, 40), (660 + 22 * tw, 40 + 22 * tw * r), (660, 40 + 44 * tw * r), (660 - 22 * tw, 40 + 22 * tw * r))
    dets = []
    for b in BASE:
        x, y = true.to_px(b["u"], b["v"])
        dets.append({"type": b["type"], "cx": x, "cy": y, "w": 0.35 * DEF[b["type"]]["size"] * tw, "h": 0})  # tight boxes
    xs = [true.to_px(u, v)[0] for u, v in ((1.5, 42.5), (42.5, 1.5))]
    village = [min(xs), 40 + 2 * tw * r, max(xs), 40 + 42 * tw * r]                  # ~41 tiles across
    img = np.zeros((900, 1320, 3), np.uint8)
    g, info = autocal.calibrate(img, dets, village)
    assert info["source"] == "village outline" and info["inside"] == 1.0
    assert abs(info["tile_px"] - tw) / tw < 0.12
    for b in BASE[:6]:
        u, v = g.to_tile(*true.to_px(b["u"], b["v"]))
        assert abs(u - b["u"]) < 3 and abs(v - b["v"]) < 3


def test_vision_column_hallucinations_are_dropped():
    from wr.vision_tagger import _drop_columns
    col = [{"type": "air_defense", "cx": 760 + i, "cy": 760 + 33 * k, "w": 20, "h": 20} for k, i in enumerate([0, 2, 1, 3])]
    real = [{"type": "inferno_tower", "cx": 570, "cy": 920, "w": 20, "h": 20},
            {"type": "inferno_tower", "cx": 1000, "cy": 930, "w": 20, "h": 20}]
    out, dropped = _drop_columns(col + real, 1320)
    assert dropped == 3 and sum(o["type"] == "inferno_tower" for o in out) == 2


def test_vision_row_hallucinations_are_dropped():
    from wr.vision_tagger import _drop_columns
    # exactly what the 8B model did on a real video: 5 wizard towers / 4 air defenses in perfect rows
    wiz = [{"type": "wizard_tower", "cx": 528 + 53 * k, "cy": 990 + (k % 2), "w": 20, "h": 20} for k in range(5)]
    air = [{"type": "air_defense", "cx": 875 + 57 * k, "cy": 985, "w": 20, "h": 20} for k in range(4)]
    diag = [{"type": "x_bow", "cx": 700 + 40 * k, "cy": 900 + 30 * k, "w": 20, "h": 20} for k in range(4)]
    real = [{"type": "inferno_tower", "cx": 877, "cy": 720, "w": 20, "h": 20},
            {"type": "inferno_tower", "cx": 972, "cy": 767, "w": 20, "h": 20},
            {"type": "inferno_tower", "cx": 1040, "cy": 962, "w": 20, "h": 20}]
    out, dropped = _drop_columns(wiz + air + diag + real, 2000)
    assert dropped == 4 + 3 + 3
    assert sum(o["type"] == "inferno_tower" for o in out) == 3          # real, irregular layout survives


def test_vision_pipeline_find_zoom_verify(monkeypatch):
    """Full-frame scan + 4 zoomed tiles + the Vision Critic; 'other' verdicts are dropped, mislabels corrected."""
    import json as _j
    import numpy as np
    from wr import vision_tagger as V
    monkeypatch.setattr("wr.llm.OFF", False)    # this test mocks the model, so run the real pipeline
    calls = []

    class R:
        status_code, text = 200, ""
        def __init__(s, t): s.t = t
        def raise_for_status(s): pass
        def json(s): return {"message": {"content": s.t}}

    def post(url, json=None, timeout=0):
        imgs = json["messages"][0].get("images", [])
        if len(imgs) > 1:
            calls.append("verify")
            return R(_j.dumps(["other"] + ["scattershot"] * (len(imgs) - 1)))
        calls.append("scan")
        if len(calls) == 1:
            return R(_j.dumps([{"label": "village", "bbox_2d": [120, 280, 880, 720]},
                               {"label": "inferno tower", "bbox_2d": [400, 450, 420, 470]}]))
        return R(_j.dumps([{"label": "inferno tower", "bbox_2d": [300, 300, 340, 340]}]))
    monkeypatch.setattr(V.requests, "post", post)
    monkeypatch.setattr(V, "free_gpu", lambda m: None)
    dets, info = V.detect(np.zeros((384, 848, 3), np.uint8))
    assert calls.count("scan") == 5 and calls[-1] == "verify"
    assert info["verify"]["dropped"] == 1 and info["verify"]["relabelled"] == len(dets)
    assert all(d["verified"] and d["type"] == "scattershot" for d in dets)


def test_secondary_defenses_scanned_and_capped():
    from wr import vision_tagger as V
    assert {"cannon", "archer_tower", "mortar", "bomb_tower", "air_sweeper"} <= set(V.SCANNED)
    assert V._label("cannon") == "cannon" and V._label("Archer Tower") == "archer_tower"
    b = [{"id": "", "type": "cannon", "u": 3 + 4 * k, "v": 5 + (k * 7) % 30, "source": "x"} for k in range(9)]
    out, notes = V.sanity(b)
    assert sum(x["type"] == "cannon" for x in out) == 7 and any("max 7" in n for n in notes)


def test_critic_flags_impossible_tag_counts():
    rep, *_ = scout.analyse(BASE)
    bad = BASE + [dict(BASE[0], id="TH2", u=5, v=5), dict(BASE[0], id="TH3", u=40, v=40)]
    plan = tactician.baseline_plan(rep, 13, PLAYER)
    w = critic.review(plan, rep, bad, 13, PLAYER)["warnings"]
    assert any("3 town halls" in x for x in w)


def test_tag_ids_unique_across_types():
    from wr import vision_tagger as V
    from wr.gamedata import DEF
    b = [{"id": "", "type": t, "u": 3 + 2 * i, "v": 4 + i, "source": "x"} for i, t in enumerate(DEF)]
    b += [{"id": "", "type": "air_defense", "u": 30, "v": 30, "source": "x"}, {"id": "", "type": "air_sweeper", "u": 35, "v": 10, "source": "x"}]
    out, _ = V.sanity(b)
    ids = [x["id"] for x in out]
    assert len(ids) == len(set(ids))
    assert {"AD1", "AD2", "SWP1", "SWP2", "TH1"} <= set(ids)


def test_verified_row_survives_and_outer_caps_ignore_centre():
    from wr import vision_tagger as V
    row = [{"type": "archer_tower", "cx": 300 + 60 * k, "cy": 500, "w": 20, "h": 20, "verified": True} for k in range(3)]
    out, dropped = V._drop_columns(row, 1300)
    assert dropped == 0 and len(out) == 3
    b = [{"id": "", "type": "cannon", "u": 2 + 3 * k, "v": 2, "source": "x", "_rank": (0 if k < 7 else 1, 0)} for k in range(9)]
    out, _ = V.sanity(b)
    kept_u = sorted(x["u"] for x in out)
    assert kept_u == [2 + 3 * k for k in range(7)]          # verified edge cannons kept, not the 'central' guesses


def test_edge_tags_clamped_into_plan_range():
    from wr import vision_tagger as V
    g = MapGrid((500, 0), (940, 330), (500, 660), (60, 330))
    x, y = g.to_px(44.8, 20)
    out = V.to_buildings([{"type": "cannon", "cx": x, "cy": y, "w": 20, "h": 20}], g)
    assert out and 0 <= out[0]["u"] <= 44 and 0 <= out[0]["v"] <= 44
