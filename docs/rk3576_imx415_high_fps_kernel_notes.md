# RK3576 + IMX415 60fps 内核实验记录

日期：2026-05-29

这份文档记录本次为了把 RK3576 开发板上的双路 IMX415 摄像头提高到 60fps 所做的内核、驱动、工具链、ISP 验证和当前结论。

## 当前结论

已经完成的是：

- 两个 IMX415 都新增了 `1920x1080 @ 60fps` sensor mode。
- 两路 sensor 经过 MIPI CSI-2 到 RKCIF raw capture 可以同时跑到约 60fps。
- 原始 4K30 mode 仍保留为默认 mode，板子重启后默认仍是 `3864x2192 @ 30fps`。
- 当前板子已经刷入测试内核 `Linux 6.1.118 #5 SMP Fri May 29 02:01:17 CST 2026`。

没有完成的是：

- RKISP/NV12 主路径还没有修好。`1920x1080 @ 60fps` mode 进入 RKISP 后仍会触发 `rk_iommu` page fault 和 stream stop timeout。
- 因此现在还不能把网页录制链路直接切到 `1080p60 ISP -> H264/H265`。

换句话说：`sensor + CIF raw` 的 60fps 已经跑通；`sensor + CIF + RKISP + encoder` 的 60fps 还没有跑通。

## 板端状态

- 开发板：Rockchip RK3576 EVB1 V10
- 系统：Buildroot 2024.02
- 原内核：Linux 6.1.118
- 原内核编译器：Arm GNU Toolchain 10.3-2021.07
- 摄像头：双路 Sony IMX415
- 原网页录制模式：sensor `3864x2192`，经 ISP 输出 `3840x2160`，再走 H264/H265 编码，30fps
- IMX415 驱动是内建进内核的：`CONFIG_VIDEO_IMX415=y`

因为 IMX415 驱动不是 `.ko` 模块，不能只替换一个驱动模块。要改 sensor mode table，必须重新编译 kernel `Image`，再替换 boot FIT 镜像里的 kernel。

## 主机交叉编译工具链

这次不是在板子上编译，而是在电脑上交叉编译。主机上准备了和板端 `/proc/version` 匹配的 AArch64 工具链：

```text
kernel_work/toolchains/gcc-arm-10.3-2021.07-x86_64-aarch64-none-linux-gnu
```

编译器版本：

```text
aarch64-none-linux-gnu-gcc 10.3.1 20210621
GNU Toolchain for the A-profile Architecture 10.3-2021.07
```

## 本地目录和产物

本次内核实验目录：

```text
kernel_work/
```

该目录包含内核源码、交叉编译工具链、boot 备份和重打包产物，体积较大，已经加入 `.gitignore`。

提交到仓库里的驱动改动以 patch 形式保存：

```text
patches/rk3576/imx415-1080p60-crop-mode.patch
```

该 patch 为零上下文导出，便于通过仓库 whitespace check。应用时需要加 `--unidiff-zero`：

```bash
git apply --unidiff-zero patches/rk3576/imx415-1080p60-crop-mode.patch
```

重要未提交本地产物：

```text
kernel_work/rockchip-kernel/
kernel_work/build-rk3576/
kernel_work/backups/boot_20260529_011315.img
kernel_work/repack-imx415-1080p60-crop2/boot_imx415_1080p60_crop2_padded_64m.img
```

原 boot 分区已经备份：

```text
kernel_work/backups/boot_20260529_011315.img
/userdata/boot_backup_20260529_011315.img
```

恢复原 boot 的命令：

```bash
adb shell 'dd if=/userdata/boot_backup_20260529_011315.img of=/dev/block/by-name/boot bs=4M conv=fsync && sync && reboot'
```

## 驱动改动

修改文件：

```text
kernel_work/rockchip-kernel/drivers/media/i2c/imx415.c
```

新增 mode：

```text
1920x1080，linear 10-bit，SGBRG10，4-lane MIPI，60fps
```

关键配置：

```text
width       = 1920
height      = 1080
max_fps     = 60fps
VMAX        = 0x08ca
HMAX        = 0x02f4
hts_def     = 0x02f4 * IMX415_4LANES * 2
vts_def     = 0x08ca
mipi mode   = 891 Mbps lane setting
bus format  = MEDIA_BUS_FMT_SGBRG10_1X10
```

这个版本不再使用最初的 `1944x1097` binning mode，而是改成 sensor 输出精确 `1920x1080` 的 crop mode。这样做是为了排除 RKISP 对非标准高度、crop、stride 或 buffer size 的兼容性问题。

原始 4K30 模式仍然保留为第一个默认模式：

```text
3864x2192，30fps
```

## Boot 镜像处理

板子的 boot 分区是 U-Boot FIT 镜像，里面包含：

```text
Image 0: fdt
Image 1: kernel
Image 2: resource
```

为了降低风险，这次没有替换设备树，也没有替换 resource，只保留原 boot 里的 `fdt` 和 `resource`，只替换了 `kernel`。

当前刷入的测试镜像：

```text
kernel_work/repack-imx415-1080p60-crop2/boot_imx415_1080p60_crop2_padded_64m.img
```

