# Tutorial

> This document was translated from the Simplified Chinese version using AI. Last updated: 2026-12-02. If anything differs, the Simplified Chinese version takes precedence.

## Before You Run

Only the Windows PC client of Honkai: Nexus Anima (`NexusAnima.exe`) is supported for now.

You can already use: starting the game; installing, updating and pre-downloading the game; Miyoushe / HoYoLAB sign-in and daily check-in; scheduled runs; workflows; notifications; the screenshot hotkey and screenshot gallery. In-game automation tasks will be added after the game's official release.

Frame rate, field of view and anti-fade come from HNAUnlocker. Once you turn on "Settings → Game and launch → Enable HNAUnlocker", they are applied automatically when the game starts.

To keep using your computer while a task runs, turn on Windows background mode in "Settings → Run mode → Local control mode". If you don't want your current desktop used at all, you can use the desktop twin or a local multi-user remote desktop. See [Background Running](/assets/docs/Background.md).

## Where Your Data Is Saved

Settings, accounts, workflows and run history are saved in the `userdata` folder of the program directory by default. Logs are in `userdata/logs/`, and screenshots saved with the screenshot hotkey are in `userdata/screenshots/` by default.

In "Settings → Data and backups" you can open the data folder, back up your data, restore from a backup, or import settings from an older assistant folder. When you need to send a problem to someone, choose "Export diagnostic bundle"; it hides tokens, passwords, cookies and push keys first.

To use a separate data directory, start with `--data-dir "D:\Nanafey-data"` or set the environment variable `NANAFEY_DATA_DIR`.

## Download and Installation

Open [Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases/latest) and download the full package named like `NanafeyAssistant_full.zip` or `NanafeyAssistant_full.7z`.

After downloading, right-click and choose "Extract All", or extract it with an archive tool. Don't run it from inside the archive. The extracted folder usually contains:

- `Nanafey Launcher.exe`: the graphical interface
- `Nanafey Assistant.exe`: the command-line version
- `Nanafey Updater.exe`: the updater
- `nanafey.exe`: the command for scripts and AI assistants
- `assets`, `libraries`

Double-click `Nanafey Launcher.exe` to open the graphical interface, and accept the disclaimer.

> This program is a free, open-source project. If you paid for it, please ask for a refund right away.

### First-time Setup Wizard

The first time you open the main window normally, the setup wizard appears. It walks you through where the game is, what to do, when to run and how to notify you. You can skip the notification step.

Each step is saved when you click "Next". If you close the wizard halfway, the steps you already saved are kept. You can open it again later from "Settings → Advanced → Setup wizard".

### Launch from Command Line

To use the assistant with Windows Task Scheduler or scripts, run `Nanafey Assistant.exe`. `Nanafey Launcher.exe` can also open the graphical interface and start a given task at the same time.

