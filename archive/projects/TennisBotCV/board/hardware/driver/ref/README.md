# UVC 双摄像头驱动参考

原始 Windows .bat 脚本逻辑：

1. `adb shell "echo uvc_cam1 > /tmp/feat_sw/pipe"` — 切换到摄像头 1
2. `adb shell "echo uvc_cam2 > /tmp/feat_sw/pipe"` — 切换到摄像头 2
3. 等待 4 秒后设备切换完成
4. `ffplay -f dshow -i video="UVC Camera" -video_size 3840x2160` — 播放 4K 预览

Linux 对应：
- V4L2 设备 `/dev/video0`（可通过 `UVC_VIDEO_DEV` 环境变量指定）
- `ffplay -f v4l2 -video_size 3840x2160 /dev/video0`
- adb 和 ffmpeg 需通过系统包管理安装：`sudo apt install adb ffmpeg`

板端真实脚本副本：

- `driver/ref/board/feat_sw.sh`：监听 `/tmp/feat_sw/pipe`，在 `uvc_cam1` / `uvc_cam2` 间切换
- `driver/ref/board/uvc_camera_test.sh`：确认 `cam1 -> /dev/video22`、`cam2 -> /dev/video31`，并把选中的 ISP 输出挂到单个 `uvc.gs6`
