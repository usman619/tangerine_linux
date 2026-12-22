"""Runs a wheel selection: options dialog → background job → toast with the result."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog, QFileDialog

from tangerine.core.catalog import Slice, describe_selection, find_slice
from tangerine.core.dispatcher import ConversionDispatcher
from tangerine.core.jobs import Job, JobResult
from tangerine.settings import Settings
from tangerine.ui import desktop
from tangerine.ui.dialogs import CompressDialog, ResizeRotateDialog, TrimMediaDialog
from tangerine.ui.shelf import FloatingShelf
from tangerine.ui.theme import mode_color
from tangerine.ui.toast import Toast, show_toast

PROGRESS_DELAY_MS = 350   # fast jobs finish before a progress toast would even appear

TOOL_DIALOGS = {"COMPRESS": CompressDialog, "RESIZE": ResizeRotateDialog, "TRIM": TrimMediaDialog}
DOING = {
    "COMPRESS": "Compressing", "RESIZE": "Resizing", "CLEAN EXIF": "Cleaning", "OCR": "Reading text in",
    "MERGE": "Merging", "SPLIT": "Splitting", "TRIM": "Trimming", "MUTE": "Muting",
    "EXTRACT AUDIO": "Extracting audio from", "NORMALIZE": "Normalizing", "ROTATE": "Rotating",
    "EXTRACT IMAGES": "Extracting images from", "EXTRACT": "Extracting", "ZIP": "Zipping",
    "SHA256": "Hashing", "COPY": "Copying", "MOVE": "Moving",
}
DONE = {
    "COMPRESS": "Compressed", "RESIZE": "Resized", "CLEAN EXIF": "Metadata removed",
    "OCR": "Text copied to clipboard", "MERGE": "Merged into one PDF", "SPLIT": "Split into pages",
    "TRIM": "Clip saved", "MUTE": "Audio track removed", "EXTRACT AUDIO": "Audio extracted",
    "NORMALIZE": "Loudness evened out", "ROTATE": "Pages rotated", "EXTRACT IMAGES": "Images extracted",
    "EXTRACT": "Extracted", "ZIP": "Zipped",
}
FAILED = {"CONVERT": "Couldn't convert", "TOOLS": "Couldn't finish", "ACTIONS": "Action failed"}


@dataclass
class HistoryEntry:
    title: str
    outputs: list[Path]
    when: float = field(default_factory=time.time)


class _Bridge(QObject):
    progress = pyqtSignal(float, str)   # fraction (-1 = unknown), detail
    done = pyqtSignal(object)


class TaskRunner(QObject):
    history_changed = pyqtSignal()
    MAX_HISTORY = 10

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.history: list[HistoryEntry] = []
        self._live: set[_Bridge] = set()

    # ------------------------------------------------------------------ entry
    def run(self, files: list[str], mode: str, key: str) -> None:
        files = [f for f in files if f]
        if not files:
            return
        sl = find_slice(mode, key, files)
        if sl is None:
            show_toast(f"{key.title()} doesn't apply to {describe_selection(files)}",
                       icon_type="warning", subtitle="Pick another slice, or switch wheels.")
            return
        if not sl.available:
            self._missing_toast(sl)
            return
        if mode == "ACTIONS" and key == "FLOAT":
            FloatingShelf.float_files(files)
            return

        options = self.settings.prefs.job_options()
        if mode == "TOOLS" and key in TOOL_DIALOGS:
            dlg = TOOL_DIALOGS[key](files)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            options.update(dlg.options())
        elif mode == "ACTIONS" and key in ("COPY", "MOVE"):
            verb = "Copy" if key == "COPY" else "Move"
            start = self.settings.prefs.last_folder or str(Path(files[0]).parent)
            dest = QFileDialog.getExistingDirectory(
                None, f"{verb} {describe_selection(files)} to…", start)
            if not dest:
                return
            self.settings.update(last_folder=dest)
            options["dest"] = dest
        self.start(files, mode, sl, options)

    # ---------------------------------------------------------------- running
    def start(self, files: list[str], mode: str, sl: Slice, options: dict) -> Job:
        bridge = _Bridge()
        self._live.add(bridge)
        job = Job(on_progress=lambda f, d: bridge.progress.emit(-1.0 if f is None else f, d))
        state: dict = {"toast": None, "finished": False}

        def show_progress() -> None:
            if state["finished"]:
                return
            toast = Toast(self._progress_title(mode, sl, files), describe_selection(files), "progress",
                          cancellable=True, accent=mode_color(mode))
            toast.cancel_requested.connect(job.cancel)
            state["toast"] = toast.popup()

        def on_progress(fraction: float, detail: str) -> None:
            if state["toast"] is not None:
                state["toast"].set_progress(None if fraction < 0 else fraction, detail)

        def on_done(result: JobResult) -> None:
            state["finished"] = True
            self._live.discard(bridge)
            self._finished(result, files, mode, sl, state["toast"])

        bridge.progress.connect(on_progress)
        bridge.done.connect(on_done)
        QTimer.singleShot(PROGRESS_DELAY_MS, show_progress)

        def work() -> None:
            try:
                result = ConversionDispatcher.dispatch(files, mode, sl.key, options, job)
            except Exception as e:  # last-resort guard: never lose a job silently
                result = JobResult(errors=[f"Unexpected error: {e}"])
            bridge.done.emit(result)
        threading.Thread(target=work, name=f"tangerine-{sl.key}", daemon=True).start()
        return job

    # ---------------------------------------------------------------- results
    def _finished(self, result: JobResult, files: list[str], mode: str, sl: Slice,
                  toast: Toast | None) -> None:
        if result.clipboard:
            QGuiApplication.clipboard().setText(result.clipboard)

        kind, title, subtitle, actions = self.describe_result(result, files, mode, sl)
        if result.outputs:
            self._remember(title, result.outputs)
            if self.settings.prefs.reveal_after:
                desktop.reveal(result.outputs)
        if toast is not None:
            toast.finish(kind, title, subtitle, actions, 7000 if kind == "error" else 5000)
        else:
            show_toast(title, icon_type=kind, subtitle=subtitle, actions=actions,
                       duration_ms=7000 if kind == "error" else 4000)

    def describe_result(self, r: JobResult, files: list[str], mode: str, sl: Slice):
        outs = r.outputs
        actions: list = []
        if r.cancelled:
            return "warning", "Cancelled", "Nothing was left half-written.", []

        if outs:
            if len(outs) == 1 and outs[0].is_file():
                actions = [("Show in Folder", lambda p=outs[0]: desktop.reveal(p)),
                           ("Open", lambda p=outs[0]: desktop.open_path(p))]
            elif len(outs) == 1:
                actions = [("Open Folder", lambda p=outs[0]: desktop.open_path(p))]
            else:
                actions = [("Show in Folder", lambda ps=list(outs): desktop.reveal(ps))]

        if mode == "CONVERT":
            title = f"Converted to {sl.label}"
            if len(outs) > 1:
                title = f"Converted {len(outs)} files to {sl.label}"
        elif mode == "TOOLS":
            title = DONE.get(sl.key, "Done")
            if sl.key == "OCR" and not r.clipboard:
                title = "No text found"
        else:
            title = r.message or DONE.get(sl.key, "Done")

        parts: list[str] = []
        if len(outs) == 1:
            parts.append(outs[0].name)
        elif len(outs) > 1:
            parent = outs[0].parent
            where = parent.name if all(o.parent == parent for o in outs) else "their folders"
            parts.append(f"{len(outs)} files in {where}")
        if r.message and mode != "ACTIONS":
            parts.append(r.message)
        parts += r.notes

        if r.errors:
            first = r.errors[0]
            more = f" (+{len(r.errors) - 1} more)" if len(r.errors) > 1 else ""
            cmd = first.split("Install with: ", 1)[1] if "Install with: " in first else None
            if not outs and not (mode == "ACTIONS" and r.message):
                fail_title = f"{FAILED[mode]} to {sl.label}" if mode == "CONVERT" else FAILED[mode]
                err_actions = [("Copy Command", lambda c=cmd: QGuiApplication.clipboard().setText(c))] if cmd else []
                return "error", fail_title, first + more, err_actions
            parts.append(f"{len(r.errors)} failed — {first}")
            return "warning", title, " · ".join(parts), actions

        if not outs and not r.message:
            return "info", "Nothing to do", " · ".join(r.notes) or "No files needed changing.", []
        return "success", title, " · ".join(parts), actions

    def _missing_toast(self, sl: Slice) -> None:
        from tangerine.core import deps

        gone = deps.missing(sl.needs)
        cmd = " && ".join(deps.install_command(d) for d in gone)
        names = " and ".join(d.name for d in gone)
        show_toast(f"{sl.label} needs {names}", icon_type="warning", duration_ms=9000,
                   subtitle=f"Install it, then try again:\n{cmd}",
                   actions=[("Copy Command", lambda: QGuiApplication.clipboard().setText(cmd))])

    @staticmethod
    def _progress_title(mode: str, sl: Slice, files: list[str]) -> str:
        what = describe_selection(files)
        if mode == "CONVERT":
            return f"Converting to {sl.label}…"
        return f"{DOING.get(sl.key, 'Working on')} {what}…"

    def _remember(self, title: str, outputs: list[Path]) -> None:
        self.history.insert(0, HistoryEntry(title, list(outputs)))
        del self.history[self.MAX_HISTORY:]
        self.history_changed.emit()
