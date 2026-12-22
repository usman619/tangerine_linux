import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _sandbox  # noqa: E402,F401  (offscreen + temp settings; must come before Qt)

import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image
from PyQt6.QtWidgets import QApplication
from pypdf import PdfWriter

from tangerine.core.dispatcher import ConversionDispatcher as D
from tangerine.core.jobs import Job

app = QApplication.instance() or QApplication([])


class TestDispatcher(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def f(self, name: str) -> str:
        return str(self.d / name)

    def image(self, name="photo.png", size=(60, 60)):
        Image.new("RGB", size, "blue").save(self.d / name)
        return self.f(name)

    def pdf(self, name="doc.pdf", pages=3):
        w = PdfWriter()
        for _ in range(pages):
            w.add_blank_page(width=80, height=80)
        with open(self.d / name, "wb") as fh:
            w.write(fh)
        return self.f(name)

    # ------------------------------------------------------------ convert
    def test_convert_image(self):
        r = D.dispatch([self.image()], "CONVERT", "WEBP")
        self.assertTrue(r.ok)
        self.assertEqual([p.name for p in r.outputs], ["photo.webp"])

    def test_never_overwrites(self):
        src = self.image()
        (self.d / "photo.jpg").write_text("precious")
        r = D.dispatch([src], "CONVERT", "JPG")
        self.assertEqual(r.outputs[0].name, "photo_1.jpg")
        self.assertEqual((self.d / "photo.jpg").read_text(), "precious")

    def test_bad_file_reports_error_and_batch_continues(self):
        bad = self.d / "broken.png"
        bad.write_text("not an image")
        r = D.dispatch([str(bad), self.image()], "CONVERT", "JPG")
        self.assertEqual(len(r.outputs), 1)
        self.assertEqual(len(r.errors), 1)
        self.assertIn("broken.png", r.errors[0])
        self.assertFalse((self.d / "broken.jpg").exists())  # partial output cleaned up

    def test_same_format_is_a_note_not_an_error(self):
        r = D.dispatch([self.image("a.png")], "CONVERT", "PNG")
        self.assertEqual(r.outputs, [])
        self.assertEqual(r.errors, [])
        self.assertIn("already PNG", r.notes[0])

    def test_combine_images_into_pdf(self):
        r = D.dispatch([self.image("a.png"), self.image("b.png")], "CONVERT", "PDF")
        self.assertEqual([p.name for p in r.outputs], ["a_combined.pdf"])

    @unittest.skipUnless(shutil.which("pdftoppm"), "poppler not installed")
    def test_pdf_pages_go_in_a_folder(self):
        r = D.dispatch([self.pdf()], "CONVERT", "PNG")
        self.assertEqual(len(r.outputs), 1)
        self.assertTrue(r.outputs[0].is_dir())
        self.assertEqual(len(list(r.outputs[0].glob("*.png"))), 3)

    def test_folder_to_zip(self):
        (self.d / "proj").mkdir()
        (self.d / "proj" / "a.txt").write_text("a")
        r = D.dispatch([self.f("proj")], "CONVERT", "ZIP")
        self.assertEqual([p.name for p in r.outputs], ["proj.zip"])

    def test_output_folder_option(self):
        out_dir = self.d / "out"
        out_dir.mkdir()
        r = D.dispatch([self.image()], "CONVERT", "JPG", {"output_dir": str(out_dir)})
        self.assertEqual(r.outputs[0].parent, out_dir)

    def test_replace_originals_moves_to_trash(self):
        src = self.image()
        trashed = []

        def fake_trash(p: Path) -> bool:
            trashed.append(p.name)
            p.unlink()
            return True
        with mock.patch("tangerine.core.dispatcher.trash", side_effect=fake_trash):
            r = D.dispatch([src], "CONVERT", "JPG", {"replace_originals": True})
        self.assertEqual(trashed, ["photo.png"])
        self.assertEqual(r.outputs[0].name, "photo.jpg")

    # -------------------------------------------------------------- tools
    def test_compress_reports_savings(self):
        src = self.d / "noise.jpg"
        Image.effect_noise((300, 300), 80).convert("RGB").save(src, quality=98)
        r = D.dispatch([str(src)], "TOOLS", "COMPRESS", {"quality": 50})
        self.assertEqual(r.outputs[0].name, "noise_compressed.jpg")
        self.assertIn("−", r.message)

    def test_resize_names_output_with_size(self):
        r = D.dispatch([self.image(size=(100, 50))], "TOOLS", "RESIZE",
                       {"resize_mode": "percent", "value": 50, "rotate": 0})
        self.assertEqual(r.outputs[0].name, "photo_50x25.png")

    def test_split_and_merge(self):
        r = D.dispatch([self.pdf()], "TOOLS", "SPLIT")
        self.assertTrue(r.outputs[0].is_dir())
        pages = sorted(str(p) for p in r.outputs[0].iterdir())
        m = D.dispatch(pages, "TOOLS", "MERGE")
        self.assertTrue(m.outputs[0].name.endswith("_merged.pdf"))

    def test_merge_needs_two_files(self):
        r = D.dispatch([self.pdf()], "TOOLS", "MERGE")
        self.assertIn("two or more", r.errors[0])

    # ------------------------------------------------------------ actions
    def test_actions(self):
        f = self.d / "test.txt"
        f.write_text("Hello")
        cp = D.dispatch([str(f)], "ACTIONS", "COPY PATH")
        self.assertEqual(cp.clipboard, str(f))
        sha = D.dispatch([str(f)], "ACTIONS", "SHA256")
        self.assertTrue(sha.clipboard.startswith("185f8db3"))
        z = D.dispatch([str(f)], "ACTIONS", "ZIP")
        self.assertEqual(z.outputs[0].name, "test.zip")
        dest = self.d / "dest"
        dest.mkdir()
        mv = D.dispatch([str(f)], "ACTIONS", "MOVE", {"dest": str(dest)})
        self.assertTrue((dest / "test.txt").exists())
        self.assertFalse(f.exists())
        self.assertIn("Moved 1 item", mv.message)

    # ----------------------------------------------------------- cancel
    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_cancel_stops_ffmpeg_and_removes_partial_output(self):
        src = self.d / "long.wav"
        Job().run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=600", "-ar", "8000", str(src)])
        job = Job()
        threading.Timer(0.4, job.cancel).start()
        r = D.dispatch([str(src)], "CONVERT", "OPUS", job=job)
        self.assertTrue(r.cancelled)
        self.assertFalse((self.d / "long.opus").exists())


if __name__ == "__main__":
    unittest.main()
