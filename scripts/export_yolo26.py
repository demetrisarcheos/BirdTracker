"""
Export the bird detector to Core ML for the BirdTracker iOS app.

Run on macOS or Linux/WSL (coremltools does not support native Windows); the iOS build workflow
runs it on every build that changes the model:

    pip install -U ultralytics coremltools "numpy<2.0"   # newer NumPy breaks coremltools
    python scripts/export_yolo26.py                       # models/BirdDetector.pt

The weights are our one-class YOLO26n fine-tune (class 0 = bird, trained by
training/birds/train_birds.py). The .mlpackage is named after the .pt file and copied to
BirdTracker/Models/, where the app loads it as AppSettings.modelName ("BirdDetector").
"""
import shutil
import sys
from pathlib import Path

from ultralytics import YOLO

root = Path(__file__).resolve().parents[1]
weights = sys.argv[1] if len(sys.argv) > 1 else str(root / "models" / "BirdDetector.pt")

model = YOLO(weights)

try:
    # Adds a Vision-friendly NMS pipeline where supported. YOLO26 is NMS-free
    # (end-to-end) so Ultralytics may ignore or reject this flag.
    exported = model.export(format="coreml", imgsz=640, half=True, nms=True)
except Exception as exc:  # noqa: BLE001
    print(f"nms=True export failed ({exc}); exporting the end-to-end model instead.")
    exported = model.export(format="coreml", imgsz=640, half=True)

src = Path(exported)
dest_dir = root / "BirdTracker" / "Models"
dest_dir.mkdir(parents=True, exist_ok=True)
dest = dest_dir / src.name
if dest.exists():
    shutil.rmtree(dest)
shutil.copytree(src, dest)
print(f"Copied {src} -> {dest}")
