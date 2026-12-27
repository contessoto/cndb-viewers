CNDB Trajectory
===============

Open **CNDB** trajectories and **NDB** structures in ChimeraX or PyMOL.
Play frames, color chromatin by compartment and compare genomic tracks.
Each plugin includes the reader. No VMD installation is needed.

**CNDB 5.0 and experimental 5.1:** `Build both plugins <docs/build.rst>`_
from this branch. The published 0.1.3 installers below predate native CNDB 5.
The `development reader <docs/guide.rst#cndb-layouts-and-remote-files>`_
recognizes the file automatically, whether opened locally or by URL.
In PyMOL, `cndb_xyz <docs/guide.rst#get-xyz-in-pymol>`_ returns the original
bead order without changing the scene.

ChimeraX
--------

1. In ChimeraX 1.13, choose **Tools → More Tools…** and search for
   `CNDB <https://cxtoolshed.rbvi.ucsf.edu/apps/chimeraxcndb>`_.
2. Click **Install** (or **Upgrade**) and restart ChimeraX.
3. Choose **File → Open** and select a ``.cndb`` or ``.ndb`` file.

`Command line and manual installation <docs/guide.rst#install-from-a-file>`_

PyMOL
-----

1. Download the plugin ZIP for `Windows <https://github.com/contessoto/cndb-viewers/releases/latest/download/cndb_viewer-windows-x86_64.zip>`_,
   `macOS <https://github.com/contessoto/cndb-viewers/releases/latest/download/cndb_viewer-macos-arm64.zip>`_,
   or `Linux <https://github.com/contessoto/cndb-viewers/releases/latest/download/cndb_viewer-linux-x86_64.zip>`_. Leave it zipped.
2. In **Plugin → Plugin Manager → Install New Plugin**, select **Install from local file** and choose the ZIP.
3. Restart PyMOL and choose **Plugin → CNDB Trajectory**.

Both viewers support **Windows x86-64**, **macOS 15+ on Apple Silicon** and **Ubuntu 24.04 x86-64**.

Try it
------

`Download chromosome 21 <https://ndb.rice.edu/d/Mello_etal_2026_GM12878_500-frames/GM12878-chr21-500-frames.cndb>`_
(GM12878, 500 frames, 5.8 MiB). Open the file and press **Play**.

.. image:: docs/chimerax.png
   :alt: Chromosome 21 at frame 208 in ChimeraX, with the CNDB playback and style controls

`User guide <docs/guide.rst>`_ · `Releases <https://github.com/contessoto/cndb-viewers/releases>`_ · `Build and test <docs/build.rst>`_ · `MIT license <LICENSE>`_
