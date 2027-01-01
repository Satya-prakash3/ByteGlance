"""Compile the per-user Windows installer with NSIS on Linux or Windows."""

import argparse
import os
import re
import subprocess
import tomllib
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app_dir", type=Path, help="PyInstaller onedir bundle")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    packaging = Path(__file__).resolve().parent
    project = packaging.parents[1]
    with (project / "pyproject.toml").open("rb") as config:
        version = tomllib.load(config)["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        parser.error(
            "Windows file versions require a three-part numeric project version"
        )
    app_dir = args.app_dir.resolve()
    if (
        not (app_dir / "ByteGlance.exe").is_file()
        or not (app_dir / "_internal").is_dir()
    ):
        parser.error(
            "app_dir must contain ByteGlance.exe and its _internal runtime folder"
        )
    output = (
        args.output or project / "dist" / f"ByteGlance-Setup-{version}-x64.exe"
    ).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = "/" if os.name == "nt" else "-"
    subprocess.run(
        [
            os.environ.get("MAKENSIS", "makensis"),
            f"{prefix}DAPP_DIR={app_dir}",
            f"{prefix}DOUTPUT_FILE={output}",
            f"{prefix}DVERSION={version}",
            f"{prefix}DFILE_VERSION={version}.0",
            "installer.nsi",
        ],
        cwd=packaging,
        check=True,
    )
    print(output)


if __name__ == "__main__":
    main()
