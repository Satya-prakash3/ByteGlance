#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
python=${BYTE_GLANCE_PYTHON:-"$root/.venv/bin/python"}
output=${1:-"$root/dist"}
mkdir -p -- "$output"
output=$(cd -- "$output" && pwd)
version=$("$python" -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
maintainer=$("$python" -c 'import tomllib; author = tomllib.load(open("pyproject.toml", "rb"))["project"]["authors"][0]; print("{} <{}>".format(author["name"], author["email"]))')
architecture=$(dpkg --print-architecture)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

cat > "$work/launcher.py" <<'PY'
from byte_glance import main

if __name__ == "__main__":
    raise SystemExit(main())
PY

"$python" -m PyInstaller --noconfirm --onedir --name byte-glance \
    --workpath "$work/build" --distpath "$work/frozen" --specpath "$work" \
    --add-data "$root/src/byte_glance/assets:byte_glance/assets" \
    --paths "$root/src" "$work/launcher.py"

package="$work/package"
install -d "$package/DEBIAN" "$package/usr/bin" "$package/usr/lib"
cp -a "$work/frozen/byte-glance" "$package/usr/lib/"
ln -s ../lib/byte-glance/byte-glance "$package/usr/bin/byte-glance"
install -Dm644 packaging/linux/byte-glance.desktop \
    "$package/usr/share/applications/byte-glance.desktop"
install -Dm644 src/byte_glance/assets/byte-glance.png "$package/usr/share/pixmaps/byte-glance.png"

# Use imported glibc versions from the native launcher and every bundled ELF library.
glibc=$(
    find "$package/usr/lib" -type f \( -name 'byte-glance' -o -name '*.so' -o -name '*.so.*' \) \
        -exec objdump -T {} + 2>/dev/null |
        awk '/\*UND\*/ && match($0, /GLIBC_[0-9]+\.[0-9]+(\.[0-9]+)?/) {print substr($0, RSTART+6, RLENGTH-6)}' |
        sort -V | tail -n 1
)
: "${glibc:?Could not determine the bundled binaries’ minimum glibc version}"

cat > "$package/DEBIAN/control" <<EOF_CONTROL
Package: byte-glance
Version: $version
Architecture: $architecture
Section: net
Priority: optional
Maintainer: $maintainer
Depends: libc6 (>= $glibc), libdbus-1-3, libegl1, libfontconfig1, libgl1, libglib2.0-0t64 | libglib2.0-0, libwayland-client0, libwayland-cursor0, libx11-6, libx11-xcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-randr0, libxcb-xfixes0, libxcb-xkb1, libxkbcommon0, libxkbcommon-x11-0
Installed-Size: $(du -sk "$package/usr" | cut -f1)
Description: Compact desktop network speed monitor
 Displays download and upload rates and provides recent traffic history
 and session totals.
EOF_CONTROL

filename="byte-glance_${version}_${architecture}.deb"
dpkg-deb --root-owner-group --build "$package" "$work/$filename"
mv -- "$work/$filename" "$output/$filename"
printf '%s\n' "$output/$filename"
