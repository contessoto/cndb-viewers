#!/usr/bin/env bash
# Run inside the MSYS2 UCRT64 shell. Only the static libraries and headers
# are needed by the subsequent Windows Python build.
set -euo pipefail
test "$MSYSTEM" = UCRT64
out="$PWD/build/windows"
mkdir -p "$out"/{include,lib}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
curl -fsSL --retry 3 https://codeload.github.com/tcltk/tcl/tar.gz/refs/tags/core-8-6-16 -o tcl.tar.gz
echo '05c061cca79a17efc61ef7c1cd873227a02a7c1fdc114aa6a4ecdd33ecf167f4  tcl.tar.gz' | sha256sum -c -
tar xzf tcl.tar.gz
(
    cd tcl-core-8-6-16/win
    ./configure --disable-shared --enable-threads --enable-64bit
    make -j4 libtcl86.a
    cp libtcl86.a "$out/lib/"
    cp ../generic/{tcl.h,tclDecls.h,tclPlatDecls.h} "$out/include/"
)

# Use Windows TLS and the OS certificate store.
curl -fsSL --retry 3 https://curl.se/download/curl-8.24.0.tar.xz -o curl.tar.xz
echo 'fc2186817a3966cc99567da5d7284bcd5ed0538d654a634f666ebeeeebe4b174  curl.tar.xz' | sha256sum -c -
tar xf curl.tar.xz
cmake -S curl-8.24.0 -B curl-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF -DBUILD_STATIC_LIBS=ON -DBUILD_CURL_EXE=OFF -DBUILD_TESTING=OFF \
    -DCURL_USE_SCHANNEL=ON -DCURL_USE_OPENSSL=OFF -DHTTP_ONLY=ON -DCURL_USE_LIBPSL=OFF \
    -DCURL_USE_LIBSSH2=OFF -DUSE_NGHTTP2=OFF -DCURL_BROTLI=OFF -DCURL_ZSTD=OFF \
    -DUSE_LIBIDN2=OFF -DUSE_WIN32_IDN=ON -DCURL_ZLIB=OFF -DCURL_USE_GSSAPI=OFF
cmake --build curl-build --target libcurl_static --parallel 4
cp curl-build/lib/libcurl.a "$out/lib/"
cp -R curl-8.24.0/include/curl "$out/include/"
