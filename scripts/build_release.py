#!/usr/bin/env python3
"""Build One4All release artifacts: .deb, source tarball and SHA256SUMS.txt.

    python3 scripts/build_release.py [--out /workspace/one4all-release]

Reproduces the layout of the existing release files:
  one4all_<version>_all.deb      /usr/bin/one4all, /usr/lib/one4all/one4all, desktop,
                                  icons, metainfo, doc
  one4all-<version>-linux.tar.gz source tree under one4all/ (without .venv, caches)
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE_NAMES = {".venv", "__pycache__", ".pytest_cache", ".git"}


def version() -> str:
    for line in (ROOT / "one4all" / "__init__.py").read_text().splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"\'')
    raise SystemExit("version not found")


LAUNCHER = """#!/bin/sh
# One4All launcher (Debian/Ubuntu package)
export PYTHONPATH="/usr/lib/one4all${PYTHONPATH:+:$PYTHONPATH}"
if ! python3 -c "import PySide6.QtWidgets, PIL" >/dev/null 2>&1; then
  echo "One4All: PySide6 and/or Pillow are missing. Install them with:" >&2
  echo "  python3 -m pip install --user PySide6-Essentials Pillow" >&2
  exit 1
fi
if ! python3 -c "import docx, lxml" >/dev/null 2>&1; then
  echo "One4All: python-docx and/or lxml are missing. Install them with:" >&2
  echo "  sudo apt install python3-docx python3-lxml" >&2
  exit 1
fi
exec python3 -m one4all "$@"
"""

POSTINST = """#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
  command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
fi
exit 0
"""

POSTRM = """#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
  command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
fi
exit 0
"""


def ignore(_dir, names):
    return [n for n in names if n in EXCLUDE_NAMES or n.endswith(".pyc")]


def build_deb(ver: str, out: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="one4all-deb-"))
    root = tmp / f"one4all_{ver}_all"
    (root / "DEBIAN").mkdir(parents=True)
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/lib/one4all").mkdir(parents=True)
    shutil.copytree(ROOT / "one4all", root / "usr/lib/one4all/one4all", ignore=ignore)
    shutil.copytree(ROOT / "elearn", root / "usr/lib/one4all/elearn", ignore=ignore)
    launcher = root / "usr/bin/one4all"
    launcher.write_text(LAUNCHER)
    launcher.chmod(0o755)
    alias = root / "usr/bin/snagpak"
    alias.write_text(LAUNCHER)
    alias.chmod(0o755)
    apps = root / "usr/share/applications"
    apps.mkdir(parents=True)
    shutil.copy2(ROOT / "packaging/one4all.desktop", apps / "one4all.desktop")
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        d = root / f"usr/share/icons/hicolor/{size}x{size}/apps"
        d.mkdir(parents=True)
        shutil.copy2(ROOT / f"assets/one4all-{size}.png", d / "one4all.png")
    d = root / "usr/share/icons/hicolor/scalable/apps"
    d.mkdir(parents=True)
    shutil.copy2(ROOT / "assets/one4all.svg", d / "one4all.svg")
    d = root / "usr/share/metainfo"
    d.mkdir(parents=True)
    # .deb installs one4all.desktop, so point <launchable> at that desktop file.
    meta = (ROOT / "packaging/io.github.ltang89.One4All.metainfo.xml").read_text()
    meta = meta.replace('<launchable type="desktop-id">io.github.ltang89.One4All.desktop</launchable>',
                        '<launchable type="desktop-id">one4all.desktop</launchable>')
    (d / "io.github.ltang89.One4All.metainfo.xml").write_text(meta)
    doc = root / "usr/share/doc/one4all"
    doc.mkdir(parents=True)
    with gzip.GzipFile(doc / "changelog.gz", "wb", mtime=0) as gz:
        gz.write((ROOT / "CHANGELOG.md").read_bytes())
    shutil.copy2(ROOT / "LICENSE", doc / "copyright")

    installed_kb = sum(f.stat().st_size for f in root.rglob("*") if f.is_file()
                       and "DEBIAN" not in f.parts) // 1024
    control = f"""Package: one4all
Version: {ver}
Section: graphics
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-pil, python3-docx, python3-lxml
Recommends: xdg-desktop-portal, gnome-screenshot | grim
Installed-Size: {installed_kb}
Maintainer: Lawrence Tang
Description: Capture, annotate and organize screenshots on Linux
 One4All is an open-source screen capture tool with a full annotation
 editor and a built-in capture library, for Wayland and X11 desktops.
 Press Print Screen, drag a box and release to capture a region, then add
 arrows, shapes, callouts, steps, text, freehand drawing, highlights, blur,
 cut-outs, effects and transparent stamps.
"""
    (root / "DEBIAN/control").write_text(control)
    for name, text in (("postinst", POSTINST), ("postrm", POSTRM)):
        p = root / "DEBIAN" / name
        p.write_text(text)
        p.chmod(0o755)
    for p in root.rglob("*"):
        if p.is_dir():
            p.chmod(0o755)
    deb = out / f"one4all_{ver}_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(root), str(deb)],
                   check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(tmp)
    return deb


def build_tarball(ver: str, out: Path) -> Path:
    tar_path = out / f"one4all-{ver}-linux.tar.gz"
    stage = Path(tempfile.mkdtemp(prefix="one4all-tar-"))
    shutil.copytree(ROOT, stage / "one4all", ignore=ignore)
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(stage / "one4all", arcname="one4all")
    shutil.rmtree(stage)
    return tar_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/one4all-release")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ver = version()
    deb = build_deb(ver, out)
    tar = build_tarball(ver, out)
    lines = []
    for f in (deb, tar):
        lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}")
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")
    for f in (deb, tar, out / "SHA256SUMS.txt"):
        print(f"{f}  {f.stat().st_size} bytes")


if __name__ == "__main__":
    sys.exit(main())
