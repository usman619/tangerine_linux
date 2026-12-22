from __future__ import annotations

import io
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from tangerine.core import deps
from tangerine.core.jobs import Job, unique_path

GS_PRESETS = {"print": "/printer", "ebook": "/ebook", "screen": "/screen"}


def page_count(src: Path) -> int:
    try:
        return len(PdfReader(str(src)).pages)
    except Exception:
        return 0


def _image_pdf_bytes(path: Path) -> bytes:
    from tangerine.core.image_worker import _flatten

    with Image.open(path) as img:
        page = _flatten(ImageOps.exif_transpose(img) or img)
        buf = io.BytesIO()
        page.save(buf, format="PDF", resolution=150.0)
    return buf.getvalue()


class PDFWorker:
    @staticmethod
    def combine(paths: list[Path], out_path: Path, job: Job | None = None) -> Path:
        """Merge PDFs, images and SVGs (in the given order) into one PDF."""
        from tangerine.core.doc_worker import DocWorker

        job = job or Job()
        writer = PdfWriter()
        with tempfile.TemporaryDirectory(prefix="tangerine-") as tmp:
            for i, p in enumerate(paths):
                job.check()
                job.report(i / max(1, len(paths)), p.name)
                ext = p.suffix.lower()
                if ext == ".pdf":
                    writer.append(str(p))
                elif ext == ".svg":
                    page = Path(tmp) / f"{i}.pdf"
                    DocWorker.render_svg(p, page, "PDF")
                    writer.append(str(page))
                else:
                    writer.append(io.BytesIO(_image_pdf_bytes(p)))
            with open(out_path, "wb") as f:
                writer.write(f)
        return out_path

    # Backwards compatible names
    @staticmethod
    def merge_pdfs(paths: list[Path], out_path: Path) -> Path:
        return PDFWorker.combine(paths, out_path)

    @staticmethod
    def images_to_pdf(paths: list[Path], out_path: Path) -> Path:
        return PDFWorker.combine(paths, out_path)

    @staticmethod
    def split(src: Path, out_dir: Path, job: Job | None = None) -> list[Path]:
        job = job or Job()
        reader = PdfReader(str(src))
        total = len(reader.pages)
        width = max(2, len(str(total)))
        out_dir.mkdir(parents=True, exist_ok=True)
        created: list[Path] = []
        for idx, page in enumerate(reader.pages, start=1):
            job.check()
            job.report(idx / total, f"Page {idx} of {total}")
            writer = PdfWriter()
            writer.add_page(page)
            out_file = unique_path(out_dir / f"{src.stem}_page_{idx:0{width}d}.pdf")
            with open(out_file, "wb") as f:
                writer.write(f)
            created.append(out_file)
        return created

    @staticmethod
    def split_pdf(src: Path) -> list[str]:
        out_dir = unique_path(src.parent / f"{src.stem}_pages")
        return [p.name for p in PDFWorker.split(src, out_dir)]

    @staticmethod
    def extract_text(src: Path, out_txt: Path) -> Path | None:
        reader = PdfReader(str(src))
        chunks = [(page.extract_text() or "").strip() for page in reader.pages]
        if not any(chunks):
            return None
        out_txt.write_text("\n\n\f\n\n".join(chunks) + "\n", encoding="utf-8")
        return out_txt

    @staticmethod
    def extract_images(src: Path, out_dir: Path, job: Job | None = None) -> list[Path]:
        job = job or Job()
        reader = PdfReader(str(src))
        created: list[Path] = []
        for p_idx, page in enumerate(reader.pages, start=1):
            job.check()
            for i_idx, image in enumerate(page.images, start=1):
                if not created:
                    out_dir.mkdir(parents=True, exist_ok=True)
                ext = Path(image.name).suffix or ".png"
                out = unique_path(out_dir / f"page{p_idx:02d}_{i_idx:02d}{ext}")
                out.write_bytes(image.data)
                created.append(out)
        return created

    @staticmethod
    def extract_text_and_images(src: Path, out_txt: Path) -> list[str]:
        """Legacy API: text next to the PDF plus images in a sibling folder."""
        outputs = []
        txt = PDFWorker.extract_text(src, out_txt)
        if txt:
            outputs.append(txt.name)
        imgs = PDFWorker.extract_images(src, unique_path(src.parent / f"{src.stem}_images"))
        outputs += [p.name for p in imgs]
        return outputs

    @staticmethod
    def to_images(src: Path, out_dir: Path, fmt: str = "png", dpi: int = 200,
                  job: Job | None = None) -> list[Path]:
        """Render every page with pdftoppm into out_dir (created). Returns the images in page order."""
        job = job or Job()
        pdftoppm = deps.binary("poppler")
        out_dir.mkdir(parents=True, exist_ok=True)
        flag = "-jpeg" if fmt.lower() in ("jpg", "jpeg") else "-png"
        job.run([pdftoppm, flag, "-r", str(dpi), str(src), str(out_dir / src.stem)])
        ext = ".jpg" if flag == "-jpeg" else ".png"
        return sorted(out_dir.glob(f"{src.stem}-*{ext}"))

    @staticmethod
    def pdf_to_images(src: Path, out_prefix: Path) -> list[str]:
        out_dir = unique_path(out_prefix.parent / f"{src.stem}_pages")
        return [p.name for p in PDFWorker.to_images(src, out_dir)]

    @staticmethod
    def rotate(src: Path, dst: Path, degrees: int = 90) -> Path:
        reader = PdfReader(str(src))
        writer = PdfWriter()
        for page in reader.pages:
            page.rotate(degrees)
            writer.add_page(page)
        with open(dst, "wb") as f:
            writer.write(f)
        return dst

    @staticmethod
    def compress(src: Path, dst: Path, preset: str = "ebook", job: Job | None = None) -> Path:
        job = job or Job()
        gs = deps.binary("ghostscript")
        job.run([
            gs, "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6",
            f"-dPDFSETTINGS={GS_PRESETS.get(preset, '/ebook')}",
            "-dDetectDuplicateImages=true", "-dNOPAUSE", "-dQUIET", "-dBATCH", "-dSAFER",
            f"-sOutputFile={dst}", str(src),
        ])
        return dst

    @staticmethod
    def move_single(images: list[Path], folder: Path, dst: Path) -> list[Path]:
        """If a render produced one page, put it beside the source instead of in a folder."""
        if len(images) != 1:
            return images
        final = unique_path(dst)
        shutil.move(str(images[0]), final)
        shutil.rmtree(folder, ignore_errors=True)
        return [final]
