# AI War Room — Backend API (for the frontend)

Base URL: `http://<laptop-ip>:8000`. Interactive docs, where you can try every call: **`/docs`**.
All requests and responses are JSON unless noted. CORS is open to all origins (set `WR_CORS` to restrict it).

## Run the backend
```powershell
cd ai-war-room
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn api.main:app --host 0.0.0.0 --port 8000
```
Ollama must be running for AI plans (`qwen3:14b`). If it isn't, every endpoint still works using the rule-based fallback.

## Coordinate system (read this first)
- The base is a **44 × 44 tile grid**. A building position is `{u, v}` in tiles, from 0 to 44.
  - `u` runs along the **TOP → RIGHT** edge of the grass diamond.
  - `v` runs along the **TOP → LEFT** edge.
- To turn screenshot clicks into tiles, the user first clicks the **4 corners** of the grass build area: `top`, `right`, `bottom`, `left` (pixels in the original image). Then convert every later click with `POST /map/convert`.

## Typical frontend flow
```
GET  /health                         → show "AI online / offline (rules only)" badge
GET  /gamedata                       → defense types + colors for the tag picker & legend
POST /player {tag}                   → player's real troop levels (optional)
[image or video]
  POST /video/frames (multipart)     → thumbnails; user picks a zoomed-out one
  POST /video/frame  (multipart, t)  → full-size PNG of that frame
user clicks 4 corners, then defenses
  POST /map/convert {corners, pixels}→ tiles (+ on_map flags) for each click
POST /plan/stream {buildings, th, player}  → live debate (SSE), then the final result
POST /render (multipart)             → annotated blueprint PNG
POST /raid/callouts {plan}           → timed callout script; speak it live during the attack
POST /war/schedule {clan_tag, token} → real war windows → feed into /schedule
POST /schedule {...}                 → upgrade timeline (Village Planner tab)
```
For a quick UI test without a screenshot, use `GET /demo/base`. It returns ready-made buildings that work with `/plan` and `/render` (no image needed).

---

## Endpoints

### `GET /health`
```json
{"ok": true, "version": "1.0.0", "default_model": "qwen3:14b",
 "ollama": {"ok": true, "installed": ["qwen3:14b", "qwen3-vl:8b"], "loaded": [], "busy": false}}
```
`ollama.busy = true` means a plan is running. Disable the Run button while it's true.

### `GET /gamedata`
`defenses[type] = {size, min, max, targets, priority, color:[B,G,R]}`, plus `troops`, `spells`, `heroes` and `capacity_by_th`.
Note that colors are **BGR** (OpenCV order). Reverse them for CSS.

### `POST /player`
```json
{"tag": "#ABC123", "token": "<optional CoC API token>", "heroes_upgrading": ["archer_queen"]}
```
→ `{"player": {"name","th","troops":{name:level},"spells":{...},"heroes":{...},"heroes_available":[...]}, "source": "live API" | "cache (...)" | "sample player (offline)"}`

### `POST /map/convert`
```json
{"corners": {"top":[450,40],"right":[860,450],"bottom":[450,860],"left":[40,450]},
 "pixels": [[450,450]], "tiles": [[22,22]]}
```
→ `{"fit_error_px": 0.0, "tiles": [[22.0,22.0]], "pixels": [[450.0,450.0]], "on_map": [true]}`
If `fit_error_px` is above about 15, ask the user to redo the corners.

### `POST /scout` — instant (about 15 ms)
`{"buildings": [Building...], "include_coverage": false}` → threats, entry ranking, CC lure check and trap pockets. Good for a live preview while the user is tagging.

### `POST /plan` — blocking
```json
{"buildings": [{"id":"TH","type":"town_hall","u":22,"v":22}, ...],
 "th": 13,
 "player": {"tag": "#SAMPLE", "heroes_upgrading": []},
 "use_llm": true, "max_rounds": 3, "include_coverage": false}
```
Response:
```json
{"scout": {...}, "plan": {"strategy_name","entry_side","army":[{unit,count}],"spells":[{spell,count}],
                          "heroes":[...],"steps":[{order,action,unit,target_u,target_v,target_id?,timing,reason}],"summary"},
 "verdict": {"ok": true, "errors": [], "warnings": [...], "housing": 299, "spell_space": 11, "air_share": 0.0},
 "brief": "Chief Reviewer briefing text",
 "debate": [{"agent":"Scout","t":0.01,"text":"..."}, ...],
 "plan_source": "llm" | "rule-based" | "fallback", "fallback_reason": "...only when fallback",
 "player_source": "...", "elapsed_s": 24.3}
```
Timing: `use_llm=false` takes under 100 ms; `use_llm=true` takes about 20–90 s on the RTX 5080.

