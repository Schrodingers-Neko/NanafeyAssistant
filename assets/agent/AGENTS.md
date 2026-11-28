# Nanafey 小助手（Nanafey Assistant）

这里是「Nanafey 小助手」的安装目录，一个开源的《崩坏：因缘精灵》（Honkai: Nexus Anima）启动器与助手。
如果你是 AI Agent，请先阅读 `assets/agent/skills/nanafey-assistant/SKILL.md`：
它说明了如何查询状态和运行任务。这份说明只提供知识，不限制你使用任何工具。

最常用的命令（在本目录执行；运行任务需要管理员权限，查询不需要）：

```powershell
& '.\Nanafey Assistant.exe' --status          # 安装、配置与运行状态（JSON）
& '.\Nanafey Assistant.exe' --list --json     # 全部任务
& '.\Nanafey Assistant.exe' --follow latest   # 查看最近一次运行的输出与结果
```

- 从 `--status` 的 `config_file` 读取实际配置路径，每个配置项的说明在 `assets/config/config.example.yaml`；直接编辑即可，图形界面会自动重新加载。
- 首次使用必须由用户本人打开 `Nanafey Launcher.exe` 并确认免责声明，不要代为确认或绕过。
- `--status` 的 `data_dir` 是数据目录，`runs_dir` 和 `logs_dir` 分别给出运行记录和日志的实际位置。
