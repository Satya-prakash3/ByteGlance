# Byte Glance project structure

## Current checkout

This checkout contains two legacy Python overlays. Both display upload and download rates derived from cumulative psutil counters.

| Path | Responsibility |
| --- | --- |
| [Pyqt/main.py](Pyqt/main.py) | PyQt6 overlay, drag and context menu, settings loading, and polling thread. |
| [Pyqt/settings.py](Pyqt/settings.py) | Settings UI and JSON writes. |
| [Pyqt/config.json](Pyqt/config.json) | Tracked example with display preferences. |
| [Tkinkter/main.py](Tkinkter/main.py) | Tkinter overlay, event handlers, and polling thread. |
| [Tkinkter/settings.py](Tkinkter/settings.py) | Tkinter settings UI and working-directory JSON storage. |
| [Tkinkter/config.json](Tkinkter/config.json) | Tracked preferences used when the working directory is `Tkinkter`. |
| `Pyqt/__init__.py`, `Tkinkter/__init__.py` | Empty package markers. |
| `icon.ico` | Legacy Windows icon asset. |
| `AGENT.md`, `project_structure.md`, `plan.md` | Project guidance, repository map, and implementation roadmap. |

PyQt builds a startup path from `TEMP`, which raises an error when that variable is unset. Its settings window writes to a different path from the one startup reads. Both entry points rely on a bare `settings` import, and both polling threads write directly to widgets. The rebuild carries forward the counter-delta approach and display controls, with explicit elapsed-time calculation and a single settings store.

## Proposed layout

| Path | Responsibility |
| --- | --- |
| `pyproject.toml`, `.python-version`, `uv.lock` | Package metadata, CLI entry point, Python version, and resolved dependencies. |
| `src/byte_glance/` | Shared application package. As features land, separate entry point, sampler, settings, and Qt widgets. |
| `tests/` | Deterministic sampler and settings tests plus Qt smoke tests. |
| `assets/` | Application icons and other resources needed across platforms. |
| `.github/workflows/` | Checks and native release builds once packaging begins. |

Use **Byte Glance** in the interface, `byte-glance` for the distribution and command, and `byte_glance` for Python imports.
