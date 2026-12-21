"""Native ChimeraX models and rendering for a single streamed CNDB trajectory."""

import numpy as np


def _rgba(rgb, opacity):
    rgba = np.empty((len(rgb), 4), np.uint8)
    rgba[:, :3] = np.rint(np.clip(rgb, 0, 1) * 255)
    rgba[:, 3] = round(255 * opacity)
    return rgba


def _smooth_mesh(scene):
    """Run a parallel-transport tube through each independent visible segment."""
    from chimerax.surface import combine_geometry_vntc, sphere_geometry
    from chimerax.surface.tube import tube_geometry_colors, tube_through_points
    from .geometry import segments

    pieces = []
    sides = 12
    sphere, normals, faces = sphere_geometry(180)
    for points, colors in segments(scene):
        if not len(points):
            continue
        points = np.ascontiguousarray(points, np.float32)
        rgba = _rgba(colors, scene.opacity)
        # Avoid zero-length tangents at coincident sites and exact reversals.
        distinct = np.r_[True, np.any(np.diff(points, axis=0), axis=1)]
        points, rgba = points[distinct], rgba[distinct]
        if len(points) > 1:
            tangents = np.gradient(points, axis=0)
            zero = np.flatnonzero(~np.any(tangents, axis=1))
            tangents[zero] = points[zero + 1] - points[zero]
            tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
            tube = tube_through_points(points, tangents, scene.radius, sides)
            pieces.append((*tube, tube_geometry_colors(rgba, 0, sides, 0, 0)))
        # Round both caps. A singleton is a real site, even without bonds.
        for i in ((0, -1) if len(points) > 1 else (0,)):
            pieces.append((sphere * scene.radius + points[i], normals, faces,
                           np.tile(rgba[i], (len(sphere), 1))))
    return combine_geometry_vntc(pieces) if pieces else None


def _structure(session, scene, indices):
    from chimerax.atomic import Atom, AtomicStructure
    from chimerax.atomic.struct_edit import add_atom

    model = AtomicStructure(session, name=scene.name, auto_style=False, log_info=False)
    model.autochain = False
    Atom.register_attr(session, "cndb_type", "CNDB", attr_type=str)
    Atom.register_attr(session, "cndb_segment", "CNDB", attr_type=str)
    if scene.genomic is not None:
        for name in ("cndb_start", "cndb_end"):
            Atom.register_attr(session, name, "CNDB", attr_type=int)
    atoms = {}
    for index in indices:
        i = int(index)
        # Keep source site numbers even when the observed set changes.
        chain, _, segment = (scene.chains[i] if scene.chains is not None else "A:").partition(":")
        residue = model.new_residue(scene.types[i] or "NA", chain, i + 1)
        atoms[i] = add_atom("CA", "C", residue, scene.xyz[i], serial_number=i + 1)
        atoms[i].cndb_type = scene.types[i]
        atoms[i].cndb_segment = segment
        if scene.genomic is not None:
            atoms[i].cndb_start, atoms[i].cndb_end = map(int, scene.genomic[i])
        if i - 1 in atoms and scene.links[i - 1]:
            model.new_bond(atoms[i - 1], atoms[i])
    return model


class ChimeraAdapter:
    """Manage only the active chromosome, leaving kept frames and other models alone."""

    label = "ChimeraX"
    extension = ".cxs"
    renderer = "Supersampling"
    quality = 2

    def __init__(self, session):
        self.session = session
        self.keep()

    def keep(self):
        self.model = self.surface = self._scene = None
        self._native = False
        self._topology = None

    def clear(self):
        if self.model is not None and not self.model.deleted:
            self.session.models.close([self.model])
        self.keep()

    def fit(self):
        self.session.main_view.view_all(pad=0.08)

    def native(self, enabled):
        if self._native != enabled:
            self._native = enabled
            if self._scene is not None:
                self._draw(self._scene, reset=True)

    def draw(self, scene):
        self._draw(scene)

    def _draw(self, scene, *, reset=False, add=True):
        indices = np.flatnonzero(scene.observed)
        topology = (tuple(scene.types), scene.chains, scene.observed.tobytes(), scene.links.tobytes())
        old = self.model
        if old is not None and old.deleted:
            old = None
        rebuild = (old is None or topology != self._topology or
                   old.num_atoms != len(indices))
        smooth = not self._native and scene.style == "Smooth"
        mesh = _smooth_mesh(scene) if smooth else None
        if rebuild:
            model = _structure(self.session, scene, indices)
            if old is not None:
                model.position = old.position
            self.surface = None
        else:
            model = old
            if len(indices):
                model.atoms.coords = scene.xyz[indices].astype(np.float64)

        if self.surface is not None and self.surface.deleted:
            self.surface = None
        if mesh is not None:
            if self.surface is None:
                from chimerax.core.models import Surface
                self.surface = Surface("CNDB smooth tube", self.session)
                self.surface.SESSION_SAVE_DRAWING = True
                model.add([self.surface])
            self.surface.set_geometry(*mesh[:3])
            self.surface.vertex_colors = mesh[3]
        if self.surface is not None:
            self.surface.display = mesh is not None
        if len(indices) and (not self._native or rebuild or reset):
            atoms, bonds = model.atoms, model.bonds
            atoms.colors = _rgba(scene.rgb[indices], scene.opacity)
            atoms.displays = scene.visible[indices] if mesh is None else False
            atoms.draw_modes = atoms.BALL_STYLE
            model.ball_scale = 1.0
            atoms.radii = float(scene.radius)
            bonds.displays = mesh is None
            bonds.halfbonds = True
            bonds.radii = float(scene.radius * (0.32 if scene.style == "Beads" else 1))
        elif len(indices) and not np.array_equal(self._scene.visible, scene.visible):
            # Isolated sites may change visibility without changing any bonds.
            # Honor the new filter while preserving native styling edits.
            model.atoms.displays = scene.visible[indices]
        if rebuild and add:
            if not self.session.models.list():
                self._fresh_view()
            self.session.models.add([model])
            if old is not None:
                self.session.models.close([old])
        self.model, self._scene, self._topology = model, scene, topology
        return model

    def _fresh_view(self):
        from chimerax.graphics.camera import OrthographicCamera
        view = self.session.main_view
        if view.camera.name == "mono":
            view.camera = OrthographicCamera()
        view.background_color = (1, 1, 1, 1)

    def camera(self):
        view = self.session.main_view
        cam = view.camera
        pose = cam.position
        origin, direction = pose.origin(), cam.view_direction()
        depth = np.dot(view.center_of_rotation - origin, direction)
        center = origin + depth * direction
        width = cam.view_width(center)
        if self.model is not None and not self.model.deleted:
            inverse = self.model.scene_position.inverse()
            pose = inverse * pose
            center = inverse * center
        right, up, back = pose.axes()
        return dict(center=center, right=right, up=up, forward=-back, width=float(width))

    def viewport(self):
        return self.session.main_view.window_size

    def save_png(self, path, width, height):
        from chimerax.image_formats.save import save_image
        save_image(self.session, str(path), format_name="PNG",
                   width=width, height=height, supersample=self.quality)

    def save_session(self, path):
        """Export a portable static scene without changing the open session's save target."""
        from chimerax.core.session import save
        previous = self.session.session_file_path
        try:
            save(self.session, str(path))
        finally:
            self.session.session_file_path = previous


def open_snapshot(session, source, trajectory=""):
    """Construct (but do not register) a static first frame in batch mode."""
    from .geometry import load_scene
    scene = load_scene(source, trajectory=trajectory)
    return ChimeraAdapter(session)._draw(scene, add=False)
