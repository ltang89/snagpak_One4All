"""Entry point: one4all [--capture region|window|fullscreen] [--delay N] [--library]."""
from __future__ import annotations

import argparse
import os
import sys

from .qt import QApplication, QTimer, enable_high_dpi_scaling, qt_exec, set_desktop_file_name

from . import APP_NAME, __version__


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="one4all", description="Screen capture + annotation + library")
    ap.add_argument("--capture", choices=["region", "window", "fullscreen"], help="capture immediately")
    ap.add_argument("--delay", type=int, default=0)
    ap.add_argument("--library", action="store_true", help="open in the Library view")
    ap.add_argument(
        "--export-web",
        nargs=2,
        metavar=("COURSE_DIR", "OUT_ZIP"),
        help="export a course folder as a web package and exit",
    )
    ap.add_argument(
        "--export-storyboard",
        nargs=2,
        metavar=("COURSE_DIR", "OUT_DOCX"),
        help="write a Word storyboard for SME review and exit",
    )
    ap.add_argument(
        "--import-storyboard",
        nargs=2,
        metavar=("COURSE_DIR", "DOCX"),
        help="print the storyboard change report and exit",
    )
    ap.add_argument(
        "--apply-storyboard",
        action="store_true",
        help="with --import-storyboard, write the reported edits",
    )
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    if sys.stdout is None:  # PyInstaller --windowed on Windows has no console streams
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    args, qt_args = ap.parse_known_args(argv)
    from .applog import configure_logging

    configure_logging()
    if args.export_web:
        from elearn.export import export_web

        course_dir, out_zip = args.export_web
        try:
            export_web(course_dir, out_zip)
        except Exception as exc:
            print(f"export failed: {exc}", file=sys.stderr)
            return 1
        print(out_zip)
        return 0
    if args.export_storyboard:
        from elearn.storyboard import export_storyboard

        course_dir, out_docx = args.export_storyboard
        try:
            export_storyboard(course_dir, out_docx)
        except Exception as exc:
            print(f"storyboard export failed: {exc}", file=sys.stderr)
            return 1
        print(out_docx)
        return 0
    if args.import_storyboard:
        from elearn.storyboard import import_storyboard

        course_dir, docx = args.import_storyboard
        try:
            report = import_storyboard(course_dir, docx, apply=args.apply_storyboard)
        except Exception as exc:
            print(f"storyboard import failed: {exc}", file=sys.stderr)
            return 1
        print(report.text())
        return 0
    if sys.platform == "win32":
        from .win_hotkey import enable_windows_dpi_awareness
        enable_windows_dpi_awareness()
        try:
            # Make Windows use One4All's own icon on the taskbar (not python.exe's).
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LawrenceTang.One4All")
        except Exception:
            pass
    enable_high_dpi_scaling()
    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    from .canvas import arm_clipboard_shutdown_release, release_python_owned_clipboard
    arm_clipboard_shutdown_release()
    app.setApplicationName("one4all")
    app.setApplicationDisplayName(APP_NAME)
    from .icons import app_icon
    app.setWindowIcon(app_icon())
    # Inside Flatpak the desktop entry is installed as <app-id>.desktop.
    set_desktop_file_name(app, os.environ.get("FLATPAK_ID") or "one4all"
                          if os.path.exists("/.flatpak-info") else "one4all")

    from .ipc import SingleInstanceServer, default_server_name, encode_message, send_to_running_instance

    ipc_disabled = (os.environ.get("ONE4ALL_NO_IPC") == "1"
                    or os.environ.get("SNAGPAK_NO_IPC") == "1")
    server = None
    if not ipc_disabled:
        name = default_server_name()
        payload = encode_message(args.capture, args.delay, args.library)
        if send_to_running_instance(payload):
            # Another One4All or legacy SnagPak instance handles the command.
            return 0
        server = SingleInstanceServer(name, app)
        server.listen()

    from .main_window import MainWindow
    w = MainWindow()
    # Keep the app alive while the main window is hidden during a capture/overlay.
    app.setQuitOnLastWindowClosed(False)

    _orig_close = w.closeEvent

    def _close_and_quit(e):
        _orig_close(e)
        if e.isAccepted():
            app.quit()
    w.closeEvent = _close_and_quit

    if server is not None:
        def on_message(msg: dict):
            cap = msg.get("capture")
            if cap in ("region", "window", "fullscreen"):
                try:
                    delay = int(msg.get("delay") or 0)
                except (TypeError, ValueError):
                    delay = 0
                w.capture(cap, delay)
                return
            if msg.get("library"):
                w.show_library()
            w.show()
            w.raise_()
            w.activateWindow()
        server.message_received.connect(on_message)
        app.aboutToQuit.connect(server.close)

    # Fresh --capture launch with no window shown: cancelling quits instead of opening One4All.
    w.quit_when_capture_cancelled_hidden = bool(args.capture)

    if args.capture:
        # Fresh primary instance started for a capture: stay hidden while capturing.
        # MainWindow shows itself again when the capture finishes or is cancelled.
        if args.library:
            w.show_library()
        QTimer.singleShot(50, lambda: w.capture(args.capture, args.delay))
    else:
        w.show()
        if args.library:
            w.show_library()
    rc = qt_exec(app)
    release_python_owned_clipboard()
    return rc
