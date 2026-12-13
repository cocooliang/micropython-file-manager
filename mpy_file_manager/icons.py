"""Small, dependency-free painted icons for a crisp dark UI."""

from __future__ import annotations

import os
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

_INK = "#dbe7f6"
_AMBER = "#fbbf24"


def _canvas(size: int) -> tuple[QPixmap, QPainter]:
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / 24.0, size / 24.0)
    return pixmap, painter


def _pen(color: str, width: float = 1.8) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


@lru_cache(maxsize=256)
def line_icon(name: str, color: str = _INK, size: int = 24) -> QIcon:
    """Return a cached painted line icon at the requested logical size."""
    pixmap, p = _canvas(size)
    p.setPen(_pen(color, 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name in ("chevron-left", "back"):
        p.drawPolyline(QPolygonF([QPointF(15, 4.5), QPointF(7.5, 12), QPointF(15, 19.5)]))
    elif name in ("chevron-right", "forward"):
        p.drawPolyline(QPolygonF([QPointF(9, 4.5), QPointF(16.5, 12), QPointF(9, 19.5)]))
    elif name in ("arrow-up", "up", "upload"):
        p.drawLine(QPointF(12, 19), QPointF(12, 5))
        p.drawPolyline(QPolygonF([QPointF(5.5, 11.5), QPointF(12, 5), QPointF(18.5, 11.5)]))
        if name == "upload":
            p.drawLine(QPointF(4.5, 21), QPointF(19.5, 21))
    elif name in ("arrow-down", "down", "download"):
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
        p.drawPolyline(QPolygonF([QPointF(5.5, 12.5), QPointF(12, 19), QPointF(18.5, 12.5)]))
        if name == "download":
            p.drawLine(QPointF(4.5, 21), QPointF(19.5, 21))
    elif name in ("arrow-right", "to-device"):
        p.drawLine(QPointF(4, 12), QPointF(19, 12))
        p.drawPolyline(QPolygonF([QPointF(13, 6.5), QPointF(19.5, 12), QPointF(13, 17.5)]))
    elif name in ("arrow-left", "to-local"):
        p.drawLine(QPointF(20, 12), QPointF(5, 12))
        p.drawPolyline(QPolygonF([QPointF(11, 6.5), QPointF(4.5, 12), QPointF(11, 17.5)]))
    elif name in ("refresh", "rotate"):
        rect = QRectF(4.2, 4.2, 15.6, 15.6)
        p.drawArc(rect, 40 * 16, 285 * 16)
        p.setBrush(QColor(color))
        p.drawPolygon(
            QPolygonF([QPointF(19.2, 3.6), QPointF(20.1, 9.2), QPointF(14.9, 7.4)])
        )
    elif name in ("plus", "add"):
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name in ("search", "filter"):
        p.drawEllipse(QPointF(10.2, 10.2), 5.7, 5.7)
        p.drawLine(QPointF(14.5, 14.5), QPointF(20, 20))
    elif name == "close":
        p.drawLine(QPointF(6, 6), QPointF(18, 18))
        p.drawLine(QPointF(18, 6), QPointF(6, 18))
    elif name == "more":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        for x in (6.5, 12, 17.5):
            p.drawEllipse(QPointF(x, 12), 1.35, 1.35)
    elif name == "folder":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        path = QPainterPath()
        path.moveTo(3.0, 6.4)
        path.quadTo(3.0, 5.0, 4.4, 5.0)
        path.lineTo(9.1, 5.0)
        path.lineTo(11.0, 7.2)
        path.lineTo(19.6, 7.2)
        path.quadTo(21.0, 7.2, 21.0, 8.6)
        path.lineTo(21.0, 17.9)
        path.quadTo(21.0, 19.2, 19.6, 19.2)
        path.lineTo(4.4, 19.2)
        path.quadTo(3.0, 19.2, 3.0, 17.9)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "folder-plus":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        path = QPainterPath()
        path.moveTo(2.5, 6.4)
        path.quadTo(2.5, 5.0, 3.9, 5.0)
        path.lineTo(8.6, 5.0)
        path.lineTo(10.5, 7.2)
        path.lineTo(18.6, 7.2)
        path.quadTo(20.0, 7.2, 20.0, 8.6)
        path.lineTo(20.0, 17.9)
        path.quadTo(20.0, 19.2, 18.6, 19.2)
        path.lineTo(3.9, 19.2)
        path.quadTo(2.5, 19.2, 2.5, 17.9)
        path.closeSubpath()
        p.drawPath(path)
        p.setBrush(QColor("#0f172a"))
        p.setPen(_pen("#0f172a", 1.9))
        p.drawLine(QPointF(11.25, 10.8), QPointF(11.25, 16.2))
        p.drawLine(QPointF(8.55, 13.5), QPointF(13.95, 13.5))
    elif name == "trash":
        p.drawLine(QPointF(4, 6.5), QPointF(20, 6.5))
        p.drawLine(QPointF(9, 3.8), QPointF(15, 3.8))
        p.drawLine(QPointF(6, 6.5), QPointF(7, 20.2))
        p.drawLine(QPointF(18, 6.5), QPointF(17, 20.2))
        p.drawLine(QPointF(7, 20.2), QPointF(17, 20.2))
        p.drawLine(QPointF(10, 10), QPointF(10.4, 16.7))
        p.drawLine(QPointF(14, 10), QPointF(13.6, 16.7))
    elif name == "home":
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(3.5, 11),
                    QPointF(12, 3.8),
                    QPointF(20.5, 11),
                ]
            )
        )
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(5.8, 9.3),
                    QPointF(5.8, 20),
                    QPointF(18.2, 20),
                    QPointF(18.2, 9.3),
                ]
            )
        )
        p.drawRect(QRectF(10, 14, 4, 6))
    elif name == "computer":
        p.drawRoundedRect(QRectF(3, 4, 18, 12), 1.8, 1.8)
        p.drawLine(QPointF(9, 20), QPointF(15, 20))
        p.drawLine(QPointF(12, 16), QPointF(12, 20))
        p.drawLine(QPointF(3.6, 12.5), QPointF(20.4, 12.5))
    elif name == "chip":
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
        p.drawRoundedRect(QRectF(9, 9, 6, 6), 1, 1)
        for a, b in ((9, 3), (15, 3), (9, 21), (15, 21)):
            p.drawLine(QPointF(a, b), QPointF(a, 6 if b < 10 else 18))
        for a, b in ((3, 9), (3, 15), (21, 9), (21, 15)):
            p.drawLine(QPointF(a, b), QPointF(6 if a < 10 else 18, b))
    elif name == "open-external":
        p.drawRoundedRect(QRectF(4, 8, 12, 12), 1.7, 1.7)
        p.drawLine(QPointF(11, 4), QPointF(20, 4))
        p.drawLine(QPointF(20, 4), QPointF(20, 13))
        p.drawLine(QPointF(20, 4), QPointF(10.5, 13.5))
    elif name == "file":
        path = QPainterPath()
        path.moveTo(6, 3)
        path.lineTo(14, 3)
        path.lineTo(19, 8)
        path.lineTo(19, 21)
        path.lineTo(6, 21)
        path.closeSubpath()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(_pen(color, 1.7))
        p.drawPath(path)
        p.drawPolyline(QPolygonF([QPointF(14, 3), QPointF(14, 8), QPointF(19, 8)]))
    elif name == "folder-open":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        path = QPainterPath()
        path.moveTo(3, 7)
        path.lineTo(9, 7)
        path.lineTo(11, 9)
        path.lineTo(21, 9)
        path.lineTo(18.5, 19)
        path.lineTo(3, 19)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "check":
        p.drawPolyline(
            QPolygonF(
                [QPointF(4.5, 12.5), QPointF(9.7, 17.5), QPointF(19.5, 6.5)]
            )
        )
    elif name == "stop":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(7, 7, 10, 10), 2, 2)
    else:
        p.drawEllipse(QPointF(12, 12), 7.5, 7.5)

    p.end()
    return QIcon(pixmap)


