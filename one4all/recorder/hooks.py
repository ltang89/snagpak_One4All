"""Global mouse and keyboard hooks. pynput is imported only when started."""

from __future__ import annotations

from typing import Callable, Protocol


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
    ):
        self._on_mouse_down = on_mouse_down
        self._on_key = on_key
        self._mouse = None
        self._keyboard = None
        self._pressed: set[str] = set()

    def start(self) -> None:
        from pynput import keyboard, mouse

        def on_click(x, y, button, pressed):
            if not pressed:
                return
            name = str(button).split(".")[-1].lower()
            self._on_mouse_down(float(x), float(y), name)

        def on_press(key):
            token, char, modifiers = _normalize_pynput_key(key, self._pressed)
            if token in ("ctrl", "shift", "alt", "cmd"):
                self._pressed.add(token)
                return
            self._on_key(token, char, tuple(sorted(self._pressed)))

        def on_release(key):
            token, _char, _modifiers = _normalize_pynput_key(key, self._pressed)
            self._pressed.discard(token)

        self._mouse = mouse.Listener(on_click=on_click)
        self._keyboard = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._mouse.start()
        self._keyboard.start()

    def stop(self) -> None:
        for listener in (self._mouse, self._keyboard):
            if listener is not None:
                listener.stop()
        self._mouse = None
        self._keyboard = None
        self._pressed.clear()


def _normalize_pynput_key(key, pressed: set[str]) -> tuple[str, str | None, tuple[str, ...]]:
    from pynput.keyboard import Key, KeyCode

    modifiers = tuple(sorted(pressed))
    if isinstance(key, KeyCode):
        char = key.char
        if char:
            return char.lower() if len(char) == 1 and char.isalpha() else char, char, modifiers
        if key.vk is not None:
            return f"vk{key.vk}", None, modifiers
        return "unknown", None, modifiers
    if isinstance(key, Key):
        name = key.name or str(key)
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
            "f8": "f8",
            "f9": "f9",
        }
        token = mapping.get(name, name)
        char = " " if token == "space" else None
        return token, char, modifiers
    return str(key), None, modifiers
