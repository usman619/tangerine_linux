import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _sandbox  # noqa: E402,F401  (offscreen + temp settings; must come before Qt)

import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDropEvent
from PyQt6.QtWidgets import QApplication

from tangerine.core.catalog import MODES, Slice, find_slice, slices_for
from tangerine.core.jobs import JobResult
from tangerine.settings import Prefs, Settings
from tangerine.ui import icons
from tangerine.ui.dialogs import CompressDialog, ResizeRotateDialog, TrimMediaDialog, fmt_time, parse_time
from tangerine.ui.radial_overlay import CX, CY, R_IN, R_OUT, RadialDropOverlay, modifier_labels_from

app = QApplication.instance() or QApplication([])

SAMPLE_FILES = ["a.png", "b.svg", "c.mp4", "d.mp3", "e.pdf", "f.docx", "g.md", "h.xlsx", "i.pptx",
                "j.srt", "k.csv", "l.zip", "m.epub", "n.bin"]


def process(ms: int = 0) -> None:
    from PyQt6.QtTest import QTest
    QTest.qWait(ms) if ms else app.processEvents()


class TestIcons(unittest.TestCase):
    def test_every_slice_has_a_real_glyph(self):
        names = {s.icon_name for m in MODES for f in SAMPLE_FILES + [None] for s in
                 slices_for(m, [f] if f else [])}
        missing = sorted(n for n in names if n.upper() not in icons.GLYPHS)
        self.assertEqual(missing, [], "slices without an icon fall back to the tangerine")

    def test_icons_render(self):
        for name in list(icons.GLYPHS)[:12] + ["TANGERINE"]:
            img = icons.VectorIconEngine.pixmap(name, 32).toImage()
            self.assertTrue(any(img.pixelColor(x, y).alpha() for x in range(32) for y in range(32)), name)
        self.assertFalse(icons.app_icon().isNull())