### `POST /plan/stream` — same request, Server-Sent Events (use this for the UI)
```
event: open     data: {}
event: message  data: {"agent":"Battle Tactician","t":20.1,"text":"Round 1 (llm, ...)"}   ← one per agent turn
event: result   data: <same JSON as /plan>
event: error    data: {"detail":"..."}
```
`EventSource` only supports GET, so read the stream with `fetch`:
```js
const res = await fetch(`${API}/plan/stream`, {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(req)});
const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
while (true) {
  const {value, done} = await reader.read(); if (done) break;
  buf += dec.decode(value, {stream:true});
  let i; while ((i = buf.indexOf("\n\n")) >= 0) {
    const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
    const ev = /event: (\w+)/.exec(chunk)?.[1]; const data = /data: (.*)/s.exec(chunk)?.[1];
    if (ev === "message") addChatBubble(JSON.parse(data));
    if (ev === "result")  showResult(JSON.parse(data));
    if (ev === "error")   showError(JSON.parse(data).detail);
  }
}
```

### `POST /render` — multipart → `image/png`
Fields:
- `image` (optional file).
- `payload` (JSON string): `{"corners": Corners|null, "buildings": [...], "result": <response of /plan>|null, "layer": "plan"|"ground"|"air"|"none"}`.

With no image or no corners, it draws on a clean demo board.

### `POST /schedule`
```json
{"builders_free_h": [0, 3, 3, 40, 70, 100], "lab_free_h": 0,
 "war_windows": [[20, 44], [44, 68]],
 "upgrades": [{"name":"Archer Queen","hours":168,"priority":1,"kind":"builder","is_hero":true},
              {"name":"Dragon Rider","hours":216,"priority":1,"kind":"lab"}],
 "explain": false}
```
→ `{"rows":[{upgrade,who,start_h,end_h,hero,note}], "deferred":[{name,reason}], "alerts":[...], "verified":{"ok":true,"hero_conflicts":[],"double_booked":[]}, "explanation"?}`

### `POST /raid/callouts` — live raid callouts
`{"plan": <the plan object from /plan>}` →
```json
{"timeline": [{"t": 0.0, "text": "Deploy Hog Rider at the right", "kind": "deploy", "step": 1},
              {"t": 13.2, "text": "Get ready: Freeze on INF1 + Freeze on SCT1", "kind": "ready", "step": 2},
              {"t": 16.2, "text": "Freeze on INF1 + Freeze on SCT1 now!", "kind": "spell", "step": 2}, ...],
 "checklist": ["Army: ...", "Spells: ...", "Entry: right"], "battle_s": 180, "pace_tiles_per_s": 2.0}
```
`kind` is one of `deploy | ready | spell | ability | info`. Start a timer when the player deploys the first troop, show each `text` at time `t`, and speak it offline with the browser:
```js
const u = new SpeechSynthesisUtterance(text); u.rate = 1.15; speechSynthesis.speak(u);
```
Browsers only allow speech after a user click, so start it from a "START RAID" button.

### `POST /war/schedule` — real war days
`{"clan_tag": "#2PP", "token": "<CoC API token>"}` → `{"war_windows": [[24.0, 48.0], ...], "info": [...]}`
These are hours from now when heroes must be available (the current war plus Clan War League rounds). Pass them as `war_windows` to `/schedule`. Without a token you get 422, and if the API is down you get 502.

### Video and vision (multipart)
- `POST /video/frames`: `video` file, `per_second` (default 1), `max_frames` (default 30), `thumb_width` (default 320) → `{fps, duration_s, frames:[{t, jpeg_base64}]}`
- `POST /video/frame`: `video` file and `t` (seconds) → full-size PNG
- `POST /map/autocalibrate` **(experimental)**: `image` → `{corners, buildings, calibration}`. Can take 20–60 s, and the result must be reviewed by the user.
- `POST /map/tag` **(experimental)**: `image` and `corners` (JSON string) → `{buildings}`

## Errors
| Code | When | Body |
|---|---|---|
| 422 | invalid input (unknown defense type, off-map tile, duplicate ids, fewer than 3 buildings, bad TH, bad war window) | `{"detail": [...]}` or `{"error":"invalid_input","detail":"..."}` |
| 400 | undecodable image or video | `{"detail": "..."}` |
| 413 | file too large (image over 15 MB, video over 200 MB) | `{"detail": "..."}` |
| 500 | unexpected | `{"error":"internal_error","detail":"..."}` |

## Valid defense types
`town_hall, clan_castle, cannon, archer_tower, mortar, air_defense, wizard_tower, air_sweeper, hidden_tesla, bomb_tower, x_bow, inferno_tower, eagle_artillery, scattershot, monolith, spell_tower, multi_archer_tower, ricochet_cannon`

## New in 1.1.0

### `POST /tournament`  (<100 ms, no LLM)
Body: `{"buildings": [...], "th": 13, "player": {"tag": "#SAMPLE"}}`
Returns `{"winner": "hybrid", "results": [{"style", "label", "score" (0-100), "breakdown": [{"name","points","max"}], "plan", "verdict"}]}`, best first. Each plan is Critic-verified. The score compares plans; it is not a star prediction.

