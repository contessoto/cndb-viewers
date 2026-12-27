from base64 import urlsafe_b64encode
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
import numpy as np
import pytest

from cndb_viewers import __version__, catalog, geometry as g, export
from cndb_viewers.playback import next_frame
from tools import verify_release as release


def example(show="All"):
    frame = dict(xyz=np.arange(21).reshape(-1, 3).astype("f"),
                 observed=np.array([1, 1, 1, 0, 1, 1, 1], bool),
                 links=np.array([1, 1, 0, 0, 0, 1], bool))
    info = dict(types="A1 B2 A2 NA B4 A1 A2".split())
    return g.make_scene("chr1", info, frame, g.spacing(frame), show=show)


def test_gap_and_chain_break():
    s = example()
    paths = g.segments(s)
    assert len(paths) == 3
    assert len(paths[1][0]) == 1
    assert paths[0][0][:, 0].max() <= 6
    np.testing.assert_array_equal(paths[2][0], s.xyz[5:])
    assert len(g.segments(example("A"))) == 3
    assert g.segments(example("B1")) == []


def test_track_limits():
    data = dict(levels=np.array([0, 1, 9], dtype=np.uint8), signals=np.array([0., 1., 42.]))
    colors = g.track_colors(data, "Rank", 1, 9, "#ffffff", "#00843d")
    np.testing.assert_allclose(colors[1], g.rgb("#ffffff"))
    np.testing.assert_allclose(colors[2], g.rgb("#00843d"))
    with pytest.raises(ValueError):
        g.track_colors(data, "Signal", 0, 0, "#ffffff", "#00843d")


def test_catalog():
    c = catalog.Catalog()
    assert len(c.models) >= 56 and len(c.ndb) >= 80
    assert any(catalog.matches("A673_GRCh38", k) for k in c.models)
    path = next(url for url in c.models.values() if "ENCFF026DPP" in url)
    chrom, context, tracks = c.metadata(path, "replica1_chr22")
    assert chrom == "chr22" and "K562" in context
    assert set(t.assay for t in tracks) == set(catalog.ASSAYS.values())
    assert not c.metadata("https://example.invalid/ENCFF026DPP.cndb", "replica1_chr22")[2]
    signed = "https://cdn.example.org/ENCFF026DPP.cndb?download=1&auth=" + "x" * 1000
    assert catalog.source_name(signed) == "ENCFF026DPP.cndb"
    assert not c.metadata(signed, "replica1_chr22")[2]
    assert catalog.source_name("https://drive.google.com/file/d/id/view?usp=sharing") == "Remote.cndb"
    assert catalog.source_name("https://1drv.ms/u/s!opaque") == "Remote.cndb"
    assert catalog.source_name("local/My trajectory.cndb") == "My trajectory.cndb"
    with pytest.raises(ValueError):
        catalog.ndb_files(["../model.cndb", "https://other.org/study/file.cndb"])


@pytest.mark.parametrize("pos,mode,rev,expected", [
    (1, "Once", False, (2, False)), (3, "Once", False, (None, False)),
    (3, "Loop", False, (1, False)), (1, "Ping-pong", True, (2, False)),
    (3, "Ping-pong", False, (2, True)), (0, "Once", True, (3, True))])
def test_transport(pos, mode, rev, expected):
    assert next_frame(pos, 1, 3, rev, mode) == expected


def test_dat_only(tmp_path):
    scene = example()
    camera = dict(center=[0, 0, 0], right=[1, 0, 0], up=[0, 1, 0], forward=[0, 0, -1], width=40)
    out = tmp_path / "frame-000000.dat"
    export.tachyon(out, scene, camera, 42, 600, 400)
    text = out.read_text()
    assert text.startswith("# CNDB trajectory position 42 ")
    assert text.count("Sphere Center") - text.count("FCylinder Base") == 3
    assert text.endswith("End_Scene\n")
    assert list(tmp_path.iterdir()) == [out]


