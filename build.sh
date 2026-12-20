#!/bin/bash
# Build both macOS filters offline, without modifying the checkout or installing.
set -euo pipefail
repo="$(cd "$(dirname "$0")" && pwd)"
src="$repo/third_party/brlaser"
rev=edf2770c4573973d5b90ce57ec407e675348c196
out="${1:-$repo/build}"

if [[ "$out" == --help || "$out" == -h || $# -gt 1 ]]; then
    echo 'Usage: ./build.sh [output-directory]  (default: build/)'
    exit 0
fi
if [[ ! -f "$src/CMakeLists.txt" ]]; then
    echo 'Initialize brlaser first: git submodule update --init third_party/brlaser' >&2
    exit 1
fi
if [[ "$(git -C "$src" rev-parse HEAD)" != "$rev" ]]; then
    echo "Expected brlaser $rev. Check the submodule revision before patching." >&2
    exit 1
fi
if [[ -e "$out" && ! -f "$out/.lj2405d-build" ]]; then
    echo "Choose a new directory or a previous LJ2405D build directory: $out" >&2
    exit 1
fi

# Build from the pinned tree so uncommitted submodule edits stay untouched.
work="$(mktemp -d "${TMPDIR:-/tmp}/lj2405d-build.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
git -C "$src" archive "$rev" | tar -xf - -C "$work"
(
    cd "$work"
    cmake -S . -B build -DCMAKE_OSX_ARCHITECTURES=arm64
    cmake --build build -j4
    cmake --build build --target brdecode
    ctest --test-dir build --output-on-failure

    mkdir stock trial
    cp build/rastertobrlaser stock/
    cp build/ppd/brl2300d.ppd stock/
    patch -F 0 -p1 < "$repo/research/lj2405d-600dpi.patch"
    clang++ -std=c++11 -arch arm64 -Ibuild src/main.cc src/job.cc src/line.cc src/debug.cc \
        -lcups -o trial/rastertobrlaser

    # The duplex command change and the back-side rotation must be paired.
    grep -Fqx '*cupsBackSide: "Rotated"' stock/brl2300d.ppd
    grep -Fqx '*ImageableArea A4/A4: "8 8 587 826"' stock/brl2300d.ppd
    sed -E -e '/^\*cupsBackSide: "Rotated"$/d' \
        -e '/^\*Resolution 600dpi/s|/HWResolution|/cupsInteger9 2405/HWResolution|' \
        -e '/^\*Resolution /{ / 600dpi\//!d; }' \
        -e '/^\*(PageSize|PageRegion|ImageableArea|PaperDimension) /{ / A4\//!d; }' \
        -e 's|^\*ImageableArea A4/A4: "8 8 587 826"$|*ImageableArea A4/A4: "12 12 583 830"|' \
        stock/brl2300d.ppd > trial/lj2405d.ppd
    grep -Fqx '*ImageableArea A4/A4: "12 12 583 830"' trial/lj2405d.ppd
    if grep -q '^\*cupsBackSide:' trial/lj2405d.ppd; then exit 1; fi
    cupstestppd -I filters stock/brl2300d.ppd trial/lj2405d.ppd
    for binary in build/brdecode stock/rastertobrlaser trial/rastertobrlaser; do
        lipo -verify_arch arm64 "$binary"
        file "$binary"
    done
)

mkdir -p "$out/stock" "$out/trial"
cp "$work/stock/"* "$out/stock/"
cp "$work/trial/"* "$out/trial/"
cp "$work/build/brdecode" "$out/"
printf '%s\n' "$rev" > "$out/.lj2405d-build"
echo "Built stock and trial filters in $out. Nothing installed or printed."
