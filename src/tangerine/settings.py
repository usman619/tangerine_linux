"""User preferences, persisted with QSettings (~/.config/open-tangerine/tangerine-linux.conf)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

from PyQt6.QtCore import QObject, QSettings, pyqtSignal

MODIFIERS = ("shift", "alt", "ctrl", "super")
MODIFIER_LABELS = {"shift": "Shift", "alt": "Alt", "ctrl": "Ctrl", "super": "Super"}


@dataclass
class Prefs:
    gestures_enabled: bool = True
    convert_key: str = "shift"
    tools_key: str = "alt"
    actions_key: str = "ctrl"

    output_mode: str = "beside"          # "beside" | "folder"
    output_folder: str = ""
    replace_originals: bool = False      # move originals to Trash after converting
    reveal_after: bool = False           # open the file manager when a job finishes

    image_quality: int = 90              # JPG/WEBP/AVIF quality for conversions
    pdf_dpi: int = 200                   # resolution for PDF → image

    last_folder: str = ""                # last Copy/Move destination
    first_run_done: bool = False

    def modifier_map(self) -> dict[str, str]:
        """{"shift": "CONVERT", ...}"""
        return {self.convert_key: "CONVERT", self.tools_key: "TOOLS", self.actions_key: "ACTIONS"}

    def key_for(self, mode: str) -> str:
        return {"CONVERT": self.convert_key, "TOOLS": self.tools_key, "ACTIONS": self.actions_key}[mode]

    def job_options(self) -> dict[str, Any]:
        """The subset of preferences the dispatcher needs (a plain dict, thread-safe)."""
        return {
            "output_dir": self.output_folder if self.output_mode == "folder" and self.output_folder else None,
            "replace_originals": self.replace_originals,
            "image_quality": self.image_quality,
            "pdf_dpi": self.pdf_dpi,
        }


class Settings(QObject):
    changed = pyqtSignal()

    def __init__(self, organization: str = "open-tangerine", application: str = "tangerine-linux"):
        super().__init__()
        self._qs = QSettings(organization, application)
        self.prefs = self._load()

    def _load(self) -> Prefs:
        p = Prefs()
        for f in fields(Prefs):
            if not self._qs.contains(f.name):
                continue
            raw = self._qs.value(f.name)
            default = getattr(p, f.name)
            try:
                if isinstance(default, bool):
                    value: Any = raw if isinstance(raw, bool) else str(raw).lower() in ("true", "1", "yes")
                elif isinstance(default, int):
                    value = int(raw)
                else:
                    value = str(raw)
            except (TypeError, ValueError):
                continue
            setattr(p, f.name, value)
        # repair an invalid modifier mapping
        keys = [p.convert_key, p.tools_key, p.actions_key]
        if len(set(keys)) != 3 or not set(keys) <= set(MODIFIERS):
            p.convert_key, p.tools_key, p.actions_key = "shift", "alt", "ctrl"
        return p

    def save(self, prefs: Prefs | None = None) -> None:
        if prefs is not None:
            self.prefs = prefs
        for key, value in asdict(self.prefs).items():
            self._qs.setValue(key, value)
        self._qs.sync()
        self.changed.emit()

    def update(self, **kwargs: Any) -> None:
        for k, v in kwargs.items():
            setattr(self.prefs, k, v)
        self.save()
