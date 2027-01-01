#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
toolchain="$root/.windows-toolchain"
windows_python=${BYTE_GLANCE_WINDOWS_PYTHON:-"$toolchain/python/python.exe"}
host_python=${BYTE_GLANCE_HOST_PYTHON:-"$root/.venv/bin/python"}
wine_runner=${BYTE_GLANCE_WINE:-}
if [[ -z "$wine_runner" ]]; then
    if [[ -x "$toolchain/wine/bin/wine" ]]; then
        wine_runner="$toolchain/wine/bin/wine"
    else
        wine_runner=wine
    fi
fi
if ! wine_runner=$(command -v -- "$wine_runner"); then
    printf '%s\n' "Wine was not found. Set BYTE_GLANCE_WINE to a compatible Wine launcher." >&2
    exit 1
fi
if [[ ! -f "$windows_python" ]]; then
    printf 'Windows Python was not found at %s. Run packaging/windows/prepare-on-linux.sh first.\n' "$windows_python" >&2
    exit 1
fi
if [[ ! -x "$host_python" ]]; then
    printf 'Linux Python was not found at %s. Set BYTE_GLANCE_HOST_PYTHON or create the project environment.\n' "$host_python" >&2
    exit 1
fi

# Use the selected installation's wineserver and helpers.
export PATH="$(cd -- "$(dirname -- "$wine_runner")" && pwd):$PATH"
if [[ -z "${WINEPREFIX:-}" ]]; then
    mkdir -p -- "$toolchain"
    WINEPREFIX="$toolchain/wine-prefix"
fi
export WINEPREFIX
export WINEDEBUG=${WINEDEBUG:--all}
wine_version=$("$wine_runner" --version)
if ! qt_probe=$("$wine_runner" "$windows_python" -c 'from PySide6.QtCore import qVersion; print("Qt version:", qVersion())' 2>&1); then
    printf 'Qt could not load under %s using %s.\n%s\n' "$wine_version" "$wine_runner" "$qt_probe" >&2
    printf '%s\n' 'Qt 6.12 needs Windows ICU support. Use a compatible Wine installation (Wine 12 was tested) and set BYTE_GLANCE_WINE to its launcher.' >&2
    printf '%s\n' 'If the prefix is still running under another Wine version, use a separate WINEPREFIX for this build.' >&2
    exit 1
fi
qt_version=$(printf '%s\n' "$qt_probe" | tr -d '\r' | sed -n 's/^Qt version: //p')
printf 'Building with %s and Qt %s\n' "$wine_version" "$qt_version"

if [[ -z "${MAKENSIS:-}" ]]; then
    if [[ -x "$toolchain/nsis/usr/bin/makensis" ]]; then
        export MAKENSIS="$toolchain/nsis/usr/bin/makensis"
        export NSISDIR=${NSISDIR:-"$toolchain/nsis/usr/share/nsis"}
    else
        export MAKENSIS=makensis
    fi
fi
if ! command -v -- "$MAKENSIS" >/dev/null; then
    printf '%s\n' "NSIS was not found. Install makensis or set MAKENSIS to its absolute path." >&2
    exit 1
fi

output=${1:-"$root/dist"}
mkdir -p -- "$output"
output=$(cd -- "$output" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# Windows Python and PyInstaller run under Wine. NSIS runs natively on Linux.
windows_builder=$("$wine_runner" winepath.exe -w "$root/packaging/windows/build-exe.py" | tr -d '\r')
windows_output=$("$wine_runner" winepath.exe -w "$work" | tr -d '\r')
"$wine_runner" "$windows_python" "$windows_builder" --output "$windows_output" --both
"$host_python" "$root/packaging/windows/build-installer.py" "$work/ByteGlance" \
    --output "$work/ByteGlance-Setup-$("$host_python" -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1],"rb"))["project"]["version"])' "$root/pyproject.toml")-x64.exe"
mv -- "$work"/ByteGlance*.exe "$output/"
