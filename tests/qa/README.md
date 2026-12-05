# Release QA (run before a demo)
| Script | What it proves |
|---|---|
| `pytest -q tests` | unit + API tests |
| `python tests/qa/qa_api.py` | 90+ abuse checks on every endpoint (bad input, bad files, Ollama offline, 12 concurrent plans) |
| `python tests/qa/qa_fuzz.py` | 48 odd base shapes x 11 endpoints, no crashes |
| `python tests/qa/qa_plans.py` | ~1,050 plans (TH9-17 x base shapes x house rules x army modes x hero states) all obey the game rules |
| `python tests/qa/qa_geometry.py` | map maths accuracy over 540 screen/zoom/cut-off/box combinations |
| `python tests/qa/mockserve.py` + `python tests/qa/qa_ui.py` | full browser run with a simulated vision model |
