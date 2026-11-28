---
name: nanafey-assistant
description: "操作「Nanafey 小助手 / Nanafey Assistant」（崩坏：因缘精灵 Honkai: Nexus Anima 的 Windows 启动器与助手）：查询状态、列出任务和流程、启动游戏、运行流程编排、查看运行记录。用户提到 Nanafey、因缘精灵或 Nexus Anima 的启动与自动化时使用。"
license: GPL-3.0
---

# Nanafey 小助手（Nanafey Assistant）

Nanafey 小助手是《崩坏：因缘精灵》（Honkai: Nexus Anima）的 Windows 启动器与助手，基于 March7thAssistant 分叉，目前处于早期开发阶段。游戏的自动化任务会在正式上线后加入。

## 入口

安装目录里有 `Nanafey Launcher.exe`（图形界面）和 `Nanafey Assistant.exe`（命令行，需要管理员权限）。查询类命令不需要管理员权限。

| 命令 | 作用 |
|---|---|
| `--status --json` | 安装、配置和运行状态 |
| `--list --json` | 可运行的任务 |
| `--list-workflows --json` | 已创建的流程 |
| `game` | 启动游戏 |
| `routine` | 运行日常（游戏任务上线前为空） |
| `--workflow-name "流程名称"` | 运行一个流程 |

## 退出码

| 码 | 含义 | 处理 |
|---|---|---|
| 0 | 成功 | |
| 1 | 失败 | 查看运行记录 |
| 2 | 参数错误 | 检查命令 |
| 3 | 首次使用尚未确认 | 请用户**本人**打开 `Nanafey Launcher.exe` 阅读并确认免责声明，不要代为确认 |
| 4 | 已有任务在运行 | 等待其结束 |
| 5 | 未获得管理员权限 | 请用户在 UAC 中确认 |
| 6 | 任务被停止 | |

## 由用户决定的事

- 首次使用的免责声明必须由用户本人确认。
- 修改游戏进程（帧率、视场角等）或自动操作游戏可能违反游戏的用户协议，开启前请向用户说明风险。