@lru_cache(maxsize=64)
def file_type_icon(extension: str, size: int = 20) -> QIcon:
    """Painted file icon with an extension-dependent accent colour."""
    ext = (extension or "").lower().lstrip(".")
    colors = {
        "py": "#4ade80",
        "mpy": "#34d399",
        "bmf": "#c084fc",
        "txt": "#93c5fd",
        "md": "#93c5fd",
        "json": "#fbbf24",
        "cfg": "#fbbf24",
        "csv": "#fbbf24",
        "bin": "#94a3b8",
        "dat": "#94a3b8",
        "uf2": "#f472b6",
        "bin_": "#94a3b8",
        "jpg": "#f472b6",
        "jpeg": "#f472b6",
        "png": "#f472b6",
        "gif": "#f472b6",
        "bmp": "#f472b6",
        "pbm": "#f472b6",
        "wav": "#fb923c",
        "mp3": "#fb923c",
        "py_": "#4ade80",
    }
    accent = colors.get(ext, "#a8b9d0")
    pixmap, p = _canvas(size)
    # Page body
    page = QPainterPath()
    page.moveTo(5.4, 2.8)
    page.lineTo(14.0, 2.8)
    page.lineTo(19.0, 7.8)
    page.lineTo(19.0, 21.0)
    page.lineTo(5.4, 21.0)
    page.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e9f1fb"))
    p.drawPath(page)
    # Folded corner
    fold = QPolygonF([QPointF(14, 2.8), QPointF(19, 7.8), QPointF(14, 7.8)])
    p.setBrush(QColor("#9fb3cc"))
    p.drawPolygon(fold)
    # Accent band
    p.setBrush(QColor(accent))
    p.drawRoundedRect(QRectF(4.0, 14.4, 16.0, 6.8), 2.0, 2.0)
    p.setPen(QPen(QColor("#0f172a"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    if ext in ("py", "mpy"):
        p.drawLine(QPointF(8.2, 17.8), QPointF(10.0, 16.4))
        p.drawLine(QPointF(8.2, 17.8), QPointF(10.0, 19.2))
    elif ext in ("json", "cfg"):
        p.drawLine(QPointF(9, 16.4), QPointF(8.0, 17.8))
        p.drawLine(QPointF(8.0, 17.8), QPointF(9.0, 19.2))
        p.drawLine(QPointF(11.5, 16.4), QPointF(12.5, 17.8))
        p.drawLine(QPointF(12.5, 17.8), QPointF(11.5, 19.2))
    else:
        p.drawLine(QPointF(8.5, 17.0), QPointF(11.8, 17.0))
        p.drawLine(QPointF(8.5, 18.8), QPointF(10.8, 18.8))
    p.end()
    return QIcon(pixmap)


@lru_cache(maxsize=2)
def folder_icon(size: int = 20, color: str = _AMBER) -> QIcon:
    pixmap, p = _canvas(size)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color).darker(128))
    p.drawRoundedRect(QRectF(2.8, 5.3, 18.4, 15.0), 2.2, 2.2)
    p.setBrush(QColor(color))
    path = QPainterPath()
    path.moveTo(2.8, 7.2)
    path.lineTo(9.0, 7.2)
    path.lineTo(11.0, 9.2)
    path.lineTo(21.0, 9.2)
    path.lineTo(21.0, 18.0)
    path.quadTo(21.0, 20.3, 18.7, 20.3)
    path.lineTo(5.1, 20.3)
    path.quadTo(2.8, 20.3, 2.8, 18.0)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return QIcon(pixmap)


def app_icon() -> QIcon:
    """The application/window icon: a folder and a lightning-fast transfer."""
    size = 256
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 256.0, size / 256.0)
    gradient = QLinearGradient(0, 0, 256, 256)
    gradient.setColorAt(0, QColor("#0f766e"))
    gradient.setColorAt(0.55, QColor("#0891b2"))
    gradient.setColorAt(1, QColor("#2563eb"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient)
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 58, 58)

    # Soft highlight
    glow = QLinearGradient(0, 8, 0, 150)
    glow.setColorAt(0, QColor(255, 255, 255, 56))
    glow.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(glow)
    p.drawRoundedRect(QRectF(8, 8, 240, 160), 58, 58)

    # Folder silhouette
    p.setBrush(QColor(255, 255, 255, 236))
    path = QPainterPath()
    path.moveTo(42, 92)
    path.quadTo(42, 77, 57, 77)
    path.lineTo(104, 77)
    path.lineTo(123, 97)
    path.lineTo(199, 97)
    path.quadTo(214, 97, 214, 112)
    path.lineTo(214, 176)
    path.quadTo(214, 191, 199, 191)
    path.lineTo(57, 191)
    path.quadTo(42, 191, 42, 176)
    path.closeSubpath()
    p.drawPath(path)
    p.setBrush(QColor("#e2e8f0"))
    p.drawRoundedRect(QRectF(42, 110, 172, 18), 9, 9)

    # Bolt in the folder
    bolt = QPolygonF(
        [
            QPointF(140, 112),
            QPointF(107, 153),
            QPointF(130, 153),
            QPointF(116, 190),
            QPointF(151, 146),
            QPointF(127, 146),
        ]
    )
    p.setBrush(QColor("#0f766e"))
    p.setPen(QPen(QColor("#0f766e"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolygon(bolt)
    p.end()
    icon = QIcon(pixmap)
    return icon


def save_png(path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    icon = app_icon()
    pixmap = icon.pixmap(256, 256)
    pixmap.save(path, "PNG")
