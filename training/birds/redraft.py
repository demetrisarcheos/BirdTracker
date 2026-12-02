"""Re-draws the draft bird boxes for the extracted frames with a larger detector.

Writes local/birds/drafts/<frame>.txt as "0 cx cy w h conf" (YOLO, normalised, plus confidence so
low-confidence boxes can be checked first). Frames already done are skipped, so it can resume.
Usage: .venv/Scripts/python.exe training/birds/redraft.py [model]   (default local/yolo26x.pt)
"""

import sys
import time
from pathlib import Path

from ultralytics import YOLO

ROOT = Path("local/birds")
CONF = 0.15
BIRD = 14

model = YOLO(sys.argv[1] if len(sys.argv) > 1 else "local/yolo26x.pt")
out = ROOT / "drafts"
out.mkdir(exist_ok=True)
images = sorted((ROOT / "images").glob("*.jpg"))
start = time.time()
for n, img in enumerate(images, 1):
    dst = out / f"{img.stem}.txt"
    if dst.exists():
        continue
    res = model.predict(str(img), imgsz=1280, conf=CONF, classes=[BIRD], device="cpu", verbose=False)[0]
    lines = [f"0 {cx:.6f} {cy:.6f} {w:.6f} {h:.6f} {c:.3f}"
             for (cx, cy, w, h), c in zip(res.boxes.xywhn.tolist(), res.boxes.conf.tolist())]
    dst.write_text("\n".join(lines) + ("\n" if lines else ""))
    if n % 25 == 0:
        rate = (time.time() - start) / n
        print(f"{n}/{len(images)}  ~{rate * (len(images) - n) / 60:.0f} min left", flush=True)
print("Done")
