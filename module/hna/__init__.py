"""Honkai: Nexus Anima specifics: installation discovery, window lookup and launching through HNAUnlocker."""

GAME_EXE = "NexusAnima.exe"
PROCESS_NAME = "NexusAnima"
# Unity product name from NexusAnima_Data/app.info; the client's registry key is HKCU\Software\miHoYo\ABC.
REGISTRY_PATH_CN = r"Software\miHoYo\ABC"
WINDOW_CLASS = "UnityWndClass"
DEFAULT_GAME_PATH = r"C:\Program Files\Nexus Anima\games\NexusAnima Game\NexusAnima.exe"
DEFAULT_LAUNCHER_PATH = r"C:\Program Files\Nexus Anima\launcher.exe"
# What the official launcher (HYP 1.20.1.392) starts the beta with, besides its login telemetry id
# (PLAN.md, S7): the Direct3D 12 renderer. Every launch from Nanafey passes the same.
GAME_ARGUMENTS = ("-force-d3d12",)
