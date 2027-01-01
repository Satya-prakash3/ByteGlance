#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$root"
destination=${1:?Pass a directory for the Windows Python build toolchain}
mkdir -p -- "$destination"
destination=$(cd -- "$destination" && pwd)
if [[ -e "$destination/python" ]]; then
    printf '%s\n' "A Python runtime already exists in $destination; use a fresh toolchain directory." >&2
    exit 1
fi
work=$(mktemp -d -- "$destination/.prepare.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
version=$(<.python-version)
runtime_url=$(uv python list --all-platforms --only-downloads --show-urls "$version" |
    awk -v runtime="cpython-$version-windows-x86_64-none" '$1 == runtime { print $2 }')
: "${runtime_url:?No x64 Windows download found for the pinned Python version}"
curl --fail --location --proto '=https' --proto-redir '=https' --retry 2 \
    "$runtime_url" -o "$work/python.tar.gz"
tar -xf "$work/python.tar.gz" -C "$work"
uv export --locked --no-dev --group packaging --no-emit-project --no-header \
    --output-file "$work/requirements.txt" >/dev/null
uv pip install --python-platform x86_64-pc-windows-msvc --python-version "$version" \
    --target "$work/python/Lib/site-packages" --require-hashes --only-binary :all: \
    -r "$work/requirements.txt"
mv -- "$work/python" "$destination/python"
printf '%s\n' "$destination/python/python.exe"
