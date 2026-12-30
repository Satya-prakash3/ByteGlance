"""Build the standalone Windows executable with the locked packaging dependencies."""

import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("Run this build with Windows Python.")

    from PyInstaller.archive.readers import CArchiveReader

    packaging = Path(__file__).resolve().parent
    project = packaging.parents[1]
    source = project / "src"
    assets = source / "byte_glance" / "assets"
    with TemporaryDirectory(prefix="byte-glance-build-") as temporary:
        work = Path(temporary)
        launcher = work / "launcher.py"
        launcher.write_text(
            'from byte_glance import main\n\nif __name__ == "__main__":\n'
            '    raise SystemExit(main())\n',
            encoding="utf-8",
        )
        subprocess.run(
            [
                sys.executable, "-m", "PyInstaller",
                "--noconfirm", "--onefile", "--windowed", "--name", "ByteGlance",
                "--icon", str(packaging / "byte-glance.ico"),
                "--add-data", f"{assets}:byte_glance/assets",
                "--paths", str(source), "--distpath", str(work / "dist"),
                "--workpath", str(work / "build"), "--specpath", str(work),
                str(launcher),
            ],
            check=True,
        )
        executable = work / "dist" / "ByteGlance.exe"
        files = {name.replace("\\", "/") for name in CArchiveReader(str(executable)).toc}
        if not any(name.endswith("/platforms/qwindows.dll") for name in files):
            raise SystemExit("The build is missing the Qt Windows platform plugin.")
        output = project / "dist" / executable.name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(executable, output)
        print(output)


if __name__ == "__main__":
    main()
