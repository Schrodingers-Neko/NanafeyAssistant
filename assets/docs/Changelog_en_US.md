# Changelog

## v0.1.0-alpha

The first test build, for the PC client of the Honkai: Nexus Anima CN "Happiness Test" (幸福测试).

### Starting the game

- Finds installed clients automatically (official launcher records, uninstall entries and the default folder)
- Starts the game through HNAUnlocker: frame rate cap (default 60, up to 240), field of view and character anti-fade
- HNAUnlocker 0.4.0 or later can run in the background (no window or tray icon); if it fails, the game starts directly, and the log says what was applied
- Changing the frame rate, field of view or anti-fade while the game runs applies it to the running game right away
- Settings can install or update the official HNAUnlocker in one click (SHA-256 checked, installed silently)

### Home

- A new Home page: the official background, banners, events / announcements / news and official links, with the last copy shown offline
- Optional dynamic (video) background and custom background image
- "Game server" setting: follow the client automatically, or choose China / Global; Home's content follows the UI language
- A compact icon sidebar (can be switched back to always expanded), and a choice of Home or Assistant overview at startup

### Other

- Forked from March7thAssistant; removed all Honkai: Star Rail tasks, tools and third-party programs, plus cloud gaming, Android devices (ADB) and Epic launching
- Kept the general framework: scheduled runs, workflows, push notifications, desktop twin, multiple accounts and screenshot tools
- Not available yet: game download / update / repair, account switching, check-in and gacha records, automation tasks (waiting for the official release)
