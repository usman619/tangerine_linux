from __future__ import annotations

import importlib
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence, features

# Register HEIC/HEIF support when pillow-heif is installed.
try:
    importlib.import_module("pillow_heif").register_heif_opener()
except ModuleNotFoundError:
    pass

PIL_FORMATS = {
    "PNG": "PNG", "JPG": "JPEG", "JPEG": "JPEG", "WEBP": "WEBP", "AVIF": "AVIF",
    "TIFF": "TIFF", "PDF": "PDF", "BMP": "BMP", "GIF": "GIF", "ICO": "ICO",
}
NO_ALPHA = {"JPEG", "PDF", "BMP"}
ANIMATED_OK = {"WEBP", "GIF", "PNG"}


def _flatten(img: Image.Image, background=(255, 255, 255)) -> Image.Image:
    """Drop alpha onto white (a plain convert('RGB') turns transparency black)."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, background)
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return img.convert("RGB") if img.mode != "RGB" else img


def _prepare(img: Image.Image, fmt: str) -> Image.Image:
    if fmt in NO_ALPHA:
        return _flatten(img)
    if img.mode == "CMYK" or img.mode.startswith("I;16"):
        return img.convert("RGB")
    if img.mode == "P" and fmt in ("WEBP", "AVIF"):
        return img.convert("RGBA")
    return img


def _save_kwargs(img: Image.Image, fmt: str, quality: int) -> dict:
    kw: dict = {}
    icc = img.info.get("icc_profile")
    if icc and fmt in ("JPEG", "PNG", "WEBP", "TIFF", "AVIF"):
        kw["icc_profile"] = icc
    if fmt == "JPEG":
        kw.update(quality=quality, optimize=True, progressive=True)
    elif fmt == "WEBP":
        kw.update(quality=quality, method=5)
    elif fmt == "AVIF":
        kw.update(quality=quality)
    elif fmt == "PNG":
        kw.update(optimize=True)
    elif fmt == "TIFF":
        kw.update(compression="tiff_lzw")
    elif fmt == "PDF":
        kw.update(resolution=150.0)
    return kw


def _exif_without_orientation(img: Image.Image) -> bytes | None:
    try:
        exif = img.getexif()
    except Exception:
        return None
    if not exif:
        return None
    exif[0x0112] = 1  # pixels are already upright
    return exif.tobytes()


def is_animated(img: Image.Image) -> bool:
    return bool(getattr(img, "is_animated", False)) and getattr(img, "n_frames", 1) > 1


def _frames(img: Image.Image, fn=None) -> tuple[list[Image.Image], list[int]]:
    """Every frame as RGBA (optionally mapped through fn) plus its own duration in ms."""
    frames, durations = [], []
    for frame in ImageSequence.Iterator(img):
        frame.load()  # WEBP only fills in per-frame info once the frame is decoded
        durations.append(int(frame.info.get("duration") or img.info.get("duration") or 100))
        rgba = frame.convert("RGBA")
        frames.append(fn(rgba) if fn else rgba)
    return frames, durations


def _save_frames(frames: list[Image.Image], durations: list[int], dst, fmt: str, info: dict,
                 quality: int = 90, colors: int | None = None) -> None:
    """Write an animation, keeping per-frame timing and the loop count (absent = play once)."""
    kw: dict = {"save_all": True, "duration": durations}
    if "loop" in info:
        kw["loop"] = info["loop"]
    if fmt == "GIF":
        opaque = all(f.getchannel("A").getextrema()[0] == 255 for f in frames)
        if colors and opaque:
            method = Image.Quantize.LIBIMAGEQUANT if features.check_feature("libimagequant") \
                else Image.Quantize.MEDIANCUT
            frames = [f.convert("RGB").quantize(colors, method=method, dither=Image.Dither.FLOYDSTEINBERG)
                      for f in frames]
        kw.update(optimize=True, disposal=2)
    elif fmt == "WEBP":
        kw.update(quality=quality, method=4)
    elif fmt == "PNG":
        kw.update(optimize=True, disposal=1)
    frames = [_prepare(f, fmt) if f.mode == "RGBA" else f for f in frames]
    frames[0].save(dst, format=fmt, append_images=frames[1:], **kw)


class ImageWorker:
    @staticmethod
    def can_write(target: str) -> bool:
        fmt = PIL_FORMATS.get(target.upper())
        if fmt == "AVIF":
            return bool(features.check("avif"))
        return fmt is not None

    @staticmethod
    def size(src: Path) -> tuple[int, int]:
        with Image.open(src) as img:
            w, h = img.size
            orientation = img.getexif().get(0x0112, 1) if hasattr(img, "getexif") else 1
        return (h, w) if orientation in (5, 6, 7, 8) else (w, h)

    @staticmethod
    def save(img: Image.Image, dst: Path, target: str, quality: int = 90, exif: bytes | None = None) -> Path:
        fmt = PIL_FORMATS[target.upper()]
        out = _prepare(img, fmt)
        kw = _save_kwargs(img, fmt, quality)
        if exif and fmt in ("JPEG", "WEBP", "TIFF", "PNG"):
            kw["exif"] = exif
        out.save(dst, format=fmt, **kw)
        return dst

    @staticmethod
    def convert(src: Path, dst: Path, target_format: str, quality: int = 90) -> Path:
        target = target_format.upper()
        if not ImageWorker.can_write(target):
            raise ValueError(f"This Pillow build cannot write {target}")
        fmt = PIL_FORMATS[target]
        with Image.open(src) as img:
            if is_animated(img) and fmt in ANIMATED_OK:
                frames, durations = _frames(img)
                _save_frames(frames, durations, dst, fmt, img.info, quality)
                return dst
            exif = _exif_without_orientation(img)
            upright = ImageOps.exif_transpose(img) or img
            return ImageWorker.save(upright, dst, target, quality, exif)

    @staticmethod
    def compress_format(src: Path) -> str:
        """Output format for Compress: keep the format when it can be shrunk."""
        ext = src.suffix.lower()
        return {
            ".jpg": "JPG", ".jpeg": "JPG", ".png": "PNG", ".webp": "WEBP", ".avif": "AVIF", ".gif": "GIF",
        }.get(ext, "JPG")

    @staticmethod
    def compress(src: Path, dst, quality: int = 70, max_edge: int | None = None,
                 target: str | None = None):
        """dst may be a Path or a binary buffer (used for the live size estimate)."""
        if target is None:
            suffix = getattr(dst, "suffix", "").lower()
            target = "WEBP" if suffix == ".webp" else ImageWorker.compress_format(src)
        with Image.open(src) as img:
            if target == "GIF" or (is_animated(img) and target in ("WEBP", "PNG")):
                def shrink(frame: Image.Image) -> Image.Image:
                    if max_edge and max(frame.size) > max_edge:
                        frame.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                    return frame
                frames, durations = _frames(img, shrink)
                colors = 256 if quality >= 80 else 128 if quality >= 55 else 64
                _save_frames(frames, durations, dst, PIL_FORMATS[target], img.info, quality, colors)
                return dst
            exif = _exif_without_orientation(img)
            work = ImageOps.exif_transpose(img) or img
            if max_edge and max(work.size) > max_edge:
                work = work.copy()
                work.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            if target == "PNG":
                # Lossy palette quantisation is what makes PNGs small (like TinyPNG).
                colors = 256 if quality >= 80 else 128 if quality >= 55 else 64
                has_alpha = work.mode in ("RGBA", "LA", "P")
                base = work.convert("RGBA" if has_alpha else "RGB")
                method = (
                    Image.Quantize.LIBIMAGEQUANT if features.check_feature("libimagequant")
                    else Image.Quantize.FASTOCTREE if has_alpha
                    else Image.Quantize.MEDIANCUT
                )
                work = base.quantize(colors=colors, method=method, dither=Image.Dither.FLOYDSTEINBERG)
                work.save(dst, format="PNG", optimize=True)
                return dst
            return ImageWorker.save(work, dst, target, quality, exif)

    @staticmethod
    def output_size(
        size: tuple[int, int], *, mode: str = "percent", value: int = 50,
        width: int = 0, height: int = 0, rotate_deg: int = 0,
    ) -> tuple[int, int]:
        w, h = size
        if mode == "percent":
            nw, nh = w * value / 100.0, h * value / 100.0
        elif mode == "long_edge":
            ratio = value / max(w, h)
            nw, nh = w * ratio, h * ratio
        elif mode == "fit":
            ratio = min(width / w if width else 1e9, height / h if height else 1e9)
            if ratio == 1e9:
                ratio = 1.0
            nw, nh = w * ratio, h * ratio
        else:
            nw, nh = w, h
        nw, nh = max(1, round(nw)), max(1, round(nh))
        if rotate_deg in (90, 270):
            nw, nh = nh, nw
        return nw, nh

    @staticmethod
    def transform(
        src: Path, dst: Path, scale_pct: int = 100, rotate_deg: int = 0, *,
        mode: str = "percent", value: int | None = None, width: int = 0, height: int = 0,
        quality: int = 92,
    ) -> Path:
        if value is None:
            value = scale_pct
        with Image.open(src) as img:
            anim_fmt = PIL_FORMATS.get(dst.suffix.lstrip(".").upper().replace("JPEG", "JPG"))
            if is_animated(img) and anim_fmt in ANIMATED_OK:
                size = ImageWorker.output_size(img.size, mode=mode, value=value, width=width, height=height)

                def frame_fn(frame: Image.Image) -> Image.Image:
                    if size != frame.size:
                        frame = frame.resize(size, Image.Resampling.LANCZOS)
                    return frame.rotate(-rotate_deg, expand=True) if rotate_deg else frame
                frames, durations = _frames(img, frame_fn)
                _save_frames(frames, durations, dst, anim_fmt, img.info, quality)
                return dst
            exif = _exif_without_orientation(img)
            out = ImageOps.exif_transpose(img) or img
            new_size = ImageWorker.output_size(out.size, mode=mode, value=value, width=width, height=height)
            if new_size != out.size:
                out = out.resize(new_size, Image.Resampling.LANCZOS)
            if rotate_deg:
                out = out.rotate(-rotate_deg, expand=True)
            target = ImageWorker.compress_format(dst) if dst.suffix.lower() in (
                ".jpg", ".jpeg", ".png", ".webp", ".avif") else None
            if target:
                return ImageWorker.save(out, dst, target, quality, exif)
            out.save(dst)
        return dst

    @staticmethod
    def strip_exif(src: Path, dst: Path) -> Path:
        """Re-encode pixels only: drops EXIF (GPS, camera), XMP and comments, keeps orientation."""
        with Image.open(src) as img:
            fmt = img.format or "PNG"
            if is_animated(img) and fmt in ANIMATED_OK:
                frames, durations = _frames(img)  # frames carry pixels only, no metadata
                _save_frames(frames, durations, dst, fmt, img.info, 95)
                return dst
            upright = (ImageOps.exif_transpose(img) or img).copy()
            icc = img.info.get("icc_profile")
            upright.info = {}
            kw: dict = {"icc_profile": icc} if icc else {}
            if fmt == "JPEG":
                kw.update(quality=95, optimize=True)
            elif fmt == "WEBP":
                kw.update(quality=95)
            upright.save(dst, format=fmt, **kw)
        return dst
