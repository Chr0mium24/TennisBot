#!/bin/bash
set -euo pipefail

LEFT_DEVICE="${LEFT_DEVICE:-/dev/video22}"
RIGHT_DEVICE="${RIGHT_DEVICE:-/dev/video31}"
WIDTH="${WIDTH:-3840}"
HEIGHT="${HEIGHT:-2160}"
FPS="${FPS:-30}"
BPS="${BPS:-80000000}"
BPS_MIN="${BPS_MIN:-75000000}"
BPS_MAX="${BPS_MAX:-85000000}"
GOP="${GOP:-30}"
DURATION="${DURATION:-10}"
OUTPUT_DIR="${1:-}"

if [[ -z "$OUTPUT_DIR" ]]; then
  echo "Usage: $0 OUTPUT_DIR"
  echo "Example: FPS=30 DURATION=10 $0 /data/stereo/session_001"
  exit 1
fi

if ! command -v gst-launch-1.0 >/dev/null 2>&1; then
  echo "gst-launch-1.0 not found on board"
  exit 1
fi

if [[ ! -e "$LEFT_DEVICE" ]]; then
  echo "Left device not found: $LEFT_DEVICE"
  exit 1
fi

if [[ ! -e "$RIGHT_DEVICE" ]]; then
  echo "Right device not found: $RIGHT_DEVICE"
  exit 1
fi

mkdir -p "$OUTPUT_DIR"

LEFT_PATH="$OUTPUT_DIR/left.mp4"
RIGHT_PATH="$OUTPUT_DIR/right.mp4"
META_PATH="$OUTPUT_DIR/session_meta.json"
LEFT_LOG="$OUTPUT_DIR/left_gst.log"
RIGHT_LOG="$OUTPUT_DIR/right_gst.log"

cleanup() {
  local code=$?
  if [[ -n "${LEFT_PID:-}" ]] && kill -0 "$LEFT_PID" 2>/dev/null; then
    kill -INT "$LEFT_PID" 2>/dev/null || true
    wait "$LEFT_PID" 2>/dev/null || true
  fi
  if [[ -n "${RIGHT_PID:-}" ]] && kill -0 "$RIGHT_PID" 2>/dev/null; then
    kill -INT "$RIGHT_PID" 2>/dev/null || true
    wait "$RIGHT_PID" 2>/dev/null || true
  fi
  exit "$code"
}

trap cleanup INT TERM EXIT

echo "Recording stereo on board"
echo "  left device : $LEFT_DEVICE"
echo "  right device: $RIGHT_DEVICE"
echo "  resolution  : ${WIDTH}x${HEIGHT}"
echo "  fps         : $FPS"
echo "  h264 bps    : $BPS [$BPS_MIN:$BPS_MAX]"
echo "  gop         : $GOP"
echo "  duration    : ${DURATION}s"
echo "  output dir  : $OUTPUT_DIR"

gst-launch-1.0 -e \
  v4l2src device="$LEFT_DEVICE" io-mode=4 ! \
  video/x-raw,format=NV12,width="$WIDTH",height="$HEIGHT",framerate="$FPS"/1 ! \
  queue max-size-buffers=4 max-size-bytes=0 max-size-time=0 ! \
  mpph264enc bps="$BPS" bps-min="$BPS_MIN" bps-max="$BPS_MAX" gop="$GOP" ! h264parse ! mp4mux ! filesink location="$LEFT_PATH" \
  >"$LEFT_LOG" 2>&1 &
LEFT_PID=$!

gst-launch-1.0 -e \
  v4l2src device="$RIGHT_DEVICE" io-mode=4 ! \
  video/x-raw,format=NV12,width="$WIDTH",height="$HEIGHT",framerate="$FPS"/1 ! \
  queue max-size-buffers=4 max-size-bytes=0 max-size-time=0 ! \
  mpph264enc bps="$BPS" bps-min="$BPS_MIN" bps-max="$BPS_MAX" gop="$GOP" ! h264parse ! mp4mux ! filesink location="$RIGHT_PATH" \
  >"$RIGHT_LOG" 2>&1 &
RIGHT_PID=$!

sleep 1

if ! kill -0 "$LEFT_PID" 2>/dev/null; then
  echo "Left pipeline exited early. Check $LEFT_LOG"
  exit 1
fi

if ! kill -0 "$RIGHT_PID" 2>/dev/null; then
  echo "Right pipeline exited early. Check $RIGHT_LOG"
  exit 1
fi

start_epoch="$(date +%s)"
end_epoch=$((start_epoch + DURATION))

while [[ "$(date +%s)" -lt "$end_epoch" ]]; do
  now="$(date +%s)"
  remaining=$((end_epoch - now))
  left_size=0
  right_size=0
  if [[ -f "$LEFT_PATH" ]]; then
    left_size="$(stat -c%s "$LEFT_PATH" 2>/dev/null || printf '0')"
  fi
  if [[ -f "$RIGHT_PATH" ]]; then
    right_size="$(stat -c%s "$RIGHT_PATH" 2>/dev/null || printf '0')"
  fi
  echo "remaining=${remaining}s left_bytes=${left_size} right_bytes=${right_size}"
  sleep 1
done

kill -INT "$LEFT_PID" 2>/dev/null || true
kill -INT "$RIGHT_PID" 2>/dev/null || true
wait "$LEFT_PID" 2>/dev/null || true
wait "$RIGHT_PID" 2>/dev/null || true
unset LEFT_PID RIGHT_PID

left_bytes="$(stat -c%s "$LEFT_PATH" 2>/dev/null || printf '0')"
right_bytes="$(stat -c%s "$RIGHT_PATH" 2>/dev/null || printf '0')"
recorded_at="$(date -Iseconds)"

printf '{\n' >"$META_PATH"
printf '  "recorded_at": "%s",\n' "$recorded_at" >>"$META_PATH"
printf '  "left_device": "%s",\n' "$LEFT_DEVICE" >>"$META_PATH"
printf '  "right_device": "%s",\n' "$RIGHT_DEVICE" >>"$META_PATH"
printf '  "width": %s,\n' "$WIDTH" >>"$META_PATH"
printf '  "height": %s,\n' "$HEIGHT" >>"$META_PATH"
printf '  "fps": %s,\n' "$FPS" >>"$META_PATH"
printf '  "h264_bps": %s,\n' "$BPS" >>"$META_PATH"
printf '  "h264_bps_min": %s,\n' "$BPS_MIN" >>"$META_PATH"
printf '  "h264_bps_max": %s,\n' "$BPS_MAX" >>"$META_PATH"
printf '  "gop": %s,\n' "$GOP" >>"$META_PATH"
printf '  "duration_s": %s,\n' "$DURATION" >>"$META_PATH"
printf '  "left_path": "%s",\n' "$LEFT_PATH" >>"$META_PATH"
printf '  "right_path": "%s",\n' "$RIGHT_PATH" >>"$META_PATH"
printf '  "left_bytes": %s,\n' "$left_bytes" >>"$META_PATH"
printf '  "right_bytes": %s\n' "$right_bytes" >>"$META_PATH"
printf '}\n' >>"$META_PATH"

echo "Saved left=$LEFT_PATH"
echo "Saved right=$RIGHT_PATH"
echo "Saved meta=$META_PATH"
echo "Logs: $LEFT_LOG  $RIGHT_LOG"
