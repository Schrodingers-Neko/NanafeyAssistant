# Nanafey Assistant

A launcher and automation assistant for **Honkai: Nexus Anima** on Windows.

> Early development. Nanafey Assistant is a fork of
> [March7thAssistant](https://github.com/moesnow/March7thAssistant) that is being rebuilt for Nexus Anima.
> Game automation tasks arrive after the game's official release.

《崩坏：因缘精灵》的 Windows 启动器与助手，基于 March7thAssistant 分叉，目前处于早期开发阶段。

## What works today

- Launch the game, with scheduled runs, workflows (click / OCR / wait steps you build yourself),
  notifications, multiple accounts, desktop twin and the screenshot / OCR tool inherited from
  March7thAssistant.
- Settings, help and the setup wizard in five languages (简体中文, 繁體中文, English, 日本語, 한국어).

## Planned

See [PLAN.md](PLAN.md) for milestones. In short:

- **Nexus Anima integration:** game discovery, launching through
  [HNAUnlocker](https://github.com/Schrodingers-Neko/HNAUnlocker) (frame rate, field of view, anti-fade),
  account switching.
- **Home page** in the style of FufuLauncher: background, banners and announcements.
- **Download, update and repair**, and HoYoLAB / Miyoushe features (check-in, gacha log) once the game supports them.
- **Automation tasks** for Nexus Anima after the official release.

Removed from the fork: every Honkai: Star Rail task and tool, cloud gaming, the Android (ADB) backend,
Epic launching, Docker and the Android app.

## Running from source

Requires Windows, Python 3.12–3.14 and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync --group dev
uv run python app.py          # GUI (asks for administrator rights)
uv run pytest tests/          # tests
```

## License and credits

GPL-3.0. Built on March7thAssistant by moesnow and contributors; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for all upstream projects and licenses.

Unofficial tool, not affiliated with miHoYo / HoYoverse. Modifying the game process or automating the
game may violate the game's terms of service and put your account at risk.
