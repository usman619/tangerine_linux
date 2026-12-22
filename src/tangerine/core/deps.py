"""Registry of the optional system tools Tangerine shells out to.

Every slice on the wheel declares which of these it needs, so the UI can
dim slices whose tool is missing and tell the user exactly what to install.
"""
from __future__ import annotations

import importlib.util
import shlex
import shutil
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Dependency:
    key: str
    name: str
    purpose: str
    binaries: tuple[str, ...] = ()
    python_module: str | None = None
    apt: str = ""
    dnf: str = ""
    pacman: str = ""
    pip: str = ""

    @property
    def available(self) -> bool:
        return is_available(self.key)


DEPENDENCIES: dict[str, Dependency] = {
    d.key: d
    for d in (
        Dependency(
            "ffmpeg", "FFmpeg", "Audio & video conversion, trimming and compression",
            binaries=("ffmpeg",), apt="ffmpeg", dnf="ffmpeg", pacman="ffmpeg",
        ),
        Dependency(
            "libreoffice", "LibreOffice", "Word, spreadsheet and slide documents",
            binaries=("soffice", "libreoffice"),
            apt="libreoffice", dnf="libreoffice", pacman="libreoffice-fresh",
        ),
        Dependency(
            "pandoc", "Pandoc", "Markdown, HTML and EPUB conversion",
            binaries=("pandoc",), apt="pandoc", dnf="pandoc", pacman="pandoc",
        ),
        Dependency(
            "poppler", "Poppler", "Rendering PDF pages to images",
            binaries=("pdftoppm",), apt="poppler-utils", dnf="poppler-utils", pacman="poppler",
        ),
        Dependency(
            "ghostscript", "Ghostscript", "PDF compression",
            binaries=("gs",), apt="ghostscript", dnf="ghostscript", pacman="ghostscript",
        ),
        Dependency(
            "tesseract", "Tesseract OCR", "Reading text from images",
            binaries=("tesseract",),
            apt="tesseract-ocr", dnf="tesseract", pacman="tesseract tesseract-data-eng",
        ),
        Dependency(
            "heif", "pillow-heif", "Opening HEIC photos from iPhones",
            python_module="pillow_heif", pip="pillow-heif",
        ),
    )
}


@lru_cache(maxsize=None)
def _probe(key: str) -> str | None:
    dep = DEPENDENCIES.get(key)
    if dep is None:
        return None
    if dep.python_module:
        return dep.python_module if importlib.util.find_spec(dep.python_module) else None
    for binary in dep.binaries:
        found = shutil.which(binary)
        if found:
            return found
    return None


def refresh() -> None:
    """Forget cached lookups (call after the user installs something)."""
    _probe.cache_clear()


def is_available(key: str) -> bool:
    return _probe(key) is not None


def binary(key: str) -> str:
    """Absolute path of the tool's executable. Raises MissingDependency."""
    from tangerine.core.jobs import MissingDependency

    found = _probe(key)
    if not found:
        raise MissingDependency(key)
    return found


def missing(keys: tuple[str, ...] | list[str]) -> list[Dependency]:
    return [DEPENDENCIES[k] for k in keys if k in DEPENDENCIES and not is_available(k)]


@lru_cache(maxsize=1)
def _distro_family() -> str:
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8").lower()
    except OSError:
        return "debian"
    ids = " ".join(
        line.split("=", 1)[1].strip('"')
        for line in text.splitlines()
        if line.startswith(("id=", "id_like="))
    )
    if any(x in ids for x in ("arch", "manjaro", "endeavouros")):
        return "arch"
    if any(x in ids for x in ("fedora", "rhel", "centos", "suse")):
        return "fedora"
    return "debian"


def install_command(dep: Dependency, short: bool = False) -> str:
    """Command that installs dep. Python packages go into *this* interpreter (a venv's
    pip may not be on PATH); short=True gives the compact form for display."""
    if dep.pip:
        if short:
            return f"pip install {dep.pip}"
        return f"{shlex.quote(sys.executable)} -m pip install {dep.pip}"
    family = _distro_family()
    if family == "arch":
        return f"sudo pacman -S {dep.pacman}"
    if family == "fedora":
        return f"sudo dnf install {dep.dnf}"
    return f"sudo apt install {dep.apt}"


def install_hint(keys: tuple[str, ...] | list[str]) -> str:
    """Human readable 'Needs X — install with …' for the missing deps among keys."""
    gone = missing(keys)
    if not gone:
        return ""
    names = " + ".join(d.name for d in gone)
    commands = " && ".join(install_command(d) for d in gone)
    return f"Needs {names}. Install with: {commands}"
