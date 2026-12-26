"""Global mouse and keyboard hooks. pynput is imported only when started."""

from __future__ import annotations

import logging
from typing import Callable, Protocol

log = logging.getLogger(__name__)

_VK_LETTERS = {code: chr(code).lower() for code in range(65, 91)}
_VK_DIGITS = {code: chr(code) for code in range(48, 58)}


class InputHooks(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...


class PynputHooks:
    """Low-level global hooks via pynput (Windows first, Linux X11 best-effort)."""

    def __init__(
        self,
        *,
        on_mouse_down: Callable,
        on_key: Callable,
        on_error: Callable | None = None,
    ):
        self._on_mouse_down = on_mouse_down
        self._on_key = on_key
        self._on_error = on_error
        self._mouse = None
        self._keyboard = None
        self._pressed: set[str] = set()

    def start(self) -> None:
        mouse, keyboard = _import_pynput()

        def on_click(x, y, button, pressed):
            if not pressed:
                return
            name = str(button).split(".")[-1].lower()
            self._safe(lambda: self._on_mouse_down(float(x), float(y), name))

        def on_press(key):
            def _handle():
                token, char, modifiers = _normalize_pynput_key(key, self._pressed)
                if token in ("ctrl", "shift", "alt", "cmd"):
                    self._pressed.add(token)
                    return
                self._on_key(token, char, tuple(sorted(self._pressed)))

            self._safe(_handle)

        def on_release(key):
            def _handle():
                token, _char, _modifiers = _normalize_pynput_key(key, self._pressed)
                self._pressed.discard(token)

            self._safe(_handle)

        self._mouse = mouse.Listener(on_click=on_click)
        self._keyboard = keyboard.Listener(on_press=on_press, on_release=on_release)
        try:
            self._mouse.start()
            self._keyboard.start()
        except Exception:
            self.stop()
            raise

    def stop(self) -> None:
        for attr in ("_mouse", "_keyboard"):
            listener = getattr(self, attr)
            if listener is None:
                continue
            try:
                listener.stop()
            except Exception:
                log.exception("Failed to stop recorder %s listener", attr)
            setattr(self, attr, None)
        self._pressed.clear()

    def _safe(self, fn) -> None:
        try:
            fn()
        except Exception as exc:
            log.exception("Recorder hook callback failed")
            if self._on_error is not None:
                try:
                    self._on_error(exc)
                except TypeError:
                    try:
                        self._on_error()
                    except Exception:
                        log.exception("Recorder error handler failed")
                except Exception:
                    log.exception("Recorder error handler failed")


def _import_pynput():
    from pynput import keyboard, mouse

    return mouse, keyboard


def _normalize_pynput_key(key, pressed: set[str]) -> tuple[str, str | None, tuple[str, ...]]:
    modifiers = tuple(sorted(pressed))
    char = getattr(key, "char", None)
    vk = getattr(key, "vk", None)
    name = getattr(key, "name", None)
    if name is None and (char is not None or vk is not None or hasattr(key, "char") or hasattr(key, "vk")):
        letter = _letter_from_keycode(char, vk)
        if letter:
            return letter, letter, modifiers
        if char and char.isprintable():
            token = char.lower() if len(char) == 1 and char.isalpha() else char
            return token, char, modifiers
        if vk is not None:
            mapped = _VK_DIGITS.get(vk)
            if mapped:
                return mapped, mapped, modifiers
            return f"vk{vk}", None, modifiers
        return "unknown", None, modifiers
    if name:
        name = name or str(key)
        mapping = {
            "ctrl": "ctrl",
            "ctrl_l": "ctrl",
            "ctrl_r": "ctrl",
            "shift": "shift",
            "shift_l": "shift",
            "shift_r": "shift",
            "alt": "alt",
            "alt_l": "alt",
            "alt_r": "alt",
            "alt_gr": "alt",
            "cmd": "cmd",
            "cmd_l": "cmd",
            "cmd_r": "cmd",
            "enter": "enter",
            "tab": "tab",
            "esc": "esc",
            "escape": "esc",
            "backspace": "backspace",
            "space": "space",
            "left": "left",
            "right": "right",
            "up": "up",
            "down": "down",
            "home": "home",
            "end": "end",
            "delete": "delete",
            "f8": "f8",
            "f9": "f9",
        }
        token = mapping.get(name, name)
        char = " " if token == "space" else None
        return token, char, modifiers
    return str(key), None, modifiers


def _letter_from_keycode(char: str | None, vk: int | None) -> str | None:
    if char and len(char) == 1:
        code = ord(char)
        if 1 <= code <= 26:
            return chr(ord("a") + code - 1)
        if char.isalpha():
            return char.lower()
    if vk in _VK_LETTERS:
        return _VK_LETTERS[vk]
    return None
