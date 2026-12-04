# Third-Party Notices

Nanafey Assistant is licensed under the GNU General Public License v3.0 (see [LICENSE](LICENSE)).
It builds on the projects below. Each keeps its own license and copyright.

## Base project

### March7thAssistant

- Source: https://github.com/moesnow/March7thAssistant
- License: GPL-3.0
- Copyright: moesnow and the March7thAssistant contributors
- Use: Nanafey Assistant is a fork of March7thAssistant and keeps its git history. The GUI shell,
  engine, utilities, localization toolchain, updater and build scripts come from it.

## Programs Nanafey installs

### HNAUnlocker

- Source: https://github.com/Schrodingers-Neko/HNAUnlocker
- License: GPL-3.0-only
- Derived from: [L1angYun/HSRUnlocker](https://github.com/L1angYun/HSRUnlocker) (GPL-3.0)
- Use: a separate program (`HNAUnlocker.exe`) started by the launcher through its command line. It
  isn't included in Nanafey's package: when the user asks, Nanafey downloads HNAUnlocker's official
  installer from its GitHub release, checks the published SHA-256, and runs it. The installer carries
  HNAUnlocker's own license and notices.

## Reference and ported code

### FufuLauncher

- Source: https://github.com/CodeCubist/FufuLauncher
- License: MIT
- Copyright (c) 2025 Dev. CodeCubist; FufuLauncher Development Team
- Use: design reference. Logic ported from its C# sources is marked in the file header with this
  notice:

  > Portions ported from FufuLauncher, Copyright (c) 2025 Dev. CodeCubist, licensed under the MIT
  > License.

### genshin.py

- Source: https://github.com/thesadru/genshin.py
- License: MIT (copyright notice in the project's LICENSE file)
- Use: reference only, not a dependency. The HoYoLAB daily check-in endpoints and activity ids for the
  games other than Genshin Impact (`module/hoyo/checkin.py`) come from it, and the captcha flow
  (`module/hoyo/captcha.py`) follows the same approach. It was first planned as the library for
  HoYoLAB / Miyoushe; sign-in, profile, roles, auth tickets and check-in are instead a small
  `requests`-based port of FufuLauncher's C# (`module/hoyo/`), which avoids genshin.py's async stack
  (aiohttp, pydantic).

## Removed from the fork

March7thAssistant bundled these HSR-specific tools. Nanafey Assistant no longer ships them:
[Genshin_StarRail_fps_unlocker](https://github.com/winTEuser/Genshin_StarRail_fps_unlocker) (MIT),
[Auto_Simulated_Universe](https://github.com/CHNZYX/Auto_Simulated_Universe) (AGPL-3.0) and
[Fhoe-Rail](https://github.com/linruowuyin/Fhoe-Rail) (GPL-3.0).

March7thAssistant's March 7th / Evernight character art (HoYoverse characters), its logo and its
donation images were also removed; the images now in `assets/app/images` and `assets/logo` are
neutral placeholders until Nanafey has its own art.

## Python dependencies

Packages listed in `pyproject.toml` and `uv.lock` (including PySide6, PySide6-Fluent-Widgets,
OpenCV, ONNX Runtime and RapidOCR) are distributed under their own licenses. Release packages carry
their license files in the `licenses` folder, one folder per package, with an index (`licenses/README.md`)
of every package inside the programs: its version, license and home page, also for the few that ship
no license file. It includes Python itself (PSF) and PyInstaller, whose bootloader is in each program
(GPL-2.0-or-later with the bootloader exception). `python -m tools.licenses <folder>` rebuilds it.

Qt for Python (PySide6, Shiboken6) is used under the LGPL-3.0. Its source is at
https://code.qt.io/cgit/pyside/pyside-setup.git/, and the Qt libraries are separate DLLs in the
package that can be replaced.
