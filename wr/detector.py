"""Optional YOLO building detector (Scout's eyes). Train with scripts/train_detector.py on a
Roboflow Clash of Clans dataset; weights go to models/detector.pt. Detected classes are mapped
to our defense types with data/class_map.json. Humans can correct every detection in the UI."""
import json

from .gamedata import DEF, ROOT, norm

WEIGHTS = ROOT / "models" / "detector.pt"
CLASS_MAP = ROOT / "data" / "class_map.json"


def available():
    return WEIGHTS.exists()


def detect(img_bgr, grid, conf=0.35):
    from ultralytics import YOLO
    model = YOLO(str(WEIGHTS))
    cmap = json.loads(CLASS_MAP.read_text()) if CLASS_MAP.exists() else {}
    res = model.predict(img_bgr, conf=conf, verbose=False)[0]
    out, counts = [], {}
    for box, cls, c in zip(res.boxes.xyxy.tolist(), res.boxes.cls.tolist(), res.boxes.conf.tolist()):
        raw = model.names[int(cls)]
        t = cmap.get(raw, norm(raw))
        if t not in DEF:
            continue
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        u, v = grid.to_tile(x, y)
        counts[t] = counts.get(t, 0) + 1
        out.append({"id": f"{t[:3].upper()}{counts[t]}", "type": t, "u": round(u, 1), "v": round(v, 1),
                    "conf": round(c, 2), "source": "detector"})
    return out
