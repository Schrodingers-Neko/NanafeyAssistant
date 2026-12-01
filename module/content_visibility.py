"""Visibility predicates shared by the desktop builders and the Qt-independent search index."""
from dataclasses import dataclass
import sys

from module.connection_values import configured_backend, configured_profile
from module.content_pages import PAGE_BY_ID
from utils.desktop_twin import in_desktop_twin

# Task pages and settings shown in touch mode. Nexus Anima task pages are added in milestone M7.
TOUCH_PAGES: set[str] = set()
TOUCH_HIDDEN: set[str] = set()


@dataclass(frozen=True)
class Visibility:
    backend: str
    touch: bool
    windows: bool
    invalid: bool
    known_strategy: bool
    twin: bool

    @classmethod
    def read(cls, config, platform=None):
        windows = (platform or sys.platform) == "win32"
        backend, profile = configured_backend(config), configured_profile(config)
        invalid_backend = backend != "local"
        if invalid_backend:
            backend = "local"
        invalid_profile = profile != "pc_1080"
        return cls(backend, False, windows, invalid_backend or invalid_profile, True, in_desktop_twin())

    def page(self, page):
        if page == "accounts":
            return True
        return not self.touch or getattr(PAGE_BY_ID.get(page), "kind", None) != "task" or page in TOUCH_PAGES

    def setting(self, item):
        if not self.page(item.page):
            return False
        if item.page == "run_mode" and item.section != "header":
            return item.section == self.backend and (item.section != "local" or self.windows)
        if item.id in {"update_via_launcher", "launcher_path", "launcher_title_name", "update_game_timeout",
                       "download_threads", "download_speed_limit", "download_cache_dir", "game_companions",
                       "screenshot_hotkey_enable", "hotkey_screenshot", "screenshot_folder",
                       "auto_lower_graphics_enable", "auto_set_resolution_enable"}:
            return self.backend == "local" and self.windows
        if item.id in {"autostart_open_gui", "uacFreeCard", "debug_mode_enable", "notify_winotify_enable"}:
            return self.windows
        if self.touch and item.id in TOUCH_HIDDEN:
            return False
        return True

    def tool(self, key):
        if key == "desktop_twin":
            return not self.twin
        return True
