import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _sandbox  # noqa: E402,F401  (offscreen + temp settings; must come before Qt)

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tangerine.config import CONFIG, full_suffix
from tangerine.core import deps
from tangerine.core.catalog import describe_selection, file_kind, selection_kind, slices_for


def keys(mode, files):
    return [s.key for s in slices_for(mode, files)]


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "folder").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_kinds(self):
        self.assertEqual(file_kind("a.PNG"), "image")
        self.assertEqual(file_kind("a.tar.gz"), "archive")
        self.assertEqual(file_kind("a.svg"), "vector")
        self.assertEqual(file_kind(str(self.d / "folder")), "folder")
        self.assertEqual(selection_kind(["a.png", "b.mp4"]), "mixed")
        self.assertEqual(full_suffix("x.TAR.GZ"), ".tar.gz")

    def test_image_convert_hides_own_format(self):
        self.assertNotIn("PNG", keys("CONVERT", ["photo.png"]))
        self.assertNotIn("JPG", keys("CONVERT", ["photo.jpeg"]))
        self.assertIn("WEBP", keys("CONVERT", ["photo.png"]))
        # a batch of mixed image formats can target any of them
        self.assertIn("PNG", keys("CONVERT", ["a.png", "b.jpg"]))

    def test_media_convert_hides_own_format(self):
        self.assertNotIn("MP4", keys("CONVERT", ["clip.mp4"]))
        self.assertIn("GIF", keys("CONVERT", ["clip.mp4"]))
        self.assertNotIn("MP3", keys("CONVERT", ["song.mp3"]))
        self.assertIn("FLAC", keys("CONVERT", ["song.mp3"]))

    def test_documents_and_data(self):
        self.assertEqual(keys("CONVERT", ["doc.pdf"]), ["PNG", "JPG", "TXT", "DOCX"])
        self.assertIn("PDF", keys("CONVERT", ["notes.md"]))
        self.assertNotIn("MD", keys("CONVERT", ["notes.md"]))
        self.assertEqual(keys("CONVERT", ["sub.srt"]), ["VTT", "TXT"])
        self.assertIn("JSON", keys("CONVERT", ["data.csv"]))
        self.assertNotIn("CSV", keys("CONVERT", ["data.csv"]))

    def test_folders_and_mixed(self):
        folder = str(self.d / "folder")
        self.assertEqual(keys("CONVERT", [folder]), ["ZIP", "TAR.GZ"])
        self.assertNotIn("SHA256", keys("ACTIONS", [folder]))
        self.assertEqual(keys("CONVERT", ["a.png", "b.pdf"])[0], "PDF")  # combine
        self.assertEqual(keys("CONVERT", ["a.mp3", "b.docx"]), ["ZIP", "TAR.GZ"])

    def test_tools(self):
        self.assertNotIn("MERGE", keys("TOOLS", ["a.png"]))
        self.assertEqual(keys("TOOLS", ["a.png", "b.png"])[0], "MERGE")
        self.assertIn("TRIM", keys("TOOLS", ["clip.mov"]))
        self.assertIn("SPLIT", keys("TOOLS", ["doc.pdf"]))
        self.assertEqual(keys("TOOLS", ["a.zip"]), ["EXTRACT"])
        self.assertEqual(keys("TOOLS", ["notes.docx"]), [])  # honest: nothing to offer

    def test_default_wheels(self):
        self.assertEqual(CONFIG.WHEELS["CONVERT"][:3], ("PNG", "JPG", "WEBP"))
        self.assertIn("FLOAT", CONFIG.WHEELS["ACTIONS"])
        self.assertEqual(CONFIG.get_contextual_slices("TOOLS", []), CONFIG.WHEELS["TOOLS"])

    def test_missing_dependency_marks_slice(self):
        deps.refresh()
        with mock.patch("tangerine.core.deps.shutil.which", return_value=None):
            deps.refresh()
            sl = slices_for("CONVERT", ["clip.mp4"])[0]
            self.assertFalse(sl.available)
            self.assertIn("FFmpeg", sl.missing_hint)
            self.assertIn("install", sl.missing_hint)
        deps.refresh()

    def test_describe_selection(self):
        self.assertEqual(describe_selection(["/x/a.png"]), "a.png")
        self.assertEqual(describe_selection(["a.png", "b.jpg", "c.webp"]), "3 images")
        self.assertEqual(describe_selection(["a.png", "b.mp4"]), "2 files")


if __name__ == "__main__":
    unittest.main()
