#!/usr/bin/env python3
"""直接对比 uvc_cam1 / uvc_cam2 的画面——切换后重新 open 设备，多丢帧再存图。"""
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ADB = "adb"
DEVICE_ID = 0
RES = (3840, 2160)


def _adb(cmd: str) -> str:
    r = subprocess.run(["adb", "shell", cmd], capture_output=True, text=True)
    return r.stdout.strip()


def _switch_mode(mode: str, wait_s: float = 5.0) -> None:
    print(f"  → 切换 {mode} ...")
    _adb(f"echo {mode} > /tmp/feat_sw/pipe")
    time.sleep(wait_s)


def _capture_one(mode: str, out_path: str, skip_frames: int = 8) -> bool:
    cap = cv2.VideoCapture(DEVICE_ID, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, RES[0])
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, RES[1])
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        print(f"  ✗ CAP_{mode}: open failed", file=sys.stderr)
        return False
    for i in range(skip_frames):
        cap.read()
        time.sleep(0.003)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        print(f"  ✗ CAP_{mode}: read failed", file=sys.stderr)
        return False
    cv2.imwrite(out_path, frame)
    print(f"  ✓ {mode} → {out_path}  ({frame.shape[1]}x{frame.shape[0]})")
    return True


def main() -> None:
    print("=== 设备信息 ===")
    print(_adb("getprop ro.product.model"))
    print()

    out_dir = Path("/tmp/camera_view_test")
    out_dir.mkdir(exist_ok=True)

    f1 = str(out_dir / "cam1.png")
    f2 = str(out_dir / "cam2.png")

    _switch_mode("uvc_cam1")
    if not _capture_one("uvc_cam1", f1):
        sys.exit(1)

    _switch_mode("uvc_cam2")
    if not _capture_one("uvc_cam2", f2):
        sys.exit(1)

    img1 = cv2.imread(f1)
    img2 = cv2.imread(f2)
    if img1 is None or img2 is None:
        print("读取失败", file=sys.stderr)
        sys.exit(1)

    gray1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = np.abs(gray1 - gray2)
    mean_diff = float(np.mean(diff))
    max_diff = float(np.max(diff))

    print(f"\n=== 画面差异 ===")
    print(f"  平均灰度差: {mean_diff:.1f}")
    print(f"  最大灰度差: {max_diff:.1f}")
    print(f"  画面相同: {'是（同一视角）' if mean_diff < 1.0 else '否（视角不同）'}")


if __name__ == "__main__":
    main()
