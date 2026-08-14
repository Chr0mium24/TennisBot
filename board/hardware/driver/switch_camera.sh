#!/bin/bash
set -euo pipefail

CAM_MODE="${1:-}"

if [[ "$CAM_MODE" != "uvc_cam1" && "$CAM_MODE" != "uvc_cam2" ]]; then
    echo "用法: $0 <uvc_cam1|uvc_cam2>"
    echo "前提: sudo apt install adb && sudo adb start-server"
    exit 1
fi

echo "切换摄像头模式: $CAM_MODE"
adb shell "echo $CAM_MODE > /tmp/feat_sw/pipe"
echo "等待 4 秒..."
sleep 4
echo "切换完成"
