# ⚔️ AI War Room: Clash of Commits 2026 (PS-AI-03)

**Team:** The Mentalists · **Event:** Clash of Commits, IEEE RAS VIT Chennai · **Track:** AI & Machine Learning

Five AI agents scout an enemy Clash of Clans base, argue over the attack plan, **check each other's work**, call your spells live while you attack, and plan your upgrades around war, all **running locally** (Ollama + Qwen) on a laptop.

> **Core idea:** the AI proposes, **code verifies every fact.** Housing space, spell space, legal drop spots, hero availability, war-day conflicts and loot balances are computed deterministically, and every AI-written sentence is fact-checked, so the agents can't hallucinate a base or break the game's rules.

📋 **[JUDGING.md](JUDGING.md)** maps every judging metric to the feature, the code and the measured evidence.

| | |
|---|---|
| ![Home](docs/screens/1_home.png) | ![Plan](docs/screens/2_plan.png) |
| ![Live raid](docs/screens/3_live_raid.png) | ![Village](docs/screens/4_village.png) |
| ![Guardrails](docs/screens/5_guardrails.png) | ![Advisor](docs/screens/7_leo.png) |

## Results at a glance
| Metric | What it does | Measured |
|---|---|---|
| **Battle & Scouting (30%)** | Video/emulator → best frame → vision scan (find → zoom → verify → rules) → auto-calibrated map → verified plan → **live raid calls that react** to what happens | 1,050 plans all obey the game rules; 96% of tags within 3 tiles over 540 calibration cases |
| **Upgrade & Economy (25%)** | Builders, lab, heroes and loot scheduled around real war times, with a before/after proof | Default example: **291 hero-hours** of war downtime and **3 unaffordable starts** avoided |
| **Teamwork & Guardrails (25%)** | Critic loop, memory of real results, house rules, AI cost limits, hallucination guard, one-click guardrail self-test | **6/6** deliberate rule breaks caught |
| **Dashboard & Polish (20%)** | Live council view, annotated maps, Gantt timeline, human override everywhere, advisor chat | Works on desktop and phones; no console errors in full browser QA |

## Architecture
```mermaid
flowchart LR
  V[Video / screenshot / emulator] --> F[framepick: best frame]
  F --> VT[vision_tagger: find, zoom, verify, rules]
  VT --> AC[autocal: map grid]
  AC --> H{Player confirms tags}
  H --> S[Scout: coverage, 8 entry sides]
  S --> T[Tactician: local LLM]
  T --> C[Critic: rules + auto-fix]
  C -- reject --> T
  C -- approve --> CH[Chief: verified briefing, fact-checked]
  M[(Memory: SQLite)] --> T
  CH --> R[Raid Mode: timed calls]
  R -- live events --> L[live.adapt] --> C
  E[Economy: war + loot aware] --> CV[verify + before/after]
  CH & CV --> UI[Game UI + Leo advisor]
```

## The agents
| Agent | Role | Grounding |
|---|---|---|
| 🦉 **Hoot · Scout** | Maps every defense's range, ranks 8 entry sides, flags trap pockets | 100% code (isometric geometry) |
| 🦊 **Rook · Tactician** | Army, entry, spell placement and hero timing | Local LLM (`qwen3:14b`, JSON schema); picks troop *shares*, code computes counts |
| 🐦 **Quill · Critic** | Rejects rule breaks with exact reasons, auto-fixes safe ones; also verifies live raid changes | 100% code rules |
| 🦫 **Bea · Economist** | Builders, lab, heroes, loot, war windows | Deterministic scheduler + verifier |
| 🦁 **Leo · Chief** | Final verification, briefing, and the advisor chat | Code checks + fact-checked LLM text |

## Quick start (Windows)
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
ollama pull qwen3:14b                 # planner
ollama pull qwen3-vl:8b-instruct      # vision scan
python -m uvicorn api.main:app --port 8000
# open http://localhost:8000
```
Try **▶ Watch a demo** on the home screen, or **Attack → 🎬 Scouting video / 📱 Live from emulator**.
Without Ollama everything still works with the verified rule-based planner.

Run the checks: `python -m pytest -q` (63 tests, also run by GitHub Actions on every push) and the release QA scripts in [`tests/qa/`](tests/qa/README.md).
A Streamlit version of the dashboard is also included: `streamlit run app.py`.

### Backend API (for a custom frontend)
```powershell
uvicorn api.main:app --host 0.0.0.0 --port 8000
```
Interactive docs at `http://localhost:8000/docs`. Full contract with examples is in **[API.md](API.md)**, including the live-debate stream (`POST /plan/stream`).

