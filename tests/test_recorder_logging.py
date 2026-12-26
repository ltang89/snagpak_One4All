"""Recorder logging, sidecar failures, and log-file location."""

from __future__ import annotations

import logging
from pathlib import Path

from one4all.applog import configure_logging, log_dir, log_file
from one4all.recorder.session import RecordingSession, SessionConfig
from test_recorder import FakeGrabber, FakeProbe


def test_log_dir_uses_localappdata_on_windows(monkeypatch, tmp_path):
    monkeypatch.setattr("one4all.applog.sys.platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    assert log_dir() == tmp_path / "AppData" / "Local" / "One4All" / "logs"


def test_log_dir_uses_xdg_state_on_linux(monkeypatch, tmp_path):
    monkeypatch.setattr("one4all.applog.sys.platform", "linux")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert log_dir() == tmp_path / "state" / "one4all" / "logs"


def test_configure_logging_writes_rotating_file(monkeypatch, tmp_path):
    monkeypatch.setattr("one4all.applog._CONFIGURED", False)
    monkeypatch.setattr("one4all.applog.sys.platform", "linux")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = configure_logging()
    logging.getLogger("one4all.recorder.hooks").error("hook failure sample")
    for handler in logging.getLogger().handlers:
        handler.flush()
    assert path == log_file()
    assert path.is_file()
    assert "hook failure sample" in path.read_text(encoding="utf-8")


def test_sidecar_failure_keeps_the_recorded_step(tmp_path, monkeypatch):
    media = tmp_path / "media"
    media.mkdir()
    session = RecordingSession(
        FakeGrabber(),
        SessionConfig(media_dir=media),
        probe=FakeProbe(),
    )
    session.start()

    def boom(*_args, **_kwargs):
        raise OSError("sidecar disk full")

    monkeypatch.setattr("one4all.recorder.session.write_capture_metadata", boom)
    session.handle_mouse_down(40, 40, button="right")
    assert session.stopped is False
    assert len(session.steps) == 1
    assert session.steps[0].action == "right_click"
