# Nanafey Assistant — Build Plan

An all-in-one launcher and assistant for **Honkai: Nexus Anima** (`NexusAnima.exe`), forked from
March7thAssistant (M7A), with HNAUnlocker as a separate program (installed from its official release) and selected FufuLauncher
features re-implemented without any injection.

## Decisions (2026-11-28)

| Topic | Decision |
|---|---|
| Game | Nexus Anima only. Exception (2026-12-01): daily check-ins through Miyoushe / HoYoLAB may cover the user's other miHoYo games too, chosen per sign-in, as in Fufu |
| Base | Fork of M7A (Python 3.12–3.14, PySide6 + PySide6-Fluent-Widgets), kept with git history |
| License | GPL-3.0 for the whole launcher |
| FPS / FOV / anti-fade | HNAUnlocker.exe as a separate program, driven through its command line; Nanafey installs the official release on request instead of bundling it |
| Fufu features | Re-implemented in Python, with genshin.py (MIT) for HoYoLAB/Miyoushe and Fufu's C# as the reference for gaps |
| Design | Fufu-style: image background, translucent cards, banner/announcement home, built on Fluent Widgets |
| Feature order | Basic features first; HoYoLAB/Miyoushe-dependent features are placeholders until the official release |
| Automation | M7A's engine, with Nexus Anima tasks written fresh after the official release |

### Out of scope

- Anything that needs injection: Fufu's injection module, Yae achievement export, Backpack, the DLL
  plugin store and plugin settings.
- Auto-clicker.
- M7A's Android app, Docker image, cloud gaming, Epic and ADB support, and the website.
- HSR task content and HSR third-party submodules.

## Architecture

```
Nanafey Assistant (Python, GPL-3.0, runs elevated)
├─ app/        M7A GUI shell, restyled: Home, Accounts (with sign-ins and check-in), Gacha*, Game data*,
│              Tasks**, Run log**, Workflow**, Toolbox, Help, Settings
├─ module/     M7A engine: config, localization (gettext .po), notifications, scheduler, workflow,
│              self-update, screen/input/OCR, accounts, gacha
│              + new: hna/ (game discovery, launch, HNAUnlocker setup and attach, announcements and
│                banners in content.py, sophon/ for install, update, pre-download and repair),
│                hoyo/ (Miyoushe / HoYoLAB sign-in, captcha and check-in, ported from Fufu's C#),
│                game_day.py (the daily reset from the server), consent.py (one-time risk confirmations)
├─ tasks/      task framework, daily_checkin; Nexus Anima tasks added in M7
└─ HNAUnlocker (installed separately from its official Setup.exe, GPL-3.0)
        ▲
        └── launched with: [--headless] --launch|--attach --game <path> --fps N --fov D
                           --anti-fade on|off [--status-file <path>] [--timeout S]
                           (window mode: --exit-with-game on|off --minimized) -- <game args>
            stopped with:  --stop   (restores the game; exit codes 0 stopped, 5 restore failed, 9 not running)

*  placeholder until Nexus Anima supports HoYoLAB/Miyoushe
** hidden until M7 (automation)
```

**Elevation.** HNAUnlocker requires administrator rights, so a game it launches runs elevated.
Windows blocks input from a non-elevated process into an elevated window, so the launcher must also
run elevated for automation to work. M7A already handles this (`utils/admin.py`, UAC-free start
through `utils/uac_free.py`). Keep that model.

## Remaining work (plan of 2026-12-02)

Everything that can be built before the official release is in (daily check-ins since 2026-12-02; only the
forum check-in, 米游币, is left in Phase B). What's left, in the recommended order. Each phase lands with tests before the next starts.

**Phase A — Prove what's built (short, needs the user).** Much of M4–M6 has only run against fakes or from
source. Before adding features:
1. **A packaged build on this PC** (`build.py`, all three exes) and a smoke checklist run from it: the launcher
   starts elevated, Home loads, the game starts through HNAUnlocker, the WebView2 sign-in window opens from
   the elevated launcher (`--oauth-window`), OCR loads, the updater runs. Fix whatever only breaks frozen.

   **Built and checked 2026-12-02** (the release workflow's steps run by hand; PyInstaller 6.22.3, 555 MB
   unpacked). Its own `userdata` beside the exes, so nothing touched the source checkout's data.
   - [x] All three exes build; the package assembles like the workflow does. The specs no longer ask for
     Selenium (unused since M1; PyInstaller reported every one as missing).
   - [x] `m7a.exe --status` / `--list`: frozen, finds the game install, lists `daily_checkin`.
   - [x] Launcher starts elevated (one UAC prompt), writes the default config, Home fetches its news; no
     errors in its logs.
   - [x] The Google sign-in window opens from the frozen launcher and closes on cancel in about 1 s. Found:
     every window left its WebView2 folder in `%TEMP%` (12–35 MB each; WebView2's crash-report helper still
     held a file when pywebview deleted it). Fixed: a folder per window under
     `%TEMP%\NanafeyAssistant-signin`, removed with retries after the answer is sent, leftovers cleared by the
     next window.
   - [x] Updater starts frozen (`--mode cleanup-backup`); a real update waits for a published release.
   - [x] OCR models and both engines (OpenVINO, ONNX Runtime) are in the package; running OCR needs the game
     (automation, Phase E).
   - [ ] The game starting through HNAUnlocker from the packaged launcher: part of the live trials below.
   - [x] Phase C: the agent entry is now `nanafey.exe` and the Help docs describe Nanafey (2026-12-02).
     Rebuilt the same day from `8417228b`: `nanafey.exe` replaces `m7a.exe`, 556 MB; `--status` / `--list`
     work frozen and read M7A's `auto_update` key as the accepted disclaimer.
2. **Live trials with the user**, one sitting, from `dist\NanafeyAssistant\Nanafey Launcher.exe` (its own
   `userdata`, log level DEBUG; logs in `userdata\logs`). PC checked 2026-12-02: CN client 0.75.0 installed,
   HNAUnlocker installed, WebView2 158. Not part of this: a real 17 GB fresh install (optional, needs the
   disk space) and an update between two versions (only possible at the next game version).
   - [x] **Start:** one UAC prompt; Home loads its news; the config now says `disclaimer_accepted: true`
     (migrated) and no disclaimer appears. Passed 2026-12-02.
   - [x] **Game through HNAUnlocker:** Home → 开始游戏; the game opens with the HNAUnlocker settings applied
     (60 FPS, anti-fade); Home shows it running; closing the game ends the session cleanly. Passed
     2026-12-02 (HNAUnlocker 0.5.0 `applied`; ending the game from Nanafey left `game-exited`, final, exit 0).
   - [x] **Attach:** start the game from HoYoPlay instead; Nanafey applies HNAUnlocker by itself
     (`hnaunlocker_auto_attach`), and Home says it's applied. Passed 2026-12-02; changing the FPS cap to 120
     in Settings reached the running game at once (the game kept resetting it; HNAUnlocker restored it).
   - [x] **Screenshot hotkey:** Settings → 快捷键 → turn on 游戏截图; F12 in the game saves a picture to
     「图片\Nanafey Assistant」 and it shows in 工具箱 → 截图库. Passed 2026-12-02 (3 pictures).
   - [x] **Miyoushe SMS sign-in** (the user's phone): Accounts → 米游社登录 → phone code; the sign-in row shows
     the avatar (and frame, if worn), nickname and the Nexus Anima character it found. Second try
     2026-12-02 (rebuilt package) signed in and saved the passport; no captcha was asked this time. The
     web-token step got the expected -464 and the web QR route took over (that refusal is no longer logged
     as a warning). The sign-in row showed the avatar, nickname and character. Passed 2026-12-02.
   - [ ] **Geetest captcha** in the browser, whichever sign-in asks first (sending the SMS code may).
     First try 2026-12-02 failed: sending the code asked for a captcha, the user solved it in the browser,
     and the dialog still said it failed. Nothing was logged, so the cause isn't known. Since then: every
     failed Miyoushe/HoYoLAB request logs its step, retcode and the server's message (never the number, a
     code or a token); the captcha logs how the page ended (solved / page error / no result / timeout);
     the dialog names that reason; and a server that keeps asking after solved captchas is stopped after
     3 rounds with a message. Retry and read `userdata\logs\<date>.log`. The one difference from
     FufuLauncher's working flow: it also sends `x-rpc-device_fp` (from `getFp`, with a simulated Android
     device profile); if the log shows the server refusing solved captchas, that's the next thing to look at.
   - [x] **Check-in now** on the signed-in account, only with the user's go-ahead at the time (it really
     checks in): results show per game, and a second press says already checked in. 2026-12-02, with the
     user's go-ahead: 6 characters in 4 games (崩坏3 ×3, 原神, 星穹铁道, 绝区零) got today's reward. Records
     checked 2026-12-03 (Beijing day 12-04): the journal shows 原神, 星穹铁道 and 绝区零 as already checked in,
     which counts as success; 崩坏3 had been unticked by the user, so it wasn't tried. Consistent. The user then asked to pick *characters*, not only games: 每日签到设置 now lists
     each character under its game (UID masked); a fully ticked game is saved as the game (characters found
     later included), otherwise the ticked characters one by one (`checkin.role_key`); old per-game choices
     still work.
     Also found: a QR status check under way when switching to SMS made the hidden QR page refresh its code
     every 2 minutes after the dialog closed (fixed: a hidden page never makes a new code; closing on
     success stops the pages too), and expected refusals (-464, QR expiry) are no longer logged as warnings.
     Crash found 2026-12-02 22:20 (access violation, `crash.log`): saving 每日签到设置 re-renders the sign-in rows
     while the dialog, opened from inside a row's own menu click, still held that row on the stack. The
     section now runs its rows' clicks from a zero-delay timer of its own, after the click returns (a queued
     connection was tried first and made the test suite crash now and then). Also: closing the sign-in
     dialog drops a captcha answer that arrives afterwards, and the captcha's worker no longer reads a Qt
     object off the GUI thread. The same log showed a re-render writing `daily_checkin_auto` back to the
     config: the section now sets its 每天自动签到 switch with the switch's signals blocked (2026-12-03), and a
     regression test covers opening the settings from a row and re-rendering while it's open.
     A second access violation, found 2026-12-03 from Windows crash dumps of the test suite (a timer event
     sent to a freed object): Python collected reference cycles on background threads, so a window, dialog
     or model without a parent could be destroyed there and Qt couldn't stop its timers. The app now turns
     automatic collection off and collects on the GUI thread (`app/common/collector.py`); the tests do the
     same between tests (`tests/conftest.py`).
   - [ ] **HoYoLAB** password + email code, and Google / Apple, only if the user has a HoYoverse account.
   - [ ] **Built after the last package** (2026-12-03; rebuild first): the risk dialog when 启用 HNAUnlocker is
     switched on and on the first 开始游戏; 卸载 on the HNAUnlocker program card (with the game running, so
     HNAUnlocker restores it first), the grey settings and Home's 未安装 · 点击安装 afterwards, then installing
     again restores the settings; Home's label while it installs or uninstalls; the daily reset shown in
     Settings (国服 4:00, 本地 15:00 on this PC) and in the account's 更多设置.
