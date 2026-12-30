# Byte Glance

Byte Glance is a compact desktop overlay for download and upload speeds. Open **Traffic history** from the tray icon or the overlay’s right-click menu to see up to one hour of network, CPU, memory, and disk activity for the current session.

## Development

Run the app with `uv run byte-glance` or `uv run python -m byte_glance`.

- `src/byte_glance/__init__.py` exposes the release version, codename, and launcher.
- `src/byte_glance/app.py` starts Qt and creates the monitor window.
- `src/byte_glance/monitoring/` owns Qt-independent network and system sampling.
- `src/byte_glance/ui/` contains the overlay, Traffic History dialog, and chart rendering.
- `src/byte_glance/assets/` holds the logo and other runtime images.
- `src/byte_glance/autostart.py` manages the Linux launch-at-login entry.

When preparing a release, keep `__version__` and the project version in `pyproject.toml` in sync.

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
