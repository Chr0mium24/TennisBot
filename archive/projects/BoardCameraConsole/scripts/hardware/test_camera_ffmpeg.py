#!/usr/bin/env python3
"""通过 ffmpeg 直接抓 MJPEG 单帧，对比 uvc_cam1 / uvc_cam2 的画面差异。"""
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ADB = "adb"
DEVICE = "/dev/video0"
RES = "3840x2160"
OUT = Path("/tmp/camera_view_ff")
OUT.mkdir(exist_ok=True)


def _adb(cmd: str) -> str:
    r = subprocess.run(ADB.split() + ["shell", cmd], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"ADB error: {r.stderr.strip()}", file=sys.stderr)
    return r.stdout.strip()


def _switch(mode: str) -> None:
    print(f"切换 {mode} ...")
    _adb(f"echo {mode} > /tmp/feat_sw/pipe")
    time.sleep(5.0)


def _ffmpeg_capture(mode: str, out_path: Path, skip: int = 15) -> bool:
    """丢弃 skip 帧后抓 1 帧 MJPEG → jpg 文件。"""
    extra = []
    if skip > 0:
        # ffmpeg select 第 N 帧，然后抓 1 帧
        select = f"eq(n\\,{skip})"
        extra = ["-vf", f"select={select}"]

    cmd = [
        "ffmpeg",
        "-y",
        "-f", "v4l2",
        "-video_size", RES,
        "-input_format", "mjpeg",
        "-i", DEVICE,
        *extra,
        "-vframes", "1",
        "-update", "1",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out_path.exists():
        last = "\n".join(proc.stderr.splitlines()[-3:])
        print(f"  ✗ {mode}: ffmpeg failed\n{last}", file=sys.stderr)
        return False
    sz = out_path.stat().st_size // 1024
    print(f"  ✓ {mode} → {out_path.name}  ({sz}KB)")
    return True


def _compare(img1: np.ndarray, img2: np.ndarray) -> dict:
    g1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = np.abs(g1 - g2)
    return {
        "mean": float(diff.mean()),
        "max": float(diff.max()),
        "zero_pct": 100 * float(np.sum(diff < 1)) / diff.size,
    }


def main() -> None:
    print(f"设备: {_adb('getprop ro.product.model')}")

    _switch("uvc_cam1")
    ok1 = _ffmpeg_capture("uvc_cam1", OUT / "cam1.jpg", skip=15)

    _switch("uvc_cam2")
    ok2 = _ffmpeg_capture("uvc_cam2", OUT / "cam2.jpg", skip=15)

    if not (ok1 and ok2):
        sys.exit(1)

    img1 = cv2.imread(str(OUT / "cam1.jpg"))
    img2 = cv2.imread(str(OUT / "cam2.jpg"))
    if img1 is None or img2 is None:
        print("读取失败", file=sys.stderr)
        sys.exit(1)

    diff = _compare(img1, img2)
    print(f"\n差异: mean={diff['mean']:.1f}  max={diff['max']:.0f}  zero={diff['zero_pct']:.1f}%")
    if diff["mean"] < 5:
        print("结论: 画面几乎一致（同一 sensor / 同一视角）")
    elif diff["mean"] < 30:
        print("结论: ISP 参数差异（同一 sensor，不同颜色/曝光）")
    else:
        print("结论: 两路画面显著不同（不同物理摄像头或不同 FOV/视角）")


if __name__ == "__main__":
    main()
