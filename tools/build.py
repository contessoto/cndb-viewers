#!/usr/bin/env python3
"""Build both native packages from the exact VMD reader SHA in reader.lock."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REMOTE = "https://github.com/contessoto/vmd-cndb-reader.git"


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def build(upstream):
    package = ROOT / "cndb_viewers"
    data = package / "data"
    data.mkdir(exist_ok=True)
    for name in ("encode-signals.tsv", "encode-tracks.tsv", "ndb-files.txt", "related-tracks.tsv"):
        shutil.copyfile(upstream / "data" / name, data / name)
    shutil.copyfile(ROOT / "reader.lock", data / "reader.lock")
    shutil.copyfile(upstream / "LICENSE", package / "licenses" / "reader.txt")
    run(sys.executable, "tools/build_reader.py", upstream)
    # Each packager prints the exact archive it wrote. Keep earlier builds out of the manifest.
    files = []
    for part in ("chimerax", "pymol"):
        path = subprocess.check_output([sys.executable, f"tools/build_{part}.py"], cwd=ROOT, text=True)
        files.append(Path(path.rstrip("\r\n")))
        print(path, end="")
    (ROOT / "dist" / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files), newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, help="Existing local reader clone as an offline source")
    args = parser.parse_args()
    sha = (ROOT / "reader.lock").read_text().strip()
    if not re.fullmatch("[a-f0-9]{40}", sha):
        parser.error("reader.lock must contain a full commit ID")
    with TemporaryDirectory() as tmp:
        upstream = Path(tmp)
        run("git", "init", "-q", cwd=tmp)
        source = args.checkout.resolve() if args.checkout else REMOTE
        run("git", "fetch", "-q", "--depth=1", source, sha, cwd=tmp)
        run("git", "-c", "core.autocrlf=false", "checkout", "-q", "--detach", sha, cwd=tmp)
        build(upstream)


if __name__ == "__main__":
    main()
