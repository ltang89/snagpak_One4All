"""Foreground window metadata for later screen matching. Best-effort per OS."""

from __future__ import annotations

import sys
from typing import Any


EMPTY_SNAPSHOT = {
    "window_title": "",
    "process_name": "",
    "window_rect": {"x": 0, "y": 0, "w": 0, "h": 0},
    "monitor_id": "",
    "dpi_scale": 1.0,
}


class WindowProbe:
    def snapshot(self) -> dict[str, Any]:
        if sys.platform == "win32":
            return _windows_snapshot()
        if sys.platform.startswith("linux"):
            return _x11_snapshot()
        return dict(EMPTY_SNAPSHOT)


def _windows_snapshot() -> dict[str, Any]:
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return dict(EMPTY_SNAPSHOT)
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process_name = _windows_process_name(pid.value)
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        dpi_scale = _windows_dpi_scale(hwnd)
        return {
            "window_title": buf.value,
            "process_name": process_name,
            "window_rect": {
                "x": int(rect.left),
                "y": int(rect.top),
                "w": int(rect.right - rect.left),
                "h": int(rect.bottom - rect.top),
            },
            "monitor_id": str(int(monitor) if monitor else ""),
            "dpi_scale": dpi_scale,
        }
    except Exception:
        return dict(EMPTY_SNAPSHOT)


def _windows_process_name(pid: int) -> str:
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                path = buf.value.replace("\\", "/")
                return path.rsplit("/", 1)[-1]
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return ""
    return ""


def _windows_dpi_scale(hwnd: int) -> float:
    try:
        import ctypes

        dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)
        if dpi:
            return float(dpi) / 96.0
    except Exception:
        pass
    return 1.0


def _x11_snapshot() -> dict[str, Any]:
    try:
        from Xlib import display  # type: ignore

        disp = display.Display()
        root = disp.screen().root
        window_id = root.get_full_property(disp.intern_atom("_NET_ACTIVE_WINDOW"), 0)
        if window_id is None or not window_id.value:
            return dict(EMPTY_SNAPSHOT)
        window = disp.create_resource_object("window", window_id.value[0])
        title_prop = window.get_full_property(disp.intern_atom("_NET_WM_NAME"), 0)
        title = ""
        if title_prop and title_prop.value:
            raw = title_prop.value
            title = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
        geom = window.get_geometry()
        pid_prop = window.get_full_property(disp.intern_atom("_NET_WM_PID"), 0)
        process_name = ""
        if pid_prop and pid_prop.value:
            process_name = _linux_process_name(int(pid_prop.value[0]))
        return {
            "window_title": title,
            "process_name": process_name,
            "window_rect": {"x": int(geom.x), "y": int(geom.y), "w": int(geom.width), "h": int(geom.height)},
            "monitor_id": "x11-0",
            "dpi_scale": 1.0,
        }
    except Exception:
        return dict(EMPTY_SNAPSHOT)


def _linux_process_name(pid: int) -> str:
    try:
        from pathlib import Path

        comm = Path(f"/proc/{pid}/comm")
        if comm.is_file():
            return comm.read_text(encoding="utf-8").strip()
    except Exception:
        return ""
    return ""
