# Train On A CUDA 12.8 Machine

This dataset can be moved to another machine as a ZIP bundle.

## On This Machine

Create the bundle:

```bash
cd /home/cr/Codes/TennisBotCV
uv run python yolo/make_yolo_zip.py
```

The ZIP is written to `data/tennisbotcv_yolo_*.zip`.

## On The CUDA 12.8 Machine

Unzip the bundle into a working folder:

```bash
unzip tennisbotcv_yolo_*.zip -d TennisBotCV-yolo
cd TennisBotCV-yolo
```

Install uv if needed, then create the CUDA 12.8 environment:

```bash
./yolo/setup_cu128_env.sh
```

Check that CUDA is visible:

```bash
.venv-yolo-cu128/bin/python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
nvidia-smi
```

Train with the current labels:

```bash
./yolo/train_cu128.sh --allow-fewer
```

When `cam1` reaches 700 labels, use strict mode:

```bash
./yolo/train_cu128.sh
```

Training outputs go to `logs/runs/yolo/yolo26n_cam1_first700`.
