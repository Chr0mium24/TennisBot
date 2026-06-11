# Standalone Project Plan

Date: 2026-06-11

## Goal

整理 seed 仓库，使其成为可以独立运行的网球 YOLO 标注、训练、测试评估和交付物导出项目。

## Requirements

- Python 使用 `uv` 管理。
- 前端使用 TypeScript 和 Bun 管理。
- 保留并整理已有 YOLO 标注、训练、评估、RKNN 导出资产。
- 提供稳定 CLI，覆盖标注、数据校验、训练、评估和交付包导出。
- 交付物符合 TennisBotCV 消费契约。
- 计划和实验结果保存为 Markdown。
- 每次改动后整理工作区并提交。

## Implementation Steps

1. 将 `legacy/yolo`、`legacy/web/yolo-annotator` 和 `legacy/tests` 提升到独立项目根布局。
2. 创建 `pyproject.toml`、`src/tennis_ball_detector_lab` 和 `tbl` CLI。
3. 增加数据集校验、评估报告和 detector package 导出模块。
4. 为标注前端补充 Bun/TypeScript 项目元数据和 API 类型。
5. 更新 README，明确本地标注、训练、评估、RKNN 导出和交付包命令。
6. 增加测试并运行 Python/TypeScript 验证。
7. 初始化或整理 git 仓库，提交改动。

## Notes

当前 seed 不包含大体积图片目录和训练输出，因此验证分两类：

- 结构和标签校验可直接运行。
- 训练、manifest 生成和真实模型评估需要先恢复 `yolo/dataset/images/` 或外部数据。