3. Write down what failed and fix it before Phase B (the captcha, above); the user's requests from the
   trials (2026-12-02), to do after them:
   - [x] **HNAUnlocker settings in two groups** (2026-12-03, Settings → 游戏与启动): the game settings (frame
     rate, field of view, anti-fade) stay in 启用 HNAUnlocker's drop-down; HNAUnlocker itself (the program
     card with install / update / uninstall, run in the background, attach to an open game, close with the
     game) is a new 「HNAUnlocker」 group below it. The main switch still greys both.
   - [x] **Say that it attaches** (2026-12-03): the main switch is now 启用 HNAUnlocker, the master switch for
     every HNAUnlocker feature. Its description says it also attaches to a game opened another way (turned
     off below it, `hnaunlocker_auto_attach`), its sub-settings grey out while it's off, and turning it off
     asks a running HNAUnlocker to restore the game and exit (`--stop`). Home has a stop button next to
     结束游戏 while HNAUnlocker is attached; it turns the switch off, and the label then reads
     HNAUnlocker 未启用 · 点击前往设置. Turning it back on during the same game offers 点击应用 but doesn't
     attach by itself.
   - [x] **Confirm the risks once** (2026-12-03): before HNAUnlocker first touches the game, the user confirms
     a plain-language risk dialog (`app/tools/risk_consent.py`, kept in `hnaunlocker_risk_accepted`, global
     for all accounts; `module/consent.py` lists the risks). It's asked when 启用 HNAUnlocker is switched on,
     before installing, on Home's 启动游戏, and from the Home label HNAUnlocker 待确认 · 点击确认 (shown while
     HNAUnlocker is on and installed but unconfirmed). "不启用" turns the switch off. Scheduled runs and the
     command line never ask: until it's confirmed they start the game directly and log why.
     `unlocker.active()` (on and confirmed) gates launching, attaching and live changes. Tests fail at once
     on an unexpected confirmation instead of hanging (`risk_answers` in `tests/test_app/conftest.py`).
   - [x] **Uninstall HNAUnlocker** (2026-12-03): the program card has 卸载 (shown while installed). It asks
     first, asks a running HNAUnlocker to restore the game and exit (`--stop`, never killed; gives up after
     30 s), runs HNAUnlocker's own uninstaller silently (`unins000.exe /VERYSILENT`, from the registry's
     `UninstallString`) and waits until the program is gone. While HNAUnlocker isn't installed, 启用
     HNAUnlocker and everything under it is grey and nothing uses it; the switch keeps its value, so
     reinstalling brings back what was there. Home shows 未安装 · 点击安装 whether it's switched on or off.
     Start Game and attaching wait while it installs or uninstalls. HNAUnlocker's own settings are left to
     its uninstaller. Only the installed copy is used now: the custom `hnaunlocker_path` setting is gone
     (an old value is dropped on load). Not yet run against the real uninstaller.
   - [x] **Daily reset from the server** (2026-12-03): the hour pickers (Settings 游戏刷新时间, the setup
     wizard, the account's 更多设置) are gone. Every server resets at 4:00 its own time (`module/game_day.py`:
     国服 / 亚服 / 港澳台服 UTC+8, 美服 UTC-5, 欧服 UTC+1), converted to this PC's time for the current date
     (rounded up to a whole hour for half-hour time zones). `refresh_hour` is now worked out, not stored:
     the bound account's server, else the game server setting. 国际服 regions: picked on the account, else
     read from its HoYoLAB role (`os_usa` → 美服 …; HNA's own global region names aren't known yet, it only
     has a CN test server), else Settings → 国际服服务器 (`game_region`), else the region nearest this PC's
     time zone. Check-ins keep their own day (Beijing midnight).
   - [x] **Taskbar and shortcut icon** (2026-12-03): after `March7th.ico` was renamed the taskbar showed a
     blank page, because Explorer keeps its saved shortcut for a taskbar ID and the ID only followed the icon's
     bytes. The ID now also follows the icon path, the relaunch command and the display name
     (`app/common/window_icon.py`), so any change gets a fresh shortcut.
   - [x] **A flaky test was a real race** (2026-12-03):
     `test_data_migration.py::test_status_entry_concurrent_and_second_launch` failed about 1 run in 8 under
     load. Two processes starting at once (the launcher and a scheduled run, say): while one replaced
     `migration.json`, the other was reading it, Windows refused the replace (`WinError 5`) and the first
     process fell back to the old data location for that run. Writes now retry for up to 2 s while a reader
     holds the file (`utils/data_files.replace`); 0 failures in 40 runs under the same load.
   - [x] **Screenshot notification** (2026-12-03): the hotkey's tray notice 已保存截图 shows the file name
     and a thumbnail as its icon; clicking it opens the 截图库 with the new picture. Every tray notice now
     goes through `show_tray_message`, which records whose notice it is, so clicking another one (a run
     finished, an error) doesn't open the gallery.
   - [x] **CI tests hung for six hours** (2026-12-03): every Tests run since 2026-12-01 (`9950e8a8`, install
     the game) was cancelled at GitHub's 6-hour limit. A CI runner has no game, so Home's button became
     安装游戏, and `test_home.py::test_cached_content_shows_without_network` clicked it: the install dialog's
     `exec()` waited for a click forever (it passed here because this PC has the game). That test and two in
     `test_game_monitor.py` now set their own game folder (a full run with the default game path hidden
     finds no other test that needs this PC's game). In tests, a modal dialog still open after 30 s is
     closed and the test fails naming it (`tests/conftest.py`), and the job stops after 30 minutes.
   - [x] **Nanafey's own log:** it is written (the file's modified time looked stale); what was missing was
     any sign-in logging, added 2026-12-02 (see the captcha item above).
   - [x] **Sign-in prompts name HoYoLAB** (2026-12-02): the account switcher, the empty Accounts page and
     the link menu said only 扫码登录米游社; they now say 登录米游社 / HoYoLAB and what each server uses.
   - [x] **A lapsed sign-in no longer stops check-ins silently** (2026-12-03): the automatic check-in
     (once a day) and every full run report it in their notification; the sidebar avatar carries a "!"
     mark (yellow: a sign-in lapsed; red: today's check-in didn't finish) that the switcher explains. The
     blue 米 mark on linked avatars is gone.
   - [x] **Accounts page, planned again** (user request 2026-12-03): the page scrolls as a whole. On top,
     「米游社 / HoYoLAB」 with the 每天自动签到 switch (moved out of the check-in settings dialog) and the
     sign-in button; each sign-in is a full-width card with today's check-in, 立即签到, 签到设置, refresh and
     "…", and the Nexus Anima characters it found, each with 添加为游戏账号. A lapsed sign-in has a warning
     outline and only 重新登录. Below, 「游戏账号」 with the rotation switch beside its heading, the list on the
     left and the detail (no longer its own scroll area) on the right. The welcome page shows only when
     there's neither a game account nor a sign-in; signed in without game accounts, the lower half says how
     to get one. The header's subtitle is gone.

**Phase B — Automated daily check-ins (M5 step 4, the main pre-release feature).** Steps 1–4 done for the
per-game rewards (2026-12-02, see M5 step 4); the forum check-in (米游币) is left, and needs a way to test it.
1. **Spike S9** with the user's Miyoushe sign-in: forum 打卡 for Nexus Anima (gid 9) and one other game;
   one `event/luna` game reward (e.g. Star Rail); what each needs (DS salt, `x-rpc-device_fp` from `getFp`,
   captcha answers). HoYoLAB: the Genshin check-in only if the user has a HoYoLAB account. Record act ids
   and answers in the table. Stop the spike at the first captcha: it decides how unattended runs report.
2. **Library** `module/hoyo/checkin.py` (no Qt): community tasks (打卡, browse, like, share, coin total) and
   per-game rewards (list of supported games with act ids; status, sign, already-signed = success), using
   `session.refresh` first. Pacing between requests; a captcha or risk answer becomes a per-item result,
   never an exception that stops the rest.
3. **Task** `daily_checkin`: every sign-in in turn, its chosen games, one merged notification and a run-history
   entry; available on its own, in the run-all chain and in schedules. Unattended runs never wait on a captcha:
   that item is reported as "open Nanafey and check in by hand".
4. **UI** on the Accounts page, per sign-in: which games and which community tasks, "check in now" (where a
   captcha opens the browser page as in sign-in), today's results. Replaces the check-in placeholder.

