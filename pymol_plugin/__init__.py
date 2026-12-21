# Version: 0.1.2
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


def _show(path='', trajectory=''):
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
        _panel.open_source(path, trajectory)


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
    path = cmd.exp_path(str(path)) if path else ''
    if _dispatch is not None:
        _dispatch.requested.emit(path, str(trajectory))
        return
    if not path:
        raise CmdException('Provide a file path, or start PyMOL with the Qt GUI.')
    from .cndb_viewers.geometry import load_scene
    from .cndb_viewers.pm import PyMolAdapter

    adapter = PyMolAdapter(cmd)
    adapter.draw(load_scene(path, str(trajectory)))
    adapter.fit()


def _load(filename):
    cndb(filename)


def __init_plugin__(app=None):
    global _dispatch
    from pymol import plugins
    if not plugins.HAVE_QT:
        return
    from pymol.Qt import QtCore

    class Dispatch(QtCore.QObject):
        requested = QtCore.Signal(str, str)

        @QtCore.Slot(str, str)
        def display(self, path, trajectory):
            # Exceptions escaping a PyQt slot can terminate the application.
            try:
                _show(path, trajectory)
            except Exception:
                import traceback
                traceback.print_exc()

    _dispatch = Dispatch()
    _dispatch.requested.connect(_dispatch.display)
    plugins.addmenuitemqt('CNDB Trajectory', lambda: cndb())


cmd.extend('cndb', cndb)
for extension in ('cndb', 'ndb'):
    importing.loadfunctions.setdefault(extension, _load)
