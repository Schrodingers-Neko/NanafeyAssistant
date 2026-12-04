# Nanafey Assistant

A launcher and automation assistant for **Honkai: Nexus Anima** on Windows.

> Early development. Nanafey Assistant is a fork of
> [March7thAssistant](https://github.com/moesnow/March7thAssistant) that is being rebuilt for Nexus Anima.
> Game automation tasks arrive after the game's official release.

《崩坏：因缘精灵》的 Windows 启动器与助手，基于 March7thAssistant 分叉，目前处于早期开发阶段。

## What works today

- **Home page** in the style of FufuLauncher: the game's official background (or your own picture,
  slideshow or video), banners and announcements. Its button follows the game: install, update,
  start or end the game, also for a game opened another way.
- **Game files:** finds installed clients, installs, updates, pre-downloads and repairs the game from
  the official servers.
- **[HNAUnlocker](https://github.com/Schrodingers-Neko/HNAUnlocker)** (frame rate, field of view,
  anti-fade): installs, updates and uninstalls the official release, launches the game through it or
  attaches to a running game, and applies setting changes at once. It is used only after you confirm
  its risks once.
- **Miyoushe / HoYoLAB sign-in** (QR code, SMS code, password) and automatic **daily check-in** for the
  miHoYo games on the account (Nexus Anima once it has a check-in event).
- The daily reset follows the game server (4:00 server time, shown in your PC's time).
- Scheduled runs, workflows (click / OCR / wait steps you build yourself), notifications, desktop twin,
  a screenshot hotkey with a gallery, and the screenshot / OCR tool inherited from March7thAssistant.
- Settings, help and the setup wizard in five languages (简体中文, 繁體中文, English, 日本語, 한국어).

## Planned

See [PLAN.md](PLAN.md) for milestones. In short:

- **Account switching** between saved game logins (waits for a reliable way to tell accounts apart).
- **Game data** once the game supports it on Miyoushe / HoYoLAB: daily note, data center, gacha log,
  redemption codes.
- **Automation tasks** for Nexus Anima after the official release.

Removed from the fork: every Honkai: Star Rail task and tool, cloud gaming, the Android (ADB) backend,
Epic launching, Docker and the Android app.

## Running from source

For development and testing. To use Nanafey Assistant, download the packaged build from
[Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases) and start
`Nanafey Launcher.exe`: autostart, scheduled runs and self-update are built around it.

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