### `POST /defend`  (~1 s)
Body: `{"buildings": [...]}` (the user's OWN base).
Returns `{"before": {"ground": [side, danger], "air": [side, danger]}, "after": {...}, "moves": [{"id","type","from":[u,v],"to":[u,v],"side","ground_after","air_after"}], "buildings_after": [...]}`. Danger = defense coverage summed along the attacker's easiest path (higher = safer). Every move is re-checked by the Scout.

## New in 1.2.0
### `POST /video/best`  (~1 s, no AI)
Multipart `video`. Auto-picks the steadiest, sharpest, fully zoomed-out view and returns `{"t", "score", "blended", "zoomed_out", "png_base64", "width", "height"}`. The PNG is a median of up to 5 steady frames (cleaner than any single frame). One-click auto-scout for the frontend: `/video/best` → `/map/autocalibrate` (with that PNG) → `/tournament` or `/plan`.

## New in 1.3.0
- **Legal drops:** every `deploy` step now targets the border strip just outside the 44×44 grid (u or v between -3 and 47). Draw the drop marker there.
- **Plan with the player's trained army:** add `"army": [{"unit": "hog_rider", "count": 27}], "spells": [{"spell": "freeze", "count": 3}]` inside `player` for `/plan`, `/plan/stream` or `/tournament`. Plans then use exactly that army, and `/tournament` compares the 3 best entry sides for it.

## Fastest frontend (one-click flow)
```
POST /video/best        (video)               -> clean PNG of the best frame
POST /map/autocalibrate (that PNG)            -> corners + tagged buildings   (20-90 s, needs Ollama)
POST /tournament        {buildings, th, player} -> 3 scored, verified plans    (<100 ms)
POST /raid/callouts     {plan}                -> timed voice script for Raid Mode
POST /render            {...}                 -> blueprint PNG with the plan drawn on it
```

## New in 1.4.0 (memory, guardrails, human override)
- **House rules and AI cost limits:** put `"rules": {"banned_troops": ["hog_rider"], "banned_spells": ["poison"], "heroes_home": ["archer_queen"], "max_ai_rounds": 2, "ai_budget_s": 60}` inside `player`. Every planner obeys them, and the Critic rejects any plan that breaks them ("Breaks your rule: ...").
- `/plan` now also returns `run_id`, `usage` (`ai_calls`, `seconds`, `budget_s`, `limited`) and `lessons` (what memory told the agents).
- `POST /memory/result {run_id, stars, percent, note}`: records how the real raid went. Future plans and tournaments learn from it.
- `GET /memory?limit=30`: past plans with their results.
- `POST /review {plan, buildings, th, player}`: **human override**. Send the user's edited plan. The Critic auto-fixes what it safely can and returns `verdict`, `autofixes`, `run_id`, and new `callouts` if approved.
- `POST /schedule` now takes `loot`, `income_per_h`, `storage_caps` (`{gold, elixir, dark}`), plus `cost` and `res` per upgrade. Upgrades wait until they're affordable, you get "storage full" alerts, and `verified.unaffordable` re-checks the balance.

## New in 1.5.0: chat + hallucination guard
- `POST /chat {question, plan, buildings, th, history, schedule_text?, use_llm}` → `{answer, source: "llm"|"rules", checked, removed}`. The AI answers only from the verified plan's facts. `wr/grounding.py` checks every troop, spell, hero, defense, building ID, count and time it mentions. A draft that names anything not in the facts is regenerated once, then replaced by a rule-based answer (`removed` lists what was caught).
- "attack from the left" (any side) → `{action: {entry_side}, plan, verdict}`: the plan for that side, re-checked by the Critic.
- The Chief's AI-written overview is fact-checked the same way. A failing draft is replaced and logged in the debate as "Fact check: ...".

## New in 2.0.0
- `POST /raid/adapt {plan, buildings, timeline, now, event, target?, destroyed?, th}`: **live raid calls**. `event` is `defense_down` (target = building id), `hero_down` (target = hero), `push_stalled` or `cc_out`. Returns `{timeline, plan, changes, say, verdict, destroyed}`. Remaining calls are re-planned from `now`, and every change is re-checked by the Critic.
- `POST /guardrails/test {buildings, th, player}`: guardrail self-test. Sends the Critic a plan with 6 deliberate rule breaks. Returns `{defects:[{defect, caught}], caught, total, critic_errors, autofixes, still_rejected_after_fixes, replacement_ok, replacement}`.
- `POST /schedule` now also returns `comparison`: `{naive, war_room, saved_hero_hours, avoided_unaffordable, finish_delta_h}`, i.e. the same upgrades scheduled the normal way vs the War Room, measured identically.
- `POST /warm {kind: planner|vision}` loads a model in the background. `/map/autocalibrate` accepts `mode=fast|precise` and caches repeat scans; `/plan` and `/plan/stream` cache identical requests (`cached: true`).
- `GET /gamedata` now also returns `max_count`, `ai_scans` and `id_prefix`.
