from __future__ import annotations

import os
import shutil
import sys
import tarfile
import tempfile
import uuid
import zipfile
from pathlib import Path

from tangerine.config import full_suffix
from tangerine.core.jobs import Job, unique_path


def _walk(paths: list[Path]):
    """Yield (absolute file, name inside archive) for files and folder trees."""
    for p in paths:
        if p.is_dir():
            for root, dirs, files in os.walk(p):
                dirs.sort()
                for name in sorted(files):
                    full = Path(root) / name
                    yield full, str(full.relative_to(p.parent))
        elif p.is_file():
            yield p, p.name


class ArchiveWorker:
    @staticmethod
    def make_zip(paths: list[Path], out: Path, job: Job | None = None) -> Path:
        job = job or Job()
        entries = list(_walk(paths))
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for i, (full, arc) in enumerate(entries):
                job.check()
                job.report(i / max(1, len(entries)), arc)
                zf.write(full, arcname=arc)
        return out

    @staticmethod
    def make_tar_gz(paths: list[Path], out: Path, job: Job | None = None) -> Path:
        job = job or Job()
        entries = list(_walk(paths))
        with tarfile.open(out, "w:gz") as tf:
            for i, (full, arc) in enumerate(entries):
                job.check()
                job.report(i / max(1, len(entries)), arc)
                tf.add(full, arcname=arc, recursive=False)
        return out

    @staticmethod
    def extract(src: Path, out_dir: Path, job: Job | None = None, unwrap: bool = True) -> Path:
        """Extract into out_dir. With unwrap, an archive holding a single top-level
        item yields that item directly (no `photos/photos/` nesting). Returns the result path."""
        job = job or Job()
        job.check()
        out_dir.mkdir(parents=True, exist_ok=True)
        if full_suffix(src) == ".zip":
            with zipfile.ZipFile(src) as zf:  # ZipFile.extract sanitises ../ and absolute paths
                members = zf.infolist()
                for i, m in enumerate(members):
                    job.check()
                    job.report(i / max(1, len(members)), m.filename)
                    zf.extract(m, out_dir)
        else:
            with tarfile.open(src) as tf:
                if sys.version_info >= (3, 12):
                    tf.extractall(out_dir, filter="data")  # refuses path traversal & devices
                else:
                    base = out_dir.resolve()
                    for m in tf.getmembers():
                        target = (out_dir / m.name).resolve()
                        if not target.is_relative_to(base) or m.issym() or m.islnk() or m.isdev():
                            continue
                        tf.extract(m, out_dir)
        children = list(out_dir.iterdir())
        if unwrap and len(children) == 1:
            child = children[0]
            parked = out_dir.parent / f".tangerine-{uuid.uuid4().hex[:8]}"
            child.rename(parked)
            out_dir.rmdir()
            final = unique_path(out_dir.parent / child.name)
            parked.rename(final)
            return final
        return out_dir

    @staticmethod
    def repack(src: Path, out: Path, target: str, job: Job | None = None) -> Path:
        with tempfile.TemporaryDirectory(prefix="tangerine-") as tmp:
            root = ArchiveWorker.extract(src, Path(tmp) / "x", job, unwrap=False)
            items = sorted(root.iterdir())
            if target.upper() == "ZIP":
                # keep the archive's own layout rather than adding an "x/" folder
                return ArchiveWorker.make_zip(items, out, job)
            return ArchiveWorker.make_tar_gz(items, out, job)

    @staticmethod
    def archive_stem(src: Path) -> str:
        name = src.name
        suffix = full_suffix(src)
        return name[: -len(suffix)] if suffix and name.lower().endswith(suffix) else src.stem


def rmtree_quiet(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
