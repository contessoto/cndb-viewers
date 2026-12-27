"""Run with a Python that can import PyMOL. No GUI or network needed."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from cndb_viewers.geometry import make_scene

try:
    from pymol import cmd
except ImportError:
    cmd = None
else:
    from cndb_viewers.pm import PyMolAdapter, _graphics


@unittest.skipUnless(cmd is not None, 'PyMOL is not installed')
class PyMolTest(unittest.TestCase):
    def setUp(self):
        cmd.reinitialize()
        self.viewer = PyMolAdapter(cmd)
        self.scene = make_scene(
            'chr21', {'types': ('A1', 'B1', 'B2', 'A2', 'B3')},
            {'xyz': np.array([[-2., 0, 0], [-1., 1, 0], [0., 1, 2], [1., 1, 1], [2., 0, 1]]),
             'observed': np.ones(5, bool), 'links': np.ones(4, bool)}, scale=1.)

    def tearDown(self):
        cmd.reinitialize()

    def test_plugin_load_honors_object_and_zoom(self):
        from pymol import importing

        archive = Path(__file__).resolve().parents[1] / 'dist' / 'cndb_viewer.zip'
        with tempfile.TemporaryDirectory() as folder, patch.dict(importing.loadfunctions), \
                patch.object(cmd, 'extend'), patch.object(sys, 'path', [folder, *sys.path]):
            with ZipFile(archive) as plugin:
                plugin.extractall(folder)
            import cndb_viewer
            url = 'https://cdn.example.org/model.cndb?token=$HOME&dl=1'
            with patch.object(cndb_viewer, '_open') as load:
                cndb_viewer.cndb(url, 'replica1_chr1')
                load.assert_called_once_with(url, 'replica1_chr1')
            self.assertIs(importing.loadfunctions['ndb'], cndb_viewer._load)
            self.assertIs(importing.loadfunctions['cndb'], cndb_viewer._load)
            path = Path(folder) / 'file.ndb'
            path.write_text('CHROM 1 A1 chr9 1 1.5 2 3 1 10\nCHROM 2 B2 chr9 2 4 5 6 11 20\n')
            view = cmd.get_view()
            data = cndb_viewer.cndb_xyz(path, return_info=True)
            np.testing.assert_array_equal(data["xyz"], [[1.5, 2, 3], [4, 5, 6]])
            self.assertEqual(data["types"], ("A1", "B2"))
            for invalid in (False, 0.5, "0"):
                with self.assertRaises(TypeError):
                    cndb_viewer.cndb_xyz(path, position=invalid)
            for outside in (-1, 1):
                with self.assertRaises(IndexError):
                    cndb_viewer.cndb_xyz(path, position=outside)
            self.assertEqual(cmd.get_names("objects"), [])
            np.testing.assert_array_equal(cndb_viewer.cndb_xyz(path), data["xyz"])
            cmd.load(str(path), object='chr9', zoom=0)
            self.assertEqual(cmd.count_atoms('chr9'), 2)
            self.assertEqual(cmd.get_names('objects', enabled_only=1), ['chr9_view'])
            np.testing.assert_allclose(cmd.get_view(), view)
            cmd.set('auto_zoom', 0)
            cmd.load(str(path), object='chr9')
            self.assertEqual(cmd.count_atoms('chr9'), 2)
            self.assertEqual(len(cmd.get_names('objects')), 4)
            np.testing.assert_allclose(cmd.get_view(), view)
            cmd.load(str(path), object='target9', zoom=1)
            self.assertFalse(np.allclose(cmd.get_view(), view))

    def test_native_atoms_track_the_single_displayed_frame(self):
        a = self.viewer
        a.draw(self.scene)
        a.native(True)
        self.assertEqual(cmd.get_names('objects', enabled_only=1), [a.structure])
        cmd.color('magenta', a.structure)
        updated = self.scene.xyz + 1.
        a.draw(replace(self.scene, xyz=updated))
        np.testing.assert_allclose(cmd.get_coordset(a.structure, 1), updated)
        self.assertEqual(cmd.count_atoms(a.structure + ' and color magenta'), 5)
        self.assertEqual(cmd.count_states(a.structure), 1)
        self.assertEqual(cmd.count_states(a.curve), 1)
        a.native(False)
        self.assertEqual(cmd.get_names('objects', enabled_only=1), [a.curve])

    def test_native_site_removal_rebuilds_before_next_frame(self):
        a = self.viewer
        a.draw(self.scene)
        a.native(True)
        cmd.remove(a.structure + ' and ID 2')
        self.assertEqual(cmd.count_atoms(a.structure), 4)
        updated = self.scene.xyz + 10.
        a.draw(replace(self.scene, xyz=updated))
        np.testing.assert_allclose(cmd.get_coordset(a.structure, 1), updated)
        self.assertEqual([atom.id for atom in cmd.get_model(a.structure).atom], [1, 2, 3, 4, 5])
        self.assertEqual(cmd.get_names('objects', enabled_only=1), [a.structure])

    def test_gaps_and_masks_preserve_site_numbers(self):
        a = self.viewer
        a.draw(self.scene)
        masked = replace(self.scene, visible=np.array([True, True, False, True, True]),
                         links=np.array([True, False, False, False]))
        a.draw(masked)
        model = cmd.get_model(a.structure)
        self.assertEqual([atom.id for atom in model.atom], [1, 2, 4, 5])
        self.assertEqual([atom.resi for atom in model.atom], ['1', '2', '4', '5'])
        self.assertEqual([atom.resn for atom in model.atom], ['A1', 'B1', 'A2', 'B3'])
        self.assertEqual([bond.index for bond in model.bond], [[0, 1]])
        # One alpha opcode + one connected edge + two isolated spheres.
        self.assertEqual(len(_graphics(masked)), 2 + 14 + 2 * 9)
        a.draw(replace(masked, visible=np.zeros(5, bool), links=np.zeros(4, bool)))
        self.assertEqual(cmd.get_names('objects'), [])
        a.draw(self.scene)
        self.assertEqual(cmd.count_atoms(a.structure), 5)

    def test_exact_genomic_labels_survive_chain_sorting(self):
        a = self.viewer
        intervals = 200000000 + np.arange(10).reshape(-1, 2)
        scene = replace(self.scene, chains=('B:CHR', 'B:CHR', 'A:CHR', 'A:CHR', 'A:CHR'), genomic=intervals,
                        links=np.array([True, False, True, True]))
        a.draw(scene)
        rows = {}
        cmd.iterate(a.structure, 'rows[ID]=chain,label,color', space={'rows':rows})
        self.assertEqual(rows[1][:2], ('B', '200000000-200000001'))
        self.assertEqual(rows[3][:2], ('A', '200000004-200000005'))
        self.assertEqual(cmd.count_atoms(a.structure + ' and segi CHR'), 5)
        for i, (_, _, color) in rows.items():
            np.testing.assert_allclose(cmd.get_color_tuple(color), scene.rgb[i-1], atol=.002)
        a.draw(replace(scene, xyz=scene.xyz + 1))
        np.testing.assert_allclose(cmd.get_coordset(a.structure, 1), scene.xyz + 1)

    def test_keep_preserves_snapshots_and_other_models(self):
        cmd.pseudoatom('cndb_chr21', pos=[1., 0., 0.])
        a = self.viewer
        a.draw(self.scene)
        prior = set(cmd.get_names())
        self.assertEqual(len(prior), 3)
        a.keep()
        a.draw(replace(self.scene, style='Beads'))
        self.assertEqual(len(cmd.get_names()), 5)
        a.clear()
        self.assertEqual(set(cmd.get_names()), prior)
        self.assertEqual(cmd.count_atoms('cndb_chr21'), 1)

    def test_native_session_ray_and_camera(self):
        a = self.viewer
        a.draw(self.scene)
        a.fit()
        initial = a.camera()
        cmd.translate([3., 1., -2.], object=a.curve, camera=0)
        np.testing.assert_allclose(a.camera()['center'], initial['center'] - [3., 1., -2.])
        self.assertGreater(initial['width'], 0)
        with tempfile.TemporaryDirectory() as folder:
            png, pse = Path(folder) / 'snapshot.png', Path(folder) / 'snapshot.pse'
            a.save_png(png, 160, 128)
            self.assertEqual(png.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
            cmd.set('session_file', 'original.pse')
            a.save_session(pse)
            self.assertEqual(cmd.get_setting_text('session_file'), 'original.pse')
            cmd.reinitialize()
            cmd.load(str(pse))
            self.assertEqual(cmd.count_atoms(a.structure), 5)
            self.assertEqual(cmd.get_names('objects', enabled_only=1), [a.curve])

    def test_extensionless_png_preserves_neighbor(self):
        a = self.viewer
        a.draw(self.scene)
        a.fit()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'frame'
            neighbor = target.with_suffix('.png')
            neighbor.write_bytes(b'previous export')
            a.save_png(target, 160, 128)
            self.assertEqual(target.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(neighbor.read_bytes(), b'previous export')
            self.assertEqual(set(Path(folder).iterdir()), {target, neighbor})

    def test_failed_png_preserves_existing_target(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cmd, 'png', return_value=None):
            target = Path(folder) / 'frame.png'
            target.write_bytes(b'previous export')
            with self.assertRaises(OSError):
                self.viewer.save_png(target, 160, 128)
            self.assertEqual(target.read_bytes(), b'previous export')
            self.assertEqual(list(Path(folder).iterdir()), [target])


if __name__ == '__main__':
    unittest.main()
