"""PyMOL rendering backend. All operations run on the PyMOL UI thread."""

import math
from pathlib import Path
import tempfile

import numpy as np
from chempy import Atom, Bond, models
from pymol import cgo

from .geometry import segments


def _molecule(scene, indices, xyz):
    """Only materialize visible sites. resi is always the original 1-based index."""
    model = models.Indexed()
    for i, point in zip(indices.tolist(), xyz.tolist()):
        atom = Atom()
        atom.coord = point
        atom.name, atom.symbol = 'CA', 'C'
        chain, _, segment = (scene.chains[i] if scene.chains else 'A').partition(':')
        atom.chain = chain or 'A'
        atom.segi = segment
        atom.resi_number = i + 1
        atom.resn = atom.text_type = str(scene.types[i])
        atom.vdw = float(scene.radius)
        model.atom.append(atom)
    connected = (np.diff(indices) == 1) & scene.links[indices[:-1]]
    for i in np.flatnonzero(connected).tolist():
        bond = Bond()
        bond.index = [i, i + 1]
        model.bond.append(bond)
    return model


def _graphics(scene):
    """Use round-capped, interpolated cylinders. Never connect different runs."""
    graphics = [cgo.ALPHA, float(scene.opacity)]
    beads = scene.style == 'Beads'
    radius = float(scene.radius)
    for points, colors in segments(scene):
        n = len(points)
        if n > 1:
            edges = np.empty((n - 1, 14), dtype=np.float32)
            edges[:, 0] = cgo.SAUSAGE
            edges[:, 1:4], edges[:, 4:7] = points[:-1], points[1:]
            edges[:, 7] = radius * (0.32 if beads else 1)
            edges[:, 8:11], edges[:, 11:14] = colors[:-1], colors[1:]
            valid = np.any(edges[:, 1:4] != edges[:, 4:7], axis=1)
            graphics.extend(edges[valid].ravel().tolist())
            if not beads and valid.any():
                continue
        spheres = np.empty((n, 9), dtype=np.float32)
        spheres[:, 0], spheres[:, 1:4] = cgo.COLOR, colors
        spheres[:, 4], spheres[:, 5:8] = cgo.SPHERE, points
        spheres[:, 8] = radius
        graphics.extend(spheres.ravel().tolist())
    return graphics


