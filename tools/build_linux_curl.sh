#!/bin/sh
# Link the worker to the system's OpenSSL and CA bundle but not a specific
# libcurl runtime. Avoid optional libraries from the CI runner's environment.
set -eu
out=${CURL_PREFIX:?set CURL_PREFIX to an absolute output directory}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
version=8.24.0
curl -fsSL --retry 3 "https://curl.se/download/curl-$version.tar.xz" -o curl.tar.xz
echo 'fc2186817a3966cc99567da5d7284bcd5ed0538d654a634f666ebeeeebe4b174  curl.tar.xz' | sha256sum -c -
tar xf curl.tar.xz
cd "curl-$version"
./configure --disable-shared --enable-static --with-openssl \
    --with-ca-bundle=/etc/ssl/certs/ca-certificates.crt \
    --disable-docs --disable-manual --disable-ldap --disable-ldaps \
    --without-brotli --without-zstd --without-nghttp2 --without-libidn2 \
    --without-libpsl --without-libssh2 --without-libssh --without-gssapi
make -C lib -j4
mkdir -p "$out/lib" "$out/include"
cp lib/.libs/libcurl.a "$out/lib/"
cp -R include/curl "$out/include/"
