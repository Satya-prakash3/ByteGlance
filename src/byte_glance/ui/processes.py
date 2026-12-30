"""Live, sortable process activity for Traffic History."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    QTimer,
)
from PySide6.QtGui import QHideEvent, QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..monitoring.processes import ProcessUsage, Snapshot, sample_processes
from .charts import format_bytes

_COLUMNS = ("Process", "PID", "CPU", "Memory", "Disk read", "Disk write")
_SORT_ROLE = Qt.ItemDataRole.UserRole
_ROOT_INDEX = QModelIndex()
_EXECUTOR = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="byte-glance-processes"
)
_LOGGER = logging.getLogger(__name__)


class ProcessTableModel(QAbstractTableModel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._rows: list[ProcessUsage] = []

    def set_rows(self, rows: list[ProcessUsage]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def usage_at(self, index: QModelIndex) -> ProcessUsage | None:
        return self._rows[index.row()] if index.isValid() else None

    def index_for_process(self, identity: tuple[int, float | None]) -> QModelIndex:
        for index, row in enumerate(self._rows):
            if row.identity == identity:
                return self.index(index, 0)
        return _ROOT_INDEX

    def rowCount(self, parent: QModelIndex = _ROOT_INDEX) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = _ROOT_INDEX) -> int:
        return 0 if parent.isValid() else len(_COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int):
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
        ):
            return _COLUMNS[section]
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.ToolTipRole
        ):
            if section == 2:
                return "100% is one fully used logical CPU."
            if section == 3:
                return "Resident memory (RSS)."
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        column = index.column()
        value = (row.name, row.pid, row.cpu, row.memory, row.disk_read, row.disk_write)[
            column
        ]
        if role == _SORT_ROLE:
            return -1 if value is None else value
        if role == Qt.ItemDataRole.TextAlignmentRole and column:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if value is None:
            return "—"
        if column < 2:
            return str(value)
        if column == 2:
            return f"{value:.1f}%"
        size = format_bytes(value)
        return size if column == 3 else f"{size}/s"


class ProcessesView(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._previous: Snapshot = {}
        self._pending: Future[tuple[Snapshot, list[ProcessUsage]]] | None = None
        self._status = QLabel("Collecting process readings…")
        self._status.setObjectName("muted")
        self._model = ProcessTableModel(self)
        proxy = self._proxy = QSortFilterProxyModel(self)
        proxy.setSourceModel(self._model)
        proxy.setSortRole(_SORT_ROLE)
        table = self._table = QTableView()
        table.setAccessibleName("Process resource usage")
        table.setModel(proxy)
        table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        table.setSortingEnabled(True)
        table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setMinimumSectionSize(58)
        table.setColumnWidth(1, 68)
        layout = QVBoxLayout(self)
        layout.addWidget(self._status)
        layout.addWidget(table, 1)

        details_card = QFrame()
        details_card.setObjectName("historyCard")
        details_layout = QVBoxLayout(details_card)
        self._details_title = QLabel("Process details")
        self._details_title.setObjectName("cardTitle")
        self._details_title.setTextFormat(Qt.TextFormat.PlainText)
        self._details = QLabel("Select a process to see its details.")
        self._details.setTextFormat(Qt.TextFormat.PlainText)
        self._details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._details.setWordWrap(True)
        details_layout.addWidget(self._details_title)
        details_layout.addWidget(self._details)
        layout.addWidget(details_card)
        table.selectionModel().currentChanged.connect(self._show_details)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._request_sample)
        self._result_timer = QTimer(self)
        self._result_timer.setInterval(20)
        self._result_timer.timeout.connect(self._apply_sample)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._request_sample()
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        self._result_timer.stop()
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        self._previous = {}
        self._model.set_rows([])
        self._show_details()
        self._status.setText("Collecting process readings…")
        super().hideEvent(event)

    def _request_sample(self) -> None:
        if self._pending is None:
            self._pending = _EXECUTOR.submit(sample_processes, self._previous)
            self._result_timer.start()
            self._apply_sample()

    def _apply_sample(self) -> None:
        if self._pending is None or not self._pending.done():
            return
        self._result_timer.stop()
        pending, self._pending = self._pending, None
        try:
            self._previous, rows = pending.result()
        except OSError, RuntimeError:
            _LOGGER.exception("Could not read process activity")
            self._status.setText("Process readings are temporarily unavailable.")
            return

        selected = self._selected_usage()
        self._model.set_rows(rows)
        if selected is not None:
            new_index = self._model.index_for_process(selected.identity)
            if new_index.isValid():
                self._table.setCurrentIndex(self._proxy.mapFromSource(new_index))
        self._show_details()
        self._status.setText(
            f"{len(rows)} processes · — indicates a reading is unavailable"
            if rows
            else "No process readings are available."
        )

    def _selected_usage(self) -> ProcessUsage | None:
        return self._model.usage_at(self._proxy.mapToSource(self._table.currentIndex()))

    def _show_details(self) -> None:
        usage = self._selected_usage()
        if usage is None:
            self._details_title.setText("Process details")
            self._details.setText("Select a process to see its details.")
            return

        started = (
            datetime.fromtimestamp(usage.started).strftime("%Y-%m-%d %H:%M:%S")
            if usage.started is not None
            else "—"
        )
        cpu = f"{usage.cpu:.1f}%" if usage.cpu is not None else "—"
        memory = format_bytes(usage.memory) if usage.memory is not None else "—"
        read = (
            f"{format_bytes(usage.disk_read)}/s" if usage.disk_read is not None else "—"
        )
        write = (
            f"{format_bytes(usage.disk_write)}/s"
            if usage.disk_write is not None
            else "—"
        )
        parent = usage.parent_pid if usage.parent_pid is not None else "—"
        threads = usage.threads if usage.threads is not None else "—"
        self._details_title.setText(f"{usage.name} · PID {usage.pid}")
        self._details.setText(
            f"Status  {usage.status or '—'}    Parent PID  {parent}    Threads  {threads}\n"
            f"Started  {started}\n"
            f"CPU  {cpu}    Memory  {memory}    Disk read  {read}    Disk write  {write}"
        )
