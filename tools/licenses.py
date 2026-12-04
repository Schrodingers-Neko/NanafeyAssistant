"""Collect the license files of everything the packaged build ships (PLAN.md Phase D, THIRD_PARTY_NOTICES).

The release workflow runs `python -m tools.licenses <package>/licenses` in the build environment. It walks
the runtime dependencies in pyproject.toml (with their extras and markers, transitively), copies each
installed distribution's own license files into `<name>-<version>/`, adds Python's license and
PyInstaller's (its bootloader is inside every exe), and writes `README.md`: one row per package with its
version, license and home page. A package whose wheel carries no license file is listed with what its
metadata says, and named on the console, so it can be looked at; it doesn't stop the build.
"""
from __future__ import annotations

import re
import shutil
import sys
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
LICENSE_NAMES = re.compile(r"^(licen[cs]e|copying|notice|authors|copyright)", re.I)
# Some wheels keep theirs in the package folder instead (pywin32, ONNX Runtime's third-party notices).
PACKAGE_LICENSE = re.compile(r"^(licen[cs]e|copying|thirdpartynotices)", re.I)
# In the exe, not imported: PyInstaller's bootloader (GPL-2.0-or-later with the bootloader exception).
ALSO_BUNDLED = ("pyinstaller",)


@dataclass
class Package:
    name: str
    version: str
    license: str
    url: str
    files: list[Path] = field(default_factory=list)


def runtime_requirements(pyproject=ROOT / "pyproject.toml"):
    data = tomllib.loads(Path(pyproject).read_text(encoding="utf-8"))
    return [Requirement(text) for text in data["project"]["dependencies"]]


def _applies(requirement, extras):
    if requirement.marker is None:
        return True
    return any(requirement.marker.evaluate({"extra": extra}) for extra in (extras or {""}))


def bundled(requirements, find=metadata.distribution):
    """{canonical name: (distribution, extras)} for the requirements that apply here, transitively."""
    found, queue = {}, [(r, set()) for r in requirements if _applies(r, set())]
    while queue:
        requirement, _ = queue.pop()
        key = canonicalize_name(requirement.name)
        try:
            dist = find(requirement.name)
        except metadata.PackageNotFoundError:
            continue  # An optional dependency this platform doesn't install
        extras = set(requirement.extras)
        if key in found:
            if extras <= found[key][1]:
                continue
            extras |= found[key][1]
        found[key] = (dist, extras)
        for text in dist.requires or ():
            child = Requirement(text)
            if _applies(child, extras):
                queue.append((child, set()))
    return found


def _license_text(meta):
    expression = meta.get("License-Expression")
    if expression:
        return expression
    text = (meta.get("License") or "").strip()
    if text and "\n" not in text and len(text) <= 80:
        return text
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or () if c.startswith("License ::")]
    return ", ".join(c for c in classifiers if c != "OSI Approved") or (text.splitlines()[0][:80] if text else "")


def _home(meta):
    for value in meta.get_all("Project-URL") or ():
        label, _, url = value.partition(",")
        if label.strip().lower() in ("source", "source code", "repository", "homepage", "home", "code"):
            return url.strip()
    return (meta.get("Home-page") or "").strip()


def describe(dist) -> Package:
    meta = dist.metadata
    files = []
    for entry in dist.files or ():
        parts = Path(str(entry)).parts
        in_dist_info = parts and parts[0].endswith(".dist-info")
        if in_dist_info and ("licenses" in parts[1:-1] or LICENSE_NAMES.match(parts[-1])):
            files.append(Path(dist.locate_file(entry)))
        elif len(parts) == 2 and PACKAGE_LICENSE.match(parts[-1]):
            files.append(Path(dist.locate_file(entry)))
    return Package(meta["Name"], dist.version, _license_text(meta), _home(meta), sorted(set(files)))


def python_package() -> Package:
    text = Path(sys.base_prefix) / "LICENSE.txt"
    version = ".".join(map(str, sys.version_info[:3]))
    return Package("Python", version, "PSF-2.0", "https://www.python.org/", [text] if text.is_file() else [])


def collect(out, requirements=None, find=metadata.distribution) -> list[Package]:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    found = bundled(runtime_requirements() if requirements is None else requirements, find)
    for name in ALSO_BUNDLED:
        try:
            found.setdefault(canonicalize_name(name), (find(name), set()))
        except metadata.PackageNotFoundError:
            pass
    packages = [python_package()] + sorted((describe(d) for d, _ in found.values()), key=lambda p: p.name.lower())
    for package in packages:
        folder = out / f"{package.name}-{package.version}"
        for file in package.files:
            target = folder / file.name
            if target.exists():  # Same file name from two folders (win32/license.txt, pythonwin/license.txt)
                target = folder / f"{file.parent.name}-{file.name}"
            folder.mkdir(exist_ok=True)
            shutil.copy2(file, target)
    (out / "README.md").write_text(_index(packages), encoding="utf-8")
    return packages


def _index(packages):
    rows = ["# Third-party licenses", "",
            "Nanafey Assistant (GPL-3.0) ships the packages below inside its programs. Each folder here holds "
            "the license files that package ships; see THIRD_PARTY_NOTICES.md for the projects Nanafey is "
            "based on. Qt for Python (PySide6, Shiboken6) is used under the LGPL-3.0: its source is at "
            "https://code.qt.io/cgit/pyside/pyside-setup.git/ and the Qt libraries are separate DLLs in the "
            "package that can be replaced.", "",
            "| Package | Version | License | Home page | Files |", "|---|---|---|---|---|"]
    for p in packages:
        files = ", ".join(f.name for f in p.files) or "none in the package; see its home page"
        rows.append(f"| {p.name} | {p.version} | {p.license or 'see home page'} | {p.url} | {files} |")
    return "\n".join(rows) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python -m tools.licenses <output folder>")
        return 2
    packages = collect(argv[0])
    missing = [f"{p.name} {p.version} ({p.license or 'no license in metadata'})" for p in packages if not p.files]
    print(f"{len(packages)} packages, license files for {len(packages) - len(missing)} -> {argv[0]}")
    for line in missing:
        print(f"  no license file shipped: {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
