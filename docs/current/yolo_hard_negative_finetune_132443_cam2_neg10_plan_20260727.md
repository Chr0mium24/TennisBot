# YOLO Hard Negative Fine-Tune 132443 Cam2 Neg10 Plan 20260727

## Goal

Use the confirmed no-ball first 10 frames from `20260723_132443/cam2` as hard
negative samples and run a targeted fine-tune from the current 10-epoch
`20260723_132519/cam1` checkpoint.

## Source

Positive and existing empty samples:

- Base dataset:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_20260723_132519_cam1_20260727`
- Base checkpoint:
  `/home/cr/Codes/TennisBot/tools/yolo/workspace/runs/finetune_20260723_132519_cam1_20260727/train_10epoch_imgsz1536_batch2_noaug/weights/best.pt`

Hard negative samples:

- Images:
  `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images/bright/20260723_132443/cam2/20260723_132443_cam2_frame_000000.jpg`
  through
  `/home/cr/Desktop/recording_yolo_bright_4k_allframes_20260727/images/bright/20260723_132443/cam2/20260723_132443_cam2_frame_000009.jpg`
- Labels: empty YOLO `.txt` files in the temporary training dataset.

## Dataset

- Create a temporary self-contained YOLO dataset under:
  `tools/yolo/workspace/runs/finetune_132519_cam1_plus_132443_cam2_neg10_20260727`
- Symlink image files into the temporary dataset.
- Copy existing base labels into the temporary dataset.
- Add the 10 hard negatives to the training split only.
- Keep the original base validation split unchanged so validation metrics remain
  comparable to the previous fine-tune.

## Training

- Fine-tune from the 10-epoch `20260723_132519/cam1` checkpoint.
- Run a short 5-epoch targeted readout.
- Use CUDA device `0`, `imgsz=1536`, batch `2`, workers `0`, seed `42`.
- Keep heavy augmentation disabled:
  `mosaic=0`, `mixup=0`, `copy_paste=0`, `auto_augment=None`, HSV/geometric
  transforms, flips, and erasing set to `0`.

## Evaluation

- Record validation precision/recall/mAP against the unchanged validation split.
- Export `20260723_132443` cam2/video2 at `conf=0.2` with the new checkpoint.
- Compare average detections per frame against the previous 10-epoch checkpoint:
  `3.418` detections/frame at `conf=0.2`.
