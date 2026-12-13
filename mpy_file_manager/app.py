"""Main window and application flow."""

from __future__ import annotations

import importlib.metadata
import os
import subprocess
import traceback

from PySide6.QtCore import QPoint, QPointF, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QKeySequence,
    QPainter,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from serial.tools import list_ports

from .device import DeviceConnectionLost, TransferPlan, TransferResult
from .icons import app_icon, line_icon
from .service import DeviceService
from .theme import COLORS
from .utils import human_size, join_remote, normalize_remote, remote_parent
from .widgets import FilePane, TransferPanel

APP_NAME = "mPy 文件管理器"
ORG_NAME = "mPyTools"
SETTINGS_APP = "mPyFileManager"


def _exception_chain(error: BaseException):
    """Yield an exception and its causes exactly once."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _is_access_denied(error: BaseException) -> bool:
    for item in _exception_chain(error):
        text = str(item).lower()
        if (
            "permissionerror" in text
            or "access is denied" in text
            or "拒绝访问" in text
            or "permission denied" in text
        ):
            return True
    return False


class PortComboBox(QComboBox):
    """Combo box with a hand-painted chevron that matches the dark theme."""

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(COLORS["muted"] if self.isEnabled() else COLORS["faint"])
        painter.setPen(QPen(color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x = self.width() - 16.0
        y = self.height() / 2.0 + 1.0
        painter.drawLine(QPointF(x - 4.0, y - 2.0), QPointF(x, y + 2.0))
        painter.drawLine(QPointF(x, y + 2.0), QPointF(x + 4.0, y - 2.0))
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setObjectName("MainWindow")
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1000, 650)
        self.resize(1200, 720)

        self._settings = QSettings(ORG_NAME, SETTINGS_APP)
        self._auto_connect_preference = self._settings.value(
            "autoConnect", True, type=bool
        )
        self._auto_connect_enabled = self._auto_connect_preference and not bool(
            os.environ.get("MPY_MANAGER_NO_AUTOCONNECT")
        )
        self._saved_port = str(self._settings.value("lastPort", "") or "")
        self._device_info: dict = {}
        self._connected = False
        self._connecting = False
        self._operation_busy = False
        self._transfer_active = False
        self._closing = False
        self._pending_plan: TransferPlan | None = None
        self._port_entries = []
        self._connection_lost_alert = False

        self.service = DeviceService(self)
        self._build_ui()
        self._wire_signals()
        self._install_shortcuts()
        self._restore_settings()
        self._refresh_ports(initial=True, prefer_connected=False)
        self._update_connection_controls()
        self._update_action_buttons()
        self._status("就绪，等待连接设备")
        self._set_header_state("未连接", "")
        self.local_pane.focus_table()
        QTimer.singleShot(320, self._auto_connect)

    # ------------------------------------------------------------------- UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(20, 14, 20, 12)
        top_layout.setSpacing(10)

        logo = QLabel()
        logo.setFixedSize(42, 42)
        logo.setPixmap(app_icon().pixmap(40, 40))
        top_layout.addWidget(logo)
        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(0)
        title_label = QLabel("mPy 文件管理器")
        title_label.setObjectName("AppTitle")
        title_box.addWidget(title_label)
        subtitle = QLabel("MicroPython 设备文件管理 · mpytool 高速传输")
        subtitle.setObjectName("AppSubtitle")
        title_box.addWidget(subtitle)
        top_layout.addLayout(title_box)
        top_layout.addStretch(1)

        self.engine_badge = QLabel("mpytool · 高速传输")
        self.engine_badge.setObjectName("EngineBadge")
        self.engine_badge.setToolTip("底层使用 mpytool 的分块、Base64 与 deflate 压缩传输")
        top_layout.addWidget(self.engine_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        separator = QFrame()
        separator.setFixedSize(1, 26)
        separator.setStyleSheet("background:#22324a; border:none;")
        top_layout.addSpacing(4)
        top_layout.addWidget(separator)
        top_layout.addSpacing(3)

        self.state_badge = QLabel("未连接")
        self.state_badge.setObjectName("StateBadge")
        top_layout.addWidget(self.state_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.refresh_ports_button = QToolButton()
        self.refresh_ports_button.setObjectName("IconButton")
        self.refresh_ports_button.setIcon(line_icon("refresh", COLORS["muted"], 18))
        self.refresh_ports_button.setToolTip("重新扫描串口")
        self.refresh_ports_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_ports_button.setFixedSize(28, 28)
        top_layout.addWidget(self.refresh_ports_button)

        self.port_combo = PortComboBox()
        self.port_combo.setObjectName("PortCombo")
        self.port_combo.setMinimumWidth(220)
        self.port_combo.setMaximumWidth(310)
        self.port_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.port_combo.setMinimumContentsLength(24)
        self.port_combo.setToolTip("选择 MicroPython 板卡所在的串口")
        top_layout.addWidget(self.port_combo)

        self.connect_button = QPushButton("连接")
        self.connect_button.setObjectName("ConnectButton")
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.setMinimumWidth(76)
        top_layout.addWidget(self.connect_button)
        main_layout.addWidget(top_bar)

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(18, 5, 18, 10)
        body_layout.setSpacing(12)
        self.local_pane = FilePane("local")
        self.remote_pane = FilePane("remote")
        self._build_device_menu()
        self.local_pane.setMinimumWidth(380)
        self.remote_pane.setMinimumWidth(380)
        body_layout.addWidget(self.local_pane, 1)

        actions_box = QWidget()
        actions_box.setFixedWidth(74)
        actions_layout = QVBoxLayout(actions_box)
        actions_layout.setContentsMargins(7, 0, 7, 0)
        actions_layout.setSpacing(10)
        actions_layout.addStretch(1)
        self.upload_button = self._transfer_button(
            "to-device", "上传", "上传所选本地文件到设备 (Ctrl+U)"
        )
        self.download_button = self._transfer_button(
            "to-local", "下载", "下载所选设备文件到本地 (Ctrl+D)"
        )
        actions_layout.addWidget(self.upload_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.upload_caption = QLabel("本机 → 设备")
        self.upload_caption.setObjectName("Faint")
        self.upload_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        actions_layout.addWidget(self.upload_caption)
        actions_layout.addSpacing(7)
        actions_layout.addWidget(self.download_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.download_caption = QLabel("设备 → 本机")
        self.download_caption.setObjectName("Faint")
        self.download_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        actions_layout.addWidget(self.download_caption)
        actions_layout.addStretch(1)
        body_layout.addWidget(actions_box)
        body_layout.addWidget(self.remote_pane, 1)
        main_layout.addWidget(body, 1)

        transfer_wrap = QWidget()
        transfer_layout = QVBoxLayout(transfer_wrap)
        transfer_layout.setContentsMargins(18, 0, 18, 10)
        transfer_layout.setSpacing(0)
        self.transfer_panel = TransferPanel()
        transfer_layout.addWidget(self.transfer_panel)
        main_layout.addWidget(transfer_wrap)

        status_bar = QStatusBar()
        status_bar.setSizeGripEnabled(False)
        self.setStatusBar(status_bar)
        self.engine_status = QLabel(self._engine_version_text())
        self.engine_status.setObjectName("Faint")
        status_bar.addPermanentWidget(self.engine_status)

    def _transfer_button(self, icon_name: str, text: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("TransferButton")
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setIcon(line_icon(icon_name, COLORS["accent"], 23))
        button.setIconSize(QSize(23, 23))
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedSize(58, 58)
        return button

    def _build_device_menu(self):
        self.device_menu = QMenu(self)
        self.stop_action = QAction(
            line_icon("stop", COLORS["muted"], 16), "停止运行", self
        )
        self.restart_action = QAction(
            line_icon("refresh", COLORS["muted"], 16), "重启并运行", self
        )
        self.device_info_action = QAction(
            line_icon("chip", COLORS["muted"], 16), "设备信息", self
        )
        self.about_action = QAction(app_icon(), "关于 mPy 文件管理器", self)
        self.stop_action.triggered.connect(self._stop_device_program)
        self.restart_action.triggered.connect(self._restart_device_program)
        self.device_info_action.triggered.connect(self._show_device_info)
        self.about_action.triggered.connect(self._show_about)
        self.device_menu.addAction(self.stop_action)
        self.device_menu.addAction(self.restart_action)
        self.device_menu.addSeparator()
        self.device_menu.addAction(self.device_info_action)
        self.device_menu.addSeparator()
        self.device_menu.addAction(self.about_action)
        if self.remote_pane.device_menu_button is not None:
            self.remote_pane.device_menu_button.setMenu(self.device_menu)

    # ------------------------------------------------------------- signals
    def _wire_signals(self):
        self.connect_button.clicked.connect(self._toggle_connection)
        self.refresh_ports_button.clicked.connect(self._refresh_ports)
        self.port_combo.activated.connect(lambda _index: self._update_connection_controls())
        self.upload_button.clicked.connect(self._upload_selected)
        self.download_button.clicked.connect(self._download_selected)
        self.transfer_panel.cancelRequested.connect(self._cancel_transfer)

        self.local_pane.uploadRequested.connect(self._start_upload)
        self.local_pane.downloadRequested.connect(self._start_download)
        self.local_pane.openLocalFile.connect(self._open_local_file)
        self.local_pane.contextRequested.connect(self._show_context_menu)
        self.local_pane.newFolderRequested.connect(self._new_folder)
        self.local_pane.errorOccurred.connect(lambda message: self._show_error("本地文件", message))
        self.local_pane.table.selectionChanged.connect(self._update_action_buttons)

        self.remote_pane.uploadRequested.connect(self._start_upload)
        self.remote_pane.downloadRequested.connect(self._start_download)
        self.remote_pane.remoteFileActivated.connect(self._download_remote_file)
        self.remote_pane.remotePathRequested.connect(self._load_remote_path)
        self.remote_pane.contextRequested.connect(self._show_context_menu)
        self.remote_pane.newFolderRequested.connect(self._new_folder)
        self.remote_pane.errorOccurred.connect(lambda message: self._status(message))
        self.remote_pane.table.selectionChanged.connect(self._update_action_buttons)

        self.service.progress.connect(self._on_transfer_progress)

    def _install_shortcuts(self):
        def shortcut(sequence, slot, parent=None, context=Qt.ShortcutContext.WindowShortcut):
            sc = QShortcut(QKeySequence(sequence), parent or self)
            sc.setContext(context)
            sc.activated.connect(slot)
            return sc

        shortcut("Ctrl+U", self._upload_selected)
        shortcut("Ctrl+D", self._download_selected)
        shortcut("F5", self._refresh_all)
        shortcut("Ctrl+Shift+N", self._new_folder_focused)
        shortcut("Ctrl+L", self._focus_path)
        shortcut("Ctrl+F", self._focus_filter)
        shortcut(Qt.Key.Key_Delete, self._delete_remote_selected, self.remote_pane,
                 Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut(Qt.Key.Key_F2, self._rename_remote_selected, self.remote_pane,
                 Qt.ShortcutContext.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------- settings
    def _restore_settings(self):
        geometry = self._settings.value("windowGeometry")
        if geometry is not None:
            try:
                self.restoreGeometry(geometry)
            except Exception:
                pass
        else:
            screen = self.screen() or QApplication.primaryScreen()
            if screen is not None:
                available = screen.availableGeometry()
                width = min(1210, max(1000, available.width() - 50))
                height = min(730, max(650, available.height() - 40))
                self.resize(width, height)
                self.move(
                    available.center().x() - self.width() // 2,
                    available.center().y() - self.height() // 2,
                )
        local_path = str(self._settings.value("localPath", "") or "")
        fallback = os.path.expanduser("~")
        if local_path and os.path.isdir(local_path):
            self.local_pane.navigate_local(local_path, "reset")
        else:
            self.local_pane.navigate_local(fallback, "reset")

    def _save_settings(self):
        try:
            self._settings.setValue("windowGeometry", self.saveGeometry())
            self._settings.setValue("lastPort", self._selected_port() or self._saved_port)
            self._settings.setValue("localPath", self.local_pane.current_path)
            self._settings.setValue("autoConnect", self._auto_connect_preference)
            self._settings.sync()
        except Exception:
            pass

    # --------------------------------------------------------------- ports
    def _port_sort_key(self, port):
        description = (port.description or "").lower()
        device = port.device or ""
        if port.device == self._saved_port:
            return (0, device)
        if port.vid in (0x1A86, 0x10C4, 0x0403):
            return (1, device)
        if "ch340" in description or "cp210" in description or "usb" in description:
            return (2, device)
        return (4, device)

    def _refresh_ports(self, *_args, initial=False, prefer_connected=False):
        if self._connected or self._connecting:
            return
        previous = self._selected_port()
        try:
            ports = list(list_ports.comports())
        except Exception as exc:
            ports = []
            self._status(f"扫描串口失败：{exc}")
        ports.sort(key=self._port_sort_key)
        self._port_entries = ports
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for port in ports:
            description = (port.description or "").strip()
            if description.lower() in ("n/a", "n/a (n/a)"):
                description = ""
            label = port.device if not description else f"{port.device}  ·  {description}"
            self.port_combo.addItem(label, port.device)
            tooltip = f"{port.device}\n{port.description or ''}\n{port.hwid or ''}".strip()
            self.port_combo.setItemData(
                self.port_combo.count() - 1, tooltip, Qt.ItemDataRole.ToolTipRole
            )
        if ports:
            desired = None
            if previous:
                desired = next((i for i, p in enumerate(ports) if p.device == previous), None)
            if desired is None and self._saved_port:
                desired = next((i for i, p in enumerate(ports) if p.device == self._saved_port), None)
            if desired is None:
                desired = next((i for i, p in enumerate(ports) if p.device == "COM7"), None)
            if desired is None:
                desired = 0
            self.port_combo.setCurrentIndex(desired)
            self.port_combo.setEnabled(True)
        else:
            self.port_combo.addItem("未发现串口", None)
            self.port_combo.setEnabled(False)
        self.port_combo.blockSignals(False)
        if not ports:
            if not initial:
                self._status("未发现可用串口，请检查 USB 连接")
        elif initial and self._saved_port:
            pass
        self._update_connection_controls()

    def _selected_port(self) -> str | None:
        data = self.port_combo.currentData()
        return str(data) if data else None

    def _update_connection_controls(self):
        has_port = bool(self._port_entries)
        controls_locked = self._operation_busy
        self.port_combo.setEnabled(
            not self._connected and not self._connecting and not controls_locked and has_port
        )
        self.refresh_ports_button.setEnabled(
            not self._connected and not self._connecting and not controls_locked
        )
        self.connect_button.setEnabled(
            not self._connecting
            and not controls_locked
            and (self._connected or has_port)
        )
        if self._connecting:
            self.connect_button.setText("连接中…")
            self.connect_button.setProperty("connected", False)
        elif self._connected:
            self.connect_button.setText("断开")
            self.connect_button.setProperty("connected", True)
        else:
            self.connect_button.setText("连接")
            self.connect_button.setProperty("connected", False)
        self.connect_button.style().unpolish(self.connect_button)
        self.connect_button.style().polish(self.connect_button)
        self._update_device_menu_actions()

    def _update_device_menu_actions(self):
        ready = (
            self._connected
            and not self._operation_busy
            and not self._transfer_active
            and not self.remote_pane.is_loading
        )
        self.stop_action.setEnabled(ready)
        self.restart_action.setEnabled(ready)
        self.device_info_action.setEnabled(ready)

    def _update_action_buttons(self):
        ready = (
            self._connected
            and not self._operation_busy
            and not self._transfer_active
            and not self.remote_pane.is_loading
        )
        local_selected = bool(self.local_pane.selected_entries())
        remote_selected = bool(self.remote_pane.selected_entries())
        self.upload_button.setEnabled(ready and local_selected)
        self.download_button.setEnabled(ready and remote_selected)
        self.upload_button.setIcon(
            line_icon(
                "to-device",
                COLORS["accent"] if (ready and local_selected) else COLORS["faint"],
                23,
            )
        )
        self.download_button.setIcon(
            line_icon(
                "to-local",
                COLORS["accent"] if (ready and remote_selected) else COLORS["faint"],
                23,
            )
        )
        if not self._connected:
            self.upload_button.setToolTip("请先连接 MicroPython 设备")
            self.download_button.setToolTip("请先连接 MicroPython 设备")
        elif self._operation_busy or self._transfer_active:
            self.upload_button.setToolTip("当前有传输或设备操作正在进行")
            self.download_button.setToolTip("当前有传输或设备操作正在进行")
        elif not local_selected:
            self.upload_button.setToolTip("请先在左侧选择本地文件或文件夹 (Ctrl+U)")
        else:
            self.upload_button.setToolTip("上传所选本地文件到设备 (Ctrl+U)")
        if self._connected and not (self._operation_busy or self._transfer_active) and not remote_selected:
            self.download_button.setToolTip("请先在右侧选择设备文件或文件夹 (Ctrl+D)")
        elif self._connected and not (self._operation_busy or self._transfer_active):
            self.download_button.setToolTip("下载所选设备文件到本地 (Ctrl+D)")
        self._update_device_menu_actions()

    # ------------------------------------------------------------ connection
    def _toggle_connection(self):
        if self._connected:
            self._disconnect_device()
        else:
            self._connect_device()

    def _connect_device(self):
        if self._connected or self._connecting or self._operation_busy:
            return
        port = self._selected_port()
        if not port:
            self._status("请选择串口")
            return
        self._connecting = True
        self._connection_lost_alert = False
        self.remote_pane.set_device_connecting(port)
        self._set_header_state("连接中", "busy")
        self._status(f"正在通过 mpytool 连接 {port}…")
        self._update_connection_controls()
        self.service.connect_device(
            port,
            lambda info: self._on_connected(port, info),
            lambda error: self._on_connect_error(port, error),
        )

    def _on_connected(self, port: str, info: dict):
        if self._closing:
            return
        self._connecting = False
        self._connected = True
        self._saved_port = port
        self._device_info = dict(info or {})
        self.remote_pane.set_device_connected(self._device_info)
        self.remote_pane.reset_remote_to_root()
        self._set_header_state("已连接", "online")
        self.setWindowTitle(f"{APP_NAME} · {port}")
        chip = self._device_info.get("chip") or self._device_info.get("platform") or "MicroPython"
        version = self._device_info.get("micropython") or ""
        compression = "deflate 压缩" if self._device_info.get("compression") else "标准编码"
        self.engine_badge.setToolTip(
            f"mpytool 高速引擎 · {self._device_info.get('chunk_size', 0) // 1024} KB 分块 · {compression}"
        )
        self._status(
            f"已连接 {port} · {chip} · MicroPython {version} · "
            f"{self._device_info.get('chunk_size', 0) // 1024} KB 分块"
        )
        self.engine_status.setText(self._engine_version_text(self._device_info))
        self._update_connection_controls()
        self._update_action_buttons()
        self._refresh_storage()

    def _on_connect_error(self, port: str, error: BaseException):
        self._connecting = False
        self._connected = False
        self.remote_pane.set_device_disconnected()
        busy = _is_access_denied(error)
        port_present = any(item.device == port for item in self._port_entries)
        self._set_header_state("连接失败", "error")
        self._update_connection_controls()
        self._update_action_buttons()
        if busy:
            self._status(f"{port} 被其他程序占用，连接失败")
            title = "串口被占用"
            message = f"无法打开 {port}：该串口正被其他程序占用。"
            hint = (
                "同一个 COM 串口在 Windows 下同一时间只能由一个程序打开。"
                "VSCode 中的 MicroPython / Pymakr REPL、串口监视器，以及 Thonny、"
                "mpremote 等都会独占串口。\n\n"
                "请先在 VSCode 中断开 REPL / 关闭串口监视器（必要时关闭 VSCode），"
                "然后点击“重试连接”。"
            )
        elif not port_present:
            self._status(f"系统中未找到 {port}")
            title = "串口不存在"
            message = f"系统中未找到串口 {port}。"
            hint = (
                "请检查 USB 数据线是否连接、CH340 驱动是否正常，"
                "然后点击右上角的刷新按钮重新扫描串口。"
            )
        else:
            self._status(f"连接 {port} 失败")
            title = "无法连接设备"
            message = f"无法通过 {port} 连接 MicroPython 设备。"
            hint = (
                "请确认板卡已上电、REPL 可正常访问，"
                "并确认串口没有被 VSCode、Thonny、mpremote 等程序占用。"
            )
        detail = "".join(
            traceback.format_exception(type(error), error, error.__traceback__)
        )
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setText(message)
        box.setInformativeText(hint)
        if detail:
            box.setDetailedText(detail)
        retry_button = box.addButton("重试连接", QMessageBox.ButtonRole.AcceptRole)
        close_button = box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(retry_button)
        box.setEscapeButton(close_button)
        box.exec()
        if box.clickedButton() is retry_button and not self._closing:
            QTimer.singleShot(80, self._connect_device)

    def _disconnect_device(self):
        if not self._connected or self._operation_busy or self._transfer_active:
            return
        self._set_header_state("断开中", "busy")
        self.connect_button.setEnabled(False)
        self.service.disconnect_device(
            lambda _result: self._on_disconnected(),
            lambda error: self._on_disconnected(error),
        )

    def _on_disconnected(self, error: BaseException | None = None):
        self._connected = False
        self._connecting = False
        self._device_info = {}
        self.remote_pane.set_device_disconnected()
        self._set_header_state("未连接", "")
        self.setWindowTitle(APP_NAME)
        self.engine_badge.setToolTip("底层使用 mpytool 的分块、Base64 与 deflate 压缩传输")
        self.engine_status.setText(self._engine_version_text())
        self._update_connection_controls()
        self._update_action_buttons()
        if error is None:
            self._status("设备已断开")
        else:
            self._status("设备连接已关闭")
            self._show_error("断开连接时发生错误", "串口连接已关闭。", error)

    def _handle_connection_lost(self, error: BaseException):
        if not self._connected:
            return
        self._connected = False
        self._connecting = False
        self._operation_busy = False
        self._transfer_active = False
        self.remote_pane.set_device_disconnected()
        self.remote_pane.set_remote_busy(False)
        self._set_header_state("连接中断", "error")
        self.setWindowTitle(APP_NAME)
        self._update_connection_controls()
        self._update_action_buttons()
        self._status("设备连接已中断")
        if not self._connection_lost_alert:
            self._connection_lost_alert = True
            self._show_error(
                "设备连接中断",
                "与 MicroPython 设备的串口连接已中断。请重新插拔设备或检查串口后重试。",
                error,
            )
        self.service.disconnect_device(lambda _r: None, lambda _e: None)

    # --------------------------------------------------------- device actions
    def _stop_device_program(self, *_args):
        if not self._connected or self._operation_busy or self._transfer_active:
            return
        self._begin_remote_operation("正在停止设备上运行的程序…")
        self.service.stop_program(
            lambda _result: self._finish_remote_operation("已停止设备上运行的程序"),
            self._on_remote_operation_error,
        )

    def _restart_device_program(self, *_args):
        if not self._connected or self._operation_busy or self._transfer_active:
            return
        box = QMessageBox(self)
        box.setWindowTitle("重启板卡")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("重启板卡并运行 boot.py / main.py？")
        box.setInformativeText(
            "板卡会退出文件管理模式，本工具将断开串口。"
            "重启完成后可以再次连接。"
        )
        restart_button = box.addButton(
            "重启并断开", QMessageBox.ButtonRole.AcceptRole
        )
        cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.setEscapeButton(cancel_button)
        box.exec()
        if box.clickedButton() is not restart_button:
            return
        self._operation_busy = True
        self.remote_pane.set_remote_busy(True)
        self._set_header_state("重启中", "busy")
        self._update_connection_controls()
        self._update_action_buttons()
        self._status("正在重启板卡…")
        self.service.restart_and_disconnect(
            self._on_restart_finished, self._on_restart_error
        )

    def _on_restart_finished(self, _result):
        self._operation_busy = False
        self._transfer_active = False
        self._connected = False
        self._connecting = False
        self._device_info = {}
        self.remote_pane.set_device_disconnected()
        self._set_header_state("未连接", "")
        self.setWindowTitle(APP_NAME)
        self.engine_status.setText(self._engine_version_text())
        self._update_connection_controls()
        self._update_action_buttons()
        self._status("板卡已重启并运行 main.py，本工具已断开")

    def _on_restart_error(self, error: BaseException):
        self._operation_busy = False
        self._transfer_active = False
        self._connected = False
        self._connecting = False
        self._device_info = {}
        self.remote_pane.set_device_disconnected()
        self._set_header_state("未连接", "")
        self.setWindowTitle(APP_NAME)
        self.engine_status.setText(self._engine_version_text())
        self._update_connection_controls()
        self._update_action_buttons()
        self._status("重启板卡时连接已关闭")
        self._show_error(
            "重启板卡失败",
            "板卡复位时串口已关闭，请按板卡上的复位键或重新上电后再连接。",
            error,
        )

    def _show_device_info(self, *_args):
        if not self._connected:
            return
        info = self._device_info
        chip = info.get("chip") or info.get("platform") or "—"
        version = info.get("micropython") or "—"
        uid = info.get("unique_id") or "—"
        memory = info.get("memory") or {}
        mem_free = int(memory.get("free") or 0)
        mem_total = int(memory.get("total") or 0)
        mem_line = "—"
        if mem_total > 0:
            mem_line = (
                f"{human_size(mem_free)} 可用 / {human_size(mem_total)} "
                f"({mem_free * 100 / mem_total:.1f}% 空闲)"
            )
        storage = info.get("storage") or {}
        fs_total = int(storage.get("total") or 0)
        fs_free = int(storage.get("free") or 0)
        fs_line = "—"
        if fs_total > 0:
            fs_line = (
                f"{human_size(fs_total - fs_free)} 已用 / {human_size(fs_total)} "
                f"({fs_free * 100 / fs_total:.1f}% 空闲)"
            )
        compression = "deflate 开启" if info.get("compression") else "未启用"
        chunk_kb = int(info.get("chunk_size") or 0) / 1024
        lines = [
            f"端口：{info.get('port') or '—'}",
            f"芯片：{chip}",
            f"平台：{info.get('platform') or '—'}",
            f"MicroPython：{version}",
            f"唯一 ID：{uid}",
            "",
            f"RAM：{mem_line}",
            f"文件系统：{fs_line}",
            "",
            f"传输分块：{chunk_kb:g} KB",
            f"压缩：{compression}",
            f"串口速率：{info.get('baudrate') or 115200} baud",
        ]
        box = QMessageBox(self)
        box.setWindowTitle("设备信息")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("\n".join(lines))
        box.exec()

    def _show_about(self, *_args):
        try:
            from . import __version__

            version = __version__
        except Exception:
            version = "?"
        try:
            mpytool_version = importlib.metadata.version("mpytool")
        except importlib.metadata.PackageNotFoundError:
            mpytool_version = "2.x"
        box = QMessageBox(self)
        box.setWindowTitle("关于 mPy 文件管理器")
        box.setIconPixmap(app_icon().pixmap(64, 64))
        box.setText(f"mPy 文件管理器 v{version}")
        box.setInformativeText(
            "面向 MicroPython 的图形化文件管理器。\n\n"
            f"传输引擎：mpytool {mpytool_version}\n"
            "界面：PySide6 / Qt 6\n"
            "许可证：MIT\n\n"
            "专注双向拖拽、批量传输、压缩加速和清晰的高 DPI 界面。"
        )
        box.exec()

    # ----------------------------------------------------------- navigation
    def _load_remote_path(self, path: str, token: int):
        if not self._connected:
            return
        self._update_action_buttons()

        def on_success(entries):
            if self._closing:
                return
            self.remote_pane.remote_loaded(path, token, entries)
            self._update_action_buttons()

        def on_error(error):
            if self._closing:
                return
            message = self._error_message(error)
            self.remote_pane.remote_failed(path, token, message)
            self._update_action_buttons()
            if isinstance(error, DeviceConnectionLost):
                self._handle_connection_lost(error)
            else:
                self._status(f"读取设备目录失败：{message}")

        self.service.list_remote(path, on_success, on_error)

    def _refresh_remote(self):
        if self._connected and not self._operation_busy:
            self.remote_pane.reload_remote()

    def _refresh_storage(self):
        if not self._connected:
            return

        def ok(storage):
            if not self._closing:
                self._device_info["storage"] = storage
                self.remote_pane.set_storage(storage)

        def err(_error):
            pass

        self.service.refresh_storage(ok, err)

    def _refresh_remote_after_change(self):
        if not self._connected:
            return
        self.remote_pane.set_remote_busy(False)
        self.remote_pane.reload_remote()
        self._refresh_storage()

    # -------------------------------------------------------------- transfer
    def _start_upload(self, sources, target=None):
        if not self._connected:
            self._status("请先连接设备")
            return
        if self._operation_busy or self._transfer_active:
            self._status("当前已有传输或设备操作正在进行")
            return
        sources = [str(source) for source in sources if source]
        if not sources:
            return
        if target is None:
            target = self.remote_pane.current_path
        target = normalize_remote(str(target))
        self._operation_busy = True
        self._set_header_state("准备上传", "busy")
        self.remote_pane.set_remote_busy(True)
        self.transfer_panel.preparing("upload", len(sources), target)
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(f"正在准备上传到 {target}…")
        self.service.prepare_upload(
            sources,
            target,
            self._on_upload_plan_ready,
            self._on_transfer_prepare_error,
        )

    def _start_download(self, sources, target=None):
        if not self._connected:
            self._status("请先连接设备")
            return
        if self._operation_busy or self._transfer_active:
            self._status("当前已有传输或设备操作正在进行")
            return
        sources = [str(source) for source in sources if source]
        if not sources:
            return
        if target is None:
            target = self.local_pane.current_path
        target = os.path.abspath(os.path.expanduser(str(target)))
        if not os.path.isdir(target):
            self._show_error("下载失败", f"本地目标文件夹不存在：\n{target}")
            return
        self._operation_busy = True
        self._set_header_state("准备下载", "busy")
        self.remote_pane.set_remote_busy(True)
        self.transfer_panel.preparing("download", len(sources), target)
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(f"正在准备下载到 {target}…")
        self.service.prepare_download(
            sources,
            target,
            self._on_download_plan_ready,
            self._on_transfer_prepare_error,
        )

    def _on_upload_plan_ready(self, plan: TransferPlan):
        self._handle_plan(plan)

    def _on_download_plan_ready(self, plan: TransferPlan):
        self._handle_plan(plan)

    def _handle_plan(self, plan: TransferPlan):
        self._pending_plan = plan
        if plan.blocked:
            preview = "\n".join(plan.blocked[:8])
            more = "\n…" if len(plan.blocked) > 8 else ""
            self._abort_transfer_prepare(
                "目标位置存在无法覆盖的类型冲突：\n"
                f"{preview}{more}\n\n请先重命名或删除这些项目。",
                failing=True,
            )
            return
        overwrite = self._ask_conflict_policy(plan)
        if overwrite is None:
            self._abort_transfer_prepare("已取消传输", failing=False)
            return
        self._execute_plan(plan, overwrite)

    def _ask_conflict_policy(self, plan: TransferPlan) -> bool | None:
        if not plan.conflicts:
            return False
        box = QMessageBox(self)
        box.setWindowTitle("发现同名项目")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"目标位置已有 {len(plan.conflicts)} 个同名项目。")
        box.setInformativeText(
            "覆盖：用新内容替换同名文件；跳过：只传输不冲突的项目。"
            "如果同名项目是文件夹与文件互相冲突，请先手动处理。"
        )
        details = "\n".join(plan.conflicts[:40])
        if len(plan.conflicts) > 40:
            details += f"\n… 另有 {len(plan.conflicts) - 40} 项"
        box.setDetailedText(details)
        overwrite_button = box.addButton("覆盖", QMessageBox.ButtonRole.AcceptRole)
        skip_button = box.addButton("跳过同名", QMessageBox.ButtonRole.ActionRole)
        cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(skip_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is overwrite_button:
            return True
        if clicked is skip_button:
            return False
        if clicked is cancel_button or clicked is None:
            return None
        return None

    def _execute_plan(self, plan: TransferPlan, overwrite: bool):
        self._transfer_active = True
        self._operation_busy = True
        self.transfer_panel.begin(plan.direction, plan)
        self.remote_pane.set_remote_busy(True)
        self._set_header_state("传输中", "busy")
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(
            f"正在{'上传' if plan.direction == 'upload' else '下载'} "
            f"{plan.file_count} 个文件，共 {human_size(plan.total_bytes)}"
        )
        self.service.execute_plan(
            plan,
            overwrite,
            self._on_transfer_finished,
            self._on_transfer_error,
        )

    def _on_transfer_progress(self, payload: dict):
        self.transfer_panel.update_progress(payload)

    def _on_transfer_finished(self, result: TransferResult):
        self._operation_busy = False
        self._transfer_active = False
        self._pending_plan = None
        self.transfer_panel.finish(result)
        if self._connected:
            self.remote_pane.set_remote_busy(False)
            self._set_header_state("已连接", "online")
        else:
            self._set_header_state("未连接", "")
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(result.summary)
        if result.direction == "download":
            self.local_pane.navigate_local(self.local_pane.current_path, "refresh")
        self._refresh_remote_after_change()
        if result.errors:
            self._show_error(
                "部分文件传输失败" if not result.canceled else "传输已取消",
                f"{result.summary}\n\n成功传输的项目已保留，失败项可从列表中查看。",
                details="\n".join(result.errors[:40]),
            )

    def _on_transfer_error(self, error: BaseException):
        self._operation_busy = False
        self._transfer_active = False
        self._pending_plan = None
        message = self._error_message(error)
        self.transfer_panel.fail(message)
        if self._connected:
            self.remote_pane.set_remote_busy(False)
        self._update_connection_controls()
        self._update_action_buttons()
        if isinstance(error, DeviceConnectionLost):
            self._handle_connection_lost(error)
            return
        if self._connected:
            self._set_header_state("已连接", "online")
            self._refresh_remote_after_change()
        self._status(f"传输失败：{message}")
        self._show_error("传输失败", message, error)

    def _on_transfer_prepare_error(self, error: BaseException):
        self._operation_busy = False
        self._transfer_active = False
        self._pending_plan = None
        self.transfer_panel.fail(self._error_message(error))
        if self._connected:
            self.remote_pane.set_remote_busy(False)
            self._set_header_state("已连接", "online")
        else:
            self.remote_pane.set_device_disconnected()
            self._set_header_state("未连接", "")
        self._update_connection_controls()
        self._update_action_buttons()
        if isinstance(error, DeviceConnectionLost):
            self._handle_connection_lost(error)
            return
        self._status("准备传输失败")
        self._show_error("准备传输失败", self._error_message(error), error)

    def _abort_transfer_prepare(self, message: str, failing: bool):
        self._operation_busy = False
        self._transfer_active = False
        self._pending_plan = None
        if failing:
            self.transfer_panel.fail(message.splitlines()[0])
            self._show_error("无法开始传输", message)
        else:
            self.transfer_panel.set_idle()
        if self._connected:
            self.remote_pane.set_remote_busy(False)
            self._set_header_state("已连接", "online")
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(message.splitlines()[0] if message else "已取消")

    def _cancel_transfer(self):
        if not self._transfer_active:
            return
        self.service.cancel_transfer()
        self.transfer_panel.set_cancelling()
        self._status("正在取消传输，请稍候…")

    # ------------------------------------------------------------ operations
    def _new_folder(self, side: str):
        if side == "remote":
            if not self._connected or self._operation_busy:
                return
        name, ok = QInputDialog.getText(
            self,
            "新建设备文件夹" if side == "remote" else "新建本地文件夹",
            "文件夹名称：",
            QLineEdit.EchoMode.Normal,
            "",
        )
        if not ok:
            return
        name = name.strip()
        if not name:
            return
        if name in (".", "..") or "/" in name or "\\" in name:
            self._show_error("名称无效", "文件夹名称不能包含斜杠，也不能是 . 或 ..")
            return
        if side == "local":
            target = os.path.join(self.local_pane.current_path, name)
            if os.path.exists(target):
                self._show_error("新建失败", f"同名文件或文件夹已存在：\n{target}")
                return
            try:
                os.mkdir(target)
            except OSError as exc:
                self._show_error("新建文件夹失败", str(exc))
                return
            self.local_pane.navigate_local(self.local_pane.current_path, "refresh")
            self._status(f"已新建本地文件夹：{target}")
            return

        target = join_remote(self.remote_pane.current_path, name)
        self._begin_remote_operation("正在新建设备文件夹…")
        self.service.create_remote_dir(
            target,
            lambda _r: self._finish_remote_operation(f"已新建设备文件夹：{target}"),
            self._on_remote_operation_error,
        )

    def _new_folder_focused(self):
        focus = QApplication.focusWidget()
        if focus is not None and (focus is self.remote_pane or self.remote_pane.isAncestorOf(focus)):
            self._new_folder("remote")
        else:
            self._new_folder("local")

    def _delete_remote_selected(self):
        if not self._connected or self._operation_busy:
            return
        entries = self.remote_pane.selected_entries()
        if not entries:
            self._status("请先选择要删除的设备项目")
            return
        count = len(entries)
        names = "\n".join(str(entry.path) for entry in entries[:8])
        more = "\n…" if count > 8 else ""
        box = QMessageBox(self)
        box.setWindowTitle("删除设备项目")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"确定删除选中的 {count} 个项目吗？")
        box.setInformativeText("文件夹会连同其中的全部内容一起删除，此操作无法撤销。")
        box.setDetailedText(f"{names}{more}")
        delete_button = box.addButton("删除", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        if box.clickedButton() is not delete_button:
            return
        paths = [str(entry.path) for entry in entries]
        self._begin_remote_operation("正在删除设备项目…")
        self.service.delete_remote(
            paths,
            lambda count_done: self._finish_remote_operation(
                f"已删除 {count_done} 个设备项目"
            ),
            self._on_remote_operation_error,
        )

    def _rename_remote_selected(self):
        if not self._connected or self._operation_busy:
            return
        entries = self.remote_pane.selected_entries()
        if len(entries) != 1:
            self._status("请选择一个设备项目进行重命名")
            return
        entry = entries[0]
        new_name, ok = QInputDialog.getText(
            self,
            "重命名设备项目",
            "新名称：",
            QLineEdit.EchoMode.Normal,
            str(entry.name),
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == entry.name:
            return
        if "/" in new_name or "\\" in new_name or new_name in (".", ".."):
            self._show_error("名称无效", "名称不能包含斜杠，也不能是 . 或 ..")
            return
        destination = join_remote(remote_parent(str(entry.path)), new_name)
        self._begin_remote_operation("正在重命名设备项目…")
        self.service.rename_remote(
            str(entry.path),
            destination,
            lambda _r: self._finish_remote_operation(f"已重命名为：{new_name}"),
            self._on_remote_operation_error,
        )

    def _begin_remote_operation(self, status: str):
        self._operation_busy = True
        self.remote_pane.set_remote_busy(True)
        self._set_header_state("处理中", "busy")
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(status)

    def _finish_remote_operation(self, status: str):
        self._operation_busy = False
        if self._connected:
            self.remote_pane.set_remote_busy(False)
            self._set_header_state("已连接", "online")
        self._update_connection_controls()
        self._update_action_buttons()
        self._status(status)
        self._refresh_remote_after_change()

    def _on_remote_operation_error(self, error: BaseException):
        self._operation_busy = False
        if self._connected:
            self.remote_pane.set_remote_busy(False)
            self._set_header_state("已连接", "online")
        self._update_connection_controls()
        self._update_action_buttons()
        if isinstance(error, DeviceConnectionLost):
            self._handle_connection_lost(error)
            return
        self._status(f"设备操作失败：{self._error_message(error)}")
        self._show_error("设备操作失败", self._error_message(error), error)

    # --------------------------------------------------------------- actions
    def _upload_selected(self):
        entries = self.local_pane.selected_entries()
        if not entries:
            self._status("请先在左侧选择要上传的文件或文件夹")
            return
        if not self._connected:
            self._status("请先连接设备")
            return
        self._start_upload([str(entry.path) for entry in entries])

    def _download_selected(self):
        entries = self.remote_pane.selected_entries()
        if not entries:
            self._status("请先在右侧选择要下载的文件或文件夹")
            return
        if not self._connected:
            self._status("请先连接设备")
            return
        self._start_download([str(entry.path) for entry in entries])

    def _download_remote_file(self, path: str):
        if not self._connected:
            return
        self._start_download([path], self.local_pane.current_path)

    def _open_local_file(self, path: str):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _copy_path(self, path: str):
        QApplication.clipboard().setText(path)
        self._status(f"已复制路径：{path}")

    def _rename_local_selected(self):
        entries = self.local_pane.selected_entries()
        if len(entries) != 1:
            self._status("请选择一个本地项目进行重命名")
            return
        entry = entries[0]
        new_name, ok = QInputDialog.getText(
            self,
            "重命名本地项目",
            "新名称：",
            QLineEdit.EchoMode.Normal,
            str(entry.name),
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == entry.name:
            return
        if "/" in new_name or "\\" in new_name or new_name in (".", ".."):
            self._show_error("名称无效", "名称不能包含斜杠，也不能是 . 或 ..")
            return
        destination = os.path.join(os.path.dirname(str(entry.path)), new_name)
        if os.path.lexists(destination):
            self._show_error("重命名失败", f"目标名称已存在：\n{destination}")
            return
        try:
            os.rename(str(entry.path), destination)
        except OSError as exc:
            self._show_error("重命名失败", str(exc))
            return
        self.local_pane.navigate_local(self.local_pane.current_path, "refresh")
        self._status(f"已重命名为：{new_name}")

    def _reveal_local_path(self, path: str):
        if not path:
            return
        path = os.path.normpath(path)
        if os.name == "nt":
            try:
                if os.path.isdir(path):
                    subprocess.Popen(["explorer", path])
                else:
                    subprocess.Popen(["explorer", "/select,", path])
                return
            except OSError:
                pass
        parent = path if os.path.isdir(path) else os.path.dirname(path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(parent))

    def _refresh_all(self):
        self.local_pane.refresh()
        if self._connected and not self._operation_busy:
            self.remote_pane.refresh()

    def _focus_path(self):
        focus = QApplication.focusWidget()
        if focus is not None and (focus is self.remote_pane or self.remote_pane.isAncestorOf(focus)):
            self.remote_pane.path_edit.setFocus()
            self.remote_pane.path_edit.selectAll()
        else:
            self.local_pane.path_edit.setFocus()
            self.local_pane.path_edit.selectAll()

    def _focus_filter(self):
        focus = QApplication.focusWidget()
        if focus is not None and (
            focus is self.remote_pane or self.remote_pane.isAncestorOf(focus)
        ):
            self.remote_pane.focus_filter()
        else:
            self.local_pane.focus_filter()

    def _show_context_menu(self, side: str, entry, global_pos: QPoint):
        pane = self.local_pane if side == "local" else self.remote_pane
        menu = QMenu(self)
        if side == "local":
            selected = pane.selected_entries()
            has_entries = bool(selected)
            if has_entries:
                target_entry = entry if entry is not None else selected[0]
                open_action = menu.addAction(line_icon("open-external", COLORS["text"], 16), "打开")
                open_action.triggered.connect(
                    lambda: self._open_local_file(str(target_entry.path))
                )
                reveal_action = menu.addAction(
                    line_icon("folder", COLORS["amber"], 16), "在资源管理器中显示"
                )
                reveal_action.triggered.connect(
                    lambda: self._reveal_local_path(str(target_entry.path))
                )
                copy_action = menu.addAction(
                    line_icon("file", COLORS["muted"], 16), "复制路径"
                )
                copy_action.triggered.connect(
                    lambda: self._copy_path(str(target_entry.path))
                )
                rename_action = menu.addAction(
                    line_icon("open-external", COLORS["muted"], 16), "重命名"
                )
                rename_action.setEnabled(len(selected) == 1)
                rename_action.triggered.connect(self._rename_local_selected)
                menu.addSeparator()
                upload_action = menu.addAction(
                    line_icon("to-device", COLORS["accent"], 16),
                    f"上传 {len(selected)} 个选中项目到设备",
                )
                upload_action.setEnabled(self._connected and not self._operation_busy)
                upload_action.triggered.connect(self._upload_selected)
                menu.addSeparator()
            new_action = menu.addAction(
                line_icon("folder-plus", COLORS["muted"], 16), "新建文件夹"
            )
            new_action.triggered.connect(lambda: self._new_folder("local"))
            copy_folder_action = menu.addAction(
                line_icon("folder", COLORS["muted"], 16),
                "复制当前文件夹路径",
            )
            copy_folder_action.triggered.connect(
                lambda: self._copy_path(self.local_pane.current_path)
            )
            refresh_action = menu.addAction(
                line_icon("refresh", COLORS["muted"], 16), "刷新"
            )
            refresh_action.triggered.connect(self.local_pane.refresh)
        else:
            selected = pane.selected_entries()
            if selected:
                download_action = menu.addAction(
                    line_icon("to-local", COLORS["accent"], 16),
                    f"下载 {len(selected)} 个选中项目到本地",
                )
                download_action.setEnabled(self._connected and not self._operation_busy)
                download_action.triggered.connect(self._download_selected)
                menu.addSeparator()
                if entry is not None and getattr(entry, "is_dir", False):
                    open_action = menu.addAction(
                        line_icon("folder-open", COLORS["amber"], 16), "打开文件夹"
                    )
                    open_action.triggered.connect(
                        lambda: pane.request_remote(str(entry.path), "push")
                    )
                rename_action = menu.addAction(
                    line_icon("open-external", COLORS["muted"], 16), "重命名"
                )
                rename_action.setEnabled(len(selected) == 1 and not self._operation_busy)
                rename_action.triggered.connect(self._rename_remote_selected)
                delete_action = menu.addAction(
                    line_icon("trash", COLORS["red"], 16), "删除"
                )
                delete_action.setEnabled(not self._operation_busy)
                delete_action.triggered.connect(self._delete_remote_selected)
                copy_action = menu.addAction(
                    line_icon("file", COLORS["muted"], 16), "复制路径"
                )
                copy_action.triggered.connect(
                    lambda: self._copy_path(
                        str(entry.path) if entry is not None else str(selected[0].path)
                    )
                )
                menu.addSeparator()
            new_action = menu.addAction(
                line_icon("folder-plus", COLORS["muted"], 16), "新建文件夹"
            )
            new_action.setEnabled(self._connected and not self._operation_busy)
            new_action.triggered.connect(lambda: self._new_folder("remote"))
            copy_folder_action = menu.addAction(
                line_icon("folder", COLORS["muted"], 16),
                "复制当前文件夹路径",
            )
            copy_folder_action.setEnabled(self._connected)
            copy_folder_action.triggered.connect(
                lambda: self._copy_path(self.remote_pane.current_path)
            )
            refresh_action = menu.addAction(
                line_icon("refresh", COLORS["muted"], 16), "刷新"
            )
            refresh_action.setEnabled(self._connected and not self._operation_busy)
            refresh_action.triggered.connect(pane.refresh)
        menu.exec(global_pos)

    # ----------------------------------------------------------------- state
    def _set_header_state(self, text: str, state: str):
        self.state_badge.setText(text)
        self.state_badge.setProperty("state", state)
        self.state_badge.style().unpolish(self.state_badge)
        self.state_badge.style().polish(self.state_badge)

    def _status(self, message: str):
        self.statusBar().showMessage(message)

    def _error_message(self, error: BaseException) -> str:
        if isinstance(error, DeviceConnectionLost):
            return "设备连接已断开，请重新连接串口。"
        text = str(error).strip()
        if not text:
            text = error.__class__.__name__
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if lines:
            final = lines[-1]
            if final.startswith("Error:"):
                final = final[6:].strip()
            if len(lines) > 1 and len(final) < 18:
                return " / ".join(lines)
            return final
        return text

    def _show_error(
        self,
        title: str,
        message: str,
        error: BaseException | None = None,
        details: str | None = None,
    ):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Icon.Critical if error is not None else QMessageBox.Icon.Warning)
        box.setText(message)
        detail_text = details or ""
        if error is not None:
            try:
                detail_text = "".join(
                    traceback.format_exception(type(error), error, error.__traceback__)
                )
            except Exception:
                detail_text = str(error)
        if detail_text:
            box.setDetailedText(detail_text)
        box.exec()

    def _engine_version_text(self, info: dict | None = None) -> str:
        try:
            version = importlib.metadata.version("mpytool")
        except importlib.metadata.PackageNotFoundError:
            version = "2.x"
        try:
            from . import __version__

            app_version = __version__
        except Exception:
            app_version = ""
        text = f"mpytool {version} · mPy {app_version}"
        if info:
            chunk = int(info.get("chunk_size") or 0) // 1024
            if chunk:
                text += f" · {chunk} KB 分块"
            if info.get("compression"):
                text += " · deflate"
        return text

    # ------------------------------------------------------------- lifecycle
    def _auto_connect(self):
        if self._closing or not self._auto_connect_enabled:
            return
        if self._connected or self._connecting:
            return
        port = self._selected_port()
        if not port:
            self._status("未发现串口，请连接设备后点击刷新")
            return
        self._connect_device()

    def closeEvent(self, event):
        if self._transfer_active:
            box = QMessageBox(self)
            box.setWindowTitle("传输仍在进行")
            box.setIcon(QMessageBox.Icon.Question)
            box.setText("仍有文件正在传输，确定要停止并退出吗？")
            box.setInformativeText("已传输完成的项目会保留，当前文件可能被中断。")
            stay_button = box.addButton("继续传输", QMessageBox.ButtonRole.RejectRole)
            quit_button = box.addButton("停止并退出", QMessageBox.ButtonRole.DestructiveRole)
            box.setDefaultButton(stay_button)
            box.exec()
            if box.clickedButton() is not quit_button:
                event.ignore()
                return
            self.service.cancel_transfer()
        self._closing = True
        self._save_settings()
        self.service.shutdown()
        event.accept()
