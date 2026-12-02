"""Scores a bird detector on the hand-checked ShotKam test clips, the way the app runs it.

Test frames: local/birds/batches/test/*.jpg; labels: local/birds/labels/*.txt (a frame with no
label file has no bird). Also copies them to local/birds/dataset/{images,labels}/test.

A detection counts as found when it overlaps a labelled bird by IoU >= 0.5 (or >= 0.3 for the
"loose" figure, which forgives box-size differences on tiny birds).
Usage: .venv/Scripts/python.exe training/birds/eval_test.py <weights.pt> <bird class> [imgsz] [conf]
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from ultralytics import YOLO

ROOT = Path("local/birds")
weights, cls = sys.argv[1], int(sys.argv[2])
imgsz = int(sys.argv[3]) if len(sys.argv) > 3 else 640
conf = float(sys.argv[4]) if len(sys.argv) > 4 else 0.30

ti, tl = ROOT / "dataset/images/test", ROOT / "dataset/labels/test"
ti.mkdir(parents=True, exist_ok=True)
tl.mkdir(parents=True, exist_ok=True)
frames = sorted((ROOT / "batches/test").glob("*.jpg"))
gt = {}
for f in frames:
    src = ROOT / "labels" / f"{f.stem}.txt"
    text = src.read_text() if src.exists() else ""
    if not (ti / f.name).exists():
        shutil.copy(f, ti / f.name)
    (tl / f"{f.stem}.txt").write_text(text)
    gt[f.stem] = np.array([list(map(float, l.split()[1:])) for l in text.splitlines() if l.strip()]).reshape(-1, 4)


def xyxy(b):
    return np.stack([b[:, 0] - b[:, 2] / 2, b[:, 1] - b[:, 3] / 2, b[:, 0] + b[:, 2] / 2, b[:, 1] + b[:, 3] / 2], 1)


def iou(a, b):
    a, b = xyxy(a), xyxy(b)
    x1 = np.maximum(a[:, None, 0], b[None, :, 0]); y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2]); y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area = lambda r: (r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])
    return inter / (area(a)[:, None] + area(b)[None, :] - inter + 1e-12)


model = YOLO(weights)
preds = {}
for f in frames:
    r = model.predict(str(f), imgsz=imgsz, conf=0.01, classes=[cls], device="cpu", verbose=False)[0]
    preds[f.stem] = (r.boxes.xywhn.cpu().numpy(), r.boxes.conf.cpu().numpy())


def score(thr_iou):
    n_gt = sum(len(g) for g in gt.values())
    allp = []                     # (conf, is_true_positive) over all frames, for AP
    tp = fp = 0
    for s, (boxes, confs) in preds.items():
        g = gt[s]
        used = np.zeros(len(g), bool)
        for k in np.argsort(-confs):
            hit = False
            if len(g):
                ious = iou(boxes[k:k + 1], g)[0]
                ious[used] = 0
                j = int(ious.argmax())
                if ious[j] >= thr_iou:
                    used[j] = hit = True
            allp.append((confs[k], hit))
            if confs[k] >= conf:
                tp += hit
                fp += not hit
    allp.sort(key=lambda t: -t[0])
    hits = np.cumsum([h for _, h in allp]); prec = hits / np.arange(1, len(allp) + 1)
    rec = hits / max(n_gt, 1)
    ap = sum(np.max(prec[rec >= r]) if (rec >= r).any() else 0 for r in np.linspace(0, 1, 101)) / 101
    return {"recall": round(tp / max(n_gt, 1), 3), "precision": round(tp / max(tp + fp, 1), 3),
            "false_boxes": int(fp), "AP": round(float(ap), 3)}


result = {"weights": weights, "imgsz": imgsz, "conf": conf, "frames": len(frames),
          "birds": int(sum(len(g) for g in gt.values())),
          "iou50": score(0.5), "iou30_loose": score(0.3)}
print(json.dumps(result, indent=1))
