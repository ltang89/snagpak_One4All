"""Reproduce a live right-click while the recorder hooks are running.

Prints whether the session stopped and any hook-callback traceback. Always exits 0
so a diagnostic CI step can publish the evidence without failing the job.
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    logging.basicConfig(level=logging.DEBUG, format="%(levelname)s %(name)s: %(message)s")
    log_lines: list[str] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            log_lines.append(self.format(record))
            if record.exc_info:
                log_lines.append("".join(traceback.format_exception(*record.exc_info)))

    logging.getLogger().addHandler(_ListHandler())

    from PySide6.QtWidgets import QApplication

    from one4all.recorder.control import RecordingControl, ThreadSafeOverlay
    from one4all.recorder.engine import RecorderEngine

    app = QApplication.instance() or QApplication(sys.argv)
    media = Path(tempfile.mkdtemp(prefix="one4all-right-click-")) / "media"
    control = RecordingControl()
    overlay = ThreadSafeOverlay(control)
    engine = RecorderEngine(media_dir=media, overlay=overlay, start_hooks=True)
    control.bind(on_pause=lambda: None, on_stop=lambda: None)

    print(f"platform={sys.platform} qt={os.environ.get('QT_QPA_PLATFORM', '')!r}", flush=True)
    try:
        engine.start()
    except Exception:
        print("engine.start failed:", flush=True)
        traceback.print_exc()
        return 0

    control.show_recording()
    app.processEvents()
    print(f"started stopped={engine.session.stopped} hooks={engine.hooks_started}", flush=True)

    try:
        from pynput.mouse import Button, Controller
    except Exception:
        print("pynput Controller unavailable:", flush=True)
        traceback.print_exc()
        engine.stop()
        return 0

    mouse = Controller()
    targets = [("desktop-right", Button.right, (240, 240)), ("desktop-left", Button.left, (280, 280))]

    notepad = None
    if sys.platform == "win32":
        try:
            import subprocess

            notepad = subprocess.Popen(["notepad.exe"])
            time.sleep(1.0)
            app.processEvents()
            targets.append(("notepad-right", Button.right, (400, 300)))
            targets.append(("notepad-left", Button.left, (420, 320)))
        except Exception:
            print("notepad launch failed:", flush=True)
            traceback.print_exc()

    for label, button, pos in targets:
        before_stopped = engine.session.stopped
        before_steps = len(engine.session.steps)
        print(f"click {label} at {pos} stopped={before_stopped} steps={before_steps}", flush=True)
        try:
            mouse.position = pos
            time.sleep(0.15)
            mouse.click(button)
        except Exception:
            print(f"controller click failed for {label}:", flush=True)
            traceback.print_exc()
        deadline = time.time() + 2.0
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.05)
        print(
            f"after {label}: stopped={engine.session.stopped} steps={len(engine.session.steps)} "
            f"actions={[step.action for step in engine.session.steps]}",
            flush=True,
        )
        if engine.session.stopped and not before_stopped:
            print(f"SESSION STOPPED after {label}", flush=True)
            break

    # Direct session path, in case hooks never delivered the click.
    if not engine.session.stopped:
        try:
            engine.session.handle_mouse_down(260, 260, button="right")
            print(
                f"direct right-click: stopped={engine.session.stopped} steps={len(engine.session.steps)}",
                flush=True,
            )
        except Exception:
            print("direct right-click raised:", flush=True)
            traceback.print_exc()

    print("--- captured log ---", flush=True)
    for line in log_lines:
        print(line, flush=True)

    try:
        engine.stop()
    except Exception:
        traceback.print_exc()
    control.close_control()
    if notepad is not None:
        notepad.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
