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
CURL_PREFIX. On either system use an isolated Python environment::

    python3 -m pip install numpy h5py pytest
    python3 tools/build.py
    python3 -m pytest -q

For an existing reader clone, pass ``--checkout ../vmd-cndb-reader`` to
tools/build.py. The build fetches the exact locked commit even if the local
clone has edits. Run tests/test_pymol.py with PyMOL's Python via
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
in the shared Qt panel or individual adapters. Increment the plugin version
in both the package and PyMOL metadata before tagging a new distribution.
On main and pull requests, CI builds both platforms, runs the PyMOL and Qt
tests and checks the four installers together. Checks include platform,
version, reader revision, shared files, checksums and the PyMOL repository
index. Run the native ChimeraX tests locally before publishing.

Push a matching ``vX.Y.Z`` tag on the tested commit. The workflow creates
the GitHub release with both wheels, both ZIPs and SHA256SUMS. Creating the
release by hand first would block that step. The PyMOL repository index
points to the latest published release. Existing installations update on
request. Changes to the community installer itself require a separate review.

Upload the new wheels separately through the
`ChimeraX Toolshed <https://cxtoolshed.rbvi.ucsf.edu/submit_app/>`_.
Use the same account for subsequent versions of an approved bundle.
See the `distribution guide <https://chimerax.readthedocs.io/en/latest/writing_bundles.html#distributing-bundles>`_.

The MIT license covers the reader and viewer code. See
``cndb_viewers/licenses`` for bundled library notices.
