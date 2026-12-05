"""Local LLM via Ollama with JSON-schema constrained output. Returns None on failure
so every agent can fall back to its rule-based version (the demo never dies)."""
import json
import os
import threading
import time

import requests

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = "qwen3:14b"
# Cloud demo switch: WR_LLM=off skips every Ollama call (no GPU on free hosts). The rule-based
# planner, Critic, live raid calls, economy and guardrail test all still work without it.
OFF = os.environ.get("WR_LLM", "on").strip().lower() in ("off", "0", "false", "no")
OFF_MSG = "AI models are off in the cloud demo; the verified rule-based planner is used"
LOCK = threading.Lock()          # Ollama handles one heavy request at a time on a laptop GPU


def status():
    """Is Ollama reachable, which models are installed / loaded."""
    if OFF:
        return {"ok": False, "mode": "cloud", "error": OFF_MSG, "busy": False}
    try:
        tags = requests.get(f"{HOST}/api/tags", timeout=3).json().get("models", [])
        ps = requests.get(f"{HOST}/api/ps", timeout=3).json().get("models", [])
        return {"ok": True, "installed": [m["name"] for m in tags], "loaded": [m["name"] for m in ps],
                "busy": LOCK.locked()}
    except Exception as e:  # noqa
        return {"ok": False, "error": str(e)[:120], "busy": LOCK.locked()}


def current_model():
    return os.environ.get("WR_MODEL") or DEFAULT_MODEL


def _free_gpu(keep):
    try:
        for m in requests.get(f"{HOST}/api/ps", timeout=5).json().get("models", []):
            if m["name"] != keep:
                requests.post(f"{HOST}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=30)
    except Exception:  # noqa
        pass


def chat_json(system, user, schema, timeout=120, model=None):
    if OFF:
        return {"_error": OFF_MSG}, 0
    with LOCK:
        return _chat_json(system, user, schema, timeout, model)


def _chat_json(system, user, schema, timeout=120, model=None):
    _free_gpu(model or current_model())
    body = {"model": model or current_model(), "stream": False, "format": schema, "think": False,
            "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 1200},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    t0 = time.time()
    try:
        r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
        if r.status_code == 400 and "think" in r.text:
            body.pop("think")
            r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"]), int((time.time() - t0) * 1000)
    except Exception as e:  # noqa
        return {"_error": str(e)}, int((time.time() - t0) * 1000)


def chat_text(system, user, timeout=120, model=None):
    if OFF:
        return None
    with LOCK:
        return _chat_text(system, user, timeout, model)


def _chat_text(system, user, timeout=120, model=None):
    body = {"model": model or current_model(), "stream": False, "think": False, "options": {"temperature": 0.3, "num_ctx": 8192, "num_predict": 400},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    try:
        r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
        if r.status_code == 400 and "think" in r.text:
            body.pop("think")
            r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()
    except Exception:  # noqa
        return None


def warm(model=None):
    """Load a model into GPU memory in the background (first real call then skips the 30-60 s load).
    Never raises; does nothing if Ollama is down."""
    if OFF:
        return
    model = model or current_model()

    def _go():
        try:
            with LOCK:
                _free_gpu(model)
                requests.post(f"{HOST}/api/generate", json={"model": model, "keep_alive": "20m"}, timeout=240)
        except Exception:  # noqa
            pass
    threading.Thread(target=_go, daemon=True).start()
