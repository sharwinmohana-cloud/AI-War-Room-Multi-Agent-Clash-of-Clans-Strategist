"""See exactly what Auto-Scout sees.  Usage (from the project folder, venv active, Ollama running):
    python scripts/debug_scout.py "path\\to\\video.mp4"        (or a screenshot .png/.jpg)
Saves debug_scout.png (yellow = village box, green = verified detections, orange = unverified, cyan = map diamond)."""
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wr import autocal, framepick, vision_tagger  # noqa: E402

src = sys.argv[1]
model = sys.argv[2] if len(sys.argv) > 2 else "qwen3-vl:8b-instruct"
if src.lower().endswith((".mp4", ".mov", ".avi", ".mkv")):
    img, pick = framepick.best(framepick.read_video(src))
    print(f"best frame: {pick['t']:.1f}s, {pick['blended']} frames blended, zoomed_out={pick['zoomed_out']}")
else:
    img = cv2.imread(src)
print(f"image {img.shape[1]}x{img.shape[0]}, model {model} ... (find + 4 zoomed tiles + verify: 1-3 min)")
t0 = time.time()
dets, info = vision_tagger.detect(img, model, timeout=180)
grid, cinfo = autocal.calibrate(img, dets, info.get("village"))
print(f"done in {time.time() - t0:.0f}s")
print("vision:", json.dumps({k: v for k, v in info.items() if k not in ("preview", "tiles")}))
for t in info.get("tiles", []):
    print("  tile", [int(x) for x in t["tile"]], "found", t.get("found"), t.get("error", ""), "|", (t.get("preview") or "")[:90].replace("\n", " "))
print("verifier:", info.get("verify"))
print("calibration:", json.dumps(cinfo))
print("first model output:", info.get("preview", "")[:300].replace("\n", " "))

pad = int(img.shape[0] * 0.35)
out = cv2.copyMakeBorder(img, pad, pad, 0, 0, cv2.BORDER_CONSTANT, value=(30, 30, 30))
if info.get("village"):
    x0, y0, x1, y1 = map(int, info["village"])
    cv2.rectangle(out, (x0, y0 + pad), (x1, y1 + pad), (0, 230, 255), 3)
for d in dets:
    x, y, w, h = d["cx"], d["cy"] + pad, d["w"], d["h"]
    col = (0, 200, 0) if d.get("verified") else (0, 140, 255)
    cv2.rectangle(out, (int(x - w / 2), int(y - h / 2)), (int(x + w / 2), int(y + h / 2)), col, 2)
    cv2.putText(out, f"{d['type'][:6]} x{d.get('votes', 1)}", (int(x - w / 2), int(y - h / 2) - 3),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, col, 1)
if grid is not None:
    pts = np.array([(int(px), int(py) + pad) for px, py in (grid.to_px(0, 0), grid.to_px(44, 0), grid.to_px(44, 44), grid.to_px(0, 44))])
    cv2.polylines(out, [pts], True, (255, 255, 0), 3)
cv2.imwrite("debug_scout.png", out)
print("saved debug_scout.png  -> send this image and the lines above")