### Using a real base
1. **Attack → 🎬 Scouting video**, **🖼️ Screenshot** or **📱 Live from emulator** (sharpest). Choose **🎯 Precise** for the most accurate scan.
2. The AI tags the defenses and sizes the map. Green ring = verified, orange **?** = check it. Click a wrong tag to remove it; tap a type and click to add one. Use **📐 Map fit** if the white diamond isn't on the grass edge.
3. **⚔️ Make my plan** (live council debate) or **🏆 Tournament**. Change the side if you like; the Critic re-checks it.
4. **▶ Raid mode** while you attack; tap **💥 Defense down / 💀 Hero down / 🐢 Push stalled / 🛡️ Castle troops out** and the remaining calls re-plan live.
5. Save how the raid went: the War Room remembers it.

### Real player data
Get a key at developer.clashofclans.com. At venues with changing IPs, use the RoyaleAPI proxy:
```powershell
$env:COC_API_BASE="https://cocproxy.royaleapi.dev/v1"   # whitelist 45.79.218.79 on your key
```
Paste the token in **⚙️ Commander**. Never commit your token. The API is read-only and never logs into the game.

## Run it in the cloud
The repo deploys as a Docker web service with no GPU needed (see [DEPLOY.md](DEPLOY.md)). On **Render**: *New → Blueprint →* pick this repo, and `render.yaml` sets everything up.

The cloud copy runs in **cloud demo mode** (`WR_LLM=off`). The Scout, the verified rule-based planner, the Critic, the guardrail self-test, live raid calls, the Village planner, memory and the advisor all work. Auto-Scout and the LLM debate need the local Ollama models, so the cloud copy shows a clear message and offers the demo base or hand tagging instead.

## Project layout
```
web/                   Game frontend (HTML/CSS/JS, no build step), served at /play
api/main.py            FastAPI backend (REST + SSE), see API.md and /docs
wr/framepick.py        Best-frame picker for scouting videos
wr/vision_tagger.py    Vision scan: find -> zoom tiles -> Vision Critic -> rules
wr/autocal.py          Map calibration from the village outline (+ sanity checks)
wr/scout.py            Scout: coverage grids, entry ranking, legal drop spots
wr/tactician.py        Tactician: LLM planner, trained army, house rules, fallback
wr/critic.py           Critic: rule checks + safe auto-fixes
wr/warroom.py          Orchestrates the debate, memory, cost limits, Chief briefing
wr/live.py             Live raid adaptation + guardrail self-test
wr/raid.py             Raid Mode callout timing
wr/tournament.py       Strategy Tournament + Defend Mode
wr/economy.py          Upgrade & Economy: war + loot aware scheduler, verify, before/after
wr/memory.py           SQLite memory of plans and real raid results
wr/grounding.py        Hallucination guard (names, ids, times, numbers)
wr/chat.py             Leo advisor, personalised and fact-checked
data/game_data.json    Troop, spell and defense stats, capacities
tests/                 63 unit/API tests; tests/qa/ release QA suites
app.py                 Streamlit version of the dashboard
Dockerfile, render.yaml  Cloud deploy (cloud demo mode); see DEPLOY.md
```

## Honest limitations
- The 8B vision model can still miss or mislabel small defenses on low-resolution video, so every tag shows its confidence and the player confirms before planning.
- Live raid calls react to events the player taps; reading the live battle video automatically is the next step.
- Upgrade costs and times are entered by the player (Supercell's API doesn't expose builder or laboratory state).

## Notes
- Runs offline except for the optional Clash of Clans API call. Without Ollama, plans use the verified rule-based planner.
- Built with Python, FastAPI, OpenCV, Ollama and Qwen (`qwen3:14b`, `qwen3-vl:8b-instruct`); frontend in plain HTML/CSS/JS with original artwork.
- Fan project, not affiliated with or endorsed by Supercell.
