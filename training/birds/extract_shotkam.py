"""Turns ShotKam clips into cleaned, pre-labelled bird frames for review in makesense.ai.

Runs locally; the videos and frames never leave the laptop (local/ and the video folder are
git-ignored).

Per clip:
1. Reads every 3rd frame (~10 per second).
2. Removes the ShotKam overlay so the model cannot learn it: the red reticle dot (found per clip
   from the pixels that are pure red in most frames) and the logo/date in the bottom-right corner
   are painted over from the surrounding pixels.
3. Pre-labels birds with YOLO26n (COCO "bird" class) at 1280 px, so small, distant birds are found.
4. Keeps the frames with a bird, thinned so neighbouring near-identical frames are not all kept,
   plus some frames without a detected bird (sky, trees, ground) as "no bird" examples.

Output (local/birds/):
  images/<clip>_<frame>.jpg     cleaned frames
  prelabels/<clip>_<frame>.txt  YOLO boxes ("0 cx cy w h", normalised) for makesense.ai import
  labels.txt                    class list for makesense.ai ("bird")
  clips.json                    clip name -> short id, frame counts, train/test split

Usage: .venv/Scripts/python.exe training/birds/extract_shotkam.py "ShotKam Videos"
"""

import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "ShotKam Videos")
OUT = Path("local/birds")
STEP = 3                 # read every 3rd frame
KEEP_GAP = 4             # of the frames with a bird, keep one in every KEEP_GAP read frames (~3 per second)
NEG_SHARE = 0.15         # extra frames without a detected bird, as a share of the kept bird frames
CONF = 0.10              # low on purpose: a wrong box is quicker to delete than a missed one to draw
TEST_SHARE = 0.15        # whole clips kept aside as a real-world test set
BIRD = 14                # COCO class index of "bird"
LOGO = (0.80, 0.86)      # bottom-right corner (x, y from) that holds the ShotKam logo and date


def red_mask(frame):
    b, g, r = cv2.split(frame.astype(np.int16))
    return ((r > 150) & (r - g > 90) & (r - b > 90)).astype(np.uint8)


def reticle_mask(frames):
    """Pixels that are pure red in at least 60 % of the sampled frames: the overlay dot."""
    acc = np.zeros(frames[0].shape[:2], np.float32)
    for f in frames:
        acc += red_mask(f)
    mask = (acc >= 0.6 * len(frames)).astype(np.uint8)
    if mask.sum() == 0:
        return mask
    return cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=2)


def logo_mask(shape):
    h, w = shape[:2]
    m = np.zeros((h, w), np.uint8)
    m[int(LOGO[1] * h):, int(LOGO[0] * w):] = 1
    return m


def clean(frame, mask):
    return cv2.inpaint(frame, mask * 255, 5, cv2.INPAINT_TELEA) if mask.any() else frame


def main():
    clips = sorted(p for p in SRC.iterdir() if p.suffix.lower() in (".mp4", ".mov"))
    if not clips:
        sys.exit(f"No videos in {SRC}")
    for sub in ("images", "prelabels"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    (OUT / "labels.txt").write_text("bird\n")
    rng = random.Random(11)
    test_ids = set(rng.sample(range(len(clips)), max(1, round(TEST_SHARE * len(clips)))))
    model = YOLO("local/yolo26n.pt" if Path("local/yolo26n.pt").exists() else "yolo26n.pt")
    summary = {}

    for ci, clip in enumerate(clips):
        cid = f"c{ci:02d}"
        cap = cv2.VideoCapture(str(clip))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        frames, idx = [], 0
        while True:
            ok, f = cap.read()
            if not ok:
                break
            if idx % STEP == 0:
                frames.append((idx, f))
            idx += 1
        cap.release()
        if not frames:
            continue

        sample = [f for _, f in frames[:: max(1, len(frames) // 40)]]
        mask = np.maximum(reticle_mask(sample), logo_mask(frames[0][1].shape))

        kept, negatives, last_kept = 0, [], -10**9
        for n, (fi, f) in enumerate(frames):
            img = clean(f, mask)
            res = model.predict(img, imgsz=1280, conf=CONF, classes=[BIRD], device="cpu", verbose=False)[0]
            boxes = res.boxes.xywhn.cpu().numpy() if res.boxes is not None else np.zeros((0, 4))
            name = f"{cid}_{fi:05d}"
            if len(boxes):
                if n - last_kept < KEEP_GAP:
                    continue
                last_kept = n
                cv2.imwrite(str(OUT / "images" / f"{name}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
                with open(OUT / "prelabels" / f"{name}.txt", "w") as fh:
                    for cx, cy, bw, bh in boxes:
                        fh.write(f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}\n")
                kept += 1
            else:
                negatives.append((name, img))

        neg = rng.sample(negatives, min(len(negatives), max(1, round(NEG_SHARE * kept))))
        for name, img in neg:
            cv2.imwrite(str(OUT / "images" / f"{name}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            (OUT / "prelabels" / f"{name}.txt").write_text("")
        summary[clip.name] = {"id": cid, "fps": round(fps, 2), "frames_read": len(frames),
                              "bird_frames": kept, "no_bird_frames": len(neg),
                              "reticle_px": int(reticle_mask(sample).sum()),
                              "split": "test" if ci in test_ids else "train"}
        print(f"{cid} {clip.name}: {kept} bird frames, {len(neg)} without", flush=True)

    (OUT / "clips.json").write_text(json.dumps(summary, indent=2))
    total = sum(v["bird_frames"] + v["no_bird_frames"] for v in summary.values())
    print(f"Done: {total} frames from {len(summary)} clips in {OUT}")


if __name__ == "__main__":
    main()
