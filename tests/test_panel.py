"""Exercise the actual panel against the worker, with a small in-memory renderer."""
import os
from pathlib import Path
import tempfile
import time
import unittest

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

    def camera(self):
        return dict(center=[0, 0, 0], right=[1, 0, 0], up=[0, 1, 0],
                    forward=[0, 0, -1], width=10)


@unittest.skipUnless(QtWidgets, "Requires PyMOL's Qt bindings")
class TestPanel(unittest.TestCase):
    def wait(self, predicate):
        end = time.monotonic() + 5
        while not predicate():
            self.app.processEvents()
            time.sleep(.005)
            self.assertLess(time.monotonic(), end, self.panel.status.text())

    def test_open_filter_export_keep(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.panel = p = Panel(Renderer())
        self.addCleanup(p.shutdown)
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
