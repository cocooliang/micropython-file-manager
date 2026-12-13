"""Small formatting and path helpers shared by the application."""

from __future__ import annotations

import math
import posixpath
import re


def human_size(value: int | float | None, decimals: int | None = None) -> str:
    """Format a byte count in a compact, human friendly way."""
    if value is None:
        return "—"
    value = float(value)
    if value < 0:
        return "—"
    if value < 1024:
        return f"{int(value)} B"
    units = ("KB", "MB", "GB", "TB")
    size = value
    for unit in units:
        size /= 1024.0
        if size < 1024 or unit == units[-1]:
            if decimals is None:
                decimals = 0 if size >= 100 else 1 if size >= 10 else 2
            return f"{size:.{decimals}f} {unit}"
    return f"{value:.0f} B"


def human_speed(value: float | None) -> str:
    if not value or value <= 0:
        return "—"
    return human_size(value) + "/s"


def format_duration(seconds: float | None) -> str:
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return "—"
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} 秒"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} 分 {sec:02d} 秒"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes:02d} 分"


def format_percent(done: int | float, total: int | float) -> int:
    if not total or total <= 0:
        return 100 if done else 0
    return max(0, min(100, int(done * 100 / total)))


_REMOTE_SEP = re.compile(r"/+")
_DRIVE_RE = re.compile(r"^[A-Za-z]:$")


def normalize_remote(path: str | None) -> str:
    """Return a clean absolute remote path using POSIX separators."""
    raw = (path or "/").replace("\\", "/").strip()
    if not raw:
        return "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    normalized = posixpath.normpath(raw)
    if normalized == ".":
        return "/"
    return normalized


def join_remote(base: str, *parts: str) -> str:
    result = normalize_remote(base)
    for part in parts:
        if part in (None, "", "."):
            continue
        clean = str(part).replace("\\", "/").strip("/")
        if not clean:
            continue
        result = "/" + clean if result == "/" else result.rstrip("/") + "/" + clean
    return posixpath.normpath(result) if result else "/"


def remote_parent(path: str) -> str:
    path = normalize_remote(path)
    if path == "/":
        return "/"
    parent = posixpath.dirname(path)
    return parent or "/"


def remote_name(path: str) -> str:
    path = normalize_remote(path)
    return "" if path == "/" else posixpath.basename(path)


def py_repr(value) -> str:
    """A safe Python literal for embedding in a MicroPython command."""
    return repr(value)


def _clean_local_path_for_display(path: str, max_len: int = 78) -> str:
    if len(path) <= max_len:
        return path
    keep = max_len - 1
    return "…" + path[-keep:]
