#!/bin/sh
set -eu

WIDTH="${WIDTH:-1920}"
HEIGHT="${HEIGHT:-1080}"
CODE="${CODE:-0x300e}"

set_subdev_fmt() {
  dev="$1"
  pad="${2:-0}"
  if [ -e "$dev" ]; then
    v4l2-ctl -d "$dev" --set-subdev-fmt "pad=${pad},width=${WIDTH},height=${HEIGHT},code=${CODE}" >/dev/null || true
  fi
}

set_isp_fmt() {
  media="$1"
  if [ -e "$media" ]; then
    media-ctl -d "$media" -V "\"rkisp-isp-subdev\":0 [fmt:SGBRG10_1X10/${WIDTH}x${HEIGHT} crop:(0,0)/${WIDTH}x${HEIGHT}]" >/dev/null
    media-ctl -d "$media" -V "\"rkisp-isp-subdev\":2 [fmt:YUYV8_2X8/${WIDTH}x${HEIGHT} crop:(0,0)/${WIDTH}x${HEIGHT} colorspace:smpte170m quantization:full-range]" >/dev/null
  fi
}

set_subdev_fmt /dev/v4l-subdev4
set_subdev_fmt /dev/v4l-subdev3 0
set_subdev_fmt /dev/v4l-subdev3 1
set_subdev_fmt /dev/v4l-subdev2
set_subdev_fmt /dev/v4l-subdev6
set_isp_fmt /dev/media2

set_subdev_fmt /dev/v4l-subdev9
set_subdev_fmt /dev/v4l-subdev8 0
set_subdev_fmt /dev/v4l-subdev8 1
set_subdev_fmt /dev/v4l-subdev7
set_subdev_fmt /dev/v4l-subdev11
set_isp_fmt /dev/media3

echo "Configured RK3576 IMX415 media graphs for ${WIDTH}x${HEIGHT}@60 NV12 ISP capture."
