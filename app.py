"""AI War Room — friendly Streamlit UI.  Run:  streamlit run app.py"""
import json
import os
import tempfile
import time

import cv2
import numpy as np
import pandas as pd
import streamlit as st

from wr import autocal, chat, detector, theme, economy, framepick, memory, raid, render, replay, tournament, vision_tagger
from wr.coc_api import fetch_player, summarise, war_windows
from wr.gamedata import DATA, DEF, ROOT, SPELLS, TROOPS, capacity
from wr.geometry import MapGrid
from wr.warroom import run_attack

try:
    from streamlit_image_coordinates import streamlit_image_coordinates as img_click
except ImportError:
    img_click = None

st.set_page_config(page_title="AI War Room", layout="wide", page_icon="⚔️")
S = st.session_state
for k, v in {"corners": [], "buildings": [], "last_click": None, "result": None, "img": None, "player": None,
             "src": None, "dtype": "town_hall"}.items():
    S.setdefault(k, v)

DISPLAY_W = 820
CORNERS = [("TOP", "⬆️"), ("RIGHT", "➡️"), ("BOTTOM", "⬇️"), ("LEFT", "⬅️")]
TROOP_ICON = {"hog_rider": "🐗", "miner": "⛏️", "wall_breaker": "💣", "baby_dragon": "🐉", "dragon": "🐲",
              "dragon_rider": "🐲", "balloon": "🎈", "pekka": "🤖", "bowler": "🎳", "witch": "🧙‍♀️",
              "wizard": "🧙", "healer": "💖", "golem": "🗿", "ice_golem": "🧊", "lava_hound": "🌋",
              "electro_dragon": "⚡", "yeti": "❄️", "valkyrie": "🪓", "barbarian": "🗡️", "archer": "🏹",
              "giant": "💪", "goblin": "💰", "minion": "🦇", "headhunter": "🎯", "root_rider": "🌱",
              "electro_titan": "⚡", "apprentice_warden": "📖"}
SPELL_ICON = {"freeze": "🧊", "rage": "😡", "healing": "💚", "lightning": "⚡", "poison": "☠️", "earthquake": "🌍",
              "haste": "💨", "jump": "🦘", "clone": "👯", "invisibility": "👻", "recall": "↩️", "skeleton": "💀",
              "bat": "🦇", "overgrowth": "🌿"}
HERO_ICON = {"barbarian_king": "👑", "archer_queen": "🏹", "grand_warden": "📖", "royal_champion": "🛡️",
             "minion_prince": "🦇"}
DEF_ICON = {"town_hall": "🏰", "inferno_tower": "🔥", "scattershot": "💥", "eagle_artillery": "🦅",
            "air_defense": "🎯", "x_bow": "🏹", "clan_castle": "🛡️", "monolith": "🗿", "wizard_tower": "🧙",
            "air_sweeper": "🌬️", "hidden_tesla": "⚡", "bomb_tower": "💣", "mortar": "🎆", "archer_tower": "🗼",
            "cannon": "⚙️", "spell_tower": "✨", "multi_archer_tower": "🏹", "ricochet_cannon": "🎱"}
SHORT = {"town_hall": "TH", "inferno_tower": "Inferno", "scattershot": "Scatter", "eagle_artillery": "Eagle",
         "air_defense": "Air Def", "x_bow": "X-Bow", "clan_castle": "CC", "monolith": "Monolith",
         "wizard_tower": "Wizard", "air_sweeper": "Sweeper", "hidden_tesla": "Tesla", "bomb_tower": "Bomb T",
         "mortar": "Mortar", "archer_tower": "Archer T", "cannon": "Cannon", "spell_tower": "Spell T",
         "multi_archer_tower": "Multi Arch", "ricochet_cannon": "Ricochet"}
KEY_TAGS = ["town_hall", "inferno_tower", "scattershot", "eagle_artillery", "air_defense", "x_bow", "clan_castle",
            "monolith", "wizard_tower"]
MORE_TAGS = [t for t in DEF if t not in KEY_TAGS]
SIDE_TEXT = {"top": "⬇️ from the TOP", "top_right": "↙️ from the TOP-RIGHT", "right": "⬅️ from the RIGHT",
             "bottom_right": "↖️ from the BOTTOM-RIGHT", "bottom": "⬆️ from the BOTTOM",
             "bottom_left": "↗️ from the BOTTOM-LEFT", "left": "➡️ from the LEFT", "top_left": "↘️ from the TOP-LEFT"}
AGENT_ICON = {"Scout": "🔭", "Battle Tactician": "🗡️", "Critic": "🧐", "Chief Reviewer": "👑", "Memory": "📚"}
AGENT_NEXT = {"Memory": "🗡️ Tactician is drafting a plan with past lessons…",
              "Scout": "🗡️ Tactician is drafting a plan…", "Battle Tactician": "🧐 Critic is checking the plan…",
              "Critic": "👑 Chief Reviewer is writing your briefing…"}


_WOOD = [0]


def wood(parent=None):
    """A bordered panel the Clash theme paints as a wooden board (via its st-key-wood_* class)."""
    _WOOD[0] += 1
    parent = parent or st
    try:
        return parent.container(border=True, key=f"wood_{_WOOD[0]}")
    except TypeError:   # older Streamlit without container keys
        return parent.container(border=True)


def pretty(name):
    return str(name).replace("_", " ").title()