**Phase C — Polish (small items, any order).** Done 2026-12-02.
- [x] Light theme: walked every page (screenshots in both themes). Nothing unreadable; fixed what the walk
  turned up instead: the 任务 page was blank (now says tasks come with the official release), 流程编排's
  title used M7A's thin 33 px style, and its sample workflows were Star Rail's (removed; the page starts
  users on a blank workflow until M7 brings Nexus Anima samples). Light text over a bright custom Home
  image still depends on the image (the glass panels' tint covers the panels, not the art).
- [x] Home background slideshow: Settings → Appearance → 主页背景 → 更换 → 选择文件夹轮播. Every 5 minutes,
  starting at a random picture; rescans the folder each step, skips unreadable pictures, and falls back to
  the official art when the folder empties.
- [x] Miyoushe avatar frame (pendant): downloaded and cached like the avatar; drawn on the account
  switcher and the Accounts page sign-in rows (the photo fills the middle 3/4, as on Miyoushe).
- [x] 游戏数据 page (sidebar, after 抽卡记录): 实时便笺, 数据中心 and 养成计算器 cards marked 即将推出
  (M5 step 2, M6). Each becomes its own page once its data source exists.

**Phase D — Alpha release (M8, needs the user's OK to publish).**
1. [x] Dependencies' license files (2026-12-04): `tools/licenses.py` follows the runtime dependencies in
   `pyproject.toml` (extras and markers, transitively), copies each package's own license files into
   `licenses/<name>-<version>/` in the package and writes `licenses/README.md` (package, version, license,
   home page), with Python and PyInstaller's bootloader too; the release workflow runs it after assembling.
   101 packages, 95 with license files; antlr4-python3-runtime, flatbuffers, MouseInfo, proxy_tools,
   PyGetWindow and rapidocr ship none in their wheels and are listed by license and home page.
   THIRD_PARTY_NOTICES points there and says how Qt (LGPL-3.0) is used.
2. Refresh the v0.1.0-alpha draft from current `main`: version, changelog, `SHA256SUMS.txt`, the update
   feed pointing at Nanafey's releases; CI release and test workflows green.
   - [x] Changelog rewritten for everything built since the first draft (2026-12-04; zh, en, ja, ko by
     hand, zh_TW generated). The release notes are the Chinese section (`build.py --task changelog`).
   - [x] Released as **v0.1.1-alpha** instead of moving the `v0.1.0-alpha` tag (2026-12-04, the user's
     call): v0.1.0-alpha stays an unpublished draft, listed in the changelog as an internal build.
   - [x] **Pre-releases are opt-in** (user's decision 2026-12-04, no users yet): `-alpha` / `-beta` / `-rc`
     tags are GitHub pre-releases, and only installs that choose 预览版 next to 「设置 → 更新 → 更新源」
     (`update_prerelease_enable`, default off) are offered them; the stable channel reads
     `/releases/latest`, which skips pre-releases. The choice was labelled 公测版 / Beta; it's now
     预览版 / Pre-release, and the Tutorial's update section explains it.
3. Publish only when the user says so. Code signing stays optional: the release workflow signs the four
   programs (Assistant, `nanafey.exe`, Launcher, Updater; SHA-256 with a timestamp) when the repository
   has the secrets `SIGNING_CERT_BASE64` (the .pfx, base64) and `SIGNING_CERT_PASSWORD`, and builds them
   unsigned otherwise. Needs a code-signing certificate (or SignPath's free open-source plan, as Fufu
   uses, which would replace that step with SignPath's action).

**Phase E — After the official release** (nothing to do before it):
- S4 / S7 again: the game's id on Miyoushe / HoYoLAB, ticket login (would replace the saved game login, M2
  step 6); global-server endpoints for HoYoPlay and Sophon (M4 open questions).
- The game's own check-in, daily note, data center, gacha history (S3), redemption codes (M5 step 5).
- A real update between two game versions (M4 step 4 end to end).
- Automation (M7): controller, tasks, templates, and turning on the task, run-log, workflow and schedule pages.
- Later, if wanted: FPS overlay (M6), version-to-version patch builds (M4).

## Milestones

### M0 — Fork and baseline

1. Bring M7A's history into this folder (it isn't empty, so use init and fetch rather than clone):
   `git init`, `git remote add upstream ../March7thAssistant`, fetch, then create `main` from the
   fork's current branch. Add `moesnow/March7thAssistant` as `m7a-origin` for picking up fixes later.
2. Confirm the baseline: install from `uv.lock`, run the app from source, and run the test suite.
   Record the pass count.
3. Keep `LICENSE` (GPL-3.0). Add `THIRD_PARTY_NOTICES.md` covering M7A (moesnow and contributors),
   HNAUnlocker (GPL-3.0, derived from L1angYun/HSRUnlocker), FufuLauncher (MIT; keep its copyright
   line for any ported logic), and genshin.py (MIT).

**Done when:** the forked app runs unchanged and the baseline tests pass.

**Baseline (2026-11-28, M7A main `c768bd75`, Python 3.14.5, Windows 11):** 6,387 passed, 10 skipped,
2 failed in 16.5 min. Both failures are inherited from M7A:
`tests/test_app/test_update_dialog.py::TestUpdateDialogScrollBackground::test_scroll_bg_matches_panel[light]`
and `[dark]` (the update dialog's scroll area is tinted, e.g. `#f8eef9` instead of `#ffffff`). They
are left as-is for now and re-checked after the M1 rebrand changes the theme. *Fixed 2026-12-02 (fd92fc3b):
the test read a high-DPI screenshot at logical coordinates and sampled the banner; the dialog was fine.*

### M1 — Strip HSR and rebrand

1. **Delete HSR content:**
   - `tasks/` HSR tasks (activity, challenge, daily, power, reward, weekly, character_export, touch,
     version), `tasks/game/starrailcontroller.py`, `tasks/base/genshin_starRail_fps_unlocker.py`.
     Review the rest of `tasks/base` and keep only generic framework pieces.
   - Submodules `3rdparty/Auto_Simulated_Universe`, `3rdparty/Fhoe-Rail`, and
     `3rdparty/Genshin_StarRail_fps_unlocker`; `module/config/asu_config.py` and `fhoe_config.py`.
   - `module/game/adb*.py`, `cloud.py`, `epic.py`; `module/automation/adb_input.py` and
     `cdp_input.py`; `app/tools/adb_service.py`, `desktop_twin.py` and the ADB setting cards.
   - `Android/`, `Dockerfile`, `docker-compose.yml`, `entrypoint.sh`, `website/`, the site files at
     the repo root (`index.html`, `CNAME`, `404.html`, sitemap, robots), and the Android, Docker and
     MirrorChyan workflows.
2. **Clean up config:** remove HSR keys from `assets/config/config.example.yaml`,
   `module/settings_registry.py`, `task_catalog.py`, `tool_catalog.py` and `content_pages.py`, then
   add a data migration so old keys don't crash on load.
3. **Clean up the GUI:** remove HSR-only pages and cards (power order, challenge config, station
   priority, cloud touch). Keep the shell, search, account switcher, overview cards, run log,
   workflow editor, schedule dialog, toolbox, help and settings, hiding the automation pages behind
   a flag until M7.
4. **Rebrand:**
   - Replace all March 7th / Evernight mascot art and theme assets (`app/common/mascot.py`,
     `evernight*.py`, `assets/app`, `assets/images`). These are HoYoverse characters, so Nanafey
     needs its own art.
   - Product name **Nanafey Assistant**; executables `Nanafey Launcher.exe` (GUI),
     `Nanafey Assistant.exe` (CLI) and `Nanafey Updater.exe`, matching M7A's split.
   - Update the icons, theme color, window titles, data/config folder names, autostart and
     registry entries, the update feed, and the `.po` msgids that mention March 7th.
5. **Prune tests:** delete HSR task tests and keep framework tests green.

**Done when:** the app starts as Nanafey; searching for `StarRail|hkrpg|星穹|三月七|March7th` only
hits attribution lines; all remaining tests pass.

**Status (2026-11-28, uncommitted):** steps 1–5 done, with these differences from the list above:
- Kept `tasks/game/starrailcontroller.py`, the game lifecycle in `tasks/game/__init__.py`, and the
  HSR game layer in `utils/game_search.py`, `utils/registry/*`, `utils/temporary_graphics.py` and
  `module/gacha`: they are the game integration that M2 rewrites for `NexusAnima.exe`.
- Task catalog, run plan, setup-wizard tasks and toolbox now hold no tasks; each table has a comment
  marking where Nexus Anima entries go (M7). The task page and full run still work, with nothing in them.
- Kept M7A's hidden anti-tamper check in `module/config/__init__.py` (a base64 `exec` on the
  `pylnk3` import line). It now quits the app if `assets/app/images/nanafey.jpg` is missing or its MD5
  isn't `cc1f99e9ca0cf0bc6f193de0e211e209`, and resets the disclaimer acceptance if
  `%ProgramData%\NanafeyAssistant\disclaimer` is missing. Replacing that image means updating the hash.
- Also removed: the donation (WeChat QR) button, the
  auto-dialog tool and hotkey, and the MirrorChyan/Docker/Android release workflows (only the test
  workflow remains; M8 adds a release workflow).
- Online services (telemetry, update checks, announcements, docs site, homepage, MirrorChyan) now go
  through `utils/brand.py` and stay off until Nanafey has its own; telemetry also defaults to off.
  Update checks and the About page homepage now point at
  https://github.com/Schrodingers-Neko/NanafeyAssistant; until the first release is published the
  check reports "up to date". M7A's GitHub API proxy (github.kotori.top) is no longer used;
  `brand.GITHUB_API_MIRROR` can name Nanafey's own proxy later.
- Windows identifiers renamed so Nanafey and M7A can run on the same PC (scheduled tasks, mutexes,
  notification app ID, credential target, data folders, AI-agent skill name).
- Character art, logo and icons replaced with neutral placeholders; real Nanafey art is still needed.
  The app icon is final since 2026-12-04: a trefoil knot with three sparkles on a hair-blue to mint tile
  (`assets/logo/README.md`); its source is `tools/logo/Nanafey.svg`, rebuilt with `python -m tools.logo`.
- Docs: Android/Docker/Termux/daily-training-table manuals deleted; HSR sections cut from Tutorial,
  FAQ and Background; new changelog. Tutorial, FAQ and Agent rewritten for Nanafey (2026-12-02).
- Leftovers cleaned up (2026-12-02): `NANAFEY_` environment variables, the `nanafey` gettext domain,
  `nanafey.exe` as the agent entry; the disclaimer acceptance moved from M7A's `auto_update` key to
  `disclaimer_accepted` (old configs migrate on load), and M7A's unread machine-wide disclaimer marker
  file is no longer written; the always-false touch path (`touch_720` checks, `TOUCH` step lists,
  `TouchProfileInputError`, the touch sample scenario) is gone.
- About 230 HSR-, cloud- or touch-specific tests were deleted along with the code. Some generic
  areas lost coverage because their tests used HSR data: per-account plan isolation, overview
  samples and shortcut defaults, setup-wizard task presets, and docs content checks. Re-add tests
  there when Nexus Anima tasks and docs exist.

### M2 — Nexus Anima integration

1. **Game discovery:** port HNAUnlocker's `GameInstallationDiscovery` (HYP registry keys, the
   launcher's `config.ini` `game_install_path`, uninstall entries, default path) into
   `module/hna/discovery.py`, plus a path-picker settings card.
2. **Launch through HNAUnlocker:** a Launch card on Home with FPS (10–240, default 60), FOV delta (−60 to +60),
   anti-fade and exit-with-game. These map to the command-line flags above, and custom game
   arguments go after `--`. Fall back to starting `NexusAnima.exe` directly when the unlocker is
   turned off.
3. **Ship HNAUnlocker:** ~~bundle it in `3rdparty/HNAUnlocker/`~~. Changed 2026-11-28: a copy that
   runs without HNAUnlocker's installer must carry the .NET 8 and Windows App runtimes (a
   self-contained build is 551 files / 245 MB, 68 MB compressed), and its own updater would install a
   second copy into Program Files. Instead, Settings → Game → "HNAUnlocker program" downloads the
   pinned official Setup.exe (`module/hna/setup.py`), checks its size and SHA-256, and runs it silently.
   The installer adds any missing runtimes, and HNAUnlocker keeps its own updater. Bump `RELEASE`
   when Nanafey needs a newer command line.
4. **Extend HNAUnlocker's command line as needed** (changes in the HNAUnlocker repo; the contract
   isn't frozen):
   - **Headless mode** (e.g. `--headless`): no window or tray; runs the session and exits with the
     game. The launcher becomes its only UI.
   - **Status channel** (e.g. `--status-file <path>` or a named pipe): small JSON with attached /
     applied FPS / FOV / anti-fade / error, so the launcher can show live status.
   - **Live changes and stop:** change settings or stop and restore a running session without
     relaunching (a second invocation forwarded to the running instance, as HNAUnlocker already does
     for options).
   - **Machine-readable exit codes and errors**, plus a `--version` / capabilities query so the
     launcher can handle older and newer unlocker builds.

   Keep the messages plain data (flags, JSON, exit codes) so the two stay clearly separate programs.
5. **Mobile UI toggle:** shown but disabled until the official release, matching HNAUnlocker.
6. **Multi-account switching:** reuse M7A's `module/accounts` (registry snapshot layers), pointed at
   Nexus Anima's `MIHOYOSDK_ADL_*` value (spike S2).

**Done when:** the launcher finds the game, launches it with unlocker settings, and switches between
saved accounts.

**Status (2026-11-28, uncommitted):** steps 1, 2 and 5 work; 3, 4 and 6 are open.
- Done: `module/hna/` (discovery ported from HNAUnlocker, HNAUnlocker launch with a 0.3.0+ version
  check, window lookup by process); `utils/game_search.py` and the setup wizard use it; settings page
  "Launch the game through HNAUnlocker" (FPS, FOV, anti-fade, close with game); config defaults and a
  migration that switches saved Star Rail game/launcher settings to Nexus Anima; HSR graphics,
  resolution, battle-detection and hotkey options default to off. Verified on a real install: the
  game launched through HNAUnlocker 0.3.0, which applied 120 FPS and anti-fade; the window title is
  `崩坏：因缘精灵`.
- The full run and game task now just launch and wait for the window (the HSR click-to-enter, login
  automation and screen recognition are gone; M7 adds Nexus Anima screen checks).
- Game update / pre-download tasks and the HoYoPlay launcher automation are hidden until M4.
- Step 3 done as an installer instead of a bundle: Settings shows the installed version and installs
  or updates the pinned release. The copy is found through HNAUnlocker's uninstall entry, so a custom
  install folder works. Pinned to HNAUnlocker 0.4.0. Not yet run end to end on a PC without HNAUnlocker.
- Step 4 done in HNAUnlocker 0.4.0 (`--version`, `--capabilities`, `--headless`, `--status-file`,
  `--timeout`, `--stop`, live value changes over a pipe, stable exit codes 0–9). Nanafey uses it when
  the installed copy is 0.4.0+ and "Run HNAUnlocker in the background" is on (default): no HNAUnlocker
  window, `--timeout` follows the start-game timeout, and the status file lives in the cache folder.
  If HNAUnlocker exits with an error before the game window appears, Nanafey logs the reason and starts
  the game directly once (or, for exit code 7 from an open HNAUnlocker window, hands the options to that
  window). Once the window is up it waits at most 60 s for the status file and logs what was applied;
  tasks continue either way. Older or unreadable versions get the 0.3.0 window-mode command line.
  Verified on the user's PC (2026-11-28): the game started from Nanafey through headless 0.4.0, with
  no HNAUnlocker window, and the log reported the applied settings. Live FPS / FOV / anti-fade changes
  from the settings page are sent to the running session (`app/content/hna_live.py`); `--stop` isn't used.
- Seen 2026-11-30: a headless 0.4.0 session lost access to the game's memory about 2.5 minutes in
  ("access denied", Win32 error 5, while reading the FPS cap; most likely the game's anti-cheat),
  couldn't fully restore its anti-fade hook, and quit with exit code 5 (`restore-incomplete`) while the
  game kept running. It was the first such entry in HNAUnlocker's whole log. Nanafey then sent setting
  changes nowhere without saying so. Now `UnlockerWatcher` notices a session ending with an error while
  the game runs and says so at once, and a setting change made while the game runs without HNAUnlocker
  explains why it can't apply (with HNAUnlocker's own reason). The access loss itself is HNAUnlocker's
  side; worth reporting to it if it happens again.
- HNAUnlocker 0.5.0 (2026-11-30, from `docs/hnaunlocker-handoff-access-lost.md`): reopens access once if
  it's lost, a non-final `degraded` state while patches remain (exit code 10 for forwarded changes),
  status format 2 (`leftover`, `adopted`, `restoreComplete`, structured errors), and a real `--attach`
  that takes over its own leftover patches and forwards a second request instead of refusing it.
  Nanafey pins 0.5.1 since 2026-12-03 (only the Chinese feature name changed, 防止角色淡出 → 反虚化; the
  command line and status file are 0.5.0's), reads formats 1 and 2, reports `degraded` as well as stopped sessions, and
  attaches to a running game (`module/hna/attach.py`, 0.5.0+ only): automatically once per game
  process when the game runs without HNAUnlocker (`hnaunlocker_auto_attach`, default on), never for a
  game process an earlier session already handled (its status file names the PID), and from Home's
  "HNAUnlocker not applied · click to apply". Scheduled runs that find the game open attach under the
  same rule. Not yet tried against the real game.
- Game state on Home (2026-11-30): `GameMonitor` (`app/content/game_monitor.py`) checks the process
  list every 3 seconds, so a game opened before Nanafey or by the official launcher is seen. Home's big
  button follows it like Fufu's: Start Game → "Launching…" with a cancel button (stops the HNAUnlocker
  session and the game if it appeared; times out after the start-game timeout) → End Game (asks first;
  closes the window, then ends the process after 10 s). The sidebar's Start Game button is gone (Home
  and the tray have it); the tray gained Start / End Game. Tests can't see or touch a real game
  (`process.LIVE` / `attach.ENABLED` off in conftest).
