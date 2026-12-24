"""Shared trajectory panel. All host graphics and Qt work runs on the GUI thread."""
from datetime import datetime
from pathlib import Path
import queue
import re
import threading
import traceback
import numpy as np

try:
    from Qt import QtCore as C, QtGui as G, QtWidgets as W   # ChimeraX
except ImportError:
    from pymol.Qt import QtCore as C, QtGui as G, QtWidgets as W

from . import catalog, export, geometry as geo
from .playback import next_frame
from .reader import Reader


def button(text, function):
    b = W.QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(lambda checked=False: function())
    return b


def combo(items=(), stretch=False):
    b = W.QComboBox()
    b.addItems(list(items))
    if stretch:
        b.setMinimumContentsLength(10)
        b.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        b.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed)
    b.currentTextChanged.connect(b.setToolTip)
    return b


def spin(value=0, minimum=0, maximum=0):
    s = W.QSpinBox()
    s.setRange(minimum, maximum)
    s.setValue(value)
    s.setKeyboardTracking(False)
    return s


def label(text="", strong=False):
    w = W.QLabel(text)
    w.setTextFormat(C.Qt.TextFormat.PlainText)
    if strong:
        f = w.font()
        f.setBold(True)
        w.setFont(f)
    return w


def line(hint):
    w = W.QLineEdit()
    w.setPlaceholderText(hint)
    w.setClearButtonEnabled(True)
    w.setMinimumWidth(45)
    return w


def row(layout, *widgets):
    r = W.QHBoxLayout()
    r.setSpacing(5)
    for w in widgets:
        if w is None:
            r.addStretch(1)
        elif isinstance(w, str):
            r.addWidget(label(w))
        elif isinstance(w, tuple):
            r.addWidget(*w)
        else:
            r.addWidget(w)
    layout.addLayout(r)


def select(w, values, default=""):
    prior = w.blockSignals(True)
    w.clear()
    w.addItems(list(values))
    if default:
        w.setCurrentText(default)
    w.setToolTip(w.currentText())
    w.blockSignals(prior)


def set_number(box, number):
    old = box.blockSignals(True)
    box.setValue(number)
    box.blockSignals(old)


def natural(text):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", text)]