def test_paired_packages():
    root = Path(__file__).resolve().parents[1]
    dist = root / "dist"
    manifest = (dist / "SHA256SUMS").read_text().splitlines()
    prefix = f"chimerax_cndb-{__version__}-py3-none-"
    wheel_name, = [line.split("  ", 1)[1] for line in manifest if line.endswith(".whl")]
    assert wheel_name.startswith(prefix) and Path(wheel_name).name == wheel_name
    wheel = dist / wheel_name
    platform = wheel.stem.removeprefix(prefix)
    plugin = dist / "cndb_viewer.zip"
    expected = [f"{sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in (wheel, plugin)]
    assert sorted(manifest) == sorted(expected)
    expected_reader = os.environ.get("CNDB_PREVIEW_SHA", (root / "reader.lock").read_text().strip())
    release.verify_pair(wheel, plugin, __version__, expected_reader, platform)


def _native_fixture(path, *, adaptive=False):
    """Independent CNDB 5 fixture: unequal frame IDs and one missing site."""
    import json
    import struct
    import zlib
    from base64 import b64encode

    data = bytearray(32768)

    def page(value):
        content = value if isinstance(value, bytes) else json.dumps(value).encode()
        payload = zlib.compress(content)
        data.extend(payload)
        return [len(data) - len(payload), len(payload)]

    ids = [2, 11, 9007199254740993]
    desc = dict(first=2, step=0, count=3, prefix="t_", beads=3, dtype="<f4",
                ids=page(struct.pack("<qqq", *ids)), slots=[44], offset=len(data))
    for row in range(3):
        xyz = np.arange(9, dtype="<f4").reshape(-1, 3) + row
        if row == 2:
            xyz[1] = np.nan
        frame = xyz.tobytes()
        if adaptive and row == 1:
            planes = xyz.view("u1").reshape(-1, 4).T
            frame = b"\x02" + zlib.compress(planes.tobytes())
        elif adaptive and row == 2:
            # Tag 4, missing middle bead. The delta from (2,3,4) to (8,9,10)
            # in float32 words is (1<<24,13<<20,5<<21). ZigZag fields
            # (2,26,10) occupy 2,5,4 consecutive low bits, respectively.
            frame = (b"\x04\x02" + xyz[0].tobytes() + bytes([24, 20, 21, 2, 5, 4])
                     + struct.pack("<H", 2 | (26 << 2) | (10 << 7)))
        data.extend(struct.pack("<II", len(frame), zlib.crc32(struct.pack("<II", row, 0) + frame)))
        data.extend(frame.ljust(36, b"\0"))
    types = ["utf8", [3], ["A1", "B1", "NA"]]
    intervals = b64encode(np.array([100000001+i for i in range(6)], dtype="<i8")).decode()
    desc["metadata"] = page({"attrs": {}, "children": {
        "types": {"attrs": {}, "data": types},
        "genomic_position": {"attrs": {}, "data": ["<i8", [3, 2], intervals]}}})
    doc = {"trajectories": {"/": desc}, "metadata": page({"attrs": {}, "children": {}})}
    if adaptive:
        doc["version"] = "5.1"
        desc["codec"] = "adaptive"
    payload = zlib.compress(json.dumps(doc).encode())
    magic = b"CNDB51\r\n" if adaptive else b"CNDB5\r\n\x1a"
    struct.pack_into("<8sQII", data, 0, magic, len(data), len(payload), zlib.crc32(payload))
    data[24:24+len(payload)] = payload
    path.write_bytes(data)


@pytest.mark.parametrize("viewer", ["chimerax", "pymol"])
def test_packaged_reader(tmp_path, viewer):
    """Exercise the installed reader independently of the checkout and its PATH."""
    import h5py

    dist = Path(__file__).resolve().parents[1] / "dist"
    names = [line.split("  ", 1)[1] for line in (dist / "SHA256SUMS").read_text().splitlines()]
    extension = ".whl" if viewer == "chimerax" else ".zip"
    archive, = [dist / name for name in names if name.endswith(extension)]
    with ZipFile(archive) as z:
        z.extractall(tmp_path)
    root = tmp_path / ("chimerax/cndb" if viewer == "chimerax" else "cndb_viewer")
    work = tmp_path / "Célula 21"
    work.mkdir()
    data = work / "trajetória.cndb"
    with h5py.File(data, "w") as h:
        for i in range(1, 6):
            h.create_dataset(str(i), data=np.arange(3000, dtype="f").reshape(-1, 3) + i,
                             compression="gzip")
    compact = work / "compact.cndb"
    ids = [1, 10, 100, 5023, 9999]
    xyz = np.arange(45, dtype=np.float32).reshape(5, 3, 3)
    with h5py.File(compact, "w") as h:
        h.attrs.update(format="cndb", format_version="2.1")
        entries = []
        for key, frame in zip(ids, xyz):
            ds = h.create_dataset(str(key), data=frame)
            entries.append((key, h5py.h5o.get_info(ds.id).addr))
        h.create_dataset("_cndb_offsets", data=entries, dtype="<u8")
    packed = work / "packed.cndb"
    with h5py.File(packed, "w") as h:
        h.attrs.update(format="cndb", format_version="3.0")
        h.create_dataset("frame_ids", data=ids, dtype="<i8")
        h.create_dataset("coordinates", data=xyz, compression="gzip", shuffle=True)
    native = work / "binary.cndb"
    _native_fixture(native)
    adaptive = work / "adaptive.cndb"
    _native_fixture(adaptive, adaptive=True)
    subprocess.run([sys.executable, "-I", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
import numpy as np
from cndb_viewers import __version__
from cndb_viewers.reader import Reader, read_frame
assert __version__ == sys.argv[3]
with Reader() as reader:
    assert reader.open(sys.argv[2])["frames"] == 5
    for i in (4, 0, 3, 1, 2):
        np.testing.assert_array_equal(reader.frame(i)["xyz"],
                                      np.arange(3000).reshape(-1, 3) + i + 1)
    info = reader.open(sys.argv[4])
    assert reader.frame(3)["id"] == "5023"
    np.testing.assert_array_equal(reader.frame(3)["xyz"], np.arange(27, 36).reshape(3, 3))
    assert info["format_version"] == "2.1" and info["indexed"]
    info = reader.open(sys.argv[5])
    assert info["format_version"] == "3.0" and not info["indexed"]
    assert reader.frame(3)["id"] == "5023"
    np.testing.assert_array_equal(reader.frame(3)["xyz"], np.arange(27, 36).reshape(3, 3))
    for source, version in ((sys.argv[6], "5.0"), (sys.argv[7], "5.1")):
        record = read_frame(source, position=2)
        assert record["format_version"] == version and record["indexed"]
        assert record["id"] == "t_9007199254740993"
        assert record["types"] == ("A1", "B1", "NA")
        assert record["genomic"][0, 0] == 100000001
        np.testing.assert_equal(record["observed"], [True, False, True])
        np.testing.assert_equal(record["xyz"], [[2, 3, 4], [np.nan]*3, [8, 9, 10]])
        assert reader.open(source)["format_version"] == version
        for i in (1, 0):
            np.testing.assert_equal(reader.frame(i)["xyz"], np.arange(9).reshape(3, 3) + i)
""", str(root), str(data), __version__, str(compact), str(packed), str(native), str(adaptive)],
                   check=True, cwd=work, timeout=45)


@pytest.mark.parametrize("fault,reason", [
    ("", ""), ("platform", "Linux worker"), ("windows", "Windows worker"), ("wheel", "wheel tag"),
    ("version", "plugin version"), ("lock", "reader SHA"),
    ("missing", "Missing"), ("different", "disagree"), ("syntax", "syntax"),
    ("empty", "Empty panel"), ("entry", "Empty entry"), ("adapter", "empty pm.py"),
    ("catalog", "Platforms disagree"), ("host", "Platforms disagree"),
    ("record", "Invalid RECORD"), ("no_record", "Missing RECORD"),
    ("asset", "release assets"), ("digest", "SHA256SUMS"), ("index", "pluginindex"),
])
def test_release_validation(tmp_path, monkeypatch, fault, reason):
    # Tiny stand-ins for all three runners. Recompute checksums even for a bad
    # package, so each failure exercises the intended check inside the archive.
    lock = "a" * 40
    mac = bytes.fromhex("cffaedfe0c000001")
    linux = b"\x7fELF\x02\x01" + bytes(12) + b"\x3e\0"
    cpu = b"\x64\xaa" if fault == "windows" else b"\x64\x86"
    windows = b"MZ" + bytes(58) + b"\x40\0\0\0PE\0\0" + cpu + bytes(18) + b"\x0b\x02"
    for platform, suffix in release.TARGETS.items():
        files = dict.fromkeys(release.REQUIRED, b"# fixture\n")
        files["__init__.py"] = b'__version__ = "1.2.3"\n'
        files["data/reader.lock"] = b"b" * 40 if fault == "lock" else lock.encode()
        binary = "bin/cndb-worker.exe" if suffix.startswith("windows") else "bin/cndb-worker"
        files[binary] = windows if suffix.startswith("windows") else (
            mac if suffix.startswith("macos") or fault == "platform" else linux)
        if fault == "missing":
            del files[binary]
        if fault == "empty":
            files["panel.py"] = b""
        if fault == "catalog" and suffix.startswith("linux"):
            files["data/encode-tracks.tsv"] = b"other"
        if fault == "syntax":
            files["panel.py"] = b"type Alias = int\n"  # Python 3.12+
        info = "chimerax_cndb-1.2.3.dist-info/"
        tag = "py3-none-" + platform
        with ZipFile(tmp_path / f"chimerax_cndb-1.2.3-{tag}.whl", "w") as cx:
            cx.writestr(info + "METADATA", "Name: ChimeraX-CNDB\nVersion: 1.2.3\n")
            cx.writestr(info + "WHEEL", "Tag: " + ("py3-none-any" if fault == "wheel" else tag))
            cx.writestr("chimerax/cndb/__init__.py", "" if fault == "entry" else "# entry")
            cx.writestr("chimerax/cndb/cndb_viewers/chimera.py", "# adapter")
            for name, data in files.items():
                cx.writestr("chimerax/cndb/cndb_viewers/" + name, data)
            if fault != "no_record":
                rows = []
                for name in cx.namelist():
                    data = cx.read(name)
                    if fault == "record" and name == info + "METADATA":
                        data = data.replace(b"1.2.3", b"1.2.2")  # Stale digest, correct length.
                    digest = urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
                    rows.append(f"{name},sha256={digest},{len(data)}\n")
                cx.writestr(info + "RECORD", "".join(rows) + info + "RECORD,,\n")
        if fault == "different":
            files["catalog.py"] = b"# other"
        with ZipFile(tmp_path / f"cndb_viewer-{suffix}.zip", "w") as pm:
            version = "1.2.2" if fault == "version" else "1.2.3"
            pm.writestr("cndb_viewer/__init__.py", f"# Version: {version}\n")
            adapter = "# other" if fault == "host" and suffix.startswith("linux") else "# adapter"
            pm.writestr("cndb_viewer/cndb_viewers/pm.py", "" if fault == "adapter" else adapter)
            for name, data in files.items():
                pm.writestr("cndb_viewer/cndb_viewers/" + name, data)
    sums = [f"{sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in tmp_path.iterdir()]
    manifest = tmp_path / "SHA256SUMS"
    manifest.write_text("\n".join(sums) if fault != "digest" else "")
    if fault == "index":
        monkeypatch.setattr(release, "INDEX", manifest)
    if fault == "asset":
        next(tmp_path.glob("*.zip")).unlink()

    if not fault:
        release.verify_release(tmp_path, "v1.2.3", lock)
    else:
        with pytest.raises((ValueError, SyntaxError), match=reason if fault != "syntax" else None):
            release.verify_release(tmp_path, "v1.2.3", lock)


def test_stable_tag_sets_both_versions(tmp_path):
    from tools.stamp_version import stamp

    core = tmp_path / "cndb_viewers" / "__init__.py"
    entry = tmp_path / "pymol_plugin" / "__init__.py"
    for path in (core, entry):
        path.parent.mkdir()
    core.write_bytes(b'__version__ = "0.1.3"\n')
    entry.write_bytes(b'# Version: 0.1.3\n# Author\n')
    for invalid in ("v1", "v01.2.3", "v1.2.3-rc1", "v1.2.3\n", "v1/2/3"):
        with pytest.raises(ValueError):
            stamp(invalid, tmp_path)
    stamp("v0.1.4", tmp_path)
    assert core.read_bytes() == b'__version__ = "0.1.4"\n'
    assert entry.read_bytes() == b'# Version: 0.1.4\n# Author\n'
