"""Exercise the actual panel against the worker, with a small in-memory renderer."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from pymol.Qt import QtWidgets
except ImportError:
    QtWidgets = None
else:
    from cndb_viewers.panel import Panel


class Renderer:
    label = "PyMOL"
    renderer = "Ray tracing"
    quality = 1
    extension = ".pse"
    last = None

    def draw(self, scene):
        self.last = scene

    def fit(self):
        pass

    def viewport(self):
        return 400, 800

    def keep(self):
        self.last = None

    clear = keep

    def camera(self):
        return dict(center=[0, 0, 0], right=[1, 0, 0], up=[0, 1, 0],
                    forward=[0, 0, -1], width=10)


@unittest.skipUnless(QtWidgets, "Requires PyMOL's Qt bindings")
class TestPanel(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        # Windows keeps the NDB file locked until panel.shutdown closes its reader.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.panel = Panel(Renderer())
        self.addCleanup(self.panel.shutdown)

    def wait(self, predicate):
        end = time.monotonic() + 5
        while not predicate():
            self.app.processEvents()
            time.sleep(.005)
            self.assertLess(time.monotonic(), end, self.panel.status.text())

    def open_trajectory(self):
        path = self.folder / "three.ndb"
        path.write_text("".join(
            f"MODEL {i}\nCHROM 1 A1 chr4 1 1.5 2 3 1 10\n"
            f"CHROM 2 B2 chr4 2 {i} 5 6 11 20\nENDMDL\n"
            for i in (42, 44, 46)))
        self.panel.open_source(str(path))
        self.wait(lambda: not self.panel.busy)
        self.assertIsNotNone(self.panel.reader, self.panel.status.text())
        return self.panel

    def test_failed_playback_draw_retains_displayed_frame(self):
        p = self.open_trajectory()
        original = p.frame
        p.fps.setValue(1)
        p.play()
        with patch.object(p.adapter, "draw", side_effect=[RuntimeError("Failed to draw"), None]):
            p._tick()
            self.wait(lambda: not p.busy)
        self.assertFalse(p.playing)
        self.assertFalse(p.timer.isActive())
        self.assertIn("Failed to draw", p.status.text())
        self.assertIs(p.frame, original)
        self.assertEqual((p.pos, p.slider.value(), p.number.value()), (0, 0, 0))
        self.assertEqual(p.identifier.text(), "ID  42")
        self.assertIn("Frame 0 / 2", p.detail.text())
        p.seek(1)
        self.wait(lambda: not p.busy)
        self.assertEqual(p.identifier.text(), "ID  44")

    def test_format_and_index_are_separate_from_frame_count(self):
        p = self.open_trajectory()
        for version, indexed, expected in (("2.1", True, "CNDB 2.1 (indexed)"),
                                           ("3.0", False, "CNDB 3.0 (no index)"),
                                           ("5.1", True, "CNDB 5.1 (indexed)"),
                                           ("legacy", True, "CNDB legacy (indexed)"),
                                           ("ndb", False, "NDB  ·  ")):
            p.info.update(format_version=version, indexed=indexed)
            p._stats({})
            self.assertTrue(p.status.text().startswith(expected), p.status.text())
            self.assertIn("3 frames", p.status.text())

    def test_queued_open_preserves_load_options_only_for_that_source(self):
        p = self.open_trajectory()
        with patch.object(p.adapter, "fit") as fit:
            p.seek(1)
            p.open_source(p.path, object_name="chr9", fit=False)
            self.wait(lambda: not p.busy)
            self.assertEqual(p.adapter.last.object_name, "chr9")
            fit.assert_not_called()
            p.open_source(p.path)
            self.wait(lambda: not p.busy)
            self.assertEqual(p.adapter.last.object_name, "")
            fit.assert_called_once()

    def test_failed_seek_keeps_newer_slider_target(self):
        p = self.open_trajectory()
        read = p.reader.frame

        def fail_middle(pos, *args):
            if pos == 1:
                raise ValueError("Invalid middle frame")
            return read(pos, *args)

        with patch.object(p.reader, "frame", side_effect=fail_middle):
            p.seek(1)
            p.slider.setValue(2)
            self.wait(lambda: not p.busy and not p.debounce.isActive())
        self.assertEqual((p.pos, p.slider.value(), p.number.value()), (2, 2, 2))
        self.assertEqual(p.identifier.text(), "ID  46")

    def test_open_filter_export_keep(self):
        p = self.panel
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "two sites.ndb"
            path.write_text("".join(
                f"CHROM  {i:8d} {kind:>2}      A{1:4d} {i:8d}{i:8.3f}{0:8.3f}{0:8.3f}"
                f"{(i-1)*50000+1:10d}{i*50000:10d}    0.000\n"
                for i, kind in enumerate(("A1", "B2"), 1)))
            p.open_source(str(path))
            self.wait(lambda: not p.busy)
            self.assertIsNotNone(p.reader, p.status.text())
            self.assertEqual(p.adapter.last.visible.tolist(), [True, True])
            p.show_sites.setCurrentText("B")
            self.assertEqual(p.adapter.last.visible.tolist(), [False, True])
            p.tabs.setCurrentIndex(3)
            self.assertEqual((p.px.value(), p.py.value()), (500, 1000))
            self.assertEqual(p.output.currentText(), "PyMOL PNG")
            p.output.setCurrentIndex(0)
            p.export_to(tmp)
            self.wait(lambda: not p.exporting)
            self.assertEqual(len(list(Path(tmp).glob("CNDB-*/*.dat"))), 1)
            self.assertEqual(p.pos, 0)
            p.keep()
            self.assertIsNone(p.reader)
