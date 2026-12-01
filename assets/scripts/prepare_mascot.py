"""从项目作者提供的 PNG 导出桌面端 Q 版插画。"""
import argparse
from pathlib import Path

from PIL import Image

DESTINATION = Path(__file__).resolve().parents[1] / "app/images/mascot"
POSES = {
    "全身站立": "chibi_full", "敲电脑": "chibi_typing", "挥手": "chibi_wave",
    "拿地图发懵": "chibi_lost", "探头比OK": "chibi_ok", "举相机": "chibi_camera",
    "抱礼盒": "chibi_gift", "认真": "chibi_serious", "放大镜": "chibi_search",
    "取景器": "chibi_viewfinder", "云端": "chibi_cloud", "眼花": "chibi_dizzy",
    "下次一定": "chibi_later", "盖章": "chibi_stamp", "吓一跳": "chibi_startled",
    "抱纸箱": "chibi_box",
}


def prepare(source: Path, destination: Path = DESTINATION):
    destination.mkdir(parents=True, exist_ok=True)
    for name, stem in POSES.items():
        with Image.open(source / f"{name}.png") as original:
            rgba = original.convert("RGBA")
        box = rgba.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
        if box is None:
            raise ValueError(f"{name}.png 没有可见内容")
        left, top, right, bottom = box
        cropped = rgba.crop((left - 6, top - 6, right + 6, bottom + 6))
        cropped.thumbnail((512, 512), Image.Resampling.LANCZOS, reducing_gap=None)
        cropped.save(destination / f"{stem}.webp", "WEBP", quality=88, method=6)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.source)
