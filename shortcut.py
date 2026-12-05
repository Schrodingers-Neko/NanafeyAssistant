"""快捷方式的启动程序（打包为没有窗口、不需要管理员权限的 Nanafey Shortcut.exe），见 utils/shortcut_start.py。"""
import os
import sys

os.chdir(os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__)))

from utils.shortcut_start import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
