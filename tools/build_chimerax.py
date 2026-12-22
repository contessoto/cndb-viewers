#!/usr/bin/env python3
"""Package the local platform's CNDB worker in a ChimeraX toolshed wheel."""
import base64
import csv
import hashlib
import io
from pathlib import Path
import runpy
import subprocess
import sys
import sysconfig
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "cndb_viewers"


def platform_tag(worker):
    # The Python used for packaging can be universal2 or have a lower macOS
    # deployment target than the single-architecture compiler output.
    if sys.platform == "darwin":
        arch = subprocess.check_output(["lipo", "-archs", worker], text=True).strip()
        if arch not in ("arm64", "x86_64"):
            raise SystemExit(f"Build one macOS architecture at a time, found {arch}")
        build = subprocess.check_output(["xcrun", "vtool", "-show-build", worker], text=True)
        minimum = next(line.split()[1] for line in build.splitlines() if line.strip().startswith("minos "))
        major, minor = minimum.split(".")[:2]
        return f"macosx_{major}_{minor}_{arch}"
    return sysconfig.get_platform().replace("-", "_").replace(".", "_")


def build():
    version = runpy.run_path(str(PACKAGE / "__init__.py"))["__version__"]
    worker = PACKAGE / "bin" / ("cndb-worker.exe" if sys.platform == "win32" else "cndb-worker")
    for required in (worker, PACKAGE / "reader.py", PACKAGE / "data/encode-tracks.tsv"):
        if not required.is_file():
            raise SystemExit(f"Build the reader and catalogs first. Missing {required}")
    tag = f"py3-none-{platform_tag(worker)}"
    dist = f"chimerax_cndb-{version}"
    info = f"{dist}.dist-info"
    target = ROOT / "dist" / f"{dist}-{tag}.whl"
    target.parent.mkdir(exist_ok=True)
    metadata = (ROOT / "chimerax/METADATA").read_text(encoding="utf-8").format(version=version)
    paths = [path for path in PACKAGE.glob("*.py") if path.name != "pm.py"]
    paths.append(worker)
    for subdir in ("data", "licenses"):
        files = [f for f in (PACKAGE / subdir).glob("*") if f.is_file() and not f.name.startswith(".")]
        if not files:
            raise SystemExit(f"Build the reader first. Missing files in {PACKAGE / subdir}")
        paths.extend(files)

    # Pure Python plus a standalone executable. Use the host's platform tag
    # without pinning the wheel to the Python ABI used to package it.
    with ZipFile(target, "w") as wheel:
        rows = io.StringIO()
        record = csv.writer(rows, lineterminator="\n")

        def write(path, data, executable=False):
            entry = ZipInfo(path)
            entry.create_system = 3
            entry.external_attr = (0o100755 if executable else 0o100644) << 16
            wheel.writestr(entry, data, compress_type=ZIP_DEFLATED)
            checksum = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            record.writerow((path, "sha256=" + checksum, len(data)))

        write("chimerax/cndb/__init__.py", (ROOT / "chimerax/src/__init__.py").read_bytes())
        for file in sorted(paths):
            write("chimerax/cndb/" + file.relative_to(ROOT).as_posix(), file.read_bytes(),
                  executable=file.parent.name == "bin" and bool(file.stat().st_mode & 0o111))
        write(f"{info}/METADATA", metadata.encode())
        write(f"{info}/LICENSE", (ROOT / "LICENSE").read_bytes())
        write(f"{info}/WHEEL", f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {tag}\n".encode())
        record.writerow((f"{info}/RECORD", "", ""))
        wheel.writestr(ZipInfo(f"{info}/RECORD"), rows.getvalue())
    return target


if __name__ == "__main__":
    print(build())