- HNAUnlocker updates follow Nanafey (2026-11-30). The release stays pinned in `module/hna/setup.py`
  (no online check). When a new Nanafey pins a newer release, `UnlockerAutoUpdater` installs it on its
  own a few seconds after start: only over a copy installed through its installer and older than the
  pin; never a first install, never while HNAUnlocker
  runs (it waits until it exits), once per session. Home shows "updating HNAUnlocker…" and Start Game
  waits; the Settings card and Home's "update to x.y.z" note remain for the cases it skips.
- Open: account switching (step 6): the client's registry key is known, but it doesn't store a UID
  under the value M7A reads, so account identity can't be verified yet. Launching with a Miyoushe/HoYoLAB
  auth ticket would decide the account up front instead (M5 step 1, spike S7).

### M3 — Fufu-style Home and design

1. **Window style:** full-window background image (custom image, slideshow, or official art once
   available) painted behind a blurred copy for the "acrylic" panels; translucent card styles; Mica
   on Windows 11; light and dark themes.
2. **Home:** large start-game button plus quick unlocker settings, a banner carousel, events /
   announcements / news tabs, and redeem-code reminders (placeholder).
3. **Content source:** use HoYoPlay's content API if Nexus Anima is listed (spike S1). Otherwise show
   a placeholder card with official links. Cache content and images on disk.
4. **Video backgrounds:** later, via QtMultimedia, once its package size is checked.

**Done when:** Home matches the Fufu layout with working backgrounds and a placeholder content feed.

**Status (2026-11-28, uncommitted):** first pass done.
- Navigation: the new Home (主页, `launcherInterface`) is the first page; M7A's Overview stays as
  "助手总览" (`homeInterface`) with its Star Rail stamina / daily / weekly cards hidden until M7.
  Settings → Appearance → "Open at startup" picks Home or Overview (`startup_page`, default home).
- Content: `module/hna/content.py` reads HoYoPlay (`getAllGameBasicInfo`, `getGameContent`) for the CN
  beta launcher, caches it and its images under the cache folder, refreshes at most every 30 minutes,
  and keeps the last good copy offline. Only http(s) links are kept; images are size-capped and
  checked by signature. Tests never reach the network (`content.NETWORK_ENABLED`).
- Background: the official still image (or "Home background" in Appearance settings) is painted by
  the window behind the sidebar, title bar and Home while Home is open; other pages keep the normal
  look. Glass panels paint a blurred copy under a tint. The theme overlay image and the video aren't
  used yet (S6).
- Home: banner carousel (6 s, arrows on hover, click opens the article), activity / announcement /
  news tabs, the HNAUnlocker summary (opens its settings) and a Start Game button that shares the
  sidebar item's launch and enabled state, plus a refresh button.
- Sidebar: Fufu-style 48 px icon strip by default (tooltips; ☰ opens the full sidebar as an overlay;
  the account card becomes an avatar whose switcher opens to its right). Settings → Appearance →
  "Sidebar" can keep M7A's always-expanded 240 px sidebar (`sidebar_style`). The minimum window width
  follows: 1128 px compact, 1320 px expanded.
- Toolbar (top right): refresh, HoYoPlay's social links (official icons tinted to the theme, with the
  official red dot and note), and a redeem-code button that stays disabled until the official release.
- HoYoPlay's theme overlay (logo and slogan) is drawn over the Home page area, only with the official
  background.
- Video background (opt-in, Settings → Appearance → "Dynamic background", off by default): HoYoPlay's
  WebM (about 4 MB, 1920×1080) is downloaded only while it's on, decoded by QtMultimedia/FFmpeg and
  painted in place of the still image at about 30 fps. It plays only while Home is showing and the
  window is visible, never over a custom image, and falls back to the still image on any error. Glass
  panels keep the still image's blur. Shipping it adds about 21 MB (S6).
- Server and language (2026-11-29): Settings → Game → "Game server" (`game_server`: auto / cn /
  global, `module/hna/servers.py`). Auto follows the selected client: HoYoPlay's own records of which
  business installed that folder (full and standalone launcher layouts), then the game folder's
  `config.ini` `cps`, else CN. Home's content, the client's registry key and M4's downloads use it.
  Content follows the UI language and is cached per server and language (images shared). HoYoverse's
  launcher (`VYTpXlbWo8`) already lists `abc_global` (`yneO4yGc4x`, pre-registration: one background,
  no news, no build); while the chosen server has no news, Home keeps its art and shows CN's news with
  a note. Neither server localises anything yet. Home now also retranslates on a language switch.
- Background slideshow and the light-theme walk: done in Phase C (2026-12-02).

### M4 — Download, update, repair

**What the probes found (2026-11-29).** Nexus Anima's CN beta is a Sophon game, like Fufu's:
- `getGameBranches` → `main` branch (package id + access key, tag 0.75.0; `pre_download` empty now).
- `getBuild` (`downloader-api.mihoyo.com/downloader/sophon_chunk/api`) → one `game` manifest:
  620 files, 16,059 chunks, 17.14 GB installed / 16.76 GB download. No language packs.
- The manifest downloads unsigned from `autopatchcn-beta.bhyyjl.com/sophon/signed/...`, is zstd
  compressed, and its checksum is the MD5 of the *decompressed* bytes. It decodes with Fufu's schema
  (file: name, chunks, type, size, md5; chunk: name, md5, offset, size, decompressed size) plus two
  chunk fields Fufu ignores (6: a 64-bit hash, 7: a second hash string).
- **Game plugins sit on top of the base build.** `getGamePlugins` serves `pWnk4DJi2z` v1.0.4
  (`Patch_CB.zip`, 81 MB) whose validation list (path, md5, size) covers 10 files —
  `GameAssembly.dll`, `UnityPlayer.dll`, `global-metadata.dat` and others. On the user's install
  those 8 differ from the Sophon manifest and match the plugin. Verifying against the manifest alone
  would "repair" a working game back to an older state.
- The install records its state like HoYoPlay does: `config.ini` `[General] game_version=0.75.0`
  plus `plugin_<id>_version=` lines, and `pkg_version` (618 JSON lines: remoteName, md5, fileSize,
  matching the base manifest). The official launcher reads these, so Nanafey must keep them in sync.
- `getGameChannelSDKs` and `getGameDeprecatedFileConfigs` are empty for now.

