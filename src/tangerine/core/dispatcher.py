"""Turns (files, wheel, slice) into work. Runs on a background thread.

Rules every operation follows:
  * originals are never modified (unless the user enabled "replace originals",
    in which case the original goes to the Trash, never deleted);
  * outputs never overwrite anything (`name_1.ext`);
  * operations that produce many files put them in one folder;
  * every failure ends up in JobResult.errors with a readable reason.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Callable

from tangerine.core import deps
from tangerine.core.action_worker import ActionWorker
from tangerine.core.archive_worker import ArchiveWorker
from tangerine.core.catalog import file_kind, normalized_ext, target_ext
from tangerine.core.doc_worker import DocWorker
from tangerine.core.image_worker import ImageWorker
from tangerine.core.jobs import Cancelled, Job, JobResult, MissingDependency, ToolError, unique_path
from tangerine.core.media_worker import AUDIO_CODECS, MediaWorker
from tangerine.core.pdf_worker import PDFWorker, page_count

LOSSLESS_AUDIO = {".wav", ".flac", ".aiff", ".aif"}
WRITABLE_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".avif", ".tif", ".tiff", ".bmp", ".gif"}


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def friendly_error(e: BaseException) -> str:
    try:
        from PIL import UnidentifiedImageError

        if isinstance(e, UnidentifiedImageError):
            return "not a readable image"
    except ImportError:
        pass
    if isinstance(e, (ToolError, MissingDependency)):
        return str(e)
    if isinstance(e, PermissionError):
        return "permission denied"
    if isinstance(e, OSError) and e.strerror:
        return e.strerror.lower()
    text = str(e).strip()
    return text[:200] if text else type(e).__name__


def trash(path: Path) -> bool:
    try:
        from PyQt6.QtCore import QFile

        res = QFile.moveToTrash(str(path))
        return bool(res[0] if isinstance(res, tuple) else res)
    except Exception:
        return False


class _Run:
    """State for one dispatch: options, output placement, result collection."""

    def __init__(self, job: Job, result: JobResult, opts: dict[str, Any]):
        self.job = job
        self.result = result
        self.opts = opts
        self.bytes_before = 0
        self.bytes_after = 0

    def out(self, src: Path, name: str) -> Path:
        folder = self.opts.get("output_dir")
        base = Path(folder) if folder and Path(folder).is_dir() else src.parent
        return self.job.track(unique_path(base / name))

    def note(self, text: str) -> None:
        self.result.notes.append(text)

    def each(self, paths: list[Path], fn: Callable[[Path], Any], replaceable: bool = False) -> None:
        self.job.begin(len(paths))
        for i, p in enumerate(paths):
            self.job.step = i
            self.job.check()
            self.job.report(0.0, p.name)
            try:
                produced = fn(p)
            except (Cancelled, MissingDependency):
                raise
            except Exception as e:  # one bad file must not stop the batch
                self.job.discard_partial()
                self.result.errors.append(f"{p.name}: {friendly_error(e)}")
                continue
            items = [x for x in (produced if isinstance(produced, list) else [produced]) if x]
            for x in items:
                self.job.commit(x)
            self.job._partial.clear()
            if replaceable and self.opts.get("replace_originals") and len(items) == 1 and items[0].is_file():
                items = [self._replace(p, items[0])]
            self.result.outputs.extend(items)
        self.job.step = len(paths)
        self.job.report(None, "")

    def single(self, fn: Callable[[], Any]) -> None:
        self.job.begin(1)
        try:
            produced = fn()
        except (Cancelled, MissingDependency):
            raise
        except Exception as e:
            self.job.discard_partial()
            self.result.errors.append(friendly_error(e))
            return
        items = [x for x in (produced if isinstance(produced, list) else [produced]) if x]
        for x in items:
            self.job.commit(x)
        self.result.outputs.extend(items)

    @staticmethod
    def _replace(original: Path, output: Path) -> Path:
        if not trash(original):
            return output
        if output.suffix.lower() == original.suffix.lower() and not original.exists():
            output.rename(original)
            return original
        return output

    def track_savings(self, before: Path, after: Path) -> bool:
        """Record sizes; drop the output (return False) if it isn't smaller."""
        b, a = before.stat().st_size, after.stat().st_size
        if a >= b:
            after.unlink(missing_ok=True)
            self.note(f"{before.name} is already as small as it gets")
            return False
        self.bytes_before += b
        self.bytes_after += a
        return True


