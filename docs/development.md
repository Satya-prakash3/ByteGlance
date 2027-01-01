# Development and coding conventions

Get explicit approval before changing application code, dependencies, packaging, or CI.

Use uv and the Python version pinned in `.python-version`. The current pin is Python 3.15.3. The app uses PySide6 and psutil.

```sh
uv python install
uv sync --locked
uv run --locked --no-sync byte-glance
```

## Conventions

- Use **Byte Glance** in the interface, `byte-glance` for the distribution and command, and `byte_glance` for Python imports.
- Keep sampling and rate calculations independent of Qt. Update widgets on the GUI thread and keep slow device queries off it.
- Calculate rates from counter deltas over elapsed monotonic time. Rebaseline when counters reset or the monitored interface changes. Distinguish unavailable readings from zero.
- Keep platform-specific monitoring and lifecycle code in the corresponding modules. Handle unavailable OS APIs and missing permissions with a clear fallback.
- Store user preferences through the app's existing QSettings namespace. Preserve existing preference keys or handle migration when changing their meaning.
- Use descriptive names and type annotations consistent with the surrounding code. Keep generated release metadata in sync through the generator.

## Local checks

```sh
uv run --locked --no-sync python packaging/release-metadata.py --check
uv run --locked --no-sync ruff check .
uv run --locked --no-sync pytest -q
```

For a headless Qt run, set `QT_API=pyside6` and `QT_QPA_PLATFORM=offscreen` in your shell before running pytest. Inspect the CI matrix in `.github/workflows/ci.yml` for the platforms tested on pushes and pull requests.