Run it from PowerShell, Windows Terminal or CMD opened as administrator. On Windows 11 24H2 or later with [Sudo for Windows](https://learn.microsoft.com/windows/advanced-settings/sudo/) enabled, you can also use `sudo`.

Common examples:

- `Nanafey Launcher.exe -h`: show help
- `Nanafey Launcher.exe game`: open the graphical interface and start the game
- `Nanafey Launcher.exe --start-game`: open the graphical interface and launch the game the same way as the Home button (if the game needs an update or install, it only tells you and downloads nothing)
- `Nanafey Launcher.exe --workflow="Workflow name" -e`: open the graphical interface, run the named workflow, and exit after it finishes successfully
- `Nanafey Launcher.exe main -e`: full run, then exit the program after it finishes normally

Common task names: `main` (full run), `game` (start the game), `game_update` (update the game), `game_pre_download` (pre-download the game), `daily_checkin` (Miyoushe / HoYoLAB check-in), `notify` (test notifications). Run `Nanafey Launcher.exe -l` to see the current list.

## Home and Sidebar

From top to bottom, the sidebar has Home, Assistant overview, Tasks, Run, Gacha history, Toolbox, Workflow and Help. The account card and Settings are at the bottom. Click the search box or press `Ctrl+K` to find settings, tasks, tools and help sections. Use the arrow keys to pick a result, Enter to open it and Esc to close.

`Home` shows the game's official background, event banners and news. The button at the bottom right changes with the game's state: "Install game", "Update Game", "Start game" or "End game". When a pre-download is available, a "Pre-download" button appears next to it. HNAUnlocker's status is shown above the button; click it to install or update HNAUnlocker or open its settings.

`Assistant overview` shows the current run status, the last run and the next scheduled run. When ready, click "Start full run" in the greeting area, or click "Run one task" to pick a single task. Right-click the greeting area to change the background or show or hide the chibi.

### Full Run

`Full Run` runs what you've turned on, in order: it checks in and updates the game if those are set, then starts the game. In-game automation tasks will join the full run after the official release.

### Game Files

In "Settings → Game and launch" you can install, update, verify and pre-download the game.

- **Update and pre-download**: if you pause or close the assistant midway, the download resumes from what was already downloaded next time.
- **Verify game files**: checks every file and downloads again only the missing or damaged parts.
- **Update the game automatically before tasks**: when on, a full run first updates the game to the latest version. If it takes longer than the update time limit, it stops for now and continues next time.
- **Download threads**, **download speed limit (MB/s)** and **download cache location** can be adjusted for your network and disk.

In "Programs that start with the game" you can add tools such as screen recorders, voice chat or frame-rate tools; they open automatically when the game starts. Turn on "Close with the game" to also close the one the assistant started when the game exits.

### Miyoushe / HoYoLAB Sign-in and Check-in

On the Accounts page, click "Sign in to Miyoushe / HoYoLAB". For the CN server, scan the QR code with the Miyoushe app or sign in with a phone verification code; for the global server, sign in with your HoYoverse account and password. After signing in, your avatar and nickname are shown, and your Honkai: Nexus Anima characters are found by UID. The assistant saves only the sign-in credentials, never your password or phone number.

After signing in, click "Check in now", or open "Daily check-in settings…" to choose which games to check in for, and choose "Check in automatically every day while Nanafey is open" or "Check in at the start of a full run". Honkai: Nexus Anima will be added once it is officially released and has a check-in event.

### Toolbox

- **Screenshots**: view game screenshots saved with the screenshot hotkey; you can copy them, open their folder or delete them.
- **Game screenshot**: click "Capture game window" to check the image the assistant gets, or "Choose image manually" to open a local image. Either way, you can select text in it for OCR.
- **Desktop twin**: run the assistant and the game on a separate Windows desktop. See [Desktop Twin](/assets/docs/DesktopTwin.md).

The screenshot hotkey is `F12` by default. Change it in "Settings → Hotkeys → Screenshot key"; the save location is in "Settings → Hotkeys → Screenshot folder".

## Workflows

`Workflows` in the sidebar lets you chain steps such as image clicks, text clicks, coordinate clicks, waits, key presses and notifications into your own workflow. It also supports control logic such as `if`, `for`, `while`, `break` and `continue`.

When you start, try a very short workflow first, for example: find a button, click it, wait 1 second. While debugging, use "Run Selected Step" to make sure one step is stable before you extend the workflow.

For details, see the [Workflow Tutorial](/assets/docs/Workflow.md).

## Configuration Guide

Open "Settings" at the bottom of the sidebar and choose a category on the left, or search for a setting by name.

### Run Page

Open "Run" in the sidebar to switch between three sections.

- **Current run** shows the step being run and the elapsed time. The log shows "Important" by default; choose "All" for detailed output or "Warnings and errors" to focus on problems. Click "Open Log Folder" to find the full log.
- **Run history** lists results by day. Click a record to see its steps, the reason it failed and its log.
- **Schedule** shows the plan for the seven days starting today. Click "Add schedule" to set the task, weekdays and time.

If you want to keep using the computer this time, click "Skip this time" at the bottom of the current run card. It affects only this run.

#### Log Level

In "Settings → Advanced → Log Level", the default `Simple` is usually fine. When something goes wrong, switch to `Detailed` to make troubleshooting easier.

#### Game Path

Choose the game in "Settings → Run mode → Game Path". If you've started the game before opening the assistant, the game path is usually found automatically. When choosing it yourself, pick the game itself, `NexusAnima.exe`, not the launcher.

#### After Task Completion

In "Settings → After tasks finish → After Task" you can choose `None`, `Exit`, `Shutdown`, `Sleep`, `Hibernate`, `Restart`, `Log off`, `Turn off Monitor`, `Run Script`, `Loop` and more.

`Exit` means exiting the game, and `Run Script` needs a path. `Shutdown`, `Sleep` and similar actions show a prompt and wait for a while first, so you can cancel.

#### Scheduled Run

In "Run → Schedule", click "Add schedule". The graphical interface must stay open; you can minimize it to the tray.

Schedules can:

- start a built-in task, such as `Full Run`, `Launch` or `Update Game`;
- start an external program or script;
- run on any days from Monday to Sunday (every day by default);
- force-stop a single schedule after a timeout;
- send a notification, run an after-task action or end a given process when finished.

Schedules trigger when the minute of the system clock changes. Nothing runs in the minute when the graphical interface opens; matching starts from the next minute, and missed schedules are not run later, so open the assistant before the scheduled time. "Run Now" isn't limited by this.

Click "More → Duplicate" on the right of a schedule to open a window with the same contents. Change the time or weekdays, then click "Confirm" to add it.

### Startup and Permissions

In "Settings → Advanced → Startup and permissions":

- `Launch on User Login`: opens the assistant automatically after you sign in to Windows, without a UAC prompt. Click "Config" to choose whether to open the graphical interface, whether to minimize to the tray, and which task to run. For fully unattended runs, you also need to set up Windows automatic sign-in yourself.
- `Run Without UAC Prompts`: when on, AI assistants or scripts that run tasks through `nanafey.exe`, and the assistant's shortcuts, no longer get a UAC prompt. Before you turn it on, the risk is explained: other programs running under your account on this computer could also get administrator rights through the assistant. Turn it on only on your own computer and only if you trust the AI assistant you use. See [AI Assistant](/assets/docs/Agent.md).
- `Shortcuts`: click "Create" to put a shortcut on the desktop or in the Start menu (the "Nanafey Assistant" folder) that opens the assistant, launches the game like the Home button, or runs a task or workflow directly (you can choose to close the assistant when it finishes). The "Create Shortcut" button on the Workflow page and "Create Shortcut…" in the Overview's task menu open the same window. If a workflow is renamed or deleted, its old shortcut says the workflow can't be found and runs nothing else. The assistant needs administrator rights, so Windows asks for permission each time you open a shortcut; with "Run Without UAC Prompts" above turned on it no longer asks, for shortcuts you already made too (shortcuts made by earlier versions need to be made again). When a shortcut runs a task or workflow, the "After tasks finish" action (for example, shutting down) still applies.

Keep `OCR Acceleration Mode` on `Auto`. If you see recognition problems, crashes or high memory use, switch to `CPU (ONNXRuntime)`.

### Notifications

Open "Settings → Push Notification", choose a channel and fill in what it needs. After saving, you can test, edit, disable or delete it in the channel list. Supported channels include:

- Native Windows notifications
- Telegram
- Matrix
- ServerChan Turbo
- ServerChan³
- Bark
- SMTP (email)
- OneBot
- QQ official bot
- Go-cqhttp
- DingTalk
- Pushplus
- Qmsg
- WeCom bot / WeCom app
- Gotify
- Discord
- Pushdeer
- Feishu
- MeoW
- KOOK
- Webhook
- Custom notification

You can also set the `Notification Level`, `Notification merge`, `Send images with notifications` and `Notification Format`. Whether images are sent depends on the channel and your settings.

### Hotkeys

Stop task, pause / resume task and the screenshot hotkey are in "Settings → Hotkeys". Stop and pause are global hotkeys and also work while the assistant is in the background.

### Multiple Accounts

The Accounts page lists your game accounts. Usually you add them by signing in to Miyoushe / HoYoLAB and clicking a character that was found; you can also import the game's current login from the add menu.

With two or more accounts, you can save each account's game login in its details and turn on "Account rotation" to run them in order. During rotation, the assistant closes the game, writes back the next account's login, then starts the game. If one account fails, the reason is recorded and the remaining accounts continue.

Saved passwords are encrypted with Windows DPAPI, and only the current Windows user can decrypt them. After moving to another computer or Windows user, save them again.

## Update

When the new-version prompt appears, click download. You can also click "Check for Updates" in "Settings → About", or double-click `Nanafey Updater.exe` manually.

Only stable releases are offered by default. To try alpha / beta pre-releases early, choose "Pre-release" next to "Settings → Updates → Update Source"; pre-releases may be unstable.

To update manually, download the full package named like `NanafeyAssistant_full.zip`, extract it and overwrite your existing folder.