class TestWheel(unittest.TestCase):
    def setUp(self):
        self.o = RadialDropOverlay()

    def tearDown(self):
        self.o.hide()
        self.o.deleteLater()

    def point_at(self, deg_from_top: float, radius: float | None = None) -> QPointF:
        r = radius or (R_IN + R_OUT) / 2
        a = math.radians(deg_from_top - 90)
        return QPointF(CX + r * math.cos(a), CY + r * math.sin(a))

    def test_first_slice_is_at_twelve_o_clock_and_goes_clockwise(self):
        self.o.summon("CONVERT", ["/x/photo.png"])
        n = len(self.o._slices)
        self.assertGreater(n, 2)
        self.assertEqual(self.o._get_sector_at(self.point_at(0)), 0)
        self.assertEqual(self.o._get_sector_at(self.point_at(360 / n)), 1)
        self.assertEqual(self.o._get_sector_at(self.point_at(-360 / n)), n - 1)
        self.assertEqual(self.o._get_sector_at(QPointF(CX, CY)), -1)  # hub
        self.assertEqual(self.o._get_sector_at(QPointF(CX, CY - R_OUT - 60)), -1)  # outside

    def test_slices_follow_mode_and_files(self):
        self.o.summon("CONVERT", ["/x/photo.png"])
        self.assertNotIn("PNG", self.o._active_targets)
        self.o.set_mode("TOOLS")
        self.assertIn("RESIZE", self.o._active_targets)
        self.o.set_mode("ACTIONS")
        self.assertIn("COPY PATH", self.o._active_targets)

    def test_tab_cycles_wheels_and_number_keys_activate(self):
        from PyQt6.QtTest import QTest

        f = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        self.addCleanup(Path(f.name).unlink)
        self.o.summon("CONVERT", [f.name])
        QTest.keyClick(self.o, Qt.Key.Key_Tab)
        self.assertEqual(self.o.current_mode, "TOOLS")
        QTest.keyClick(self.o, Qt.Key.Key_Backtab)
        self.assertEqual(self.o.current_mode, "CONVERT")
        got = []
        self.o.activated.connect(lambda files, mode, key: got.append((files, mode, key)))
        first = self.o._slices[0].key
        QTest.keyClick(self.o, Qt.Key.Key_1)
        process(20)
        self.assertEqual(got, [([f.name], "CONVERT", first)])
        self.assertFalse(self.o.isVisible())

    def test_drop_is_always_a_copy_and_is_deferred(self):
        self.o.summon("CONVERT", [])
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile("/x/photo.png")])
        got = []
        self.o.activated.connect(lambda files, mode, key: got.append(key))
        ev = QDropEvent(self.point_at(0), Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, mime,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
        self.o.dragEnterEvent(ev)  # recompute slices for the dragged file
        self.o.dropEvent(ev)
        # Shift proposes a move; accepting it would let the file manager delete the source.
        self.assertEqual(ev.dropAction(), Qt.DropAction.CopyAction)
        self.assertEqual(got, [], "activation must not run inside dropEvent")
        process(20)
        self.assertEqual(len(got), 1)

    def test_modifier_labels_follow_prefs(self):
        p = Prefs(convert_key="ctrl", tools_key="super", actions_key="shift")
        self.assertEqual(modifier_labels_from(p), {"CONVERT": "Ctrl", "TOOLS": "Super", "ACTIONS": "Shift"})


class TestDialogs(unittest.TestCase):
    def test_time_helpers(self):
        self.assertEqual(parse_time("1:02"), 62)
        self.assertEqual(parse_time("01:00:05.5"), 3605.5)
        self.assertIsNone(parse_time("abc"))
        self.assertEqual(fmt_time(62, False), "01:02")

    def test_compress_options_by_kind(self):
        d = CompressDialog(["/x/a.png"])
        o = d.options()
        self.assertIn("quality", o)
        self.assertIn("max_edge", o)
        d.close()
        v = CompressDialog(["/x/a.mp4"])
        self.assertEqual(v.options(), {"preset": "balanced"})
        v.close()

    def test_resize_options(self):
        d = ResizeRotateDialog()
        o = d.options()
        self.assertEqual(o["resize_mode"], "percent")
        self.assertEqual(o["value"], 50)
        self.assertEqual(o["rotate"], 0)
        d.close()

    def test_trim_options(self):
        d = TrimMediaDialog()
        d.set_preset(5, 10)
        o = d.options()
        self.assertEqual((o["start"], o["end"]), (5, 15))
        self.assertTrue(o["precise"])
        self.assertEqual(d.timestamps, ("00:00:05", "00:00:10"))
        d.close()


class TestToastAndShelf(unittest.TestCase):
    def test_toast_progress_then_finish(self):
        from tangerine.ui.toast import Toast

        t = Toast("Working…", "photo.png", "progress", cancellable=True).popup()
        cancelled = []
        t.cancel_requested.connect(lambda: cancelled.append(True))
        t.set_progress(0.5, "half")
        t.finish("success", "Done", "photo.jpg", actions=[("Open", lambda: None)], duration_ms=100)
        self.assertEqual(t.kind, "success")
        t.dismiss()
        process(50)

    def test_shelf_dedupes(self):
        from tangerine.ui.shelf import FloatingShelf

        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a.txt"), Path(d, "b.pdf")
            a.write_text("a")
            b.write_bytes(b"%PDF-1.4\n")
            shelf = FloatingShelf.float_files([str(a)])
            shelf.add_files([str(a), str(b)])
            self.assertEqual(shelf.list.count(), 2)
            shelf.clear()
            self.assertEqual(shelf.list.count(), 0)
            shelf.close()


class TestSettingsAndRunner(unittest.TestCase):
    def test_settings_round_trip_and_repair(self):
        s = Settings("tangerine-tests", "prefs")
        s.update(image_quality=77, convert_key="ctrl", actions_key="shift")
        again = Settings("tangerine-tests", "prefs")
        self.assertEqual(again.prefs.image_quality, 77)
        self.assertEqual(again.prefs.modifier_map(), {"ctrl": "CONVERT", "alt": "TOOLS", "shift": "ACTIONS"})
        again._qs.setValue("tools_key", "ctrl")  # duplicate mapping → defaults
        self.assertEqual(Settings("tangerine-tests", "prefs").prefs.convert_key, "shift")

    def test_job_options(self):
        p = Prefs(output_mode="folder", output_folder="/tmp/out", replace_originals=True)
        self.assertEqual(p.job_options()["output_dir"], "/tmp/out")
        self.assertIsNone(Prefs(output_mode="folder").job_options()["output_dir"])

    def test_preferences_dialog_saves(self):
        from tangerine.ui.preferences import AboutDialog, PreferencesDialog, WelcomeDialog

        s = Settings("tangerine-tests", "dialog")
        d = PreferencesDialog(s, gestures_available=False, gesture_error="Wayland")
        d.replace.setChecked(True)
        d.quality.setValue(64)
        with mock.patch("tangerine.ui.preferences.di.set_autostart"):
            d._save()
        self.assertTrue(s.prefs.replace_originals)
        self.assertEqual(s.prefs.image_quality, 64)
        WelcomeDialog(s).close()
        AboutDialog().close()

    def test_result_descriptions(self):
        from tangerine.ui.task_runner import TaskRunner

        runner = TaskRunner(Settings("tangerine-tests", "runner"))
        sl = find_slice("CONVERT", "JPG", ["/x/a.png"]) or Slice("JPG", "JPG", "Convert to JPG", "JPG")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "a.jpg")
            out.write_text("x")
            kind, title, sub, actions = runner.describe_result(JobResult(outputs=[out]), ["/x/a.png"],
                                                               "CONVERT", sl)
            self.assertEqual((kind, title, sub), ("success", "Converted to JPG", "a.jpg"))
            self.assertEqual([a[0] for a in actions], ["Show in Folder", "Open"])

        kind, title, sub, actions = runner.describe_result(
            JobResult(errors=["a.png: cannot identify image file"]), ["/x/a.png"], "CONVERT", sl)
        self.assertEqual(kind, "error")
        self.assertIn("cannot identify", sub)

        kind, *_ = runner.describe_result(JobResult(cancelled=True), ["/x/a.png"], "CONVERT", sl)
        self.assertEqual(kind, "warning")

        kind, title, _, actions = runner.describe_result(
            JobResult(errors=["Needs FFmpeg. Install with: sudo apt install ffmpeg"]), ["/x/a.mp4"], "CONVERT", sl)
        self.assertEqual([a[0] for a in actions], ["Copy Command"])


