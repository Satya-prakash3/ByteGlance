"""Keep monitor windows in their normal state and within a usable size."""

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtWidgets import QWidget

_EXPANDED_STATES = Qt.WindowState.WindowMaximized | Qt.WindowState.WindowFullScreen


class WindowBounds(QObject):
    def __init__(self, window: QWidget, *, maximum: QSize, margin: int) -> None:
        super().__init__(window)
        self._maximum = maximum
        self._margin = margin
        window.installEventFilter(self)
        self._limit(window)

    def _limit(self, window: QWidget) -> None:
        work_area = window.screen().availableGeometry()
        available = QSize(
            max(1, work_area.width() - 2 * self._margin),
            max(1, work_area.height() - 2 * self._margin),
        )
        limit = self._maximum.boundedTo(available)
        if window.maximumSize() != limit:
            window.setMaximumSize(limit)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type = event.type()
        if event_type == QEvent.Type.WindowStateChange:
            state = watched.windowState()
            if state & _EXPANDED_STATES:
                watched.setWindowState(state & ~_EXPANDED_STATES)
        elif event_type in (QEvent.Type.Show, QEvent.Type.Move):
            self._limit(watched)
        return False


DIALOG_FLAGS = (
    Qt.WindowType.Dialog
    | Qt.WindowType.CustomizeWindowHint
    | Qt.WindowType.WindowTitleHint
    | Qt.WindowType.WindowSystemMenuHint
    | Qt.WindowType.WindowCloseButtonHint
)
