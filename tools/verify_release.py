"""Check the assembled GitHub release before publishing either viewer."""
import argparse
import ast
from base64 import urlsafe_b64encode
import csv
from email.parser import BytesParser
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

INDEX = Path(__file__).resolve().parents[1] / "pymol_plugin" / "pluginindex.txt"
DOWNLOADS = "https://github.com/contessoto/cndb-viewers/releases/latest/download/"
TARGETS = {"macosx_15_0_arm64": "macos-arm64", "linux_x86_64": "linux-x86_64",
           "win_amd64": "windows-x86_64"}
REQUIRED = {
    "__init__.py", "panel.py", "reader.py", "catalog.py", "geometry.py",
    "export.py", "playback.py", "data/reader.lock",
    "data/encode-tracks.tsv", "data/encode-signals.tsv",
    "data/related-tracks.tsv", "data/ndb-files.txt",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verify_record(archive, path):
    """Check every file against the wheel's CSV manifest, including its own blank row."""
    check(path in archive.namelist(), f"Missing RECORD in {archive.filename}")
    rows = csv.reader(StringIO(archive.read(path).decode("utf-8")), strict=True)
    expected = [[path, "", ""]]
    for name in archive.namelist():
        if name != path:
            data = archive.read(name)
            digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode("ascii")
            expected.append([name, "sha256=" + digest, str(len(data))])
    check(sorted(rows) == sorted(expected), f"Invalid RECORD in {archive.filename}")


def read_package(archive, prefix, adapter, version, reader_sha):
    """Read the shared files without importing host modules or executing the worker."""
    names = archive.namelist()
    check(len(names) == len(set(names)), f"Duplicate entries in {archive.filename}")
    for name in names:
        if name.endswith(".py"):
            ast.parse(archive.read(name), filename=name, feature_version=(3, 10))
    entry = archive.read(prefix + "__init__.py")
    check(entry.strip(), f"Empty entry point in {archive.filename}")
    if adapter == "pm.py":
        check(entry.startswith(f"# Version: {version}\n".encode()), "Wrong PyMOL plugin version")
    base = prefix + "cndb_viewers/"
    files = {name[len(base):]: archive.read(name) for name in names if name.startswith(base)}
    check(files.pop(adapter, b"").strip(), f"Missing or empty {adapter} in {archive.filename}")
    missing = REQUIRED - files.keys()
    check(not missing, f"Missing {sorted(missing)} in {archive.filename}")
    for name in REQUIRED:
        check(files[name].strip(), f"Empty {name} in {archive.filename}")
    check(files["data/reader.lock"].decode().strip() == reader_sha, "Wrong packaged reader SHA")
    embedded = re.search(rb'^__version__\s*=\s*["\']([^"\']+)["\']', files["__init__.py"], re.M)
    check(embedded and embedded[1] == version.encode(), "Wrong shared package version")
    return files


def verify_pair(wheel, plugin, version, reader_sha, platform):
    tag = "py3-none-" + platform
    info = f"chimerax_cndb-{version}.dist-info/"
    with ZipFile(wheel) as cx, ZipFile(plugin) as pm:
        meta = BytesParser().parsebytes(cx.read(info + "METADATA"))
        check(meta["Name"] == "ChimeraX-CNDB" and meta["Version"] == version,
              f"Wrong wheel metadata in {wheel}")
        check(BytesParser().parsebytes(cx.read(info + "WHEEL"))["Tag"] == tag,
              f"Wrong wheel tag in {wheel}")
        shared = read_package(cx, "chimerax/cndb/", "chimera.py", version, reader_sha)
        other = read_package(pm, "cndb_viewer/", "pm.py", version, reader_sha)
        verify_record(cx, info + "RECORD")
        for name in shared.keys() | other.keys():
            check(shared.get(name) == other.get(name), f"{platform} packages disagree on {name}")
        binary = "bin/cndb-worker.exe" if platform == "win_amd64" else "bin/cndb-worker"
        check(binary in shared, f"Missing {binary} in {wheel}")
        check({name for name in shared if name.startswith("bin/")} == {binary},
              f"Unexpected binary in {wheel}")
        worker = shared[binary]
        if platform == "macosx_15_0_arm64":
            # Little-endian 64-bit Mach-O, CPU_TYPE_ARM64.
            check(worker[:8] == bytes.fromhex("cffaedfe0c000001"), "Expected an arm64 macOS worker")
        elif platform == "linux_x86_64":
            # Little-endian 64-bit ELF, EM_X86_64.
            check(worker.startswith(b"\x7fELF\x02\x01") and worker[18:20] == b"\x3e\0",
                  "Expected an x86-64 Linux worker")
        elif platform == "win_amd64":
            # PE signature followed by IMAGE_FILE_MACHINE_AMD64 and a PE32+ header.
            offset = int.from_bytes(worker[60:64], "little")
            check(worker.startswith(b"MZ") and offset >= 64 and
                  worker[offset:offset+6] == b"PE\0\0\x64\x86" and
                  worker[offset+24:offset+26] == b"\x0b\x02", "Expected an x86-64 Windows worker")
        # Only the worker and the wheel's platform-specific metadata may vary by OS.
        excluded = {info + "WHEEL", info + "RECORD", "chimerax/cndb/cndb_viewers/" + binary,
                    "cndb_viewer/cndb_viewers/" + binary}
        return {name: archive.read(name) for archive in (cx, pm)
                for name in archive.namelist() if name not in excluded}


def verify_release(directory, tag, reader_sha):
    check(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag), "Expected a tag like v1.2.3")
    check(re.fullmatch(r"[0-9a-f]{40}", reader_sha), "Expected a full reader commit SHA")
    version = tag[1:]
    pairs = {platform: (f"chimerax_cndb-{version}-py3-none-{platform}.whl",
                        f"cndb_viewer-{suffix}.zip") for platform, suffix in TARGETS.items()}
    assets = {name for pair in pairs.values() for name in pair}
    names = {p.name for p in directory.iterdir() if not p.name.startswith(".")}
    diff = names ^ (assets | {"SHA256SUMS"})
    check(not diff, f"Missing or unexpected release assets: {sorted(diff)}")
    expected = [f"{sha256((directory / name).read_bytes()).hexdigest()}  {name}" for name in assets]
    check(sorted((directory / "SHA256SUMS").read_text().splitlines()) == sorted(expected),
          "SHA256SUMS does not match the release assets")
    urls = [DOWNLOADS + plugin for _, plugin in pairs.values()]
    check(sorted(INDEX.read_text().splitlines()) == sorted(urls), "Wrong PyMOL pluginindex.txt")
    reference = None
    for platform, (wheel, plugin) in pairs.items():
        contents = verify_pair(directory / wheel, directory / plugin, version, reader_sha, platform)
        if reference is not None:
            for name in reference.keys() | contents.keys():
                check(reference.get(name) == contents.get(name), f"Platforms disagree on {name}")
        reference = contents


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("tag")
    parser.add_argument("reader_sha")
    args = parser.parse_args()
    try:
        verify_release(args.directory, args.tag, args.reader_sha)
    except (OSError, ValueError, SyntaxError, KeyError, BadZipFile, csv.Error) as e:
        parser.exit(1, f"Release verification failed: {e}\n")
    print(f"Verified both CNDB viewer packages on all three platforms for {args.tag} ({args.reader_sha}).")
