CNDB Trajectory
===============

Open **CNDB** trajectories and **NDB** structures in ChimeraX or PyMOL.
Play frames, color chromatin by compartment and compare genomic tracks.
Each plugin includes the reader. No VMD installation is needed.

ChimeraX
--------

1. In ChimeraX 1.13, enter ``toolshed install ChimeraX-CNDB`` in the command line.
   You can also find `CNDB in the Toolshed <https://cxtoolshed.rbvi.ucsf.edu/apps/chimeraxcndb>`_.
2. Restart ChimeraX. Choose **File → Open** and select a ``.cndb`` or ``.ndb`` file.

If your version cannot find the bundle, use the `local wheel instructions <docs/guide.rst#install-from-a-file>`_.

PyMOL
-----

1. Download the plugin ZIP for `macOS <https://github.com/contessoto/cndb-viewers/releases/latest/download/cndb_viewer-macos-arm64.zip>`_
   or `Linux <https://github.com/contessoto/cndb-viewers/releases/latest/download/cndb_viewer-linux-x86_64.zip>`_. Leave it zipped.
2. In **Plugin → Plugin Manager → Install New Plugin**, select **Install from local file** and choose the ZIP.
3. Restart PyMOL and choose **Plugin → CNDB Trajectory**.

Both viewers support **macOS 15+ on Apple Silicon** and **Ubuntu 24.04 on x86-64**.

Try it
------

`Download chromosome 21 <https://ndb.rice.edu/d/Mello_etal_2026_GM12878_500-frames/GM12878-chr21-500-frames.cndb>`_
(GM12878, 500 frames, 5.8 MiB). Open the file and press **Play**.

.. image:: docs/chimerax.png
   :alt: Chromosome 21 at frame 208 in ChimeraX, with the CNDB playback and style controls

`User guide <docs/guide.rst>`_ · `Releases <https://github.com/contessoto/cndb-viewers/releases>`_ · `Build and test <docs/build.rst>`_ · `MIT license <LICENSE>`_
