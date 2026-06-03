#!/bin/sh

echo "$0:Starting UVC Camera Test"

start_test_pattern_smpte() {
    echo "$0:Starting test pattern"
    rgb_led_test.sh breathing 10 255 0 0 &
    uvc-gadget -g "videotestsrc pattern=smpte ! \
        video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1 ! \
        mppjpegenc ! \
        queue max-size-buffers=2 max-size-bytes=16777216 ! \
        appsink" uvc.gs6
    return 0
}

start_test_pattern_colors() {
    echo "$0:Starting test pattern"
    rgb_led_test.sh breathing 10 255 0 0 &
    uvc-gadget -g "videotestsrc pattern=colors ! \
        video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1 ! \
        mppjpegenc ! \
        queue max-size-buffers=2 max-size-bytes=16777216 ! \
        appsink" uvc.gs6
    return 0
}

start_camera22() {
    if ! v4l2-ctl --device=/dev/video22 --all >/dev/null 2>&1; then
        echo "$0:ERROR: /dev/video22 is not available!"
        start_test_pattern_smpte
        return 1
    fi

    echo "$0:/dev/video22 is working"
    rgb_led_test.sh breathing 10 0 255 0 &
    uvc-gadget -g "v4l2src device=/dev/video22 ! \
        video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1 ! \
        mppjpegenc ! \
        queue max-size-buffers=2 max-size-bytes=16777216 ! \
        appsink" uvc.gs6
    return 0
}

start_camera31() {
    if ! v4l2-ctl --device=/dev/video31 --all >/dev/null 2>&1; then
        echo "$0:ERROR: /dev/video31 is not available!"
        start_test_pattern_colors
        return 1
    fi

    echo "$0:/dev/video31 is working"
    rgb_led_test.sh breathing 10 0 0 255 &
    uvc-gadget -g "v4l2src device=/dev/video31 ! \
        video/x-raw,format=NV12,width=3840,height=2160,framerate=30/1 ! \
        mppjpegenc ! \
        queue max-size-buffers=2 max-size-bytes=16777216 ! \
        appsink" uvc.gs6
    return 0
}

stop_uvc_gadget() {
    killall uvc-gadget
}

cleanup() {
    echo "$0:Cleaning up..."
    stop_uvc_gadget
    usb_config.sh stop 2>/dev/null
    exit 0
}

trap cleanup SIGINT SIGTERM

rgb_led_test.sh breathing 10 255 255 255 &

case "$1" in
    cam1)
        echo "$0:Processing: switch to camera 1"
        while true; do
            UVC_PID=$(pgrep -f "uvc-gadget" | head -1)
            if [ -n "$UVC_PID" ]; then
                echo "$0:uvc-gadget process is running (PID: $UVC_PID)"
                stop_uvc_gadget
            fi
            usb_config.sh start
            start_camera22
        done
        ;;
    cam2)
        echo "$0:Processing: switch to camera 2"
        while true; do
            UVC_PID=$(pgrep -f "uvc-gadget" | head -1)
            if [ -n "$UVC_PID" ]; then
                echo "$0:uvc-gadget process is running (PID: $UVC_PID)"
                stop_uvc_gadget
            fi
            usb_config.sh start
            start_camera31
        done
        ;;
    stop)
        cleanup
        ;;
    *)
        echo "$0:Unknown command: $1"
        ;;
esac
