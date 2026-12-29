import os
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile


def linux_autostart_path() -> Path:
    config = Path(os.environ.get("XDG_CONFIG_HOME") or "")
    if not config.is_absolute():
        config = Path.home() / ".config"
    return config / "autostart" / "byte-glance.desktop"


def set_autostart(path: Path, executable: Path, enabled: bool) -> None:
    if not enabled:
        path.unlink(missing_ok=True)
        return

    command = str(executable)
    if any(character in command for character in ("\n", "\r", "=")):
        raise ValueError("The Byte Glance executable path cannot be used for launch at login.")
    command = "".join(
        "\\" + char if char in '\\"$`' else char for char in command.replace("%", "%%")
    ).replace("\\", "\\\\")
    content = (
        '[Desktop Entry]\nType=Application\nName=Byte Glance\n'
        f'Exec="{command}"\nTerminal=false\n'
    ).encode()

    path.parent.mkdir(parents=True, exist_ok=True)
    entry = QSaveFile(str(path))
    if not entry.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(entry.errorString())
    if entry.write(content) != len(content):
        entry.cancelWriting()
        raise OSError(entry.errorString())
    if not entry.commit():
        raise OSError(entry.errorString())
