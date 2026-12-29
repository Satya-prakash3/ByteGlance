from collections import deque
from time import monotonic

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .sampler import Rates, Totals

HISTORY_SECONDS = 300
DOWNLOAD_COLOR = "#38bdf8"
UPLOAD_COLOR = "#f59e0b"


def format_bytes(value: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1000:
            return f"{value:.2f} {unit}" if unit != "B" else f"{value:.0f} B"
        value /= 1000
    return f"{value:.2f} TB"


class TrafficGraph(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 150)
        self.setAccessibleName("Download and upload speeds over the last five minutes")
        self._samples: deque[tuple[float, Rates | None]] = deque(maxlen=HISTORY_SECONDS + 1)

    def append(self, rates: Rates | None) -> None:
        now = monotonic()
        while self._samples and self._samples[0][0] < now - HISTORY_SECONDS:
            self._samples.popleft()
        self._samples.append((now, rates))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        now = monotonic()
        samples = [
            (stamp, rates) for stamp, rates in self._samples
            if stamp >= now - HISTORY_SECONDS
        ]
        peak = max(
            (max(rates.download, rates.upload) for _, rates in samples if rates is not None),
            default=0,
        )
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#101827"))
        painter.setPen(QColor("#d7e1ed"))
        painter.drawText(QPointF(10, 19), f"{format_bytes(peak)}/s")
        painter.drawText(QPointF(10, self.height() - 8), "5 min ago")
        now_width = painter.fontMetrics().horizontalAdvance("Now")
        painter.drawText(QPointF(self.width() - now_width - 10, self.height() - 8), "Now")
        graph = QRectF(10, 29, self.width() - 20, self.height() - 55)
        painter.setPen(QColor("#354456"))
        for fraction in (0, 0.5, 1):
            y = graph.top() + graph.height() * fraction
            painter.drawLine(QPointF(graph.left(), y), QPointF(graph.right(), y))

        painter.setClipRect(graph.adjusted(-1, -1, 1, 1))
        for attribute, color in (("download", DOWNLOAD_COLOR), ("upload", UPLOAD_COLOR)):
            painter.setPen(QPen(QColor(color), 2))
            previous = None
            for stamp, rates in samples:
                if rates is None:
                    previous = None
                    continue
                x = graph.right() - graph.width() * (now - stamp) / HISTORY_SECONDS
                y = graph.bottom() - graph.height() * getattr(rates, attribute) / (peak or 1)
                point = QPointF(x, y)
                if previous is None:
                    painter.drawPoint(point)
                else:
                    painter.drawLine(previous, point)
                previous = point
        painter.end()


class TrafficWindow(QDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Byte Glance Traffic")
        self.resize(460, 250)
        layout = QVBoxLayout(self)

        legend = QHBoxLayout()
        for name, color in (("Download", DOWNLOAD_COLOR), ("Upload", UPLOAD_COLOR)):
            symbol = QLabel("●")
            symbol.setStyleSheet(f"color: {color}")
            legend.addWidget(symbol)
            legend.addWidget(QLabel(name))
        legend.addStretch()
        layout.addLayout(legend)

        self.graph = TrafficGraph(self)
        layout.addWidget(self.graph, 1)
        self._totals = QLabel()
        self.update_totals((0, 0))
        controls = QHBoxLayout()
        controls.addWidget(self._totals, 1)
        self.reset_button = QPushButton("Reset totals")
        controls.addWidget(self.reset_button)
        layout.addLayout(controls)

    def update_totals(self, totals: Totals) -> None:
        downloaded, uploaded = totals
        self._totals.setText(
            f"Session totals\n↓ {format_bytes(downloaded)}   ↑ {format_bytes(uploaded)}"
        )
