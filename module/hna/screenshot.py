"""Save a picture of the game window (PLAN.md, M6: the screenshot hotkey and the gallery).

The game draws with Direct3D 12, so the window is captured with PrintWindow's full-content mode (what
M7A's background screenshots use) and, if that comes back black, from the screen when the game is in
front. Never raises for a missing window or a failed capture: capture() returns None and says why.
"""
from __future__ import annotations

import os
import sys
import time

FOLDER_KEY = "screenshot_folder"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")


def default_folder():
    pictures = os.path.join(os.path.expanduser("~"), "Pictures")
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            buffer = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_MYPICTURES = 0x27: follows a Pictures folder the user moved.
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x27, None, 0, buffer) == 0 and buffer.value:
                pictures = buffer.value
    except Exception:
        pass
    return os.path.join(pictures, "Nanafey Assistant")


def folder(config) -> str:
    chosen = config.get_value(FOLDER_KEY) or ""
    return chosen if isinstance(chosen, str) and os.path.isabs(chosen) else default_folder()


def new_path(target, *, now=None):
    """A free file name like NexusAnima_20261201_093015.png."""
    stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
    path = os.path.join(target, f"NexusAnima_{stamp}.png")
    count = 2
    while os.path.exists(path):
        path = os.path.join(target, f"NexusAnima_{stamp}_{count}.png")
        count += 1
    return path


def _mostly_black(image):
    small = image.convert("L").resize((32, 18))
    return max(small.getdata()) < 8


def _print_window(hwnd):
    import ctypes
    import win32gui
    import win32ui
    from PIL import Image
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return None
    window_dc = win32gui.GetWindowDC(hwnd)
    source = win32ui.CreateDCFromHandle(window_dc)
    memory = source.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(source, width, height)
        memory.SelectObject(bitmap)
        # 3 = PW_CLIENTONLY | PW_RENDERFULLCONTENT: the client area, rendered even for DirectX.
        ok = ctypes.windll.user32.PrintWindow(hwnd, memory.GetSafeHdc(), 3)
        info = bitmap.GetInfo()
        image = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bitmap.GetBitmapBits(True),
                                 "raw", "BGRX", 0, 1)
        return image.copy() if ok == 1 else None
    finally:
        win32gui.DeleteObject(bitmap.GetHandle())
        memory.DeleteDC()
        source.DeleteDC()
        win32gui.ReleaseDC(hwnd, window_dc)


def _from_screen(hwnd):
    import mss
    import win32gui
    from PIL import Image
    if win32gui.GetForegroundWindow() != hwnd:
        return None
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    x, y = win32gui.ClientToScreen(hwnd, (left, top))
    with mss.mss() as screen:
        shot = screen.grab({"left": x, "top": y, "width": right - left, "height": bottom - top})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def capture(target, *, find=None, grab=None, fallback=None, now=None):
    """Capture the game window into the folder `target`. Returns (path, "") or (None, reason) with reason
    "no_game" (no game window), "failed" (the capture came back empty) or "folder" (can't save there)."""
    if find is None:
        from .window import find_window
        find = find_window
    hwnd, _title = find()
    if not hwnd:
        return None, "no_game"
    image = None
    try:
        image = (grab or _print_window)(hwnd)
    except Exception:
        image = None
    if image is None or _mostly_black(image):
        try:
            image = (fallback or _from_screen)(hwnd) or image
        except Exception:
            pass
    if image is None or _mostly_black(image):
        return None, "failed"
    try:
        os.makedirs(target, exist_ok=True)
        path = new_path(target, now=now)
        image.save(path, "PNG")
    except OSError:
        return None, "folder"
    return path, ""


def images(target, limit=500):
    """The pictures in a folder, newest first (paths)."""
    try:
        entries = [entry for entry in os.scandir(target)
                   if entry.is_file() and entry.name.lower().endswith(IMAGE_SUFFIXES)]
    except OSError:
        return []
    entries.sort(key=lambda entry: entry.stat().st_mtime, reverse=True)
    return [entry.path for entry in entries[:limit]]


def to_recycle_bin(path):
    """Move a picture to the Recycle Bin (Windows), so a delete can be undone. Returns True on success."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
    operation = SHFILEOPSTRUCTW(None, FO_DELETE, os.path.abspath(path) + "\0", None,
                                FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation)) == 0 and not os.path.exists(path)
