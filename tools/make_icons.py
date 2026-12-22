"""Regenerate the app/tray icons from assests/icon-source.png (1024×1024).

    .venv/bin/python tools/make_icons.py

Writes src/tangerine/resources/{app-icon,tray-icon}.png and assests/tangerine.png.
"""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assests" / "icon-source.png"
RES = ROOT / "src" / "tangerine" / "resources"

# Geometry of the rounded square in the 1024px source.
SQUARE = (100, 100, 924, 924)
RADIUS = 198
SS = 4  # supersampling for a smooth mask edge


def rounded_mask(size: int) -> Image.Image:
    big = Image.new("L", (size * SS, size * SS), 0)
    box = tuple(v * SS for v in SQUARE)
    ImageDraw.Draw(big).rounded_rectangle(box, RADIUS * SS, fill=255)
    return big.resize((size, size), Image.Resampling.LANCZOS)


def app_icon(src: Image.Image) -> Image.Image:
    """Full icon: rounded square on transparency, with a small margin like other app icons."""
    img = src.convert("RGBA")
    img.putalpha(rounded_mask(src.width))
    return img.crop((72, 72, 952, 952)).resize((512, 512), Image.Resampling.LANCZOS)


def tray_icon(src: Image.Image) -> Image.Image:
    """Just the wheel: the dark square and the gaps between slices become transparent."""
    rgb = src.convert("RGB")
    r, g, b = rgb.split()
    brightest = ImageChops.lighter(ImageChops.lighter(r, g), b)
    lo, hi = 85, 125  # above the square's highlighted rim (~70), below the darkest slice
    alpha = brightest.point(lambda v: 0 if v <= lo else 255 if v >= hi else int((v - lo) * 255 / (hi - lo)))
    img = rgb.convert("RGBA")
    img.putalpha(alpha)
    bbox = img.crop(SQUARE).getbbox()
    x0, y0, x1, y1 = (bbox[0] + SQUARE[0], bbox[1] + SQUARE[1], bbox[2] + SQUARE[0], bbox[3] + SQUARE[1])
    side = max(x1 - x0, y1 - y0) + 16
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    wheel = img.crop((cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2))
    return wheel.resize((256, 256), Image.Resampling.LANCZOS)


def main() -> None:
    src = Image.open(SRC)
    RES.mkdir(parents=True, exist_ok=True)
    app = app_icon(src)
    app.save(RES / "app-icon.png", optimize=True)
    tray_icon(src).save(RES / "tray-icon.png", optimize=True)
    app.resize((256, 256), Image.Resampling.LANCZOS).save(ROOT / "assests" / "tangerine.png", optimize=True)
    print("icons written")


if __name__ == "__main__":
    main()
