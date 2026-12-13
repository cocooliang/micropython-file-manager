"""Tests for the per-pane file filter."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from mpy_file_manager.theme import apply_theme
from mpy_file_manager.widgets import FilePane


def visible_names(pane):
    return [entry.name for entry in pane.table.entries]


def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    temp = tempfile.mkdtemp(prefix="mpy-filter-test-")
    with open(os.path.join(temp, "alpha.py"), "w", encoding="utf-8") as handle:
        handle.write("print('a')\n")
    with open(os.path.join(temp, "beta.txt"), "w", encoding="utf-8") as handle:
        handle.write("beta\n")
    os.mkdir(os.path.join(temp, "gamma文件夹"))

    window = QWidget()
    window.resize(760, 560)
    layout = QVBoxLayout(window)
    pane = FilePane("local")
    layout.addWidget(pane)
    window.show()
    pane.navigate_local(temp, "reset")
    QTest.qWait(100)
    print("initial", visible_names(pane), flush=True)
    assert sorted(visible_names(pane)) == ["alpha.py", "beta.txt", "gamma文件夹"]
    assert not pane.filter_wrap.isVisible()

    pane.focus_filter()
    QTest.qWait(50)
    assert pane.filter_wrap.isVisible()
    pane.filter_edit.setText("beta")
    QTest.qWait(50)
    print("beta filter", visible_names(pane), pane.footer_label.text(), flush=True)
    assert visible_names(pane) == ["beta.txt"]
    assert "1 / 3" in pane.footer_label.text()

    pane.filter_edit.setText("不存在")
    QTest.qWait(50)
    print("no match", visible_names(pane), pane.table.empty_title, flush=True)
    assert visible_names(pane) == []
    assert pane.table.empty_title == "没有匹配项"

    pane.filter_edit.clear()
    QTest.qWait(50)
    assert sorted(visible_names(pane)) == ["alpha.py", "beta.txt", "gamma文件夹"]

    pane.filter_button.setChecked(False)
    QTest.qWait(50)
    assert not pane.filter_wrap.isVisible()
    assert not pane.filter_edit.text()

    window.close()
    QTest.qWait(100)
    shutil.rmtree(temp, ignore_errors=True)
    print("FILTER TEST PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