def mmss(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


def fmt_h(h):
    h = float(h)
    if h < 1:
        return "now"
    d, r = divmod(round(h), 24)
    return f"{d}d {r}h" if d else f"{r}h"


def chips(items, icons, key):
    return "  ".join(f"{icons.get(i[key], '•')} **{i['count']}** {pretty(i[key])}" for i in items) or "—"


# ======================================================================== sidebar
with st.sidebar:
    st.title("⚔️ AI War Room")
    st.caption("Five AI agents plan your attack and check each other's work.")
    st.subheader("👤 You")
    th = st.number_input("Your Town Hall level", 9, 17, 13)
    tag = st.text_input("Your player tag", "#SAMPLE", help="#SAMPLE = demo player")
    up = st.multiselect("Heroes upgrading right now", DATA["heroes"], format_func=pretty)
    with st.expander("⚙️ Advanced"):
        use_llm = st.toggle("Use local AI (Ollama)", True, help="Off = instant rule-based plans")
        os.environ["WR_MODEL"] = st.text_input("Planner model", os.environ.get("WR_MODEL", "qwen3:14b"))
        vmodel = st.text_input("Vision model", "qwen3-vl:8b-instruct")
        token = st.text_input("Clash of Clans API token", type="password")
        S.clash_theme = st.toggle("🎨 Clash-style theme", S.get("clash_theme", True))
    if S.player is None or st.button("🔄 Load my troops"):
        raw, src = fetch_player(tag, token or None)
        S.player, S.player_src = summarise(raw, up), src
    if S.player:
        S.player["heroes_upgrading"] = up
        S.player["heroes_available"] = [h for h in S.player["heroes"] if h not in up]
        st.success(f"**{S.player['name']}** · TH{S.player['th']}"
                   + ("" if S.get("player_src") == "live API" else f"  \n⚠️ {S.get('player_src', '')}") + "  \n"
                   f"{len(S.player['troops'])} troops · {len(S.player['spells'])} spells  \n"
                   + " ".join(HERO_ICON.get(h, "🦸") for h in S.player["heroes_available"]))
    cap = capacity(th)
    st.caption(f"Army camps {cap['army']} · spell slots {cap['spells']}")
    with st.expander("🪖 My army right now (optional)", expanded=bool(S.get("army_on"))):
        st.caption("Already trained an army? Enter it and every plan will use exactly these troops and spells. "
                   "Leave it empty to let the AI choose the best army for you.")
        S.army_on = st.toggle("Plan with my trained army", S.get("army_on", False))
        if S.army_on:
            troop_opts = sorted(TROOPS, key=pretty)
            spell_opts = sorted(SPELLS, key=pretty)
            a_df = st.data_editor(S.get("army_df", pd.DataFrame([{"troop": "hog_rider", "count": 27},
                                                                  {"troop": "miner", "count": 20}])),
                                  num_rows="dynamic", hide_index=True, width="stretch", key="army_ed",
                                  column_config={"troop": st.column_config.SelectboxColumn("Troop", options=troop_opts),
                                                 "count": st.column_config.NumberColumn("How many", min_value=0, step=1)})
            s_df = st.data_editor(S.get("spell_df", pd.DataFrame([{"spell": "freeze", "count": 3},
                                                                  {"spell": "rage", "count": 2}])),
                                  num_rows="dynamic", hide_index=True, width="stretch", key="spell_ed",
                                  column_config={"spell": st.column_config.SelectboxColumn("Spell", options=spell_opts),
                                                 "count": st.column_config.NumberColumn("How many", min_value=0, step=1)})
            army_rows = [{"unit": r.troop, "count": int(r.count or 0)} for r in a_df.itertuples()
                         if isinstance(r.troop, str) and r.troop in TROOPS and (r.count or 0) > 0]
            spell_rows = [{"spell": r.spell, "count": int(r.count or 0)} for r in s_df.itertuples()
                          if isinstance(r.spell, str) and r.spell in SPELLS and (r.count or 0) > 0]
            used = sum(TROOPS[a["unit"]]["space"] * a["count"] for a in army_rows)
            sused = sum(SPELLS[x["spell"]]["space"] * x["count"] for x in spell_rows)
            (st.error if used > cap["army"] else st.caption)(f"Housing {used}/{cap['army']} · spells {sused}/{cap['spells']}")
        else:
            army_rows, spell_rows = [], []
    if S.player:
        if army_rows:
            S.player["army_fixed"], S.player["spells_fixed"] = army_rows, spell_rows
            S.player["troops"] = sorted(set(S.player["troops"]) | {a["unit"] for a in army_rows})
            S.player["spells"] = sorted(set(S.player["spells"]) | {x["spell"] for x in spell_rows})
        else:
            S.player.pop("army_fixed", None); S.player.pop("spells_fixed", None)
    with st.expander("🛡️ House rules & AI limits"):
        st.caption("The agents must obey these. The Critic rejects any plan that breaks them.")
        r_bt = st.multiselect("Never use these troops", sorted(TROOPS), format_func=pretty)
        r_bs = st.multiselect("Never use these spells", sorted(SPELLS), format_func=pretty)
        r_hh = st.multiselect("Heroes stay home", DATA["heroes"], format_func=pretty)
        r_mr = st.slider("Max AI planning rounds", 1, 3, 3, help="each round is one call to the local AI")
        r_bud = st.slider("AI time budget (seconds, 0 = no limit)", 0, 300, 0, step=15,
                          help="when the budget runs out, the Chief stops the AI and uses the verified plan")
    if S.player:
        S.player["rules"] = {"banned_troops": r_bt, "banned_spells": r_bs, "heroes_home": r_hh,
                             "max_ai_rounds": r_mr, "ai_budget_s": r_bud}
    with st.expander("ℹ️ Use my real troops"):
        st.markdown("Type your real player tag above and paste a Clash of Clans API token in **⚙️ Advanced** "
                    "(make one at developer.clashofclans.com, allowed IP **45.79.218.79**), then click "
                    "**🔄 Load my troops**. Without a token the app uses a demo player's troops.")

if S.get("clash_theme", True):
    theme.inject(st)
    theme.title(st)
else:
    st.markdown("## ⚔️ AI War Room")
tab_war, tab_defend, tab_village = st.tabs(["⚔️ Plan an attack", "🛡️ Defend my base", "🏗️ Plan upgrades"])


# ======================================================================== attack tab helpers
def set_image(raw_img, name):
    ph, pw = int(raw_img.shape[0] * 0.3), int(raw_img.shape[1] * 0.15)
    S.img = cv2.copyMakeBorder(raw_img, ph, ph, pw, pw, cv2.BORDER_CONSTANT, value=(30, 30, 30))
    S.raw_img, S.pad = raw_img, (pw, ph)
    S.img_name, S.corners, S.buildings, S.result = name, [], [], None


def load_demo():
    img, corners = render.blank_base()
    demo = json.loads((ROOT / "data" / "sample_base.json").read_text())
    S.img, S.img_name, S.corners, S.buildings, S.result = img, "Demo base (TH13)", corners, demo["buildings"], None
    S.raw_img, S.pad = img, (0, 0)


def live_debate(box):
    def say(m):
        with box.chat_message(m["agent"], avatar=AGENT_ICON.get(m["agent"])):
            st.markdown(f"**{m['agent']}** · {m['t']}s  \n{m['text']}")
        box.update(label=AGENT_NEXT.get(m["agent"], "Finishing…"))
    return say


def run_plan(buildings):
    with st.status("🔭 Scout is studying the base…", expanded=True) as box:
        try:
            S.result = run_attack(buildings, th, S.player, use_llm, on_say=live_debate(box))
            box.update(label=f"✅ Plan ready in {S.result['log'][-1]['t']:.0f}s", state="complete", expanded=False)
        except Exception as e:  # noqa  never crash the demo: fall back to the instant verified plan
            T = tournament.run(buildings, th, S.player)
            T["_buildings"] = buildings
            S.tour = T
            S.result = tour_result(T, T["results"][0])
            box.update(label="⚠️ The AI planner had a problem, so here's the instant verified plan instead",
                       state="error", expanded=False)
            st.caption(f"Details: {str(e)[:200]}")


def auto_scout(frame, name, plan_too=False):
    """frame -> vision tags -> auto-calibrated map -> (optional) instant verified plan. Falls back gracefully."""
    with st.status("🤖 AI scan: find, zoom into 4 tiles, verify each defense (1–3 min)", expanded=True) as box:
        try:
            dets, info = vision_tagger.detect(frame, vmodel, timeout=150)
        except Exception as e:  # noqa
            set_image(frame, name)
            box.update(label="AI couldn't read this base: the frame is loaded, click the 4 corners instead",
                       state="error")
            st.caption(str(e)[:300])
            return
        st.write(f"🔭 Spotted {len(dets)} defenses in {info['ms'] / 1000:.0f}s")
        grid_raw, cinfo = autocal.calibrate(frame, dets, info.get("village"))
        set_image(frame, name)
        if grid_raw is None:
            box.update(label="Couldn't line up the map automatically: click the 4 corners (the frame is loaded)",
                       state="error")
            return
        px, py = S.pad
        S.corners = [(x + px, y + py) for x, y in (grid_raw.to_px(0, 0), grid_raw.to_px(44, 0),
                                                   grid_raw.to_px(44, 44), grid_raw.to_px(0, 44))]
        S.buildings, notes = vision_tagger.to_buildings(dets, grid_raw, with_notes=True)
        st.write(f"📐 Map lined up automatically ({len(S.buildings)} defenses on the map)")
        if notes:
            st.write("🧐 Critic cleaned the AI's tags: " + "; ".join(notes))
        valid = [b for b in S.buildings if -0.5 <= b["u"] <= 44.5 and -0.5 <= b["v"] <= 44.5]
        if plan_too and len(valid) >= 5:
            S.tour = tournament.run(valid, th, S.player)
            S.tour["_buildings"] = valid
            S.result = tour_result(S.tour, S.tour["results"][0])
            st.write(f"🏆 Best plan: {S.tour['results'][0]['label']} ({S.tour['results'][0]['score']}/100)")
        box.update(label=f"✅ Auto-scout done: {len(valid)} defenses tagged"
                         + (", plan ready below. Check the tags and fix any on the map." if S.result else
                            ". Check the tags, add any missing ones, then make your plan."),
                   state="complete", expanded=False)
    S.src = None
    st.rerun()


def progress(step_done):
    labels = ["Load a base", "Mark the map", "Get your plan"]
    cols = st.columns(3)
    for i, (c, lab) in enumerate(zip(cols, labels)):
        state = "✅" if step_done[i] else ("🔵" if all(step_done[:i]) else "⚪")
        c.markdown(f"#### {state} {i + 1}. {lab}")



def tour_result(T, r):
    """Turn a tournament entry into the same result shape the War Room returns."""
    v = r["verdict"]
    army = ", ".join(f"{a['count']} {pretty(a['unit'])}" for a in r["plan"]["army"])
    brief = (f"Tournament pick: **{r['label']}** ({r['score']}/100) entering "
             f"{SIDE_TEXT.get(r['plan']['entry_side'], '')}.\n\n**Army:** {army}.\n\n**Risks:** "
             + ("; ".join(w.rstrip(".") for w in v["warnings"]) or "none flagged by the Critic") + ".")
    log = [{"agent": "Scout", "t": 0, "text": "Scouted the base for three army styles."}]
    for x in T["results"]:
        log.append({"agent": "Battle Tactician", "t": 0, "text": f"Drafted {x['label']} from {x['plan']['entry_side']}."})
        log.append({"agent": "Critic", "t": 0, "text": f"{x['label']}: "
                    + ("approved" if x["verdict"]["ok"] else "rejected") + f", score {x['score']}/100."})
    if T.get("lessons"):
        log.insert(1, {"agent": "Memory", "t": 0, "text": f"Past raids: {T['lessons']}."})
    log.append({"agent": "Chief Reviewer", "t": 0, "text": brief})
    try:
        rid = memory.log_run(T.get("_buildings", []), th, r["plan"], v, "tournament")
    except Exception:  # noqa
        rid = None
    return {"scout": T["scout"], "ground": T["ground"], "air": T["air"], "plan": r["plan"], "verdict": v,
            "log": log, "brief": brief, "run_id": rid, "usage": {"ai_calls": 0, "seconds": 0}}


def show_tournament(T):
    st.markdown("### 🏆 Strategy Tournament")
    st.caption("Same base, three armies. Each plan is built from your troops, auto-fixed and checked by the Critic, "
               "then scored. The score is a guide for comparing plans, not a star prediction.")
    if T.get("lessons"):
        st.info(f"📚 **Memory:** {T['lessons']}. Past results are part of each score.")
    cols = st.columns(3)
    for i, (c, r) in enumerate(zip(cols, T["results"])):
        with wood(c):
            crown = "👑 " if i == 0 and r["score"] > 0 else ""
            st.markdown(f"#### {crown}{r['label']}")
            st.markdown(f"## {r['score']}/100")
            st.progress(r["score"] / 100)
            st.markdown(f"⚔️ {SIDE_TEXT.get(r['plan']['entry_side'], r['plan']['entry_side'])}")
            st.markdown(chips(r["plan"]["army"], TROOP_ICON, "unit"))
            st.markdown(chips(r["plan"]["spells"], SPELL_ICON, "spell"))
            for name, got, mx in r["parts"]:
                st.caption(f"{name}: {got}/{mx}")
            if not r["verdict"]["ok"]:
                st.error("Critic rejected: " + "; ".join(r["verdict"]["errors"]))
            elif st.button("Use this plan", key=f"use_{r['style']}", width="stretch",
                           type="primary" if i == 0 else "secondary"):
                S.result = tour_result(T, r)
                st.rerun()

# ======================================================================== attack tab
def war_tab():
    grid = MapGrid(*S.corners) if len(S.corners) == 4 else None
    valid = [b for b in S.buildings if -0.5 <= b["u"] <= 44.5 and -0.5 <= b["v"] <= 44.5] if grid else []
    progress([S.img is not None, grid is not None and len(valid) >= 5, S.result is not None])

    # ---------------- step 1: load a base
    if S.img is None or S.src == "change":
        st.markdown("##### Where's the enemy base?")
        b = st.columns(4)
        if b[0].button("🎮 Try the demo base", width="stretch", type="primary"):
            load_demo(); S.src = None; st.rerun()
        if b[1].button("🖼️ Screenshot", width="stretch"):
            S.src = "shot"
        if b[2].button("🎬 Scouting video", width="stretch"):
            S.src = "video"
        if b[3].button("🖥️ Grab my screen", width="stretch"):
            S.src = "screen"
        if S.src == "shot":
            f = st.file_uploader("Drop a fully zoomed-out screenshot of the enemy base", type=["png", "jpg", "jpeg"])
            if f is not None:
                set_image(cv2.imdecode(np.frombuffer(f.read(), np.uint8), cv2.IMREAD_COLOR), f.name)
                S.src = None; st.rerun()
        elif S.src == "video":
            vf = st.file_uploader("Drop your scouting video", type=["mp4", "mov", "avi", "mkv"])
            if vf is not None and S.get("video_name") != vf.name:
                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(vf.name)[1])
                tmp.write(vf.read()); tmp.close()
                with st.spinner("Reading the video…"):
                    S.video_frames, S.video_name = framepick.read_video(tmp.name), vf.name
                    S.best_img, S.best_info = framepick.best(S.video_frames) if S.video_frames else (None, None)
                vision_tagger.warm(vmodel)   # model loads while you look at the frame
            if S.get("video_frames") and S.get("best_img") is not None:
                bi = S.best_info
                st.markdown(f"**🎯 Best view found automatically at {bi['t']:.1f}s** "
                            f"(steadiest, sharpest, fully zoomed out; {bi['blended']} frames blended to clean it)")
                st.image(cv2.cvtColor(S.best_img, cv2.COLOR_BGR2RGB), width=560)
                if not bi["zoomed_out"]:
                    st.warning("This video may not show the whole base zoomed out: pick a frame below if needed.")
                a1, a2 = st.columns(2)
                if a1.button("⚡ AUTO-SCOUT: tag it and plan my attack", type="primary", width="stretch"):
                    auto_scout(S.best_img, f"{S.video_name} @ {bi['t']:.0f}s", plan_too=True)
                if a2.button("✋ Use this view, I'll tag it myself", width="stretch"):
                    set_image(S.best_img, f"{S.video_name} @ {bi['t']:.0f}s"); S.src = None; st.rerun()
                with st.expander("Or pick a different moment yourself"):
                    fr = S.video_frames
                    idx = np.linspace(0, len(fr) - 1, 8).astype(int)
                    cols = st.columns(4)
                    for j, ix in enumerate(idx):
                        with cols[j % 4]:
                            th_img = cv2.resize(fr[ix][1], (220, int(220 * fr[ix][1].shape[0] / fr[ix][1].shape[1])))
                            st.image(cv2.cvtColor(th_img, cv2.COLOR_BGR2RGB))
                            if st.button(f"Use {fr[ix][0]:.0f}s", key=f"pick{ix}", width="stretch"):
                                set_image(fr[ix][1], f"{S.video_name} @ {fr[ix][0]:.0f}s")
                                S.src = None; st.rerun()
        elif S.src == "screen":
            st.info("Open the base on your emulator or phone mirror. Click the button, then switch to it: "
                    "the screen is grabbed after 3 seconds.")
            if st.button("📸 Grab in 3 seconds", type="primary"):
                import mss
                time.sleep(3)
                with mss.mss() as sct:
                    shot = np.asarray(sct.grab(sct.monitors[1]))
                set_image(cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR), "Screen capture")
                S.src = None; st.rerun()
        if S.img is None:
            return

    # small bar showing which base is loaded
    bar = st.columns([4, 1, 1])
    bar[0].markdown(f"**Base:** {S.img_name}")
    if bar[1].button("🔁 Change base", width="stretch"):
        S.src = "change"; st.rerun()
    if bar[2].button("🧹 Start over", width="stretch"):
        S.corners, S.buildings, S.result = [], [], None; st.rerun()

    # ---------------- step 2: mark the map
    img = S.img
    scale = DISPLAY_W / img.shape[1]
    left, right = st.columns([3, 2])
    with right:
        if not grid:
            mode = "corners"
            name, arrow = CORNERS[len(S.corners)]
            st.markdown(f"### 📍 Click the **{name}** tip {arrow}")
            st.progress(len(S.corners) / 4, text=f"Corner {len(S.corners) + 1} of 4")
            st.caption("Click the tips of the **grass diamond** the base sits on (not the walls). "
                       "If a tip is off-screen, follow the two grass edges into the dark border and click where they meet.")
            if S.corners and st.button("↩️ Undo corner"):
                S.corners.pop(); st.rerun()
            if S.get("img_name") != "Demo base (TH13)":
                st.divider()
                st.caption("Or let the AI try (experimental):")
                if st.button("🤖 Let AI find the map and defenses", width="stretch"):
                    auto_scout(S.raw_img, S.img_name)
        else:
            mode = "tag"
            st.markdown("### 🏷️ Tap a type, then click it on the map")
            counts = {t: sum(1 for b in S.buildings if b["type"] == t) for t in DEF}
            cols = st.columns(2)
            for i, t in enumerate(KEY_TAGS):
                label = f"{DEF_ICON[t]} {SHORT.get(t, pretty(t))} {counts[t]}"
                if cols[i % 2].button(label, key=f"t_{t}", width="stretch",
                                      type="primary" if S.dtype == t else "secondary"):
                    S.dtype = t; st.rerun()
            with st.expander("More building types"):
                cols2 = st.columns(2)
                for i, t in enumerate(MORE_TAGS):
                    if cols2[i % 2].button(f"{DEF_ICON.get(t, '•')} {SHORT.get(t, pretty(t))} {counts[t]}", key=f"t_{t}",
                                           width="stretch", type="primary" if S.dtype == t else "secondary"):
                        S.dtype = t; st.rerun()
            st.markdown(f"Now placing: **{DEF_ICON.get(S.dtype, '•')} {pretty(S.dtype)}**")
            c_u, c_c = st.columns(2)
            if S.buildings and c_u.button("↩️ Undo last", width="stretch"):
                S.buildings.pop(); S.result = None; st.rerun()
            if S.buildings and c_c.button("🗑️ Clear tags", width="stretch"):
                S.buildings, S.result = [], None; st.rerun()
            need = 5 - len(valid)
            if need > 0:
                st.info(f"Tag **{need} more** to unlock your plan. The big threats matter most: "
                        f"🏰 Town Hall, 🔥 Infernos, 💥 Scattershots, 🦅 Eagle, 🎯 Air Defenses.")
            if S.get("img_name") != "Demo base (TH13)":
                if st.button("🤖 AI: tag the defenses for me (experimental)", width="stretch"):
                    with st.spinner("AI is reading the base…"):
                        try:
                            found, info = vision_tagger.autotag(S.raw_img, grid, S.pad, vmodel)
                            S.buildings, S.result = found, None
                            st.rerun()
                        except Exception as e:  # noqa
                            st.error(f"{e}")
            if detector.available() and st.button("🔎 Detector: tag defenses", width="stretch"):
                S.buildings = detector.detect(img, grid); S.result = None; st.rerun()
            with st.expander("✏️ Edit tags as a table"):
                if S.buildings:
                    df = pd.DataFrame(S.buildings)[["id", "type", "u", "v"]]
                    edited = st.data_editor(df, num_rows="dynamic", width="stretch", height=240,
                                            column_config={"type": st.column_config.SelectboxColumn(options=list(DEF))})
                    S.buildings = [r for r in edited.to_dict("records") if r.get("type") in DEF]
            with st.expander("💾 Save or load this base"):
                st.download_button("Save base", json.dumps({"corners": [list(map(float, c)) for c in S.corners],
                                                             "buildings": S.buildings}), "base.json", width="stretch")
                lf = st.file_uploader("Load a saved base", type=["json"])
                if lf:
                    d = json.loads(lf.read())
                    S.corners, S.buildings = [tuple(c) for c in d["corners"]], d["buildings"]
                    st.rerun()

    preview = render.blueprint(img, grid, S.buildings, show_ranges=True) if grid else img.copy()
    for i, c in enumerate(S.corners):
        cv2.circle(preview, (int(c[0]), int(c[1])), 9, (0, 255, 255), -1)
        render.label(preview, CORNERS[i][0], (c[0] + 12, c[1]), (0, 255, 255), 0.6)
    shown = cv2.cvtColor(cv2.resize(preview, None, fx=scale, fy=scale), cv2.COLOR_BGR2RGB)
    with left:
        click = img_click(shown, key="base") if img_click else st.image(shown)
    if img_click and click and click != S.last_click:
        S.last_click = click
        x, y = click["x"] / scale, click["y"] / scale
        if mode == "corners" and len(S.corners) < 4:
            S.corners.append((x, y))
        elif mode == "tag":
            u, v = grid.to_tile(x, y)
            if -0.5 <= u <= 44.5 and -0.5 <= v <= 44.5:
                n = sum(1 for b in S.buildings if b["type"] == S.dtype) + 1
                S.buildings.append({"id": f"{S.dtype[:3].upper()}{n}", "type": S.dtype, "u": round(u, 1),
                                    "v": round(v, 1)})
            else:
                st.toast("That spot is outside the base map: click on the grass diamond.", icon="⚠️")
        S.result = None
        st.rerun()

    if not grid or len(valid) < 5:
        return

    # ---------------- step 3: the plan
    st.divider()
    g1, g2 = st.columns([3, 2])
    if g1.button("⚔️  MAKE MY ATTACK PLAN", type="primary", width="stretch"):
        S.tour = None
        run_plan(valid)
    if g2.button("🏆 Strategy Tournament: compare 3 armies", width="stretch"):
        S.tour = tournament.run(valid, th, S.player)
        S.tour["_buildings"] = valid
    if S.get("tour"):
        show_tournament(S.tour)
    R = S.result
    if not R:
        st.caption("⚔️ asks the AI agents to plan and debate (20–60 s). "
                   "🏆 instantly drafts three different armies and lets the Critic score them.")
        return
    p, v = R["plan"], R["verdict"]
    co = raid.callouts(p, R["scout"])

    if v["ok"]:
        st.success(f"### ✅ Your plan: {pretty(p.get('strategy_name', 'Attack'))}  \nChecked and approved by the Critic"
                   + (f" · {len(v['warnings'])} thing(s) to watch" if v["warnings"] else ""))
    else:
        st.warning("Plan has issues the Critic couldn't fix: see details below.")

    c1, c2, c3 = st.columns([1, 2, 2])
    with wood(c1):
        st.markdown("**⚔️ Attack**")
        st.markdown(f"### {SIDE_TEXT.get(p.get('entry_side'), p.get('entry_side', '?'))}")
    with wood(c2):
        st.markdown(f"**🪖 Army** · {v['housing']}/{capacity(th)['army']}")
        st.markdown(chips(p.get("army", []), TROOP_ICON, "unit"))
        if p.get("heroes"):
            st.markdown("**Heroes:** " + "  ".join(f"{HERO_ICON.get(h, '🦸')} {pretty(h)}" for h in p["heroes"]))
    with wood(c3):
        st.markdown(f"**🧪 Spells** · {v['spell_space']}/{capacity(th)['spells']}")
        st.markdown(chips(p.get("spells", []), SPELL_ICON, "spell"))

    with st.expander("✋ Change the plan yourself (the Critic re-checks your version)"):
        st.caption("Pick a different side, edit the army or any step, then press Re-check. "
                   "Raid Mode and the map update to your version once it's checked.")
        from wr.scout import DEPLOY
        sides = list(DEPLOY)
        o1, o2 = st.columns([1, 2])
        new_side = o1.selectbox("Attack from", sides, index=sides.index(p.get("entry_side", sides[0]))
                                if p.get("entry_side") in sides else 0,
                                format_func=lambda x: SIDE_TEXT.get(x, x), key=f"ov_side{R.get('run_id')}")
        army_df = o2.data_editor(pd.DataFrame(p.get("army", [])), num_rows="dynamic", hide_index=True,
                                 width="stretch", key=f"ov_army{R.get('run_id')}",
                                 column_config={"unit": st.column_config.SelectboxColumn("Troop", options=sorted(TROOPS)),
                                                "count": st.column_config.NumberColumn("How many", min_value=0, step=1)})
        spell_df = o2.data_editor(pd.DataFrame(p.get("spells", [])), num_rows="dynamic", hide_index=True,
                                  width="stretch", key=f"ov_spells{R.get('run_id')}",
                                  column_config={"spell": st.column_config.SelectboxColumn("Spell", options=sorted(SPELLS)),
                                                 "count": st.column_config.NumberColumn("How many", min_value=0, step=1)})
        cols_keep = [c for c in ["order", "action", "unit", "target_id", "target_u", "target_v", "timing"]
                     if c in pd.DataFrame(p["steps"]).columns]
        steps_df = st.data_editor(pd.DataFrame(p["steps"])[cols_keep], num_rows="dynamic", hide_index=True,
                                  width="stretch", key=f"ov_steps{R.get('run_id')}",
                                  column_config={"action": st.column_config.SelectboxColumn(
                                      options=["deploy", "spell", "ability"])})
        if st.button("🧐 Re-check my version with the Critic", type="primary"):
            import copy
            q = copy.deepcopy(p)
            old_side, q["entry_side"] = q.get("entry_side"), new_side
            q["army"] = [{"unit": r["unit"], "count": int(r["count"])} for r in army_df.to_dict("records")
                         if r.get("unit") in TROOPS and (r.get("count") or 0) > 0]
            q["spells"] = [{"spell": r["spell"], "count": int(r["count"])} for r in spell_df.to_dict("records")
                           if r.get("spell") in SPELLS and (r.get("count") or 0) > 0]
            q["steps"] = []
            for r in steps_df.to_dict("records"):
                if not r.get("unit") or r.get("action") not in ("deploy", "spell", "ability"):
                    continue
                r = {k: v for k, v in r.items() if not (isinstance(v, float) and np.isnan(v))}
                if r["action"] == "deploy" and new_side != old_side:   # follow the new side
                    r["target_u"], r["target_v"] = DEPLOY[new_side]
                r.setdefault("target_u", DEPLOY[new_side][0]); r.setdefault("target_v", DEPLOY[new_side][1])
                r["target_u"], r["target_v"] = float(r["target_u"]), float(r["target_v"])
                r.setdefault("reason", "your change")
                q["steps"].append(r)
            q["steps"].sort(key=lambda x: x.get("order", 99))
            q["strategy_name"] = f"your version from {new_side.replace('_', ' ')}"
            from wr import critic
            fixes = critic.autofix_structure(q, R["scout"], valid)
            v2 = critic.review(q, R["scout"], valid, th, S.player)
            log = list(R["log"]) + [{"agent": "Chief Reviewer", "t": 0, "text": "✋ Human override submitted."}]
            if fixes:
                log.append({"agent": "Critic", "t": 0, "text": "Auto-fixed your version: " + "; ".join(fixes) + "."})
            if v2["ok"]:
                log.append({"agent": "Critic", "t": 0, "text": "Your version is approved."
                            + (f" Watch out: {' | '.join(v2['warnings'])}" if v2["warnings"] else "")})
                try:
                    rid = memory.log_run(valid, th, q, v2, "human override")
                except Exception:  # noqa
                    rid = R.get("run_id")
                S.result = dict(R, plan=q, verdict=v2, log=log, run_id=rid,
                                brief=R["brief"] + f"\n\n**Human override:** attack {SIDE_TEXT.get(new_side, new_side)}, "
                                      "re-checked by the Critic.")
                st.rerun()
            else:
                st.error("The Critic rejected your version. Fix these and re-check:\n\n- " + "\n- ".join(v2["errors"]))

    m_left, m_right = st.columns([3, 2])
    with m_left:
        layer = st.radio("Show", ["🗺️ Attack plan", "🛡️ Ground danger", "✈️ Air danger"], horizontal=True,
                         label_visibility="collapsed")
        cov = {"🛡️ Ground danger": R["ground"], "✈️ Air danger": R["air"]}.get(layer)
        bp = render.blueprint(img, grid, valid, R["scout"], p if layer == "🗺️ Attack plan" else None, cov,
                              show_ranges=layer == "🗺️ Attack plan")
        st.image(cv2.cvtColor(bp, cv2.COLOR_BGR2RGB), width="stretch")
        st.download_button("⬇️ Download this map", cv2.imencode(".png", bp)[1].tobytes(), "attack_plan.png")
    with m_right:
        st.markdown("#### 📋 Step by step")
        for c in co["timeline"]:
            if c["kind"] in ("deploy", "spell", "ability"):
                icon = {"deploy": "🪖", "spell": "✨", "ability": "💥"}[c["kind"]]
                st.markdown(f"`{mmss(c['t'])}` {icon} {c['text']}")
        if v["warnings"]:
            st.markdown("#### ⚠️ Watch out")
            for w in v["warnings"]:
                st.markdown(f"- {w}")

    st.markdown("### 🎙️ Raid Mode + Replay")
    st.caption("🎬 **Preview 4×** to watch the plan play out on the base. In a real attack, press **START RAID** "
               "as your first troop lands and follow the voice callouts.")
    import streamlit.components.v1 as components
    clean = render.blueprint(img, grid, valid, show_ranges=False)
    html, hh = replay.build(clean, grid, p, R["scout"], co)
    components.html(html, height=hh)

    u = R.get("usage") or {}
    if u:
        st.caption(f"🤖 AI calls used: {u.get('ai_calls', 0)} · {u.get('seconds', 0)} s"
                   + (f" (budget {u['budget_s']:.0f} s" + (", limit reached" if u.get("limited") else "") + ")"
                      if u.get("budget_s") else ""))
    if R.get("run_id"):
        with wood():
            st.markdown("#### 📝 How did the raid go?  *(the War Room remembers and learns)*")
            f1, f2, f3, f4 = st.columns([2, 2, 4, 2])
            stars = f1.radio("Stars", [0, 1, 2, 3], index=2, horizontal=True, key=f"stars{R['run_id']}")
            pct = f2.number_input("Destruction %", 0, 100, 75, key=f"pct{R['run_id']}")
            note = f3.text_input("What went wrong / right?", "", key=f"note{R['run_id']}",
                                 placeholder="e.g. hogs died to a giant bomb near the Eagle")
            f4.write("")
            if f4.button("💾 Save result", key=f"save{R['run_id']}", width="stretch"):
                try:
                    memory.log_result(R["run_id"], stars, pct, note)
                    st.success("Saved. Next time the Tactician and the Tournament will use this result.")
                except Exception as e:  # noqa
                    st.error(f"Couldn't save: {e}")
    with wood():
        st.markdown("#### 💬 Ask the War Room")
        st.caption("Ask anything about this plan: timings, spells, risks, why this side, the tournament, past raids, "
                   "your upgrades. Or say \"attack from the left\". Every AI answer is fact-checked against the "
                   "verified plan before you see it.")
        hist = S.setdefault("chat", [])
        for m in hist[-10:]:
            with st.chat_message(m["role"], avatar="🧑" if m["role"] == "user" else "👑"):
                st.markdown(m["text"])
                if m.get("badge"):
                    st.caption(m["badge"])
        cq1, cq2 = st.columns([5, 1])
        q = cq1.text_input("Your question", key=f"chat_q{len(hist)}", label_visibility="collapsed",
                           placeholder="e.g. When do I freeze the Infernos?  /  What if I attack from the top?")
        if cq2.button("Ask", width="stretch") and q.strip():
            hist.append({"role": "user", "text": q})
            cmd = chat.command(q)
            if cmd:
                import copy
                from wr import critic
                from wr.scout import DEPLOY
                qplan = copy.deepcopy(p)
                qplan["entry_side"] = cmd["entry_side"]
                for stp in qplan["steps"]:
                    if stp["action"] == "deploy":
                        stp["target_u"], stp["target_v"] = DEPLOY[cmd["entry_side"]]
                qplan["strategy_name"] = f"{p.get('strategy_name', 'plan').split(' from ')[0]} from {cmd['entry_side']}"
                critic.autofix_structure(qplan, R["scout"], valid)
                v3 = critic.review(qplan, R["scout"], valid, th, S.player)
                if v3["ok"]:
                    S.result = dict(R, plan=qplan, verdict=v3, log=list(R["log"]) + [
                        {"agent": "Chief Reviewer", "t": 0, "text": f"✋ Switched to {cmd['entry_side']} by chat."},
                        {"agent": "Critic", "t": 0, "text": "Approved." + (f" Watch out: {' | '.join(v3['warnings'])}"
                                                                         if v3["warnings"] else "")}])
                    hist.append({"role": "assistant", "text": f"Done: attacking {SIDE_TEXT.get(cmd['entry_side'], '')}. "
                                 "The Critic re-checked it and approved. Raid Mode and the map are updated."
                                 + (f" Watch out: {'; '.join(v3['warnings'])}" if v3["warnings"] else ""),
                                 "badge": "✅ verified by the Critic"})
                else:
                    hist.append({"role": "assistant", "text": "I didn't switch: the Critic rejected that side. "
                                 + "; ".join(v3["errors"]), "badge": "🧐 Critic"})
            else:
                with st.spinner("Thinking…"):
                    F = chat.facts(R, S.get("tour"), S.get("sched_text"))
                    out = chat.ask(q, F, hist[:-1], use_llm)
                badge = ("✅ AI answer, fact-checked" if out["source"] == "llm"
                         else "📐 Answer from the verified plan (no AI)")
                if out["removed"]:
                    badge += f" · blocked an AI draft that {out['removed'][0]}"
                hist.append({"role": "assistant", "text": out["answer"], "badge": badge})
            st.rerun()
    with st.expander("📚 Past raids (War Room memory)"):
        try:
            hist = memory.history(30)
            if hist:
                hdf = pd.DataFrame(hist)
                hdf["when"] = pd.to_datetime(hdf.pop("ts"), unit="s").dt.strftime("%d %b %H:%M")
                st.dataframe(hdf[["run", "when", "strategy", "entry_side", "source", "stars", "percent", "note",
                                  "ai_calls"]], hide_index=True, width="stretch")
            else:
                st.caption("No raids yet. Plans and results you save appear here.")
        except Exception as e:  # noqa
            st.caption(f"Memory unavailable: {e}")
    with st.expander("👑 Chief Reviewer's briefing"):
        st.markdown(R["brief"])
    with st.expander("🧠 How the agents argued"):
        for m in R["log"]:
            with st.chat_message(m["agent"], avatar=AGENT_ICON.get(m["agent"])):
                st.markdown(f"**{m['agent']}** · {m['t']}s  \n{m['text']}")
    with st.expander("🔧 Technical details"):
        st.dataframe(pd.DataFrame(p["steps"]), width="stretch", hide_index=True)
        st.dataframe(pd.DataFrame([{"time": mmss(c["t"]), "cue": c["text"], "kind": c["kind"]}
                                   for c in co["timeline"]]), width="stretch", hide_index=True)


