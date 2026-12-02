# Reviewing the ShotKam bird frames in makesense.ai

The frames are in `local\birds\images`, with the model's draft boxes in `local\birds\prelabels`.
Your job is to correct the drafts. makesense.ai runs entirely in your browser: the images are
opened from your laptop and are not uploaded anywhere.

Only the **test set** is checked by hand: the 9 test clips, 152 frames, in
`local\birds\batches\test`. The training frames were checked by Claude instead (every draft box
looked at; branches, leaves and cones removed; unclear spots painted over). The folder holds the
frames (`.jpg`), the draft boxes in one file (`draft_boxes.json`) and `labels.txt`.
The test labels must be exact, because they are what the new model is measured against.

## 1. Open a batch
1. Go to **https://www.makesense.ai** and click **Get Started**.
2. Open the batch folder, click any `.jpg`, press **Ctrl+A** and drag them all in (the two
   other files are ignored). Choose **Object Detection**.
3. When it asks for labels, click **Load labels from file** and pick `labels.txt` from the
   batch folder (one label: `bird`). Then **Start project**.
4. Menu **Actions → Import Annotations**, choose **COCO JSON**, click the box and pick the
   batch's single `draft_boxes.json`, then **Import**. The draft boxes appear.

## 2. Correct each frame
Use the arrow keys to move between frames.

- **Wrong box** (leaves, branch, shadow, a dirt spot): click it and press **Delete**.
- **Missed bird:** draw a box and pick `bird`.
- **Sloppy box:** drag its corners so it fits.
- **Box rule:** a tight box around the **whole bird including its wings**, as it looks in that
  frame. Include birds that are **falling after the shot** and birds sitting in trees.
- **Can't tell whether it's a bird** (a dot a few pixels wide): leave it without a box.
  A missed label hurts less than a wrong one.
- **No bird in the frame:** leave it empty. Empty frames are useful "no bird" examples.

## 3. Save the batch
Menu **Actions → Export Annotations → YOLO format** downloads a `.zip`. Unzip it into
`local\birds\labels` (create the folder the first time). Every batch goes into that same folder.
Name batches you have finished, e.g. rename `batch1` to `batch1 done`, so you know where you are.

When all batches are done, tell Claude, who will check the labels and start training.
