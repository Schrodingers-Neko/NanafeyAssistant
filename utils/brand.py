"""Nanafey Assistant's name and the online services it talks to.

March7thAssistant's servers (telemetry, announcements, docs site, MirrorChyan resource, GitHub releases)
belong to that project, so a fork must not use them. Each service below points at Nanafey's own, or stays
empty until Nanafey has one; code that uses one treats an empty value as "turned off".
"""

APP_NAME = "Nanafey Assistant"
# Executables, matching March7thAssistant's split (see PLAN.md, milestone M8).
LAUNCHER_EXE = "Nanafey Launcher.exe"
ASSISTANT_EXE = "Nanafey Assistant.exe"
UPDATER_EXE = "Nanafey Updater.exe"
# Folder name under %ProgramData% / the user profile for machine-wide markers.
DATA_FOLDER = "NanafeyAssistant"

# "owner/name" of the GitHub repository that publishes releases. Empty: update checks are off.
GITHUB_REPO = "Schrodingers-Neko/NanafeyAssistant"
# Prefix of a GitHub API proxy tried alongside api.github.com (for regions where GitHub is slow), for
# example "https://proxy.example.org/". Empty: only the official API is used. March7thAssistant's
# community proxy belongs to that project, so it is not used here.
GITHUB_API_MIRROR = ""
# Project homepage shown on the About page. Empty: the button is hidden.
HOMEPAGE_URL = "https://github.com/Schrodingers-Neko/NanafeyAssistant"
# Where users report problems (Help's "没找到答案？" card). Empty: only the log-folder link is shown.
ISSUES_URL = "https://github.com/Schrodingers-Neko/NanafeyAssistant/issues"
# Community links on the About page. Empty: the card is hidden. M7A's QQ group and Bilibili account
# belong to that project.
QQ_GROUP_URL = ""
BILIBILI_URL = ""
# Published documentation site; doc ids are appended. Empty: "open on website" is hidden.
DOCS_URL = ""
# JSON announcement feed. Empty: no announcements are fetched.
ANNOUNCEMENT_URL = ""
# Anonymous usage statistics endpoints. Empty: telemetry is never sent.
TELEMETRY_ENDPOINT = ""
TELEMETRY_REGISTER_ENDPOINT = ""
# MirrorChyan resource id. Empty: the MirrorChyan update source is unavailable and its settings are hidden.
MIRRORCHYAN_RESOURCE = ""
