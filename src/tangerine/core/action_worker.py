"""File actions (Ctrl wheel). Pure functions: no Qt widgets, safe to call off the GUI thread.

Clipboard writes and folder pickers happen in the UI layer; these helpers
compute text or perform file operations and report what they did.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from tangerine.core.doc_worker import DocWorker
from tangerine.core.jobs import Job, unique_path

# (binary, args-before-dir) — first one found wins. $TERMINAL is tried before these.
TERMINALS: list[tuple[str, list[str]]] = [
    ("ptyxis", ["--new-window", "--working-directory={dir}"]),
    ("kgx", ["--working-directory={dir}"]),
    ("gnome-terminal", ["--working-directory={dir}"]),
    ("konsole", ["--workdir", "{dir}"]),
    ("xfce4-terminal", ["--working-directory={dir}"]),
    ("mate-terminal", ["--working-directory={dir}"]),
    ("tilix", ["--working-directory={dir}"]),
    ("terminator", ["--working-directory={dir}"]),
    ("kitty", ["--directory", "{dir}"]),
    ("alacritty", ["--working-directory", "{dir}"]),
    ("wezterm", ["start", "--cwd", "{dir}"]),
    ("foot", ["--working-directory={dir}"]),
    ("xterm", []),
]


def _folder_of(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_dir() else p.parent


class ActionWorker:
    @staticmethod
    def path_text(file_paths: list[str]) -> str:
        return "\n".join(os.path.abspath(p) for p in file_paths)

    @staticmethod
    def sha256_text(file_paths: list[str], job: Job | None = None) -> str:
        job = job or Job()
        lines = []
        files = [Path(p) for p in file_paths if Path(p).is_file()]
        job.begin(len(files))
        for i, p in enumerate(files):
            job.step = i
            job.check()
            job.report(None, f"Hashing {p.name}")
            lines.append(f"{DocWorker.compute_sha256(p)}  {p.name}")
        return "\n".join(lines)

    @staticmethod
    def terminal_command(folder: Path) -> list[str] | None:
        env_term = os.environ.get("TERMINAL")
        candidates = ([(env_term, [])] if env_term else []) + TERMINALS
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        if "kde" in desktop:
            candidates.sort(key=lambda c: c[0] != "konsole")
        elif "xfce" in desktop:
            candidates.sort(key=lambda c: c[0] != "xfce4-terminal")
        for binary, args in candidates:
            exe = shutil.which(binary)
            if exe:
                return [exe, *(a.format(dir=folder) for a in args)]
        return None

    @staticmethod
    def open_terminal(file_path: str) -> str:
        folder = _folder_of(file_path)
        cmd = ActionWorker.terminal_command(folder)
        if cmd is None:
            raise FileNotFoundError("No terminal emulator found. Set $TERMINAL to your terminal's command.")
        subprocess.Popen(cmd, cwd=folder, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opened {Path(cmd[0]).name} in {folder.name or folder}"

    @staticmethod
    def copy_or_move_files(file_paths: list[str], dest_dir: str | Path, move: bool = False,
                           job: Job | None = None) -> list[Path]:
        job = job or Job()
        dest = Path(dest_dir)
        if not dest.is_dir():
            raise NotADirectoryError(f"{dest} is not a folder")
        done: list[Path] = []
        job.begin(len(file_paths))
        for i, fp in enumerate(file_paths):
            job.step = i
            job.check()
            src = Path(fp)
            job.report(None, src.name)
            if src.resolve().parent == dest.resolve():
                continue  # already there
            target = unique_path(dest / src.name)
            if move:
                shutil.move(str(src), target)
            elif src.is_dir():
                shutil.copytree(src, target)
            else:
                shutil.copy2(src, target)
            done.append(target)
        return done
