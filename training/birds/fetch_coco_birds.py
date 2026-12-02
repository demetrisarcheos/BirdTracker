"""Downloads the COCO 2017 photos that contain birds, with YOLO labels for the birds only.

Mixing these into training keeps the fine-tuned detector from forgetting birds that do not look
like ShotKam footage. Files go to local/coco_birds/ (git-ignored):
  annotations_trainval2017.zip       official annotation file (~250 MB), kept for re-runs
  images/<id>.jpg, labels/<id>.txt   bird photos and their YOLO boxes (class 0 = bird)
Already-downloaded photos are skipped, so it can resume.
Usage: .venv/Scripts/python.exe -I training/birds/fetch_coco_birds.py
"""

import json
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path("local/coco_birds")
ANN_URL = "http://images.cocodataset.org/annotations/annotations_trainval2017.zip"
BIRD = 16                    # COCO category id of "bird"
MIN_SIDE = 4                 # skip boxes smaller than this many pixels

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "images").mkdir(exist_ok=True)
(OUT / "labels").mkdir(exist_ok=True)
zpath = OUT / "annotations_trainval2017.zip"
if not zpath.exists():
    print("Downloading annotations...", flush=True)
    urllib.request.urlretrieve(ANN_URL, zpath)

jobs = []
with zipfile.ZipFile(zpath) as z:
    for split in ("train2017", "val2017"):
        data = json.loads(z.read(f"annotations/instances_{split}.json"))
        images = {i["id"]: i for i in data["images"]}
        boxes = {}
        for a in data["annotations"]:
            if a["category_id"] == BIRD and not a.get("iscrowd"):
                boxes.setdefault(a["image_id"], []).append(a["bbox"])
        for iid, bb in boxes.items():
            im = images[iid]
            w, h = im["width"], im["height"]
            lines = [f"0 {(x + bw / 2) / w:.6f} {(y + bh / 2) / h:.6f} {bw / w:.6f} {bh / h:.6f}\n"
                     for x, y, bw, bh in bb if min(bw, bh) >= MIN_SIDE]
            if lines:
                jobs.append((f"http://images.cocodataset.org/{split}/{im['file_name']}",
                             f"{split[:-4]}_{iid}", "".join(lines)))
print(f"{len(jobs)} bird photos", flush=True)


def fetch(job):
    url, name, label = job
    dst = OUT / "images" / f"{name}.jpg"
    if not dst.exists():
        tmp = dst.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(dst)
    (OUT / "labels" / f"{name}.txt").write_text(label)


done = 0
with ThreadPoolExecutor(8) as pool:
    for _ in pool.map(fetch, jobs):
        done += 1
        if done % 250 == 0:
            print(f"{done}/{len(jobs)}", flush=True)
print("Done")
