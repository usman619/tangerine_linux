from dataclasses import dataclass
from importlib import metadata
from pathlib import Path


def _version() -> str:
    try:
        return metadata.version("tangerine-linux")
    except metadata.PackageNotFoundError:
        return "0.1.0"  # keep in step with pyproject.toml


@dataclass(frozen=True)
class AppConfig:
    APP_NAME: str = "Open-Tangerine"
    APP_ID: str = "tangerine-linux"
    VERSION: str = _version()

    # Wheel geometry (window is taller than wide to fit the mode switcher)
    WINDOW_WIDTH: int = 460
    WINDOW_HEIGHT: int = 520
    OUTER_RADIUS: int = 164
    INNER_RADIUS: int = 62
    SLICE_GAP_DEG: float = 2.2

    IMAGE_EXTS: frozenset[str] = frozenset({
        ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif",
        ".heic", ".heif", ".avif", ".ico",
    })
    VECTOR_EXTS: frozenset[str] = frozenset({".svg"})
    VIDEO_EXTS: frozenset[str] = frozenset({
        ".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv", ".m4v", ".flv", ".mpg", ".mpeg",
    })
    AUDIO_EXTS: frozenset[str] = frozenset({
        ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".opus", ".aiff", ".aif", ".wma", ".aac",
    })
    PDF_EXTS: frozenset[str] = frozenset({".pdf"})
    DOC_EXTS: frozenset[str] = frozenset({".docx", ".doc", ".odt", ".rtf"})
    TEXT_EXTS: frozenset[str] = frozenset({".md", ".markdown", ".txt", ".html", ".htm"})
    EBOOK_EXTS: frozenset[str] = frozenset({".epub"})
    SHEET_EXTS: frozenset[str] = frozenset({".xlsx", ".xls", ".ods"})
    SLIDE_EXTS: frozenset[str] = frozenset({".pptx", ".ppt", ".odp"})
    SUBTITLE_EXTS: frozenset[str] = frozenset({".srt", ".vtt"})
    DATA_EXTS: frozenset[str] = frozenset({".csv", ".tsv", ".json"})
    ARCHIVE_EXTS: frozenset[str] = frozenset({
        ".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz",
    })

    @property
    def WINDOW_SIZE(self) -> int:  # kept for backwards compatibility
        return self.WINDOW_WIDTH

    @property
    def MEDIA_EXTS(self) -> frozenset[str]:
        return self.VIDEO_EXTS | self.AUDIO_EXTS

    @property
    def WHEELS(self) -> dict[str, tuple[str, ...]]:
        """Slices shown before any file is known (wheel opened from tray / shortcut)."""
        from tangerine.core.catalog import default_keys

        return {m: default_keys(m) for m in ("CONVERT", "TOOLS", "ACTIONS")}

    def get_contextual_slices(self, mode: str, file_paths: list[str]) -> tuple[str, ...]:
        """Keys of the slices that make sense for these files in this mode."""
        from tangerine.core.catalog import slices_for

        return tuple(s.key for s in slices_for(mode, file_paths))


def full_suffix(path: str | Path) -> str:
    """Lower-case extension, keeping compound archive suffixes (`.tar.gz`)."""
    name = Path(path).name.lower()
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if name.endswith(compound):
            return compound
    return Path(name).suffix


CONFIG = AppConfig()
