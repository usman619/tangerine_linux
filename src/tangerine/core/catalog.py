"""What the wheel offers for a given set of files.

A *slice* is one segment of the radial wheel. The dispatcher knows how to
execute every slice key returned from here; nothing else decides what the
user is offered, so the wheel never shows an option that can't work.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from tangerine.config import CONFIG, full_suffix
from tangerine.core import deps

MODES = ("CONVERT", "TOOLS", "ACTIONS")


@dataclass(frozen=True)
class Slice:
    key: str                     # dispatcher target, e.g. "WEBP", "COMPRESS"
    label: str                   # text on the wheel
    verb: str                    # sentence shown in the hub on hover
    icon: str = ""               # VectorIconEngine name (defaults to key)
    needs: tuple[str, ...] = ()  # dependency keys from core.deps
    opens_dialog: bool = False   # asks for options before running

    @property
    def icon_name(self) -> str:
        return self.icon or self.key

    @property
    def available(self) -> bool:
        return not deps.missing(self.needs)

    @property
    def missing_hint(self) -> str:
        return deps.install_hint(self.needs)


# ---------------------------------------------------------------- file kinds
KIND_NAMES: dict[str, tuple[str, str]] = {
    "image": ("image", "images"),
    "vector": ("SVG", "SVGs"),
    "video": ("video", "videos"),
    "audio": ("audio file", "audio files"),
    "pdf": ("PDF", "PDFs"),
    "document": ("document", "documents"),
    "text": ("text file", "text files"),
    "ebook": ("e-book", "e-books"),
    "spreadsheet": ("spreadsheet", "spreadsheets"),
    "presentation": ("presentation", "presentations"),
    "subtitle": ("subtitle file", "subtitle files"),
    "data": ("data file", "data files"),
    "archive": ("archive", "archives"),
    "folder": ("folder", "folders"),
    "other": ("file", "files"),
    "mixed": ("file", "files"),
}

_KIND_BY_EXT: list[tuple[frozenset[str], str]] = [
    (CONFIG.IMAGE_EXTS, "image"),
    (CONFIG.VECTOR_EXTS, "vector"),
    (CONFIG.VIDEO_EXTS, "video"),
    (CONFIG.AUDIO_EXTS, "audio"),
    (CONFIG.PDF_EXTS, "pdf"),
    (CONFIG.DOC_EXTS, "document"),
    (CONFIG.TEXT_EXTS, "text"),
    (CONFIG.EBOOK_EXTS, "ebook"),
    (CONFIG.SHEET_EXTS, "spreadsheet"),
    (CONFIG.SLIDE_EXTS, "presentation"),
    (CONFIG.SUBTITLE_EXTS, "subtitle"),
    (CONFIG.DATA_EXTS, "data"),
    (CONFIG.ARCHIVE_EXTS, "archive"),
]


def file_kind(path: str | Path) -> str:
    if os.path.isdir(path):
        return "folder"
    ext = full_suffix(path)
    for exts, kind in _KIND_BY_EXT:
        if ext in exts:
            return kind
    return "other"


def selection_kind(paths: list[str]) -> str:
    kinds = {file_kind(p) for p in paths}
    if not kinds:
        return "other"
    if len(kinds) == 1:
        return next(iter(kinds))
    return "mixed"


def describe_selection(paths: list[str]) -> str:
    """'3 images', 'report.pdf', '2 files'."""
    if not paths:
        return ""
    if len(paths) == 1:
        name = Path(paths[0]).name
        return name if len(name) <= 22 else name[:19] + "…"
    one, many = KIND_NAMES.get(selection_kind(paths), ("file", "files"))
    return f"{len(paths)} {many}"


# ------------------------------------------------------------ key ↔ extension
_EXT_ALIASES = {".jpeg": ".jpg", ".tif": ".tiff", ".markdown": ".md", ".htm": ".html",
                ".tgz": ".tar.gz", ".aif": ".aiff"}


def target_ext(key: str) -> str:
    return "." + key.lower()


def normalized_ext(path: str | Path) -> str:
    ext = full_suffix(path)
    return _EXT_ALIASES.get(ext, ext)


def _without_own(keys: list[str], paths: list[str]) -> list[str]:
    """Drop the target the files already are (PNG → PNG is pointless)."""
    exts = {normalized_ext(p) for p in paths}
    if len(exts) != 1:
        return keys
    own = next(iter(exts))
    return [k for k in keys if target_ext(k) != own]


def _first_available(*keys: str) -> tuple[str, ...]:
    for k in keys:
        if deps.is_available(k):
            return (k,)
    return (keys[0],)


# --------------------------------------------------------------- convert wheel
def document_needs(src_ext: str, target: str) -> tuple[str, ...]:
    """Which tool converts a document of src_ext to target (built-in when empty)."""
    t = target.upper()
    src_ext = _EXT_ALIASES.get(src_ext, src_ext)
    if src_ext in (".md", ".txt", ".html"):
        if t in ("PDF", "TXT", "HTML", "MD"):
            return ()                              # Qt renders these natively
        if t == "DOCX" and src_ext != ".md":
            return _first_available("pandoc", "libreoffice")
        return ("pandoc",)                         # DOCX from md, EPUB
    if src_ext == ".epub":
        return ("pandoc",)
    if src_ext in (".docx", ".odt", ".rtf", ".doc"):
        if t in ("MD", "EPUB"):
            return ("libreoffice", "pandoc") if src_ext == ".doc" else ("pandoc",)
        return ("libreoffice",)
    return ("libreoffice",)


def _convert_slices(paths: list[str]) -> list[Slice]:
    kind = selection_kind(paths)
    count = len(paths)
    exts = {normalized_ext(p) for p in paths}
    reads_heic = bool(exts & {".heic", ".heif"})

    def fmt(key: str, needs: tuple[str, ...] = (), verb: str | None = None, label: str | None = None) -> Slice:
        return Slice(key, label or key, verb or f"Convert to {label or key}", needs=needs)

    if kind == "image":
        img_needs = ("heif",) if reads_heic else ()
        keys = _without_own(["PNG", "JPG", "WEBP", "AVIF", "TIFF", "PDF"], paths)
        out = [
            fmt(k, img_needs, verb="Combine into one PDF" if (k == "PDF" and count > 1) else None)
            for k in keys
        ]
        if exts == {".gif"}:
            out.insert(0, fmt("MP4", ("ffmpeg",), verb="Animated GIF → MP4 video"))
        return out
    if kind == "vector":
        return [fmt(k) for k in ("PNG", "JPG", "WEBP", "PDF")]
    if kind == "video":
        keys = _without_own(["MP4", "WEBM", "MOV", "MKV", "GIF", "MP3", "WAV"], paths)
        return [
            fmt(k, ("ffmpeg",), verb=f"Extract audio as {k}" if k in ("MP3", "WAV") else None)
            for k in keys
        ]
    if kind == "audio":
        keys = _without_own(["MP3", "M4A", "WAV", "FLAC", "OGG", "OPUS"], paths)
        return [fmt(k, ("ffmpeg",)) for k in keys]
    if kind == "pdf":
        return [
            fmt("PNG", ("poppler",), verb="Every page as a PNG"),
            fmt("JPG", ("poppler",), verb="Every page as a JPG"),
            fmt("TXT", verb="Extract the text"),
            fmt("DOCX", ("libreoffice",), verb="Editable Word document"),
        ]
    if kind in ("document", "text", "ebook"):
        candidates = {
            "document": ["PDF", "DOCX", "ODT", "TXT", "MD", "HTML", "EPUB"],
            "text": ["PDF", "DOCX", "HTML", "MD", "TXT", "EPUB"],
            "ebook": ["PDF", "DOCX", "MD", "HTML", "TXT"],
        }[kind]
        keys = _without_own(candidates, paths)
        src = next(iter(exts)) if len(exts) == 1 else ".docx"
        if len(exts) > 1:
            # mixed document types: union of what each needs
            return [
                fmt(k, tuple(dict.fromkeys(n for e in exts for n in document_needs(e, k))))
                for k in keys
            ]
        return [fmt(k, document_needs(src, k)) for k in keys]
    if kind == "spreadsheet":
        keys = _without_own(["PDF", "XLSX", "ODS", "CSV"], paths)
        return [fmt(k, ("libreoffice",)) for k in keys]
    if kind == "presentation":
        keys = _without_own(["PDF", "PNG", "PPTX", "ODP"], paths)
        return [
            fmt(k, ("libreoffice", "poppler") if k == "PNG" else ("libreoffice",),
                verb="Every slide as a PNG" if k == "PNG" else None)
            for k in keys
        ]
    if kind == "subtitle":
        return [fmt(k, verb="Plain text, no timestamps" if k == "TXT" else None)
                for k in _without_own(["SRT", "VTT", "TXT"], paths)]
    if kind == "data":
        keys = _without_own(["JSON", "CSV", "TSV", "XLSX"], paths)
        return [fmt(k, ("libreoffice",) if k == "XLSX" else ()) for k in keys]
    if kind == "archive":
        return [fmt(k, verb=f"Repack as .{k.lower()}") for k in _without_own(["ZIP", "TAR.GZ"], paths)]
    if kind == "folder":
        return [fmt("ZIP", verb="Compress to .zip"), fmt("TAR.GZ", verb="Compress to .tar.gz")]
    if kind == "mixed":
        kinds = {file_kind(p) for p in paths}
        out = []
        if kinds <= {"image", "vector", "pdf"}:
            out.append(fmt("PDF", ("heif",) if reads_heic else (), verb="Combine into one PDF"))
        out += [fmt("ZIP", verb="Compress to .zip"), fmt("TAR.GZ", verb="Compress to .tar.gz")]
        return out
    return [fmt("ZIP", verb="Compress to .zip")]


# ----------------------------------------------------------------- tools wheel
def _tools_slices(paths: list[str]) -> list[Slice]:
    kind = selection_kind(paths)
    count = len(paths)
    exts = {normalized_ext(p) for p in paths}

    if kind == "image":
        needs = ("heif",) if exts & {".heic", ".heif"} else ()
        out = [
            Slice("COMPRESS", "COMPRESS", "Make files smaller…", needs=needs, opens_dialog=True),
            Slice("RESIZE", "RESIZE", "Resize & rotate…", needs=needs, opens_dialog=True),
            Slice("CLEAN EXIF", "CLEAN EXIF", "Remove location & camera data", needs=needs),
            Slice("OCR", "OCR", "Copy the text in the image", needs=("tesseract",) + needs),
        ]
        if count > 1:
            out.insert(0, Slice("MERGE", "MERGE", "Combine into one PDF", needs=needs))
        return out
    if kind == "video":
        return [
            Slice("COMPRESS", "COMPRESS", "Make videos smaller…", needs=("ffmpeg",), opens_dialog=True),
            Slice("TRIM", "TRIM", "Cut a clip…", needs=("ffmpeg",), opens_dialog=True),
            Slice("MUTE", "MUTE", "Remove the audio track", needs=("ffmpeg",)),
            Slice("EXTRACT AUDIO", "AUDIO", "Save the soundtrack as MP3", icon="MP3", needs=("ffmpeg",)),
        ]
    if kind == "audio":
        return [
            Slice("TRIM", "TRIM", "Cut a clip…", needs=("ffmpeg",), opens_dialog=True),
            Slice("COMPRESS", "COMPRESS", "Lower the bitrate…", needs=("ffmpeg",), opens_dialog=True),
            Slice("NORMALIZE", "NORMALIZE", "Even out loudness", needs=("ffmpeg",)),
        ]
    if kind == "pdf":
        out = [
            Slice("SPLIT", "SPLIT", "One PDF per page"),
            Slice("COMPRESS", "COMPRESS", "Shrink the PDF…", needs=("ghostscript",), opens_dialog=True),
            Slice("ROTATE", "ROTATE", "Rotate pages 90° clockwise"),
            Slice("EXTRACT IMAGES", "IMAGES", "Save the embedded pictures", icon="IMAGE"),
        ]
        if count > 1:
            out.insert(0, Slice("MERGE", "MERGE", "Merge into one PDF"))
        return out
    if kind == "archive":
        return [Slice("EXTRACT", "EXTRACT", "Extract here")]
    if kind == "mixed" and count > 1 and {file_kind(p) for p in paths} <= {"image", "vector", "pdf"}:
        return [Slice("MERGE", "MERGE", "Combine into one PDF")]
    return []


# --------------------------------------------------------------- actions wheel
def _action_slices(paths: list[str]) -> list[Slice]:
    has_dir = any(os.path.isdir(p) for p in paths)
    out = [
        Slice("FLOAT", "FLOAT", "Keep on a floating shelf"),
        Slice("COPY", "COPY", "Copy to a folder…", opens_dialog=True),
        Slice("MOVE", "MOVE", "Move to a folder…", opens_dialog=True),
        Slice("COPY PATH", "COPY PATH", "Copy the full path"),
        Slice("TERMINAL", "TERMINAL", "Open a terminal here"),
        Slice("ZIP", "ZIP", "Compress to .zip"),
    ]
    if not has_dir:
        out.append(Slice("SHA256", "SHA-256", "Copy the SHA-256 checksum"))
    return out


# ----------------------------------------------------------- default wheels
_DEFAULTS: dict[str, list[Slice]] = {
    "CONVERT": [
        Slice("PNG", "PNG", "Convert images to PNG"),
        Slice("JPG", "JPG", "Convert images to JPG"),
        Slice("WEBP", "WEBP", "Convert images to WEBP"),
        Slice("PDF", "PDF", "Convert to PDF"),
        Slice("MP4", "MP4", "Convert videos to MP4", needs=("ffmpeg",)),
        Slice("MP3", "MP3", "Convert to MP3", needs=("ffmpeg",)),
    ],
    "TOOLS": [
        Slice("COMPRESS", "COMPRESS", "Make files smaller…", opens_dialog=True),
        Slice("RESIZE", "RESIZE", "Resize & rotate images…", opens_dialog=True),
        Slice("TRIM", "TRIM", "Cut a clip…", needs=("ffmpeg",), opens_dialog=True),
        Slice("MERGE", "MERGE", "Combine into one PDF"),
        Slice("SPLIT", "SPLIT", "Split a PDF into pages"),
        Slice("EXTRACT", "EXTRACT", "Extract an archive"),
    ],
}


def slices_for(mode: str, paths: list[str]) -> list[Slice]:
    mode = mode if mode in MODES else "CONVERT"
    if not paths:
        if mode == "ACTIONS":
            return _action_slices([])
        return list(_DEFAULTS[mode])
    if mode == "CONVERT":
        return _convert_slices(paths)
    if mode == "TOOLS":
        return _tools_slices(paths)
    return _action_slices(paths)


def default_keys(mode: str) -> tuple[str, ...]:
    return tuple(s.key for s in slices_for(mode, []))


def find_slice(mode: str, key: str, paths: list[str]) -> Slice | None:
    for s in slices_for(mode, paths):
        if s.key == key:
            return s
    return None
