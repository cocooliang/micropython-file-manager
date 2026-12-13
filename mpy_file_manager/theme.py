"""Application palette and stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

COLORS = {
    "bg": "#0b1220",
    "panel": "#111c2e",
    "panel_alt": "#0e1828",
    "elevated": "#17253a",
    "border": "#23344e",
    "border_soft": "#1b2a40",
    "text": "#e6eef9",
    "muted": "#8598b3",
    "faint": "#5c6f8b",
    "accent": "#2dd4bf",
    "accent_soft": "#173f3c",
    "blue": "#60a5fa",
    "green": "#4ade80",
    "amber": "#fbbf24",
    "red": "#f87171",
}


APP_STYLESHEET = """
* {
    font-family: "Segoe UI Variable Text", "Microsoft YaHei UI", "Segoe UI";
    font-size: 13px;
    color: #e6eef9;
    outline: none;
}
QMainWindow, QWidget#AppRoot {
    background-color: #0b1220;
}
QLabel {
    background: transparent;
}
QFrame#TopBar {
    background: transparent;
    border: none;
}
QLabel#AppTitle {
    font-size: 20px;
    font-weight: 700;
    color: #f8fafc;
}
QLabel#AppSubtitle {
    font-size: 11px;
    color: #8295b0;
}
QLabel#EngineBadge {
    background-color: #11312f;
    color: #5eead4;
    border: 1px solid #1f4e4a;
    border-radius: 10px;
    padding: 4px 9px;
    font-size: 10px;
    font-weight: 600;
}
QLabel#StateBadge {
    background-color: #201f2b;
    color: #aab7c8;
    border: 1px solid #333345;
    border-radius: 9px;
    padding: 3px 8px;
    font-size: 10px;
    font-weight: 600;
}
QLabel#StateBadge[state="online"] {
    background-color: #10332c;
    color: #6ee7b7;
    border-color: #1c5145;
}
QLabel#StateBadge[state="busy"] {
    background-color: #322d16;
    color: #fcd34d;
    border-color: #604f1a;
}
QLabel#StateBadge[state="error"] {
    background-color: #371c24;
    color: #fca5a5;
    border-color: #642c38;
}
QFrame#Pane {
    background-color: #111c2e;
    border: 1px solid #22334b;
    border-radius: 16px;
}
QFrame#Pane[dropActive="true"] {
    border: 1px solid #2dd4bf;
    background-color: #12222f;
}
QFrame#PaneHeader {
    background: transparent;
    border: none;
}
QFrame#PaneAccent {
    border: none;
    border-radius: 2px;
}
QLabel#PaneEyebrow {
    color: #7890ad;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 2px;
}
QLabel#PaneTitle {
    color: #f1f5f9;
    font-size: 16px;
    font-weight: 650;
}
QLabel#PaneMeta {
    color: #8094af;
    font-size: 11px;
}
QLabel#SectionLabel {
    color: #8da1bc;
    font-size: 11px;
    font-weight: 600;
}
QLabel#Muted {
    color: #8598b3;
    font-size: 11px;
}
QLabel#Faint {
    color: #607590;
    font-size: 10px;
}
QLabel#Strong {
    color: #e8f1fb;
    font-weight: 600;
}
QLabel#TransferTitle {
    font-size: 14px;
    font-weight: 650;
    color: #edf5ff;
}
QLabel#TransferPercent {
    color: #5eead4;
    font-size: 14px;
    font-weight: 700;
}
QLabel#TransferFile {
    color: #cdd9e8;
    font-size: 11px;
}
QLabel#TransferStats {
    color: #7f93ae;
    font-size: 11px;
}
QLineEdit#PathEdit {
    background-color: #0b1626;
    border: 1px solid #263a54;
    border-radius: 8px;
    padding: 5px 9px;
    min-height: 20px;
    color: #b8cae0;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 11px;
    selection-background-color: #1b4d4b;
}
QLineEdit#PathEdit:focus {
    border: 1px solid #2dd4bf;
    background-color: #0c192b;
}
QLineEdit#FilterEdit {
    background-color: #0d1b2c;
    border: 1px solid #2a405d;
    border-radius: 7px;
    padding: 4px 9px;
    min-height: 18px;
    color: #c8d9ec;
    font-size: 11px;
    selection-background-color: #1b4d4b;
}
QLineEdit#FilterEdit:focus {
    border: 1px solid #2dd4bf;
    background-color: #0f2033;
}
QToolButton#IconButton {
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 4px;
}
QToolButton#IconButton:hover {
    background-color: #1a2b43;
}
QToolButton#IconButton:pressed {
    background-color: #223752;
}
QToolButton#IconButton:checked {
    background-color: #173f3c;
    border: 1px solid #2b6a63;
}
QToolButton#IconButton:disabled {
    background: transparent;
}
QToolButton#OverflowButton {
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 3px;
}
QToolButton#OverflowButton:hover {
    background-color: #1a2b43;
}
QPushButton#ConnectButton {
    background-color: #2dd4bf;
    color: #062a28;
    border: none;
    border-radius: 9px;
    padding: 7px 16px;
    font-size: 12px;
    font-weight: 700;
    min-height: 20px;
}
QPushButton#ConnectButton:hover {
    background-color: #5eead4;
}
QPushButton#ConnectButton:pressed {
    background-color: #14b8a6;
}
QPushButton#ConnectButton:disabled {
    background-color: #1b2b3d;
    color: #60748d;
}
QPushButton#ConnectButton[connected="true"] {
    background-color: #162b30;
    color: #fca5a5;
    border: 1px solid #38555d;
}
QPushButton#ConnectButton[connected="true"]:hover {
    background-color: #1d3439;
    border-color: #f87171;
}
QComboBox#PortCombo {
    background-color: #0d192a;
    border: 1px solid #293c57;
    border-radius: 9px;
    padding: 6px 30px 6px 10px;
    min-height: 22px;
    color: #cfdeee;
    font-size: 12px;
}
QComboBox#PortCombo:hover {
    border-color: #3b5675;
}
QComboBox#PortCombo:focus {
    border-color: #2dd4bf;
}
QComboBox#PortCombo:disabled {
    color: #637792;
    background-color: #101a28;
}
QComboBox#PortCombo::drop-down {
    border: none;
    width: 24px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}