with tab_war:
    war_tab()

# ======================================================================== defend tab
with tab_defend:
    st.markdown("Load **your own** base in the ⚔️ tab (steps 1 and 2), then come back here. The Scout looks at it "
                "like an attacker would, and the agents test moving your defenses to close the gap.")
    if len(S.corners) != 4 or len(S.buildings) < 5:
        st.info("No base marked yet: in ⚔️ Plan an attack, load your base and tag at least 5 defenses "
                "(or click 🎮 Try the demo base).")
    else:
        dgrid = MapGrid(*S.corners)
        dvalid = [b for b in S.buildings if -0.5 <= b["u"] <= 44.5 and -0.5 <= b["v"] <= 44.5]
        if st.button("🛡️  FIND MY WEAK SPOT", type="primary", width="stretch"):
            with st.spinner("Scout is attacking your base from all 8 sides and testing fixes…"):
                S.defend = tournament.defend(dvalid)
        D = S.get("defend")
        if D:
            bg, ag = D["before"]["ground"], D["after"]["ground"]
            gain = (ag[1] - bg[1]) / bg[1] * 100 if bg[1] else 0
            k1, k2, k3 = st.columns(3)
            with wood(k1):
                st.markdown("**🎯 Attackers will come**")
                st.markdown(f"### {SIDE_TEXT.get(bg[0], bg[0]).split(' ', 1)[1]}")
                st.caption("the easiest ground path into your core")
            with wood(k2):
                st.markdown("**🛡️ Danger on that path**")
                st.markdown(f"### {bg[1]:.1f} → {ag[1]:.1f}")
                st.caption(f"{gain:+.0f}% harder after the suggested moves")
            with wood(k3):
                st.markdown("**✈️ Easiest air path**")
                st.markdown(f"### {SIDE_TEXT.get(D['before']['air'][0], '').split(' ', 1)[-1]}")
                st.caption(f"danger {D['before']['air'][1]:.1f} → {D['after']['air'][1]:.1f}")
            if D["moves"]:
                st.markdown("#### ✅ Suggested moves (each one re-checked by the Scout)")
                for m in D["moves"]:
                    st.markdown(f"- Move {DEF_ICON.get(m['type'], '•')} **{pretty(m['type'])} {m['id']}** toward the "
                                f"**{m['side'].replace('_', ' ')}** side. Weakest ground path becomes "
                                f"{m['ground_after'][0].replace('_', ' ')} at danger {m['ground_after'][1]:.1f}.")
            else:
                st.success("No single move made your weakest side stronger: this base is already well balanced.")
            d1, d2 = st.columns(2)
            rep0, gcov, _ = __import__("wr.scout", fromlist=["analyse"]).analyse(dvalid)
            before_img = render.blueprint(S.img, dgrid, dvalid, None, {"entry_side": bg[0], "steps": []}, gcov,
                                          show_ranges=False)
            after_img = render.blueprint(S.img, dgrid, D["buildings_after"], show_ranges=False)
            for m in D["moves"]:
                a_, b_ = dgrid.to_px(*m["from"]), dgrid.to_px(*m["to"])
                cv2.arrowedLine(after_img, (int(a_[0]), int(a_[1])), (int(b_[0]), int(b_[1])), (0, 255, 255), 3,
                                cv2.LINE_AA, tipLength=0.15)
            d1.image(cv2.cvtColor(before_img, cv2.COLOR_BGR2RGB), caption="Now: red = ground danger, arrow = attack path",
                     width="stretch")
            d2.image(cv2.cvtColor(after_img, cv2.COLOR_BGR2RGB), caption="After: yellow arrows = suggested moves",
                     width="stretch")
            st.caption("Danger = how much defense fire an attacker walks through on the way to your core "
                       "(sum of defense coverage along the path). Higher is safer.")