**Plan.** Each step lands, with tests, before the next:
1. **Sophon library (`module/hna/sophon/`, no Qt):** API client (branches, build, plugins; retries,
   timeouts, proxy setting), manifest decoder (a small wire-format reader for the known schema, so no
   protobuf dependency; zstd comes from Python 3.14's `compression.zstd`, or `backports.zstd` that
   py7zr already installs on 3.12 / 3.13 — no new dependency), local state reader (`config.ini`, `pkg_version`,
   installed plugin versions). Offline fixtures: a fake manifest, chunks and plugin zip.
2. **Verify (read-only):** expected state = base manifest overlaid with each installed plugin's
   validation entries. Size check first (seconds), full MD5 on request (minutes; threaded, cancellable,
   progress). Result: OK / missing / corrupt files, with what each would cost to fix. First thing to
   run live on the user's install.
3. **Repair:** base-build files rebuilt from their chunks (download, check MD5, decompress, assemble
   in a staging folder, then replace); plugin-covered files restored by re-applying the plugin zip
   (MD5-checked). Refuses while the game or HNAUnlocker is running; rewrites `pkg_version` and
   `config.ini` the way HoYoPlay does.
4. **Update:** when the branch tag is newer than `game_version`: diff old and new manifests, reuse
   unchanged files and chunks already on disk, download only new chunks, assemble in staging, swap in,
   then re-apply plugins and write the state files. Disk-space check up front; pause / resume (chunks
   are cached by name); cancel leaves the old version playable. HoYoPlay's version-to-version patch
   builds (`getPatchBuild`, hdiff) come later as an optimisation.
5. **Pre-download:** same flow into the chunk cache when the branch has `pre_download`; applied by
   step 4 on release day.
6. **UI:** Home's Start Game turns into "Update" / "Pre-download" when there's work, with progress,
   speed, time left, pause and cancel in a download panel; Settings → Game gets Verify / Repair,
   download threads, speed limit and where the chunk cache lives. Clear messages for no space, no
   network, game running, files in use.
7. **Unattended:** bring back the `game_update` task (hidden since M2): before a scheduled run it
   updates if needed, within a time limit, reports through notifications, and never fails the
   whole run because an update couldn't finish (the game starts on the old version when it still can).
8. **Fresh install** (choose a folder, download the whole game). Done 2026-12-01, see the status above.

**Status (2026-11-30):** steps 1 and 2 are in as a library, without UI yet. `module/hna/sophon/`
(`api`, `manifest`, `local`, `verify`) reads branches, builds, plugins and manifests for either server,
builds the expected state (base build + plugin files), and verifies quickly (sizes) or fully (MD5,
threaded, cancellable). On the user's install both passed: 620/620 files, 17.1 GB, the 8 plugin-patched
files matching the plugin's checksums. zstd comes from Python itself (`compression.zstd` on 3.14,
`backports.zstd` via py7zr on 3.12 / 3.13). Step 3 (repair, `sophon/repair.py`) is in too: base files
rebuilt from their chunks (8 threads, chunk cache reused on retry, MD5 per chunk and per finished file),
plugin files from the MD5-checked plugin package, each swapped in by one rename from a staging folder;
refuses while the game or HNAUnlocker runs and when disk space is short; a failure or cancel leaves the
remaining files as they were. Tried against the real CDN into a scratch folder: D3D12Core.dll (3 chunks)
and level0 (plugin) came out byte-identical to the installed copies.

