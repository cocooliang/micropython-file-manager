"""Application entry point shared by ``run.py`` and the console script."""

from __future__ import annotations

import ctypes
import os
import sys
import traceback

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from .app import APP_NAME, MainWindow
from .icons import app_icon
from .theme import apply_theme


def _set_windows_app_id():
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "mPyTools.mPyFileManager.1"
        )
    except Exception:
        pass


def _install_exception_hook():
    def hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        sys.stderr.write(text)
        try:
            box = QMessageBox()
            box.setWindowTitle("程序错误")
            box.setIcon(QMessageBox.Icon.Critical)
            box.setText("程序发生未处理的错误。")
            box.setInformativeText(str(exc_value))
            box.setDetailedText(text)
            box.exec()
        except Exception:
            pass

    sys.excepthook = hook


def main() -> int:
    _set_windows_app_id()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("mPyTools")
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(app_icon())
    QLocale.setDefault(QLocale(QLocale.Language.Chinese, QLocale.Country.China))
    translator = QTranslator(app)
    translations = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load("qtbase_zh_CN", translations):
        app.installTranslator(translator)
    apply_theme(app)
    _install_exception_hook()
    window = MainWindow()
    window.show()
    return app.exec()
