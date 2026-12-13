"""Reusable file-browser and transfer widgets."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from PySide6.QtCore import (
    QMimeData,
    QPoint,
    QRect,
    QSignalBlocker,
    QTimer,
    Qt,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QTableWidgetSelectionRange,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import file_type_icon, folder_icon, line_icon
from .theme import COLORS
from .utils import (
    format_percent,
    format_duration,
    human_size,
    human_speed,
    normalize_remote,
    remote_parent,
)
from .device import RemoteEntry

MIME_TYPE = "application/x-mpy-manager-files-v1"


@dataclass
class LocalEntry:
    name: str
    path: str
    is_dir: bool
    size: int = 0
    mtime: float | None = None


@dataclass
class ColumnSpec:
    title: str
    width: int | None = None
    align_right: bool = False


def _entry_size(entry: Any) -> int:
    if getattr(entry, "is_dir", False):
        return 0
    return int(getattr(entry, "size", 0) or 0)


def _entry_mtime(entry: Any) -> float | None:
    return getattr(entry, "mtime", None)


def _extension(name: str) -> str:
    base = os.path.basename(name)
    if "." not in base:
        return ""
    return base.rsplit(".", 1)[-1].lower()


def _type_label(name: str, is_dir: bool) -> str:
    if is_dir:
        return "文件夹"
    ext = _extension(name)
    if not ext:
        return "文件"
    if len(ext) <= 4:
        return ext.upper() + " 文件"
    return "文件"


def _format_mtime(timestamp: float | None) -> str:
    if not timestamp:
        return "—"
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return "—"


class FileTable(QTableWidget):
    """A drag-aware file list used by both the local and device panes."""

    entryActivated = Signal(object)
    contextRequested = Signal(object, QPoint)
    uploadRequested = Signal(list, str)
    downloadRequested = Signal(list, str)
    selectionChanged = Signal()
    dragActiveChanged = Signal(bool)

    def __init__(
        self,
        side: str,
        columns: list[ColumnSpec],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.side = side
        self.current_path = ""
        self.entries: list[Any] = []
        self._drop_enabled = side == "local"
        self._drag_active = False
        self._drop_row = -1
        self._drop_current_dir = False
        self._marquee_origin: QPoint | None = None
        self._marquee_current: QPoint | None = None
        self._marquee_rect = QRect()
        self._marquee_active = False
        self._marquee_additive = False
        self._marquee_base_rows: set[int] = set()
        self._marquee_timer = QTimer(self)
        self._marquee_timer.setInterval(35)
        self._marquee_timer.timeout.connect(self._auto_scroll_marquee)
        self.gutter_width = 24
        self.data_column_offset = 1
        self.name_column = self.data_column_offset
        self.size_column = self.data_column_offset + 1
        self.type_column = self.data_column_offset + 2
        self.modified_column = (
            self.data_column_offset + 3 if len(columns) > 3 else None
        )
        self.empty_title = "此文件夹为空"
        self.empty_subtitle = ""
        self.loading = False
        self.setColumnCount(len(columns) + 1)
        self.setHorizontalHeaderLabels([""] + [column.title for column in columns])
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(36)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setDragDropOverwriteMode(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        header.setMinimumSectionSize(16)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(0, self.gutter_width)
        for index, column in enumerate(columns, start=self.data_column_offset):
            if column.width is None:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
                self.setColumnWidth(index, column.width)
        self.cellDoubleClicked.connect(self._double_clicked)
        self.itemSelectionChanged.connect(self._selection_changed)
        self.customContextMenuRequested.connect(self._context_menu)
        self.setToolTip("")

    # ----------------------------------------------------------------- data
    def set_entries(self, entries: list[Any], path: str | None = None):
        self._end_marquee()
        if path is not None:
            self.current_path = path
        self.clearSelection()
        ordered = sorted(
            entries,
            key=lambda entry: (
                not bool(getattr(entry, "is_dir", False)),
                str(getattr(entry, "name", "")).casefold(),
            ),
        )
        self.setUpdatesEnabled(False)
        try:
            self.clearContents()
            self.setRowCount(len(ordered))
            self.entries = ordered
            for row, entry in enumerate(ordered):
                is_dir = bool(entry.is_dir)
                icon = folder_icon(20) if is_dir else file_type_icon(_extension(entry.name), 20)
                name_item = QTableWidgetItem(icon, str(entry.name))
                name_item.setData(Qt.ItemDataRole.UserRole, entry)
                name_item.setToolTip(str(entry.path))
                name_item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsDragEnabled
                )
                self.setItem(row, self.name_column, name_item)
                size_text = "—" if is_dir else human_size(_entry_size(entry))
                size_item = QTableWidgetItem(size_text)
                size_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                size_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.setItem(row, self.size_column, size_item)
                type_item = QTableWidgetItem(_type_label(entry.name, is_dir))
                type_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.setItem(row, self.type_column, type_item)
                if self.modified_column is not None:
                    modified_item = QTableWidgetItem(_format_mtime(_entry_mtime(entry)))
                    modified_item.setForeground(QColor(COLORS["muted"]))
                    modified_item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    )
                    self.setItem(row, self.modified_column, modified_item)
        finally:
            self.setUpdatesEnabled(True)
        self.loading = False
        self.viewport().update()
        self.selectionChanged.emit()

    def clear_entries(self):
        self._end_marquee()
        self.clearSelection()
        self.entries = []
        self.clearContents()
        self.setRowCount(0)
        self.loading = False
        self.viewport().update()
        self.selectionChanged.emit()

    def set_empty_state(self, title: str, subtitle: str = ""):
        self.empty_title = title
        self.empty_subtitle = subtitle
        self.viewport().update()

    def set_loading(self, title: str = "正在读取…", subtitle: str = ""):
        self.loading = True
        self.empty_title = title
        self.empty_subtitle = subtitle
        self.viewport().update()

    def set_drop_enabled(self, enabled: bool):
        self._drop_enabled = enabled

    def entry_at(self, row: int) -> Any | None:
        if 0 <= row < len(self.entries):
            return self.entries[row]
        return None

    def selected_entries(self) -> list[Any]:
        rows = sorted({index.row() for index in self.selectedIndexes()})
        return [self.entries[row] for row in rows if 0 <= row < len(self.entries)]

    def selected_paths(self) -> list[str]:
        return [str(entry.path) for entry in self.selected_entries()]

    def selected_bytes(self) -> int:
        return sum(_entry_size(entry) for entry in self.selected_entries())

    def _in_gutter(self, position: QPoint) -> bool:
        return position.x() < self.columnWidth(0)

    # -------------------------------------------------------------- painting
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.viewport().rect()
        if not self.entries and not self.loading:
            icon = line_icon("folder-open", COLORS["faint"], 30).pixmap(30, 30)
            y = max(24, rect.center().y() - 48)
            painter.drawPixmap(rect.center().x() - 15, y, icon)
            title_rect = QRect(24, y + 42, rect.width() - 48, 24)
            painter.setPen(QColor(COLORS["muted"]))
            title_font = QFont(self.font())
            title_font.setPointSizeF(10.5)
            title_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(title_font)
            painter.drawText(title_rect, Qt.AlignmentFlag.AlignHCenter, self.empty_title)
            if self.empty_subtitle:
                painter.setPen(QColor(COLORS["faint"]))
                subtitle_font = QFont(self.font())
                subtitle_font.setPointSizeF(9.2)
                painter.setFont(subtitle_font)
                subtitle_rect = QRect(28, y + 68, rect.width() - 56, 40)
                painter.drawText(
                    subtitle_rect,
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                    self.empty_subtitle,
                )
        elif self.loading:
            painter.setPen(QColor(COLORS["muted"]))
            font = QFont(self.font())
            font.setPointSizeF(10)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.empty_title)

        if (
            self._marquee_active
            and self._marquee_rect.isValid()
            and not self._marquee_rect.isNull()
        ):
            painter.setBrush(QColor(45, 212, 191, 28))
            painter.setPen(
                QPen(QColor(45, 212, 191, 215), 1.2, Qt.PenStyle.DashLine)
            )
            painter.drawRect(self._marquee_rect.adjusted(1, 1, -1, -1))

        if self._drag_active and self._drop_enabled:
            overlay = QColor(45, 212, 191, 14)
            painter.fillRect(rect.adjusted(1, 1, -1, -1), overlay)
            pen = QPen(QColor(45, 212, 191, 180), 1.4, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(2, 2, -3, -3), 9, 9)
            if self._drop_current_dir:
                lane_width = self.gutter_width
                lane = QRect(3, 8, lane_width - 6, max(0, rect.height() - 16))
                painter.fillRect(lane, QColor(45, 212, 191, 28))
                painter.setPen(
                    QPen(QColor(45, 212, 191, 210), 1.3, Qt.PenStyle.DashLine)
                )
                painter.drawLine(
                    lane_width - 1,
                    7,
                    lane_width - 1,
                    rect.height() - 7,
                )
                label = (
                    "上传到当前文件夹"
                    if self.side == "remote"
                    else "下载到当前文件夹"
                )
                label_font = QFont(self.font())
                label_font.setPointSizeF(9.0)
                label_font.setWeight(QFont.Weight.DemiBold)
                painter.setFont(label_font)
                text_width = painter.fontMetrics().horizontalAdvance(label)
                pill = QRect(lane_width + 10, 10, text_width + 22, 28)
                painter.setPen(QPen(QColor(45, 212, 191, 190), 1))
                painter.setBrush(QColor(9, 25, 35, 242))
                painter.drawRoundedRect(pill, 8, 8)
                painter.setPen(QColor("#d9fffb"))
                painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
            elif self._drop_row >= 0:
                entry = self.entry_at(self._drop_row)
                if entry is not None and getattr(entry, "is_dir", False):
                    visual = self.visualRect(self.model().index(self._drop_row, 0))
                    if visual.isValid():
                        target_rect = QRect(4, visual.top() + 1, rect.width() - 8, visual.height() - 2)
                        painter.setPen(QPen(QColor(45, 212, 191, 230), 1.6))
                        painter.setBrush(QColor(45, 212, 191, 24))
                        painter.drawRoundedRect(target_rect, 7, 7)
        painter.end()

    # ------------------------------------------------------------- selection
    def _selection_changed(self):
        self.selectionChanged.emit()

    def _double_clicked(self, row: int, column: int):
        if column == 0:
            return
        entry = self.entry_at(row)
        if entry is not None:
            self.entryActivated.emit(entry)

    def _context_menu(self, position: QPoint):
        if self._in_gutter(position):
            self.clearSelection()
            self.contextRequested.emit(None, self.viewport().mapToGlobal(position))
            return
        index = self.indexAt(position)
        row = index.row() if index.isValid() else -1
        entry = self.entry_at(row) if row >= 0 else None
        if entry is not None and row not in {i.row() for i in self.selectedIndexes()}:
            self.clearSelection()
            self.selectRow(row)
        elif entry is None:
            self.clearSelection()
        self.contextRequested.emit(entry, self.viewport().mapToGlobal(position))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            rows = sorted({i.row() for i in self.selectedIndexes()})
            if len(rows) == 1:
                entry = self.entry_at(rows[0])
                if entry is not None and getattr(entry, "is_dir", False):
                    self.entryActivated.emit(entry)
                    event.accept()
                    return
        super().keyPressEvent(event)

    # ------------------------------------------------------------- marquee
    def _selected_rows(self) -> set[int]:
        return {index.row() for index in self.selectedIndexes()}

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            if not self.indexAt(position).isValid() or self._in_gutter(position):
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self._marquee_additive = bool(
                    event.modifiers() & Qt.KeyboardModifier.ControlModifier
                )
                self._marquee_base_rows = (
                    self._selected_rows() if self._marquee_additive else set()
                )
                self._marquee_origin = position
                self._marquee_current = position
                self._marquee_rect = QRect()
                self._marquee_active = False
                self._marquee_timer.stop()
                if not self._marquee_additive:
                    with QSignalBlocker(self):
                        self.clearSelection()
                    self.selectionChanged.emit()
                self.viewport().setCursor(Qt.CursorShape.CrossCursor)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._marquee_origin is not None:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self._end_marquee()
                event.accept()
                return
            position = event.position().toPoint()
            if not self._marquee_active:
                delta = position - self._marquee_origin
                if delta.manhattanLength() < 4:
                    event.accept()
                    return
                self._marquee_active = True
            self._marquee_current = position
            self._update_marquee(position)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._marquee_origin is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                if self._marquee_active:
                    self._update_marquee(event.position().toPoint())
                self._end_marquee()
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def _update_marquee(self, position: QPoint):
        if self._marquee_origin is None:
            return
        viewport_rect = self.viewport().rect()
        self._marquee_rect = QRect(
            self._marquee_origin, position
        ).normalized().intersected(viewport_rect)
        self._apply_marquee_selection()
        self.viewport().update()
        if position.y() < 22 or position.y() > viewport_rect.height() - 22:
            if not self._marquee_timer.isActive():
                self._marquee_timer.start()
        else:
            self._marquee_timer.stop()

    def _apply_marquee_selection(self):
        rows = set(self._marquee_base_rows)
        if self._marquee_rect.isValid() and not self._marquee_rect.isNull():
            for row in range(self.rowCount()):
                row_rect = self.visualRect(self.model().index(row, 0))
                if not row_rect.isValid():
                    continue
                if (
                    row_rect.bottom() >= self._marquee_rect.top()
                    and row_rect.top() <= self._marquee_rect.bottom()
                ):
                    rows.add(row)
        if rows == self._selected_rows():
            return
        with QSignalBlocker(self):
            self.clearSelection()
            for row in sorted(rows):
                self.setRangeSelected(
                    QTableWidgetSelectionRange(
                        row, 0, row, max(0, self.columnCount() - 1)
                    ),
                    True,
                )
        self.selectionChanged.emit()

    def _auto_scroll_marquee(self):
        if (
            not self._marquee_active
            or self._marquee_origin is None
            or self._marquee_current is None
        ):
            self._marquee_timer.stop()
            return
        viewport_rect = self.viewport().rect()
        position = self._marquee_current
        scrollbar = self.verticalScrollBar()
        step = max(12, scrollbar.singleStep())
        if position.y() < 22:
            new_value = max(scrollbar.minimum(), scrollbar.value() - step)
        elif position.y() > viewport_rect.height() - 22:
            new_value = min(scrollbar.maximum(), scrollbar.value() + step)
        else:
            self._marquee_timer.stop()
            return
        if new_value == scrollbar.value():
            self._marquee_timer.stop()
            return
        scrollbar.setValue(new_value)
        self._marquee_rect = QRect(
            self._marquee_origin, position
        ).normalized().intersected(viewport_rect)
        self._apply_marquee_selection()
        self.viewport().update()

    def _end_marquee(self):
        self._marquee_timer.stop()
        self._marquee_origin = None
        self._marquee_current = None
        self._marquee_rect = QRect()
        self._marquee_active = False
        self._marquee_base_rows = set()
        self._marquee_additive = False
        self.viewport().unsetCursor()
        self.viewport().update()

    # ---------------------------------------------------------------- drags
    def startDrag(self, supported_actions):
        entries = self.selected_entries()
        if not entries:
            return
        payload = {
            "source": self.side,
            "paths": [str(entry.path) for entry in entries],
        }
        mime = QMimeData()
        mime.setData(MIME_TYPE, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        if self.side == "local":
            urls = [QUrl.fromLocalFile(str(entry.path)) for entry in entries]
            mime.setUrls(urls)
            mime.setText("\n".join(str(entry.path) for entry in entries))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self._drag_pixmap(len(entries)))
        drag.setHotSpot(QPoint(22, 20))
        drag.exec(Qt.DropAction.CopyAction)

    def _drag_pixmap(self, count: int) -> QPixmap:
        width = 116 if count > 1 else 96
        height = 40
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pixmap = QPixmap(round(width * dpr), round(height * dpr))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(77, 208, 194, 180), 1))
        painter.setBrush(QColor(18, 35, 51, 238))
        painter.drawRoundedRect(QRect(1, 1, width - 2, height - 2), 9, 9)
        icon = line_icon("upload" if self.side == "local" else "download", COLORS["accent"], 20).pixmap(20, 20)
        painter.drawPixmap(10, 10, icon)
        painter.setPen(QColor(COLORS["text"]))
        font = QFont(self.font())
        font.setPointSizeF(9.3)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        text = f"{count} 个项目" if count > 1 else "移动 / 复制"
        painter.drawText(
            QRect(36, 4, width - 44, height - 8),
            Qt.AlignmentFlag.AlignVCenter,
            text,
        )
        painter.end()
        return pixmap

    def _mime_paths(self, mime: QMimeData) -> tuple[str | None, list[str]]:
        if mime.hasFormat(MIME_TYPE):
            try:
                payload = json.loads(bytes(mime.data(MIME_TYPE)).decode("utf-8"))
                if isinstance(payload, dict):
                    return str(payload.get("source") or ""), [
                        str(path) for path in payload.get("paths", [])
                    ]
            except (ValueError, UnicodeDecodeError):
                return None, []
        if mime.hasUrls():
            paths = []
            for url in mime.urls():
                if url.isLocalFile():
                    path = url.toLocalFile()
                    if os.path.exists(path):
                        paths.append(path)
            return "local", paths
        return None, []

    def _drop_allowed(self, source: str | None, paths: list[str]) -> bool:
        if not self._drop_enabled or not paths:
            return False
        if source == "local":
            return self.side == "remote"
        if source == "remote":
            return self.side == "local"
        return False

    def _drop_target(self, position: QPoint) -> str:
        if self._in_gutter(position):
            return self.current_path
        index = self.indexAt(position)
        if index.isValid():
            entry = self.entry_at(index.row())
            if entry is not None and getattr(entry, "is_dir", False):
                return str(entry.path)
        return self.current_path

    def _update_drop_visual(self, position: QPoint):
        row = -1
        if not self._in_gutter(position):
            index = self.indexAt(position)
            if index.isValid():
                entry = self.entry_at(index.row())
                if entry is not None and getattr(entry, "is_dir", False):
                    row = index.row()
        current_dir = row < 0
        if row != self._drop_row or current_dir != self._drop_current_dir:
            self._drop_row = row
            self._drop_current_dir = current_dir
            self.viewport().update()

    def dragEnterEvent(self, event):
        source, paths = self._mime_paths(event.mimeData())
        if self._drop_allowed(source, paths):
            self._drag_active = True
            self._drop_row = -1
            self._drop_current_dir = False
            self._update_drop_visual(event.position().toPoint())
            self.dragActiveChanged.emit(True)
            self.viewport().update()
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            return
        event.ignore()

    def dragMoveEvent(self, event):
        source, paths = self._mime_paths(event.mimeData())
        if not self._drop_allowed(source, paths):
            event.ignore()
            return
        self._update_drop_visual(event.position().toPoint())
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self._reset_drag()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        source, paths = self._mime_paths(event.mimeData())
        if not self._drop_allowed(source, paths):
            self._reset_drag()
            event.ignore()
            return
        target = self._drop_target(event.position().toPoint())
        self._reset_drag()
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if self.side == "remote":
            self.uploadRequested.emit(paths, target)
        else:
            self.downloadRequested.emit(paths, target)

    def _reset_drag(self):
        self._drag_active = False
        self._drop_row = -1
        self._drop_current_dir = False
        self.dragActiveChanged.emit(False)
        self.viewport().update()


class FilePane(QFrame):
    """A complete local or device filesystem pane."""

    remotePathRequested = Signal(str, int)
    newFolderRequested = Signal(str)
    uploadRequested = Signal(list, str)
    downloadRequested = Signal(list, str)
    openLocalFile = Signal(str)
    remoteFileActivated = Signal(str)
    contextRequested = Signal(str, object, QPoint)
    errorOccurred = Signal(str)
    remoteRefreshNeeded = Signal()

    def __init__(self, side: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.side = side
        self.setObjectName("Pane")
        self.setProperty("dropActive", False)
        self._history: list[str] = []
        self._history_index = -1
        self._request_token = 0
        self._pending_mode = "push"
        self._pending_path = ""
        self._device_connected = side == "local"
        self._remote_busy = False
        self._all_entries: list[Any] = []
        self.device_menu_button: QToolButton | None = None
        self.current_path = os.path.expanduser("~") if side == "local" else "/"
        self._build_ui()
        self._connect_signals()
        self._update_nav_buttons()
        if side == "local":
            self.navigate_local(self.current_path, "reset")
        else:
            self.set_device_disconnected()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("PaneHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 14, 16, 9)
        header_layout.setSpacing(11)
        accent = QFrame()
        accent.setObjectName("PaneAccent")
        accent.setFixedSize(3, 34)
        accent.setStyleSheet(
            "background:#60a5fa;" if self.side == "local" else "background:#2dd4bf;"
        )
        header_layout.addWidget(accent)
        icon_label = QLabel()
        icon_label.setFixedSize(34, 34)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setStyleSheet(
            "background:#172942; border-radius:11px;"
            if self.side == "local"
            else "background:#12332e; border-radius:11px;"
        )
        icon = line_icon("computer" if self.side == "local" else "chip", COLORS["blue"] if self.side == "local" else COLORS["accent"], 21)
        icon_label.setPixmap(icon.pixmap(21, 21))
        header_layout.addWidget(icon_label)
        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(1)
        eyebrow = QLabel("LOCAL FILES" if self.side == "local" else "BOARD FILES")
        eyebrow.setObjectName("PaneEyebrow")
        title_box.addWidget(eyebrow)
        self.title_label = QLabel("本地文件" if self.side == "local" else "设备文件")
        self.title_label.setObjectName("PaneTitle")
        title_box.addWidget(self.title_label)
        header_layout.addLayout(title_box)
        header_layout.addStretch(1)
        self.state_badge = QLabel("本机" if self.side == "local" else "未连接")
        self.state_badge.setObjectName("StateBadge")
        if self.side == "local":
            self.state_badge.setProperty("state", "online")
        header_layout.addWidget(self.state_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        if self.side == "remote":
            self.device_menu_button = QToolButton()
            self.device_menu_button.setObjectName("IconButton")
            self.device_menu_button.setIcon(
                line_icon("more", COLORS["muted"], 18)
            )
            self.device_menu_button.setToolTip("设备操作与信息")
            self.device_menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.device_menu_button.setFixedSize(24, 24)
            self.device_menu_button.setPopupMode(
                QToolButton.ToolButtonPopupMode.InstantPopup
            )
            header_layout.addWidget(
                self.device_menu_button, 0, Qt.AlignmentFlag.AlignVCenter
            )
        layout.addWidget(header)

        self.meta_label = QLabel("本机磁盘" if self.side == "local" else "选择串口以连接 MicroPython 板卡")
        self.meta_label.setObjectName("PaneMeta")
        self.meta_label.setContentsMargins(74, 0, 16, 8)
        layout.addWidget(self.meta_label)

        nav = QHBoxLayout()
        nav.setContentsMargins(12, 0, 12, 9)
        nav.setSpacing(2)
        self.back_button = self._tool_button("chevron-left", "后退")
        self.forward_button = self._tool_button("chevron-right", "前进")
        self.up_button = self._tool_button("arrow-up", "上一级")
        self.home_button = self._tool_button("home", "主目录" if self.side == "local" else "设备根目录")
        nav.addWidget(self.back_button)
        nav.addWidget(self.forward_button)
        nav.addWidget(self.up_button)
        nav.addWidget(self.home_button)
        self.path_edit = QLineEdit()
        self.path_edit.setObjectName("PathEdit")
        self.path_edit.setClearButtonEnabled(False)
        self.path_edit.setPlaceholderText("路径")
        nav.addWidget(self.path_edit, 1)
        self.refresh_button = self._tool_button("refresh", "刷新")
        self.filter_button = self._tool_button("search", "筛选当前目录 (Ctrl+F)")
        self.filter_button.setCheckable(True)
        self.new_folder_button = self._tool_button("folder-plus", "新建文件夹")
        nav.addWidget(self.refresh_button)
        nav.addWidget(self.filter_button)
        nav.addWidget(self.new_folder_button)
        layout.addLayout(nav)

        self.filter_wrap = QWidget()
        filter_layout = QHBoxLayout(self.filter_wrap)
        filter_layout.setContentsMargins(12, 0, 12, 8)
        filter_layout.setSpacing(0)
        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("FilterEdit")
        self.filter_edit.setPlaceholderText("筛选当前目录（名称包含…）")
        self.filter_edit.setClearButtonEnabled(True)
        filter_layout.addWidget(self.filter_edit)
        self.filter_wrap.hide()
        layout.addWidget(self.filter_wrap)

        if self.side == "local":
            columns = [
                ColumnSpec("名称"),
                ColumnSpec("大小", 78, True),
                ColumnSpec("类型", 80),
                ColumnSpec("修改时间", 132),
            ]
        else:
            columns = [ColumnSpec("名称"), ColumnSpec("大小", 78, True), ColumnSpec("类型", 80)]
        self.table = FileTable(self.side, columns)
        self.table.setAcceptDrops(True)
        self.table.set_drop_enabled(self.side == "local")
        selection_hint = (
            "多选：在空白处或列表最左侧的空白边条按住左键拖动框选；"
            "Ctrl+单击加选/取消单项；Shift+单击连选。\n"
            "选中多项后，拖动任意已选项目即可一起拖拽。\n"
            "拖拽到最左侧空白边条（或列表空白处）会放到当前文件夹，"
            "不会进入文件夹行。"
        )
        self.table.setToolTip(selection_hint)
        self.table.viewport().setToolTip(selection_hint)
        layout.addWidget(self.table, 1)

        footer = QFrame()
        footer.setObjectName("PaneFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 8, 16, 9)
        footer_layout.setSpacing(8)
        self.footer_label = QLabel("—")
        self.footer_label.setObjectName("Muted")
        footer_layout.addWidget(self.footer_label)
        footer_layout.addStretch(1)
        self.storage_label = QLabel("—")
        self.storage_label.setObjectName("Faint")
        self.storage_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        footer_layout.addWidget(self.storage_label)
        self.storage_bar = QProgressBar()
        self.storage_bar.setObjectName("StorageBar")
        self.storage_bar.setRange(0, 1000)
        self.storage_bar.setTextVisible(False)
        self.storage_bar.setFixedWidth(66)
        footer_layout.addWidget(self.storage_bar)
        layout.addWidget(footer)

        self._refresh_disk_storage()

    def _tool_button(self, icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("IconButton")
        button.setIcon(line_icon(icon_name, COLORS["muted"], 19))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedSize(28, 28)
        return button

    def _connect_signals(self):
        self.back_button.clicked.connect(lambda: self._go_history(-1))
        self.forward_button.clicked.connect(lambda: self._go_history(1))
        self.up_button.clicked.connect(self._go_up)
        self.home_button.clicked.connect(self._go_home)
        self.refresh_button.clicked.connect(self.refresh)
        self.filter_button.toggled.connect(self._set_filter_open)
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.filter_edit.returnPressed.connect(self.table.setFocus)
        self.new_folder_button.clicked.connect(lambda: self.newFolderRequested.emit(self.side))
        self.path_edit.returnPressed.connect(self._path_entered)
        self.table.entryActivated.connect(self._entry_activated)
        self.table.contextRequested.connect(self._context_requested)
        self.table.uploadRequested.connect(self.uploadRequested.emit)
        self.table.downloadRequested.connect(self.downloadRequested.emit)
        self.table.selectionChanged.connect(self._update_footer)
        self.table.dragActiveChanged.connect(self._set_drop_active)

    # ---------------------------------------------------------------- events
    def _set_drop_active(self, active: bool):
        self.setProperty("dropActive", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def _path_entered(self):
        text = self.path_edit.text().strip()
        if not text:
            self.path_edit.setText(self.current_path)
            return
        if self.side == "local":
            self.navigate_local(text, "push")
        else:
            self.request_remote(text, "push")

    def _entry_activated(self, entry):
        if getattr(entry, "is_dir", False):
            if self.side == "local":
                self.navigate_local(entry.path, "push")
            else:
                self.request_remote(entry.path, "push")
        elif self.side == "local":
            self.openLocalFile.emit(str(entry.path))
        else:
            self.remoteFileActivated.emit(str(entry.path))

    def _context_requested(self, entry, global_pos: QPoint):
        self.contextRequested.emit(self.side, entry, global_pos)

    def _go_history(self, delta: int):
        target_index = self._history_index + delta
        if not (0 <= target_index < len(self._history)):
            return
        path = self._history[target_index]
        if self.side == "local":
            self.navigate_local(path, "back" if delta < 0 else "forward")
        else:
            self.request_remote(path, "back" if delta < 0 else "forward")

    def _go_up(self):
        if self.side == "local":
            parent = os.path.dirname(os.path.normpath(self.current_path))
            if parent and parent != self.current_path:
                self.navigate_local(parent, "push")
        else:
            parent = remote_parent(self.current_path)
            if parent != self.current_path:
                self.request_remote(parent, "push")

    def _go_home(self):
        if self.side == "local":
            self.navigate_local(os.path.expanduser("~"), "push")
        else:
            self.request_remote("/", "push")

    # -------------------------------------------------------------- filtering
    def focus_filter(self):
        if not self.filter_button.isEnabled():
            return
        if not self.filter_button.isChecked():
            self.filter_button.setChecked(True)
        else:
            self.filter_wrap.show()
            self.filter_edit.setFocus()
            self.filter_edit.selectAll()

    def _set_filter_open(self, opened: bool):
        self.filter_wrap.setVisible(opened)
        if opened:
            self.filter_edit.setFocus()
            self.filter_edit.selectAll()
        else:
            self.filter_edit.blockSignals(True)
            self.filter_edit.clear()
            self.filter_edit.blockSignals(False)
            self._apply_filter()

    def _reset_filter(self):
        self.filter_edit.blockSignals(True)
        self.filter_edit.clear()
        self.filter_edit.blockSignals(False)
        self.filter_button.blockSignals(True)
        self.filter_button.setChecked(False)
        self.filter_button.blockSignals(False)
        self.filter_wrap.hide()

    def _apply_filter(self):
        query = self.filter_edit.text().strip()
        needle = query.casefold()
        entries = self._all_entries
        visible = [
            entry
            for entry in entries
            if not needle or needle in str(entry.name).casefold()
        ]
        self.table.set_entries(visible, self.current_path)
        if query and not visible:
            self.table.set_empty_state(
                "没有匹配项", f"当前目录中没有名称包含“{query}”的项目"
            )
        elif not entries:
            if self.side == "local":
                self.table.set_empty_state(
                    "此文件夹为空", "将另一侧的文件拖到这里即可下载"
                )
            elif self._device_connected:
                self.table.set_empty_state(
                    "此文件夹为空", "将本地文件拖到这里即可上传"
                )
            else:
                self.table.set_empty_state(
                    "尚未连接设备", "在上方选择串口，然后点击“连接”"
                )
        self._update_footer()

    # --------------------------------------------------------------- local
    def navigate_local(self, path: str, mode: str = "push"):
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(path):
            self.errorOccurred.emit(f"本地文件夹不存在：{path}")
            self.path_edit.setText(self.current_path)
            return
        try:
            entries: list[LocalEntry] = []
            with os.scandir(path) as iterator:
                for item in iterator:
                    try:
                        is_dir = item.is_dir(follow_symlinks=False)
                        stat = item.stat(follow_symlinks=False)
                        size = 0 if is_dir else int(stat.st_size)
                        entries.append(
                            LocalEntry(
                                name=item.name,
                                path=item.path,
                                is_dir=is_dir,
                                size=size,
                                mtime=stat.st_mtime,
                            )
                        )
                    except OSError:
                        continue
        except OSError as exc:
            self.errorOccurred.emit(f"无法读取本地文件夹：{exc}")
            self.path_edit.setText(self.current_path)
            return
        self._apply_path(path, mode)
        self._all_entries = entries
        self._apply_filter()
        self._refresh_disk_storage()

    def _apply_path(self, path: str, mode: str):
        if mode == "reset":
            self._history = [path]
            self._history_index = 0
        elif mode == "push":
            if self.current_path != path or not self._history:
                self._history = self._history[: self._history_index + 1]
                self._history.append(path)
                self._history_index = len(self._history) - 1
        elif mode == "back":
            if self._history_index > 0:
                self._history_index -= 1
                path = self._history[self._history_index]
        elif mode == "forward":
            if self._history_index + 1 < len(self._history):
                self._history_index += 1
                path = self._history[self._history_index]
        self.current_path = path
        self.path_edit.setText(path)
        self.path_edit.setCursorPosition(0)
        self.path_edit.setToolTip(path)
        self.table.current_path = path
        self._update_nav_buttons()

    def _update_nav_buttons(self):
        ready = self._device_connected and not self._remote_busy
        self.back_button.setEnabled(ready and self._history_index > 0)
        self.forward_button.setEnabled(ready and self._history_index + 1 < len(self._history))
        if self.side == "local":
            parent = os.path.dirname(os.path.normpath(self.current_path))
            self.up_button.setEnabled(bool(parent and parent != self.current_path and ready))
        else:
            self.up_button.setEnabled(ready and self.current_path != "/")
        self.home_button.setEnabled(ready)
        self.refresh_button.setEnabled(ready)
        self.filter_button.setEnabled(ready)
        self.filter_edit.setEnabled(ready)
        self.new_folder_button.setEnabled(ready)
        self.path_edit.setEnabled(ready)
        self.table.setEnabled(ready)

    # -------------------------------------------------------------- remote
    def request_remote(self, path: str, mode: str = "push"):
        if not self._device_connected:
            return
        path = normalize_remote(path)
        self._request_token += 1
        token = self._request_token
        self._pending_mode = mode
        self._pending_path = path
        self._remote_busy = True
        self.state_badge.setText("读取中")
        self.state_badge.setProperty("state", "busy")
        self._repolish_badge()
        self.table.clear_entries()
        self.table.set_loading("正在读取设备目录…", path)
        self._update_nav_buttons()
        self.remotePathRequested.emit(path, token)

    def remote_loaded(self, path: str, token: int, entries: list[RemoteEntry]):
        if token != self._request_token:
            return
        self._remote_busy = False
        self._apply_path(normalize_remote(path), self._pending_mode)
        self.state_badge.setText("已连接")
        self.state_badge.setProperty("state", "online")
        self._repolish_badge()
        self.table.set_drop_enabled(True)
        self._all_entries = entries
        self._apply_filter()
        self._update_nav_buttons()

    def remote_failed(self, path: str, token: int, message: str):
        if token != self._request_token:
            return
        self._remote_busy = False
        self.state_badge.setText("读取失败")
        self.state_badge.setProperty("state", "error")
        self._repolish_badge()
        self._all_entries = []
        self.table.clear_entries()
        self.table.set_empty_state("无法读取目录", message)
        self.path_edit.setText(self.current_path)
        self.path_edit.setCursorPosition(0)
        self._update_nav_buttons()
        self.errorOccurred.emit(message)

    def refresh(self):
        if self.side == "local":
            self.navigate_local(self.current_path, "refresh")
        elif self._device_connected:
            self.request_remote(self.current_path, "refresh")

    def reload_remote(self):
        if self.side == "remote" and self._device_connected:
            self.request_remote(self.current_path, "refresh")

    def reset_remote_to_root(self):
        if self.side == "remote":
            self._history = []
            self._history_index = -1
            self.request_remote("/", "reset")

    # ------------------------------------------------------------ connection
    def set_device_connecting(self, port: str):
        if self.side != "remote":
            return
        self._device_connected = False
        self._remote_busy = True
        self.state_badge.setText("连接中")
        self.state_badge.setProperty("state", "busy")
        self._repolish_badge()
        self.meta_label.setText(f"正在打开串口 {port}…")
        self._all_entries = []
        self._reset_filter()
        self.table.clear_entries()
        self.table.set_loading(f"正在连接 {port}…", "mpytool 正在初始化高速传输通道")
        self.table.set_drop_enabled(False)
        self._update_nav_buttons()

    def set_device_connected(self, info: dict):
        if self.side != "remote":
            return
        self._device_connected = True
        self._remote_busy = False
        self.state_badge.setText("已连接")
        self.state_badge.setProperty("state", "online")
        self._repolish_badge()
        chip = info.get("chip") or info.get("platform") or "MicroPython"
        version = info.get("micropython") or ""
        meta = f"{chip} · MicroPython {version}".strip(" ·")
        self.meta_label.setText(meta)
        self.table.set_drop_enabled(True)
        self.table.set_empty_state("正在读取设备…", "连接成功")
        storage = info.get("storage") or {}
        self.set_storage(storage)
        self._update_nav_buttons()

    def set_device_disconnected(self):
        if self.side != "remote":
            return
        self._device_connected = False
        self._remote_busy = False
        self.current_path = "/"
        self._history = []
        self._history_index = -1
        self.path_edit.setText("/")
        self.path_edit.setCursorPosition(0)
        self.state_badge.setText("未连接")
        self.state_badge.setProperty("state", "")
        self._repolish_badge()
        self.meta_label.setText("选择串口以连接 MicroPython 板卡")
        self._all_entries = []
        self._reset_filter()
        self.table.clear_entries()
        self.table.set_empty_state("尚未连接设备", "在上方选择串口，然后点击“连接”")
        self.table.set_drop_enabled(False)
        self.storage_bar.setValue(0)
        self.storage_label.setText("—")
        self._update_nav_buttons()

    def set_remote_busy(self, busy: bool):
        if self.side != "remote":
            return
        self._remote_busy = busy
        if self._device_connected:
            self.state_badge.setText("传输中" if busy else "已连接")
            self.state_badge.setProperty("state", "busy" if busy else "online")
            self._repolish_badge()
        self._update_nav_buttons()

    def _repolish_badge(self):
        self.state_badge.style().unpolish(self.state_badge)
        self.state_badge.style().polish(self.state_badge)

    # --------------------------------------------------------------- footer
    def _update_footer(self):
        entries = self.table.entries
        total_size = sum(_entry_size(entry) for entry in entries)
        selected = self.table.selected_entries()
        if selected:
            selected_size = self.table.selected_bytes()
            text = f"已选择 {len(selected)} 项"
            if selected_size:
                text += f" · {human_size(selected_size)}"
        else:
            query = self.filter_edit.text().strip()
            if query and self._all_entries:
                text = f"{len(entries)} / {len(self._all_entries)} 个项目"
            else:
                text = f"{len(entries)} 个项目"
            if total_size:
                text += f" · {human_size(total_size)}"
        self.footer_label.setText(text)

    def _refresh_disk_storage(self):
        if self.side != "local":
            return
        try:
            usage = shutil.disk_usage(self.current_path)
            used = usage.total - usage.free
            percent = used / usage.total if usage.total else 0
            self.storage_bar.setValue(int(percent * 1000))
            self.storage_label.setText(f"{human_size(used)} / {human_size(usage.total)}")
            self.storage_bar.setToolTip(
                f"本地磁盘：已用 {human_size(used)}，剩余 {human_size(usage.free)}"
            )
        except OSError:
            self.storage_bar.setValue(0)
            self.storage_label.setText("—")

    def set_storage(self, storage: dict):
        if self.side != "remote":
            return
        total = int(storage.get("total") or 0)
        used = int(storage.get("used") or 0)
        percent = float(storage.get("percent") or 0)
        self.storage_bar.setValue(max(0, min(1000, int(percent * 10))))
        if total:
            self.storage_label.setText(f"{human_size(used)} / {human_size(total)}")
            self.storage_bar.setToolTip(
                f"设备空间：已用 {human_size(used)}，剩余 {human_size(max(0, total-used))}"
            )
        else:
            self.storage_label.setText("—")
            self.storage_bar.setToolTip("设备空间信息不可用")

    def set_actions_enabled(self, enabled: bool):
        self._device_connected = enabled if self.side == "remote" else self._device_connected
        self._update_nav_buttons()

    def focus_table(self):
        self.table.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def selected_entries(self):
        return self.table.selected_entries()

    def selected_paths(self):
        return self.table.selected_paths()

    @property
    def is_loading(self) -> bool:
        return bool(self._remote_busy)


class TransferPanel(QFrame):
    """Compact overall + per-file progress display for uploads/downloads."""

    cancelRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TransferPanel")
        self._active = False
        self._direction = ""
        self._total_bytes = 0
        self._current_file = ""
        self._build_ui()
        self.set_idle()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 10, 15, 11)
        layout.setSpacing(12)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(38, 38)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet("background:#143330; border-radius:12px;")
        self.icon_label.setPixmap(line_icon("upload", COLORS["accent"], 22).pixmap(22, 22))
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignVCenter)

        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(4)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.title_label = QLabel("传输队列空闲")
        self.title_label.setObjectName("TransferTitle")
        top.addWidget(self.title_label)
        self.stats_label = QLabel("拖拽文件到另一侧，或使用中间的传输按钮")
        self.stats_label.setObjectName("TransferStats")
        top.addWidget(self.stats_label)
        top.addStretch(1)
        self.percent_label = QLabel("")
        self.percent_label.setObjectName("TransferPercent")
        top.addWidget(self.percent_label)
        self.cancel_button = QToolButton()
        self.cancel_button.setObjectName("CancelButton")
        self.cancel_button.setText("取消")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.setToolTip("在当前文件结束后取消传输")
        self.cancel_button.clicked.connect(self.cancelRequested.emit)
        top.addWidget(self.cancel_button)
        content.addLayout(top)

        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 1000)
        self.overall_bar.setValue(0)
        self.overall_bar.setTextVisible(False)
        content.addWidget(self.overall_bar)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(8)
        self.file_label = QLabel("等待传输")
        self.file_label.setObjectName("TransferFile")
        self.file_label.setMinimumWidth(60)
        bottom.addWidget(self.file_label, 1)
        self.file_percent = QLabel("")
        self.file_percent.setObjectName("TransferStats")
        bottom.addWidget(self.file_percent)
        content.addLayout(bottom)

        self.file_bar = QProgressBar()
        self.file_bar.setObjectName("FileProgress")
        self.file_bar.setRange(0, 1000)
        self.file_bar.setValue(0)
        self.file_bar.setTextVisible(False)
        content.addWidget(self.file_bar)
        layout.addLayout(content, 1)

    def _set_icon(self, name: str, color: str, background: str):
        self.icon_label.setPixmap(line_icon(name, color, 22).pixmap(22, 22))
        self.icon_label.setStyleSheet(f"background:{background}; border-radius:12px;")

    def begin(self, direction: str, plan):
        self._active = True
        self._show_progress(True)
        self._direction = direction
        self._total_bytes = plan.total_bytes
        self._current_file = ""
        self.title_label.setText(
            f"正在{'上传' if direction == 'upload' else '下载'} "
            f"{plan.file_count} 个文件"
        )
        self.stats_label.setText(
            f"{human_size(plan.total_bytes)} · 准备中 · "
            f"{'本机 → 设备' if direction == 'upload' else '设备 → 本机'}"
        )
        self.percent_label.setText("0%")
        self.overall_bar.setValue(0)
        self.file_bar.setValue(0)
        self.file_percent.setText("")
        self.file_label.setText("正在准备…")
        self.file_label.setToolTip("")
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        color = COLORS["accent"] if direction == "upload" else COLORS["blue"]
        self._set_icon(
            "upload" if direction == "upload" else "download",
            color,
            "#143330" if direction == "upload" else "#172b45",
        )

    def preparing(self, direction: str, count: int, target: str):
        self._active = True
        self._show_progress(True)
        self.file_bar.setVisible(False)
        self._direction = direction
        self._total_bytes = 0
        self.title_label.setText(
            f"正在准备{'上传' if direction == 'upload' else '下载'} {count} 项"
        )
        self.stats_label.setText(f"正在扫描目标：{target}")
        self.percent_label.setText("")
        self.overall_bar.setValue(0)
        self.file_bar.setValue(0)
        self.file_percent.setText("")
        self.file_label.setText("正在检查文件与同名项…")
        self.file_label.setToolTip("")
        self.cancel_button.setVisible(False)
        self.cancel_button.setEnabled(False)
        color = COLORS["accent"] if direction == "upload" else COLORS["blue"]
        self._set_icon(
            "upload" if direction == "upload" else "download",
            color,
            "#143330" if direction == "upload" else "#172b45",
        )

    def set_cancelling(self):
        if not self._active:
            return
        self.title_label.setText("正在取消…")
        self.cancel_button.setEnabled(False)

    def update_progress(self, payload: dict):
        if not self._active:
            return
        phase = payload.get("phase", "transfer")
        total = int(payload.get("total_bytes") or self._total_bytes or 0)
        done = int(payload.get("done_bytes") or 0)
        percent = format_percent(done, total)
        self.overall_bar.setValue(percent * 10)
        self.percent_label.setText(f"{percent}%")
        file_size = int(payload.get("file_size") or 0)
        file_done = int(payload.get("file_done") or 0)
        if phase == "preparing":
            file_percent_value = 0
            self.file_bar.setValue(0)
        elif file_size > 0:
            file_percent_value = format_percent(file_done, file_size)
            self.file_bar.setValue(file_percent_value * 10)
        elif phase in ("file_done", "skipped"):
            file_percent_value = 100
            self.file_bar.setValue(1000)
        elif phase == "error":
            file_percent_value = 0
            self.file_bar.setValue(0)
        else:
            file_percent_value = 0
            self.file_bar.setValue(0)
        file_name = payload.get("file_name") or ""
        file_index = int(payload.get("file_index") or 0)
        file_total = int(payload.get("file_total") or 0)
        name_prefix = f"{file_index}/{file_total}  " if file_total else ""
        if file_name:
            self._current_file = file_name
            self.file_label.setText(name_prefix + file_name)
            self.file_label.setToolTip(file_name)
        if phase == "preparing":
            self.file_label.setText("正在准备目标文件夹…")
        elif phase in ("skipped", "error"):
            label = "跳过" if phase == "skipped" else "失败"
            self.file_label.setText(f"{label} · {file_name}")
        speed = float(payload.get("speed") or 0)
        elapsed = float(payload.get("elapsed") or 0)
        speed_text = human_speed(speed)
        remaining = max(0, total - done)
        eta = remaining / speed if speed > 0 else None
        stats = f"{human_size(done)} / {human_size(total)} · {speed_text}"
        if eta is not None and phase not in ("done", "cancelled"):
            stats += f" · 剩余 {format_duration(eta)}"
        if phase == "done":
            stats = f"{human_size(total)} · 用时 {format_duration(elapsed)}"
        self.stats_label.setText(stats)
        if file_size and phase in ("transfer", "file_done"):
            self.file_percent.setText(f"{file_percent_value}%")
        elif phase == "skipped":
            self.file_percent.setText("已跳过")
        elif phase == "error":
            self.file_percent.setText("失败")
        elif phase == "done":
            self.file_percent.setText("")
        self.percent_label.setText(f"{percent}%")

    def finish(self, result):
        self._active = False
        self._show_progress(True)
        self.cancel_button.setVisible(False)
        self.cancel_button.setEnabled(False)
        self.file_bar.setValue(1000 if not result.canceled else self.file_bar.value())
        if result.canceled:
            self.title_label.setText("传输已取消")
            self.stats_label.setText(result.summary)
            self.percent_label.setText("—")
            self._set_icon("close", COLORS["red"], "#361f27")
        elif result.failed:
            self.title_label.setText("传输结束，有文件失败")
            self.stats_label.setText(result.summary)
            self.percent_label.setText("!")
            self._set_icon("close", COLORS["red"], "#361f27")
        else:
            self.title_label.setText("传输完成")
            self.stats_label.setText(
                f"{result.summary} · 用时 {format_duration(result.elapsed)}"
            )
            self.overall_bar.setValue(1000)
            self.percent_label.setText("100%")
            self._set_icon("check", COLORS["green"], "#15342a")
        self.file_label.setText(
            "已取消当前传输" if result.canceled else "所有项目已处理完毕"
        )
        self.file_label.setToolTip("")
        self.file_percent.setText("")
        self.file_bar.setVisible(False)

    def fail(self, message: str):
        self._active = False
        self._show_progress(True)
        self.file_bar.setVisible(False)
        self.cancel_button.setVisible(False)
        self.cancel_button.setEnabled(False)
        self.title_label.setText("传输无法开始")
        self.stats_label.setText(message)
        self.percent_label.setText("!")
        self._set_icon("close", COLORS["red"], "#361f27")
        self.file_label.setText("请检查设备连接或目标文件夹")
        self.file_bar.setValue(0)

    def set_idle(self):
        self._active = False
        self._show_progress(False)
        self._total_bytes = 0
        self.title_label.setText("传输队列空闲")
        self.stats_label.setText("拖拽文件到另一侧，或使用中间的传输按钮")
        self.percent_label.setText("")
        self.overall_bar.setValue(0)
        self.file_bar.setValue(0)
        self.file_label.setText("等待传输")
        self.file_label.setToolTip("")
        self.file_percent.setText("")
        self.cancel_button.setVisible(False)
        self.cancel_button.setEnabled(False)
        self._set_icon("upload", COLORS["accent"], "#143330")

    def _show_progress(self, visible: bool):
        self.overall_bar.setVisible(visible)
        self.file_label.setVisible(visible)
        self.file_percent.setVisible(visible)
        self.file_bar.setVisible(visible)

    @property
    def is_active(self) -> bool:
        return self._active
