"""Job plumbing shared by every worker: cancellation, progress, subprocesses, results."""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ProgressFn = Callable[[float | None, str], None]


class Cancelled(Exception):
    """Raised inside a worker when the user cancelled the job."""


class MissingDependency(Exception):
    def __init__(self, key: str):
        from tangerine.core import deps

        self.key = key
        dep = deps.DEPENDENCIES.get(key)
        if dep is None:
            super().__init__(f"Missing component: {key}")
        else:
            super().__init__(f"{dep.name} is not installed. Install with: {deps.install_command(dep)}")


class ToolError(Exception):
    """An external tool exited with an error. The message is a short, readable reason."""


@dataclass
class JobResult:
    outputs: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    message: str | None = None       # one-line summary for actions ("Copied 2 paths")
    clipboard: str | None = None     # text the UI should put on the clipboard (GUI thread only)
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors and not self.cancelled


def unique_path(path: Path) -> Path:
    """`photo.jpg` → `photo_1.jpg` … so nothing is ever overwritten."""
    if not path.exists():
        return path
    name = path.name
    # keep compound suffixes like .tar.gz together
    suffix = "".join(path.suffixes[-2:]) if name.endswith((".tar.gz", ".tar.xz", ".tar.bz2")) else path.suffix
    stem = name[: -len(suffix)] if suffix else name
    counter = 1
    while True:
        candidate = path.with_name(f"{stem}_{counter}{suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def _tail(text: str, lines: int = 3) -> str:
    useful = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    return " ".join(useful[-lines:])[:300]


class Job:
    """Carries the cancel flag and progress callback through a dispatch.

    Workers call `job.run([...])` instead of `subprocess.run` so a cancel
    kills the child process immediately instead of letting it finish.
    """

    def __init__(self, on_progress: ProgressFn | None = None):
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._on_progress = on_progress
        # files/folders this job created that should be removed if it fails midway
        self._partial: list[Path] = []
        self.step = 0
        self.steps = 1

    # ---- cancellation -------------------------------------------------
    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self) -> None:
        self._cancel.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    # ---- progress -----------------------------------------------------
    def begin(self, steps: int) -> None:
        self.steps = max(1, steps)
        self.step = 0

    def report(self, fraction: float | None = None, detail: str = "") -> None:
        """fraction is progress *within the current step* (0..1) or None if unknown."""
        if self._on_progress is None:
            return
        if fraction is None:
            overall = None if self.steps == 1 else self.step / self.steps
        else:
            overall = (self.step + max(0.0, min(1.0, fraction))) / self.steps
        try:
            self._on_progress(overall, detail)
        except Exception:
            pass

    # ---- partial output tracking --------------------------------------
    def track(self, path: Path) -> Path:
        self._partial.append(path)
        return path

    def commit(self, path: Path) -> Path:
        if path in self._partial:
            self._partial.remove(path)
        return path

    def discard_partial(self) -> None:
        import shutil

        for p in self._partial:
            try:
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                elif p.exists():
                    p.unlink()
            except OSError:
                pass
        self._partial.clear()

    # ---- subprocesses -------------------------------------------------
    def run(
        self,
        cmd: list[str],
        *,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
        on_stdout_line: Callable[[str], None] | None = None,
    ) -> str:
        """Run cmd, honouring cancel. Returns stdout. Raises ToolError on failure."""
        self.check()
        with tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd) if cwd else None,
                env={**os.environ, **env} if env else None,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=err,
                text=True,
                errors="replace",
            )
            with self._lock:
                self._proc = proc
            if self._cancel.is_set():  # cancelled between check() and Popen
                proc.kill()
            out_chunks: list[str] = []
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    out_chunks.append(line)
                    if on_stdout_line is not None:
                        on_stdout_line(line)
                    if self._cancel.is_set():
                        break
                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise ToolError(f"{Path(cmd[0]).name} timed out")
            finally:
                with self._lock:
                    self._proc = None
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                if proc.stdout is not None:
                    proc.stdout.close()
            if self._cancel.is_set():
                raise Cancelled()
            if proc.returncode != 0:
                err.seek(0)
                reason = _tail(err.read().decode("utf-8", "replace")) or f"exit code {proc.returncode}"
                raise ToolError(f"{Path(cmd[0]).name} failed: {reason}")
            return "".join(out_chunks)

    def run_ffmpeg(self, args: list[str], duration: float | None = None, detail: str = "") -> None:
        """Run ffmpeg with machine-readable progress mapped onto job.report()."""
        from tangerine.core import deps

        ffmpeg = deps.binary("ffmpeg")

        def on_line(line: str) -> None:
            if not duration or not line.startswith("out_time_us="):
                return
            try:
                us = int(line.split("=", 1)[1])
            except ValueError:
                return
            self.report(us / 1_000_000 / duration, detail)

        self.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *args],
            on_stdout_line=on_line,
        )