class Strip(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(30)
        self.setMouseTracking(True)
        self.track = None

    def set_data(self, track=None, colors=None, intervals=None):
        self.track, self.colors, self.intervals = track, colors, intervals
        self.update()

    def paintEvent(self, event):
        if self.track is None:
            return
        width = max(1, self.width())
        v = self.track["signals"]
        edges = np.arange(width + 1) * len(v) // width
        self.indices = [int(a + np.argmax(v[a:max(a+1, b)])) for a, b in zip(edges, edges[1:])]
        painter = G.QPainter(self)
        for i, index in enumerate(self.indices):
            painter.fillRect(i, 0, 1, self.height(), G.QColor.fromRgbF(*map(float, self.colors[index])))
        painter.end()

    def mouseMoveEvent(self, event):
        if self.track is not None and getattr(self, "indices", []):
            i = self.indices[min(len(self.indices)-1, max(0, int(event.pos().x())))]
            a, b = self.intervals[i]
            self.setToolTip(f"Site {i+1}   {a:,}–{b:,}\nRank {self.track['levels'][i]}   "
                            f"Signal {self.track['signals'][i]:.6g}")


class Panel(W.QWidget):
    def __init__(self, adapter, parent=None):
        super().__init__(parent)
        self.setWindowTitle("CNDB Trajectory")
        self.adapter = adapter
        self.catalog = catalog.Catalog()
        self.reader = self.pending = self.frame = self.info = None
        self.group = self.path = self.candidate = ""
        self.object_name, self.fit_on_open = "", True
        self.groups, self.track_rows, self.track = {}, [], None
        self.palette, self.ends = dict(geo.PALETTE), ["#ffffff", "#00843d"]
        self.pos = 0
        self.playing = self.busy = self.closed = self.seek_pending = False
        self.exporting = None
        self.poll = C.QTimer(self)
        self.poll.timeout.connect(self._finish)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.debounce = C.QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self._read_controls)
        self.layout_main = b = W.QVBoxLayout(self)
        b.setContentsMargins(10, 8, 10, 8)
        b.setSpacing(6)
        self.heading = label("CNDB Trajectory", True)
        self.heading.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed)
        self.fit_btn = button("Fit", lambda: self.adapter.fit())
        self.keep_btn = button("Keep frame", self.keep)
        row(b, (self.heading, 1), self.fit_btn, self.keep_btn)
        self.detail = label("Open a local trajectory or browse the catalogs.")
        b.addWidget(self.detail)
        self.tabs = W.QTabWidget()
        b.addWidget(self.tabs)
        self._source_tab()
        self._style_tab()
        self._tracks_tab()
        self._export_tab()
        self._first_export = True
        self.tabs.currentChanged.connect(self._tab_changed)
        self.transport = W.QGroupBox("Trajectory")
        t = W.QVBoxLayout(self.transport)
        t.setSpacing(5)
        self.slider = W.QSlider(C.Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.number = spin()
        self.identifier = label("ID  —")
        self.identifier.setMinimumWidth(64)
        row(t, (self.slider, 1), self.number, self.identifier)
        self.slider.valueChanged.connect(self._slider_changed)
        self.number.valueChanged.connect(self.slider.setValue)
        self.play_btn = button("Play", self.play)
        self.reverse = W.QCheckBox("Reverse")
        self.mode = combo(["Once", "Loop", "Ping-pong"])
        row(t, button("Prev", lambda: self.step(-1)), self.play_btn,
            button("Next", lambda: self.step(1)), None, self.reverse, self.mode)
        self.fps, self.first, self.last = spin(12, 1, 120), spin(), spin()
        self.fps.valueChanged.connect(lambda v: self.timer.setInterval(round(1000/v)))
        row(t, "From", (self.first, 1), "To", (self.last, 1), None, "FPS", self.fps)
        self.align = combo(["Center of mass", "Original", "RMSD"])
        self.reference, self.smooth = spin(), spin(0, 0, 100)
        self.smooth.setToolTip("Number of neighboring frames per side. Use for time-ordered data only.")
        row(t, self.align, None, "Ref", self.reference, "Smooth ±", self.smooth)
        for s in (self.reference, self.smooth):
            s.valueChanged.connect(self._read_controls)
        self.align.currentIndexChanged.connect(self._read_controls)
        b.addWidget(self.transport)
        self.status = label("Ready")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(32)
        self.status.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        b.addWidget(self.status)
        b.addStretch()
        self._enable()
        self.resize(470, self.sizeHint().height())

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(max(470, self.minimumSizeHint().width()))
        return size

    def _tab(self, title):
        w = W.QWidget()
        self.tabs.addTab(w, title)
        layout = W.QVBoxLayout(w)
        layout.setContentsMargins(9, 9, 9, 8)
        layout.setSpacing(5)
        return layout

    def _source_tab(self):
        b = self._tab("Source")
        self.source = line("Local CNDB / NDB or a public CNDB link")
        self.source.returnPressed.connect(self._inspect)
        row(b, (self.source, 1), button("Browse…", self.browse), button("Inspect", self._inspect))
        self.library = combo(["ENCODE", "NDB"])
        self.search = line("Sample, assembly, study or accession")
        self.results = combo(stretch=True)
        self.refresh = button("Refresh", self._refresh)
        self.count = label()
        row(b, self.library, (self.search, 1), self.count, self.refresh)
        row(b, (self.results, 1), button("Fetch", self._fetch))
        self.library.currentIndexChanged.connect(self._filter)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._fetch)
        self._filter()
        b.addSpacing(5)
        self.replica, self.chromosome = combo(stretch=True), combo(stretch=True)
        self.replica.currentTextChanged.connect(self._groups)
        self.open_btn = button("Open", self._open_selection)
        row(b, "Replica", (self.replica, 1), "Group", (self.chromosome, 1), self.open_btn)
        self.description = label("Fetch inspects a public file. Choose a chromosome for multi-group files.")
        self.description.setWordWrap(True)
        b.addWidget(self.description)
        b.addStretch()

    def _style_tab(self):
        b = self._tab("Style")
        self.style = combo(["Smooth", "Tube", "Beads"])
        self.width_spin = W.QDoubleSpinBox()
        self.width_spin.setRange(.25, 3.)
        self.width_spin.setSingleStep(.1)
        self.width_spin.setValue(1.)
        self.alpha = spin(100, 5, 100)
        self.alpha.setSuffix("%")
        row(b, (self.style, 1), "Width", self.width_spin, "Opacity", self.alpha)
        self.color = combo(["Index", "A/B", "Subtypes"])
        self.show_sites = combo(["All", "A", "B", "A1", "A2", "B1", "B2", "B3", "B4", "Other"])
        row(b, "Color by", (self.color, 1), "Show", (self.show_sites, 1))
        self.gradient = combo(geo.GRADIENTS)
        row(b, "Index gradient", (self.gradient, 1))
        self.swatches = {}
        for name, color in self.palette.items():
            self.swatches[name] = button(name, lambda key=name: self.swatch(key))
            self._paint(self.swatches[name], color)
        row(b, *self.swatches.values())
        self.native = W.QCheckBox("Edit atoms in " + self.adapter.label)
        self.native.toggled.connect(self._native)
        row(b, self.native, None, button("Reset style", self._reset_style))
        for w in (self.color, self.show_sites, self.style, self.gradient):
            w.currentIndexChanged.connect(self.redraw)
        for w in (self.alpha, self.width_spin):
            w.valueChanged.connect(self.redraw)
        b.addStretch()

    def _tracks_tab(self):
        b = self._tab("Tracks")
        self.context = label()
        self.context.setWordWrap(True)
        b.addWidget(self.context)
        self.assay = combo(catalog.ASSAYS.values())
        self.target = line("Target, file, input or related")
        self.track_choices = combo(stretch=True)
        self.load_track = button("Load track", self._remote_track)
        row(b, self.assay, (self.target, 1), self.load_track)
        self.target.textChanged.connect(self._track_filter)
        self.assay.currentIndexChanged.connect(self._track_filter)
        b.addWidget(self.track_choices)
        self.chr_field = line("chr21")
        self.fmt = combo(["Auto", "BED", "Peaks", "bedGraph"])
        row(b, "Chr", (self.chr_field, 1), self.fmt, button("Local track…", self._local_track))
        self.strip = Strip()
        b.addWidget(self.strip)
        self.scale_mode = combo(["Rank", "Signal"])
        self.low, self.high = line("Min"), line("Max")
        self.low.setText("0")
        self.high.setText("9")
        self.end_btns = [button("Low", lambda: self.swatch(0)), button("High", lambda: self.swatch(1))]
        for w, color in zip(self.end_btns, self.ends):
            self._paint(w, color)
        row(b, self.scale_mode, self.end_btns[0], self.low, self.end_btns[1], self.high,
            button("Apply", self._apply))
        self.scale_mode.currentIndexChanged.connect(self._auto_scale)
        for x in (self.low, self.high):
            x.returnPressed.connect(self._apply)
        self.track_label = label("No track")
        self.track_label.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed)
        row(b, (self.track_label, 1), button("Auto", self._auto_scale), button("Clear", self._clear_track))
        b.addStretch()

    def _tab_changed(self, index):
        if index == 3 and self._first_export and self.reader:
            self._view_ratio()
            self._first_export = False

    def _view_ratio(self):
        width, height = self.adapter.viewport()
        if min(width, height) > 0:
            scale = max(self.px.value(), self.py.value()) / max(width, height)
            self.px.setValue(round(width * scale))
            self.py.setValue(round(height * scale))

    def _export_tab(self):
        b = self._tab("Export")
        self.px, self.py = spin(1000, 64, 8192), spin(1000, 64, 8192)
        self.ratio_btn = button("View ratio", self._view_ratio)
        self.ratio_btn.setToolTip("Match the graphics window, keeping the longer pixel dimension.")
        row(b, self.px, "×", self.py, "px", self.ratio_btn, None, button("Save PNG…", self.snapshot))
        session = button("Save " + self.adapter.extension + "…", self.session_file)
        session.setToolTip("Save this view as a native session. Reopen CNDB for trajectory controls.")
        if self.adapter.extension == ".cxs":
            quality = spin(self.adapter.quality, 1, 4)
            quality.valueChanged.connect(lambda n: setattr(self.adapter, "quality", n))
            row(b, self.adapter.renderer, quality, None, session)
        else:
            ray = W.QCheckBox(self.adapter.renderer)
            ray.setChecked(bool(self.adapter.quality))
            ray.toggled.connect(lambda on: setattr(self.adapter, "quality", int(on)))
            row(b, ray, None, session)
        b.addWidget(label("Movie", True))
        self.start, self.stop, self.stride = spin(), spin(), spin(1, 1, 100000)
        row(b, "First", self.start, "Last", self.stop, "Step", self.stride)
        self.output = combo(["Tachyon .dat only", f"{self.adapter.label} PNG", "PNG + Tachyon .dat"])
        self.output.setCurrentIndex(1)
        self.mp4 = W.QCheckBox("Also MP4")
        self.movie_fps = spin(24, 1, 120)
        self.output.currentIndexChanged.connect(lambda i: self._enable())
        self.mp4.setEnabled(True)
        row(b, (self.output, 1), self.mp4, "FPS", self.movie_fps)
        note = label("PNG saves the host view. Tachyon saves the active chromosome in orthographic projection. Keep the camera fixed.")
        note.setWordWrap(True)
        b.addWidget(note)
        self.aa = spin(12, 1, 128)
        self.save_movie = button("Export…", self.movie)
        self.cancel = button("Cancel", self.cancel_movie)
        row(b, "DAT samples", self.aa, None, self.save_movie, self.cancel)
        b.addStretch()

    def message(self, text, error=False):
        self.status.setText(str(text))
        self.status.setToolTip(str(text))
        self.status.setStyleSheet("color: #d96940" if error else "")

    def _enable(self):
        ready = self.reader is not None
        idle = self.exporting is None
        self.transport.setEnabled(ready and idle)
        for i in range(4):
            self.tabs.setTabEnabled(i, (i == 0 or ready) and (idle or i == 3))
        self.tabs.widget(0).setEnabled(not self.busy)
        self.tabs.widget(2).setEnabled(not self.busy or self.playing)
        self.open_btn.setEnabled(bool(self.groups))
        self.keep_btn.setEnabled(ready and idle and not self.busy)
        self.fit_btn.setEnabled(ready and idle)
        for w in self.tabs.widget(3).findChildren(W.QWidget):
            if w is not self.cancel:
                w.setEnabled(idle and not self.busy)
        self.mp4.setEnabled(idle and not self.busy and self.output.currentIndex() != 0)
        self.aa.setEnabled(idle and not self.busy and self.output.currentIndex() != 1)
        self.cancel.setEnabled(not idle)

    def _run(self, task, callback, text=""):
        if self.busy or self.closed:
            return
        self.busy = True
        self._enable()
        if text:
            self.message(text)
        result = queue.SimpleQueue()
        self.job = (result, callback)

        def work():
            try:
                result.put((True, task()))
            except Exception as e:
                result.put((False, str(e)))
        threading.Thread(target=work, daemon=True).start()
        self.poll.start(8)

    def _finish(self):
        result, callback = self.job
        if result.empty():
            return
        self.poll.stop()
        self.busy = False
        self.job = None
        ok, value = result.get()
        try:
            if not ok:
                raise ValueError(value)
            callback(value)
        except Exception as e:
            self.pause()
            if self.exporting:
                self._end_movie(str(e), True)
            else:
                self.message(str(e), True)
                if self.description.text().startswith("Inspecting"):
                    self.description.setText("Unable to inspect this file. Check the source or choose another.")
                if self.frame is not None:
                    self._sync_frame()
        if not self.busy:
            self._enable()
            if getattr(self, "queued", None):
                args, self.queued = self.queued, None
                self.open_source(*args)
            elif self.seek_pending and self.reader and self.exporting is None:
                self.seek_pending = False
                self._read_controls()

    def hideEvent(self, event):
        if hasattr(self, "timer"):
            self.pause()
        super().hideEvent(event)

    def shutdown(self):
        self.closed = True
        self.playing = False
        for timer in (self.timer, self.poll, self.debounce):
            timer.stop()
        for reader in (self.pending, self.reader):
            if reader:
                reader.close()
        self.pending = self.reader = None

    def browse(self):
        file, _ = W.QFileDialog.getOpenFileName(self, "Open trajectory", "",
                                                 "Chromatin (*.cndb *.ndb *.h5 *.hdf5);;All files (*)")
        if file:
            self.open_source(file)

    def _filter(self, *_):
        ndb = self.library.currentText() == "NDB"
        self.refresh.setVisible(ndb)
        self.entries = self.catalog.ndb if ndb else self.catalog.models
        choices = [k for k in self.entries if catalog.matches(self.search.text(), k)]
        select(self.results, choices)
        self.count.setText(str(len(choices)))

    def _refresh(self):
        def done(entries):
            self.catalog.ndb = entries
            self._filter()
            self.message(f"Updated NDB catalog  ·  {len(entries)} files")
        self.pause()
        self._run(catalog.refresh, done, "Checking NDB…")

    def _fetch(self):
        if self.results.currentText() in self.entries:
            self.open_source(self.entries[self.results.currentText()])

    def _inspect(self):
        self.open_source(self.source.text().strip())

    def open_source(self, path, trajectory="", object_name="", fit=True):
        if not path:
            return
        self.pause()
        if self.busy or self.exporting:
            self.queued = (path, trajectory, object_name, fit)
            return
        self.debounce.stop()
        self.seek_pending = False
        self.source.setText(str(path))
        self.source.setToolTip(catalog.source_name(path))
        self.tabs.setCurrentIndex(0)
        if self.pending:
            self.pending.close()
        try:
            self.pending = Reader()
        except OSError as e:
            self.message(e, True)
            return
        self.candidate = str(path)
        self.candidate_options = object_name, fit
        self.groups = {}
        select(self.replica, [])
        select(self.chromosome, [])
        self.description.setText("Inspecting trajectory groups…")

        def inspected(names):
            for name in sorted(names, key=natural):
                m = re.fullmatch(r"(replica\d+)_(.+)", name, re.I)
                replica, group = m.groups() if m else ("—", name if name != "/" else "Root")
                self.groups.setdefault(replica, {})[group] = name
            select(self.replica, self.groups)
            self._groups()
            self.description.setText(f"{len(names)} trajectories  ·  {catalog.source_name(path)}")
            if trajectory:
                for replica, values in self.groups.items():
                    for group, name in values.items():
                        if name == trajectory:
                            self.replica.setCurrentText(replica)
                            self.chromosome.setCurrentText(group)
                            return self._open_selection()
                raise ValueError("Unknown trajectory. Choose a listed group.")
            if len(names) == 1:
                self._open_selection()
            else:
                self.message("Choose a replica and chromosome, then Open.")
        inspector = self.pending
        self._run(lambda: inspector.inspect(str(path)), inspected, "Reading the file directory…")

    def _groups(self, *_):
        select(self.chromosome, self.groups.get(self.replica.currentText(), {}), self.chromosome.currentText())

    def _open_selection(self):
        if self.candidate != self.source.text().strip():
            return self._inspect()
        self.pause()
        group = self.groups[self.replica.currentText()][self.chromosome.currentText()]
        path = self.candidate
        if not self.pending:
            try:
                self.pending = Reader()
            except OSError as e:
                self.message(e, True)
                return
        reader = self.pending

        def load():
            info = reader.open(path, group)
            align = "Center of mass" if info["frames"] > 1 else "Original"
            frame = reader.frame(0)
            if not frame["observed"].any():
                align = "Original"
            return info, frame, align, reader.stats()

        def display(result):
            info, frame, align, stats = result
            if self.reader:
                self.reader.close()
                self.adapter.clear()
            self.reader, self.pending = reader, None
            self.object_name, self.fit_on_open = self.candidate_options
            self.path, self.group, self.info, self.frame = path, group, info, frame
            self.scale = geo.spacing(frame)
            self.name = Path(catalog.source_name(path)).stem + (" · " + group if group != "/" else "")
            self.heading.setText(self.name)
            self.heading.setToolTip(self.name)
            self.pos = 0
            self.auto_ref = not frame["observed"].any() and info["frames"] > 1
            self.track = None
            self.track_cache = {}
            self._reset_style(False)
            self._clear_track()
            self.chrom, context, self.track_rows = self.catalog.metadata(path, group)
            self.context.setText(context)
            self.chr_field.setText(self.chrom)
            self.chr_field.setReadOnly(bool(self.chrom))
            self.target.clear()
            self._track_filter()
            last = info["frames"] - 1
            for w in (self.slider, self.number, self.reference, self.first, self.last, self.start, self.stop):
                old = w.blockSignals(True)
                w.setMaximum(last)
                w.setValue(last if w in (self.last, self.stop) else 0)
                w.blockSignals(old)
            set_number(self.stride, 1)
            set_number(self.smooth, 0)
            self.mode.setCurrentIndex(0)
            self.reverse.setChecked(False)
            self.align.blockSignals(True)
            self.align.setCurrentText(align)
            self.align.blockSignals(False)
            self._sync_frame()
            self.adapter.draw(self.scene(frame))
            if self.fit_on_open and frame["observed"].any():
                self.adapter.fit()
            self._enable()
            self.tabs.setCurrentIndex(1)
            self._stats(stats)
        self._run(load, display, "Opening trajectory…")

    def _stats(self, stats):
        msg = f"{self.info['frames']:,} frames  ·  {len(self.info['types']):,} sites"
        version = self.info["format_version"]
        if version == "ndb":
            msg = "NDB  ·  " + msg
        elif version:
            index = {True: "indexed", False: "no index", None: "index unknown"}[self.info["indexed"]]
            msg = f"CNDB {version} ({index})  ·  {msg}"
        if stats.get("bytes"):
            msg += f"  ·  {stats['bytes']/2**20:.1f} MiB read"
        self.message(msg)

    def _sync_frame(self):
        # A newer position can be queued while a read succeeds or fails.
        if not self.seek_pending and not self.debounce.isActive():
            for w in (self.slider, self.number):
                set_number(w, self.pos)
        self.identifier.setText("ID  " + str(self.frame["id"]))
        self.detail.setText(f"Frame {self.pos:,} / {self.info['frames']-1:,}    ·    "
                            f"{self.frame['observed'].sum():,} / {len(self.info['types']):,} observed")

    def _slider_changed(self, number):
        self.pause()
        set_number(self.number, number)
        self.debounce.start(35)

    def _read_controls(self, *_):
        if self.busy:
            self.seek_pending = True
        elif self.reader and not self.exporting:
            self.seek(self.slider.value())

    def settings(self):
        return self.smooth.value(), self.align.currentText(), self.reference.value()

    def seek(self, pos):
        if self.busy or not self.reader:
            return
        settings = self.settings()

        def read():
            return self.reader.frame(pos, *settings), self.reader.stats()

        def arrived(result):
            frame, stats = result
            # Commit the displayed frame and its reference only after the host
            # accepts it. Let _finish pause and report any rendering failure.
            self.adapter.draw(self.scene(frame))
            if self.auto_ref and frame["observed"].any():
                self.auto_ref = False
                set_number(self.reference, pos)
                self.align.blockSignals(True)
                self.align.setCurrentText("Center of mass")
                self.align.blockSignals(False)
                fit = True
            else:
                fit = False
            self.pos, self.frame = pos, frame
            self._sync_frame()
            if fit and self.fit_on_open:
                self.adapter.fit()
            self._stats(stats)
        self._run(read, arrived)

    def step(self, delta):
        self.pause()
        self.slider.setValue(self.slider.value() + delta)

    def play(self):
        if self.playing:
            self.pause()
            return
        if self.first.value() > self.last.value():
            return self.message("From must be at or before To.", True)
        self.playing = True
        self.play_btn.setText("Pause")
        self.timer.start(round(1000/self.fps.value()))
        if self.pos == (self.first.value() if self.reverse.isChecked() else self.last.value()):
            self.seek(self.last.value() if self.reverse.isChecked() else self.first.value())

    def pause(self):
        if self.playing:
            self.playing = False
            self.timer.stop()
            self.play_btn.setText("Play")
            if not self.busy:
                self.redraw()

    def _tick(self):
        if self.busy:
            return
        if self.first.value() > self.last.value():
            self.pause()
            return
        pos, reverse = next_frame(self.pos, self.first.value(), self.last.value(),
                                  self.reverse.isChecked(), self.mode.currentText())
        if pos is None:
            return self.pause()
        self.reverse.setChecked(reverse)
        self.seek(pos)

    def keep(self):
        self.pause()
        self.debounce.stop()
        self.adapter.keep()
        self.reader.close()
        self.reader = self.frame = self.info = None
        self._enable()
        self.heading.setText("CNDB Trajectory")
        self.detail.setText("Snapshot kept in the viewer.")
        self.message("Open another file or group to continue.")

    def _paint(self, w, color):
        w.setStyleSheet(f"border: 1px solid #999; border-bottom: 5px solid {color}; "
                        "border-radius: 4px; padding: 2px;")
        w.setMinimumWidth(w.fontMetrics().horizontalAdvance(w.text()) + 13)
        w.setToolTip(color)

    def swatch(self, key):
        track = isinstance(key, int)
        colors = self.ends if track else self.palette
        btn = self.end_btns[key] if track else self.swatches[key]
        c = W.QColorDialog.getColor(G.QColor(colors[key]), self, "Choose color")
        if c.isValid():
            colors[key] = c.name()
            self._paint(btn, colors[key])
            if track:
                self._apply()
            else:
                self.redraw()

    def _reset_style(self, redraw=True):
        for w in (self.style, self.color, self.show_sites, self.gradient):
            w.blockSignals(True)
            w.setCurrentIndex(0)
            w.blockSignals(False)
        self.palette = dict(geo.PALETTE)
        for key, value in self.palette.items():
            self._paint(self.swatches[key], value)
        set_number(self.width_spin, 1.)
        set_number(self.alpha, 100)
        self.native.setChecked(False)
        if redraw:
            self.redraw()

    def _native(self, checked):
        try:
            self.adapter.native(checked)
        except Exception as e:
            self.message(e, True)

    def scene(self, frame):
        scene = geo.make_scene(self.name, self.info, frame, self.scale,
                               self.style.currentText(), self.width_spin.value(), self.alpha.value()/100,
                               self.color.currentText(), self.show_sites.currentText(), self.gradient.currentText(),
                               self.palette, getattr(self, "track_rgb", None), 2 if self.playing else 5)
        scene.object_name = self.object_name
        return scene

    def redraw(self, *_):
        if self.frame is None:
            return
        try:
            self.adapter.draw(self.scene(self.frame))
        except Exception as e:
            self.timer.stop()
            self.playing = False
            self.play_btn.setText("Play")
            traceback.print_exc()
            self.message(e, True)

    def _track_filter(self, *_):
        self.filtered = [t for t in self.track_rows if t.assay == self.assay.currentText()
                         and catalog.matches(self.target.text(), t.label)]
        select(self.track_choices, [t.label for t in self.filtered])
        self.load_track.setEnabled(bool(self.filtered))
        self.load_track.setToolTip(f"{len(self.filtered)} matching tracks")

    def _remote_track(self):
        t = self.filtered[self.track_choices.currentIndex()]
        self._map_track(t.url, t.format, t.label, t.size)

    def _local_track(self):
        file, _ = W.QFileDialog.getOpenFileName(self, "Local BED, narrowPeak or bedGraph", "",
                                                 "Annotations (*.bed *.gz *.bedgraph *.bedGraph *.narrowPeak *.broadPeak *.bg);;All files (*)")
        if file:
            fmt = self.fmt.currentText().lower()
            self.fmt.setCurrentIndex(0)
            self._map_track(file, self.catalog.local_format(file) if fmt == "auto" else fmt, Path(file).name)

    def _map_track(self, path, fmt, title, size=0):
        self.pause()
        if self.busy:
            return self.message("Wait for the current frame, then load the track.")
        chrom = self.chr_field.text().strip()
        if not chrom or (self.chrom and chrom.lower() != self.chrom.lower()):
            return self.message("Check the chromosome for this model.", True)
        if self.info["genomic"] is None:
            return self.message("This model lacks genomic intervals.", True)

        def mapped(track):
            if size:
                self.track_cache[path] = track
                if len(self.track_cache) > 4:
                    self.track_cache.pop(next(iter(self.track_cache)))
            self.track = track
            self.track_label.setText(title.split("  ·  ENCSR")[0])
            self.track_label.setToolTip(title)
            if self.color.findText("Track") < 0:
                self.color.addItem("Track")
            self._auto_scale()
            self.message(f"{np.count_nonzero(track['signals']):,} sites with signal  ·  {title}")
        if size and path in self.track_cache:
            return mapped(self.track_cache[path])
        self._run(lambda: self.reader.track(path, chrom, fmt, size), mapped, "Mapping genomic signal…")

    def _auto_scale(self, *_):
        self.low.setText("0")
        high = 9 if self.scale_mode.currentText() == "Rank" else (
            np.max(self.track["signals"]) or 1 if self.track else 1)
        self.high.setText(str(high))
        self._apply()

    def _apply(self):
        if self.track is None:
            return
        try:
            self.track_rgb = geo.track_colors(self.track, self.scale_mode.currentText(),
                                              float(self.low.text()), float(self.high.text()), *self.ends)
            self.strip.set_data(self.track, self.track_rgb, self.info["genomic"])
            if self.color.currentText() == "Track":
                self.redraw()
            else:
                self.previous = self.color.currentText()
                self.color.setCurrentText("Track")
        except ValueError as e:
            self.message(e, True)

    def _clear_track(self):
        if self.color.currentText() == "Track":
            self.color.setCurrentText(getattr(self, "previous", "Index"))
        idx = self.color.findText("Track")
        if idx >= 0:
            self.color.removeItem(idx)
        self.track = self.track_rgb = None
        self.track_label.setText("No track")
        self.track_label.setToolTip("")
        self.strip.set_data()

    def session_file(self):
        self.pause()
        ext = self.adapter.extension
        path, _ = W.QFileDialog.getSaveFileName(self, "Save current session", "chromosome" + ext,
                                                 self.adapter.label + " (*" + ext + ")")
        if path:
            try:
                self.adapter.save_session(path)
                self.message("Saved " + path)
            except Exception as e:
                self.message(e, True)

    def snapshot(self):
        self.pause()
        path, _ = W.QFileDialog.getSaveFileName(self, "Save PNG", f"frame-{self.pos:06}.png", "PNG (*.png)")
        if path:
            try:
                self.adapter.save_png(path, self.px.value(), self.py.value())
                self.message("Saved " + path)
            except Exception as e:
                self.message(e, True)

    def movie(self):
        self.pause()
        folder = W.QFileDialog.getExistingDirectory(self, "Save a new movie folder in…")
        if folder:
            self.export_to(folder)

    def export_to(self, folder):
        if self.start.value() > self.stop.value():
            return self.message("First must be at or before Last.", True)
        if self.busy or self.exporting:
            return
        self.pause()
        self.debounce.stop()
        try:
            mode = self.output.currentIndex()
            if self.native.isChecked() and mode != 1:
                raise ValueError("Switch off native editing to export the CNDB geometry to Tachyon.")
            camera = self.adapter.camera() if mode != 1 else None
            directory = Path(folder) / datetime.now().strftime("CNDB-%Y%m%d-%H%M%S-%f")
            directory.mkdir()
            self.exporting = dict(folder=directory, mode=mode, camera=camera, cancel=False, index=0,
                                  positions=range(self.start.value(), self.stop.value()+1, self.stride.value()))
            self._movie_next()
        except Exception as e:
            self.message(e, True)

    def cancel_movie(self):
        if self.exporting:
            self.exporting["cancel"] = True
            self.message("Stopping after the current operation…")

    def _movie_next(self):
        job = self.exporting
        if not job or self.closed:
            return
        i = job["index"]
        if job["cancel"]:
            return self._end_movie(f"Stopped after {i} frames")
        if i >= len(job["positions"]):
            if job["mode"] and self.mp4.isChecked():
                fps = self.movie_fps.value()
                self._run(lambda: export.mp4(job["folder"], fps),
                          lambda _: self._end_movie(f"Saved {i} frames and MP4"), "Encoding MP4…")
                self.cancel.setEnabled(False)
                return
            return self._end_movie(f"Saved {i} frames")
        pos = job["positions"][i]
        cfg = self.settings()

        def save(frame):
            if job["cancel"]:
                return self._movie_next()
            base = job["folder"] / f"frame-{i:06d}"
            scene = self.scene(frame)
            w, h = self.px.value(), self.py.value()
            if job["mode"] != 1:
                export.tachyon(base.with_suffix(".dat"), scene, job["camera"], pos, w, h, self.aa.value())
            if job["mode"]:
                self.adapter.draw(scene)
                self.adapter.save_png(str(base.with_suffix(".png")), w, h)
            job["index"] += 1
            C.QTimer.singleShot(1, self._movie_next)
        self._run(lambda: self.reader.frame(pos, *cfg), save,
                  f"Export {i+1} / {len(job['positions'])}  ·  frame {pos}")

    def _end_movie(self, message, error=False):
        job, self.exporting = self.exporting, None
        if job["mode"]:
            self.redraw()
        self._enable()
        self.message(message + "  ·  " + str(job["folder"]), error)
        if getattr(self, "queued", None):
            args, self.queued = self.queued, None
            self.open_source(*args)
