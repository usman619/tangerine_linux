from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import shutil
import tempfile
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF, Qt, QUrl
from PyQt6.QtGui import QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
from PyQt6.QtSvg import QSvgRenderer

from tangerine.core import deps
from tangerine.core.jobs import Job, ToolError

LO_FILTERS = {
    "pdf": "pdf",
    "docx": "docx:MS Word 2007 XML",
    "odt": "odt",
    "txt": "txt:Text (encoded):UTF8",
    "html": "html:XHTML Writer File:UTF8",
    "xlsx": "xlsx:Calc MS Excel 2007 XML",
    "ods": "ods",
    "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1",
    "pptx": "pptx:Impress MS PowerPoint 2007 XML",
    "odp": "odp",
}

_TIME = r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
_CUE = re.compile(rf"^\s*{_TIME}\s*-->\s*{_TIME}")
_VTT_TAG = re.compile(r"</?(?!(?:i|b|u)>)[^>]*>")


def _ts(h: str | None, m: str, s: str, ms: str, sep: str) -> str:
    return f"{int(h or 0):02d}:{m}:{s}{sep}{ms}"


def _cue_blocks(text: str) -> list[list[str]]:
    blocks, current = [], []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.strip():
            current.append(line.rstrip())
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def _parse_cues(text: str) -> list[tuple[str, str, list[str]]]:
    """[(start, end, text_lines)] from SRT or WebVTT; times as (h,m,s,ms) tuples joined later."""
    cues = []
    for block in _cue_blocks(text.lstrip("\ufeff")):
        idx = next((i for i, ln in enumerate(block) if _CUE.match(ln)), None)
        if idx is None:
            continue  # WEBVTT header, NOTE, STYLE, REGION
        m = _CUE.match(block[idx])
        assert m is not None
        g = m.groups()
        cues.append((g[:4], g[4:], block[idx + 1:]))
    return cues