class PyMolAdapter:
    """Manage a native molecule and its corresponding graphics object."""

    label = 'PyMOL'
    extension = '.pse'
    renderer = 'Ray tracing'
    quality = 1

    def __init__(self, cmd):
        self.cmd = cmd
        self._native = False
        self.keep()

    def keep(self):
        self.structure = self.curve = None
        self._scene = self._topology = self._appearance = None

    def clear(self):
        names = self.cmd.get_names('objects')
        for name in (self.structure, self.curve):
            if name in names:
                self.cmd.delete(name)
        self.keep()

    def _show_active(self):
        cmd = self.cmd
        if self._native:
            cmd.disable(self.curve)
            cmd.enable(self.structure)
        else:
            cmd.disable(self.structure)
            cmd.enable(self.curve)

    def native(self, enabled):
        enabled = bool(enabled)
        if enabled == self._native:
            return
        cmd = self.cmd
        names = cmd.get_names('objects')
        src, dest = (self.curve, self.structure) if enabled else (self.structure, self.curve)
        self._native = enabled
        if self._scene is None or not self._scene.visible.any():
            return
        if src in names and dest in names:
            matrix = cmd.get_object_ttt(src)
            if matrix is not None or cmd.get_object_ttt(dest) is not None:
                cmd.set_object_ttt(dest, matrix or np.eye(4).ravel())
        self._show_active()

    def _style_atoms(self, scene, indices):
        cmd = self.cmd
        name = self.structure
        rgb = np.rint(np.clip(scene.rgb, 0, 1) * 255).astype(np.int32)
        appearance = (rgb.tobytes(), scene.radius, scene.opacity, scene.style)
        if appearance == self._appearance:
            return  # Preserve styling edits made in PyMOL during playback.
        radius = float(scene.radius)
        if self._appearance is None:
            cmd.show_as('spheres', name)
            cmd.show('sticks', name)
            cmd.alter(name, 'ID=resv')
            if scene.genomic is not None:
                # Keep exact genomic intervals in the optional native labels.
                labels = {i + 1: f'{scene.genomic[i, 0]}-{scene.genomic[i, 1]}'
                          for i in indices.tolist()}
                cmd.alter(name, 'label=intervals[resv]', space={'intervals': labels})
        # Atom-specific true colors avoid allocating named, global palette entries.
        packed = 0x40000000 | (rgb[:, 0] << 16) | (rgb[:, 1] << 8) | rgb[:, 2]
        cmd.alter(name, 'color=palette[ID-1];vdw=r',
                  space={'palette': packed.tolist(), 'r': radius})
        cmd.set('stick_radius', radius * (0.32 if scene.style == 'Beads' else 1), name)
        cmd.set('sphere_transparency', 1.0 - float(scene.opacity), name)
        cmd.set('stick_transparency', 1.0 - float(scene.opacity), name)
        cmd.rebuild(name)
        self._appearance = appearance

    def draw(self, scene):
        cmd = self.cmd
        if self._scene is not None and self._scene.name != scene.name:
            self.clear()
        names = cmd.get_names('objects')
        if self.structure is None:
            if not scene.object_name and not names and cmd.get('bg_rgb') == '0x000000':
                cmd.bg_color('white')
                cmd.set('orthoscopic', 1)
            # PyMOL supplies a default basename or an explicit name for load.
            # Leave room for "_view" and collision suffixes in PyMOL's name buffer.
            prefix = (cmd.get_legal_name(scene.object_name)[:230] if scene.object_name
                      else 'cndb_' + cmd.get_legal_name(str(scene.name))[:40])
            prefix = prefix or 'cndb'
            self.structure = cmd.get_unused_name(prefix, 0)
            self.curve = cmd.get_unused_name(prefix + '_view', 0)
        self._scene = scene
        indices = np.flatnonzero(scene.visible)
        if not len(indices):
            # Don't leave a previous frame available for measurements.
            self.clear()
            return
        xyz = np.ascontiguousarray(scene.xyz[indices], dtype=np.float32)
        topology = (scene.types, scene.chains, scene.visible.tobytes(), scene.links.tobytes())
        # load_coordset can fail silently after a native atom deletion.
        if (self._topology != topology or self.structure not in names
                or cmd.count_atoms(self.structure) != len(indices)):
            model = _molecule(scene, indices, xyz)
            transform = None
            if self.structure in names:
                transform = cmd.get_object_ttt(self.structure)
                cmd.delete(self.structure)
            cmd.load_model(model, self.structure, state=1, zoom=0)
            if transform is not None:
                cmd.set_object_ttt(self.structure, transform)
            self._topology, self._appearance = topology, None
        else:
            cmd.load_coordset(xyz, self.structure, state=1)
        self._style_atoms(scene, indices)
        # Also keep the hidden geometry current for saved sessions and snapshots.
        cmd.load_cgo(_graphics(scene), self.curve, state=1, zoom=0)
        self._show_active()

    def fit(self):
        if self.structure is not None:
            self.cmd.zoom(self.structure, buffer=2 * float(self._scene.radius),
                          complete=1, animate=0)

    def viewport(self):
        return self.cmd.get_viewport()

    def save_png(self, path, width, height):
        path = Path(path)
        # PyMOL appends .png to other names. Stage beside the target so the
        # final rename is atomic and never uses an unrelated file as scratch.
        with tempfile.TemporaryDirectory(dir=path.parent, prefix='.cndb-') as tmp:
            output = Path(tmp) / 'frame.png'
            self.cmd.png(str(output), width=int(width), height=int(height), ray=int(self.quality), quiet=1)
            if not output.is_file() or output.stat().st_size == 0:
                raise OSError(f'PyMOL could not save {path}')
            output.replace(path)

    def save_session(self, path):
        # PyMOL's save command changes the target used by File > Save. Restore it.
        previous = self.cmd.get_setting_text('session_file')
        try:
            self.cmd.save(str(path), format='pse', quiet=1)
        finally:
            self.cmd.set('session_file', previous, quiet=1)

    def camera(self):
        """Model-space orthographic equivalent of the current PyMOL view."""
        cmd = self.cmd
        view = np.asarray(cmd.get_view(), dtype=float)
        right, up, back = view[:9].reshape((3, 3)).T
        center = view[12:15] - view[9] * right - view[10] * up
        obj = self.structure if self._native else self.curve
        if obj in cmd.get_names('objects'):
            # TTT acts as R * (point + pre) + post, including CGO transforms.
            ttt = cmd.get_object_ttt(obj)
            if ttt is not None:
                matrix = np.asarray(ttt).reshape(4, 4)
                rotation = matrix[:3, :3]
                center = (center - matrix[:3, 3]) @ rotation - matrix[3, :3]
                right, up, back = np.array([right, up, back]) @ rotation
        w, h = cmd.get_viewport()
        fov = math.radians(cmd.get_setting_float('field_of_view'))
        width = 2 * abs(view[11]) * math.tan(fov / 2) * w / max(1, h)
        # PyMOL fixes the vertical field of view for a requested PNG resolution.
        return dict(center=center, right=right, up=up, forward=-back, width=width,
                    height=width * max(1, h) / max(1, w))
