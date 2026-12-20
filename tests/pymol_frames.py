"""Check every frame in the first group against PyMOL's resident molecular object."""
from pathlib import Path
import sys
import numpy as np
from pymol import cmd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cndb_viewers.reader import Reader
from cndb_viewers.pm import PyMolAdapter
from cndb_viewers.geometry import make_scene, spacing


def check(filename):
    adapter = PyMolAdapter(cmd)
    try:
        with Reader() as reader:
            group = reader.inspect(filename)[0]
            info = reader.open(filename, group)
            scale = spacing(reader.frame(0))
            for i in range(info["frames"]):
                frame = reader.frame(i)
                adapter.draw(make_scene("test", info, frame, scale, samples=2))
                if not frame["observed"].any():
                    assert adapter.structure is None and adapter.curve is None
                    continue
                xyz = cmd.get_coordset(adapter.structure, 1)
                assert np.array_equal(xyz, frame["xyz"][frame["observed"]]), i
                assert len(cmd.get_bonds(adapter.structure)) == frame["links"].sum(), i
                assert cmd.count_states(adapter.structure) == cmd.count_states(adapter.curve) == 1
            print(f"{filename} {group} passed {info['frames']} frames")
    finally:
        adapter.clear()


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise ValueError("Supply a CNDB/NDB file to check.")
    for file in sys.argv[1:]:
        check(file)
