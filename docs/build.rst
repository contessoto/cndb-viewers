Building and releasing CNDB Trajectory
======================================

Run these commands from the repository root. The shared worker uses
the `VMD CNDB reader <https://github.com/contessoto/vmd-cndb-reader>`_
commit pinned in ``reader.lock``.

Build from a clean checkout with Python 3.12, Git and a C compiler.
On macOS install Homebrew hdf5, libaec and pkgconf, then run::

    export TCL_PREFIX="$PWD/build/tcl86"
    tools/build_tcl.sh

For the Ubuntu 24.04 release build, install build-essential, curl, ca-certificates,
xz-utils, libhdf5-dev, libaec-dev, libssl-dev, tcl8.6-dev, zlib1g-dev and pkg-config.
Build the pinned libcurl to avoid requiring a separate libcurl runtime::

    export CURL_PREFIX="$PWD/build/linux-curl"
    tools/build_linux_curl.sh

Ubuntu release binaries link HDF5, Tcl, libaec and libcurl statically and
use the system C runtime, OpenSSL, CA certificates and zlib. For local
development with shared libraries, install libcurl4-openssl-dev and omit
CURL_PREFIX.

On Windows x86-64, use MSYS2 UCRT64 with make and the UCRT64 packages
for GCC, CMake, Ninja, HDF5, libaec and zlib. Run ``tools/build_windows.sh``
in the UCRT64 shell. This builds static Tcl and libcurl with Windows
Schannel for HTTPS. Use 64-bit Windows Python with the UCRT64 bin directory
on PATH and ``CC=gcc`` for the build. Remove the UCRT64 directory from PATH
before testing. See ``.github/workflows/build.yml`` for the exact commands.

On all three platforms use an isolated Python environment (use ``python``
on Windows)::

    python3 -m pip install numpy h5py pytest
    python3 tools/build.py
    python3 -m pytest -q

For an existing reader clone, pass ``--checkout ../vmd-cndb-reader`` to
tools/build.py. The build fetches the exact locked commit even if the local
clone has edits.

The ``cndb-5.1`` pin includes the experimental 5.1 decoder and all previous
layouts. To test the two repositories together before the reader commit
is public, use ``--checkout`` as above. The clone must contain that commit.
To try another local reader revision, use a separate
shell with the build dependencies configured::

    export CNDB_PREVIEW_SHA="$(git -C ../vmd-cndb-reader rev-parse HEAD)"
    python3 tools/build.py --checkout ../vmd-cndb-reader
    python3 -m pytest -q
    unset CNDB_PREVIEW_SHA

This local build includes the selected commit ID in both archives and does
not change the repository's ``reader.lock``. Uncommitted native changes are
not included. The preview replaces local files under ``dist/``; do not publish
them. Rebuild without the variable to restore the pinned worker.

Run tests/test_pymol.py with PyMOL's Python via
``python3 -m unittest discover -s tests -p test_pymol.py``. Use
``ChimeraX --nogui --script tests/chimerax_smoke.py --exit`` for the
native ChimeraX model test. For full trajectories, use
``python3 tests/pymol_frames.py model.cndb`` and
``ChimeraX --nogui --script "tests/chimerax_frames.py model.cndb" --exit``.
These compare native objects against the reader. Test both GUIs before distribution.

GitHub Actions builds both packages on main, version tags and pull requests.
A weekly check compares the reader's main branch with reader.lock. When
they differ, it tests a candidate build and outputs the new SHA and packages
without changing the stable pin. A manual preview is also available.
Review the linked diff and update reader.lock to promote a tested revision.
The shared C reader, alignment, track mapping and catalogs follow that
revision. New VMD Tcl controls and host rendering changes require a port
in the shared Qt panel or individual adapters. The source version applies
to untagged builds.
On main and pull requests, CI builds all three platforms, runs the PyMOL and Qt
tests and checks the six installers together. Checks include platform,
version, reader revision, shared files, checksums and the PyMOL repository
index. Run the native ChimeraX tests locally before publishing.

Push a new stable ``vX.Y.Z`` tag on the tested commit. GitHub Actions sets
both plugin versions from the tag in each temporary checkout. It verifies
the six installer versions against that tag and publishes three wheels,
three ZIPs and SHA256SUMS. Creating the release by hand first would
block that step. The PyMOL repository index
points to the latest published release. Existing installations update on
request. Changes to the community installer itself require a separate review.

Upload the new wheels separately through the
`ChimeraX Toolshed <https://cxtoolshed.rbvi.ucsf.edu/submit_app/>`_.
Use the same account for subsequent versions of an approved bundle.
See the `distribution guide <https://chimerax.readthedocs.io/en/latest/writing_bundles.html#distributing-bundles>`_.

The MIT license covers the reader and viewer code. See
``cndb_viewers/licenses`` for bundled library notices.