def _load_rows(src: Path) -> list[dict]:
    ext = src.suffix.lower()
    if ext == ".json":
        data = json.loads(src.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            # {"a": [..], "b": [..]} column-oriented, or a single record
            if data and all(isinstance(v, list) for v in data.values()):
                n = max(len(v) for v in data.values())
                return [{k: (v[i] if i < len(v) else None) for k, v in data.items()} for i in range(n)]
            return [data]
        if isinstance(data, list):
            return [r if isinstance(r, dict) else {"value": r} for r in data]
        return [{"value": data}]
    text = src.read_text(encoding="utf-8-sig", errors="replace")
    if ext == ".tsv":
        delimiter = "\t"
    else:
        try:
            delimiter = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    return list(csv.DictReader(io.StringIO(text), delimiter=delimiter))


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _typed(v):
    """'42' → 42, '3.5' → 3.5 when it round-trips exactly; everything else stays a string."""
    if not isinstance(v, str) or not v:
        return v
    try:
        i = int(v)
        if str(i) == v:
            return i
    except ValueError:
        pass
    try:
        f = float(v)
        if repr(f) == v:
            return f
    except ValueError:
        pass
    return v


def _lo_profile() -> str:
    path = Path.home() / ".cache" / "tangerine-linux" / "lo-profile"
    path.mkdir(parents=True, exist_ok=True)
    return path.as_uri()


class DocWorker:
    # ---------------------------------------------------------- subtitles
    @staticmethod
    def convert_subtitle(src: Path, dst: Path, target_fmt: str) -> Path:
        cues = _parse_cues(src.read_text(encoding="utf-8", errors="replace"))
        if not cues:
            raise ValueError("no subtitle cues found")
        t = target_fmt.upper()
        if t == "VTT":
            parts = ["WEBVTT", ""]
            for start, end, lines in cues:
                parts += [f"{_ts(*start, '.')} --> {_ts(*end, '.')}", *lines, ""]
        elif t == "SRT":
            parts = []
            for n, (start, end, lines) in enumerate(cues, start=1):
                clean = [_VTT_TAG.sub("", ln) for ln in lines]
                parts += [str(n), f"{_ts(*start, ',')} --> {_ts(*end, ',')}", *clean, ""]
        else:
            parts, last = [], None
            for _, _, lines in cues:
                for ln in lines:
                    plain = re.sub(r"<[^>]+>", "", ln).strip()
                    if plain and plain != last:  # auto-captions repeat lines
                        parts.append(plain)
                        last = plain
        dst.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")
        return dst

    # --------------------------------------------------------------- data
    @staticmethod
    def convert_data(src: Path, dst: Path, target_fmt: str, job: Job | None = None) -> Path:
        rows = _load_rows(src)
        t = target_fmt.upper()
        if t == "JSON":
            typed = [{k: _typed(v) for k, v in r.items()} for r in rows] if src.suffix.lower() != ".json" else rows
            dst.write_text(json.dumps(typed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return dst
        fields: list[str] = list(dict.fromkeys(k for r in rows for k in r.keys()))
        if t in ("CSV", "TSV"):
            with open(dst, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields, delimiter="\t" if t == "TSV" else ",",
                                   extrasaction="ignore")
                w.writeheader()
                w.writerows({k: _cell(r.get(k)) for k in fields} for r in rows)
            return dst
        if t == "XLSX":
            with tempfile.TemporaryDirectory(prefix="tangerine-") as tmp:
                tmp_csv = Path(tmp) / f"{src.stem}.csv"
                DocWorker.convert_data(src, tmp_csv, "CSV")
                return DocWorker.libreoffice(tmp_csv, dst, "xlsx", job)
        raise ValueError(f"cannot convert data to {t}")

    # ---------------------------------------------------------------- svg
    @staticmethod
    def render_svg(src: Path, dst: Path, target_fmt: str) -> Path:
        renderer = QSvgRenderer(str(src))
        if not renderer.isValid():
            raise ValueError("not a valid SVG")
        size = renderer.defaultSize()
        w, h = max(1, size.width()), max(1, size.height())
        t = target_fmt.upper()
        if t == "PDF":
            writer = QPdfWriter(str(dst))
            writer.setPageSize(QPageSize(QSizeF(w, h), QPageSize.Unit.Point))
            writer.setPageMargins(QMarginsF(0, 0, 0, 0))
            writer.setTitle(src.stem)
            painter = QPainter(writer)
            renderer.render(painter, QRectF(0, 0, writer.width(), writer.height()))
            painter.end()
            return dst
        scale = max(1.0, 1024 / max(w, h))  # icons are tiny; render them at a useful size
        image = QImage(round(w * scale), round(h * scale), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
        if t == "PNG":
            if not image.save(str(dst), "PNG"):
                raise OSError("could not write PNG")
            return dst
        from PIL import Image
        from tangerine.core.image_worker import ImageWorker

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buf, "PNG")
        with Image.open(io.BytesIO(bytes(buf.data()))) as pil:
            return ImageWorker.save(pil, dst, t)

    # ------------------------------------------------------ text documents
    @staticmethod
    def _qt_document(src: Path) -> QTextDocument:
        ext = src.suffix.lower()
        text = src.read_text(encoding="utf-8", errors="replace")
        doc = QTextDocument()
        doc.setBaseUrl(QUrl.fromLocalFile(str(src.parent) + "/"))
        if ext in (".md", ".markdown"):
            doc.setDefaultFont(QFont("Noto Sans", 11))
            doc.setMarkdown(text)
        elif ext in (".html", ".htm"):
            doc.setDefaultFont(QFont("Noto Sans", 11))
            doc.setHtml(text)
        else:
            font = QFont("Noto Sans Mono", 10)
            font.setStyleHint(QFont.StyleHint.Monospace)
            doc.setDefaultFont(font)
            doc.setPlainText(text)
        return doc

    @staticmethod
    def text_document(src: Path, dst: Path, target_fmt: str) -> Path:
        """md / txt / html → PDF, TXT, HTML or MD using only Qt."""
        t = target_fmt.upper()
        doc = DocWorker._qt_document(src)
        if t == "PDF":
            writer = QPdfWriter(str(dst))
            writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            writer.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Unit.Millimeter)
            writer.setTitle(src.stem)
            doc.print(writer)
        elif t == "TXT":
            dst.write_text(doc.toPlainText() + "\n", encoding="utf-8")
        elif t == "MD":
            if src.suffix.lower() == ".txt":
                shutil.copyfile(src, dst)
            else:
                dst.write_text(doc.toMarkdown(), encoding="utf-8")
        elif t == "HTML":
            if src.suffix.lower() == ".txt":
                body = f"<pre>{html.escape(src.read_text(encoding='utf-8', errors='replace'))}</pre>"
                dst.write_text(
                    f"<!doctype html><meta charset='utf-8'><title>{html.escape(src.stem)}</title>{body}\n",
                    encoding="utf-8")
            else:
                dst.write_text(doc.toHtml(), encoding="utf-8")
        else:
            raise ValueError(f"cannot render {src.suffix} to {t} without Pandoc")
        return dst

    @staticmethod
    def libreoffice(src: Path, dst: Path, target_ext: str, job: Job | None = None) -> Path:
        job = job or Job()
        soffice = deps.binary("libreoffice")
        convert_to = LO_FILTERS.get(target_ext, target_ext)
        with tempfile.TemporaryDirectory(prefix="tangerine-lo-") as out_dir:
            cmd = [soffice, f"-env:UserInstallation={_lo_profile()}", "--headless", "--norestore",
                   "--nologo", "--nolockcheck"]
            if src.suffix.lower() == ".pdf":
                cmd.append("--infilter=writer_pdf_import")
            cmd += ["--convert-to", convert_to, "--outdir", out_dir, str(src)]
            job.run(cmd, timeout=600)
            produced = sorted(Path(out_dir).iterdir())
            if not produced:
                raise ToolError("LibreOffice could not open this file")
            shutil.move(str(produced[0]), dst)
        return dst

    @staticmethod
    def pandoc(src: Path, dst: Path, job: Job | None = None) -> Path:
        job = job or Job()
        exe = deps.binary("pandoc")
        cmd = [exe, str(src), "-o", str(dst), "--standalone", "--metadata", f"title={src.stem}"]
        if src.suffix.lower() in (".txt",):
            cmd[2:2] = ["--from", "markdown"]
        job.run(cmd, cwd=src.parent, timeout=300)
        return dst

    @staticmethod
    def convert_document(src: Path, dst: Path, target_fmt: str, job: Job | None = None) -> Path:
        """Pick the best available route for any document conversion."""
        from tangerine.core.catalog import document_needs, normalized_ext

        job = job or Job()
        t = target_fmt.upper()
        needs = document_needs(normalized_ext(src), t)
        missing = deps.missing(needs)
        if missing:
            from tangerine.core.jobs import MissingDependency

            raise MissingDependency(missing[0].key)
        if not needs:
            return DocWorker.text_document(src, dst, t)
        if src.suffix.lower() == ".epub" and t == "PDF":
            with tempfile.TemporaryDirectory(prefix="tangerine-") as tmp:
                tmp_html = Path(tmp) / f"{src.stem}.html"
                DocWorker.pandoc(src, tmp_html, job)
                return DocWorker.text_document(tmp_html, dst, "PDF")
        if needs == ("libreoffice", "pandoc"):  # legacy .doc → docx → pandoc
            with tempfile.TemporaryDirectory(prefix="tangerine-") as tmp:
                mid = DocWorker.libreoffice(src, Path(tmp) / f"{src.stem}.docx", "docx", job)
                return DocWorker.pandoc(mid, dst, job)
        if needs == ("pandoc",):
            return DocWorker.pandoc(src, dst, job)
        return DocWorker.libreoffice(src, dst, t.lower(), job)

    # ------------------------------------------------------------- hashes
    @staticmethod
    def compute_sha256(src: Path) -> str:
        h = hashlib.sha256()
        with open(src, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