Steps 4 and 5 and the Settings half of step 6 are in too (2026-11-30). `sophon/update.py` plans the
update (files kept when their size matches and the installed build's record says they're already right;
plugin files and unrecorded files are hashed), produces every other file in `.nanafey-update` (each chunk
taken from inside a local file when it's there, then the cache, then the CDN), checks it all, then swaps
the files and `config.ini` (game_version, plugin versions; other lines kept) in by rename, rolling back if
a rename fails. Files the old build had and the new one doesn't are removed; files it never had are left
alone. `pkg_version` turned out to be a file of the build, so it's downloaded rather than written. Pause =
cancel: chunks stay in `<game>/.nanafey-chunks` and the next run reuses them; the cache is cleared after a
successful update (repair uses its own sub-folder so it can't clear a pre-download). Pre-download fills the
same cache with the chunks that neither the cache nor the installed files have. The installed build's
records come from its manifest when the server still serves that tag, else from `pkg_version` (then no
chunk reuse from inside files). HoYoPlay's own `chunk/` folder in the game folder is left alone.
`module/hna/game_files.py` joins this to the settings (game folder, server, status) and refuses to touch
files while the game or HNAUnlocker runs. Settings → Game → "Game files" has "Game version" (check /
update / pre-download, with progress, speed and pause) and "Verify game files" (full MD5 verify, then
repair). Real-CDN trial into a scratch folder: a damaged D3D12Core.dll was rebuilt downloading only its one
damaged chunk (the other two came from the local file), a missing file was fetched, an unchanged one kept,
`config.ini` updated; all byte-identical to the install. In the real window: up to date at 0.75.0, 620/620
files verified.

Home's half of step 6 is in as well (2026-11-30): one `GameFilesService` per window
(`app/content/game_files.py`) runs every game-files job, so Home and Settings always agree and only one
job runs. It checks for updates quietly 3 seconds after start and again when Home is shown if the last
check is over an hour old (branches and plugins only; the manifest is fetched when a job needs it). Home's
Start Game becomes "更新游戏" (Update) when there's an update, "暂停" (Pause) while it runs and "继续更新"
(Resume) after a pause; a small download button appears for a pre-download; a progress line with a bar sits
above the buttons during any job. Starting the game is refused while an update or repair replaces files,
and an update asks again right before the swap, so a game started mid-download stops it with nothing
changed and the downloads kept.

Step 7 is in (2026-11-30): `tasks/game/files.py`. Before a run starts the game (`tasks.game.start`, so
the full run, the game task, routines and workflows alike), it checks for an update at most once an hour
(so a recovery restart doesn't check again but each round of a loop does), skips when the game is already
running, and updates within "Update time limit" (`update_game_timeout`, 1–24 h, default 12). Settings →
Game → Game files has the switch (`game_auto_update`, default on) and the limit. A failed, busy or
unfinished update is logged and notified, and the run goes on with the installed version; a stop request
from the GUI ends the download and then the run as usual. `game_update` and `game_pre_download` are tasks
again (CLI, schedules, shortcuts), now on the Sophon code instead of HoYoPlay launcher automation; both
ran from `main.py` on the real install (up to date, nothing to pre-download). A per-folder file lock
(`game_files.files_lock`, in the cache folder, released by the OS if the holder dies) keeps the window
and a scheduled run from updating, repairing or pre-downloading the same folder at once. Also fixed: the
logger had no `exception()`, so the error paths of the HNAUnlocker installer card and the game-files jobs
would have crashed instead of reporting. **Download settings (2026-12-01):** Settings → 游戏 → 游戏文件 has
download threads (1–32, default 8), a speed limit shared by all threads (MB/s, 0 = none; a token bucket
that streams each chunk) and the chunk cache's location (default `.nanafey-chunks` in the game folder; a
chosen folder gets one subfolder per game folder, falls back to the game folder if it can't be created,
and the update's space check then counts the staged files and the downloads on their own disks).
**Fresh install (2026-12-01):** with no game set, Home's button and Settings' version card offer
"安装游戏". The dialog checks the folder first: new or empty (install), an install Nanafey started
(`.nanafey-installing` marker: continue), the game already there (just set the path), other files (refused).
The install is the repair path over an empty folder without keeping chunks (so it needs the game's size
once, not twice): each file is built from its chunks, MD5-checked and moved in, so a pause or crash keeps
the finished files and "继续安装" (the folder is remembered in `game_install_folder`) picks up from there.
Last come `config.ini` (game_version, plugin versions, channel/sub_channel/cps as HoYoPlay writes them) and
the game path. Tried offline only: a real 17 GB install hasn't been run end to end. An
update between two real versions can only be tried on the next game release.

**Testing reality:** verify and repair can be tried on the real install now. Update can only be tried
end to end on the next game version, so it is built against recorded manifests and fixtures first.

**Open questions:** whether the official launcher needs anything beyond `config.ini` / `pkg_version`
to accept Nanafey's work (to be checked by opening it after a repair); what `config.ini`'s
`plugin_Mm2f2ijJAr_version=1.0.1` belongs to (no longer published); global-server endpoints after
the official release.

### M5 — Accounts, check-in, gacha, daily note (mostly placeholders)

1. **Miyoushe / HoYoLAB sign-in, linked to game accounts** (plan of 2026-11-30, from comparing M7A's
   game accounts with Fufu's `Services/Account`, `LoginQrWindow` and `AuthTicket`):
   - **Two records, one link.**
     - A *game account* (exists, `module/accounts`) stays the unit everything runs on. It's keyed by
       game UID and server, and holds the registry login snapshot (`login.reg`), the optional client
       password (`secret.bin`, DPAPI) and the per-account `plan.yaml` / `state.yaml`. Automation,
       rotation and identity checks keep working on it.
     - A *passport* is a Miyoushe (CN) or HoYoLAB (global) sign-in: `stuid`, `mid`, tokens (`stoken`,
       `ltoken`, `cookie_token`, …), profile (nickname, avatar, frame) and a cached role list. It's
       listed in `passports.yaml` with its secrets in `passports/<id>.bin` (DPAPI, like `secret.bin`).
       A CN passport only pairs with the CN client, a HoYoLAB one with the global client.
     - A game account gets an optional `passport:` field. It's linked automatically when a passport's
       role list has a role with the same UID and server, or by hand (the role list for Nexus Anima may
       not exist before release). A role with no game account can be added as one with a click.
   - **What the user sees.** The sidebar avatar and the account lists show the linked passport's real
     avatar (cached on disk) and nickname; without a link, or when the fetch fails, the blue initials
     avatar stays. The Accounts page lists game accounts as today, each with a "Miyoushe/HoYoLAB" chip
     when linked, plus a "Sign-ins" section: passports with Sign in, Refresh and Sign out, and their
     Nexus Anima roles.
   - **Logging into the game, in order of preference.**
     1. Auth ticket: when the account has a linked passport and tickets are issued for `abc_cn` (S7),
        get one (`createAuthTicketByGameBiz` for CN, `createAuthTicketBySToken` for global) and launch
        with `login_auth_ticket=<ticket>`. The account is decided up front, so this doesn't depend on
        reading the UID from the registry (S2).
     2. Otherwise the registry snapshot write-back (today's switching).
     3. Otherwise the client's own login page with the saved password.
     After a run whose identity was confirmed, the snapshot is refreshed as today, so a ticket login
     also leaves a fresh snapshot to fall back on.
   - **Expiry.** Refresh the way Fufu's `TokenRefreshService` does: check `ltoken` / `cookie_token`,
     and get new web cookies from `stoken` + `mid`. When `stoken` itself has expired, mark the passport
     "sign in again", notify once, and fall back to the snapshot or password; a run only fails over it
     for tasks that need the passport (check-in and the like).
   - **Where features attach.** Per game role, run during account rotation through the linked passport:
     check-in, daily note, data center, gacha history via an auth key. Per passport: Miyoushe
     community check-in.
   - **Order of work.**
     1. Now (doesn't depend on the game): passport sign-in (QR and SMS for CN; password with the
        Geetest captcha opened in the user's browser from a local page for HoYoLAB, avoiding
        QtWebEngine), profile and avatar, manual linking, token refresh.
     2. Spike S7, alongside: does `getUserGameRolesByCookie` return beta roles for `abc_cn`, and does
        `createAuthTicketByGameBiz` issue tickets for it?
     3. If tickets work: ticket-based switching with snapshot fallback (this closes M2 step 6 without
        S2), then automatic linking from roles.
     4. After the official release: check-in, daily note, data center and gacha history on the link.
   - **Library.** Not genshin.py after all: `module/hoyo/client.py` is a small `requests` port of Fufu's
     C# (app QR sign-in, stoken exchanges, profile, roles, auth ticket), no new dependency.

   **Status (2026-11-30):** the library side of "now" is in. `module/hoyo/client.py` signs in by
   Miyoushe app QR, reads the profile and the roles, and creates auth tickets; `module/hoyo/store.py`
   keeps passports in `accounts/passports.yaml` (nickname, avatar, roles) with the tokens in
   `accounts/passports/<id>.bin` (DPAPI) and a stable device id. Miyoushe refused the direct
   stoken → web-cookie exchange for this client ("use the latest version", -464), so, like Fufu, it
   falls back to signing a web QR code with the stoken and reading the v2 cookies it sets. Tried on the
   user's account: sign-in, the fallback, the profile (nickname, avatar, frame), 7 roles including
   Nexus Anima, and auth tickets for `abc_cn`, `bh3_cn` and `hk4e_cn` all worked (S7). No device
   fingerprint was needed so far. A `login_auth_ticket=` launch did not sign the beta client in (S7).
   Next: the sign-in dialog and avatar in the UI, manual linking and token refresh.

   **UI (2026-12-01):** QR sign-in dialog (the sign-in is saved the moment the phone confirms; the
   profile loads in the background with a 5 s connect timeout and one retry). The sidebar switcher is a
   profile card for the current account (Miyoushe avatar, nickname, level), opens upward from the avatar,
   and clicking an account means "use it" (`AccountModel.switch_to`). The Accounts page lists game accounts
   with their linked avatar (米 badge) and level, Nexus Anima characters found on Miyoushe with no account
   (one-click 添加: the record is saved, its game login still has to be saved once, since ticket login
   doesn't work for the beta), the Miyoushe sign-ins, and the rotation switch at the bottom. The detail is
   a profile card with the Miyoushe chip (manual linking: pin a sign-in, follow the UID, or none — the
   account's `passport:` field), 登录, 任务方案 with the last 7 days, and a folded 更多设置. With no
   accounts, the page offers QR sign-in (recommended) or importing the game's login. Still to do: HoYoLAB
   (global) sign-in, the avatar frame (pendant), token refresh driven by expiry rather than age.

   **Revision (2026-12-01): Miyoushe / HoYoLAB first.** Two logins per account read as redundant, but
   neither replaces the other yet: a Miyoushe/HoYoLAB sign-in can't choose which account the game client
   signs in to (ticket login doesn't work for the beta, S7), so switching and rotation still need the saved
   game login. The change is in emphasis, not in what's kept:
   - **An account is a character** (UID + server). It's normally added from a Miyoushe/HoYoLAB sign-in
     (one click per character found) and shows that sign-in's avatar, nickname and level. Importing the
     game's current login stays, demoted to a secondary option, for people who don't use Miyoushe and for
     the global server until HoYoLAB sign-in exists.
   - **The saved game login becomes an optional per-account "switching aid"** (saved login + saved
     password for auto-fill). With one account and rotation off it's out of sight (under 更多设置) and never
     nags: the game remembers its own login. It comes forward, with "needs saving" states, only when there
     are two or more accounts or rotation is on, i.e. when switching is actually needed.
   - **What each sign-in gives.** Miyoushe/HoYoLAB: identity, characters, and later check-in, daily note,
     gacha history and redemption. Saved game login: switching the client between accounts, rotation, and
     re-entering an expired login with the saved password. Everything else M7A does (per-account task plans,
     run history, the week view, schedules, notifications, after-run actions, the single-account flow) works
     with either, keyed by the character's UID.
   - **Drop the saved game login entirely** only if the official release accepts ticket login (S7 again then):
     switching would go through the Miyoushe/HoYoLAB sign-in, and the game-login UI and snapshot code would go.

   Order of work:
   1. **Accounts UI, Miyoushe first** (no new APIs). Empty page and 添加 menu lead with the sign-ins (米游社
      QR for 国服; HoYoLAB once step 2 lands), import from the game moves to a link. Adding a found
      character no longer asks to save its game login. The detail's 登录 card becomes 切换账号 (saved game
      login and password), shown only when switching matters; with one account it lives in 更多设置. The
      list's "没有登录快照" pill appears only when rotation needs it. Existing game-login-only accounts keep
      working and get a "关联米游社" prompt instead of a warning.
      **Done (2026-12-01).** "Switching matters" = rotation is on or there are two or more accounts
      (`AccountsInterface.switching()`); otherwise the login rows sit in 更多设置, the header has no switch
      button, and neither the list nor the switcher warns about a missing or expired saved login.
   2. **HoYoLAB sign-in (spike S8, then build).** Find out what HoYoLAB offers a desktop app: a HoYoLAB-app QR
      flow if there is one (best: no password through Nanafey), else Fufu's password login
      (`appLoginByPassword`, RSA-encrypted, with the email code HoYoverse asks for on new devices) and its
      captcha, done in the user's browser from a local page rather than an embedded web view. Third-party
      logins (Google, Apple…) go through HoYoverse's own page the same way. HoYoLAB roles for `abc_global`
      won't exist until the global release, so until then a HoYoLAB sign-in shows the profile only.
      **S8 answered (2026-12-01), see the table.** Build: a HoYoLAB dialog with account (email or username)
      and password → `appLoginByPassword` (app id `ddxf6vlr1reo`, client type 3, HoYoPlay user agent,
      account and password RSA-encrypted with HoYoverse's overseas public key, as Fufu and genshin.py do).
      If the answer carries an `x-rpc-aigis` header, solve the Geetest v4 captcha (`gcaptcha4.captchami.com`)
      on a local page opened in the user's browser (a one-shot localhost server, like genshin.py's
      `server.py`; no embedded browser) and retry with `x-rpc-aigis: <session_id>;<base64 result>`. If it
      answers with an action ticket (new device), ask for the emailed code in the dialog
      (`createEmailCaptchaByActionTicket`, `verifyActionTicketPartly`) and retry. Then stoken → web cookies
      (`api-account-os.hoyoverse.com/account/auth/api/getLTokenBySToken` and `getCookieAccountInfoBySToken`),
      profile from `bbs-api-os.hoyolab.com/community/painter/wapi/user/full`, roles from
      `api-os-takumi.hoyoverse.com/binding/api/getUserGameRolesByCookie`. Saved as a `global` passport.
      Google / Apple / Facebook / Twitter accounts: HoYoverse returns their result to an embedded browser
      (`callback_method=deeplink`, `scheme=about:blank`), which a normal browser can't hand back, so they
      aren't supported without QtWebEngine; the dialog tells those users to set a password for their
      HoYoverse account (account.hoyoverse.com) and sign in with it. The password is sent once and never
      stored or logged. Needs a real HoYoLAB account to try end to end.

      **Sign-in methods, all of them (plan of 2026-12-01).** Every method Nanafey offers ends in a *stoken*
      (the long-lived token that refreshes the web cookies), so a sign-in keeps working without asking again.
      Web-page sign-ins only leave web cookies (Fufu's embedded Miyoushe page reads `cookie_token_v2` /
      `ltoken_v2`, no stoken), which expire and can't be renewed, so they're not used.

      | Method | Server | State | How |
      |---|---|---|---|
      | QR code (Miyoushe app) | 国服 | Done | app `createQRLogin` / `queryQRLoginStatus` |
      | Phone code (SMS) | 国服 | Build | `ma-cn-verifier/verifier/createLoginCaptcha` (mobile and `+86` RSA-encrypted with the CN key, app id `bll8iq97cem8`) → `ma-cn-passport/app/loginByMobileCaptcha` (with the returned `action_type`) → stoken |
      | Account + password | HoYoLAB | Build | `appLoginByPassword` (above) → stoken; email code on new devices |
      | Google / Apple / Facebook / Twitter | HoYoLAB | Built (2026-12-02), not tried with a real account | HoYoverse's OAuth page in WebView2 → `appLoginByThirdParty` → stoken |
      | Account + password | 国服 | Not planned | no app endpoint known; the web one gives cookies only, and QR + SMS cover Miyoushe users |
      | Pasted cookies | either | Not planned | asks users to dig in browser dev tools; no stoken |

      Shared pieces:
      - **One sign-in dialog** with the server as tabs: 米游社 (扫码 | 短信验证码) and HoYoLAB (账号密码). It
        replaces today's QR-only dialog; the 添加 menu, the empty page and the sign-ins section open it on
        the right tab (the empty page gains a HoYoLAB button).
      - **Captcha in the user's browser.** A one-shot local server (`http.server` on a thread, 127.0.0.1, a
        random port, a single-use token in the path, gone after the answer or 5 minutes) serves a page that
        loads Geetest from `static.geetest.com` (v3 `gt.0.5.0.js` for Miyoushe, v4 `gt4.js` against
        `gcaptcha4.captchami.com` for HoYoLAB) and posts the result back. The dialog waits with
        "在浏览器中完成验证" and a cancel; the result goes back as `x-rpc-aigis: <session_id>;<base64 json>`.
        Used when sending the SMS code and when HoYoLAB asks.
      - **Secrets stay in memory.** Password, phone number and codes are used for the one request and
        dropped: never saved, never logged, never in an error message (the client's errors already leave
        request bodies out). Only the resulting tokens are saved, DPAPI-encrypted as today.
      - **Limits.** SMS: resend after 60 s, the dialog shows Miyoushe's own message when it refuses (too many
        codes). Password: no retries on a wrong password; a rejected captcha is asked once more, then stops.

      **(e) spike S11 done (2026-12-02), see the table: WebView2 pays off.** How to build it: pywebview's
      `webview.start` runs its own GUI loop on the main thread, so the sign-in window is a separate process
      (`Nanafey Launcher.exe --oauth-window <provider>` when frozen, `python -m module.hoyo.oauth_window` from
      source) that opens HoYoverse's OAuth page (`OverseaThirdPartyOAuth.BuildLoginUrl` in Fufu) in private mode,
      waits for the `about:blank…token=` address, prints only the token to its stdout pipe and exits; Nanafey
      then calls `appLoginByThirdParty` (→ stoken, the email check as for passwords). No WebView2 runtime → the
      buttons say so and point to the password sign-in. Dependencies: pywebview, pythonnet (and clr_loader,
      cffi, bottle, proxy_tools).
      **Third-party sign-in built (2026-12-02):** `module/hoyo/oauth.py` (the page address for Google, Apple,
      Facebook and X; reading the hand-off; the runtime check; starting, reading and closing the window
      process), `module/hoyo/oauth_window.py` (the window: private mode, one JSON line on its output, closes
      when Nanafey closes its input or after 10 minutes), `hoyolab.sign_in_with_third_party`, and the four
      buttons under the HoYoLAB tab's password fields (`OAuthFlow` in the dialog; without WebView2 they're
      replaced by the account-center hint). app.py hands `--oauth-window` straight to the window. Tried from
      source: all four providers' real pages load in the window ("Sign in to continue to HoYoverse" and so
      on), a local stand-in page's `about:blank#token=` hand-off comes back through the real window process
      in ~2.5 s, and cancelling closes it in ~1.3 s. Not tried: a real sign-in (no test account), the packaged
      launcher (its exe asks for administrator rights; the window inherits them), and whether Google lets this
      embedded browser through every time (Fufu uses the same WebView2).
      Order: (a) the dialog and the browser captcha page, QR moved into it; (b) Miyoushe SMS, tried live by
      the user with their phone; (c) HoYoLAB password and email code, tried live with a real HoYoLAB account;
      (d) step 3 below; (e) spike S11, then third-party HoYoLAB logins if it pays off (both done).
      **(a) done (2026-12-01):** `app/accounts/passport_dialog.py` is one dialog with server tabs (米游社 ·
      国服 / HoYoLAB · 国际服) and method tabs (扫码 / 短信验证码); QR is its own page (polling pauses while
      another tab shows), the SMS and HoYoLAB tabs say "coming soon" until (b) and (c). `module/hoyo/captcha.py`
      reads `x-rpc-aigis` (Geetest v3 gt/challenge, or v4 captcha id/risk type), serves the one-shot page
      on 127.0.0.1 and builds the answer header; `CaptchaFlow` opens it in the user's browser and waits off
      the GUI thread. Tested with a real local round trip; Geetest v4 and the live captcha not yet tried.
      The 添加 menu and the empty page offer HoYoLAB beside Miyoushe.
      **(b) done (2026-12-01):** `client.send_sms_code` / `sign_in_with_sms` (phone and `+86` RSA-encrypted
      with Miyoushe's key via `pycryptodomex`, now a declared dependency; it already came with py7zr), and a
      `CaptchaRequired` error carrying the `x-rpc-aigis` header whenever any call asks for a captcha
      (`default_send` now passes response headers through). The dialog's 短信验证码 tab: +86 and the number,
      获取验证码 with Miyoushe's countdown, the code, and the dialog's 登录 button; a captcha opens the browser
      page and the step continues by itself once it's solved. Not yet tried with a real phone.
      **(c) done (2026-12-02):** `module/hoyo/hoyolab.py`: `sign_in_with_password` (account and password
      RSA-encrypted with HoYoverse's overseas key; a 53-character HoYoPlay device id derived from this
      install's id, so the device stays the same and the email check isn't asked every time), the email
      check (`email_check`, `send_email_code`, `verify_email_code`, then the sign-in again with the verified
      `x-rpc-verify`), web cookies from the stoken (`api-account-os.hoyoverse.com`, stored as the `_v2`
      cookies like Fufu), profile and roles from HoYoLAB. `client._call` raises `VerificationRequired` for
      an `x-rpc-verify` answer. `PassportModel` loads `global` sign-ins through HoYoLAB. The dialog's HoYoLAB
      tab: account, password (cleared after signing in and when the dialog closes), a link to the HoYoverse
      account center for Google / Apple users, and the email step in place when HoYoverse asks. Tested
      against a fake HoYoverse only; a real HoYoLAB account hasn't tried it.
   3. **Keeping sign-ins alive.** Refresh by expiry instead of age (web cookies from the stoken when they
      lapse); "sign in again" once, with a notification, when the stoken itself is refused; SMS-code sign-in
      for Miyoushe as a second way in.
      **Done (2026-12-02), as sign-in step (d).** `module/hoyo/session.refresh` (no Qt, for the check-in task
      later too): the saved web cookies are tried first (loading the profile and roles proves them); only if
      they're refused (-100, -1004, ±10001) does it get new ones from the stoken, through the sign-in's own
      server (HoYoLAB or Miyoushe); only if the stoken is refused too is it `SignedOut`. `PassportModel` marks
      that sign-in expired once, emits `signedOut` (the window shows a tray notice, the Accounts page a
      message) and doesn't try it again; its row shows 重新登录, which opens the dialog on its server. Profiles
      are reloaded every 12 h, checked at start and every 3 h while Nanafey runs. SMS sign-in: step (b).
   4. **Automated daily check-ins (spike S9), for later.** Two kinds, both per sign-in, both able to run
      unattended. Added 2026-12-01 at the user's request, modelled on Fufu (`Services/Checkin`: per-account
      options, a list of supported games, "check in every sign-in", request pacing).
      - **Miyoushe community tasks (米游币):** 打卡 in the forums (Nexus Anima's is gid 9, code `abc`, in
        `bbs-api.miyoushe.com/apihub/api/getGameList`; others selectable), browse, like and share, with
        today's progress and coin total. Possible now.
      - **Per-game sign-in rewards (签到福利), several games at once.** Like Fufu, the user picks which of their
        characters to check in across miHoYo games, not only Nexus Anima: Miyoushe `event/luna` sign-ins
        (Honkai Impact 3rd, Star Rail, Zenless Zone Zero, Tears of Themis…, each with its act id; Genshin's
        own endpoint) and HoYoLAB's per-game check-ins (`sg-hk4e-api.hoyoverse.com`, act id
        `e202102251931481` for Genshin, and the others). The characters come from each sign-in's role list,
        which already covers every game. Nexus Anima joins when its sign-in event exists (official release).
      - **How it runs:** a `daily_checkin` task (schedule, the run-all chain, or on its own), one sign-in
        after another with pacing between requests; a captcha or risk-control answer skips that sign-in or
        game, never blocks the rest, and is reported (a captcha can't be solved unattended: the report says
        to open Nanafey and run it by hand, where the browser captcha page works). Results go to the run
        history and one merged notification ("3 sign-ins, 7 check-ins, 1 needs a captcha"). Already checked
        in today counts as success. A "check in now" button and per-sign-in settings (which games, which
        tasks) live on the Accounts page next to each sign-in.
      - **Spike S9** decides what each call needs from this client: the device fingerprint (`getFp`), the
        DS salts, and when Miyoushe answers with a captcha.

      **Per-game rewards built (2026-12-02).** `module/hoyo/checkin.py` (no Qt): the supported games (Miyoushe:
      原神, 星穹铁道, 绝区零, 崩坏3, 崩坏学园2, 未定事件簿; HoYoLAB: Genshin, Star Rail, ZZZ, Honkai 3rd), `check_in`
      for one sign-in (session refresh first, then info → sign → info → home per character, paced like Fufu,
      at most two short waits on "too many requests"; captcha, first-bind page, signed-out and failures are
      per-character results and never stop the rest) and a `checkin.json` journal of today's results
      (the day rolls over at midnight Beijing time). Which games a sign-in checks in is `checkin:` in
      `passports.yaml` (none saved = all). `tasks/hoyo/checkin.py`: the `daily_checkin` task (CLI), the
      check-in at the start of a full run (`daily_checkin_in_run`, default on; never fails the run) and one
      merged notification with UIDs masked. The window checks in by itself 20 s after start and every 30
      minutes skips what's done today (`daily_checkin_auto`, default on). Accounts page: each sign-in row
      shows today's result and a 立即签到 button; its menu opens 每日签到设置 (games, both switches, today's
      result per game). A captcha is reported as "check in by hand in Miyoushe / HoYoLAB": solving it in
      the browser page and retrying with the `x-rpc-challenge` headers is a later step. Not yet tried:
      `sign` itself on a real account (the user's Genshin, Star Rail and ZZZ were already signed today;
      崩坏3 wasn't), and any HoYoLAB check-in (no HoYoLAB account).
      **星布谷地 (Petit Planet) checks in since 2026-12-04.** It launched 2026-12-03 (`hyg_cn`, server 露卡之心
      `prod_gf_cn`, forum board gid 10); its 每日签到 opened on 2026-12-04, linked from the board's navigator
      as a new page, `act.mihoyo.com/planet/community/signin` (act id `e202611241658231`). The page's config
      sends `x-rpc-signgame: hyg` to `api-takumi.mihoyo.com/event/luna/<biz>`; plain `event/luna` answered
      the same. `info` and `home` were checked read-only with the user's sign-in (not signed yet, 0 days this
      month). **[x] Verified 2026-12-04:** the user tested a real Petit Planet check-in and it works. HoYoLAB (`hyg_global`, HoYoLAB game_id 10) opened the same day:
      its Check In tool (from `community/painter/wapi/circle/info?game_id=10`) opens
      `act.hoyolab.com/planet/mx-community/signin`, act id `e202611201450041`, API
      `sg-act-public-api.hoyolab.com/event/luna/hyg/os` with `x-rpc-signgame: hyg`. Only `home` was checked
      (no HoYoLAB sign-in; `info` answers -100 without one). Names: Petit Planet, プチプラネット, 쁘띠플래닛.
      The scheduled watch tasks (`petit-planet-checkin-*`) are done or paused.
      **Forum check-in (米游币) still to do.** Miyoushe's coin tasks are now only 打卡 (`continuous_sign`,
      30 coins; browse, like and share are gone). Fufu signs the forum through the app API
      (`apihub/app/api/signIn`, X6 DS with body and query, client type 2) with a registered device
      fingerprint (`public-data-api.mihoyo.com/device-fp/api/getFp`, made-up Android ext_fields) and a
      captcha flow (`misc/api/createVerification` / `verifyVerification`). Worth building only with a way to
      test it: it acts as the Miyoushe app and draws captchas.
   5. **After the official release:** the game's own check-in, daily note, data center, gacha history via a
      Miyoushe/HoYoLAB auth key (S3), redemption codes, per character during rotation; then S7 again for
      ticket login.
