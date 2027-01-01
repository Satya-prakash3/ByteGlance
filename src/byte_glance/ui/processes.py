"""Live, sortable process activity for Traffic History."""

import logging
import os
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from time import monotonic

from PySide6.QtCore import (
    QAbstractTableModel,
    QFileInfo,
    QModelIndex,
    QPoint,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QTimer,
)
from PySide6.QtGui import QHideEvent, QIcon, QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFileIconProvider,
    QFrame,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QStyle,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..monitoring.applications import sample_applications
from ..monitoring.processes import (
    ProcessAction,
    ProcessActionResult,
    ProcessUsage,
    Snapshot,
    control_processes,
    protected_process,
    sample_processes,
)
from .charts import format_bytes

_COLUMNS = ("Process", "PID", "CPU", "Memory", "Disk read", "Disk write")
_SORT_ROLE = Qt.ItemDataRole.UserRole
_ROOT_INDEX = QModelIndex()
_EXECUTOR = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="byte-glance-processes"
)
_LOGGER = logging.getLogger(__name__)
_ACTION_LABELS = {
    ProcessAction.END: "End",
    ProcessAction.KILL: "Kill",
    ProcessAction.HALT: "Halt",
    ProcessAction.CONTINUE: "Continue",
}


@lru_cache(maxsize=128)
def _application_icon(source: str | None, image: bytes | None = None) -> QIcon:
    if image is not None:
        pixmap = QPixmap()
        if pixmap.loadFromData(image):
            return QIcon(pixmap)
    if source:
        file = QFileInfo(source)
        if file.isAbsolute():
            if file.suffix().casefold() in ("exe", "app"):
                icon = QFileIconProvider().icon(file)
            else:
                icon = QIcon(source)
        else:
            icon = QIcon.fromTheme(source)
            if icon.isNull() and sys.platform.startswith("linux"):
                icon = _local_linux_icon(source)
        if not icon.isNull():
            return icon
    return QIcon.fromTheme(
        "application-x-executable",
        QApplication.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon),
    )


def _local_linux_icon(name: str) -> QIcon:
    # Some desktops do not include unthemed pixmaps or exported Flatpak
    # icons in Qt's current icon theme. Look up their local files directly.
    file = Path(name)
    if file.name != name:
        return QIcon()
    suffix = file.suffix.casefold()
    stems = (file.stem,) if suffix in {".png", ".svg", ".xpm"} else (name,)
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    roots = (
        data_home,
        data_home / "flatpak/exports/share",
        *(
            Path(root)
            for root in (
                os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
            ).split(os.pathsep)
            if root
        ),
        Path("/var/lib/flatpak/exports/share"),
    )
    for root in roots:
        directories = [root / "pixmaps"]
        directories.extend(
            root / "icons/hicolor" / size / "apps"
            for size in ("48x48", "32x32", "64x64", "scalable", "128x128", "256x256")
        )
        for directory in directories:
            for stem in stems:
                for extension in (".png", ".svg", ".xpm"):
                    candidate = directory / (stem + extension)
                    if candidate.is_file():
                        icon = QIcon(str(candidate))
                        if not icon.isNull():
                            return icon
    return QIcon()