该镜像补齐到 64 MiB 后写入 `/dev/block/by-name/boot`。

## 视频数据流

当前网页 4K 录制路径大致是：

```text
IMX415 sensor
  -> MIPI CSI-2 DPHY
  -> rockchip-mipi-csi2
  -> RKCIF
  -> RKISP
  -> /dev/video22 和 /dev/video31
  -> NV12/YUV
  -> Rockchip 硬件编码器
  -> H264/H265/MP4 文件
```

已经验证通过的 60fps raw 路径：

```text
IMX415 1920x1080 @ 60fps
  -> MIPI CSI-2 DPHY
  -> rockchip-mipi-csi2
  -> RKCIF raw capture
  -> /dev/video0 和 /dev/video11
```

仍然失败的路径：

```text
IMX415 1920x1080 @ 60fps
  -> MIPI CSI-2
  -> RKCIF
  -> RKISP
  -> /dev/video22 和 /dev/video31
  -> NV12/YUV
  -> H264/H265 编码
```

## 验证结果

已确认：

- 板子可以启动新内核。
- 默认仍然是原来的 `3864x2192 @ 30fps`。
- 两个 IMX415 都可以手动切换到 `1920x1080 @ 60fps`。
- 双路 raw CIF 同时采集可以跑到约 60fps。
- 原 4K30 ISP/NV12 路径仍然可以工作，说明 v4l2-ctl 测试方式本身没有问题。

代表性结果：

```text
/dev/video0  raw 1920x1080 GB10: 约 60.02 fps
/dev/video11 raw 1920x1080 GB10: 约 60.02 fps
双路 raw 同时采集：两路都完成
```

RKISP 失败现象：

```text
rkisp rkisp-vir0: virtual isp0 1920x1080 using frm buf
rk_iommu 27c07f00.iommu: Page fault at 0x0000000000000400
rkisp_hw_dev: stream[0] stopping timeout
```

也出现过类似：

```text
rk_iommu 27c07f00.iommu: Page fault at 0x00000000feffcb80
```

## ISP 修复尝试

已经试过但没有解决：

- 从 `1944x1097` binning mode 改成精确 `1920x1080` crop mode。
- 把 timing 从最初的约 84fps 重新调成真实 60fps。
- 补充 crop mode 参考表里的 `0x30E2/0x30E3`。
- 关闭部分无关 media graph link，例如 selfpath、iqtool、stats、pdaf。
- 增大 vertical blanking，把 `1920x1080` sensor mode 临时降到接近 30fps 再走 ISP。
- 用同一套 v4l2-ctl 方法验证原始 4K30 ISP/NV12 路径。

当前判断：

- 问题不像是单纯的 60fps 带宽问题，因为把 1080 mode 降到约 30fps 仍然 fault。
- 问题也不像是 v4l2-ctl 命令本身，因为 4K30 ISP 路径能正常采集。
- 更可能是 RKISP virtual ISP / frame buffer / IOMMU 映射对新 sensor mode 的配置没有跟上，仍有某处沿用或假设了原 4K mode 的 buffer、crop、stride 或 internal path。

## 为什么需要编译内核

IMX415 的分辨率、crop、binning、帧率、MIPI timing 都在内核驱动的 mode table 里。当前板子配置是：

```text
CONFIG_VIDEO_IMX415=y
```

这表示驱动被链接进 kernel `Image`，不是运行时加载的模块。所以最小可行改动链路是：

```text
修改 imx415.c
  -> 重新编译 kernel Image
  -> 解包原 boot FIT
  -> 保留原 fdt/resource
  -> 替换 kernel
  -> 重新打包 boot FIT
  -> 刷写 boot 分区
```

这不是完整 Buildroot/rootfs 重编。rootfs、网页程序、数据集、设备树都没有在这次内核刷写中被替换。

## 后续还要做什么

1. 继续修 RKISP。

   下一步应重点看 Rockchip ISP 内核代码里的 virtual ISP、frame buffer、IOMMU map、mainpath stride/crop 配置。重点比较工作正常的 `3864x2192 -> 3840x2160 NV12` 和失败的 `1920x1080 -> 1920x1080 NV12` 在 RKISP 内部 buffer 编程上的差异。

2. 如果短期内 ISP 不能修通，考虑绕过 RKISP。

   当前 raw CIF 60fps 已经可用，可以先做一条 raw/gray/debayer 的实时检测链路。代价是要自己处理 raw GB10 到模型输入的转换，不能直接复用现在网页录制的 H264/H265 ISP 路径。

3. ISP 修通后再改网页录制程序。

   网页端可以暴露明确模式：

   ```text
   4K30 ISP/H264
   1080p60 ISP/H264
   1080p60 raw/CIF
   ```

4. 保留原 boot 恢复路径。

   当前测试内核默认仍是 4K30，相对安全；如果出现启动或摄像头异常，可以用上面的 `dd` 命令恢复原 boot。

## 当前安全状态

当前板子启动的是新测试内核，但默认仍然走原始 4K30 模式。高帧率 mode 需要手动选择。原 boot 镜像已经在主机和板子上各保留一份，必要时可以直接恢复。
