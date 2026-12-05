# Changelog

## v0.1.2-alpha

### New icon

- The app has its real icon: a white trefoil knot with a sparkle in each lobe, on a gradient tile in the colours of Nanafey's hair and jacket
- The launcher, assistant and updater programs, and the window, taskbar and tray icons all use it

### Docs

- The README is available in Simplified Chinese, Traditional Chinese, English, Japanese and Korean
- Some wording in the Traditional Chinese docs is corrected, for example 「星布谷地」

## v0.1.1-alpha

The first public test build, for the PC client of the Honkai: Nexus Anima CN "Happiness Test" (幸福测试).

### Home and starting the game

- Home: the game's official background, banners, events / notices / news and official links, with the last content shown when offline. You can use your own picture, a folder slideshow or a video instead
- Home's button follows the game: Install game, Update game, Pre-download, Start game, End game. A game opened another way is recognised too
- Finds installed clients automatically and starts the game the way the official launcher does
- Programs that start with the game, and close with it

### Game files

- Installs, updates and pre-downloads the game from the official servers, and resumes interrupted downloads. Verify game files downloads again only what's missing or damaged
- Download threads, a speed limit and the download cache location are adjustable
- Scheduled runs update the game first

### HNAUnlocker

- Frame rate cap (60 by default, up to 240), field of view and anti-fade, applied at once while the game runs
- Install, update or uninstall the official HNAUnlocker from Settings (SHA-256 checked). It updates by itself when the assistant moves to a newer release
- You confirm its risks once before it's first used. Until then the game starts directly, without changing the game process
- "Enable HNAUnlocker" is the master switch for everything it does; turning it off restores a running game first. Home has a stop button
- Attaches to a game that's already open (automatically if you like), runs in the background and closes with the game. HNAUnlocker's own options are in their own "HNAUnlocker" group

### Miyoushe / HoYoLAB

- Sign in to Miyoushe with a QR code, a texted code or a password, and to HoYoLAB with a HoYoverse account and password or with Google, Apple, Facebook or X. Captchas open in a browser window
- Daily check-in for the miHoYo games on the account: on CN servers Genshin Impact, Honkai: Star Rail, Zenless Zone Zero, Honkai Impact 3rd, Honkai Gakuen 2, Tears of Themis and Petit Planet; on global servers Genshin Impact, Honkai: Star Rail, Zenless Zone Zero, Honkai Impact 3rd and Petit Planet. Pick which games and characters, or check in now; the Accounts page shows today's results and rewards
- A notification and a mark on the sidebar avatar when a sign-in lapses or a check-in didn't finish
- The Accounts page shows your Miyoushe avatar, its frame and the characters on the account
- Only the sign-in credentials are saved, never your password or phone number

### Other

- "Done today" resets at 4:00 server time, converted to your PC's time; global accounts follow their character's server
- A screenshot hotkey and a screenshot gallery: a notification after each save opens the gallery when clicked
- Kept from the base project: scheduled runs, workflows, push notifications, desktop twin, and the screenshot and text recognition tools
- Choose between stable releases and pre-releases ("Settings → Updates → Update Source"; stable only by default)
- Five interface languages: 简体中文, 繁體中文, English, 日本語, 한국어
- Forked from March7thAssistant. Every Honkai: Star Rail task, tool and third-party program is removed, along with cloud gaming, Android devices (ADB), Epic launching and Docker
- Not yet available: account switching, daily note / data center / gacha history, automation tasks (waiting for the official release)

## v0.1.0-alpha

An internal build, never published.
