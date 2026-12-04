# FAQ

> This document was translated from the Simplified Chinese version using AI. Last updated: 2026-12-03. If anything differs, the Simplified Chinese version takes precedence.

### Q: Nothing happens when I click "Start game", or the game can't be found?

A: Open "Settings → Run mode → Game Path" and check that you picked the game itself, `NexusAnima.exe`, not the launcher. If the path changed (for example, you moved the game folder), choose it again. If the game isn't installed yet, the Home button shows "Install game"; click it to download.

### Q: Frame rate, field of view or anti-fade isn't working?

A: First look at HNAUnlocker's status above the Home button:

- "HNAUnlocker is off": HNAUnlocker is turned off (Home's stop button turns it off too). Click it to go to settings and turn on "Enable HNAUnlocker".
- "HNAUnlocker needs confirming": before HNAUnlocker is first used, you confirm its risks once. Click it to read and confirm. Until then the assistant starts the game directly without changing the game process (scheduled runs too).
- "HNAUnlocker not installed": click it to go to settings and install it. It also shows after uninstalling HNAUnlocker ("Settings → Game and launch → HNAUnlocker program"); its settings turn grey but are kept, and come back when you install it again.
- "HNAUnlocker not applied": the game was opened outside the assistant; click it to attach to the game. You can also turn on "Attach to an already open game automatically" in "Settings → Game and launch".
- "… available": click it to go to settings and update.

Frame rate, field of view and anti-fade are under "Settings → Game and launch → Enable HNAUnlocker". HNAUnlocker's own options, such as installing, uninstalling and running in the background, are in the "HNAUnlocker" group below it.

### Q: Updating or downloading the game is slow or fails midway?

A: Downloads resume. After you pause, close the assistant or lose your connection, click "Update Game" or "Install game" again and it continues from what was already downloaded. If the speed is unstable, lower "Download threads" in "Settings → Game and launch", or move the "Download cache location" to a larger, faster drive. If the game behaves oddly, click "Verify game files" to download again only the missing or damaged parts.

### Q: Miyoushe / HoYoLAB sign-in fails?

A:

- When the QR code has expired, scan a new one with the Miyoushe app.
- If the sign-in window won't open, the Microsoft Edge WebView2 runtime may be missing. Sign in with a phone code or password instead.
- HoYoLAB can't sign in with third-party accounts such as Google or Apple directly. Set a password in the HoYoverse account center first, then sign in with it.
- When it says you've been signed out, sign in again on the Accounts page.

The assistant saves only the sign-in credentials, never your password or phone number.

### Q: "Done today" switches over at the wrong time?

A: Every server starts a new day at 4:00 its own time: CN at 4:00 Beijing time, and the global America, Europe, Asia and TW/HK/MO servers each in their own time zone. The assistant converts this to your PC's time, so there's nothing to set. For a global account signed in to HoYoLAB, the server is read from your character; if it can't be, choose it in "Settings → Game and launch → Global server" or in the account's "More settings".

### Q: Check-in says there's no game to check in for?

A: Honkai: Nexus Anima will be added once it is officially released and has a check-in event. For now you can check in for other games on the same Miyoushe / HoYoLAB account; tick them in the account's "Daily check-in settings…".

### Q: The assistant often fails to update or downloads slowly?

A: First fill in a proxy in "Settings → Updates → Download Proxy", or leave it empty to use the system proxy. If GitHub access is limited, you can also fill in your own token in "Settings → Updates → GitHub Token" to raise the request limit. If it still fails, download the full package manually from [Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases/latest), extract it and overwrite your existing folder.

### Q: The assistant starts slowly, can't find an executable, or keeps getting deleted by antivirus?

A: Add the assistant's folder to your antivirus exclusions (allow list, trusted zone), then extract the package over it once more.

Windows Security: `Virus & threat protection` → `Manage settings` → `Add or remove exclusions`. If it's still blocked, you may also need to turn off `App & browser control` → `Smart App Control settings`.

### Q: Can I still use the keyboard and mouse once a run starts?

A: The local game runs in the foreground by default, so don't use the keyboard or mouse during a run. To keep using your computer while it runs, you can choose:

- **Windows background mode (recommended)**: choose "Background" in "Settings → Run mode → Local control mode". The game window can stay behind other windows but can't be minimized, and the system must stay unlocked during the run.
- **Desktop twin**: run the assistant and the game on a separate Windows desktop, leaving your current desktop free.
- **Local multi-user remote desktop (advanced)**: run in another Windows user session; this needs system components to be modified.

See [Background Running](/assets/docs/Background.md) for details.

### Q: Screenshot recognition is inaccurate with filters, FPS counters or performance overlays on?

A: These tools draw text over the game or change its colors, which affects the assistant's image recognition and OCR. Common ones are `NVIDIA game filters`, `HDR`, `MSI Afterburner`, `RTSS` and overlays that show `FPS / CPU / GPU`, as well as eye-care, vivid or color-enhancement modes that come with laptops.

Turn these off and try again. You can open `Toolbox → Game Screenshot` to check whether the image the assistant gets is clean.

### Q: Memory use keeps growing, or the game crashes?

A: First switch "Settings → Advanced → OCR Acceleration Mode" to `CPU (ONNXRuntime)` and run again. If the problem goes away, the previous mode isn't compatible with your computer; keep ONNXRuntime CPU.

### Q: The window flashes and closes when I double-click, or the graphical interface won't open?

A: Start it from a terminal so you can see the error. Open PowerShell as administrator, go to the assistant's folder and run:

```powershell
& '.\Nanafey Launcher.exe' -S
```

If you see an error, troubleshoot based on it. Common causes are missing permissions, antivirus deleting files, or blocked dependencies.

If the graphical interface crashes and the terminal shows no error, look at `userdata\logs\crash.log` (with a custom data directory, its location is the `logs_dir` returned by `nanafey.exe --status`). If the log has 「图形界面启动」 (GUI started) without a matching 「图形界面退出」 (GUI exited), the program was ended by something outside it, such as antivirus, or crashed in a way that couldn't be caught.

### Q: How do I report a problem to the developers?

A: In "Settings → Data and backups", choose "Export diagnostic bundle". It hides tokens, passwords, cookies and push keys, then packs your settings and the log of the last run. Then describe the problem in [Issues](https://github.com/Schrodingers-Neko/NanafeyAssistant/issues) and attach the bundle.
