#!/usr/bin/env python3
"""Build a portable One4All AppImage (x86_64) with PyInstaller + appimagetool.

    python3 scripts/build_appimage.py [--out /workspace/one4all-release]

What it does:
  1. Picks a Python that ships a shared libpython (PyInstaller needs one). The
     project .venv is used when it has one; otherwise a private build venv is
     created under the work dir with a uv-managed Python (Debian's system
     Python 3.13 has no libpython3.13.so).
  2. Runs PyInstaller --onedir on one4all/__main__.py, bundling PySide6
     (QtDBus, QtSvg, QtNetwork, Wayland/X11/offscreen platform plugins,
     iconengines, imageformats) and Pillow, excluding unused Qt modules.
  3. Assembles an AppDir (AppRun, desktop entry, 256x256 icon, AppStream
     metainfo) and runs the official appimagetool (cached in /tmp).
  4. Writes <out>/One4All-<version>-x86_64.AppImage and updates
     <out>/SHA256SUMS.txt.

All temporary files (PyInstaller build/dist, AppDir, build venv) live in the
work dir (default /tmp/one4all-appimage), never inside the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
APPIMAGETOOL_URL = ("https://github.com/AppImage/appimagetool/releases/download/"
                    "continuous/appimagetool-x86_64.AppImage")
APPIMAGETOOL_CACHE = Path("/tmp/appimagetool-x86_64.AppImage")

HIDDEN_IMPORTS = ["PySide6.QtDBus", "PySide6.QtSvg", "PySide6.QtNetwork", "PIL", "PIL.Image", "pynput", "mss", "elearn", "elearn.export", "elearn.model", "elearn.storyboard", "docx", "lxml", "lxml.etree", "typing_extensions"]
EXCLUDED_MODULES = [
    "PySide6.QtWebEngine", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.QtBluetooth",
    "PySide6.QtCharts", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtNfc",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtPositioning", "PySide6.QtQml",
    "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets", "PySide6.QtRemoteObjects",
    "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtSpatialAudio", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtTextToSpeech", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtOpenGLWidgets", "PySide6.QtXml",
    "tkinter", "pytest", "PyInstaller", "setuptools",
]

APPRUN = """#!/bin/sh
# One4All AppImage launcher
HERE="$(dirname "$(readlink -f "$0")")"
APPDIR="${APPDIR:-$HERE}"
BUNDLE="$APPDIR/usr/bin/one4all"
# Help Qt find the bundled platform plugins (wayland, xcb, offscreen), icon engines
# and image formats. Qt still auto-detects Wayland vs X11 exactly as usual.
for p in "$BUNDLE/_internal/PySide6/Qt/plugins" "$BUNDLE/PySide6/Qt/plugins"; do
  if [ -d "$p" ]; then
    export QT_PLUGIN_PATH="$p${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
    break
  fi
