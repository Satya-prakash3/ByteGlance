import os
import sys
from pathlib import Path


def main() -> int:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from .monitoring.network import Sampler
    from .ui.overlay import MonitorWindow

    if (
        sys.platform.startswith("linux")
        and os.environ.get("XDG_SESSION_TYPE") == "wayland"
        and "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
        and os.environ.get("DISPLAY")
    ):
        # GNOME honors the always-on-top hint through XWayland.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb;wayland")

    try:
        app = QApplication(sys.argv)
        executable = Path(sys.argv[0]).absolute()
        login_command = (
            executable
            if sys.platform.startswith("linux") and os.access(executable, os.X_OK)
            else None
        )
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            login_command = Path(sys.executable)
        window = MonitorWindow(
            Sampler(),
            QSettings("Byte Glance", "Byte Glance"),
            login_command=login_command,
            defer_initial_refresh=sys.platform == "win32",
        )
        window.show()
        return app.exec()
    except KeyboardInterrupt:
        sys.exit()
