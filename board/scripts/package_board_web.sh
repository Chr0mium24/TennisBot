#!/bin/sh
# Build a self-contained board_web bundle for RK3576 deployment.

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
OUT_DIR=${1:-"$REPO_ROOT/dist/board_web_rk3576"}
OUT_PARENT=$(dirname "$OUT_DIR")
OUT_NAME=$(basename "$OUT_DIR")

if command -v bun >/dev/null 2>&1 && [ -f "$REPO_ROOT/board/frontend/package.json" ]; then
    (cd "$REPO_ROOT/board/frontend" && bun run build)
else
    echo "warning: bun not found; using existing boardweb static assets" >&2
fi

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"

cp "$REPO_ROOT"/board/backend/*.py "$OUT_DIR"/
cp -R "$REPO_ROOT/board/static" "$OUT_DIR/static"
cp -R "$REPO_ROOT/packages/tennisbotcv/src/tennisbotcv" "$OUT_DIR/tennisbotcv"
cp "$REPO_ROOT/board/scripts/board_web_svc.sh" "$OUT_DIR/board_web_svc.sh"
mkdir -p "$OUT_DIR/deploy/systemd"
cp "$REPO_ROOT/board/deploy/systemd/tennisbot-board.service" "$OUT_DIR/deploy/systemd/tennisbot-board.service"

mkdir -p "$OUT_DIR/yolo/models/yolo" "$OUT_DIR/data/calibration"
if [ -f "$REPO_ROOT/yolo/models/yolo/best.pt" ]; then
    cp "$REPO_ROOT/yolo/models/yolo/best.pt" "$OUT_DIR/yolo/models/yolo/best.pt"
else
    echo "warning: yolo/models/yolo/best.pt not found; live tracking will need TENNISBOT_TRACKING_MODEL" >&2
fi

CALIBRATION_FILE="current_stereo_charuco_20260525_021047_16pairs.json"
if [ -f "$REPO_ROOT/data/calibration/$CALIBRATION_FILE" ]; then
    cp "$REPO_ROOT/data/calibration/$CALIBRATION_FILE" "$OUT_DIR/data/calibration/$CALIBRATION_FILE"
else
    echo "warning: data/calibration/$CALIBRATION_FILE not found; live tracking will need TENNISBOT_TRACKING_CALIBRATION" >&2
fi

cat > "$OUT_DIR/README_BOARD_DEPLOY.md" <<'EOF'
# TennisBot board_web RK3576 bundle

Copy this directory to `/userdata/board_web` on the RK3576 board:

```sh
mkdir -p /userdata/board_web
cp -a . /userdata/board_web/
sh /userdata/board_web/board_web_svc.sh install
sh /userdata/board_web/board_web_svc.sh restart
```

The service uses `/userdata/board_web` as `TENNISBOT_APP_ROOT`, so relative model and calibration paths resolve inside this directory.

On systemd images, install the unit instead:

```sh
cp /userdata/board_web/deploy/systemd/tennisbot-board.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now tennisbot-board.service
```

Default live tracking paths:

- `yolo/models/yolo/best.pt`
- `data/calibration/current_stereo_charuco_20260525_021047_16pairs.json`

For real RK3576 real-time tracking, replace the PyTorch/Ultralytics detector with an RKNN detector and point `TENNISBOT_TRACKING_MODEL` at the converted `.rknn` model.
EOF

chmod +x "$OUT_DIR/board_web_svc.sh"
tar -czf "$OUT_PARENT/$OUT_NAME.tar.gz" -C "$OUT_PARENT" "$OUT_NAME"

echo "bundle=$OUT_DIR"
echo "archive=$OUT_PARENT/$OUT_NAME.tar.gz"
