"""Fine-tunes yolo26n into a single-class bird detector on ShotKam frames plus COCO bird photos.

Training list: the ShotKam training frames (local/birds/dataset, repeated SHOTKAM_REPEAT times so
they are not swamped) and the COCO bird photos (local/coco_birds). Validation: the hand-checked
test clips (local/birds/dataset/images/test, filled in by eval_test.py).
Nothing here leaves the laptop. Results go to local/runs/birds/.
Usage: .venv/Scripts/python.exe training/birds/train_birds.py [hours]
Then: training/birds/publish_model.py copies the result to models/BirdDetector.pt.
"""

import sys
from pathlib import Path

import torch
from ultralytics import YOLO

SHOTKAM_REPEAT = 3
HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0

root = Path("local").resolve()
shotkam = sorted((root / "birds/dataset/images/train").glob("*.jpg"))
coco = sorted((root / "coco_birds/images").glob("*.jpg"))
lists = root / "birds/dataset"
(lists / "train.txt").write_text("".join(f"{p}\n" for p in shotkam * SHOTKAM_REPEAT + coco))
(lists / "birds.yaml").write_text(
    f"path: {lists.as_posix()}\ntrain: train.txt\nval: images/test\nnames:\n  0: bird\n")
print(f"train images: {len(shotkam)} ShotKam x{SHOTKAM_REPEAT} + {len(coco)} COCO", flush=True)

torch.set_num_threads(4)
model = YOLO("local/yolo26n.pt")
model.train(data=str(lists / "birds.yaml"), imgsz=640, batch=16, time=HOURS, epochs=100,
            device="cpu", workers=2, project=str(root / "runs"), name="birds", exist_ok=True,
            single_cls=True, close_mosaic=2, patience=1000, plots=False, verbose=True)
