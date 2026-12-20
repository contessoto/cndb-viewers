#!/bin/sh
# Tcl's Unix Makefile expects the source and build trees to have no spaces.
set -eu
out=${TCL_PREFIX:?set TCL_PREFIX to an absolute output directory}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
curl -fsSL --retry 3 https://codeload.github.com/tcltk/tcl/tar.gz/refs/tags/core-8-6-16 -o tcl.tar.gz
echo '05c061cca79a17efc61ef7c1cd873227a02a7c1fdc114aa6a4ecdd33ecf167f4  tcl.tar.gz' | shasum -a 256 -c -
tar xzf tcl.tar.gz
cd tcl-core-8-6-16/unix
./configure --disable-shared --enable-threads --prefix="$tmp/runtime"
make -j4 binaries
mkdir -p "$out/include" "$out/lib"
cp libtcl8.6.a "$out/lib/"
cp ../generic/tcl.h ../generic/tclDecls.h ../generic/tclPlatDecls.h "$out/include/"