2. **Placeholder pages** reading "Available after the official release" for daily check-in,
   community check-in, the reward calendar, daily note, data center and calculator.
3. **Gacha log:** re-target M7A's `module/gacha` (records, stats, UIGF export) to Nexus Anima pool
   types once the endpoint and auth-key location are known (spike S3). **2026-11-30:** the beta's history
   is an in-game screen with no readable link (S3), so 抽卡记录 is a placeholder page
   (`app/gacha/placeholder.py`, `module.gacha.NEXUS_ANIMA_SUPPORTED = False`) until the official release
   offers a web history page or an account API. Until then, show the page with
   import/export disabled.
4. Port anything genshin.py lacks from Fufu's C# (likely Miyoushe community/cloud check-in and the
   device fingerprint).

### M6 — Tools (no injection)

- Screenshot gallery, launching extra programs with the game (Fufu's AdditionalProgram), and the
  calculator (placeholder).

  **Status (2026-12-01):** *Programs that start with the game* (`module/hna/companions.py`, Settings →
  游戏与启动 → 随游戏启动): up to 10 programs, each on/off and optionally closed with the game. They
  start when `GameMonitor` sees the game appear live (whoever started it; not for a game already running
  when Nanafey opens), skip a program that's already running, and on exit close only the processes
  Nanafey started (checked by PID and exe, so a reused PID is left alone). Shortcuts and scripts are
  opened through the shell and can't be closed. They run elevated, like Nanafey.
  *Screenshots* (`module/hna/screenshot.py`, `app/content/screenshots.py`): Settings → 快捷键 → 游戏截图
  turns on a global key (F12 by default, off by default) that captures the game window while it runs
  (PrintWindow full-content, falling back to the screen if that comes back black) into
  `Pictures/Nanafey Assistant` or a chosen folder; the tray reports the result. Tools → 截图库 shows the
  folder newest first (thumbnails load off the GUI thread) with a viewer: previous / next, copy, show in
  folder, delete to the Recycle Bin. Not yet tried against the running game.
- Keep M7A's notifications and after-task actions.
- FPS overlay: Fufu's uses ETW tracing; evaluate a Python equivalent later.

### M7 — Automation (after the official release)

1. A Nexus Anima controller (replacing `starrailcontroller.py`): find the window, check resolution
   and language, capture.
2. Nexus Anima tasks on M7A's framework, with per-task isolation, timeouts, capped retries and clear
   failure reports, following the rules in M7A's `AGENTS.md`.
3. Template images per language and resolution, kept in data so they can be fixed without code
   changes.
4. Turn on the task, run log, workflow and schedule pages.
5. A one-time risk confirmation for game automation, through `module/consent.py` and
   `app/tools/risk_consent.py` like HNAUnlocker's: asked the first time a run includes game tasks and when
   the first schedule is created (scheduled runs start while nobody watches). It says that the assistant
   operates the game automatically and what that risks for the account. Unattended runs skip the game
   tasks until it's confirmed, log why, and go on with the rest.

**Star Rail pieces kept for this milestone** (2026-12-02). The M7A names are gone from what users see, but
these Star Rail parts stay in the code because M7 rebuilds them for Nexus Anima rather than from scratch:
- The screen-graph framework: `module/screen`, `assets/config/screens.json` and the HSR template images in
  `assets/images/` (~0.7 MB: only what `screens.json`, `module/screen` and the key prompts load; the rest,
  with M7A's YOLO models and unread data files, was removed 2026-12-04). Account switching and the workflow
  editor still import them.
- Settings hidden in `module/content_visibility.py` (`DORMANT_SECTIONS`, `DORMANT_SETTINGS`): auto battle and
  2x speed, the resolution / graphics changes (`utils/registry/star_rail_setting.py`,
  `utils/temporary_graphics.py`, which write Star Rail's registry), the in-game keys (`game_hotkeys`) and M7A's
  launcher path. Turn each back on once it works for Nexus Anima.
- `utils/registry/gameaccount.py` (reads the UID from the registry value M7A used, which Nexus Anima's client
  doesn't fill; see M2 step 6 and S7),
  the Star Rail gacha fetch in `module/gacha` and `app/warp_interface.py` (S3), `character_names.json`.
- The setup wizard's tasks step says what a full run does while `module/setup/tasks.TASK_IDS` is empty.

### M8 — Packaging and release

- Rename M7A's three PyInstaller specs to `Nanafey Launcher.exe` (GUI), `Nanafey Assistant.exe` (CLI / unattended runs) and `Nanafey Updater.exe`.
- CI: build-release and test workflows only. Ship a `SHA256SUMS.txt` and an update feed pointing at
  Nanafey's GitHub releases. HNAUnlocker isn't in the package (see M2 step 3).
- Optional: code signing (Fufu uses SignPath).

## Spikes and open questions

| # | Question | Needed by |
|---|---|---|
| S1 | Is Nexus Anima in HoYoPlay's API (`hyp-connect`): game content, branches, Sophon builds? **Yes (2026-11-28):** the CN beta's standalone HoYoPlay launcher uses `launcher_id=43JGi7muvL`, game `b1Sa67ugM6` (`abc_cn`). `getAllGameBasicInfo` gives a still background, a video and a theme image; `getGameContent` gives banners, posts and social links; `getGameBranches` gives a Sophon `main` branch (tag 0.75.0, chunk download mode); `getGamePackages` is empty. | M3, M4 |
| S2 | Nexus Anima's registry value names for the login session and graphics settings. **Partly answered:** key `HKCU\Software\miHoYo\ABC` (CN beta), login session `MIHOYOSDK_ADL_PROD_CN_h3123967166`, Unity `Screenmanager *` values for resolution. Still unknown: where the client keeps the logged-in UID. | M2 |
| S3 | Gacha endpoint and where the auth key lives (game web cache?). **Answered for the CN beta (2026-11-30): there is none to recover.** The history screen is drawn by the game, not a web page: opening and scrolling it wrote nothing to `webCaches` (`data_2` unchanged since 26 Nov), started no web view, and the game's only new HTTPS connection was to `abc-log-upload.mihoyo.com` (telemetry); the records come over the game server's UDP connection. Star Rail's method (cached `getGachaLog?authkey=…` in `data_2`, as M7A and Star Rail Station do) can't apply. Revisit at the official release: an official web history page or a Miyoushe/HoYoLAB key for `abc_cn` (`genAuthKey`) would make it possible. | M5 |
| S4 | Nexus Anima's game ID on HoYoLAB/Miyoushe (after the official release) | M5 |
| S7 | Does Miyoushe already know the beta? **Yes (2026-11-30):** after a Miyoushe QR sign-in, `getUserGameRolesByCookie` lists the user's beta character (`abc_cn`, region `prod_cb301_cn` "幸福测试1服", level 38) next to their other games, and `createAuthTicketByGameBiz` issues a ticket for `abc_cn` just as it does for `bh3_cn` and `hk4e_cn`. **Launch tried (2026-11-30): no.** `NexusAnima.exe login_auth_ticket=<ticket>` (Genshin's form, as Fufu passes it) opened the normal sign-in screen, and the client replaced its saved login value (`MIHOYOSDK_ADL_PROD_CN_h3123967166`) while open; the backup taken first was restored. The official launcher (HYP 1.20.1.392) doesn't pass one either: it starts the beta with only `login_trace_id=<uuid>` (login telemetry, not a credential) and `-force-d3d12`. So ticket login isn't available for the beta; M2 step 6 still needs S2 (or a ticket form in the official release). | M2, M5 |
| S8 | How can a desktop app sign in to HoYoLAB? Is there a HoYoLAB-app QR flow (no password through Nanafey), or only Fufu's password login (`sg-public-api.hoyoverse.com/account/ma-passport/api/appLoginByPassword`, RSA-encrypted, email code on new devices) and third-party OAuth via `account.hoyoverse.com`? Which captcha does it need, and can it be done in the user's browser? **Answered (2026-12-01): no QR for HoYoLAB.** Fufu, genshin.py and Snap Hutao all do QR only for Miyoushe; genshin.py's `login_with_qrcode` is Chinese-only (`passport-api.miyoushe.com/.../createQRLogin`). HoYoLAB is account + password, by the web endpoint (`sg-public-api.hoyolab.com/account/ma-passport/api/webLoginByPassword`, web cookies only) or the app endpoint (`sg-public-api.hoyoverse.com/account/ma-passport/api/appLoginByPassword`, which returns an stoken, so the sign-in can be refreshed: use this one). Captcha: Geetest v4 via `gcaptcha4.captchami.com`, solvable on a local page in the user's browser (genshin.py runs an aiohttp server on localhost:5000 and opens it with `webbrowser`). New devices get an email code (`ma-verifier` action ticket). Third-party logins come back to an embedded browser only. Not probed live: that would mean sending sign-in attempts. | M5 |
| S9 | Daily check-ins: Miyoushe community tasks (米游币: forum 打卡, browse, like, share) and per-game sign-in rewards on Miyoushe (`event/luna`, act ids per game) and HoYoLAB: which endpoints and act ids, and does each need a device fingerprint (`getFp`) or a captcha for this client? **Answered for per-game rewards (2026-12-02, read-only, the user's Miyoushe sign-in):** `event/luna` `info` and `home` answer with the saved web cookies and a plain web DS for 崩坏3 (three servers), 原神, 星穹铁道 and 绝区零; no device fingerprint needed. `getGameList` lists Nexus Anima's forum as gid 9 (`hna`); `querySignInStatus` answers for gids 2 and 9 with web cookies; `getUserMissionsState` / `getMissions` show the coin tasks are now only 打卡 (30 coins). Not probed: `sign` (it would act on the account), the forum sign-in (app API, device fingerprint), HoYoLAB (no account). | M5 |
| S11 | An embedded browser through WebView2 (the Edge runtime in Windows), for HoYoLAB's Google / Apple / Facebook / Twitter sign-ins: does `pywebview` + `pythonnet` package with PyInstaller, how much does it add (expected a few MB, against ~220 MB unpacked for QtWebEngine: `Qt6WebEngineCore.dll` is 203 MB), how often is the WebView2 runtime missing on Windows 10, and can the OAuth result (`callback_method=deeplink`, `scheme=about:blank`) be read from its navigation events? **Answered (2026-12-02): yes on all four.** Python 3.14 is fine (pythonnet 3.2.1 supports 3.11–3.15). Installed: pywebview 6.2.1 1.7 MB (with Microsoft's WebView2 wrapper DLLs), pythonnet 650 KB, clr_loader 200 KB, cffi 420 KB. Packaged with PyInstaller 6.22 (its standard hooks find everything): the spike's extra files are 2.8 MB unpacked, 0.9 MB compressed, some of which (ctypes, asyncio) Nanafey already ships, against ~220 MB for QtWebEngine. A hidden window on a local stand-in page saw the `about:blank#access_token=…` hand-off both in `events.loaded` and by polling `get_current_url()`, in about 2 s, from source and from the built exe (Fufu reads the same `about:blank`, then `token=`, in `OverseaOAuthWindow`). Don't touch the WebView2 control from pywebview's worker thread: that hung; its own calls are thread-safe. Runtime: Microsoft has delivered it to Windows 10 Home/Pro since June 2022 and managed devices since January 2023; its docs still say a small number of Windows 10 PCs lack it, so check `HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` (`pv`) first. | M5 |
| S5 | Does every game launch go through elevated HNAUnlocker, so the launcher must always run elevated? **Yes for now:** HNAUnlocker requires administrator rights and Nanafey runs elevated; revisit if HNAUnlocker gains a helper mode. | M2 |
| S6 | QtMultimedia package size for video backgrounds. **Measured (2026-11-29):** PySide6 already ships QtMultimedia and FFmpeg; shipping them adds about 21 MB uncompressed (Qt6Multimedia 1.2 MB, FFmpeg 18 MB: avcodec 13.4, avformat 2.5, avutil 1.1, swscale 0.7, swresample 0.2; plugins 1 MB). The Windows Media Foundation backend avoids FFmpeg, but its WebM/VP9 support depends on the PC. | M3 |

## Upstream policy

The fork will diverge quickly. Pick up framework fixes from `moesnow/March7thAssistant` one by one
(engine, GUI widgets, updater). Don't attempt full merges after M1.
