#!/bin/bash
set -euo pipefail

VIDEO_DEV="${UVC_VIDEO_DEV:-/dev/video0}"
RESOLUTION="${UVC_RESOLUTION:-3840x2160}"
WIDTH="${UVC_WIDTH:-1920}"
HEIGHT="${UVC_HEIGHT:-1080}"

echo "WiFi 名称(4位):"
adb shell "cat /oem/wifi_ssid_marker.txt | tail -c 5"
echo ""

adb shell "echo uvc_cam2 > /tmp/feat_sw/pipe"
echo "等待 4 秒..."
sleep 4

echo "启动预览 (cam2) ..."
ffplay -f v4l2 -video_size "$RESOLUTION" -x "$WIDTH" -y "$HEIGHT" "$VIDEO_DEV"