def _sample_application_rows(previous: Snapshot) -> tuple[Snapshot, list[ProcessUsage]]:
    snapshot, rows = sample_applications(previous)
    if sys.platform != "win32":
        return snapshot, rows

    from .windows_icons import read_windows_icon

    period = int(monotonic() // 60)
    for index, row in enumerate(rows):
        if row.window is not None:
            try:
                image = read_windows_icon(row.window, row.icon, period)
            except AttributeError, OSError, TypeError:
                image = None
            if image is not None:
                rows[index] = replace(row, icon_image=image)
    return snapshot, rows


class ProcessTableModel(QAbstractTableModel):
    def __init__(self, parent: QWidget, *, applications: bool = False) -> None:
        super().__init__(parent)
        self._applications = applications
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
            if self._applications and section < 2:
                return ("Application", "PID")[section]
            return _COLUMNS[section]
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.ToolTipRole
        ):
            if section == 2:
                return "100% is one fully used logical CPU."
            if section == 3:
                if self._applications:
                    return "Sum of reported process RSS. Shared pages may be counted more than once."
                return "Resident memory (RSS)."
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        column = index.column()
        if (
            self._applications
            and column == 0
            and role == Qt.ItemDataRole.DecorationRole
        ):
            return _application_icon(row.icon, row.icon_image)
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
    def __init__(self, parent: QWidget, *, applications: bool = False) -> None:
        super().__init__(parent)
        self._applications = applications
        self._kind = "application" if applications else "process"
        self._collecting = f"Collecting {self._kind} readings…"
        self._previous: Snapshot = {}
        self._pending: Future[tuple[Snapshot, list[ProcessUsage]]] | None = None
        self._action_pending: Future[ProcessActionResult] | None = None
        self._active_action: ProcessAction | None = None
        self._status = QLabel(self._collecting)
        self._status.setObjectName("muted")
        self._model = ProcessTableModel(self, applications=applications)
        proxy = self._proxy = QSortFilterProxyModel(self)
        proxy.setSourceModel(self._model)
        proxy.setSortRole(_SORT_ROLE)
        table = self._table = QTableView()
        table.setAccessibleName(f"{self._kind.capitalize()} resource usage")
        table.setModel(proxy)
        if applications:
            table.setIconSize(QSize(20, 20))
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
        self._details_title = QLabel(f"{self._kind.capitalize()} details")
        self._details_title.setObjectName("cardTitle")
        self._details_title.setTextFormat(Qt.TextFormat.PlainText)
        self._selection_prompt = (
            "Select an application to see its details."
            if applications
            else "Select a process to see its details."
        )
        self._details = QLabel(self._selection_prompt)
        self._details.setTextFormat(Qt.TextFormat.PlainText)
        self._details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._details.setWordWrap(True)
        details_layout.addWidget(self._details_title)
        details_layout.addWidget(self._details)
        layout.addWidget(details_card)

        self._action_status = QLabel()
        self._action_status.setObjectName("muted")
        self._action_status.setWordWrap(True)
        self._action_status.hide()
        layout.addWidget(self._action_status)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self._show_process_menu)
        table.selectionModel().currentChanged.connect(self._show_details)

        self._action_timer = QTimer(self)
        self._action_timer.setInterval(50)
        self._action_timer.timeout.connect(self._finish_action)

        self._timer = QTimer(self)
        self._timer.setInterval(2000 if applications else 1000)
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
        self._status.setText(self._collecting)
        super().hideEvent(event)

    def _request_sample(self) -> None:
        if self._pending is None:
            sampler = (
                _sample_application_rows if self._applications else sample_processes
            )
            self._pending = _EXECUTOR.submit(sampler, self._previous)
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
            self._status.setText(
                f"{self._kind.capitalize()} readings are temporarily unavailable."
            )
            return

        selected = self._selected_usage()
        self._model.set_rows(rows)
        if selected is not None:
            new_index = self._model.index_for_process(selected.identity)
            if new_index.isValid():
                self._table.setCurrentIndex(self._proxy.mapFromSource(new_index))
        self._show_details()
        self._status.setText(
            f"{len(rows)} {'applications' if self._applications else 'processes'} · — indicates a reading is unavailable"
            if rows
            else f"No {self._kind} readings are available."
        )

    def _selected_usage(self) -> ProcessUsage | None:
        return self._model.usage_at(self._proxy.mapToSource(self._table.currentIndex()))

    @staticmethod
    def _can_control(usage: ProcessUsage) -> bool:
        targets = usage.members or (usage.identity,)
        return not any(protected_process(pid) for pid, _ in targets) and any(
            started is not None for _, started in targets
        )

    def _show_process_menu(self, position: QPoint) -> None:
        index = self._table.indexAt(position)
        usage = self._model.usage_at(self._proxy.mapToSource(index))
        if usage is None:
            return
        self._table.setCurrentIndex(index)
        menu = QMenu(self)
        enabled = self._action_pending is None and self._can_control(usage)
        noun = "App" if self._applications else "Process"
        for action, label in _ACTION_LABELS.items():
            item = menu.addAction(f"{label} {noun}")
            item.setEnabled(enabled)
            item.triggered.connect(
                lambda _checked=False, selected=action: self._run_action(
                    usage, selected
                )
            )
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self._table.viewport().mapToGlobal(position))

    def _confirm_stop(self, usage: ProcessUsage, action: ProcessAction) -> bool:
        targets = usage.members or (usage.identity,)
        count = sum(started is not None for _, started in targets)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        label = _ACTION_LABELS[action]
        box.setWindowTitle(f"{label} {self._kind}")
        if self._applications:
            box.setText(f"{label} {usage.name} ({count} verified processes)?")
        else:
            box.setText(f"{label} {usage.name} (PID {usage.pid})?")
        box.setInformativeText("Unsaved work may be lost.")
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box.exec() == QMessageBox.StandardButton.Yes

    def _run_action(self, usage: ProcessUsage, action: ProcessAction) -> None:
        if self._action_pending is not None or not self._can_control(usage):
            return
        if action in (ProcessAction.END, ProcessAction.KILL) and not self._confirm_stop(
            usage, action
        ):
            return
        targets = usage.members or (usage.identity,)
        self._active_action = action
        self._action_pending = _EXECUTOR.submit(control_processes, targets, action)
        self._action_status.setText("Sending request…")
        self._action_status.show()
        self._action_timer.start()

    def _finish_action(self) -> None:
        if self._action_pending is None or not self._action_pending.done():
            return
        self._action_timer.stop()
        pending, self._action_pending = self._action_pending, None
        result = pending.result()
        summary = [
            f"{_ACTION_LABELS[self._active_action]} requested for {result.requested}"
        ]
        if result.unavailable:
            summary.append(f"{result.unavailable} unavailable")
        if result.failed:
            summary.append(f"{result.failed} failed")
        self._action_status.setText(" · ".join(summary))
        if self.isVisible():
            self._request_sample()

    def _show_details(self) -> None:
        usage = self._selected_usage()
        if usage is None:
            self._details_title.setText(f"{self._kind.capitalize()} details")
            self._details.setText(self._selection_prompt)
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
        if self._applications:
            self._details.setText(
                f"Processes  {usage.process_count}    First detected process started  {started}\n"
                f"CPU  {cpu}    Memory  {memory}    Disk read  {read}    Disk write  {write}"
            )
            return
        self._details.setText(
            f"Status  {usage.status or '—'}    Parent PID  {parent}    Threads  {threads}\n"
            f"Started  {started}\n"
            f"CPU  {cpu}    Memory  {memory}    Disk read  {read}    Disk write  {write}"
        )
