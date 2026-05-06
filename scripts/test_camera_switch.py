#!/usr/bin/env python3
"""测试双摄像头切换延迟：cam1 ↔ cam2 交替捕获，测量切换耗时与画面同步性。

前提：设备已通过 USB 连接，adb 可访问，/dev/video0 存在。
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

ADB = "adb"
DEVICE_ID = 0
NUM_CYCLES = 3
FRAMES_PER_MODE = 10


def _adb(cmd: str) -> str:
    result = subprocess.run(
        [ADB, "shell", cmd], capture_output=True, text=True, timeout=5,
    )
    return result.stdout.strip()


def _switch_mode(mode: str, wait_s: float = 4.0) -> None:
    print(f"  -> 切换到 {mode} ...")
    subprocess.run(
        [ADB, "shell", f"echo {mode} > /tmp/feat_sw/pipe"],
        check=True, timeout=5,
    )
    time.sleep(wait_s)


def _capture_frames(mode: str, num_frames: int) -> list[tuple[float, np.ndarray | None]]:
    cap = cv2.VideoCapture(DEVICE_ID, cv2.CAP_V4L2)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开 /dev/video{DEVICE_ID}")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 3840)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 2160)
    cap.set(cv2.CAP_PROP_FPS, 30)

    drop_count = 0
    while drop_count < 3:
        ret, _ = cap.read()
        if ret:
            break
        drop_count += 1

    frames: list[tuple[float, np.ndarray | None]] = []
    for i in range(num_frames):
        t0 = time.perf_counter()
        ret, frame = cap.read()
        elapsed = time.perf_counter() - t0
        frames.append((elapsed, frame.copy() if ret else None))
        if not ret:
            print(f"  [{mode}] 帧 {i} 读取失败")
        time.sleep(0.001)

    cap.release()
    return frames


def _compare_images(img1: np.ndarray, img2: np.ndarray) -> float:
    gray1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY)
    gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)
    diff = cv2.absdiff(gray1, gray2)
    return np.mean(diff)


def main() -> None:
    print("=" * 60)
    print("UVC 双摄像头切换延迟测试")
    print("=" * 60)

    print("\n[1] 检查 adb 连接 ...")
    devices = subprocess.run([ADB, "devices"], capture_output=True, text=True).stdout
    print(f"    {devices.strip()}")

    wifi = _adb("cat /oem/wifi_ssid_marker.txt | tail -c 5")
    print(f"\n[2] WiFi 标记: {wifi}")

    print(f"\n[3] 测试计划: {NUM_CYCLES} 轮 cam1↔cam2 交替, 每轮每模式采 {FRAMES_PER_MODE} 帧")
    print()

    all_timings: list[dict] = []

    for cycle in range(NUM_CYCLES):
        print(f"--- 第 {cycle + 1}/{NUM_CYCLES} 轮 ---")

        for cam_label in ("uvc_cam1", "uvc_cam2"):
            t_switch_start = time.perf_counter()
            _switch_mode(cam_label)
            t_switch_end = time.perf_counter()
            switch_time = t_switch_end - t_switch_start

            frames = _capture_frames(cam_label, FRAMES_PER_MODE)

            read_times = [f[0] for f in frames]
            success = sum(1 for _, f in frames if f is not None)

            print(
                f"  {cam_label}: 切换耗时 {switch_time:.2f}s, "
                f"成功 {success}/{FRAMES_PER_MODE} 帧, "
                f"平均读取 {np.mean(read_times)*1000:.1f}ms, "
                f"首帧读取 {read_times[0]*1000:.1f}ms"
            )

            all_timings.append({
                "cycle": cycle + 1,
                "mode": cam_label,
                "switch_time_s": round(switch_time, 3),
                "first_frame_read_ms": round(read_times[0] * 1000, 1),
                "mean_read_ms": round(np.mean(read_times) * 1000, 1),
                "success_rate": f"{success}/{FRAMES_PER_MODE}",
            })

        print()

    print("=" * 60)
    print("汇总统计")
    print("=" * 60)

    for mode in ("uvc_cam1", "uvc_cam2"):
        entries = [t for t in all_timings if t["mode"] == mode]
        if not entries:
            continue
        avg_switch = np.mean([e["switch_time_s"] for e in entries])
        avg_first = np.mean([e["first_frame_read_ms"] for e in entries])
        avg_mean = np.mean([e["mean_read_ms"] for e in entries])
        print(f"  {mode}:")
        print(f"    平均切换耗时: {avg_switch:.2f}s")
        print(f"    平均首帧读取: {avg_first:.1f}ms")
        print(f"    平均每帧读取: {avg_mean:.1f}ms")

    # Cross-check: compare last frame of cam1 vs first frame of cam2
    print("\n[4] 画面对比 (cam1 末帧 vs cam2 首帧, 应属不同摄像头视角) ...")
    print("    (需在 cam1/cam2 对准同一场景时运行才有意义)")

    _switch_mode("uvc_cam1")
    frames1 = _capture_frames("uvc_cam1", FRAMES_PER_MODE)
    _switch_mode("uvc_cam2")
    frames2 = _capture_frames("uvc_cam2", FRAMES_PER_MODE)

    valid_pairs = [(f1[1], f2[1]) for f1, f2 in zip(frames1, frames2) if f1[1] is not None and f2[1] is not None]
    if valid_pairs:
        for i, (img1, img2) in enumerate(valid_pairs[:3]):
            diff = _compare_images(img1, img2)
            print(f"    帧 {i}: 灰度平均差异 = {diff:.1f} (差异大=不同视角)")
    else:
        print("    无有效帧对可比较")


if __name__ == "__main__":
    main()
