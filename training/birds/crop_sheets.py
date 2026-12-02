"""Builds numbered contact sheets of every candidate bird box, so each one can be judged by eye.

Candidates = the large model's drafts (local/birds/drafts) plus any small-model box
(local/birds/prelabels) it did not overlap, so a bird found by either model is considered.
Writes local/birds/check/sheet_NN.jpg (48 crops each, lowest confidence first) and
local/birds/check/candidates.json (crop number -> frame, box, confidence, source).
Usage: .venv/Scripts/python.exe training/birds/crop_sheets.py
"""

import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path("local/birds")
OUT = ROOT / "check"
TILE, COLS, ROWS = 150, 8, 6


def read(path, has_conf):
    boxes = []
    for line in path.read_text().splitlines() if path.exists() else []:
        v = list(map(float, line.split()))
        if v:
            boxes.append((v[1:5], v[5] if has_conf and len(v) > 5 else None))
    return boxes


def iou(a, b):
    ax1, ay1, ax2, ay2 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx1, by1, bx2, by2 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw, ih = max(0, min(ax2, bx2) - max(ax1, bx1)), max(0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-9)


cands = []
for img in sorted((ROOT / "images").glob("*.jpg")):
    big = read(ROOT / "drafts" / f"{img.stem}.txt", True)
    small = read(ROOT / "prelabels" / f"{img.stem}.txt", False)
    for box, conf in big:
        cands.append({"frame": img.stem, "box": box, "conf": conf, "src": "x"})
    for box, _ in small:
        if all(iou(box, b) < 0.3 for b, _ in big):
            cands.append({"frame": img.stem, "box": box, "conf": 0.0, "src": "n"})
cands.sort(key=lambda c: c["conf"])

OUT.mkdir(exist_ok=True)
per = COLS * ROWS
cache = {}
for s in range(0, len(cands), per):
    sheet = np.zeros((ROWS * TILE, COLS * TILE, 3), np.uint8)
    for k, c in enumerate(cands[s:s + per]):
        img = cache.get(c["frame"])
        if img is None:
            cache.clear()
            img = cache[c["frame"]] = cv2.imread(str(ROOT / "images" / f"{c['frame']}.jpg"))
        h, w = img.shape[:2]
        cx, cy, bw, bh = c["box"]
        side = max(bw * w, bh * h) * 2.2 + 24          # show some surroundings
        x1, y1 = int(cx * w - side / 2), int(cy * h - side / 2)
        x2, y2 = int(x1 + side), int(y1 + side)
        pad = cv2.copyMakeBorder(img, int(side), int(side), int(side), int(side), cv2.BORDER_CONSTANT)
        crop = pad[y1 + int(side):y2 + int(side), x1 + int(side):x2 + int(side)]
        crop = cv2.resize(crop, (TILE, TILE), interpolation=cv2.INTER_NEAREST if side < TILE else cv2.INTER_AREA)
        f = TILE / side                                   # draw the box itself
        bx1, by1 = int((cx * w - bw * w / 2 - x1) * f), int((cy * h - bh * h / 2 - y1) * f)
        bx2, by2 = int((cx * w + bw * w / 2 - x1) * f), int((cy * h + bh * h / 2 - y1) * f)
        cv2.rectangle(crop, (bx1, by1), (bx2, by2), (0, 255, 255), 1)
        cv2.putText(crop, str(s + k), (3, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
        cv2.putText(crop, str(s + k), (3, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        r, col = divmod(k, COLS)
        sheet[r * TILE:(r + 1) * TILE, col * TILE:(col + 1) * TILE] = crop
    cv2.imwrite(str(OUT / f"sheet_{s // per:02d}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 90])
(OUT / "candidates.json").write_text(json.dumps(cands))
print(f"{len(cands)} candidates on {(len(cands) + per - 1) // per} sheets "
      f"({sum(c['src'] == 'n' for c in cands)} only from the small model)")
