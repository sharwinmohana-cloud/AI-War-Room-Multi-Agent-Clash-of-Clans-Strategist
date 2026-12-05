"""Auto frame picker for scouting videos: finds the steadiest, sharpest, fully zoomed-out view of the base and
blends a few neighbouring frames into one clean image (removes compression noise and moving animations).
Pure OpenCV: about 1-3 s for a 30 s phone video, no AI needed."""
import os

import cv2
import numpy as np

# Memory guard: keep at most this many sampled frames (a free cloud server has ~512 MB of RAM).
MAX_FRAMES = int(os.environ.get("WR_MAX_FRAMES", "240"))
MAX_W = int(os.environ.get("WR_MAX_FRAME_W", "1280"))


def _features(frame, prev_gray):
    h, w = frame.shape[:2]
    c = frame[int(h * .08):int(h * .78), int(w * .05):int(w * .95)]  # ignore the top/bottom HUD
    s = cv2.resize(c, (400, max(1, int(400 * c.shape[0] / c.shape[1]))))
    hsv = cv2.cvtColor(s, cv2.COLOR_BGR2HSV)
    green = float(((hsv[..., 0] > 35) & (hsv[..., 0] < 85) & (hsv[..., 1] > 70)).mean())
    gray = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY)
    sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    motion = 99.0 if prev_gray is None else float(np.abs(gray.astype(np.int16) - prev_gray).mean())
    return green, sharp, motion, gray.astype(np.int16)


def read_video(path, per_sec=4, max_w=None, max_frames=None):
    """Decode only the frames we need (grab() skips decoding the rest). Returns [(t, frame)].
    Long videos are sampled more sparsely so memory stays bounded (at most max_frames frames)."""
    max_w = max_w or MAX_W
    max_frames = max(8, max_frames or MAX_FRAMES)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, int(round(fps / per_sec)))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total > 0 and total / step > max_frames:
        step = int(np.ceil(total / max_frames))
    out, k = [], 0
    while cap.grab():
        if k % step == 0:
            ok, f = cap.retrieve()
            if ok:
                if f.shape[1] > max_w:
                    f = cv2.resize(f, (max_w, int(max_w * f.shape[0] / f.shape[1])), interpolation=cv2.INTER_AREA)
                out.append((k / fps, f))
                if len(out) >= max_frames:
                    break
        k += 1
    cap.release()
    return out


def score(frames):
    """Score each frame 0..1: zoomed out (enough grass around the base) x sharp x steady."""
    rows, prev = [], None
    for t, f in frames:
        g, sh, m, prev = _features(f, prev)
        rows.append({"t": t, "green": g, "sharp": sh, "motion": m})
    diffs = [r["motion"] for r in rows]  # diff to previous frame (99 for the first)
    for i, r in enumerate(rows):  # steady = small change to BOTH neighbours
        near = [d for d in (diffs[i], diffs[i + 1] if i + 1 < len(rows) else None) if d is not None and d < 99]
        r["motion"] = max(near) if near else 99.0
    top_sharp = max((r["sharp"] for r in rows), default=1) or 1
    for r in rows:
        zoom = min(1.0, r["green"] / 0.15) if r["green"] < 0.45 else 0.5   # too much grass = transition/cloud
        steady = 1.0 if r["motion"] < 8 else max(0.0, 1 - (r["motion"] - 8) / 25)
        r["score"] = round(zoom * steady * (r["sharp"] / top_sharp), 3)
    return rows


def best(frames, blend=5):
    """Returns (clean_image, info). Blends up to `blend` steady neighbours with a per-pixel median."""
    if not frames:
        raise ValueError("no frames could be read from this video")
    rows = score(frames)
    i = max(range(len(rows)), key=lambda j: rows[j]["score"])
    lo, hi = i, i
    while hi - lo + 1 < blend:
        moved = False
        if lo > 0 and rows[lo - 1]["motion"] < 8 and rows[lo]["motion"] < 8:
            lo -= 1; moved = True
        if hi - lo + 1 < blend and hi + 1 < len(rows) and rows[hi + 1]["motion"] < 8:
            hi += 1; moved = True
        if not moved:
            break
    stack = [frames[j][1] for j in range(lo, hi + 1)]
    img = np.median(np.stack(stack), axis=0).astype(np.uint8) if len(stack) >= 3 else frames[i][1]
    return img, {"t": rows[i]["t"], "score": rows[i]["score"], "blended": len(stack), "zoomed_out": rows[i]["green"] >= 0.1,
                 "ranking": sorted(rows, key=lambda r: -r["score"])[:5]}