class TestCommandLineAndIPC(unittest.TestCase):
    def test_parse_and_payload(self):
        from tangerine.main import build_payload, parse_args

        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            p = build_payload(parse_args([f.name, "-m", "tools"]))
            self.assertEqual(p, {"cmd": "open", "files": [f.name], "mode": "TOOLS"})
        self.assertEqual(build_payload(parse_args(["--summon"])), {"cmd": "summon", "mode": "CONVERT"})
        self.assertEqual(build_payload(parse_args(["--summon", "actions"])), {"cmd": "summon", "mode": "ACTIONS"})
        self.assertEqual(build_payload(parse_args(["--quit"])), {"cmd": "quit"})
        self.assertIsNone(build_payload(parse_args([])))

    def test_second_instance_forwards_to_first(self):
        from tangerine.services import ipc

        with mock.patch.object(ipc, "server_name", return_value=f"tangerine-test-{id(self)}"):
            self.assertFalse(ipc.send_to_running({"cmd": "ping"}, timeout_ms=200))
            server = ipc.InstanceServer()
            self.assertTrue(server.listen())
            got = []
            server.message.connect(got.append)
            self.assertTrue(ipc.send_to_running({"cmd": "summon", "mode": "TOOLS"}))
            for _ in range(50):
                if got:
                    break
                process(10)
            self.assertEqual(got, [{"cmd": "summon", "mode": "TOOLS"}])
            server._server.close()


if __name__ == "__main__":
    unittest.main()
