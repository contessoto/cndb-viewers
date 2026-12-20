"""Run ChimeraX --nogui --script "tests/chimerax_frames.py /path/model.cndb" --exit.

Check native atom positions and bond counts against every raw worker frame
in the first group. This is a host integration test, not a reader reference.
"""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cndb_viewers.chimera import ChimeraAdapter
from cndb_viewers.geometry import make_scene, spacing
from cndb_viewers.reader import Reader


def check(session, path):
    host = ChimeraAdapter(session)
    try:
        with Reader() as reader:
            group = reader.inspect(path)[0]
            info = reader.open(path, group)
            scale = spacing(reader.frame(0))
            counts = []
            for i in range(info["frames"]):
                frame = reader.frame(i)
                observed = frame["observed"]
                counts.append(int(observed.sum()))
                scene = make_scene("Test", info, frame, scale, samples=2)
                host.draw(scene)
                assert host.model.num_atoms == counts[-1]
                assert host.model.num_bonds == frame["links"].sum()
                if counts[-1]:
                    assert np.array_equal(host.model.atoms.coords, frame["xyz"][observed])
                    assert np.isfinite(host.surface.vertices).all()
                    assert len(host.surface.vertex_colors) == len(host.surface.vertices)
            print(f"{path} {group}: {len(counts)} frames passed, {min(counts)}–{max(counts)} observed sites")
    finally:
        host.clear()


if not sys.argv[1:]:
    raise ValueError("Supply a CNDB/NDB file to check.")
for filename in sys.argv[1:]:
    check(session, filename)
