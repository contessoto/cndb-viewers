"""Run under ChimeraX --nogui --script tests/chimerax_smoke.py --exit."""
from pathlib import Path
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cndb_viewers.chimera import ChimeraAdapter
from cndb_viewers.geometry import make_scene


def check(session):
    xyz = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [5, 0, 0], [1, 3, 3]], np.float32)
    frame = dict(xyz=xyz, observed=np.array([1, 1, 1, 0, 1], bool),
                 links=np.array([1, 1, 0, 0], bool))
    info = dict(chains=("A:CHR", "A:CHR", "A:CHR", ":", "B:OTHER"),
                types=["A1", "A1", "B2", "NA", "B4"],
                genomic=np.arange(10).reshape((5, 2)) + 200000000)
    scene = make_scene("CNDB test", info, frame, 1)
    host = ChimeraAdapter(session)
    host.draw(scene)
    host.fit()
    model = host.model
    assert model.num_atoms == 4 and model.num_bonds == 2
    assert model.atoms[2].cndb_start == 200000004
    assert model.atoms[3].cndb_type == "B4"
    assert model.atoms[3].residue.number == 5
    assert model.atoms[3].residue.chain_id == "B"
    assert model.atoms[3].cndb_segment == "OTHER"
    assert host.surface.display and not model.atoms.displays.any()
    assert np.isfinite(host.surface.vertices).all()
    assert len(host.surface.vertex_colors) == len(host.surface.vertices)
    assert host.camera()["width"] > 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snapshot.cxs"
        previous = session.session_file_path
        host.save_session(path)
        assert session.session_file_path == previous
        assert path.stat().st_size > 0 and host.surface.SESSION_SAVE_DRAWING
    host.native(True)
    assert model.atoms.displays.all() and not host.surface.display
    model.atoms[1].color = (42, 42, 42, 255)
    scene.xyz = xyz + 2.0
    host.draw(scene)
    assert model is host.model
    assert model.atoms[1].color[1] == 42
    np.testing.assert_allclose(model.atoms.coords, scene.xyz[scene.observed])
    # B2 and B4 are isolated sites with identical bond masks.
    host.draw(make_scene("CNDB test", info, frame, 1, show="B2"))
    filtered = host.model
    np.testing.assert_array_equal(filtered.atoms.displays, [False, False, True, False])
    filtered.atoms[3].color = (42, 42, 42, 255)
    host.draw(make_scene("CNDB test", info, frame, 1, show="B4"))
    assert host.model is filtered
    np.testing.assert_array_equal(filtered.atoms.displays, [False, False, False, True])
    assert filtered.atoms[3].color[1] == 42
    host.native(False)
    host.draw(make_scene("CNDB test", info, frame, 1, style="Beads", show="A"))
    assert host.model.num_bonds == 1
    assert host.model.atoms.displays.sum() == 2
    snapshot = host.model
    host.keep()
    frame.update(observed=np.zeros(5, bool), links=np.zeros(4, bool))
    host.draw(make_scene("empty", info, frame, 1))
    assert not snapshot.deleted and host.model.num_atoms == 0
    host.clear()
    assert not snapshot.deleted
    session.models.close([snapshot])
    print("ChimeraX native model smoke test passed")


check(session)
