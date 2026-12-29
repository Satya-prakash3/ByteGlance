__version__="0.1.0"
__CODE_NAME__="Rusty Camel"

import sys


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .sampler import Sampler
    from .window import MonitorWindow

    app = QApplication(sys.argv)
    window = MonitorWindow(Sampler())
    window.show()
    return app.exec()
