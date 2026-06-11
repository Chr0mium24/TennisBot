#!/bin/sh

FEAT_SW_PIPE="/tmp/feat_sw/pipe"

func_start_uvc_camera() {
    /etc/init.d/S50usbdevice.sh stop
    killall gst-launch-1.0
    killall uvc_camera_test.sh
    sleep 0.5
    uvc_camera_test.sh "$1" &
}

func_stop_uvc_camera() {
    killall uvc_camera_test.sh
    sleep 3
    /etc/init.d/S50usbdevice.sh start
}

func_start_rtmp() {
    /etc/init.d/S99rtmp.sh
}

func_run_cmd() {
    mkdir -p /tmp/feat_sw

    if [ ! -p "${FEAT_SW_PIPE}" ]; then
        rm -f "${FEAT_SW_PIPE}"
        mkfifo "${FEAT_SW_PIPE}"
    fi

    while true; do
        FEAT_SW_STATUS=$(cat "${FEAT_SW_PIPE}")
        echo "$0:received command: ${FEAT_SW_STATUS}"

        case "${FEAT_SW_STATUS}" in
            rtmp)
                echo "$0:start rtmp"
                func_stop_uvc_camera
                func_start_rtmp
                rgb_led_test.sh rainbow &
                ;;
            uvc_cam1)
                echo "$0:switch uvc camera 1"
                func_start_uvc_camera cam1
                ;;
            uvc_cam2)
                echo "$0:switch uvc camera 2"
                func_start_uvc_camera cam2
                ;;
        esac
    done
}

func_run_cmd
