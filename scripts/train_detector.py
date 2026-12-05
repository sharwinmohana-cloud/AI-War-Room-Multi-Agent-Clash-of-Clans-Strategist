"""Train the building detector on the RTX 5080.
1. Roboflow Universe -> search "clash of clans" -> pick a building-detection dataset -> Export -> YOLOv8 -> download zip.
2. Unzip to datasets/coc/ (contains data.yaml).
3. python scripts/train_detector.py --data datasets/coc/data.yaml --epochs 60
Weights are copied to models/detector.pt. Then edit data/class_map.json to match the class names printed below."""
import argparse
import shutil
from pathlib import Path

from ultralytics import YOLO

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True)
ap.add_argument("--epochs", type=int, default=60)
ap.add_argument("--model", default="yolov8s.pt")   # download once on good Wi-Fi
ap.add_argument("--imgsz", type=int, default=1024)
a = ap.parse_args()

model = YOLO(a.model)
res = model.train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, batch=8, device=0, patience=15)
best = Path(res.save_dir) / "weights" / "best.pt"
out = Path(__file__).resolve().parent.parent / "models" / "detector.pt"
out.parent.mkdir(exist_ok=True)
shutil.copy(best, out)
print("Class names:", YOLO(str(out)).names)
print("Saved", out)
