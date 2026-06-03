@echo off
chcp 65001

set PATH=%PATH%;%cd%/platform-tools;%cd%/ffmpeg-2025-12-24-git-abb1524138-full_build/bin;

echo 请记录wifi名称(4位）：
adb shell "cat /oem/wifi_ssid_marker.txt | tail -c 5 "
echo=
adb shell "echo uvc_cam1 > /tmp/feat_sw/pipe"
echo 等待4s
timeout /t 4 /nobreak >nul
ffplay -f dshow -i video="UVC Camera" -video_size 3840x2160 -x 1920 -y 1080

echo 等待5s自动关闭
choice /t 5 /d y /n >nul