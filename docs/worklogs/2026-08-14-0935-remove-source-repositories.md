# 删除已合并源仓库工作记录

时间：2026-08-14 09:35 CST（Asia/Shanghai）

## 任务目标

删除已经完整合并到 `Chr0mium24/TennisBot` 的八个网球机器人源仓库，使 GitHub
账号只保留一个网球机器人仓库。

## 删除范围

- `Chr0mium24/TennisBotCV`
- `Chr0mium24/TennisWeb`
- `Chr0mium24/CameraCalibLab`
- `Chr0mium24/BallTrajectoryLab`
- `Chr0mium24/BoardCameraConsole`
- `Chr0mium24/TennisBallDetectorLab`
- `Chr0mium24/TennisWebSim`
- `Chr0mium24/tenniscourt`

唯一保留仓库为 `Chr0mium24/TennisBot`。

## 实施计划

1. 核对八个源仓默认分支 HEAD 均可从 `TennisBot/main` 追溯。
2. 更新主仓文档，避免指向即将删除的仓库 URL。
3. 发布本记录并再次确认主仓远端状态。
4. 永久删除八个源仓库。
5. 确认账号中只剩一个网球机器人仓库，并重新归档主仓。

## 实际改动

- 已确认八个源仓最新默认分支提交均为 `TennisBot/main` 的祖先提交。
- 已取得 GitHub `delete_repo` 权限。
- 已更新并合并主仓文档。
- 已永久删除删除范围中列出的八个 GitHub 仓库。

## 验证过程与结果

- 删除前 `TennisBot/main` 已包含 2026 年 4–8 月的完整关联提交历史。
- `archive/projects/` 已保存八个源仓库的最终文件快照。
- 删除后重新查询 GitHub 仓库清单，网球机器人相关仓库只剩 `TennisBot`。
- 删除后通过 `TennisBot` Commit API 逐一读取八个源仓 HEAD，确认历史仍可访问。
- 本任务不执行功能或硬件验证。

## 遗留问题或后续事项

- 没有计划中的后续事项；本记录发布后重新归档 `TennisBot`。
- 已删除仓库的独立 URL、Issues、Stars 和仓库设置不可恢复。
