import re
from pathlib import Path

from PIL import Image
from PySide6.QtGui import QImage, QImageReader

from app.common.mascot import Mascot, load_mascot, mascot_path
from app.overview.greeting import SQUASH_WIDTH
from app.setup.rail import StepRail
from assets.scripts.prepare_mascot import POSES, prepare
from module.overview.samples import sample_snapshot


def test_all_assets():
    directory = Path(mascot_path(Mascot.FULL)).parent
    names = {p.stem for p in directory.glob("*.webp")}
    readme = (directory / "README.md").read_text(encoding="utf-8")
    assert names == {m.value for m in Mascot} == set(POSES.values()) == set(re.findall(r"(chibi_\w+)\.webp", readme))
    assert len(names) == 15
    assert b"webp" in [bytes(fmt) for fmt in QImageReader.supportedImageFormats()]
    assert sum(p.stat().st_size for p in directory.glob("*.webp")) < 1_200_000
    for pose in Mascot:
        img = QImage(mascot_path(pose))
        assert img.hasAlphaChannel() and max(img.width(), img.height()) == 512


def test_setup_rail_fits_every_pose(qtbot):
    rail = StepRail(5)
    qtbot.addWidget(rail)
    for pose in Mascot:
        rail.setPose(pose)
        assert rail.mascot.pose() is pose
        assert rail.mascot.imageRect().width() * (1 + SQUASH_WIDTH) <= rail.width()


def test_prepare_and_cache(tmp_path, monkeypatch, qapp):
    source = tmp_path / "source"
    source.mkdir()
    for name in POSES:
        original = Image.new("RGBA", (620, 690))
        original.paste((255, 70, 80, 255), (8, 10, 412, 610))
        original.save(source / f"{name}.png")
    monkeypatch.chdir(tmp_path)
    dest = Path(mascot_path(Mascot.FULL)).parent
    prepare(source, dest)
    path = Path(mascot_path(Mascot.FULL))
    first = path.read_bytes()
    prepare(source, dest)
    assert path.read_bytes() == first
    pix = load_mascot(Mascot.FULL, 120, 1.5)
    assert pix.height() == 180 and pix.devicePixelRatio() == 1.5
    assert load_mascot(Mascot.FULL, 120, 1.5).cacheKey() == pix.cacheKey()
