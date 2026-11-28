"""Nanafey Assistant's name and the online services it talks to.

March7thAssistant's servers (telemetry, announcements, docs site, MirrorChyan resource, GitHub releases)
belong to that project, so a fork must not use them. Each service below stays empty until Nanafey has
its own; code that uses one treats an empty value as "turned off".
"""

APP_NAME = "Nanafey Assistant"
# Executables, matching March7thAssistant's split (see PLAN.md, milestone M8).
LAUNCHER_EXE = "Nanafey Launcher.exe"
ASSISTANT_EXE = "Nanafey Assistant.exe"
UPDATER_EXE = "Nanafey Updater.exe"
# Folder name under %ProgramData% / the user profile for machine-wide markers.
DATA_FOLDER = "NanafeyAssistant"

# "owner/name" of the GitHub repository that publishes releases. Empty: update checks are off.
GITHUB_REPO = ""
# Project homepage shown on the About page. Empty: the button is hidden.
HOMEPAGE_URL = ""
# Published documentation site; doc ids are appended. Empty: "open on website" is hidden.
DOCS_URL = ""
# JSON announcement feed. Empty: no announcements are fetched.
ANNOUNCEMENT_URL = ""
# Anonymous usage statistics endpoints. Empty: telemetry is never sent.
TELEMETRY_ENDPOINT = ""
TELEMETRY_REGISTER_ENDPOINT = ""
# MirrorChyan resource id. Empty: the MirrorChyan update source is unavailable.
MIRRORCHYAN_RESOURCE = ""
