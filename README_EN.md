# Nanafey Assistant

[简体中文](./README.md) | [繁體中文](./README_TW.md) | **English** | [日本語](./README_JA.md) | [한국어](./README_KR.md)

<p align="center"><img src="tools/logo/Nanafey.svg" width="128" height="128" alt="Nanafey Assistant"></p>

A launcher and automation assistant for **Honkai: Nexus Anima** on Windows.

> Early development. Nanafey Assistant is a fork of
> [March7thAssistant](https://github.com/moesnow/March7thAssistant) that is being rebuilt for Nexus Anima.
> In-game automation tasks arrive after the game's official release.
>
> Translated from the Simplified Chinese README; if anything differs, the Chinese version takes precedence.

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
  miHoYo games on the account, Petit Planet included. Nexus Anima follows once it has a check-in event.
- The daily reset follows the game server (4:00 server time, shown in your PC's time).
- Scheduled runs, workflows (click / OCR / wait steps you build yourself), notifications, desktop twin,
  a screenshot hotkey with a gallery, and the screenshot / OCR tool inherited from March7thAssistant.
- Settings, help and the setup wizard in five languages (简体中文, 繁體中文, English, 日本語, 한국어).

## Download and use

1. Download `NanafeyAssistant_full.zip` (or `.7z`) from
   [Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases) and extract it to a folder.
2. Start `Nanafey Launcher.exe`. Autostart, scheduled runs and self-update are built around it, so don't
   open the other exe files in the folder directly.

- It asks for administrator rights, which HNAUnlocker needs.
- The programs aren't code-signed yet, so on first run Windows may say "Windows protected your PC".
  Once you're sure the file came from the Releases page above, click "More info" → "Run anyway".
- Every release so far is a pre-release. To get the next ones automatically, choose "Pre-release" next to
  "Settings → Updates → Update Source".
- How to use it and common questions are on the app's Help page.

## Planned

See [PLAN.md](PLAN.md) for milestones. In short:

- **Account switching** between saved game logins (waits for a reliable way to tell accounts apart).
- **Game data** once the game supports it on Miyoushe / HoYoLAB: daily note, data center, gacha log,
  redemption codes.
- **Automation tasks** for Nexus Anima after the official release.

Removed from the fork: every Honkai: Star Rail task and tool, cloud gaming, the Android (ADB) backend,
Epic launching, Docker and the Android app.

## Running from source

For development and testing. Requires Windows, Python 3.12–3.14 and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync --group dev
uv run python app.py          # GUI (asks for administrator rights)
uv run pytest tests/          # tests
```

To contribute, read [CONTRIBUTING.md](CONTRIBUTING.md); for translations, see [I18N.md](I18N.md) (both in
Chinese).

## License and credits

GPL-3.0. Built on March7thAssistant by moesnow and contributors; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for all upstream projects and licenses.

Unofficial tool, not affiliated with miHoYo / HoYoverse. Modifying the game process or automating the
game may violate the game's terms of service and put your account at risk.
