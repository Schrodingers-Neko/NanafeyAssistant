# Nanafey Assistant

**简体中文** | [繁體中文](./README_TW.md) | [English](./README_EN.md) | [日本語](./README_JA.md) | [한국어](./README_KR.md)

<p align="center"><img src="tools/logo/Nanafey.svg" width="128" height="128" alt="Nanafey Assistant"></p>

《崩坏：因缘精灵》的 Windows 启动器与自动化助手。

> 早期开发中。Nanafey Assistant 分叉自 [March7thAssistant](https://github.com/moesnow/March7thAssistant)，正在为《崩坏：因缘精灵》重新打造。游戏内的自动化任务会在游戏正式上线后加入。

## 现在可以使用

- **主页**：参考 FufuLauncher 的风格，显示游戏官方背景（也可以换成自己的图片、轮播或视频）、横幅和公告。主页按钮跟随游戏状态：安装、更新、启动或结束游戏；用其他方式打开的游戏也能识别。
- **游戏文件**：找到已安装的客户端，从官方服务器安装、更新、预下载和修复游戏。
- **[HNAUnlocker](https://github.com/Schrodingers-Neko/HNAUnlocker)**（帧率、视场角、反虚化）：安装、更新和卸载官方发布版，通过它启动游戏或附加到正在运行的游戏，修改设置后立即生效。第一次使用前需要你确认一次风险说明。
- **米游社 / HoYoLAB 登录**（扫码、短信验证码、密码），并为账号下的米哈游游戏自动**每日签到**，包括星布谷地。《崩坏：因缘精灵》开放签到活动后也会加入。
- 每日刷新跟随游戏服务器（服务器时间 4:00，按你电脑的时间显示）。
- 定时运行、流程编排（自己搭建点击 / 文字识别 / 等待步骤）、消息推送、桌面分身、截图快捷键和截图库，以及继承自 March7thAssistant 的截图 / 文字识别工具。
- 设置、帮助和设置向导支持五种语言（简体中文、繁體中文、English、日本語、한국어）。

## 下载和使用

1. 从 [Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases) 下载 `NanafeyAssistant_full.zip`（或 `.7z`），解压到一个文件夹。
2. 运行 `Nanafey Launcher.exe`。开机自启、定时运行和自动更新都依靠它，请不要直接打开文件夹里的其他 exe。

- 程序会请求管理员权限，HNAUnlocker 需要它。
- 程序暂未进行代码签名，第一次运行时 Windows 可能提示「Windows 已保护你的电脑」。确认文件来自上面的 Releases 页面后，点击「更多信息」→「仍要运行」。
- 目前发布的都是预览版。想自动收到之后的预览版，在「设置 → 更新 → 更新源」右侧选择「预览版」。
- 使用方法和常见问题都在程序的「帮助」页面。

## 计划

里程碑见 [PLAN.md](PLAN.md)（英文）。简单来说：

- **账号切换**：在保存的游戏登录之间切换（需要先找到可靠区分账号的方法）。
- **游戏数据**：等米游社 / HoYoLAB 支持本游戏后，加入实时便笺、数据中心、抽卡记录和兑换码。
- **自动化任务**：游戏正式上线后加入。

已从分叉中移除：《崩坏：星穹铁道》的全部任务和工具、云游戏、安卓（ADB）后端、Epic 启动、Docker 和安卓应用。

## 从源码运行

仅用于开发和测试。需要 Windows、Python 3.12–3.14 和 [uv](https://docs.astral.sh/uv/)。

```powershell
uv sync --group dev
uv run python app.py          # 图形界面（会请求管理员权限）
uv run pytest tests/          # 测试
```

参与开发请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，翻译相关的约定见 [I18N.md](I18N.md)。

## 许可与致谢

GPL-3.0。基于 moesnow 及贡献者的 March7thAssistant；所有上游项目及其许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

非官方工具，与米哈游 / HoYoverse 无关。修改游戏进程或自动操作游戏可能违反游戏的服务条款，并给你的账号带来风险。
