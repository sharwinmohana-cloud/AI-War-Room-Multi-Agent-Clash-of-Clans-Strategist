"""Test the vision tagger outside Streamlit.
  python scripts/test_vision.py path\\to\\screenshot.png
  python scripts/test_vision.py path\\to\\video.mp4 18      (frame at 18 s)"""
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wr import autocal, vision_tagger  # noqa: E402

path = sys.argv[1]
if path.lower().endswith((".mp4", ".mov", ".avi", ".mkv")):
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, float(sys.argv[2] if len(sys.argv) > 2 else 18) * 1000)
    ok, img = cap.read()
    assert ok, "could not read that frame"
else:
    img = cv2.imread(path)
print("image", img.shape)

print("1) calling vision model ...", flush=True)
t0 = time.time()
dets, info = vision_tagger.detect(img, "qwen3-vl:8b-instruct", timeout=75)
print(f"   done in {time.time() - t0:.1f}s, {len(dets)} defenses (raw {info['raw']}, skipped {info['skipped']})")
print("   model wrote:", repr(info.get("preview", ""))[:400])
print("   model thought:", repr(info.get("thinking_preview", ""))[:400])
print("   tokens generated:", info.get("eval_count"))
for d in dets:
    print(f"   {d['type']:16} at ({d['cx']:.0f}, {d['cy']:.0f})  w={d['w']:.0f}")

print("2) calibrating ...")
grid, cinfo = autocal.calibrate(img, dets)
print("  ", cinfo)
if grid:
    out = img.copy()
    for d in dets:
        cv2.circle(out, (int(d["cx"]), int(d["cy"])), 8, (0, 0, 255), 2)
        cv2.putText(out, d["type"][:6], (int(d["cx"]) + 8, int(d["cy"])), 0, 0.4, (255, 255, 255), 1)
    pts = [grid.to_px(0, 0), grid.to_px(44, 0), grid.to_px(44, 44), grid.to_px(0, 44)]
    import numpy as np
    cv2.polylines(out, [np.array(pts, np.int32)], True, (0, 255, 255), 2)
    cv2.imwrite("vision_test.png", out)
    print("   saved vision_test.png - open it to check the dots and the yellow diamond")
