import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _sandbox  # noqa: E402,F401  (offscreen + temp settings; must come before Qt)

import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import Image
from PyQt6.QtWidgets import QApplication
from pypdf import PdfReader, PdfWriter

from tangerine.core.archive_worker import ArchiveWorker
from tangerine.core.doc_worker import DocWorker
from tangerine.core.image_worker import ImageWorker
from tangerine.core.jobs import Cancelled, Job, ToolError, unique_path
from tangerine.core.pdf_worker import PDFWorker

app = QApplication.instance() or QApplication([])
HAS_FFMPEG = shutil.which("ffmpeg") is not None


def make_pdf(path: Path, pages: int = 3) -> Path:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=100, height=100)
    with open(path, "wb") as f:
        w.write(f)
    return path


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class TestJobs(TempDirCase):
    def test_unique_path(self):
        p = self.d / "a.txt"
        self.assertEqual(unique_path(p), p)
        p.write_text("x")
        self.assertEqual(unique_path(p).name, "a_1.txt")
        t = self.d / "b.tar.gz"
        t.write_text("x")
        self.assertEqual(unique_path(t).name, "b_1.tar.gz")

    def test_run_reports_tool_errors(self):
        with self.assertRaises(ToolError):
            Job().run([sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"])

    def test_cancel_kills_running_process(self):
        job = Job()
        threading.Timer(0.3, job.cancel).start()
        t = time.time()
        with self.assertRaises(Cancelled):
            job.run([sys.executable, "-c", "import time; time.sleep(30)"])
        self.assertLess(time.time() - t, 5)


class TestImageWorker(TempDirCase):
    def test_transparent_png_to_jpg_is_white_not_black(self):
        src = self.d / "t.png"
        Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(src)
        out = ImageWorker.convert(src, self.d / "t.jpg", "JPG")
        with Image.open(out) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertGreater(sum(im.getpixel((10, 10))), 700)

    def test_compress_keeps_format(self):
        src = self.d / "noise.jpg"
        Image.effect_noise((400, 300), 80).convert("RGB").save(src, quality=98)
        out = ImageWorker.compress(src, self.d / "noise_c.jpg", quality=50)
        with Image.open(out) as im:
            self.assertEqual(im.format, "JPEG")  # old code wrote WEBP bytes into .jpg
        self.assertLess(out.stat().st_size, src.stat().st_size)

    def test_compress_png_with_max_edge(self):
        src = self.d / "big.png"
        Image.effect_noise((800, 400), 40).convert("RGB").save(src)
        out = ImageWorker.compress(src, self.d / "big_c.png", quality=60, max_edge=200)
        with Image.open(out) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(max(im.size), 200)

    def test_resize_modes(self):
        self.assertEqual(ImageWorker.output_size((4000, 3000), mode="percent", value=50), (2000, 1500))
        self.assertEqual(ImageWorker.output_size((4000, 3000), mode="long_edge", value=1000), (1000, 750))
        self.assertEqual(ImageWorker.output_size((4000, 3000), mode="fit", width=800, height=800), (800, 600))
        self.assertEqual(ImageWorker.output_size((4000, 3000), mode="percent", value=50, rotate_deg=90),
                         (1500, 2000))
        src = self.d / "r.png"
        Image.new("RGB", (100, 50), "red").save(src)
        out = ImageWorker.transform(src, self.d / "r2.png", mode="long_edge", value=40, rotate_deg=90)
        with Image.open(out) as im:
            self.assertEqual(im.size, (20, 40))

    def test_animated_images_keep_every_frame(self):
        from PIL import ImageSequence

        frames = [Image.new("RGB", (80, 40), (i * 30, 90, 200)) for i in range(5)]
        for ext in ("gif", "webp"):
            src = self.d / f"anim.{ext}"
            frames[0].save(src, save_all=True, append_images=frames[1:], duration=[90, 180] * 2 + [90], loop=0)
            outs = [
                ImageWorker.compress(src, self.d / f"c.{ext}", quality=50),
                ImageWorker.transform(src, self.d / f"r.{ext}", mode="percent", value=50),
                ImageWorker.strip_exif(src, self.d / f"x.{ext}"),
            ]
            for out in outs:
                with Image.open(out) as im:
                    self.assertEqual(im.n_frames, 5, out.name)
                    timings = [(f.load(), f.info.get("duration"))[1] for f in ImageSequence.Iterator(im)]
                    self.assertEqual(timings[:2], [90, 180], out.name)

    def test_strip_exif(self):
        src = self.d / "gps.jpg"
        img = Image.new("RGB", (30, 30), "blue")
        exif = Image.Exif()
        exif[0x010F] = "CameraMaker"
        img.save(src, exif=exif.tobytes())
        out = ImageWorker.strip_exif(src, self.d / "clean.jpg")
        with Image.open(out) as im:
            self.assertNotIn(0x010F, im.getexif())


class TestPDFWorker(TempDirCase):
    def test_combine_images_and_pdfs(self):
        img = self.d / "a.png"
        Image.new("RGB", (50, 50), "red").save(img)
        pdf = make_pdf(self.d / "b.pdf", 2)
        out = PDFWorker.combine([img, pdf], self.d / "out.pdf")
        self.assertEqual(len(PdfReader(str(out)).pages), 3)

    def test_split_never_overwrites(self):
        pdf = make_pdf(self.d / "doc.pdf", 3)
        first = PDFWorker.split(pdf, self.d / "doc_pages")
        second = PDFWorker.split(pdf, self.d / "doc_pages")
        self.assertEqual(len(first), 3)
        self.assertTrue(set(first).isdisjoint(second))

    @unittest.skipUnless(shutil.which("pdftoppm"), "poppler not installed")
    def test_to_images(self):
        pdf = make_pdf(self.d / "doc.pdf", 2)
        imgs = PDFWorker.to_images(pdf, self.d / "pages", "png", 72)
        self.assertEqual(len(imgs), 2)

    def test_rotate(self):
        pdf = make_pdf(self.d / "doc.pdf", 1)
        out = PDFWorker.rotate(pdf, self.d / "rot.pdf")
        self.assertEqual(PdfReader(str(out)).pages[0].rotation, 90)


class TestDocWorker(TempDirCase):
    def test_subtitles_round_trip(self):
        srt = self.d / "s.srt"
        srt.write_text("1\n00:00:01,000 --> 00:00:02,500\nHello\n\n2\n00:00:03,000 --> 00:00:04,000\nBye\n")
        vtt = DocWorker.convert_subtitle(srt, self.d / "s.vtt", "VTT")
        text = vtt.read_text()
        self.assertTrue(text.startswith("WEBVTT"))
        self.assertIn("00:00:01.000 --> 00:00:02.500", text)
        back = DocWorker.convert_subtitle(vtt, self.d / "s2.srt", "SRT")
        self.assertIn("1\n00:00:01,000 --> 00:00:02,500\nHello", back.read_text())

    def test_vtt_short_timestamps_and_tags(self):
        vtt = self.d / "a.vtt"
        vtt.write_text("WEBVTT\n\nNOTE hi\n\n01:02.000 --> 01:03.500 align:start\n<v Bob>Hey</v>\n")
        srt = DocWorker.convert_subtitle(vtt, self.d / "a.srt", "SRT").read_text()
        self.assertIn("00:01:02,000 --> 00:01:03,500", srt)
        self.assertIn("Hey", srt)
        self.assertNotIn("<v", srt)

    def test_csv_to_json_types_and_back(self):
        csv_p = self.d / "d.csv"
        csv_p.write_text("name,age,code\nAda,36,007\n")
        js = DocWorker.convert_data(csv_p, self.d / "d.json", "JSON")
        self.assertIn('"age": 36', js.read_text())
        self.assertIn('"code": "007"', js.read_text())  # leading zeros are preserved
        back = DocWorker.convert_data(js, self.d / "d2.csv", "CSV")
        self.assertEqual(back.read_text().splitlines()[0], "name,age,code")

    def test_markdown_to_pdf_without_external_tools(self):
        md = self.d / "n.md"
        md.write_text("# Title\n\nHello **world**\n")
        out = DocWorker.text_document(md, self.d / "n.pdf", "PDF")
        self.assertGreaterEqual(len(PdfReader(str(out)).pages), 1)

    def test_svg_render(self):
        svg = self.d / "i.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
                       '<rect width="24" height="24" fill="red"/></svg>')
        out = DocWorker.render_svg(svg, self.d / "i.png", "PNG")
        with Image.open(out) as im:
            self.assertEqual(im.size, (1024, 1024))  # small icons are upscaled

    def test_sha256(self):
        f = self.d / "x.txt"
        f.write_text("hello")
        self.assertTrue(DocWorker.compute_sha256(f).startswith("2cf24dba"))


class TestArchiveWorker(TempDirCase):
    def test_zip_extract_unwraps_single_folder(self):
        folder = self.d / "photos"
        folder.mkdir()
        (folder / "a.txt").write_text("a")
        z = ArchiveWorker.make_zip([folder], self.d / "photos.zip")
        out = ArchiveWorker.extract(z, unique_path(self.d / "photos"))
        self.assertEqual(out.name, "photos_1")
        self.assertTrue((out / "a.txt").exists())  # not photos_1/photos/a.txt

    def test_repack_zip_to_tar_gz(self):
        f = self.d / "x.txt"
        f.write_text("x")
        z = ArchiveWorker.make_zip([f], self.d / "x.zip")
        out = ArchiveWorker.repack(z, self.d / "x.tar.gz", "TAR.GZ")
        import tarfile
        with tarfile.open(out) as tf:
            self.assertEqual(tf.getnames(), ["x.txt"])


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg not installed")
class TestMediaWorker(TempDirCase):
    def setUp(self):
        super().setUp()
        self.wav = self.d / "tone.wav"
        Job().run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(self.wav)])

    def test_convert_and_trim(self):
        from tangerine.core.media_worker import MediaWorker, duration_of

        mp3 = MediaWorker.convert(self.wav, self.d / "tone.mp3")
        self.assertTrue(mp3.exists())
        clip = MediaWorker.trim(self.wav, self.d / "clip.wav", 0.5, 1.0)
        self.assertAlmostEqual(duration_of(clip), 0.5, delta=0.1)

    def test_progress_is_reported(self):
        from tangerine.core.media_worker import MediaWorker

        seen = []
        job = Job(on_progress=lambda f, d: seen.append(f))
        MediaWorker.convert(self.wav, self.d / "tone.flac", job)
        self.assertTrue(any(f is not None and f > 0 for f in seen))


if __name__ == "__main__":
    unittest.main()
