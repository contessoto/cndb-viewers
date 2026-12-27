"""End-to-end protocol and VMD parity tests. No external network required."""
from contextlib import contextmanager
import gzip
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from cndb_viewers.reader import Reader, _WORKER

try:
    import h5py
except ImportError:
    h5py = None


class ReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.reader = Reader()
        self.addCleanup(self.reader.close)

    def test_plugin_manager_extraction_keeps_worker_until_exit(self):
        archive = Path(__file__).resolve().parents[1] / "dist" / "cndb_viewer.zip"
        with ZipFile(archive) as z:
            installed = Path(z.extract(f"cndb_viewer/cndb_viewers/bin/{_WORKER.name}", self.folder))
        if os.name != "nt":
            installed.chmod(0o600)
        path = self.folder / "small.ndb"
        path.write_text("CHROM 1 A1 chr4 1 1.5 2 3 1 10\n")
        with patch("cndb_viewers.reader._WORKER", installed):
            for _ in range(3):
                with Reader() as reader:
                    launched = Path(reader._process.args[0])
                    self.assertTrue(launched.is_file())
                    self.assertEqual(reader.open(path)["frames"], 1)
                    self.assertEqual(reader.frame(0)["xyz"][0, 0], 1.5)
                if os.name == "nt":
                    self.assertEqual(launched, installed)
                else:
                    self.assertFalse(launched.exists())
        if os.name != "nt":
            self.assertEqual(installed.stat().st_mode & 0o777, 0o600)

    def test_ndb_labels_bond_breaks_and_literal_paths(self):
        tab = "" if os.name == "nt" else "\t"
        path = self.folder / ("Célula [exit]; $x {1}" + tab + ".ndb")
        path.write_text("MODEL 42\n"
                        "CHROM 1 A1 chr4 1 1.5 2 3 1 10\n"
                        "CHROM 2 B2 chr4 2 4 5 6 11 20\n"
                        "CHROM 3 NA chr4 5 7 8 9 31 40\n"
                        "CHROM 4 A2 chr5 6 10 11 12 41 50\nENDMDL\n")
        self.assertEqual(self.reader.inspect(path), ["/"])
        info = self.reader.open(path)
        self.assertEqual(info["types"], ("A1", "B2", "NA", "A2"))
        self.assertEqual(len(set(info["chains"])), 2)
        self.assertEqual(info["frames"], 1)
        result = self.reader.frame(0)
        self.assertEqual(result["id"], "42")
        np.testing.assert_array_equal(result["xyz"][0], [1.5, 2, 3])
        np.testing.assert_array_equal(result["links"], [True, False, False])
        self.assertTrue(result["observed"].all())
        with self.assertRaisesRegex(ValueError, "single chromosome"):
            self.reader.track("unused", "chr4", "bed")
        with self.assertRaisesRegex(ValueError, "out of range"):
            self.reader.frame(1)
        with self.assertRaises(ValueError):
            self.reader.open(self.folder / "missing.cndb")
        # A failed request must keep the previous session and frame readable.
        self.assertEqual(self.reader.frame(0)["id"], "42")

    def test_track_bed_half_open_precision_and_rank(self):
        path = self.folder / "model.ndb"
        path.write_text("CHROM 1 A chr1 1 0 0 0 20000001 20000010\n"
                        "CHROM 2 B chr1 2 0 0 0 20000011 20000020\n"
                        "CHROM 3 B chr1 3 0 0 0 20000021 20000030\n")
        info = self.reader.open(path)
        self.assertEqual(info["genomic"][1, 0], 20000011)
        track = self.folder / "track.bed.gz"
        with gzip.open(track, "wt") as out:
            out.write("chr1\t20000009\t20000010\ts1\t8.5\t+\t42\n"
                      "chr1\t20000010\t20000011\ts2\t4\t+\t20\n")
        data = self.reader.track(track, "1", "bed")
        np.testing.assert_array_equal(data["signals"], [8.5, 4, 0])
        np.testing.assert_array_equal(data["levels"], [9, 5, 0])
        data = self.reader.track(track, "chr1", "peaks")
        np.testing.assert_array_equal(data["signals"], [42, 20, 0])
        with self.assertRaisesRegex(ValueError, "matching chromosome"):
            self.reader.track(track, "chr2", "peaks")

    def test_original_center_rmsd_and_endpoint_smoothing(self):
        path = self.folder / "poses.ndb"
        a = np.array([[0, 0, 0], [2, 0, 0], [0, 3, 0], [0, 0, 4]])
        b = a @ [[0, 1, 0], [-1, 0, 0], [0, 0, 1]] + [5, 6, 7]
        with path.open("w") as out:
            for i, points in enumerate([a, b], start=1):
                out.write(f"MODEL {i}\n")
                for j, (x, y, z) in enumerate(points, 1):
                    out.write(f"CHROM {j} A chr1 {j} {x} {y} {z} 0 0\n")
        self.assertIsNone(self.reader.open(path)["genomic"])
        np.testing.assert_allclose(self.reader.frame(0, 1)["xyz"], (2 * a + b) / 3)
        np.testing.assert_allclose(self.reader.frame(1, 0, "Center of mass")["xyz"],
                                   b - b.mean(axis=0) + a.mean(axis=0))
        np.testing.assert_allclose(self.reader.frame(1, 1, "RMSD")["xyz"], a, atol=1e-6)
        np.testing.assert_array_equal(self.reader.frame(1)["xyz"], b)
        self.assertEqual(self.reader.stats(), {"requests": 0, "bytes": 0, "size": 0})

    @unittest.skipIf(h5py is None, "h5py is needed only for creating CNDB fixtures")
    def test_center_frames_without_common_sites(self):
        path = self.folder / "disjoint.cndb"
        missing = [np.nan] * 3
        with h5py.File(path, "w") as hdf:
            hdf["1"] = np.array([[2, 1, 2], [4, 3, 4], missing, missing], np.float32)
            hdf["2"] = np.array([missing, missing, [7, 10, 8], [9, 14, 8]], np.float32)
        self.reader.open(path)
        frame = self.reader.frame(1, 0, "Center of mass")
        np.testing.assert_array_equal(frame["observed"], [False, False, True, True])
        np.testing.assert_array_equal(frame["links"], [False, False, True])
        np.testing.assert_array_equal(frame["xyz"][2:], [[2, 0, 3], [4, 4, 3]])
        with self.assertRaisesRegex(ValueError, "No sites shared"):
            self.reader.frame(1, 0, "RMSD")
        np.testing.assert_array_equal(self.reader.frame(1)["xyz"][2:], [[7, 10, 8], [9, 14, 8]])

    @unittest.skipIf(h5py is None, "h5py is needed only for creating CNDB fixtures")
    def test_cndb_groups_key_order_and_missing_observations(self):
        path = self.folder / "model.cndb"
        xyz = np.arange(12, dtype=np.float32).reshape(4, 3)
        masked = xyz.copy()
        masked[1] = np.nan
        invalid = xyz.copy()
        invalid[1, 0] = np.nan
        name = "replica1_chr1"
        with h5py.File(path, "w") as hdf:
            hdf["1"] = xyz + 1
            hdf[f"{name}/types"] = [0, 1, 4, 6]
            group = hdf.create_group(f"{name}/spatial_position")
            group["12"] = invalid
            group["t_2"] = xyz
            group["10"] = masked
        self.assertEqual(set(self.reader.inspect(path)), {"/", name})
        with self.assertRaises(ValueError):
            self.reader.open(path)
        info = self.reader.open(path, name)
        self.assertEqual(info["types"], ("A1", "A2", "B3", "NA"))
        self.assertEqual(info["frames"], 3)
        self.assertEqual(self.reader.frame(0)["id"], "t_2")
        frame = self.reader.frame(1)
        self.assertEqual(frame["id"], "10")
        np.testing.assert_array_equal(frame["observed"], [True, False, True, True])
        np.testing.assert_array_equal(frame["links"], [False, False, True])
        np.testing.assert_array_equal(frame["xyz"][1], np.nanmean(masked, axis=0))
        np.testing.assert_array_equal(self.reader.frame(0, 1)["xyz"], xyz)
        with self.assertRaisesRegex(ValueError, "Partial"):
            self.reader.frame(2)
        self.reader.open(path, "/")
        np.testing.assert_array_equal(self.reader.frame(0)["xyz"], xyz + 1)

    @unittest.skipIf(h5py is None, "h5py is needed only for creating CNDB fixtures")
    def test_http_open_seek_and_cache(self):
        path = self.folder / "model.cndb"
        coords = np.arange(3000, dtype=np.float32).reshape(-1, 3)
        with h5py.File(path, "w") as hdf:
            hdf["1"] = coords
            hdf["spacer"] = np.zeros(512 * 1024, np.uint8)
            hdf["2"] = coords + 10
        data = path.read_bytes()
        with self.range_server(data) as (url, requests):
            self.assertEqual(self.reader.inspect(url), ["/"])
            self.reader.open(url)
            np.testing.assert_array_equal(self.reader.frame(1)["xyz"], coords + 10)
            stats = self.reader.stats()
            self.assertEqual(stats["requests"], len(requests))
            self.assertEqual(stats["size"], len(data))
            self.assertEqual(stats["bytes"], sum(b + 1 - a for a, b in requests))
            self.assertLess(stats["bytes"], len(data))
            self.reader.frame(1)
            self.assertEqual(self.reader.stats(), stats)

    @unittest.skipIf(h5py is None, "h5py is needed only for creating CNDB fixtures")
    def test_versioned_random_access(self):
        # The stable VMD 0.10.0 pin predates the new on-disk layouts. Its
        # worker must still handle numeric frames including those in 2.1.
        text = self.folder / "probe.ndb"
        text.write_text("CHROM 1 A1 chr4 1 1.5 2 3 1 10\n")
        versioned = self.reader.open(text)["format_version"] == "ndb"
        if not versioned:
            lock = _WORKER.parent.parent / "data" / "reader.lock"
            self.assertEqual(lock.read_text().strip(), "fe0a5d26958da05eb3f5d1979ea91fdd8edec069")
        keys = [4, 18, 4294967297]
        xyz = np.arange(36, dtype=np.float64).reshape(3, 4, 3)
        xyz[1, 2, :] = np.nan
        intervals = np.arange(8).reshape(-1, 2) + 200000001
        path = self.folder / "test.cndb"
        versions = ["legacy", "1.0.0", "2.0", "2.1"]
        if versioned:
            versions.extend(("3.0", "4.0"))
        for version in versions:
            for group in ("/", "replica1_chr22"):
                with h5py.File(path, "w") as hdf:
                    if version != "legacy":
                        hdf.attrs.update(format="cndb", format_version=version)
                    dest = hdf if group == "/" else hdf.create_group(group)
                    dest["types"] = [0, 1, 4, 6]
                    dest["genomic_position"] = intervals
                    if version in {"3.0", "4.0"}:
                        dest.create_dataset("frame_ids", data=keys, dtype="<i8").attrs["prefix"] = "t_"
                        options = (dict(compression="gzip", shuffle=True, chunks=(1, 2, 3))
                                   if version == "3.0" else {})
                        dest.create_dataset("coordinates", data=xyz, **options)
                    else:
                        frames = dest if group == "/" else dest.create_group("spatial_position")
                        entries = []
                        for key, data in zip(keys, xyz):
                            frame = frames.create_dataset(f"t_{key}", data=data)
                            entries.append([key, h5py.h5o.get_info(frame.id).addr])
                        if version == "2.1":
                            table = dest.create_dataset("_cndb_offsets", data=entries, dtype="<u8",
                                                        compression="gzip", shuffle=True)
                            table.attrs["prefix"] = "t_"
                    hdf["spacer"] = np.zeros(512 * 1024, np.uint8)
                    if version == "2.0":
                        index = {g.name: {k: h5py.h5o.get_info(v.id).addr for k, v in g.items()}
                                 for g in (hdf, dest, frames)}
                        hdf["_index"] = np.void(gzip.compress(json.dumps(index).encode()))
                        hdf.attrs["_index_offset"] = h5py.h5o.get_info(hdf["_index"].id).addr
                with self.range_server(path.read_bytes()) as (url, requests):
                    for source in (path, url + "?download=1&key=abc"):
                        with self.subTest(version=version, group=group, source=source):
                            self.assertEqual(self.reader.inspect(source), [group])
                            info = self.reader.open(source, group)
                            self.assertEqual(info["format_version"], version if versioned else None)
                            self.assertEqual(info["indexed"], version in {"2.0", "2.1"} if versioned else None)
                            self.assertEqual(info["types"], ("A1", "A2", "B3", "NA"))
                            np.testing.assert_array_equal(info["genomic"], intervals)
                            for pos in (2, 0, 1):
                                frame = self.reader.frame(pos)
                                self.assertEqual(frame["id"], f"t_{keys[pos]}")
                                mask = np.isfinite(xyz[pos]).all(axis=1)
                                np.testing.assert_array_equal(frame["observed"], mask)
                                np.testing.assert_array_equal(frame["xyz"][mask], xyz[pos, mask])
                    self.assertTrue(requests)
                    self.assertLess(self.reader.stats()["bytes"], path.stat().st_size)
        if versioned:
            with h5py.File(path, "w") as hdf:
                hdf.attrs.update(format="cndb", format_version="6.0")
                hdf["1"] = xyz[0]
            with self.assertRaisesRegex(ValueError, "version"):
                self.reader.open(path)
            # A rejected file must not disturb playback of the last good source.
            self.assertEqual(self.reader.frame(1)["id"], "t_18")

    @contextmanager
    def range_server(self, data):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                match = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
                if not match:
                    self.send_error(416)
                    return
                start, end = map(int, match.groups())
                end = min(end, len(data) - 1)
                requests.append((start, end))
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.send_header("Content-Length", str(end + 1 - start))
                self.end_headers()
                self.wfile.write(data[start:end + 1])

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/model.cndb"
                yield url, requests
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
