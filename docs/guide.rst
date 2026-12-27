CNDB Trajectory user guide
==========================

`Quick installation <../README.rst>`_ · `Example trajectory <https://ndb.rice.edu/d/Mello_etal_2026_GM12878_500-frames/GM12878-chr21-500-frames.cndb>`_

Install from a file
-------------------

In ChimeraX 1.13, run ``toolshed install ChimeraX-CNDB`` if your catalog
is up to date. If it lists an older version, choose **Tools → More Tools…**,
search for **CNDB** and click **Install** or **Upgrade**. When opening an
unrecognized CNDB file, you may also see **Install the CNDB bundle** in the Log.

To install from a local file, download one **.whl** from the
`latest release <https://github.com/contessoto/cndb-viewers/releases/latest>`_.
Choose ``win_amd64`` for Windows on Intel or AMD 64-bit processors,
``macosx_15_0_arm64`` for macOS 15+ on Apple Silicon, or
``linux_x86_64`` for Ubuntu 24.04 on Intel or AMD.
Keep the original filename. In the ChimeraX command line, enter
``toolshed install browse`` and choose the file, or replace the example path below
with the path to your download::

    toolshed install "/path/to/downloaded_file.whl"

Restart ChimeraX, then use **File → Open** or **Tools → Visualization → CNDB Trajectory**.
If you installed 0.1.1, you can install the newer wheel the same way.
For later updates, check **Tools → Utilities → Updates**. Older ChimeraX catalogs
may omit platform-specific packages. The GitHub wheel also works with ChimeraX Daily 1.11
on Apple Silicon.

For PyMOL use the platform ZIP from the release. The source archives are for developers.
These community builds are unsigned. For either host, verify the download
against the release's SHA256SUMS if needed.

PyMOL repository and updates
----------------------------

In **Plugin → Plugin Manager → Install New Plugin → Install from Repository → Add**
paste the following URL, including the final slash::

    https://raw.githubusercontent.com/contessoto/cndb-viewers/main/pymol_plugin/

Select the new repository, select only the ZIP matching your platform and
click Install. If the manager forgets this custom URL, add it again.
For local installation choose Install from local file and select the plugin ZIP.
Enable loading at startup. Restart, then choose Plugin → CNDB Trajectory.
Users with the optional ``cndb_install.py`` installer can choose Plugin →
CNDB Trajectory - Install or Update to check GitHub and confirm an update.
The viewer ZIP alone does not install the separate update command.

Commands
--------

In ChimeraX, run ``cndb /data/ENCFF161DID.cndb trajectory replica1_chr21``.
In PyMOL, run ``cndb /data/ENCFF161DID.cndb, replica1_chr21``.
In either GUI, ``cndb`` alone opens the panel. In headless mode, specify
a group for multi-trajectory files. The viewer loads one snapshot.
Initialize the installed PyMOL plugin before calling its command in headless mode.

PyMOL's ``cmd.load("sample.ndb", object="chr9", zoom=0)`` keeps the camera
in place and names the atoms ``chr9`` and the graphics ``chr9_view``.
PyMOL adjusts invalid or occupied names. Omit ``zoom`` to follow ``auto_zoom``.

CNDB layouts and remote files
-----------------------------

The `development build <build.rst>`_ with the new native reader recognizes
unversioned trajectories, classic and indexed CNDB, the compact index in
CNDB 2.1, packed CNDB 3.0, contiguous 4.0 (including Fast Start),
hybrid 4.1, native 5.0 and experimental 5.1. The two plugins share this
reader. For 5.1, the reader decodes only the requested frames, including
trajectories stored with the 5.0 codec in a mixed archive.
Look at the status line after opening a file: the format version
and the presence of an auxiliary index are separate. A CNDB 3.0 trajectory
can seek by frame ID without an auxiliary index. Older release builds do
not read the packed or native layouts. The development build is not the
published 0.1.3 installer. Choose a local file or a URL as before; no
version selector or separate index file is needed.

Get XYZ in PyMOL
----------------

From PyMOL's Python console, read a snapshot without loading or changing
any molecular objects::

    from cndb_viewer import cndb_xyz
    xyz = cndb_xyz("run_0.cndb")
    frame = cndb_xyz("run_0.cndb", position=0, return_info=True)
    print(frame["id"], frame["types"][:5], xyz.shape)
    intervals = frame["genomic"]

Use a direct URL in place of the path. For a collection, pass the name,
for example ``cndb_xyz(url, "replica1_chr21", position=0)``.
``position`` counts from zero in the viewer. The original frame ID can be
different. The returned float32 array has one row per bead in source order.
Absent beads are NaN triplets; no alignment, smoothing or scaling is
applied. If the file has no exact genomic intervals, ``genomic`` is None.
For full file precision and analysis by stored frame ID, use
`OpenMiChroM CndbTools <https://github.com/junioreif/OpenMiChroM/blob/cndb-5.1/docs/source/Reference/cndb_stream.rst>`_.

Stream a remote file
--------------------

For a remote file, paste a public HTTPS link in the source field and
choose **Inspect**. The development reader also tries to resolve standard
public Dropbox, Google Drive and OneDrive file links. An S3 bucket is not
required. The final server must return binary CNDB data in response to
byte-range requests (HTTP 206). A link that opens a login page, requires
download confirmation or returns the complete file is not a streaming
endpoint. The plugins do not use browser cookies or sign in to cloud
accounts. In that case, download the file yourself and open it locally.

Using the viewer
----------------

1. Browse for a file, paste a direct CNDB URL, or search the bundled NDB
   and ENCODE catalogs. **Fetch** inspects a catalog entry. Multiple groups
   require a replica and group choice followed by Open. HTTP streaming
   requires byte ranges. If a remote file fails a certificate or range check,
   open a trusted local copy. Text NDB is local only.
2. Positions start at zero. ID shows the original frame key. The Once setting
   plays the complete range with center-of-mass alignment for multi-frame
   data. Select Original and zero smoothing for raw measurements.
   When two frames share no observed sites, Center of mass aligns the
   two observed centroids. Equal-weight RMSD requires common sites. Both fits
   precede temporal averaging and leave the source file unchanged. Use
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

Example
-------

.. image:: beads.png
   :alt: Beads colored by the subtype annotation in the chromosome 21 model
   :width: 520px

The icon and screenshots show the GM12878 chromosome 21 model from the
`Nucleome Data Bank <https://ndb.rice.edu/>`_, frame 208 (ID 20801).
The smooth tube uses the site index gradient. The beads show the subtype
labels from the same file. The model contains 964 sites.

Reader credits
--------------

Both plugins use the
`VMD CNDB reader <https://github.com/contessoto/vmd-cndb-reader>`_,
based on work by Diego Barreto Gomes, Angel Mendieta and the
vmd-michrom-cndb contributors. The reader uses Tcl, libcurl and zlib.
For HDF5 files it supports Jim Robinson's index convention. The native
`CNDB 5 layout <https://github.com/junioreif/OpenMiChroM/blob/cndb-next/docs/source/Reference/cndb_archive_layout.rst>`_
uses its own directory and does not require HDF5 to decode coordinates.
