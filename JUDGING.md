# How AI War Room meets the judging metrics

For each metric: the feature, where it lives in the code, how it is tested, and what we measured. Every number here
comes from the test and QA scripts in this repo (`pytest -q tests`, `tests/qa/*.py`), which anyone can re-run.

---

## 1. Battle & Scouting Intelligence (30%)
*"Accurately reads enemy layouts and delivers smart, viable attack plans or live raid calls."*

### Reading the layout
| Feature | Code | Evidence |
|---|---|---|
| Best scouting frame picked from a video automatically (steady, sharp, zoomed out; 5 frames blended to remove compression noise) | `wr/framepick.py` `read_video`, `best` | `tests/test_core.py::test_framepick_prefers_steady_zoomed_out_view`; ~1 s for a 30 s video |
| Live capture from an emulator or phone-mirror window | `web/app.js` (`getDisplayMedia`) | Browser QA: 2560×1440 frame grabbed |
| Vision scan in 4 stages: **find** (whole frame, letterboxed so it's never squashed) → **zoom** (4 overlapping close-up tiles) → **verify** (each candidate cropped and re-identified by a "Vision Critic") → **rules** (fake straight-line patterns removed, counts capped at what the game allows) | `wr/vision_tagger.py` `detect`, `_merge`, `_verify`, `_drop_columns`, `sanity` | `test_vision_pipeline_find_zoom_verify`, `test_vision_row_hallucinations_are_dropped`, `test_verified_row_survives_and_outer_caps_ignore_centre`, `test_secondary_defenses_scanned_and_capped` |
| 14 defense types scanned (incl. Cannons, Archer Towers, Mortars, Bomb Towers, Air Sweepers); types the game hides (Hidden Tesla) flagged for hand-tagging | `vision_tagger.TARGETS`, `MAX_COUNT` | UI shows ✋ on types the AI can't see |
| Map auto-calibration from the village outline, with a physical sanity check (a base is 44 tiles; impossible spans are rescaled) | `wr/autocal.py` `calibrate`, `from_village` | `tests/qa/qa_geometry.py`: **540 combinations** of screen size, zoom, cut-off view, box tightness, missing Town Hall or village box → **96% of tags within 3 tiles**, ~1.6 tiles with a village box |
| Confidence on every AI tag (green = verified, orange = unsure) + human confirmation | `web/map.js`, `web/app.js` | Screenshot `docs/screens/` |

### Smart, viable plans
| Feature | Code | Evidence |
|---|---|---|
| Scout: defense coverage grids (ground/air), all 8 entry sides ranked, trap-pocket heuristic, Clan Castle lure check | `wr/scout.py` `analyse` | unit tests |
| Tactician (local LLM) proposes troop **shares**; code turns them into exact counts that fill the camps | `wr/tactician.py` `propose`, `materialize` | the LLM never does arithmetic |
| Only legal drop spots: troops land on the border strip outside the build area, never in a building's red zone | `wr/scout.py` `DEPLOY`, `is_legal_drop`; Critic rule | `test_baseline_drops_are_legal_and_autofix_snaps_illegal_ones` |
| Plans with the player's real trained army, unlocked troops, heroes and house rules | `tactician.fixed_army`, `rules_of` | `tests/qa/qa_plans.py`: **1,050 plans** (Town Hall 9-17 × 5 base shapes × 5 rule sets × 3 army modes × 2 hero states, plus Tournament) → **every plan obeys every game rule** (capacity, spells, legal drops, bans, unavailable heroes, spells actually brought) |
| Strategy Tournament: 3 armies drafted, Critic-verified and scored with a visible breakdown; memory of real results adjusts the score | `wr/tournament.py` `run` | `test_tournament_ranks_three_verified_plans` |

### Live raid calls
| Feature | Code | Evidence |
|---|---|---|
| Raid Mode: timed voice callouts (spells timed from troop travel distance), animated replay | `wr/raid.py` `callouts`, `web/map.js` | browser QA |
| **Live reactions**: tap "defense down / hero down / push stalled / Castle troops out" and the remaining calls are re-planned from that second, e.g. a Freeze aimed at a dead Inferno moves to the next threat, Rage is pulled forward when a hero dies. **Every live change is re-checked by the Critic** | `wr/live.py` `adapt`; `POST /raid/adapt` | `test_live_raid_adaptation` |

---

## 2. Upgrade & Economy Planning (25%)
*"Optimizes builders, lab, heroes, and loot while respecting real game constraints and war schedules."*

| Feature | Code | Evidence |
|---|---|---|
| Builders + laboratory scheduled by priority; idle builders flagged | `wr/economy.py` `schedule` | unit tests |
| **Heroes never upgrade during war** (heroes detected by name, lab upgrades can never count as heroes) | `economy.earliest_start`, `normalise` | `verify()` re-checks every schedule |
| **Loot-aware**: an upgrade starts only when affordable given current loot + income; storage-full alerts | `economy.schedule` (`afford_at`), alerts | `verify()` replays the loot ledger: balance never negative |
| Real war schedule (current war + Clan War League rounds) from the official API | `wr/coc_api.py` `war_windows` | |
| **Proof of optimisation**: the same upgrades scheduled the normal way (first free builder, ignore war and loot) vs the War Room | `economy.compare`, `metrics` | `test_schedule_comparison_proves_optimisation`. Default example: normal schedule loses **291 hero-hours to war** and starts **3 upgrades you can't afford**; War Room: **0 and 0** (trade-off shown honestly: finishes later) |

---

## 3. Agent Teamwork & Guardrails (25%)
*"Agents genuinely verify and critique each other, remember past runs, and obey user rules/cost limits."*

| Feature | Code | Evidence |
|---|---|---|
| Critic loop: the Tactician proposes, the Critic rejects with specific errors, auto-fixes what is safe (illegal drops, hero order, spell targets), the Tactician revises; verified fallback if it still fails | `wr/warroom.py` `run_attack`, `wr/critic.py` `review`, `autofix_structure`, `autofix_spells` | debate streamed live (`POST /plan/stream`) |
| **Guardrail self-test**: a plan with 6 deliberate rule breaks (over capacity, locked troop, banned troop, red-zone drop, upgrading hero, spell never brought) is sent to the Critic | `wr/live.py` `guardrail_test`; `POST /guardrails/test`; UI button | `test_guardrail_selftest_catches_everything`: **6/6 caught**, broken plan stays rejected, verified replacement used |
| **Memory** (SQLite): every plan and real raid result stored; lessons go into the Tactician's prompt and change Tournament scores | `wr/memory.py` | `test_memory_learns_from_real_results` (a saved loss lowers that strategy's score) |
| **User rules**: banned troops/spells, heroes kept home, enforced by the Critic | `tactician.rules_of`, Critic rule 1b | `test_user_rules_obeyed_and_enforced` |
| **Cost limits**: max AI rounds + AI time budget; usage shown per plan | `warroom.run_attack` (`over_budget`) | `test_ai_budget_limits_rounds` |
| **Hallucination guard**: every AI-written sentence (Chief's briefing, advisor answers) is fact-checked; any troop, spell, building ID, time or **number** not in the game data or plan blocks the answer | `wr/grounding.py` `check` | `test_chat_blocks_hallucinated_answers`, `test_chief_overview_fact_checked`, `test_ask_general_and_number_guard` |
| Tag sanity: impossible counts (e.g. 3 Town Halls) flagged by the Critic; one-per-base buildings move instead of duplicating | `critic.review` rule 1c; `web/app.js` | `test_critic_flags_impossible_tag_counts` |

---

## 4. War Room Dashboard & Polish (20%)
*"Clear live view of agent reasoning, annotated base maps, upgrade timelines, and human override controls."*

| Feature | Where |
|---|---|
| Live agent reasoning: council bar (each agent thinking → speaking → done) + streamed debate | `web/app.js` `councilSpeak`, `addDebate` |
| Annotated base map: drop flag, troop path, spell rings, step numbers, ground/air danger heatmaps, tag confidence rings | `web/map.js` |
| Upgrade timeline: Gantt chart with war bands, loot plan, before/after comparison | `web/app.js` `renderSchedule` |
| Human override: change the attack side (Critic re-checks), fix any tag, Map fit, "attack from the left" by chat, house rules, trained army | `web/app.js` `override`, `POST /review` |
| Advisor ("Leo") on every screen, personalised to the player's Town Hall, troops, plan, upgrades and past raids, fact-checked | `POST /ask`, `wr/chat.py` |
| Original mascot characters, game-style UI, works on phones (360-430 px tested) | `web/mascots.js`, `web/game.css` |

---

## Quality evidence (re-runnable)
| Suite | Result |
|---|---|
| `pytest -q tests` | 63 passed |
| `tests/qa/qa_api.py` | 90+ abuse checks (invalid input, bad files, Ollama offline, 12 concurrent plans): all pass |
| `tests/qa/qa_fuzz.py` | 48 odd base shapes × 11 endpoints: no crashes |
| `tests/qa/qa_plans.py` | 1,050 plans: every one obeys the game rules |
| `tests/qa/qa_geometry.py` | 540 calibration combinations: 96% of tags within 3 tiles |
| `tests/qa/qa_ui.py` | full browser run (every screen, double clicks, Escape, phones): no console errors, no failed requests |

## Honest limitations
- The vision model is an 8B model running on a laptop. On low-resolution video it can still miss or mislabel small defenses. That is why every tag shows its confidence and the player confirms before planning.
- Live raid calls react to events the player taps; the app does not yet read the live battle video by itself.
- Upgrade costs and times come from the player (Supercell's API does not expose builder or laboratory state).
- Game numbers in `data/game_data.json` were checked against the current game; a few (Town Hall 9 spell space, some spell radii) are marked to verify.
