# Build Byte Glance

Run these commands from the repository root. Update the release metadata first when preparing a new version. See [Releases](releases.md).

## Build a Debian package

On a Debian-based Linux system with `dpkg-deb`, `objdump`, and the project’s Python environment:

```sh
uv sync --locked --group packaging
./packaging/linux/build-deb.sh
```

The package is written to `dist/`. Build on the oldest target system you intend to support because the bundle includes native libraries from the build environment.

## Build Windows packages from Linux

Use x64 Wine with Windows ICU support and the native NSIS `makensis` compiler,
plus `uv`, `curl`, and the project's Linux Python environment. Run `uv sync --locked --group packaging` before building. The Wine 10
build shipped on this machine lacks `icuuc.dll`, which the pinned PySide6
requires. Wine 12 was tested.

```sh
# Run once to prepare the locked Windows Python dependencies.
./packaging/windows/prepare-on-linux.sh "$PWD/.windows-toolchain"
./packaging/windows/build-on-linux.sh
```

The script prefers a local Wine at `.windows-toolchain/wine/bin/wine` and local
NSIS at `.windows-toolchain/nsis/usr/bin/makensis`, with data in
`.windows-toolchain/nsis/usr/share/nsis`. Otherwise it searches `PATH`. Set
`BYTE_GLANCE_WINE` or `MAKENSIS` to select a different installation. It verifies
that Windows Python can import Qt before starting the build. If switching
between Wine versions while a build prefix is still in use, select a separate
prefix with `WINEPREFIX`.

The output is `dist/ByteGlance.exe` and
`dist/ByteGlance-Setup-0.2.0-x64.exe`. Build the Linux package separately with
`./packaging/linux/build-deb.sh`.

### Build on native Windows

With uv and NSIS installed, close any running build before replacing its output.

```powershell
uv sync --locked --group packaging
uv run --locked --no-sync python packaging/windows/build-exe.py --both
uv run --locked --no-sync python packaging/windows/build-installer.py dist/ByteGlance
```

### Publisher trust

Local builds are unsigned unless you sign them separately. For public releases,
use an Authenticode code-signing identity that Windows trusts. Sign and timestamp
the portable executable and the installer payload executable before compiling
the installer, then sign and timestamp the final installer. Use the same publisher
identity across releases. New releases can still show a SmartScreen warning while
reputation builds. [Microsoft SmartScreen guidance](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)
