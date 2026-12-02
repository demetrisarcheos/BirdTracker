"""Copies trained bird weights to models/BirdDetector.pt, ready for the public repo.

- Names the single class "bird" (single-class training saves it as "item", and the app matches
  the label "bird").
- Drops everything but the weights and a few settings: Ultralytics stores the laptop's folder
  paths, the git remote and the optimizer state in the checkpoint.
Then scores it on the test clips and writes models/bird_report.json.
Usage: .venv/Scripts/python.exe training/birds/publish_model.py [local/runs/birds/weights/last.pt]
"""

import json
import re
import subprocess
import sys
import zipfile

import torch

src = sys.argv[1] if len(sys.argv) > 1 else "local/runs/birds/weights/last.pt"
dst = "models/BirdDetector.pt"

ck = torch.load(src, map_location="cpu", weights_only=False)
m = ck["model"]
m.names = {0: "bird"}
m.args = {k: v for k, v in dict(m.args).items()
          if k in ("task", "imgsz", "single_cls", "epochs", "batch", "optimizer", "end2end")}
if hasattr(m, "pt_path"):
    del m.pt_path
torch.save({"date": ck["date"][:10], "version": ck["version"], "license": ck["license"], "docs": ck["docs"],
            "epoch": -1, "best_fitness": None, "model": m, "ema": None, "updates": None,
            "optimizer": None, "train_args": dict(m.args), "train_metrics": ck["train_metrics"]}, dst)

private = re.compile(rb"Users|Desktop|github|local/", re.I)
leaks = [n for n in zipfile.ZipFile(dst).namelist() if private.search(zipfile.ZipFile(dst).read(n))]
if leaks:
    sys.exit(f"Private paths still inside {dst}: {leaks}")

report = {"model": "YOLO26n fine-tuned, 1 class (bird)", "test_set": "9 hand-checked ShotKam clips",
          "app_confidence": 0.50, "by_confidence": {}}
for conf in ("0.30", "0.50"):
    out = subprocess.run([sys.executable, "training/birds/eval_test.py", dst, "0", "640", conf],
                         capture_output=True, text=True, check=True).stdout
    r = json.loads(out[out.index("{"):])
    report["frames"], report["birds"] = r["frames"], r["birds"]
    report["by_confidence"][conf] = r["iou50"]
with open("models/bird_report.json", "w") as f:
    json.dump(report, f, indent=1)
print(json.dumps(report, indent=1))
