"""Turns the by-eye box check (local/birds/check/decisions.txt) into labels.

decisions.txt lines, applied in order (later lines win):
  a 1 2 3        crops that are birds
  u 4 5          crops that cannot be told apart (painted over in training frames)
  r 6 7          crops that are not birds
  A 10-20        a whole range of crops are birds
Crops not listed are not birds.

Training clips -> local/birds/dataset/{images,labels}/train (YOLO), unsure regions painted over.
Test clips     -> local/birds/batches/test (frames + draft_boxes.json with bird and unsure boxes)
                  for the hand review in makesense.ai.
Usage: .venv/Scripts/python.exe training/birds/apply_decisions.py
"""

import json
import shutil
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path("local/birds")
cands = json.loads((ROOT / "check" / "candidates.json").read_text())
verdict = {}
for line in (ROOT / "check" / "decisions.txt").read_text().splitlines():
    parts = line.split()
    if not parts or parts[0].startswith("#"):
        continue
    kind, items = parts[0], parts[1:]
    if kind == "A":
        for rng in items:
            lo, hi = map(int, rng.split("-"))
            for i in range(lo, hi + 1):
                verdict[i] = "a"
    else:
        for i in items:
            verdict[int(i)] = kind

per_frame = defaultdict(lambda: {"a": [], "u": []})
for i, c in enumerate(cands):
    v = verdict.get(i, "r")
    if v in ("a", "u"):
        per_frame[c["frame"]][v].append(c["box"])

clips = json.loads((ROOT / "clips.json").read_text())
test_ids = {v["id"] for v in clips.values() if v["split"] == "test"}

train_img, train_lbl = ROOT / "dataset/images/train", ROOT / "dataset/labels/train"
test_dir = ROOT / "batches/test"
for d in (train_img, train_lbl, test_dir):
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)

stats = defaultdict(int)
coco = {"images": [], "annotations": [], "categories": [{"id": 1, "name": "bird"}]}
for img_path in sorted((ROOT / "images").glob("*.jpg")):
    stem = img_path.stem
    boxes = per_frame[stem]
    img = cv2.imread(str(img_path))
    h, w = img.shape[:2]
    if stem.split("_")[0] in test_ids:
        shutil.copy(img_path, test_dir / img_path.name)
        iid = len(coco["images"]) + 1
        coco["images"].append({"id": iid, "file_name": img_path.name, "width": w, "height": h})
        for cx, cy, bw, bh in boxes["a"] + boxes["u"]:
            box = [(cx - bw / 2) * w, (cy - bh / 2) * h, bw * w, bh * h]
            coco["annotations"].append({"id": len(coco["annotations"]) + 1, "image_id": iid,
                                        "category_id": 1, "bbox": [round(v, 1) for v in box],
                                        "area": round(box[2] * box[3], 1), "iscrowd": 0,
                                        "segmentation": []})
        stats["test_frames"] += 1
        continue
    if boxes["u"]:
        mask = np.zeros((h, w), np.uint8)
        for cx, cy, bw, bh in boxes["u"]:
            x1, y1 = int((cx - bw / 2) * w) - 3, int((cy - bh / 2) * h) - 3
            x2, y2 = int((cx + bw / 2) * w) + 3, int((cy + bh / 2) * h) + 3
            mask[max(0, y1):y2, max(0, x1):x2] = 255
        img = cv2.inpaint(img, mask, 5, cv2.INPAINT_TELEA)
        stats["unsure_painted"] += len(boxes["u"])
    cv2.imwrite(str(train_img / img_path.name), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    (train_lbl / f"{stem}.txt").write_text(
        "".join(f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}\n" for cx, cy, bw, bh in boxes["a"]))
    stats["train_frames"] += 1
    stats["train_birds"] += len(boxes["a"])
    stats["train_empty"] += not boxes["a"]

(test_dir / "draft_boxes.json").write_text(json.dumps(coco))
(test_dir / "labels.txt").write_text("bird\n")
stats["test_draft_boxes"] = len(coco["annotations"])
stats["rejected"] = sum(1 for i in range(len(cands)) if verdict.get(i, "r") == "r")
print(dict(stats))
