"""Render time series and retain raw readings alongside smoothed trends."""

from collections import deque
from itertools import pairwise
from math import expm1
from statistics import median
from time import monotonic

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

HISTORY_SECONDS = 3600
DEFAULT_RANGE_SECONDS = 300
TREND_WINDOW = 3
TREND_TIME_CONSTANT = 4.0
TREND_GAP_SECONDS = 3.0


def format_bytes(value: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1000:
            return f"{value:.2f} {unit}" if unit != "B" else f"{value:.0f} B"
        value /= 1000
    return f"{value:.2f} TB"


type GraphValues = tuple[float | None, float | None]


class TrafficGraph(QWidget):
    time_hovered = Signal(object)

    def __init__(
        self,
        parent: QWidget,
        title: str,
        colors: tuple[str, str],
        *,
        percentage: bool = False,
        capacity: int,
    ) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self._cursor_time: float | None = None
        self.setMinimumHeight(75)
        self.setAccessibleName(f"{title} history")
        self._colors = colors
        self._percentage = percentage
        self._range_seconds = DEFAULT_RANGE_SECONDS
        self._history_offset = 0
        self._show_raw = False
        self._samples: deque[tuple[float, GraphValues]] = deque(maxlen=capacity)

        self._trend: deque[tuple[float, GraphValues]] = deque(maxlen=capacity)
        self._recent: tuple[deque[float], deque[float]] = (
            deque(maxlen=TREND_WINDOW),
            deque(maxlen=TREND_WINDOW),
        )

    def set_range(self, seconds: int) -> None:
        self._range_seconds = seconds
        self.update()

    def set_show_raw(self, show_raw: bool) -> None:
        self._show_raw = show_raw
        self.update()

    def set_history_offset(self, seconds: int) -> None:
        self._history_offset = seconds
        self.update()

    def append(self, now: float, values: GraphValues) -> None:
        while self._samples and self._samples[0][0] < now - HISTORY_SECONDS:
            self._samples.popleft()
        while self._trend and self._trend[0][0] < now - HISTORY_SECONDS:
            self._trend.popleft()
        previous = self._trend[-1] if self._trend else None
        elapsed = now - previous[0] if previous is not None else 0
        if not 0 < elapsed <= TREND_GAP_SECONDS:
            for recent in self._recent:
                recent.clear()
            if previous is not None and elapsed > TREND_GAP_SECONDS:
                # Leave the suspended interval blank in the plotted trend.
                gap = (previous[0] + elapsed / 2, (None, None))
                self._trend.append(gap)
            previous = None
        weight = -expm1(-elapsed / TREND_TIME_CONSTANT)
        smoothed = []
        for index, (recent, value) in enumerate(zip(self._recent, values)):
            if value is None:
                recent.clear()
                smoothed.append(None)
                continue
            recent.append(value)
            prior = previous[1][index] if previous is not None else None
            if prior is None:
                smoothed.append(value)
            elif len(recent) < TREND_WINDOW:
                smoothed.append(prior)
            else:
                smoothed.append(prior + weight * (median(recent) - prior))
        self._samples.append((now, values))
        self._trend.append((now, (smoothed[0], smoothed[1])))
        if self.isVisible():
            self.update()

    @staticmethod
    def _draw_curve(
        painter: QPainter, points: list[QPointF], baseline: float, fill: QColor
    ) -> None:
        if not points:
            return
        if len(points) == 1:
            painter.drawPoint(points[0])
            return

        segments = list(pairwise(points))
        slopes = [
            (end.y() - start.y()) / (end.x() - start.x()) for start, end in segments
        ]
        tangents = [slopes[0]]
        for before, after in pairwise(slopes):
            # Flatten extrema and limit each tangent to prevent overshoot.
            tangent = min(before, after, key=abs) if before * after > 0 else 0.0
            tangents.append(tangent)
        tangents.append(slopes[-1])

        path = QPainterPath(points[0])
        for (start, end), (incoming, outgoing) in zip(segments, pairwise(tangents)):
            step = (end.x() - start.x()) / 3
            path.cubicTo(
                QPointF(start.x() + step, start.y() + step * incoming),
                QPointF(end.x() - step, end.y() - step * outgoing),
                end,
            )
        area = QPainterPath(path)
        area.lineTo(points[-1].x(), baseline)
        area.lineTo(points[0].x(), baseline)
        area.closeSubpath()
        painter.fillPath(area, fill)
        painter.drawPath(path)

    def _plot_rect(self) -> QRectF:
        metrics = self.fontMetrics()
        axis_width = metrics.horizontalAdvance("999.99 MB/s") + 12
        return QRectF(
            1,
            metrics.height() / 2,
            self.width() - axis_width - 2,
            self.height() - metrics.height() * 2,
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        plot = self._plot_rect()
        if not plot.contains(event.position()):
            self.time_hovered.emit(None)
            return
        fraction = (plot.right() - event.position().x()) / plot.width()
        self.time_hovered.emit(
            monotonic() - self._history_offset - fraction * self._range_seconds
        )

    def leaveEvent(self, event: QEvent) -> None:
        self.time_hovered.emit(None)
        super().leaveEvent(event)

    def set_cursor(self, stamp: float | None) -> None:
        self._cursor_time = stamp
        self.update()

    def nearest_sample(self, stamp: float) -> tuple[float, GraphValues] | None:
        if not self._samples:
            return None
        nearest = min(self._samples, key=lambda sample: abs(sample[0] - stamp))
        return nearest if abs(stamp - nearest[0]) <= TREND_GAP_SECONDS / 2 else None

    def values_at(self, stamp: float | None) -> GraphValues:
        if not self._samples:
            return (None, None)
        if stamp is None:
            return self._samples[-1][1]
        sample = self.nearest_sample(stamp)
        return sample[1] if sample is not None else (None, None)

    @staticmethod
    def _time_label(seconds: int) -> str:
        if seconds == 0:
            return "Now"
        minutes, remainder = divmod(seconds, 60)
        if remainder == 0:
            return "1 hr ago" if minutes == 60 else f"{minutes} min ago"
        if minutes:
            return f"{minutes}m {remainder}s ago"
        return f"{remainder} sec ago"

    def paintEvent(self, event: QPaintEvent) -> None:
        now = monotonic() - self._history_offset
        samples = [
            (stamp, pair)
            for stamp, pair in (self._samples if self._show_raw else self._trend)
            if now - self._range_seconds <= stamp <= now
        ]
        peak = (
            100
            if self._percentage
            else max(
                (value for _, pair in samples for value in pair if value is not None),
                default=0,
            )
        )
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font_height = painter.fontMetrics().height()
        scale = "100%" if self._percentage else f"{format_bytes(peak)}/s"
        zero = "0%" if self._percentage else "0"
        graph = self._plot_rect()
        painter.setPen(QColor("#aebbd0"))
        seconds = self._range_seconds
        left_label = self._time_label(seconds + self._history_offset)
        right_label = self._time_label(self._history_offset)
        painter.drawText(QPointF(graph.left(), self.height() - 2), left_label)
        label_width = painter.fontMetrics().horizontalAdvance(right_label)
        painter.drawText(
            QPointF(graph.right() - label_width, self.height() - 2), right_label
        )
        axis_x = graph.right() + 9
        painter.drawText(QPointF(axis_x, graph.top() + font_height / 3), scale)
        painter.drawText(QPointF(axis_x, graph.bottom() + font_height / 3), zero)

        painter.setPen(QColor("#334055"))
        for fraction in (0, 0.5, 1):
            y = graph.top() + graph.height() * fraction
            painter.drawLine(QPointF(graph.left(), y), QPointF(graph.right(), y))
        painter.setPen(QColor("#293345"))
        for fraction in (0, 0.25, 0.5, 0.75, 1):
            x = graph.left() + graph.width() * fraction
            painter.drawLine(QPointF(x, graph.top()), QPointF(x, graph.bottom()))

        painter.setClipRect(graph.adjusted(-1, -2, 2, 2))
        for index, color in enumerate(self._colors):
            pen = QPen(QColor(color), 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            fill = QColor(color)
            fill.setAlpha(28)
            points: list[QPointF] = []
            previous_stamp = None
            for stamp, pair in samples:
                if (
                    previous_stamp is not None
                    and stamp - previous_stamp > TREND_GAP_SECONDS
                ):
                    self._draw_curve(painter, points, graph.bottom(), fill)
                    points.clear()
                previous_stamp = stamp
                value = pair[index]
                if value is None:
                    self._draw_curve(painter, points, graph.bottom(), fill)
                    points.clear()
                    continue
                x = graph.right() - graph.width() * (now - stamp) / seconds
                y = graph.bottom() - graph.height() * value / (peak or 1)
                point = QPointF(x, y)
                if points and x <= points[-1].x():
                    self._draw_curve(painter, points, graph.bottom(), fill)
                    points.clear()
                if len(points) > 1 and int(x) == int(points[-1].x()):
                    points[-1] = point
                else:
                    points.append(point)
            self._draw_curve(painter, points, graph.bottom(), fill)
        if self._cursor_time is not None:
            x = graph.right() - graph.width() * (now - self._cursor_time) / seconds
            if graph.left() <= x <= graph.right():
                painter.setPen(QPen(QColor("#c5d3e7"), 1, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(x, graph.top()), QPointF(x, graph.bottom()))
        painter.end()
