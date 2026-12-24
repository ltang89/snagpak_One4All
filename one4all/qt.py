"""PySide6 (Qt 6) compatibility layer for One4All.

All application Qt access goes through this module. PySide6 is the only
supported binding (LGPL), targeting Windows 10/11 and Linux (Wayland + X11).
"""
from __future__ import annotations

import sys
from typing import Any

from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets

try:
    from PySide6 import QtSvg
except ImportError:
    QtSvg = None  # type: ignore[assignment]
try:
    from PySide6 import QtDBus
except ImportError:
    QtDBus = None  # type: ignore[assignment]
try:
    from PySide6 import QtTest
except ImportError:
    QtTest = None  # type: ignore[assignment]

QT_API = "pyside6"

# Classes that live in QtGui on Qt 6
QAction = QtGui.QAction
QActionGroup = QtGui.QActionGroup
QUndoCommand = QtGui.QUndoCommand
QUndoStack = QtGui.QUndoStack

QAbstractNativeEventFilter = QtCore.QAbstractNativeEventFilter
Signal = QtCore.Signal
Slot = QtCore.Slot
Property = QtCore.Property

# Optional QtDBus / QtTest symbols (None on minimal installs)
QDBusConnection = getattr(QtDBus, "QDBusConnection", None) if QtDBus is not None else None
QDBusMessage = getattr(QtDBus, "QDBusMessage", None) if QtDBus is not None else None
QDBusAbstractAdaptor = getattr(QtDBus, "QDBusAbstractAdaptor", None) if QtDBus is not None else None
QDBusArgument = getattr(QtDBus, "QDBusArgument", None) if QtDBus is not None else None
QDBusObjectPath = getattr(QtDBus, "QDBusObjectPath", None) if QtDBus is not None else None
QTest = getattr(QtTest, "QTest", None) if QtTest is not None else None
# Optional QtSvg. Callers fall back to QPainter/Pillow when it is missing.
QSvgRenderer = getattr(QtSvg, "QSvgRenderer", None) if QtSvg is not None else None


def qt_exec(obj: Any, *args: Any, **kwargs: Any) -> Any:
    """Invoke exec() on apps, dialogs, menus, and event loops."""
    return obj.exec(*args, **kwargs)


def qimage_bits_bytes(img: Any, *, writable: bool = False) -> bytes:
    """Return a copy of a QImage's pixel buffer.

    PySide6 returns a memoryview from bits()/constBits(); older bindings
    returned a sized pointer that needed setsize() before bytes().
    """
    ptr = img.bits() if writable else img.constBits()
    if hasattr(ptr, "setsize"):
        ptr.setsize(img.sizeInBytes())
    return bytes(ptr)


def event_pos(event: Any) -> QtCore.QPointF:
    """Return local event position as a QPointF."""
    if hasattr(event, "position"):
        return event.position()
    if hasattr(event, "localPos"):
        return QtCore.QPointF(event.localPos())
    if hasattr(event, "posF"):
        return QtCore.QPointF(event.posF())
    return QtCore.QPointF(event.pos())


def event_point(event: Any) -> QtCore.QPoint:
    """Return local event position as a QPoint."""
    return event_pos(event).toPoint()


def event_global_pos(event: Any) -> QtCore.QPointF:
    """Return global event position as a QPointF."""
    if hasattr(event, "globalPosition"):
        return event.globalPosition()
    if hasattr(event, "globalPos"):
        return QtCore.QPointF(event.globalPos())
    return QtCore.QPointF()


def enable_high_dpi_scaling() -> None:
    """Qt 6 enables HiDPI scaling by default; kept as a no-op entry point."""
    return


def set_desktop_file_name(app: Any, name: str) -> None:
    """Set XDG desktop file name on Linux; no-op on Windows or if unavailable."""
    if sys.platform == "win32":
        return
    fn = getattr(app, "setDesktopFileName", None)
    if fn is not None:
        fn(name)


_SEARCH_MODULES = tuple(m for m in (QtWidgets, QtGui, QtCore, QtNetwork, QtSvg) if m is not None)


def __getattr__(name: str) -> Any:
    for mod in _SEARCH_MODULES:
        if hasattr(mod, name):
            val = getattr(mod, name)
            globals()[name] = val
            return val
    raise AttributeError(f"module 'one4all.qt' has no attribute {name!r}")