QComboBox#PortCombo::down-arrow {
    image: none;
}
QComboBox QAbstractItemView {
    background-color: #111d2f;
    border: 1px solid #2b405b;
    border-radius: 8px;
    padding: 4px;
    selection-background-color: #173f3c;
    selection-color: #d7fffa;
    outline: none;
}
QToolButton#TransferButton {
    background-color: #15263a;
    border: 1px solid #28425c;
    border-radius: 14px;
    padding: 9px;
    color: #dfe9f5;
}
QToolButton#TransferButton:hover {
    background-color: #1b3348;
    border-color: #2dd4bf;
}
QToolButton#TransferButton:pressed {
    background-color: #234357;
}
QToolButton#TransferButton:disabled {
    background-color: #111c2b;
    border-color: #1d2b3f;
    color: #5c7089;
}
QLabel#TransferButtonLabel {
    color: #8fa4bf;
    font-size: 10px;
    font-weight: 600;
}
QTableWidget {
    background: transparent;
    border: none;
    border-radius: 0px;
    alternate-background-color: #0f1a2b;
    selection-background-color: #153b43;
    selection-color: #f0fdfa;
    outline: none;
    gridline-color: transparent;
}
QTableWidget::item {
    padding: 0px 6px;
    border: none;
    border-bottom: 1px solid #162236;
}
QTableWidget::item:hover {
    background-color: #16283d;
}
QTableWidget::item:selected {
    background-color: #153b43;
    color: #f0fdfa;
}
QHeaderView {
    background: transparent;
}
QHeaderView::section {
    background-color: transparent;
    color: #7187a5;
    padding: 6px 6px 5px 6px;
    border: none;
    border-bottom: 1px solid #203149;
    font-size: 10px;
    font-weight: 700;
}
QHeaderView::section:hover {
    color: #9fb4ce;
}
QTableCornerButton::section {
    background: transparent;
    border: none;
}
QFrame#PaneFooter {
    background: transparent;
    border: none;
    border-top: 1px solid #1d2c43;
}
QProgressBar {
    background-color: #1a293d;
    border: none;
    border-radius: 3px;
    min-height: 7px;
    max-height: 7px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #14b8a6, stop:1 #38bdf8);
}
QProgressBar#FileProgress {
    min-height: 5px;
    max-height: 5px;
}
QProgressBar#FileProgress::chunk {
    background-color: #2dd4bf;
}
QProgressBar#StorageBar {
    min-height: 5px;
    max-height: 5px;
    background-color: #203148;
}
QProgressBar#StorageBar::chunk {
    background-color: #5b7fa8;
}
QFrame#TransferPanel {
    background-color: #111c2e;
    border: 1px solid #22344e;
    border-radius: 14px;
}
QToolButton#CancelButton {
    background: transparent;
    border: 1px solid #3b2b38;
    border-radius: 7px;
    color: #fca5a5;
    padding: 4px 10px;
    font-size: 11px;
}
QToolButton#CancelButton:hover {
    background-color: #2b1b23;
    border-color: #7f3a46;
}
QToolButton#CancelButton:disabled {
    color: #61738a;
    border-color: #263448;
}
QStatusBar {
    background-color: transparent;
    color: #6e8199;
    font-size: 10px;
    border-top: 1px solid #172337;
}
QStatusBar::item {
    border: none;
}
QMenu {
    background-color: #132033;
    border: 1px solid #2b405a;
    border-radius: 10px;
    padding: 5px;
}
QMenu::item {
    padding: 7px 28px 7px 12px;
    border-radius: 6px;
    color: #cbd9e9;
    font-size: 12px;
}
QMenu::item:selected {
    background-color: #1a3e43;
    color: #ecfeff;
}
QMenu::item:disabled {
    color: #60748d;
}
QMenu::separator {
    height: 1px;
    background-color: #24364e;
    margin: 5px 8px;
}
QToolTip {
    background-color: #162338;
    color: #d7e5f5;
    border: 1px solid #2d4562;
    border-radius: 6px;
    padding: 5px 7px;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #2a405c;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #3c587a;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 9px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #2a405c;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QMessageBox {
    background-color: #111c2e;
}
QMessageBox QLabel {
    color: #e6eef9;
    min-width: 320px;
}
QMessageBox QPushButton {
    background-color: #1a2b43;
    border: 1px solid #2c4260;
    border-radius: 7px;
    padding: 6px 14px;
    min-width: 64px;
}
QMessageBox QPushButton:hover {
    background-color: #223a56;
}
QInputDialog QLabel {
    color: #dfeaf7;
    font-size: 13px;
}
QInputDialog QLineEdit {
    background-color: #0b1626;
    border: 1px solid #2dd4bf;
    border-radius: 7px;
    padding: 5px 8px;
    color: #e9f2fc;
    selection-background-color: #1b4d4b;
}
QInputDialog QPushButton {
    background-color: #1a2b43;
    border: 1px solid #2c4260;
    border-radius: 7px;
    padding: 5px 14px;
    min-width: 62px;
}
QInputDialog QPushButton:hover {
    background-color: #223a56;
    border-color: #3d5c7d;
}
QDialog {
    background-color: #101b2b;
}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(COLORS["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(COLORS["panel_alt"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(COLORS["panel"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(COLORS["elevated"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(COLORS["panel"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(COLORS["red"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#153b43"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#f0fdfa"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(COLORS["faint"]))
    app.setPalette(palette)
    app.setStyleSheet(APP_STYLESHEET)
