CNDB Trajectory for ChimeraX and PyMOL
=====================================

Explore OpenMiChroM CNDB, multi-group CNDB and text NDB in either viewer.
Both packages contain a standalone worker built from the same
`VMD CNDB reader <https://github.com/contessoto/vmd-cndb-reader>`_
commit in ``reader.lock``. VMD is not required at runtime.

Installation
------------

Download a wheel or plugin ZIP from the
`latest release <https://github.com/contessoto/cndb-viewers/releases/latest>`_.
Choose your operating system and CPU. Keep the PyMOL ZIP intact.
The macOS build targets macOS 15 or newer on Apple Silicon. The Ubuntu 24.04 x86-64 build
requires the system HDF5, curl, Tcl 8.6 and zlib runtime libraries.
These packages are development builds. They are not signed, notarized or
bundled by either host. Use a trusted checkout or verify SHA256SUMS.

* **ChimeraX** — run ``toolshed install /absolute/path/to/package.whl``
  with the actual wheel filename. Restart, then use Tools → Visualization →
  CNDB Trajectory or File → Open. Example command
  ``cndb /data/ENCFF161DID.cndb trajectory replica1_chr21``.
* **PyMOL** — open Plugin → Plugin Manager → Install New Plugin →
  Install from Repository → Add… and paste this URL including the final slash::

    https://raw.githubusercontent.com/contessoto/cndb-viewers/main/pymol_plugin/

  Select the new repository, select only the ZIP matching your platform and
  click Install. This is a custom repository. Add it again if the manager
  forgets the URL. For local installation choose Install from local file
  and select the downloaded plugin ZIP, not the source archive.
  Enable loading at startup. Restart, then choose Plugin → CNDB Trajectory.
  Users with the optional ``cndb_install.py`` installer can choose Plugin →
  CNDB Trajectory - Install or Update to check GitHub and confirm an update.
  The viewer ZIP alone does not install the separate update command.
  Example command
  ``cndb /data/ENCFF161DID.cndb, replica1_chr21``.
  PyMOL's ``cmd.load("sample.ndb", object="chr9", zoom=0)`` keeps the camera
  in place and names the atoms ``chr9`` and the graphics ``chr9_view``.
  PyMOL adjusts invalid or occupied names. Omit ``zoom`` to follow ``auto_zoom``.
  With headless PyMOL, initialize the installed plugin before calling the command.
* Both plugins use the host Qt bindings and NumPy. The command with no
  arguments opens the panel in graphical mode. Headless opening reads a
  single snapshot and requires an explicit group for multi-trajectory sources.

Using the viewer
----------------

1. Browse for a file, paste a direct CNDB URL, or search the bundled NDB
   and ENCODE catalogs. Fetch inspects the selected file. Multiple groups
   require a replica and group choice followed by Open. HTTP streaming
   requires byte ranges. Text NDB is local only.
2. Positions start at zero. ID shows the original frame key. Once playback
   spans the complete range with center-of-mass alignment for multi-frame
   data. Select Original and zero smoothing for raw measurements.
   Equal-weight RMSD fits observed sites before temporal averaging. Use
   smoothing only for time-ordered data. A frame with no visible sites
   is empty. Missing loci never form bonds. The scale is the input scale,
   even when the host labels its axes in angstroms.
3. Smooth shows a sampled B-spline. Tube and Beads show site positions.
   Choose Edit atoms for native representations. Source site numbers start
   at one. Topology changes can rebuild atoms and reset native edits.
   Keep frame leaves a static copy in the scene when opening another model.
4. Tracks map maximum overlapping signals to actual genomic intervals.
   Local BED uses score, peaks use signalValue and bedGraph uses column 4.
   Check assembly and chromosome. Related ENCODE assays can differ in donor
   or treatment. RNA bigWig reports maximum absolute coverage, not gene
   expression. Rank is relative to positive sites of this track and chromosome.
5. Export uses native PNG by default and starts with the graphics window
   aspect ratio. Click View ratio after resizing to match it again. A
   different ratio may crop the scene. ChimeraX uses supersampling and PyMOL
   offers ray tracing. CXS and PSE sessions hold the displayed scene.
   Reopen the source to resume streaming. MP4 needs FFmpeg with H.264.
   Optional Tachyon DAT export writes only the active CNDB geometry with
   an orthographic camera, white background and independent lighting.
   The DAT files exclude native edits and other host objects. They do not
   require Tachyon until rendering. Each contains a suggested command.

Maintaining the two packages
----------------------------

Build from a clean checkout with Python 3.12, Git and a C compiler.
On macOS install Homebrew hdf5, libaec and pkgconf, then run::

    export TCL_PREFIX="$PWD/build/tcl86"
    tools/build_tcl.sh

On Ubuntu install libhdf5-dev, libcurl4-openssl-dev, tcl8.6-dev,
zlib1g-dev and pkg-config. On either system use an isolated Python environment::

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
