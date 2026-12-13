import os
import sys
import time
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import (
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QMouseEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTableWidgetSelectionRange, QVBoxLayout, QWidget

from mpy_file_manager.theme import apply_theme
from mpy_file_manager.widgets import MIME_TYPE, ColumnSpec, FileTable, LocalEntry


class TestTable(FileTable):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.drag_paths = None
        self.drag_called = False

    def startDrag(self, supported_actions):
        self.drag_paths = self.selected_paths()
        self.drag_called = True
        # Do not open a real QDrag in this automated test.


def event(kind, position, button, buttons, modifiers=Qt.KeyboardModifier.NoModifier):
    return QMouseEvent(
        kind,
        QPointF(position),
        QPointF(position),
        button,
        buttons,
        modifiers,
    )


def selected_rows(table):
    return sorted({index.row() for index in table.selectedIndexes()})


def click(table, row, modifiers=Qt.KeyboardModifier.NoModifier):
    point = table.visualRect(table.model().index(row, table.name_column)).center()
    print(
        "click row", row, "point", point.toTuple(),
        "scroll", table.verticalScrollBar().value(),
        "current", table.currentRow(),
        flush=True,
    )
    QTest.mouseClick(
        table.viewport(), Qt.MouseButton.LeftButton, modifiers, point
    )
    QTest.qWait(30)
    print(
        " -> selected", selected_rows(table),
        "current", table.currentRow(),
        "scroll", table.verticalScrollBar().value(),
        flush=True,
    )


def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    window = QWidget()
    window.setWindowTitle("selection test")
    window.resize(760, 720)
    layout = QVBoxLayout(window)
    table = TestTable(
        "local",
        [
            ColumnSpec("名称"),
            ColumnSpec("大小", 80, True),
            ColumnSpec("类型", 80),
            ColumnSpec("修改时间", 130),
        ],
    )
    layout.addWidget(table)
    entries = [
        LocalEntry(
            name=f"file-{i:02d}.py",
            path=f"C:/tmp/file-{i:02d}.py",
            is_dir=False,
            size=1000 + i,
            mtime=time.time(),
        )
        for i in range(12)
    ]
    window.show()
    table.set_entries(entries)
    QTest.qWait(100)
    print("viewport", table.viewport().size().toTuple(), flush=True)
    print("last row rect", table.visualRect(table.model().index(11, table.name_column)).getRect(), flush=True)

    # Ctrl click two rows
    click(table, 1)
    click(table, 3, Qt.KeyboardModifier.ControlModifier)
    click(table, 5, Qt.KeyboardModifier.ControlModifier)
    print("after ctrl clicks", selected_rows(table), flush=True)
    assert selected_rows(table) == [1, 3, 5]

    # Ctrl click selected row toggles off
    click(table, 3, Qt.KeyboardModifier.ControlModifier)
    print("after ctrl toggle", selected_rows(table), flush=True)
    assert selected_rows(table) == [1, 5]

    # Shift click extends a fresh range from 5 to 8.
    table.clearSelection()
    click(table, 5)
    click(table, 8, Qt.KeyboardModifier.ShiftModifier)
    print("after shift click", selected_rows(table), flush=True)
    assert selected_rows(table) == [5, 6, 7, 8]

    # Press and drag a selected row. The drag payload must include all selected
    # rows, not just the row under the mouse.
    row_rect = table.visualRect(table.model().index(6, table.name_column))
    QTest.mousePress(table.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, row_rect.center())
    QTest.qWait(30)
    print("after press selected row", selected_rows(table), flush=True)
    press_kept = selected_rows(table) == [5, 6, 7, 8]
    QTest.mouseMove(table.viewport(), row_rect.center() + QPoint(0, -70), 80)
    QTest.qWait(100)
    print("drag called", table.drag_called, "paths", table.drag_paths, flush=True)
    assert table.drag_called, "dragging a selected row did not start a drag"
    assert len(table.drag_paths or []) == 4, table.drag_paths
    QTest.mouseRelease(table.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, row_rect.center())
    QTest.qWait(30)
    print("after release", selected_rows(table), "press_kept", press_kept, flush=True)

    # Marquee from blank area below rows into the list
    table.clearSelection()
    last_rect = table.visualRect(table.model().index(11, table.name_column))
    start_y = min(table.viewport().height() - 5, last_rect.bottom() + 20)
    start = QPoint(120, start_y)
    end = QPoint(
        280,
        table.visualRect(table.model().index(2, table.name_column)).top() + 3,
    )
    print("marquee", start, end, flush=True)
    table.mousePressEvent(event(QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    table.mouseMoveEvent(event(QEvent.Type.MouseMove, QPoint(200, start_y - 10), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    table.mouseMoveEvent(event(QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    marquee_rows = selected_rows(table)
    print("after marquee", marquee_rows, flush=True)
    window.grab().save("screenshots/selection_marquee.png")
    table.mouseReleaseEvent(event(QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    assert selected_rows(table) == marquee_rows
    assert marquee_rows and marquee_rows[0] in (2, 3)
    assert max(marquee_rows) >= 9

    # The left gutter is always available as a marquee origin, even while it
    # overlays a row. This handles the "list completely full" case.
    table.clearSelection()
    gutter_start = QPoint(
        5,
        table.visualRect(
            table.model().index(7, table.name_column)
        ).center().y(),
    )
    gutter_end = QPoint(
        300,
        table.visualRect(
            table.model().index(3, table.name_column)
        ).center().y(),
    )
    table.mousePressEvent(
        event(
            QEvent.Type.MouseButtonPress,
            gutter_start,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        )
    )
    table.mouseMoveEvent(
        event(
            QEvent.Type.MouseMove,
            gutter_end,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        )
    )
    gutter_rows = selected_rows(table)
    table.mouseReleaseEvent(
        event(
            QEvent.Type.MouseButtonRelease,
            gutter_end,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        )
    )
    print("gutter marquee", gutter_rows, flush=True)
    assert gutter_rows == [3, 4, 5, 6, 7]

    # Ctrl-marquee keeps the prior selection and adds newly covered rows.
    table.clearSelection()
    table.setRangeSelected(
        QTableWidgetSelectionRange(0, 0, 0, table.columnCount() - 1), True
    )
    before = selected_rows(table)
    table.mousePressEvent(event(QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier))
    table.mouseMoveEvent(event(QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier))
    after = selected_rows(table)
    table.mouseReleaseEvent(event(QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier))
    print("ctrl marquee before", before, "after", after, flush=True)
    assert 0 in after and after != before

    # Ctrl+A selects all rows.
    table.clearSelection()
    table.setFocus()
    QTest.keyClick(table, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.qWait(30)
    all_rows = selected_rows(table)
    print("after ctrl+a", all_rows, flush=True)
    assert all_rows == list(range(len(entries)))

    # Dropping into the left gutter must target the current directory, even
    # when the point is vertically over a file row.
    table.current_path = "C:/current"
    dropped = []
    table.downloadRequested.connect(
        lambda paths, target: dropped.append((paths, target))
    )
    mime = QMimeData()
    mime.setData(
        MIME_TYPE,
        json.dumps(
            {"source": "remote", "paths": ["/remote/sample.bin"]}
        ).encode("utf-8"),
    )
    gutter_drop_point = QPoint(
        5,
        table.visualRect(
            table.model().index(4, table.name_column)
        ).center().y(),
    )
    enter = QDragEnterEvent(
        gutter_drop_point,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    table.dragEnterEvent(enter)
    move = QDragMoveEvent(
        gutter_drop_point,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    table.dragMoveEvent(move)
    print(
        "gutter drop visual", table._drop_current_dir, table._drop_row,
        flush=True,
    )
    assert enter.isAccepted() and move.isAccepted()
    assert table._drop_current_dir and table._drop_row == -1
    drop = QDropEvent(
        QPointF(gutter_drop_point),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    table.dropEvent(drop)
    print("gutter drop result", dropped, "accepted", drop.isAccepted(), flush=True)
    assert drop.isAccepted()
    assert dropped == [(["/remote/sample.bin"], "C:/current")]

    drag_pixmap = table._drag_pixmap(4)
    print(
        "drag pixmap physical", drag_pixmap.size().toTuple(),
        "dpr", drag_pixmap.devicePixelRatio(),
        "logical", drag_pixmap.deviceIndependentSize().toTuple(),
        flush=True,
    )
    assert drag_pixmap.devicePixelRatio() == table.devicePixelRatioF()
    assert round(drag_pixmap.deviceIndependentSize().width()) == 116

    print("SELECTION TEST PASSED", flush=True)
    window.close()
    QTest.qWait(100)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
