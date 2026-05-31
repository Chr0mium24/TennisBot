#!/bin/sh
# Run ON the board. Configures and enables a second UVC function (uvc.gs7).
# Mimics the board's usb_config.sh setup for gs6, applied to gs7.
#
# This will briefly unbind/rebind the UDC — ADB will recover in ~5s.
#
# Usage (from host):
#   adb push scripts/hardware/enable_dual_uvc.sh /tmp/
#   adb shell "nohup sh /tmp/enable_dual_uvc.sh > /tmp/dual_uvc.log 2>&1 &"
#
# After ADB recovers, check:
#   ls /dev/video*     # should now show /dev/video2

GADGET_BASE="/sys/kernel/config/usb_gadget/rockchip"
FUNC_DIR="$GADGET_BASE/functions/uvc.gs7"
CONFIG_DIR="$GADGET_BASE/configs/b.1"
UDC=$(cat "$GADGET_BASE/UDC" 2>/dev/null)

if [ -z "$UDC" ]; then
    echo "ERROR: cannot determine UDC"
    exit 1
fi

echo "=== Dual UVC Enabler ==="
echo "UDC: $UDC"

# ── 1. Setup uvc.gs7 streaming header ───────────────────────────────
echo "Setting up uvc.gs7 streaming format ..."

# Create MJPEG format structure (mimics usb_config.sh configure_uvc_resolution_mjpeg)
MJPEG_DIR="$FUNC_DIR/streaming/mjpeg/m"
mkdir -p "$MJPEG_DIR/3840_2160p"

echo 3840 > "$MJPEG_DIR/3840_2160p/wWidth"
echo 2160 > "$MJPEG_DIR/3840_2160p/wHeight"
echo 333333 > "$MJPEG_DIR/3840_2160p/dwDefaultFrameInterval"
echo $((3840 * 2160 * 20)) > "$MJPEG_DIR/3840_2160p/dwMinBitRate"
echo $((3840 * 2160 * 20)) > "$MJPEG_DIR/3840_2160p/dwMaxBitRate"
echo $((3840 * 2160 * 2)) > "$MJPEG_DIR/3840_2160p/dwMaxVideoFrameBufferSize"
echo 333333 > "$MJPEG_DIR/3840_2160p/dwFrameInterval"

# Link streaming header to MJPEG
ln -sf "$MJPEG_DIR" "$FUNC_DIR/streaming/header/h/m" 2>/dev/null || true

# Link streaming class to header (required for USB enumeration)
for speed in fs hs ss; do
    ln -sf "$FUNC_DIR/streaming/header/h" "$FUNC_DIR/streaming/class/$speed/h" 2>/dev/null || true
done

# Link control class to header
for speed in fs ss; do
    ln -sf "$FUNC_DIR/control/header/h" "$FUNC_DIR/control/class/$speed/h" 2>/dev/null || true
done

# Set streaming attributes (copy from gs6)
echo 5 > "$FUNC_DIR/streaming_maxburst" 2>/dev/null || true
echo 3072 > "$FUNC_DIR/streaming_maxpacket" 2>/dev/null || true
echo 1 > "$FUNC_DIR/streaming_interval" 2>/dev/null || true

echo "  uvc.gs7 streaming configured"

# ── 2. Unbind UDC ──────────────────────────────────────────────────
echo "" > "$GADGET_BASE/UDC"
sleep 1
echo "  UDC unbound"

# ── 3. Link uvc.gs7 into config ────────────────────────────────────
rm -f "$CONFIG_DIR/f3"
ln -s "$FUNC_DIR" "$CONFIG_DIR/f3" 2>/dev/null || true
echo "  Created f3 -> uvc.gs7"

echo "  Config links:"
ls -la "$CONFIG_DIR/" | grep "^l"

# ── 4. Rebind UDC ──────────────────────────────────────────────────
# Use a file descriptor approach to avoid "device busy" race
exec 3>"$GADGET_BASE/UDC" 2>/dev/null || true
echo "$UDC" > "$GADGET_BASE/UDC" 2>/dev/null || echo "$UDC" > "$GADGET_BASE/UDC"
sleep 1

# Check if rebind succeeded
REBOUND=$(cat "$GADGET_BASE/UDC" 2>/dev/null)
echo "  UDC status after rebind: $REBOUND"

if [ -z "$REBOUND" ]; then
    # Try again - kernel might have rejected the config
    echo "  UDC rebind failed - cleaning f3"
    rm -f "$CONFIG_DIR/f3"
    echo "$UDC" > "$GADGET_BASE/UDC"
    REBOUND=$(cat "$GADGET_BASE/UDC" 2>/dev/null)
    echo "  UDC after cleanup: $REBOUND"
fi

sleep 3

# ── 5. Final check ────────────────────────────────────────────────
echo ""
echo "Final config state:"
ls -la "$CONFIG_DIR/" | grep "^l"
echo ""
echo "Live UDC: $(cat $GADGET_BASE/UDC 2>/dev/null)"
echo "=== DONE ==="
