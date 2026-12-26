#!/bin/sh
# Check the compositor's CPU geometry without an OpenGL context or an X session.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -f "$tmp/dust"; rmdir "$tmp"' EXIT
cc -std=gnu11 -O2 -Wall -Wextra -Werror -Wno-missing-braces -ffp-contract=off \
    -Ipicom/vendor/lumen/include -Ipicom/vendor/lumen/src \
    -I"$(pkg-config --variable=includedir pixman-1)" $(pkg-config --cflags pixman-1 xcb) \
    tests/lumen_dust_test.c -o "$tmp/dust" -lm
"$tmp/dust"
