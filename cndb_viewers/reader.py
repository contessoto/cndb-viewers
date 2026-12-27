"""One isolated, persistent native CNDB session per reader instance."""
import base64
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading

import numpy as np

_WORKER = Path(__file__).resolve().parent / "bin" / ("cndb-worker.exe" if os.name == "nt" else "cndb-worker")


def _launch():
    if not _WORKER.is_file():
        raise FileNotFoundError("CNDB worker is missing. Build the reader before packaging.")
    env = os.environ.copy()
    # Keep host ABI settings and VMD shell overrides out of this reader.
    for key in ("TCL_LIBRARY", "TCLLIBPATH", "DYLD_LIBRARY_PATH", "LD_LIBRARY_PATH",
                "VMDCNDB_SCALE", "VMDCNDB_OBSERVED_FRAME", "VMDCNDB_TRAJECTORY"):
        env.pop(key, None)
    env["HDF5_PLUGIN_PRELOAD"] = "::"

    def run(path):
        return subprocess.Popen([str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    if os.name == "nt" or os.access(_WORKER, os.X_OK):
        return run(_WORKER), None
    # PyMOL's ZIP installer drops executable bits. The OS may still be
    # validating the executable after Popen returns, especially on macOS.
    # Keep its path alive until the child has exited.
    folder = tempfile.TemporaryDirectory(prefix="cndb-")
    try:
        path = Path(folder.name) / _WORKER.name
        shutil.copyfile(_WORKER, path)
        path.chmod(0o700)
        return run(path), folder
    except BaseException:
        folder.cleanup()
        raise


def _read(pipe, count):
    data = pipe.read(count)
    if len(data) != count:
        raise EOFError("CNDB worker stopped unexpectedly. Check the installed platform build.")
    return data


def _number(pipe):
    return struct.unpack("<i", _read(pipe, 4))[0]


def read_frame(path, trajectory="", *, position=0):
    """Return a single unaligned viewer frame plus its original ID and bead metadata.

    Position is a zero-based slider position, not the frame ID stored in the
    file. Keep all sites in source order. The renderer uses a finite centroid
    for hidden sites; analysis callers must see missing values instead.
    """
    if isinstance(position, (bool, np.bool_)) or not isinstance(position, (int, np.integer)):
        raise TypeError("position must be a zero-based integer")
    with Reader() as reader:
        info = reader.open(str(path), trajectory)
        if not 0 <= position < info["frames"]:
            raise IndexError("CNDB frame position out of range")
        frame = reader.frame(int(position))
        frame["xyz"][~frame["observed"]] = np.nan
        return {**info, **frame, "transfer": reader.stats()}


class Reader:
    """Keeps the native byte-range and smoothing caches alive between seeks."""

    def __init__(self):
        self._process, self._folder = _launch()
        self._lock = threading.Lock()

    def _call(self, *args):
        fields = [str(value).encode("utf-8") for value in args]
        if any(b"\0" in value for value in fields):
            raise ValueError("Unexpected NUL in CNDB request")
        query = b"\t".join(map(base64.b64encode, fields)) + b"\n"
        with self._lock:
            worker = self._process
            if worker is None or worker.poll() is not None:
                raise RuntimeError("The CNDB reader has been closed.")
            worker.stdin.write(query)
            worker.stdin.flush()
            count = _number(worker.stdout)
            reply = []
            for _ in range(abs(count)):
                length = _number(worker.stdout)
                if length < 0:
                    raise ValueError("Invalid CNDB response length")
                reply.append(_read(worker.stdout, length))
        if count == -1:
            raise ValueError(reply[0].decode("utf-8", errors="replace"))
        return reply

    def inspect(self, path):
        return [name.decode() for name in self._call("inspect", path)]

    def open(self, path, trajectory=""):
        """Open a trajectory and return its structure and native format metadata.

        Older reader builds report None for the version and index status.
        Frame positions are zero-based; frame() returns the original ID.
        """
        frames, types, chains, genomic, version, indexed = self._call("open", path, trajectory)
        return {
            "frames": int(frames),
            "format_version": version.decode() or None,
            "indexed": bool(int(indexed)) if indexed else None,
            "types": tuple(types.decode().split("\0")),
            "chains": tuple(chains.decode().split("\0")),
            "genomic": np.frombuffer(genomic, "<i8").reshape(-1, 2) if genomic else None,
        }

    def frame(self, pos, radius=0, alignment="Original", ref=0):
        key, values, links = self._call("frame", pos, radius, alignment, ref)
        rows = np.frombuffer(values, "<f4").reshape(-1, 4)
        return {
            "id": key.decode(),
            "xyz": rows[:, :3].copy(),
            "observed": rows[:, 3].astype(bool),
            "links": np.frombuffer(links, dtype=bool).copy(),
        }

    def track(self, path, chr, format, size=0):
        levels, signals = self._call("track", path, chr, format, int(size))
        return {"levels": np.frombuffer(levels, "u1"), "signals": np.frombuffer(signals, "<f8")}

    def stats(self):
        return dict(zip(("requests", "bytes", "size"), map(int, self._call("stats"))))

    def close(self):
        worker, self._process = self._process, None
        if worker is None:
            return
        if not self._lock.acquire(blocking=False):
            # Do not leave a long remote request running after the panel closes.
            worker.kill()
            self._lock.acquire()
        try:
            worker.stdin.close()
            try:
                worker.wait(timeout=1)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()
            worker.stdout.close()
        finally:
            self._lock.release()
            if self._folder is not None:
                self._folder.cleanup()
                self._folder = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
