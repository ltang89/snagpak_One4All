"""Regression tests for the 2026-12-24 adversarial review of PR #2."""
from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from one4all import config, ipc


def _isolate_home(monkeypatch, home: Path) -> None:
    monkeypatch.delenv("ONE4ALL_DATA_DIR", raising=False)
    monkeypatch.delenv("SNAGPAK_DATA_DIR", raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    if sys.platform == "win32":
        # Windows settings live in %APPDATA%, not in the Pictures library folder.
        appdata = home / "AppData" / "Roaming"
        appdata.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("APPDATA", str(appdata))


def _legacy_settings_path(old_pictures: Path) -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "SnagPak" / "settings.json"
    return old_pictures / "settings.json"


def test_empty_one4all_folder_does_not_hide_snagpak_captures(monkeypatch, tmp_path):
    home = tmp_path / "home"
    old = home / "Pictures" / "SnagPak"
    new = home / "Pictures" / "One4All"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    shot = old / "old_shot.png"
    from one4all.qt import QColor, QImage
    img = QImage(12, 8, QImage.Format.Format_ARGB32)
    img.fill(QColor("#3366cc"))
    assert img.save(str(shot), "PNG")
    _isolate_home(monkeypatch, home)
    settings_path = _legacy_settings_path(old)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps({"default_format": "JPEG", "save_folder": str(old)}),
        encoding="utf-8",
    )

    assert config.default_storage_dir() == old
    assert config.data_dir() == old
    assert config.Settings.path() == settings_path
    loaded = config.Settings.load()
    assert loaded.default_format == "JPEG"
    assert Path(loaded.save_folder) == old

    from one4all.library import Library
    lib = Library()
    try:
        titles = [row["title"] for row in lib.query()]
        assert "old_shot" in titles
    finally:
        lib.close()

    assert shot.is_file()
    assert shot.stat().st_size > 0
    assert new.exists()
    assert not (new / "old_shot.png").exists()


def test_initialized_one4all_folder_is_preferred_over_snagpak(monkeypatch, tmp_path):
    home = tmp_path / "home"
    old = home / "Pictures" / "SnagPak"
    new = home / "Pictures" / "One4All"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "old_shot.png").write_bytes(b"old")
    (new / "library.db").write_bytes(b"sqlite")
    _isolate_home(monkeypatch, home)
    assert config.default_storage_dir() == new
    assert (old / "old_shot.png").read_bytes() == b"old"


@pytest.mark.parametrize("payload", ["null", "123", '"hello"', "true", "{not json"])
def test_settings_load_survives_non_object_or_corrupt_json(monkeypatch, tmp_path, payload):
    monkeypatch.setenv("ONE4ALL_DATA_DIR", str(tmp_path))
    path = tmp_path / "settings.json"
    path.write_text(payload, encoding="utf-8")
    loaded = config.Settings.load()
    assert loaded.default_format == "PNG"
    backup = tmp_path / "settings.json.bak"
    assert backup.is_file()
    assert backup.read_text(encoding="utf-8") == payload
    assert path.is_file()


def test_settings_load_survives_unreadable_file(monkeypatch, tmp_path):
    monkeypatch.setenv("ONE4ALL_DATA_DIR", str(tmp_path))
    path = tmp_path / "settings.json"
    path.write_text('{"default_format": "WEBP"}', encoding="utf-8")

    def boom(*_a, **_k):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_text", boom)
    loaded = config.Settings.load()
    assert loaded.default_format == "PNG"


def test_settings_utf8_round_trip_under_c_locale(tmp_path):
    folder = "/tmp/capturas_éàü"
    script_path = tmp_path / "utf8_settings_check.py"
    script_path.write_text(
        "import os\n"
        "from pathlib import Path\n"
        f"os.environ['ONE4ALL_DATA_DIR'] = {str(tmp_path)!r}\n"
        "p = Path(os.environ['ONE4ALL_DATA_DIR']) / 'settings.json'\n"
        f"p.write_bytes({json.dumps({'default_format': 'WEBP', 'save_folder': folder}, ensure_ascii=False).encode('utf-8')!r})\n"
        "from one4all.config import Settings\n"
        "s = Settings.load()\n"
        "assert s.default_format == 'WEBP', s.default_format\n"
        f"assert s.save_folder == {folder!r}, s.save_folder\n"
        "s.default_format = 'JPEG'\n"
        "s.save()\n"
        "raw = p.read_bytes()\n"
        "assert 'capturas_éàü'.encode('utf-8') in raw\n"
        "again = Settings.load()\n"
        "assert again.default_format == 'JPEG'\n"
        f"assert again.save_folder == {folder!r}\n"
        "print('utf8-ok')\n",
        encoding="utf-8",
    )
    root = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ, LC_ALL="C", LANG="C", PYTHONUTF8="0", QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=root)
    proc = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "utf8-ok" in proc.stdout


def test_ipc_forwards_to_legacy_snagpak_server(qapp, monkeypatch):
    monkeypatch.delenv("ONE4ALL_IPC_NAME", raising=False)
    monkeypatch.delenv("SNAGPAK_IPC_NAME", raising=False)
    if hasattr(os, "getuid"):
        legacy = f"snagpak-ipc-{os.getuid()}"
    else:
        import getpass
        import re
        legacy = "snagpak-ipc-" + re.sub(r"[^A-Za-z0-9_.-]", "_", getpass.getuser())
    srv = ipc.SingleInstanceServer(legacy)
    assert srv.listen()
    got = []
    srv.message_received.connect(got.append)
    try:
        assert ipc.send_to_running_instance(ipc.encode_message("region", 0, False))
        deadline = __import__("time").time() + 1.0
        while not got and __import__("time").time() < deadline:
            qapp.processEvents()
        assert got == [{"capture": "region", "delay": 0, "library": False}]
        # Drain disconnect/deleteLater while the server sockets are still alive.
        end = __import__("time").time() + 0.2
        while __import__("time").time() < end:
            qapp.processEvents()
    finally:
        srv.close()
        qapp.processEvents()


def test_settings_save_folder_default_is_lazy(monkeypatch, tmp_path):
    home_a = tmp_path / "home_a"
    home_b = tmp_path / "home_b"
    home_a.mkdir()
    (home_b / "Pictures" / "SnagPak").mkdir(parents=True)
    _isolate_home(monkeypatch, home_a)
    first = config.Settings().save_folder
    assert Path(first) == config.default_storage_dir()
    _isolate_home(monkeypatch, home_b)
    second = config.Settings().save_folder
    assert Path(second) == config.default_storage_dir()
    assert Path(second) == home_b / "Pictures" / "SnagPak"
    assert first != second


def test_settings_load_ignores_keys_that_shadow_methods(monkeypatch, tmp_path):
    monkeypatch.setenv("ONE4ALL_DATA_DIR", str(tmp_path))
    (tmp_path / "settings.json").write_text('{"save": "broken", "default_format": "WEBP"}', encoding="utf-8")
    loaded = config.Settings.load()
    assert loaded.default_format == "WEBP"
    assert callable(loaded.save)


def test_tray_menu_is_kept_alive_on_main_window(qapp, library, monkeypatch):
    from one4all.main_window import MainWindow
    from one4all.qt import QSystemTrayIcon

    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    w = MainWindow(library=library)
    try:
        assert w.tray_icon is not None
        menu = w.tray_icon.contextMenu()
        assert menu is not None
        assert getattr(w, "_tray_menu", None) is menu
        gc.collect()
        assert w.tray_icon.contextMenu() is menu
        assert menu.actions()
    finally:
        w.editor.shutdown()
        w.close()
