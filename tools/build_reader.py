"""Compile the pinned VMD reader checkout as a standalone viewer process.

macOS: set TCL_PREFIX to a static Tcl 8.6 install and install hdf5, libaec
and pkg-config via Homebrew. Linux: install development packages for HDF5,
libcurl, zlib, Tcl 8.6 and pkg-config. Windows: use MSYS2 UCRT64 with
tools/build_windows.sh. No VMD installation is required.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "cndb_viewers" / "bin" / ("cndb-worker.exe" if os.name == "nt" else "cndb-worker")


def pkg(*options):
    cmd = [os.getenv("PKG_CONFIG", "pkg-config"), *options]
    return subprocess.check_output(cmd, text=True).strip()


def flags():
    if sys.platform == "win32":
        deps = ROOT / "build" / "windows"
        return ["-include", ROOT / "native" / "windows_compat.h", "-DSTATIC_BUILD",
                "-DCURL_STATICLIB", "-DH5_BUILT_AS_STATIC_LIB", f"-I{deps / 'include'}",
                f"-L{deps / 'lib'}", "-static", "-s", "-Wl,--start-group", "-ltcl86",
                "-lhdf5", "-lsz", "-laec", "-lz-ng", "-lz", "-lcurl", "-lwinpthread",
                "-Wl,--end-group",
                "-luserenv", "-lnetapi32", "-ladvapi32", "-luser32", "-lshell32",
                "-lshlwapi", "-lcrypt32", "-lbcrypt", "-lwldap32", "-lws2_32",
                "-liphlpapi", "-lsecur32", "-lnormaliz"]
    if sys.platform != "darwin":
        tcl = os.getenv("TCL_PKG")
        if not tcl:
            # Debian's versioned development package and source builds differ.
            probe = subprocess.run([os.getenv("PKG_CONFIG", "pkg-config"), "--exists", "tcl8.6"])
            tcl = "tcl8.6" if probe.returncode == 0 else "tcl"
        if sys.platform.startswith("linux") and os.getenv("CURL_PREFIX"):
            # Ubuntu release builds should work on a machine with ChimeraX
            # alone. Keep the system TLS, compression and C runtime libraries.
            curl = Path(os.environ["CURL_PREFIX"])
            return [f"-I{curl / 'include'}",
                    *shlex.split(pkg("--cflags", "--libs-only-L", "hdf5", "zlib", tcl)),
                    "-Wl,-Bstatic", "-lhdf5", "-lsz", "-laec", "-ltcl8.6",
                    curl / "lib/libcurl.a", "-Wl,-Bdynamic", "-lssl", "-lcrypto",
                    "-lz", "-ldl", "-lpthread", "-lm", "-s"]
        return shlex.split(pkg("--cflags", "--libs", "hdf5", "libcurl", "zlib", tcl)) + ["-lm"]
    if not os.getenv("TCL_PREFIX"):
        raise SystemExit("Set TCL_PREFIX to the static Tcl 8.6 installation")
    tcl = Path(os.environ["TCL_PREFIX"])
    aec = Path(subprocess.check_output(["brew", "--prefix", "libaec"], text=True).strip())
    hdf = Path(pkg("--variable=libdir", "hdf5"))
    return [*shlex.split(pkg("--cflags", "hdf5")), f"-I{tcl / 'include'}",
            hdf / "libhdf5.a", aec / "lib" / "libsz.a", aec / "lib" / "libaec.a",
            tcl / "lib" / "libtcl8.6.a", "-framework", "CoreFoundation", "-lpthread",
            "-lz", "-lcurl"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    reader = parser.parse_args().checkout.resolve()
    sources = [reader / name for name in ("cndbplugin.c", "cndb_http.c", "cndb_index.c")]
    native = ROOT / "native"
    WORKER.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORKER.parent) as tmp:
        # Use the reader's own embedded Tcl entry point. Only swap its UI.
        contents = (native / "worker.tcl").read_text(encoding="utf-8")
        (Path(tmp) / "cndb_controls.h").write_text(
            f"static const char cndb_controls[] = {json.dumps(contents)};\n")
        output = Path(tmp) / WORKER.name
        subprocess.run([os.getenv("CC", "cc"), "-O2", "-std=gnu11", "-D_FILE_OFFSET_BITS=64",
                        "-DVMDCNDB_STREAM=1", f"-I{native}", f"-I{tmp}", native / "worker.c",
                        *sources, *flags(), "-o", output], check=True)
        subprocess.run([output], input=b"", check=True)
        os.replace(output, WORKER)
    print(WORKER)


if __name__ == "__main__":
    main()
