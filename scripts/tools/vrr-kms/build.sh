#!/bin/sh
# Build vrr-kms for the tablet (aarch64, musl, dynamic libdrm) in an Alpine
# container; output: out/vrr-kms. Copy it to the tablet's /var/tmp.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../../.." && pwd)/out
mkdir -p "$out"
docker run --rm --platform linux/arm64 -v "$here:/src:ro" -v "$out:/out" alpine:latest sh -c '
    apk add --no-cache build-base libdrm-dev linux-headers >/dev/null &&
    gcc -O2 -Wall -Wextra -Wno-unused-parameter -o /out/vrr-kms /src/vrr-kms.c $(pkg-config --cflags --libs libdrm)'
ls -l "$out/vrr-kms"