class ConversionDispatcher:
    get_unique_path = staticmethod(unique_path)

    @classmethod
    def dispatch(
        cls,
        file_paths: list[str],
        mode: str,
        target: str,
        options: dict[str, Any] | None = None,
        job: Job | None = None,
    ) -> JobResult:
        job = job or Job()
        result = JobResult()
        paths = [Path(p) for p in file_paths if os.path.exists(p)]
        gone = len(file_paths) - len(paths)
        if gone:
            result.errors.append(f"{gone} item(s) no longer exist")
        if not paths:
            return result

        run = _Run(job, result, dict(options or {}))
        handler = {"CONVERT": cls._convert, "TOOLS": cls._tools, "ACTIONS": cls._actions}.get(mode)
        if handler is None:
            result.errors.append(f"Unknown wheel {mode!r}")
            return result
        try:
            handler(paths, target.upper(), run)
        except Cancelled:
            job.discard_partial()
            result.cancelled = True
        except MissingDependency as e:
            job.discard_partial()
            result.errors.append(str(e))
        if run.bytes_before:
            saved = run.bytes_before - run.bytes_after
            pct = 100 * saved / run.bytes_before
            result.message = (f"{human_size(run.bytes_before)} → {human_size(run.bytes_after)} "
                              f"(−{pct:.0f}%)")
        return result

    # ================================================================ CONVERT
    @classmethod
    def _convert(cls, paths: list[Path], target: str, run: _Run) -> None:
        job, opts = run.job, run.opts
        t_ext = target_ext(target)
        kinds = {file_kind(p) for p in paths}

        if target == "PDF" and len(paths) > 1 and kinds <= {"image", "vector", "pdf"}:
            suffix = "merged" if kinds == {"pdf"} else "combined"

            def combine():
                return PDFWorker.combine(paths, run.out(paths[0], f"{paths[0].stem}_{suffix}.pdf"), job)
            return run.single(combine)

        if target in ("ZIP", "TAR.GZ") and "archive" not in kinds:
            return cls._archive(paths, target, run)

        dpi = int(opts.get("pdf_dpi", 200))
        quality = int(opts.get("image_quality", 90))

        def one(p: Path):
            kind = file_kind(p)
            if normalized_ext(p) == t_ext:
                run.note(f"{p.name} is already {target}")
                return None
            if kind == "archive":
                return ArchiveWorker.repack(p, run.out(p, ArchiveWorker.archive_stem(p) + t_ext), target, job)
            out = run.out(p, p.stem + t_ext)
            if kind == "vector":
                return DocWorker.render_svg(p, out, target)
            if kind == "image":
                if target == "MP4":
                    return MediaWorker.convert(p, out, job)
                return ImageWorker.convert(p, out, target, quality)
            if kind in ("video", "audio"):
                if kind == "audio" and target not in ("MP3", "M4A", "WAV", "FLAC", "OGG", "OPUS"):
                    raise ValueError(f"audio can't become {target}")
                return MediaWorker.convert(p, out, job)
            if kind == "pdf":
                if target in ("PNG", "JPG"):
                    return cls._render_pages(p, p, target, dpi, run, "pages")
                if target == "TXT":
                    if PDFWorker.extract_text(p, out) is None:
                        raise ToolError("this PDF has no text layer (it may be a scan)")
                    return out
                if target == "DOCX":
                    return DocWorker.libreoffice(p, out, "docx", job)
            if kind in ("document", "text", "ebook"):
                return DocWorker.convert_document(p, out, target, job)
            if kind == "spreadsheet":
                return DocWorker.libreoffice(p, out, target.lower(), job)
            if kind == "presentation":
                if target == "PNG":
                    deps.binary("poppler")
                    with tempfile.TemporaryDirectory(prefix="tangerine-") as tmp:
                        pdf = DocWorker.libreoffice(p, Path(tmp) / f"{p.stem}.pdf", "pdf", job)
                        return cls._render_pages(pdf, p, "PNG", dpi, run, "slides")
                return DocWorker.libreoffice(p, out, target.lower(), job)
            if kind == "subtitle":
                return DocWorker.convert_subtitle(p, out, target)
            if kind == "data":
                return DocWorker.convert_data(p, out, target, job)
            raise ValueError(f"can't convert {p.suffix or 'this file'} to {target}")

        run.each(paths, one, replaceable=True)

    @staticmethod
    def _render_pages(pdf: Path, source: Path, target: str, dpi: int, run: _Run, word: str):
        folder = run.out(source, f"{source.stem}_{word}")
        images = PDFWorker.to_images(pdf, folder, target.lower(), dpi, run.job)
        if not images:
            raise ToolError("no pages were rendered")
        if len(images) == 1:
            single = run.out(source, source.stem + target_ext(target))
            return PDFWorker.move_single(images, folder, single)[0]
        run.note(f"{len(images)} {word}")
        return folder

    @staticmethod
    def _archive(paths: list[Path], target: str, run: _Run) -> None:
        ext = target_ext(target)
        if len(paths) == 1:
            name = paths[0].name if paths[0].is_dir() else paths[0].stem
        else:
            name = "Archive"

        def make():
            out = run.out(paths[0], name + ext)
            if target == "ZIP":
                return ArchiveWorker.make_zip(paths, out, run.job)
            return ArchiveWorker.make_tar_gz(paths, out, run.job)
        run.single(make)

    # ================================================================= TOOLS
    @classmethod
    def _tools(cls, paths: list[Path], target: str, run: _Run) -> None:
        job, opts = run.job, run.opts

        if target == "MERGE":
            if len(paths) < 2:
                run.result.errors.append("Select two or more files to merge")
                return
            kinds = {file_kind(p) for p in paths}
            if not kinds <= {"image", "vector", "pdf"}:
                run.result.errors.append("Only PDFs and images can be merged")
                return
            suffix = "merged" if kinds == {"pdf"} else "combined"
            return run.single(lambda: PDFWorker.combine(
                paths, run.out(paths[0], f"{paths[0].stem}_{suffix}.pdf"), job))

        if target == "OCR":
            texts: list[str] = []

            def ocr(p: Path):
                exe = deps.binary("tesseract")
                text = job.run([exe, str(p), "stdout"], timeout=300).strip()
                if not text:
                    raise ToolError("no text found")
                texts.append(text)
                out = run.out(p, f"{p.stem}.txt")
                out.write_text(text + "\n", encoding="utf-8")
                return out
            run.each(paths, ocr)
            if texts:
                run.result.clipboard = "\n\n".join(texts)
            return

        def one(p: Path):
            kind = file_kind(p)
            ext = p.suffix.lower()

            if target == "COMPRESS":
                if kind == "image":
                    out = run.out(p, f"{p.stem}_compressed.{ImageWorker.compress_format(p).lower()}")
                    ImageWorker.compress(p, out, int(opts.get("quality", 70)), opts.get("max_edge") or None)
                    return out if run.track_savings(p, out) else None
                if kind == "video":
                    out = run.out(p, f"{p.stem}_compressed.mp4")
                    MediaWorker.compress_video(p, out, job, opts.get("preset", "balanced"))
                    return out if run.track_savings(p, out) else None
                if kind == "audio":
                    new_ext = ".mp3" if ext in LOSSLESS_AUDIO or ext not in AUDIO_CODECS else ext
                    out = run.out(p, f"{p.stem}_compressed{new_ext}")
                    MediaWorker.compress_audio(p, out, job, opts.get("bitrate", "128k"))
                    return out if run.track_savings(p, out) else None
                if kind == "pdf":
                    out = run.out(p, f"{p.stem}_compressed.pdf")
                    PDFWorker.compress(p, out, opts.get("preset", "ebook"), job)
                    return out if run.track_savings(p, out) else None
                raise ValueError("this file type can't be compressed")

            if target == "RESIZE":
                if kind != "image":
                    raise ValueError("only images can be resized")
                out_ext = ext if ext in WRITABLE_IMAGE_EXTS else ".jpg"
                mode = opts.get("resize_mode", "percent")
                value = int(opts.get("value", opts.get("scale", 50)))
                w, h = int(opts.get("width", 0)), int(opts.get("height", 0))
                rotate = int(opts.get("rotate", 0))
                nw, nh = ImageWorker.output_size(ImageWorker.size(p), mode=mode, value=value,
                                                 width=w, height=h, rotate_deg=rotate)
                out = run.out(p, f"{p.stem}_{nw}x{nh}{out_ext}")
                return ImageWorker.transform(p, out, rotate_deg=rotate, mode=mode, value=value,
                                             width=w, height=h)

            if target == "CLEAN EXIF":
                if kind != "image":
                    raise ValueError("only images carry EXIF data")
                out_ext = ext if ext in WRITABLE_IMAGE_EXTS else ".jpg"
                return ImageWorker.strip_exif(p, run.out(p, f"{p.stem}_clean{out_ext}"))

            if target == "TRIM":
                start = float(opts.get("start", 0.0))
                end = float(opts.get("end", start + 15.0))
                precise = bool(opts.get("precise", True))
                keep = ext in (".mp4", ".mov", ".mkv", ".webm", ".m4v") or kind == "audio"
                out_ext = ext if keep else ".mp4"
                if kind == "audio" and ext not in AUDIO_CODECS:
                    out_ext = ".mp3"
                return MediaWorker.trim(p, run.out(p, f"{p.stem}_trim{out_ext}"), start, end, job, precise)

            if target == "MUTE":
                return MediaWorker.mute(p, run.out(p, f"{p.stem}_muted{ext}"), job)
            if target == "EXTRACT AUDIO":
                return MediaWorker.extract_audio(p, run.out(p, f"{p.stem}.mp3"), job)
            if target == "NORMALIZE":
                out_ext = ext if ext in AUDIO_CODECS else ".mp3"
                return MediaWorker.normalize(p, run.out(p, f"{p.stem}_normalized{out_ext}"), job)

            if target == "SPLIT":
                if kind != "pdf":
                    raise ValueError("only PDFs can be split")
                if page_count(p) < 2:
                    run.note(f"{p.name} has only one page")
                    return None
                folder = run.out(p, f"{p.stem}_pages")
                pages = PDFWorker.split(p, folder, job)
                run.note(f"{len(pages)} pages")
                return folder
            if target == "ROTATE":
                return PDFWorker.rotate(p, run.out(p, f"{p.stem}_rotated.pdf"))
            if target == "EXTRACT IMAGES":
                folder = run.out(p, f"{p.stem}_images")
                images = PDFWorker.extract_images(p, folder, job)
                if not images:
                    raise ToolError("this PDF has no embedded images")
                run.note(f"{len(images)} images")
                return folder
            if target == "EXTRACT":
                if kind == "archive":
                    return ArchiveWorker.extract(p, run.out(p, ArchiveWorker.archive_stem(p)), job)
                if kind == "pdf":  # legacy: EXTRACT on a PDF meant "get the text"
                    out = run.out(p, f"{p.stem}.txt")
                    if PDFWorker.extract_text(p, out) is None:
                        raise ToolError("this PDF has no text layer")
                    return out
                if kind == "video":
                    return MediaWorker.extract_audio(p, run.out(p, f"{p.stem}.mp3"), job)
                raise ValueError("nothing to extract from this file")
            raise ValueError(f"{target} doesn't apply to {p.suffix or 'this file'}")

        run.each(paths, one, replaceable=target in ("COMPRESS", "RESIZE", "CLEAN EXIF", "ROTATE"))

    # =============================================================== ACTIONS
    @classmethod
    def _actions(cls, paths: list[Path], target: str, run: _Run) -> None:
        job, opts = run.job, run.opts
        names = [str(p) for p in paths]
        n = len(paths)
        plural = "s" if n > 1 else ""

        if target == "COPY PATH":
            run.result.clipboard = ActionWorker.path_text(names)
            run.result.message = f"Copied {n} path{plural}" if n > 1 else "Copied path"
        elif target == "SHA256":
            text = ActionWorker.sha256_text(names, job)
            run.result.clipboard = text
            run.result.message = (f"SHA-256 copied · {text[:16]}…" if n == 1
                                  else f"Copied {n} SHA-256 checksums")
        elif target == "TERMINAL":
            try:
                run.result.message = ActionWorker.open_terminal(names[0])
            except FileNotFoundError as e:
                run.result.errors.append(str(e))
        elif target in ("ZIP", "SHARE"):
            cls._archive(paths, "ZIP", run)
        elif target in ("COPY", "MOVE"):
            dest = opts.get("dest")
            if not dest:
                run.result.cancelled = True
                return
            move = target == "MOVE"
            try:
                done = ActionWorker.copy_or_move_files(names, dest, move=move, job=job)
            except (Cancelled, MissingDependency):
                raise
            except Exception as e:
                run.result.errors.append(friendly_error(e))
                return
            run.result.outputs.extend(done)
            verb = "Moved" if move else "Copied"
            run.result.message = f"{verb} {len(done)} item{'s' if len(done) != 1 else ''} to {Path(dest).name}"
        elif target == "FLOAT":
            run.result.message = f"Floating {n} item{plural}"
        else:
            run.result.errors.append(f"Unknown action {target}")

