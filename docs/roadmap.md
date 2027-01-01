# Byte Glance roadmap
This is the original rebuild plan. It records historical proposals and milestones. See [Project structure](project-structure.md) and [Development](development.md) for the current checkout.

Byte Glance is a free, offline desktop network monitor for Linux, Windows, and macOS. The download website can carry ads. Use one application codebase and build release artifacts on each target OS.

## 1. Start the shared project

- Preserve the legacy implementation in Git history before retiring the two overlay folders. Use the old code as a reference for counters, units, and display preferences.
- Create the `byte-glance` package with Python 3.12 and uv. Add PySide6 and psutil as runtime dependencies and Ruff, pytest, and pytest-qt as development dependencies. Commit the lockfile and expose `uv run byte-glance` as the development entry point.
- Verify a fresh `uv sync --locked`, Qt startup, and counter availability on Windows 11, Ubuntu 24.04 LTS, and Apple Silicon macOS as the initial proposed test targets. Choose the oldest supported macOS version before packaging and verify Linux on Wayland and X11.

## 2. Deliver accurate live rates

- Build a normal Qt window with download and upload readings. Poll with a Qt timer, take consecutive psutil counter snapshots, and divide byte deltas by elapsed monotonic time. Keep widget updates on the GUI thread.
- Rebaseline when counters reset, interfaces disappear, or the machine resumes after suspension. Distinguish missing data from zero traffic and test the first sample, irregular intervals, resets, and unit conversion with a fake clock and counter source.
- Add a single per-user JSON store using Qt standard paths. Validate and merge defaults, write atomically, and load settings from any working directory. Define decimal and binary display units explicitly.
- Check that a regular user can launch, observe rates during a controlled transfer, save settings, and close cleanly on each platform.

## 3. Add desktop controls and monitoring features

- First add interface selection and a bounded live chart. Define aggregate behavior for loopback, virtual adapters, VPNs, and changing interfaces.
- Add the floating overlay after the standard window passes platform checks. Validate drag, opacity, always-on-top, and access to Settings and Quit. Keep the standard window available where overlay features vary by desktop session.
- Add local usage history with SQLite, retention controls, and CSV export. Follow with opt-in autostart and threshold notifications.

## 4. Prepare public releases

- Run lint, tests, and build checks on a GitHub Actions matrix. Package with PyInstaller on each OS and verify the installed application on clean machines. Decide supported architectures with actual build and test coverage.
- Check installer launch, upgrade, uninstall, settings preservation, and offline operation. Set idle CPU and memory targets after measuring the first working build.
- Review distribution licenses and signing requirements before publication. Plan signing and notarization for the macOS download and evaluate signing for Windows installers.
- Publish versioned downloads, platform requirements, and release notes on the website. Keep desktop diagnostics local by default and let users explicitly export them.

Start implementation after explicit approval. The first milestone is a clean scaffold and a working standard window on all three platforms.
