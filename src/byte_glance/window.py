from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFormLayout, QLabel, QWidget

from .sampler import Sampler


def format_rate(bytes_per_second: float) -> str:
    for unit in ("B/s", "KB/s", "MB/s"):
        if bytes_per_second < 1000:
            return f"{bytes_per_second:.2f} {unit}"
        bytes_per_second /= 1000
    return f"{bytes_per_second:.2f} GB/s"


class MonitorWindow(QWidget):
    def __init__(self, sampler: Sampler) -> None:
        super().__init__()
        self.setWindowTitle("Byte Glance")
        self.setMinimumWidth(260)
        self._sampler = sampler
        self._download = QLabel()
        self._upload = QLabel()

        layout = QFormLayout(self)
        layout.addRow("Download", self._download)
        layout.addRow("Upload", self._upload)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh)
        self._refresh()
        self._timer.start()

    def _refresh(self) -> None:
        rates = self._sampler.sample()
        self._download.setText("—" if rates is None else format_rate(rates.download))
        self._upload.setText("—" if rates is None else format_rate(rates.upload))
