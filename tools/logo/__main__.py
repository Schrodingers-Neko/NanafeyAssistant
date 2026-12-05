# coding:utf-8
"""应用图标命令行入口：python -m tools.logo（由 tools/logo/Nanafey.svg 重新生成 assets/logo 下的 ICO）"""
import argparse
from pathlib import Path

from . import ICONS, LOGO_DIR, build


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.logo", description="由 SVG 源稿生成应用图标")
    parser.add_argument("--output-dir", type=Path, default=LOGO_DIR, help="ICO 输出目录（默认 assets/logo）")
    parser.add_argument("--browser", help="Edge 或 Chrome 的路径（默认自动查找）")
    args = parser.parse_args(argv)
    for path in build(args.output_dir, browser=args.browser):
        sizes = "、".join(str(s) for s in ICONS[path.name])
        print(f"{path}：{sizes} 像素")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
