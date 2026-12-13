"""End-to-end GUI smoke test against a real board.

It drives the real MainWindow, uses a simulated drag-and-drop, uploads and
downloads a small tree, verifies SHA-256 hashes, and saves screenshots.

    python tests/gui_smoke.py --port COM7

Only /__mpy_gui_smoke__ on the board and a temporary local folder are touched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ["MPY_MANAGER_NO_AUTOCONNECT"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QMimeData, QPointF, Qt, QTimer
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from mpy_file_manager.app import MainWindow
from mpy_file_manager.icons import app_icon
from mpy_file_manager.theme import apply_theme
from mpy_file_manager.widgets import MIME_TYPE

PORT = "COM7"
REMOTE_ROOT = "/__mpy_gui_smoke__"
SCREENSHOT_DIR = Path(__file__).resolve().parents[1] / "screenshots"


def wait_until(predicate, timeout=30, description="condition", app=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        QTest.qWait(60)
        if app is not None:
            app.processEvents()
    raise TimeoutError(f"timeout waiting for {description}")


def submit_and_wait(submitter, timeout=30, description="service operation"):
    result = []

    def ok(value):
        result.append(("ok", value))

    def err(error):
        result.append(("error", error))

    submitter(ok, err)
    wait_until(lambda: bool(result), timeout, description)
    kind, payload = result[0]
    if kind == "error":
        raise RuntimeError(f"{description} failed: {payload}")
    return payload


def make_source(base):
    src = os.path.join(base, "示例项目")
    os.makedirs(os.path.join(src, "资源"), exist_ok=True)
    os.makedirs(os.path.join(src, "空目录"), exist_ok=True)
    files = {
        os.path.join(src, "main.py"): (
            "import time\n\n"
            "def main():\n"
            "    print('Hello from mPy 文件管理器')\n"
            "    while True:\n"
            "        time.sleep(1)\n\n"
            "main()\n"
        ).encode("utf-8") * 120,
        os.path.join(src, "资源", "说明.txt"): "这是一个通过 mpytool 上传的测试文件。\n".encode("utf-8") * 80,
        os.path.join(src, "资源", "数据.bin"): os.urandom(28000),
        os.path.join(src, "空文件.txt"): b"",
    }
    for path, data in files.items():
        with open(path, "wb") as handle:
            handle.write(data)
    return src, files


def snapshot(root):
    files = {}
    dirs = set()
    for current, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(current, root)
        if rel_dir != ".":
            dirs.add(rel_dir.replace(os.sep, "/"))
        for name in filenames:
            path = os.path.join(current, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            with open(path, "rb") as handle:
                files[rel] = hashlib.sha256(handle.read()).hexdigest()
    return files, dirs


def fake_drop(table, source_side, paths, position):
    mime = QMimeData()
    payload = {"source": source_side, "paths": paths}
    mime.setData(MIME_TYPE, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    event = QDropEvent(
        position,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    table.dropEvent(event)
    QTest.qWait(100)
    return event.isAccepted()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=PORT)
    args = parser.parse_args()

    app = QApplication(sys.argv)
    app.setApplicationName("mPy File Manager smoke")
    app.setOrganizationName("mPyToolsSmoke")
    app.setWindowIcon(app_icon())
    apply_theme(app)
    window = MainWindow()
    window.resize(1210, 730)
    window.show()
    QTest.qWait(300)

    dialogs = []
    closing = [False]

    def dismiss_dialogs():
        if closing[0]:
            return
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMessageBox) and widget.isVisible():
                dialogs.append(
                    (
                        widget.windowTitle(),
                        widget.text(),
                        widget.informativeText(),
                        widget.detailedText(),
                    )
                )
                widget.close()
        QTimer.singleShot(200, dismiss_dialogs)

    QTimer.singleShot(200, dismiss_dialogs)
    temp = tempfile.mkdtemp(prefix="mpy-gui-smoke-")
    remote_created = False
    exit_code = 0
    try:
        window._refresh_ports()
        if not window._selected_port():
            raise RuntimeError("no serial port found")
        if args.port and any(p.device == args.port for p in window._port_entries):
            index = window.port_combo.findData(args.port)
            if index >= 0:
                window.port_combo.setCurrentIndex(index)
        window._connect_device()
        wait_until(
            lambda: window._connected and not window.remote_pane.is_loading,
            timeout=25,
            description="device connection",
        )
        if not window._connected:
            raise RuntimeError("GUI did not connect")
        print(
            "CONNECTED",
            window._device_info.get("chip"),
            "chunk",
            window._device_info.get("chunk_size"),
            "compression",
            window._device_info.get("compression"),
            flush=True,
        )

        # Clean up a previous crashed run, then create the isolated remote root.
        entries = submit_and_wait(
            lambda ok, err: window.service.list_remote("/", ok, err), description="list root"
        )
        if any(entry.path == REMOTE_ROOT for entry in entries):
            submit_and_wait(
                lambda ok, err: window.service.delete_remote([REMOTE_ROOT], ok, err),
                timeout=30,
                description="clean old remote test root",
            )
        SCREENSHOT_DIR.mkdir(exist_ok=True)
        src, _source_files = make_source(temp)
        window.local_pane.navigate_local(temp, "reset")
        window.remote_pane.request_remote("/", "reset")
        wait_until(
            lambda: not window.remote_pane.is_loading,
            timeout=20,
            description="remote root listing",
        )
        QTest.qWait(350)
        window.grab().save(str(SCREENSHOT_DIR / "connected.png"))
        print("SCREENSHOT connected.png", flush=True)

        submit_and_wait(
            lambda ok, err: window.service.create_remote_dir(REMOTE_ROOT, ok, err),
            description="create remote test root",
        )
        remote_created = True

        window.remote_pane.request_remote(REMOTE_ROOT, "push")
        wait_until(
            lambda: window.remote_pane.current_path == REMOTE_ROOT and not window.remote_pane.is_loading,
            timeout=20,
            description="navigate remote test root",
        )
        window.local_pane.table.selectRow(0)
        wait_until(
            lambda: window.local_pane.table.selected_entries()
            and window.local_pane.table.selected_entries()[0].name == "示例项目",
            timeout=5,
            description="select source folder",
        )
        dropped = fake_drop(
            window.remote_pane.table,
            "local",
            [src],
            QPointF(60, 120),
        )
        print(
            "upload drop accepted", dropped,
            "local", [entry.name for entry in window.local_pane.table.selected_entries()],
            "remote", window.remote_pane.current_path,
            "busy", window._operation_busy,
            flush=True,
        )
        if not dropped:
            raise RuntimeError("simulated upload drop was not accepted")
        wait_until(
            lambda: window._transfer_active or not window._operation_busy,
            timeout=30,
            description="upload starts",
        )
        if not window._transfer_active:
            raise RuntimeError(
                "upload did not start: "
                f"{window.transfer_panel.title_label.text()} / "
                f"{window.transfer_panel.stats_label.text()}"
            )
        wait_until(
            lambda: window.transfer_panel.overall_bar.value() >= 100
            or not window._transfer_active,
            timeout=30,
            description="upload progress visible",
        )
        QTest.qWait(200)
        window.grab().save(str(SCREENSHOT_DIR / "upload_progress.png"))
        print("SCREENSHOT upload_progress.png", flush=True)
        wait_until(
            lambda: not window._transfer_active
            and not window._operation_busy
            and not window.remote_pane.is_loading,
            timeout=120,
            description="upload completes",
        )
        if "完成" not in window.transfer_panel.title_label.text():
            raise RuntimeError(f"upload did not finish successfully: {window.transfer_panel.title_label.text()}")
        window.remote_pane.request_remote(REMOTE_ROOT, "refresh")
        wait_until(
            lambda: not window.remote_pane.is_loading,
            timeout=20,
            description="remote refresh after upload",
        )
        remote_names = [entry.name for entry in window.remote_pane.table.entries]
        if "示例项目" not in remote_names:
            raise RuntimeError(f"uploaded folder not found on device: {remote_names}")
        print("UPLOAD OK", remote_names, flush=True)

        download_dir = os.path.join(temp, "下载")
        os.makedirs(download_dir)
        window.local_pane.navigate_local(download_dir, "reset")
        remote_folder_path = REMOTE_ROOT + "/示例项目"
        window.remote_pane.request_remote(REMOTE_ROOT, "push")
        wait_until(
            lambda: window.remote_pane.current_path == REMOTE_ROOT
            and not window.remote_pane.is_loading,
            timeout=20,
            description="remote folder listing",
        )
        row = next(
            (i for i, entry in enumerate(window.remote_pane.table.entries) if entry.name == "示例项目"),
            None,
        )
        if row is None:
            raise RuntimeError("uploaded folder missing before download")
        window.remote_pane.table.selectRow(row)
        dropped = fake_drop(
            window.local_pane.table,
            "remote",
            [remote_folder_path],
            QPointF(60, 120),
        )
        print(
            "download drop accepted", dropped,
            "remote", [entry.name for entry in window.remote_pane.table.selected_entries()],
            "local", window.local_pane.current_path,
            "busy", window._operation_busy,
            flush=True,
        )
        if not dropped:
            raise RuntimeError("simulated download drop was not accepted")
        wait_until(
            lambda: window._transfer_active or not window._operation_busy,
            timeout=30,
            description="download starts",
        )
        if not window._transfer_active:
            raise RuntimeError(
                "download did not start: "
                f"{window.transfer_panel.title_label.text()} / "
                f"{window.transfer_panel.stats_label.text()}"
            )
        wait_until(
            lambda: window.transfer_panel.overall_bar.value() >= 100
            or not window._transfer_active,
            timeout=30,
            description="download progress visible",
        )
        QTest.qWait(200)
        window.grab().save(str(SCREENSHOT_DIR / "download_progress.png"))
        print("SCREENSHOT download_progress.png", flush=True)
        wait_until(
            lambda: not window._transfer_active
            and not window._operation_busy
            and not window.remote_pane.is_loading,
            timeout=120,
            description="download completes",
        )
        if "完成" not in window.transfer_panel.title_label.text():
            raise RuntimeError(
                f"download did not finish successfully: {window.transfer_panel.title_label.text()}"
            )
        downloaded_root = os.path.join(download_dir, "示例项目")
        source_snapshot = snapshot(src)
        downloaded_snapshot = snapshot(downloaded_root)
        if source_snapshot != downloaded_snapshot:
            raise RuntimeError(
                f"download verification failed\nsource={source_snapshot}\ndownloaded={downloaded_snapshot}"
            )
        print("DOWNLOAD OK: all hashes match", flush=True)
        window.grab().save(str(SCREENSHOT_DIR / "transfer_complete.png"))

        if dialogs:
            raise RuntimeError(f"unexpected dialogs appeared: {dialogs}")
        print("GUI SMOKE TEST PASSED", flush=True)
    except Exception:
        exit_code = 1
        if dialogs:
            print(f"DIALOGS: {dialogs}", flush=True)
        traceback.print_exc()
    finally:
        closing[0] = True
        try:
            if window._transfer_active:
                window.service.cancel_transfer()
                wait_until(
                    lambda: not window._transfer_active,
                    timeout=20,
                    description="cancel active transfer during cleanup",
                )
        except Exception as exc:
            print("CANCEL CLEANUP FAILED", exc, flush=True)
        try:
            if remote_created and window._connected:
                submit_and_wait(
                    lambda ok, err: window.service.delete_remote([REMOTE_ROOT], ok, err),
                    timeout=30,
                    description="cleanup remote test root",
                )
                print("REMOTE CLEANUP OK", flush=True)
        except Exception as exc:
            print("REMOTE CLEANUP FAILED", exc, flush=True)
            exit_code = 1
        try:
            if window._connected:
                window.remote_pane.request_remote("/", "reset")
                QTest.qWait(400)
            window.local_pane.navigate_local(os.path.expanduser("~"), "reset")
            window._save_settings()
        except Exception:
            pass
        window.close()
        QTest.qWait(300)
        shutil.rmtree(temp, ignore_errors=True)
        app.quit()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
