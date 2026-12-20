"""UCSF ChimeraX toolshed entry points for the shared CNDB trajectory panel."""
from chimerax.core.errors import UserError
from chimerax.core.tools import ToolInstance, get_singleton
from chimerax.core.toolshed import BundleAPI


class CNDBTool(ToolInstance):
    SESSION_SAVE = False

    def __init__(self, session, tool_name):
        from Qt.QtWidgets import QVBoxLayout
        from chimerax.ui import MainToolWindow
        from .cndb_viewers.chimera import ChimeraAdapter
        from .cndb_viewers.panel import Panel

        super().__init__(session, tool_name)
        self.tool_window = MainToolWindow(self)
        area = self.tool_window.ui_area
        self.panel = Panel(ChimeraAdapter(session), area)
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.panel)
        self.tool_window.manage(placement="side")

    def delete(self):
        if hasattr(self, "panel"):
            self.panel.shutdown()
        super().delete()


def show_tool(session):
    if not session.ui.is_gui:
        raise UserError("The CNDB trajectory panel needs the ChimeraX GUI.")
    return get_singleton(session, CNDBTool, "CNDB Trajectory", display=True)


def _snapshot(session, source, trajectory):
    from .cndb_viewers.chimera import open_snapshot
    try:
        return open_snapshot(session, source, trajectory)
    except (ValueError, RuntimeError, OSError) as exc:
        raise UserError(str(exc)) from exc


def cndb(session, source=None, trajectory=""):
    if source is not None and not session.ui.is_gui:
        model = _snapshot(session, source, trajectory)
        session.models.add([model])
        return model
    tool = show_tool(session)
    if source is not None:
        tool.panel.open_source(source, trajectory)
    return tool


class CNDBBundle(BundleAPI):
    @staticmethod
    def start_tool(session, tool_name):
        return show_tool(session)

    @staticmethod
    def register_command(command_name, logger):
        from chimerax.core.commands import register, CmdDesc, StringArg
        description = CmdDesc(optional=[("source", StringArg)], keyword=[("trajectory", StringArg)],
                              synopsis="Open the CNDB trajectory viewer or load a chromosome")
        register(command_name, description, cndb, logger=logger)

    @staticmethod
    def run_provider(session, name, mgr, **kw):
        from chimerax.open_command import OpenerInfo
        from chimerax.core.commands import StringArg

        class CNDBOpener(OpenerInfo):
            @property
            def open_args(self):
                return {"trajectory": StringArg}

            def open(self, session, data, file_name, trajectory="", **kw):
                if session.ui.is_gui:
                    cndb(session, data, trajectory)
                    return [], f"Inspecting {file_name} in CNDB Trajectory"
                model = _snapshot(session, data, trajectory)
                return [model], f"Opened frame 0 of {file_name}"

        return CNDBOpener()


bundle_api = CNDBBundle()
