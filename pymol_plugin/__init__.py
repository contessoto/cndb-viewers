# Version: 0.1.3
# Author: Vinicius Contessoto / CTBP
# License: MIT
# URL: https://github.com/contessoto/cndb-viewers
"""CNDB Trajectory for PyMOL.

Choose Plugin > CNDB Trajectory, or use 'cndb path, trajectory'. With the
plugin initialized, 'load trajectory.cndb' and 'load structure.ndb' also work.
For measurements, switch to native atoms. The residue number is the one-based
site index in the source. Each model contains only visible, observed sites.
"""

from pymol import CmdException, cmd, importing

_panel = _dispatch = None


def _show(path='', trajectory='', object_name='', fit=True):
    global _panel
    from pymol.Qt import QtWidgets
    from .cndb_viewers.panel import Panel
    from .cndb_viewers.pm import PyMolAdapter

    if _panel is None:
        _panel = Panel(PyMolAdapter(cmd))
        _panel.setWindowTitle("CNDB Trajectory · PyMOL")
        QtWidgets.QApplication.instance().aboutToQuit.connect(_panel.shutdown)
    _panel.showNormal()
    _panel.raise_()
    _panel.activateWindow()
    if path:
        _panel.open_source(path, trajectory, object_name, fit)


def _source(path):
    # Expanding shell variables inside signed links can change query parameters.
    source = str(path) if path else ''
    if source and not source.lower().startswith(('http://', 'https://')):
        source = cmd.exp_path(source)
    return source


def cndb_xyz(path, trajectory='', *, position=0, return_info=False):
    """Read one frame without changing the PyMOL scene. Return float32 XYZ or a metadata dict."""
    from .cndb_viewers.reader import read_frame
    frame = read_frame(_source(path), trajectory, position=position)
    return frame if return_info else frame['xyz']


def cndb(path='', trajectory=''):
    """
DESCRIPTION

    Show the CNDB Trajectory panel and optionally inspect a CNDB or NDB.
    In command-only mode load the first frame of a single or named trajectory.

USAGE

    cndb [path [, trajectory]]

EXAMPLES

    cndb
    cndb chromosome.cndb
    cndb genome.cndb, replica1_chr21
    """
    _open(_source(path), str(trajectory))


def _open(path, trajectory, object_name='', fit=True, _self=cmd):
    if _dispatch is not None and _self is cmd:
        _dispatch.requested.emit(path, trajectory, object_name, fit)
        return
    if not path:
        raise CmdException('Provide a file path, or start PyMOL with the Qt GUI.')
    from .cndb_viewers.geometry import load_scene
    from .cndb_viewers.pm import PyMolAdapter

    adapter = PyMolAdapter(_self)
    scene = load_scene(path, trajectory)
    scene.object_name = object_name
    adapter.draw(scene)
    if fit:
        adapter.fit()


def _load(filename, prefix='', zoom=-1, _self=cmd):
    # importing.load forwards the object name as "prefix" and expands filename.
    fit = _self.get_setting_int('auto_zoom') if zoom < 0 else zoom
    _open(filename, '', prefix, bool(fit), _self)


def __init_plugin__(app=None):
    global _dispatch
    from pymol import plugins
    if not plugins.HAVE_QT:
        return
    from pymol.Qt import QtCore

    class Dispatch(QtCore.QObject):
        requested = QtCore.Signal(str, str, str, bool)

        @QtCore.Slot(str, str, str, bool)
        def display(self, path, trajectory, object_name, fit):
            # Exceptions escaping a PyQt slot can terminate the application.
            try:
                _show(path, trajectory, object_name, fit)
            except Exception:
                import traceback
                traceback.print_exc()

    _dispatch = Dispatch()
    _dispatch.requested.connect(_dispatch.display)
    plugins.addmenuitemqt('CNDB Trajectory', lambda: cndb())


cmd.extend('cndb', cndb)
for extension in ('cndb', 'ndb'):
    importing.loadfunctions.setdefault(extension, _load)
