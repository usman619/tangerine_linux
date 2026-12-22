"""Global "drag + tap a modifier" detection (X11 / XWayland via pynput).

State machine:
  left button down → pointer moves ≥ DRAG_THRESHOLD_PX → a drag is in progress
  modifier tapped during the drag → summon (or switch) the wheel for that key
  left button up → the drop happened somewhere; hide a gesture-summoned wheel
  Esc while a wheel is open → dismiss

Pure Wayland compositors don't expose global input; there the wheel is opened
from the tray, the file-manager menu, or a keyboard shortcut running `tangerine-linux --summon`.
"""
from __future__ import annotations

import math
import threading

from PyQt6.QtCore import QObject, pyqtSignal

try:
    from pynput import keyboard, mouse
except Exception:  # no X server / unsupported backend
    keyboard = mouse = None  # type: ignore[assignment]


class HotkeyBridge(QObject):
    summon_wheel = pyqtSignal(str)   # "CONVERT", "TOOLS", or "ACTIONS"
    dismiss_wheel = pyqtSignal()


def _key_name(key) -> str | None:
    if keyboard is None:
        return None
    k = keyboard.Key
    groups = {
        "shift": (k.shift, k.shift_l, k.shift_r),
        "alt": (k.alt, k.alt_l, k.alt_r, k.alt_gr),
        "ctrl": (k.ctrl, k.ctrl_l, k.ctrl_r),
        "super": (k.cmd, k.cmd_l, k.cmd_r),
        "esc": (k.esc,),
    }
    for name, keys in groups.items():
        if key in keys:
            return name
    return None


class GlobalModifierMonitor:
    DRAG_THRESHOLD_PX = 12

    def __init__(self, bridge: HotkeyBridge, modifier_map: dict[str, str] | None = None):
        self.bridge = bridge
        self.enabled = True
        self.modifier_map = modifier_map or {"shift": "CONVERT", "alt": "TOOLS", "ctrl": "ACTIONS"}
        self.left_mouse_held = False
        self.is_dragging = False
        self.wheel_visible = False          # summoned by a gesture (auto-hides on release)
        self.overlay_open = False           # any wheel open (set by the UI) — for Esc
        self.press_origin: tuple[int, int] | None = None
        self.available = mouse is not None and keyboard is not None
        self.error: str | None = None
        self._mouse_listener = None
        self._kb_listener = None
        if not self.available:
            self.error = "pynput could not load an input backend"
            return
        try:
            self._mouse_listener = mouse.Listener(on_click=self._on_click, on_move=self._on_move)
            self._kb_listener = keyboard.Listener(on_press=self._on_key_press)
        except Exception as e:
            self.available = False
            self.error = str(e)

    def start(self) -> bool:
        if not self.available:
            return False
        try:
            assert self._mouse_listener is not None and self._kb_listener is not None
            self._mouse_listener.start()
            self._kb_listener.start()
            return True
        except Exception as e:
            self.available = False
            self.error = str(e)
            return False

    def stop(self) -> None:
        for listener in (self._mouse_listener, self._kb_listener):
            try:
                if listener is not None:
                    listener.stop()
            except Exception:
                pass

    def set_modifier_map(self, modifier_map: dict[str, str]) -> None:
        self.modifier_map = dict(modifier_map)

    # ---- pynput callbacks (listener threads) ----------------------------
    def _on_click(self, x: int, y: int, button, pressed: bool) -> None:
        if mouse is None or button != mouse.Button.left:
            return
        self.left_mouse_held = pressed
        if pressed:
            self.press_origin = (x, y)
            self.is_dragging = False
            return
        self.press_origin = None
        self.is_dragging = False
        if self.wheel_visible:
            self.wheel_visible = False
            # let Qt finish handling the drop before the wheel disappears
            threading.Timer(0.25, self.bridge.dismiss_wheel.emit).start()

    def _on_move(self, x: int, y: int) -> None:
        if self.left_mouse_held and not self.is_dragging and self.press_origin is not None:
            dx = x - self.press_origin[0]
            dy = y - self.press_origin[1]
            if math.hypot(dx, dy) >= self.DRAG_THRESHOLD_PX:
                self.is_dragging = True

    def _on_key_press(self, key) -> None:
        name = _key_name(key)
        if name is None:
            return
        if name == "esc":
            if self.overlay_open or self.wheel_visible:
                self.wheel_visible = False
                self.bridge.dismiss_wheel.emit()
            return
        if not self.enabled or not (self.left_mouse_held and self.is_dragging):
            return
        mode = self.modifier_map.get(name)
        if mode:
            self.wheel_visible = True
            self.bridge.summon_wheel.emit(mode)
