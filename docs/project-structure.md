# Project structure

| Path | Responsibility |
| --- | --- |
| `pyproject.toml`, `.python-version`, `uv.lock` | Package and release metadata, Python pin, and resolved dependencies. |
| `src/byte_glance/__init__.py`, `__main__.py`, `app.py` | CLI and module entry points, Qt startup, and per-user QSettings. |
| `src/byte_glance/monitoring/` | Network sampling, resource use, processes, applications, battery, and device details. |
| `src/byte_glance/ui/` | Overlay, history, charts, Info tab, themes, and platform-specific presentation. |
| `src/byte_glance/autostart.py` | Launch at login integration for Linux and Windows. |
| `src/byte_glance/assets/` | Bundled artwork. |
| `src/byte_glance/_release.py` | Generated version and codename used by the app. |
| `packaging/` | Release metadata generator, Linux Debian build, and Windows PyInstaller and NSIS build scripts. |
| `tests/` | Sampler, monitoring, and Qt behavior checks. |
| `.github/workflows/ci.yml` | Linux and Windows CI for metadata, lint, and tests. |

The launcher starts Qt and constructs the monitor window with a network sampler and QSettings. Monitoring code provides readings to the UI. The history window holds the current session's chart data in memory. App settings use the Byte Glance QSettings namespace.
