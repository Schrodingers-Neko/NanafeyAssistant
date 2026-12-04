"""tools.licenses: the license files of what the package ships, collected from this environment."""
from importlib import metadata

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from tools import licenses


def test_runtime_dependencies_are_followed_with_their_extras():
    found = licenses.bundled([Requirement("requests[socks]==2.34.2")])
    assert {"requests", "urllib3", "pysocks"} <= set(found)   # PySocks only through the socks extra
    assert "pyside6" not in found


def test_the_package_gets_every_license_and_an_index(tmp_path):
    out = tmp_path / "licenses"
    (out / "stale").mkdir(parents=True)
    packages = licenses.collect(out)
    names = {canonicalize_name(p.name) for p in packages}
    # Python is inside the exe; Qt is the LGPL part. PyInstaller (its bootloader) only where it's installed:
    # the build environment, not CI's test job.
    assert {"python", "pyside6-essentials", "requests"} <= names
    try:
        metadata.distribution("pyinstaller")
        assert "pyinstaller" in names
    except metadata.PackageNotFoundError:
        assert "pyinstaller" not in names
    assert not (out / "stale").exists()
    index = (out / "README.md").read_text(encoding="utf-8")
    assert "| requests |" in index and "LGPL-3.0" in index
    with_files = [p for p in packages if p.files]
    assert len(with_files) >= 0.9 * len(packages)
    for package in with_files:
        folder = out / f"{package.name}-{package.version}"
        assert len(list(folder.iterdir())) == len(package.files)
