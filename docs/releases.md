# Version, codename, and publishing

`pyproject.toml` is the source for both release values. The Info tab displays the bundled version and codename. For 0.2.0, the release title is **Byte Glance 0.2.0 · Brisk Badger**.

## Prepare the release

1. Set `[project].version` to the next three-part numeric version. Use a patch bump for compatible fixes and a minor bump for new features. The project is still in initial development at 0.x. Once 1.0.0 defines a stable compatibility contract, use a major bump for incompatible changes. The Windows build expects three numeric components.
2. Set `[tool.byte-glance].code-name` to a unique, title-cased, alliterative adjective and animal for every public release, including patches. For example, the next patch could be **Curious Caracal**.
3. From the repository root, regenerate the bundled constants and refresh the lockfile.

   ```sh
   uv run --no-sync python packaging/release-metadata.py
   uv lock
   uv lock --check
   uv run --no-sync python packaging/release-metadata.py --check
   ```

4. Review and commit the changes to `pyproject.toml`, `uv.lock`, and `src/byte_glance/_release.py` alongside the release changes. Update the README installer filenames if needed.
5. Run the [local checks](development.md#local-checks) and [build the installers](build.md) from the release commit.

## Verify and publish

- Install each artifact on a supported target. Confirm that **Traffic History → Info** displays the expected version and codename and that the package filename and installer metadata match the numeric version.
- Exercise startup, live traffic, preferences, launch at login, upgrade from the previous release, and uninstall. Verify the app runs offline and retains preferences across a normal upgrade.
- Sign the Windows release artifacts if using the [publisher trust procedure](build.md#publisher-trust).
- Tag the verified release commit with `vMAJOR.MINOR.PATCH`, such as `v0.2.0`. Create the matching GitHub release, attach the verified installers, and document changes, platform requirements, and known issues. Keep released tags and artifacts fixed so users can identify exactly what they installed.

See [Recovery](recovery.md) if verification fails or a published build needs replacement.
