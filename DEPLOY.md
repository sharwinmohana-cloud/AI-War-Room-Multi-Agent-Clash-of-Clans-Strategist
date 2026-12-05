# Deploying the AI War Room

## What runs where
| | Local laptop (full) | Cloud (demo mode) |
|---|---|---|
| Game UI, Scout, Critic, rule-based planner | ✅ | ✅ |
| Live raid calls, guardrail self-test, Village planner, memory, advisor | ✅ | ✅ |
| Auto-Scout from video or screenshot (vision AI) | ✅ | ❌ clear message, then use the demo base or tag by hand |
| LLM Tactician debate and AI-written briefings | ✅ | ❌ falls back to the verified rule-based planner |

Free cloud servers have no GPU, so the cloud image sets `WR_LLM=off`, and the app never tries to reach Ollama there.

## Render (recommended, free)
1. Push this repo to GitHub.
2. On render.com: **New → Blueprint →** pick the repo → **Apply**. `render.yaml` builds the `Dockerfile`.
3. Wait for the build (about 3-5 min), then open the `https://….onrender.com` URL. The top bar should show **Cloud demo**.

Free Render services sleep after about 15 minutes idle; the first visit after that takes about 1 minute to wake.

## Any other Docker host (Railway, Fly.io, Google Cloud Run, Azure, a VPS)
```bash
docker build -t ai-war-room .
docker run -p 8000:8000 ai-war-room      # open http://localhost:8000
```
The container listens on `$PORT` (default 8000) and has a `/health` check.

## Environment variables
| Variable | Cloud default | Meaning |
|---|---|---|
| `WR_LLM` | `off` | `off` = no Ollama calls. Set `on` together with `OLLAMA_HOST` to use a GPU server running Ollama |
| `OLLAMA_HOST` | (unset) | Ollama URL, e.g. `http://my-gpu-box:11434` |
| `WR_DB` | `/tmp/warroom.db` | SQLite memory file (reset when the free container restarts) |
| `WR_MAX_VIDEO_MB` | `60` | Largest scouting video accepted |
| `WR_MAX_FRAMES`, `WR_MAX_FRAME_W` | `48`, `960` | Video frames kept in memory (keeps a 512 MB server safe) |

## Do not
- Commit a Clash of Clans API token or put it in the cloud settings. Tokens are locked to one IP address and would not work from a cloud server anyway; the cloud demo uses the sample player.
- Commit `data/warroom.db`, videos or `.env` files. `.gitignore` already excludes them.
