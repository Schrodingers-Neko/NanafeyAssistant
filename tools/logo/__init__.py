# coding:utf-8
"""由源稿 tools/logo/Nanafey.svg 生成 assets/logo 下的应用图标。

用 Edge（或 Chrome）的无头模式把 SVG 渲染成 2048 像素的透明 PNG，再用 Pillow 逐个尺寸缩小后封装成 ICO。
16、20 像素去掉星光（id="sparkles"），否则星光会和线条糊在一起；24 像素起与源稿一致。
只是开发工具，不随应用分发，运行时不会调用。
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name("Nanafey.svg")
LOGO_DIR = ROOT / "assets" / "logo"
MASTER_SIZE = 2048
SMALL_MAX = 20  # 这个尺寸及以下不画星光
ICONS = {
    "Nanafey.ico": (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256),  # 窗口、任务栏、托盘、启动器
    "Terminal.ico": (16, 24, 32, 48, 64, 256),  # Nanafey Assistant.exe
    "Updater.ico": (16, 24, 32, 48, 64, 256),  # Nanafey Updater.exe
}
_SPARKLES = re.compile(r'<g id="sparkles"[^>]*>.*?</g>', re.S)


def find_browser():
    """Edge 或 Chrome 的路径；都没有时返回 None。"""
    candidates = []
    for base in filter(None, (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                              os.environ.get("LOCALAPPDATA"))):
        candidates += [Path(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                       Path(base, "Google", "Chrome", "Application", "chrome.exe")]
    found = next((p for p in candidates if p.is_file()), None)
    return str(found) if found else shutil.which("msedge") or shutil.which("chrome")


def without_sparkles(svg: str) -> str:
    result, count = _SPARKLES.subn("", svg)
    if count != 1:
        raise ValueError('源稿里应当正好有一个 <g id="sparkles"> 分组')
    return result


def render(svg: str, browser: str, size=MASTER_SIZE, timeout=90) -> Image.Image:
    """用无头浏览器把 SVG 渲染成 size×size 的透明 RGBA 图像。"""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "icon.svg").write_text(svg, encoding="utf-8")
        page = folder / "page.html"
        page.write_text("<!doctype html><style>html,body{margin:0;background:transparent}"
                        f"img{{display:block;width:{size}px;height:{size}px}}</style><img src='icon.svg'>",
                        encoding="utf-8")
        shot = folder / "shot.png"
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--default-background-color=00000000",
                        f"--window-size={size},{size}", f"--user-data-dir={folder / 'profile'}",
                        f"--screenshot={shot}", page.as_uri()],
                       check=True, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # msedge.exe 会把工作交给子进程后立即返回，所以等截图写完（文件大小不再变化）。
        deadline, last = time.monotonic() + timeout, -1
        while True:
            current = shot.stat().st_size if shot.exists() else -1
            if current > 0 and current == last:
                break
            if time.monotonic() > deadline:
                raise TimeoutError("浏览器没有在限定时间内输出截图")
            last = current
            time.sleep(0.5)
        with Image.open(shot) as image:
            result = image.convert("RGBA")
        time.sleep(1)  # 等子进程释放临时配置目录，再删除文件夹
    if result.size != (size, size) or result.getpixel((0, 0))[3] != 0:
        raise RuntimeError("截图尺寸不对或背景不透明，请检查浏览器版本")
    return result


def build(output_dir=LOGO_DIR, source=SOURCE, browser=None) -> list[Path]:
    """渲染源稿并写出三个 ICO，返回写出的文件路径。"""
    browser = browser or find_browser()
    if not browser:
        raise FileNotFoundError("没有找到 Edge 或 Chrome，无法渲染 SVG")
    svg = Path(source).read_text(encoding="utf-8")
    full, small = render(svg, browser), render(without_sparkles(svg), browser)
    written = []
    for name, sizes in ICONS.items():
        layers = [(small if size <= SMALL_MAX else full).resize((size, size), Image.LANCZOS) for size in sizes]
        target = Path(output_dir) / name
        largest = layers[-1]
        largest.save(target, format="ICO", sizes=[(s, s) for s in sizes], append_images=layers[:-1])
        written.append(target)
    return written
