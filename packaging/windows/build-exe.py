"""Build the portable executable and/or the Windows installer payload."""

import argparse
import shutil
import struct
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

# The UI uses Qt Widgets and raster painting. Keep the Windows style, standard
# icon/image readers, and the platform plugins used by the app and smoke tests.
_BUNDLE_SPEC = """
QT_DLLS = {"qt6core.dll", "qt6gui.dll", "qt6widgets.dll", "qt6svg.dll"}
QT_PLUGINS = {
    "platforms/qwindows.dll",
    "platforms/qoffscreen.dll",
    "styles/qmodernwindowsstyle.dll",
}

def required_binary(entry):
    name = entry[0].replace(chr(92), "/").lower()
    if not name.startswith("pyside6/"):
        return True
    name = name.removeprefix("pyside6/")
    if name.startswith("plugins/"):
        plugin = name.removeprefix("plugins/")
        return (plugin in QT_PLUGINS or plugin.startswith("iconengines/")
                or (plugin.startswith("imageformats/") and plugin != "imageformats/qpdf.dll"))
    if name.startswith("qt6") and name.endswith(".dll"):
        return name in QT_DLLS
    return name != "opengl32sw.dll"

analysis = Analysis(
    [launcher],
    pathex=[source],
    datas=[(icon, "byte_glance/assets")],
    excludes=["PySide6.QtNetwork"],
)
analysis.binaries = [entry for entry in analysis.binaries if required_binary(entry)]
pyz = PYZ(analysis.pure)

if portable:
    app = EXE(
        pyz, analysis.scripts, analysis.binaries, analysis.datas, [],
        name="ByteGlance", console=False, upx=False, icon=icon, version=version_info,
    )
if installed:
    app = EXE(
        pyz, analysis.scripts, [],
        exclude_binaries=True, name="ByteGlance", console=False,
        upx=False, icon=icon, version=version_info,
    )
    COLLECT(app, analysis.binaries, analysis.datas, name="ByteGlance", upx=False)
"""


def _version_info(project: Path) -> str:
    with (project / "pyproject.toml").open("rb") as config:
        version = tomllib.load(config)["project"]["version"]
    parts = tuple(map(int, version.split("."))) + (0,)
    return f"""
VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts!r}, prodvers={parts!r},
      mask=0x3f, flags=0, OS=0x4, fileType=0x1, subtype=0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('FileDescription', 'Byte Glance network and system monitor'),
      StringStruct('FileVersion', {version!r}),
      StringStruct('OriginalFilename', 'ByteGlance.exe'),
      StringStruct('ProductName', 'Byte Glance'),
      StringStruct('ProductVersion', {version!r}),
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
"""


def _verify_icon(path: Path) -> None:
    import pefile

    with pefile.PE(str(path), fast_load=True) as image:
        image.parse_data_directories(
            [pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        for entry in image.DIRECTORY_ENTRY_RESOURCE.entries:
            if entry.id != pefile.RESOURCE_TYPE["RT_GROUP_ICON"]:
                continue
            data = entry.directory.entries[0].directory.entries[0].data.struct
            group = image.get_data(data.OffsetToData, data.Size)
            _, icon_type, count = struct.unpack_from("<HHH", group)
            sizes = {
                (width or 256, height or 256)
                for index in range(count)
                for width, height in [struct.unpack_from("<BB", group, 6 + 14 * index)]
            }
            if icon_type == 1 and {(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes:
                return
    raise SystemExit(f"Missing Windows logo sizes in {path}")


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("Run this build with Windows Python.")

    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--onedir", action="store_true", help="Build the installer payload"
    )
    modes.add_argument(
        "--both", action="store_true", help="Build both with shared analysis"
    )
    parser.add_argument(
        "--output", type=Path, help="Output directory (defaults to dist)"
    )
    args = parser.parse_args()

    from PyInstaller.archive.readers import CArchiveReader
    from PySide6.QtCore import qVersion

    print(f"Building with Qt {qVersion()}", flush=True)
    packaging = Path(__file__).resolve().parent
    project = packaging.parents[1]
    portable = not args.onedir
    installed = args.onedir or args.both

    with TemporaryDirectory(prefix="byte-glance-build-") as temporary:
        work = Path(temporary)
        launcher = work / "launcher.py"
        launcher.write_text(
            'from byte_glance import main\n\nif __name__ == "__main__":\n'
            "    raise SystemExit(main())\n",
            encoding="utf-8",
        )
        version_info = work / "version.txt"
        version_info.write_text(_version_info(project), encoding="utf-8")
        spec = work / "ByteGlance.spec"
        values = {
            "launcher": str(launcher),
            "source": str(project / "src"),
            "icon": str(packaging / "byte-glance.ico"),
            "version_info": str(version_info),
            "portable": portable,
            "installed": installed,
        }
        spec.write_text(
            "".join(f"{key} = {value!r}\n" for key, value in values.items())
            + _BUNDLE_SPEC,
            encoding="utf-8",
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--distpath",
                str(work / "dist"),
                "--workpath",
                str(work / "build"),
                str(spec),
            ],
            check=True,
        )
        frozen = work / "dist"
        destination = (args.output or project / "dist").resolve()
        destination.mkdir(parents=True, exist_ok=True)
        if installed:
            bundle = frozen / "ByteGlance"
            if not any(bundle.rglob("qwindows.dll")):
                raise SystemExit("The build is missing the Qt Windows platform plugin.")
            _verify_icon(bundle / "ByteGlance.exe")
            output = destination / bundle.name
            shutil.copytree(bundle, output, dirs_exist_ok=True)
            print(output)
        if portable:
            executable = frozen / "ByteGlance.exe"
            files = {
                name.replace("\\", "/") for name in CArchiveReader(str(executable)).toc
            }
            if not any(name.endswith("/platforms/qwindows.dll") for name in files):
                raise SystemExit("The build is missing the Qt Windows platform plugin.")
            _verify_icon(executable)
            output = destination / executable.name
            shutil.copy2(executable, output)
            print(output)


if __name__ == "__main__":
    main()
