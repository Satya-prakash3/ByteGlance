# Byte Glance

Byte Glance is a compact desktop overlay for download and upload speeds. Open **Traffic history** from the tray icon or the overlay’s right-click menu to see the last five minutes of activity and reset the current session’s totals.

## Install on Kali

From the directory containing the package, run:

```sh
sudo apt install ./byte-glance_0.1.0_amd64.deb
```

Open **Byte Glance** from the application menu. Use **Launch at login** in Settings to start it automatically. This build requires amd64 and glibc 2.43 or later.

## Build the package

On a Debian-based Linux system with `dpkg-deb`, `objdump`, and the project’s Python environment:

```sh
uv sync --locked --group packaging
./packaging/linux/build-deb.sh
```

The package is written to `dist/`. Build on the oldest target system you intend to support because the bundle includes native libraries from the build environment.

## Build for Windows

On 64-bit Windows with uv installed, run:

```powershell
uv sync --locked --group packaging
uv run --locked --no-sync python packaging/windows/build-exe.py
```

Run `dist/ByteGlance.exe` directly. It bundles Python and Qt.