done
exec "$BUNDLE/one4all" "$@"
"""


def version() -> str:
    for line in (ROOT / "one4all" / "__init__.py").read_text().splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"\'')
    raise SystemExit("version not found")


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def has_libpython(python: Path) -> bool:
    code = ("import sysconfig,glob,os\n"
            "d=sysconfig.get_config_var('LIBDIR') or ''\n"
            "pl=sysconfig.get_config_var('LIBPL') or ''\n"
            "n=sysconfig.get_config_var('LDLIBRARY') or ''\n"
            "ok=bool(n) and (os.path.exists(os.path.join(d,n)) or bool(glob.glob(os.path.join(pl,n))))\n"
            "print('yes' if ok else 'no')\n")
    try:
        out = subprocess.run([str(python), "-c", code], capture_output=True, text=True, timeout=30)
        return out.stdout.strip() == "yes"
    except Exception:
        return False


def ensure_build_python(work: Path) -> Path:
    """Return a Python that has PyInstaller, PySide6 and Pillow and a shared libpython."""
    venv_py = ROOT / ".venv" / "bin" / "python"
    if venv_py.exists() and has_libpython(venv_py):
        if subprocess.run([str(venv_py), "-c", "import PyInstaller"]).returncode != 0:
            if shutil.which("uv"):
                run(["uv", "pip", "install", "--python", venv_py, "pyinstaller"])
            else:
                run([venv_py, "-m", "pip", "install", "pyinstaller"])
        return venv_py
    # On GitHub Actions / python.org builds, the interpreter running this script
    # usually ships libpython even when the project .venv does not.
    here = Path(sys.executable)
    if here.exists() and has_libpython(here) and not (venv_py.exists() and here.resolve() == venv_py.resolve()):
        bvenv = work / "venv"
        if not (bvenv / "bin" / "python").exists():
            run([here, "-m", "venv", bvenv])
        py = bvenv / "bin" / "python"
        run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"])
        run([py, "-m", "pip", "install", "-q", "pyinstaller", "-r", ROOT / "requirements.txt"])
        if has_libpython(py):
            return py
    if not shutil.which("uv"):
        raise SystemExit("No Python with a shared libpython found and `uv` is not installed. "
                         "Install uv (https://docs.astral.sh/uv/) or a Python that ships libpython.")
    print("Project .venv uses a Python without a shared libpython; "
          "creating a private build venv with a uv-managed Python.")
    pyver = os.environ.get("ONE4ALL_APPIMAGE_PYTHON", "3.12")
    run(["uv", "python", "install", pyver])
    bvenv = work / "venv"
    if not (bvenv / "bin" / "python").exists():
        run(["uv", "venv", "--python", pyver, bvenv])
    py = bvenv / "bin" / "python"
    run(["uv", "pip", "install", "--python", py, "pyinstaller", "-r", ROOT / "requirements.txt"])
    if not has_libpython(py):
        raise SystemExit(f"{py} still has no shared libpython")
    return py


def pyinstaller(py: Path, work: Path) -> Path:
    dist, build, spec = work / "dist", work / "build", work / "spec"
    for d in (dist, build):
        shutil.rmtree(d, ignore_errors=True)
    from pyinstaller_data import add_data_args

    cmd = [py, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "one4all",
           "--paths", ROOT, "--distpath", dist, "--workpath", build, "--specpath", spec]
    cmd += add_data_args(ROOT, sep=":")
    for h in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", h]
    cmd += ["--collect-submodules", "pynput"]
    for m in EXCLUDED_MODULES:
        cmd += ["--exclude-module", m]
    cmd.append(ROOT / "one4all" / "__main__.py")
    # Build with a clean environment: variables set by an extracted/running AppImage
    # (LD_LIBRARY_PATH, QT_PLUGIN_PATH, APPDIR, ...) can stop PyInstaller from
    # collecting Qt's plugins or make it pick up the wrong libraries.
    env = {k: v for k, v in os.environ.items()
           if k not in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                        "APPDIR", "APPIMAGE", "PYTHONPATH", "PYTHONHOME")}
    run(cmd, cwd=ROOT, env=env)
    out = dist / "one4all"
    if not (out / "one4all").exists():
        raise SystemExit("PyInstaller output missing")
    prune(out)
    verify_bundle(out)
    return out


def prune(bundle: Path) -> None:
    """Drop files One4All never uses to keep the AppImage small."""
    internal = bundle / "_internal"
    shutil.rmtree(internal / "PySide6" / "Qt" / "translations", ignore_errors=True)
    plugins = internal / "PySide6" / "Qt" / "plugins"
    for name in ("sqldrivers", "multimedia", "texttospeech", "position", "sceneparsers",
                 "renderers", "renderplugins", "assetimporters", "geometryloaders",
                 "qmllint", "qmlls", "scxmldatamodel", "sensors", "designer", "help"):
        shutil.rmtree(plugins / name, ignore_errors=True)
    platforms = plugins / "platforms"
    if platforms.is_dir():
        keep = {"libqwayland.so", "libqxcb.so", "libqoffscreen.so", "libqminimal.so"}
        for p in platforms.iterdir():
            if p.name not in keep:
                p.unlink()


def verify_bundle(bundle: Path) -> None:
    """Fail the build if required Qt plugins or modules were not bundled."""
    internal = bundle / "_internal"
    plugins = internal / "PySide6" / "Qt" / "plugins"
    required = [plugins / "platforms" / "libqwayland.so",
                plugins / "platforms" / "libqxcb.so",
                plugins / "platforms" / "libqoffscreen.so",
                plugins / "iconengines" / "libqsvgicon.so",
                internal / "PySide6" / "QtDBus.abi3.so",
                internal / "PySide6" / "QtSvg.abi3.so",
                internal / "PySide6" / "QtNetwork.abi3.so",
                internal / "elearn" / "player" / "index.html",
                internal / "elearn" / "schema" / "course.schema.json"]
    missing = [str(p.relative_to(bundle)) for p in required if not p.exists()]
    if not (plugins / "imageformats").is_dir() or not any((plugins / "imageformats").iterdir()):
        missing.append("PySide6/Qt/plugins/imageformats")
    if not (plugins / "wayland-shell-integration").is_dir():
        missing.append("PySide6/Qt/plugins/wayland-shell-integration")
    if missing:
        raise SystemExit("Bundle is missing required files: " + ", ".join(missing))


def make_icon(dest: Path) -> None:
    src = ROOT / "assets" / "one4all-256.png"
    if src.exists():
        shutil.copy2(src, dest)
        return
    code = ("import sys;from one4all.qt import QApplication;from one4all.qt import QImage,QPainter;"
            "from PySide6.QtSvg import QSvgRenderer;from one4all.qt import Qt;app=QApplication([]);"
            "img=QImage(256,256,QImage.Format.Format_ARGB32_Premultiplied);img.fill(Qt.GlobalColor.transparent);"
            "p=QPainter(img);QSvgRenderer(sys.argv[1]).render(p);p.end();img.save(sys.argv[2])")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    run([sys.executable, "-c", code, ROOT / "assets" / "one4all.svg", dest], env=env)


def assemble_appdir(bundle: Path, work: Path) -> Path:
    appdir = work / "AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    (appdir / "usr" / "bin").mkdir(parents=True)
    shutil.copytree(bundle, appdir / "usr" / "bin" / "one4all", symlinks=True)
    apprun = appdir / "AppRun"
    apprun.write_text(APPRUN)
    apprun.chmod(0o755)
    shutil.copy2(ROOT / "packaging" / "one4all.desktop", appdir / "one4all.desktop")
    apps = appdir / "usr" / "share" / "applications"
    apps.mkdir(parents=True)
    shutil.copy2(ROOT / "packaging" / "one4all.desktop", apps / "one4all.desktop")
    make_icon(appdir / "one4all.png")
    icons = appdir / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    icons.mkdir(parents=True)
    shutil.copy2(appdir / "one4all.png", icons / "one4all.png")
    svg_dir = appdir / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
    svg_dir.mkdir(parents=True)
    shutil.copy2(ROOT / "assets" / "one4all.svg", svg_dir / "one4all.svg")
    (appdir / ".DirIcon").unlink(missing_ok=True)
    shutil.copy2(appdir / "one4all.png", appdir / ".DirIcon")
    meta = appdir / "usr" / "share" / "metainfo"
    meta.mkdir(parents=True)
    # The AppImage ships one4all.desktop, so point <launchable> at that desktop file.
    meta_text = (ROOT / "packaging" / "io.github.ltang89.One4All.metainfo.xml").read_text()
    meta_text = meta_text.replace(
        '<launchable type="desktop-id">io.github.ltang89.One4All.desktop</launchable>',
        '<launchable type="desktop-id">one4all.desktop</launchable>')
    (meta / "io.github.ltang89.One4All.metainfo.xml").write_text(meta_text)
    if shutil.which("desktop-file-validate"):
        run(["desktop-file-validate", appdir / "one4all.desktop"])
    return appdir


def get_appimagetool() -> Path:
    if not APPIMAGETOOL_CACHE.exists() or APPIMAGETOOL_CACHE.stat().st_size < 1_000_000:
        print(f"Downloading {APPIMAGETOOL_URL}")
        urllib.request.urlretrieve(APPIMAGETOOL_URL, APPIMAGETOOL_CACHE)
    APPIMAGETOOL_CACHE.chmod(APPIMAGETOOL_CACHE.stat().st_mode | stat.S_IXUSR)
    return APPIMAGETOOL_CACHE


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def update_sums(out: Path, appimage: Path) -> None:
    sums = out / "SHA256SUMS.txt"
    lines = []
    if sums.exists():
        lines = [ln for ln in sums.read_text().splitlines()
                 if ln.strip() and ln.split()[-1].lstrip("*") != appimage.name]
    lines.append(f"{sha256(appimage)}  {appimage.name}")
    lines.sort(key=lambda ln: ln.split()[-1])
    sums.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="/workspace/one4all-release")
    ap.add_argument("--work", default="/tmp/one4all-appimage")
    args = ap.parse_args()
    arch = platform.machine()
    if arch != "x86_64":
        raise SystemExit(f"This script builds x86_64 AppImages; this machine is {arch}")
    out = Path(args.out).resolve()
    work = Path(args.work).resolve()
    if ROOT == work or ROOT in work.parents:
        raise SystemExit("work dir must be outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    ver = version()

    py = ensure_build_python(work)
    bundle = pyinstaller(py, work)
    appdir = assemble_appdir(bundle, work)
    tool = get_appimagetool()
    target = out / f"One4All-{ver}-x86_64.AppImage"
    target.unlink(missing_ok=True)
    env = dict(os.environ, APPIMAGE_EXTRACT_AND_RUN="1", ARCH="x86_64")
    run([tool, "--no-appstream", appdir, target], env=env, cwd=work)
    target.chmod(0o755)
    update_sums(out, target)
    size = target.stat().st_size
    print(f"Built {target} ({size} bytes, {size / 2**20:.1f} MiB)")
    print(f"SHA256 {sha256(target)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