# ======================================================================== upgrades tab
with tab_village:
    st.markdown("Tell us what your builders are doing and when war is coming. "
                "We'll plan your upgrades so **your heroes are never asleep on war day**.")
    v1, v2 = st.columns(2)
    with wood(v1):
        st.markdown("#### 🔨 Your builders")
        nb = st.slider("How many builders?", 2, 7, 6)
        default_busy = [0.0, 3.0, 3.0, 40.0, 70.0, 100.0, 0.0]
        bdf = st.data_editor(pd.DataFrame({"Builder": [f"Builder {i + 1}" for i in range(nb)],
                                           "Busy for (hours)": default_busy[:nb]}),
                             hide_index=True, width="stretch", disabled=["Builder"], key=f"builders{nb}")
        free = [max(0.0, float(x)) for x in bdf["Busy for (hours)"]]
        lab = st.number_input("🧪 Laboratory busy for (hours)", 0.0, 500.0, 0.0)
    with wood(v2):
        st.markdown("#### ⚔️ War coming up?")
        mode = st.radio("War", ["No war", "One war", "Clan War League", "Custom"], horizontal=True, index=2,
                        label_visibility="collapsed")
        win = []
        if mode in ("One war", "Clan War League"):
            starts = st.number_input("Battle day starts in (hours)", 0.0, 240.0, 12.0)
            win = [(starts, starts + (24 if mode == "One war" else 24 * 7))]
            st.caption(f"Heroes must be awake from {fmt_h(win[0][0])} to {fmt_h(win[0][1])} from now.")
        elif mode == "Custom":
            default_wars = S.get("war_df", pd.DataFrame([{"start_h": 12.0, "end_h": 36.0}]))
            wars = st.data_editor(default_wars, num_rows="dynamic", width="stretch", key=f"wars{len(default_wars)}",
                                  column_config={"start_h": "Starts in (h)", "end_h": "Ends in (h)"})
            win = [(float(r.start_h), float(r.end_h)) for r in wars.itertuples() if r.end_h > r.start_h]
        with st.expander("📡 Get the real war schedule from my clan"):
            clan = st.text_input("Clan tag", "", placeholder="#2PP")
            if st.button("Fetch") and clan:
                try:
                    wins, info = war_windows(clan, token or None)
                    S.war_df = pd.DataFrame([{"start_h": a, "end_h": b} for a, b in wins])
                    st.success(" · ".join(info) + ". Choose **Custom** to use it.")
                except Exception as e:  # noqa
                    st.error(f"Couldn't read the war schedule: {e}")

    with wood():
        st.markdown("#### 💰 Your loot")
        use_loot = st.toggle("Plan around my loot (costs, savings, storage)", True)
        lc = st.columns(3)
        loot, income, caps = {}, {}, {}
        for col, (key, label, have, inc, capv) in zip(lc, [
                ("gold", "🟡 Gold", 10_000_000, 250_000, 12_000_000),
                ("elixir", "🟣 Elixir", 3_000_000, 250_000, 12_000_000),
                ("dark", "⚫ Dark Elixir", 120_000, 2_000, 350_000)]):
            with col:
                loot[key] = st.number_input(f"{label} now", 0, 50_000_000, have, step=100_000 if key != "dark" else 5_000,
                                            disabled=not use_loot)
                income[key] = st.number_input(f"{label} per hour", 0, 5_000_000, inc,
                                              step=10_000 if key != "dark" else 500, disabled=not use_loot,
                                              help="collectors + roughly what you farm per hour")
                caps[key] = st.number_input(f"{label} storage max", 0, 50_000_000, capv,
                                            step=500_000 if key != "dark" else 10_000, disabled=not use_loot)

    st.markdown("#### 📝 What do you want to upgrade?")
    ups = st.data_editor(pd.DataFrame([
        {"name": "Archer Queen", "hours": 168.0, "priority": 1, "kind": "builder", "is_hero": False, "cost": 250_000, "res": "dark"},
        {"name": "Grand Warden", "hours": 144.0, "priority": 2, "kind": "builder", "is_hero": False, "cost": 9_000_000, "res": "elixir"},
        {"name": "Inferno Tower", "hours": 192.0, "priority": 2, "kind": "builder", "is_hero": False, "cost": 9_000_000, "res": "gold"},
        {"name": "Eagle Artillery", "hours": 216.0, "priority": 2, "kind": "builder", "is_hero": False, "cost": 10_000_000, "res": "gold"},
        {"name": "Air Defense", "hours": 96.0, "priority": 3, "kind": "builder", "is_hero": False, "cost": 6_000_000, "res": "gold"},
        {"name": "Dragon Rider", "hours": 216.0, "priority": 1, "kind": "lab", "is_hero": False, "cost": 9_000_000, "res": "elixir"},
        {"name": "Freeze Spell", "hours": 168.0, "priority": 2, "kind": "lab", "is_hero": False, "cost": 150_000, "res": "dark"},
    ]), num_rows="dynamic", width="stretch", hide_index=True, column_config={
        "cost": st.column_config.NumberColumn("Cost", min_value=0, step=50_000, format="%d"),
        "res": st.column_config.SelectboxColumn("Paid in", options=["gold", "elixir", "dark"]),
        "name": st.column_config.TextColumn("Upgrade"),
        "hours": st.column_config.NumberColumn("Takes (hours)", min_value=1),
        "priority": st.column_config.NumberColumn("Priority (1 = most)", min_value=1, max_value=5, step=1),
        "kind": st.column_config.SelectboxColumn("Who does it", options=["builder", "lab"]),
        "is_hero": st.column_config.CheckboxColumn("Keep free on war days",
                                                   help="Heroes are detected automatically by name"),
    })
    st.caption("Heroes (King, Queen, Warden, Champion, Minion Prince) are recognised automatically.")

    if st.button("🗓️  PLAN MY UPGRADES", type="primary", width="stretch"):
        items = [economy.Upgrade(str(r.name), float(r.hours), int(r.priority), r.kind, bool(r.is_hero),
                                 float(r.cost or 0) if use_loot else 0.0, r.res if r.res in economy.RES_NAME else "gold")
                 for r in ups.itertuples() if r.name and r.hours and r.hours > 0]
        plan = economy.schedule(free, lab, items, win, loot=loot if use_loot else None,
                                income=income if use_loot else None, caps=caps if use_loot else None)
        chk = economy.verify(plan, win)
        if chk["ok"]:
            st.success("### ✅ Plan checked: no hero is upgrading on war day, no builder is double-booked"
                       + (", and you can afford every upgrade when it starts" if use_loot else ""))
        else:
            st.error(f"Check failed: {chk}")
        for a in plan.alerts:
            st.info(f"🔔 {a}")
        heroes = [r for r in plan.rows if r["hero"]]
        working = [r for r in plan.rows if not r["hero"] and r["who"] != "Laboratory"]
        labr = [r for r in plan.rows if r["who"] == "Laboratory"]
        k1, k2, k3 = st.columns(3)
        with wood(k1):
            st.markdown("**🦸 Heroes**")
            for r in heroes:
                st.markdown(f"{HERO_ICON.get(r['upgrade'].lower().replace(' ', '_'), '🦸')} **{r['upgrade']}** "
                            f"starts in {fmt_h(r['start_h'])} on {r['who']}"
                            + (" (waits for war to end)" if r.get("note") else ""))
            if not heroes:
                st.caption("No hero upgrades queued.")
        with wood(k2):
            st.markdown("**🔨 Builders**")
            for r in working:
                st.markdown(f"**{r['upgrade']}**: {r['who']}, starts {fmt_h(r['start_h'])}, done in {fmt_h(r['end_h'])}"
                            + (" ⏳" if "save" in r.get("note", "") else ""))
        with wood(k3):
            st.markdown("**🧪 Laboratory**")
            for r in labr:
                st.markdown(f"**{r['upgrade']}**: starts {fmt_h(r['start_h'])}, done in {fmt_h(r['end_h'])}")
        for name, why in plan.deferred:
            st.warning(f"Couldn't fit **{name}**: {why}")
        if use_loot and plan.rows:
            with wood():
                st.markdown("**💰 Loot plan**")
                icon = {"gold": "🟡", "elixir": "🟣", "dark": "⚫"}
                lcols = st.columns(3)
                for col, r in zip(lcols, ["gold", "elixir", "dark"]):
                    spend = sum(x["cost"] for x in plan.rows if x.get("res") == r)
                    col.metric(f"{icon[r]} {economy.RES_NAME[r]} to spend", economy._fmt(spend),
                               f"you have {economy._fmt(loot[r])}", delta_color="off")
                waits = [x for x in plan.rows if "save" in x.get("note", "")]
                for x in waits:
                    st.markdown(f"⏳ **{x['upgrade']}** {x['note']} (starts in {fmt_h(x['start_h'])})")
                if not waits:
                    st.markdown("Everything is affordable right away.")
        df = pd.DataFrame(plan.rows)
        if not df.empty:
            import altair as alt
            df["Type"] = df["hero"].map({True: "Hero", False: "Other"})
            bars = alt.Chart(df).mark_bar(cornerRadius=4).encode(
                x=alt.X("start_h:Q", title="hours from now"), x2="end_h:Q", y=alt.Y("who:N", sort=None, title=None),
                color=alt.Color("Type:N", scale=alt.Scale(domain=["Hero", "Other"], range=["#e4572e", "#4c78a8"])),
                tooltip=["upgrade", "start_h", "end_h", "note"])
            text = alt.Chart(df).mark_text(align="left", dx=4, color="white").encode(
                x="start_h:Q", y=alt.Y("who:N", sort=None), text="upgrade")
            layers = [bars, text]
            if win:
                wdf = pd.DataFrame([{"s": a, "e": b, "War": "War"} for a, b in win])
                layers.insert(0, alt.Chart(wdf).mark_rect(opacity=0.2, color="gold").encode(x="s:Q", x2="e:Q"))
            st.markdown("#### 🗓️ Timeline  (gold = war)")
            st.altair_chart(alt.layer(*layers), width="stretch")
        S.sched_text = economy.explain(plan, win)
        with st.expander("📄 Summary and full table"):
            st.markdown(S.sched_text)
            st.dataframe(df, width="stretch", hide_index=True)
