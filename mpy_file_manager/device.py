"""Device session and transfer engine built on top of mpytool.

The serial protocol is deliberately kept in this module (no Qt imports) so it can
also be exercised from plain Python tests.  All calls into mpytool for one
device are expected to be serialized by the caller; :class:`DeviceService`
provides the single-worker wrapper used by the GUI.
"""

from __future__ import annotations

import base64
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

from mpytool import ConnError, ConnSerial, Mpy
from mpytool.logger import SimpleColorLogger

from .utils import join_remote, normalize_remote, remote_name

# 16–32 KiB REPL commands are not reliable on all USB-UART ESP32 boards: the
# UART/REPL input buffer can overflow while the long base64 literal is pasted,
# leaving the REPL waiting forever for the lost tail of the command.  4 KiB
# chunks have proven reliable on the CH340/ESP32-S3 target and still reach line
# speed.  deflate is forced on below because mpytool's auto-detection disables
# it for chunks smaller than 8 KiB, even though 4 KiB compresses very well.
CHUNK_SIZE = 4 * 1024
DOWNLOAD_CHUNK_SIZE = 16 * 1024


class DeviceError(RuntimeError):
    """A recoverable file-management error."""


class DeviceConnectionLost(DeviceError):
    """The serial connection to the board failed."""


class TransferError(DeviceError):
    """A transfer could not be started or completed."""


class TransferCancelled(Exception):
    """Raised inside mpytool callbacks to stop the active transfer."""


@dataclass(frozen=True)
class RemoteEntry:
    name: str
    path: str
    is_dir: bool
    size: int = 0

    @property
    def type_label(self) -> str:
        return "文件夹" if self.is_dir else "文件"


@dataclass
class TransferItem:
    source: str
    dest: str
    name: str
    relative: str
    size: int


@dataclass
class TransferPlan:
    direction: str
    items: list[TransferItem]
    dirs: list[str]
    conflicts: list[str]
    blocked: list[str]
    target: str

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.items)

    @property
    def file_count(self) -> int:
        return len(self.items)

    @property
    def conflict_set(self) -> set[str]:
        return set(self.conflicts)

    @property
    def is_empty(self) -> bool:
        return not self.items and not self.dirs


@dataclass
class TransferResult:
    direction: str
    completed: int
    skipped: int
    failed: int
    canceled: bool
    elapsed: float
    errors: list[str] = field(default_factory=list)
    total_files: int = 0

    @property
    def summary(self) -> str:
        if self.canceled:
            return f"已取消，完成 {self.completed + self.skipped}/{self.total_files} 个文件"
        if self.failed:
            return f"完成 {self.completed} 个，跳过 {self.skipped} 个，失败 {self.failed} 个"
        if self.skipped:
            return f"完成 {self.completed} 个，跳过 {self.skipped} 个"
        return f"已传输 {self.completed} 个文件"


def _short_error(exc: BaseException) -> str:
    text = str(exc).strip().replace("\r", " ")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return exc.__class__.__name__
    # mpytool's CmdError is multi-line and the last line is the useful part.
    line = lines[-1]
    if line.startswith("Error:"):
        line = line[6:].strip()
    return f"{exc.__class__.__name__}: {line[:400]}"


class DeviceSession:
    """One open serial connection to a MicroPython board."""

    def __init__(self, port: str, baudrate: int = 115200):
        self.port = port
        self.baudrate = baudrate
        self.info: dict = {}
        self._conn: ConnSerial | None = None
        self._mpy: Mpy | None = None
        self._stat_helper_ready = False
        self._mkdir_helper_ready = False

    # ------------------------------------------------------------------ open
    def open(self) -> dict:
        self.close()
        # The mpytool class caches capability detection globally.  Reset it so a
        # new board with a different amount of free RAM is probed correctly.
        Mpy._DEFLATE_AVAILABLE = None
        log = SimpleColorLogger(loglevel=40, verbose_level=0)
        conn = None
        try:
            conn = ConnSerial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=1,
                write_timeout=5,
                log=log,
            )
            mpy = Mpy(conn, log=log, chunk_size=CHUNK_SIZE)
            platform = mpy.platform()
            # mpytool's detect_deflate() conservatively disables compression
            # for chunks < 8 KiB.  Probe the module directly; 4 KiB chunks
            # compress very well on this class of device.
            compression = False
            try:
                mpy.import_module("deflate")
                mpy.import_module("io")
                compression = True
            except Exception:
                compression = False
            try:
                unique_id = mpy.unique_id()
            except Exception:
                unique_id = None
            try:
                memory = mpy.memory()
            except Exception:
                memory = {}
            self._conn = conn
            self._mpy = mpy
            storage = self._read_storage()
            self.info = {
                "port": self.port,
                "baudrate": self.baudrate,
                "platform": platform.get("platform") or "unknown",
                "machine": platform.get("machine") or "",
                "chip": _chip_name(platform.get("machine") or "", platform.get("platform") or ""),
                "version": platform.get("version") or "",
                "micropython": _micropython_version(platform.get("version") or ""),
                "chunk_size": CHUNK_SIZE,
                "compression": compression,
                "unique_id": unique_id,
                "memory": memory,
                "storage": storage,
            }
            return dict(self.info)
        except Exception:
            self._mpy = None
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            self._conn = None
            raise

    def close(self) -> None:
        mpy = self._mpy
        conn = self._conn
        self._mpy = None
        self._conn = None
        self._stat_helper_ready = False
        self._mkdir_helper_ready = False
        if mpy is not None:
            try:
                mpy.conn.close()
            except Exception:
                pass
        elif conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _require_mpy(self) -> Mpy:
        if self._mpy is None:
            raise DeviceConnectionLost("设备尚未连接")
        return self._mpy

    # --------------------------------------------------------------- queries
    def list_dir(self, path: str) -> list[RemoteEntry]:
        mpy = self._require_mpy()
        path = normalize_remote(path)
        try:
            raw = mpy.ls(path)
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc
        entries: list[RemoteEntry] = []
        for name, size in raw:
            if isinstance(name, bytes):
                name = name.decode("utf-8", "replace")
            else:
                name = str(name)
            entries.append(
                RemoteEntry(
                    name=name,
                    path=join_remote(path, name),
                    is_dir=size is None,
                    size=0 if size is None else int(size),
                )
            )
        entries.sort(key=lambda e: (not e.is_dir, e.name.casefold()))
        return entries

    def stat(self, path: str) -> int | None:
        mpy = self._require_mpy()
        try:
            return mpy.stat(normalize_remote(path))
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc

    def refresh_storage(self) -> dict:
        mpy = self._require_mpy()
        storage = self._read_storage(mpy)
        self.info["storage"] = storage
        return storage

    def _read_storage(self, mpy: Mpy | None = None) -> dict:
        mpy = mpy or self._require_mpy()
        try:
            mpy.import_module("os")
            sv = mpy.comm.exec_eval("os.statvfs('/')", timeout=10)
            total = int(sv[0]) * int(sv[2])
            free = int(sv[0]) * int(sv[3])
            used = max(0, total - free)
            return {
                "total": total,
                "free": free,
                "used": used,
                "percent": round(used * 100 / total, 1) if total else 0.0,
            }
        except ConnError:
            raise
        except Exception:
            return {"total": 0, "free": 0, "used": 0, "percent": 0.0}

    def create_dir(self, path: str) -> None:
        mpy = self._require_mpy()
        path = normalize_remote(path)
        try:
            mpy.mkdir(path)
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc
        except Exception as exc:
            raise DeviceError(f"新建文件夹失败：{_short_error(exc)}") from exc

    def stop_program(self) -> None:
        """Interrupt the running user program and return to a clean REPL."""
        mpy = self._require_mpy()
        try:
            mpy.stop()
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc
        except Exception as exc:
            raise DeviceError(f"停止设备程序失败：{_short_error(exc)}") from exc

    def restart_program(self) -> None:
        """Soft-reset the board so its normal boot.py/main.py runs again."""
        mpy = self._require_mpy()
        try:
            mpy.soft_reset()
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc
        except Exception as exc:
            raise DeviceError(f"重启设备失败：{_short_error(exc)}") from exc

    def delete_paths(self, paths: Iterable[str]) -> int:
        mpy = self._require_mpy()
        count = 0
        for path in paths:
            try:
                mpy.delete(normalize_remote(path))
                count += 1
            except ConnError as exc:
                raise DeviceConnectionLost(str(exc)) from exc
            except Exception as exc:
                raise DeviceError(f"删除 {path} 失败：{_short_error(exc)}") from exc
        return count

    def rename(self, source: str, dest: str) -> None:
        mpy = self._require_mpy()
        source = normalize_remote(source)
        dest = normalize_remote(dest)
        try:
            if mpy.stat(dest) is not None:
                raise DeviceError("目标名称已存在")
            mpy.rename(source, dest)
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc
        except DeviceError:
            raise
        except Exception as exc:
            raise DeviceError(f"重命名失败：{_short_error(exc)}") from exc

    # ---------------------------------------------------------- helper calls
    def _prepare_stat_helper(self) -> None:
        mpy = self._require_mpy()
        if self._stat_helper_ready:
            return
        mpy.import_module("os")
        mpy.load_helper("stat")
        self._stat_helper_ready = True

    def _remote_stats(self, paths: list[str]) -> dict[str, int | None]:
        """Query many remote paths with as few REPL round trips as possible."""
        if not paths:
            return {}
        self._prepare_stat_helper()
        mpy = self._require_mpy()
        result: dict[str, int | None] = {}
        for start in range(0, len(paths), 60):
            batch = paths[start:start + 60]
            expression = "dict((p, _mt_stat(p)) for p in " + repr(batch) + ")"
            # Some CH340/ESP32 combinations drop the first bytes of a command
            # sent in the same millisecond as the previous raw-REPL response.
            # A tiny settle delay makes batched preflight reliable.
            time.sleep(0.03)
            try:
                values = mpy.comm.exec_eval(expression, timeout=30)
            except ConnError as exc:
                raise DeviceConnectionLost(str(exc)) from exc
            if isinstance(values, dict):
                for path in batch:
                    result[path] = values.get(path)
            else:
                # Very old MicroPython builds without dict comprehensions: fall
                # back to individual stats (slow but correct).
                for path in batch:
                    result[path] = mpy.stat(path)
        return result

    def _ensure_remote_dirs(self, dirs: list[str]) -> None:
        if not dirs:
            return
        mpy = self._require_mpy()
        if not self._mkdir_helper_ready:
            mpy.import_module("os")
            mpy.load_helper("mkdir")
            self._mkdir_helper_ready = True
        unique = sorted(set(normalize_remote(d) for d in dirs), key=lambda p: (p.count("/"), p))
        for start in range(0, len(unique), 40):
            batch = unique[start:start + 40]
            expression = "[" + ",".join(f"_mt_mkdir({path!r})" for path in batch) + "]"
            try:
                results = mpy.comm.exec_eval(expression, timeout=40)
            except ConnError as exc:
                raise DeviceConnectionLost(str(exc)) from exc
            except Exception as exc:
                raise TransferError(f"创建设备文件夹失败：{_short_error(exc)}") from exc
            if isinstance(results, (list, tuple)):
                for index, code in enumerate(results):
                    if code:
                        raise TransferError(f"无法创建文件夹（存在同名文件）：{batch[index]}")

    # ------------------------------------------------------------- preflight
    def prepare_upload(self, sources: list[str], target_remote: str) -> TransferPlan:
        self._require_mpy()
        target = normalize_remote(target_remote)
        stat = self.stat(target)
        if stat is None:
            raise TransferError(f"设备目标文件夹不存在：{target}")
        if stat != -1:
            raise TransferError(f"设备目标不是文件夹：{target}")

        items: list[TransferItem] = []
        dirs: set[str] = {target}
        seen_dest: dict[str, str] = {}
        for raw_source in sources:
            source = os.path.abspath(os.path.expanduser(raw_source))
            if os.path.isdir(source):
                source_name = os.path.basename(os.path.normpath(source))
                root_remote = join_remote(target, source_name)
                dirs.add(root_remote)
                for root, subdirs, filenames in os.walk(source, followlinks=False):
                    subdirs[:] = sorted(
                        d for d in subdirs
                        if not os.path.islink(os.path.join(root, d))
                    )
                    relative = os.path.relpath(root, source)
                    relative_posix = "" if relative == "." else relative.replace(os.sep, "/")
                    remote_dir = join_remote(root_remote, relative_posix) if relative_posix else root_remote
                    dirs.add(remote_dir)
                    for filename in sorted(filenames):
                        local_path = os.path.join(root, filename)
                        if not os.path.isfile(local_path):
                            continue
                        dest = join_remote(remote_dir, filename)
                        self._add_upload_item(items, seen_dest, local_path, dest, filename)
            elif os.path.isfile(source):
                name = os.path.basename(source)
                dest = join_remote(target, name)
                self._add_upload_item(items, seen_dest, source, dest, name)
            else:
                raise TransferError(f"本地文件不存在：{source}")

        if not items and len(dirs) == 1:
            raise TransferError("没有可上传的文件")

        all_paths = sorted(set(dirs) | {item.dest for item in items})
        stats = self._remote_stats(all_paths)
        conflicts = [item.dest for item in items if stats.get(item.dest) is not None]
        blocked: list[str] = []
        for directory in sorted(dirs):
            value = stats.get(directory)
            if value is not None and value != -1:
                blocked.append(directory)
        for item in items:
            if stats.get(item.dest) == -1:
                blocked.append(item.dest)
        return TransferPlan(
            direction="upload",
            items=items,
            dirs=sorted(dirs, key=lambda p: (p.count("/"), p)),
            conflicts=conflicts,
            blocked=sorted(set(blocked)),
            target=target,
        )

    @staticmethod
    def _add_upload_item(items, seen_dest, local_path, dest, name):
        if dest in seen_dest:
            raise TransferError(
                f"多个本地项目会写入同一设备路径：{dest}\n({seen_dest[dest]} 与 {local_path})"
            )
        seen_dest[dest] = local_path
        items.append(
            TransferItem(
                source=local_path,
                dest=dest,
                name=name,
                relative=dest.lstrip("/"),
                size=os.path.getsize(local_path),
            )
        )

    def prepare_download(self, sources: list[str], target_local: str) -> TransferPlan:
        target = os.path.abspath(os.path.expanduser(target_local))
        if not os.path.isdir(target):
            raise TransferError(f"本地目标文件夹不存在：{target}")
        items: list[TransferItem] = []
        dirs: set[str] = set()
        seen_dest: dict[str, str] = {}
        for raw_source in sources:
            source = normalize_remote(raw_source)
            stat = self.stat(source)
            if stat is None:
                raise TransferError(f"设备路径不存在：{source}")
            if stat >= 0:
                name = remote_name(source)
                dest = os.path.join(target, name)
                self._add_download_item(items, seen_dest, source, dest, name, stat)
                continue
            name = remote_name(source) or "device_root"
            local_root = os.path.join(target, name)
            dirs.add(local_root)
            tree = self._mpy.tree(source) if self._mpy else None
            if not (isinstance(tree, tuple) and len(tree) == 3):
                raise DeviceError(f"读取设备目录失败：{source}")
            _, _, children = tree
            self._walk_download_tree(source, local_root, children or [], items, dirs, seen_dest)

        conflicts = [item.dest for item in items if os.path.lexists(item.dest)]
        blocked: list[str] = []
        for directory in dirs:
            if os.path.lexists(directory) and not os.path.isdir(directory):
                blocked.append(directory)
        for item in items:
            if os.path.isdir(item.dest):
                blocked.append(item.dest)
        return TransferPlan(
            direction="download",
            items=items,
            dirs=sorted(dirs, key=lambda p: (p.count(os.sep), p)),
            conflicts=conflicts,
            blocked=sorted(set(blocked)),
            target=target,
        )

    def _walk_download_tree(self, remote_dir, local_dir, children, items, dirs, seen_dest):
        dirs.add(local_dir)
        for child in children:
            try:
                name, size, sub = child[:3]
            except Exception as exc:
                raise DeviceError("设备目录树格式无法识别") from exc
            name = name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name)
            remote_path = join_remote(remote_dir, name)
            local_path = os.path.join(local_dir, name)
            if sub is None:
                self._add_download_item(
                    items, seen_dest, remote_path, local_path, name, int(size or 0)
                )
            else:
                self._walk_download_tree(remote_path, local_path, sub, items, dirs, seen_dest)

    @staticmethod
    def _add_download_item(items, seen_dest, source, dest, name, size):
        key = os.path.normcase(os.path.abspath(dest))
        if key in seen_dest:
            raise TransferError(
                f"多个设备项目会下载到同一位置：{dest}\n({seen_dest[key]} 与 {source})"
            )
        seen_dest[key] = source
        items.append(
            TransferItem(
                source=source,
                dest=dest,
                name=name,
                relative=os.path.relpath(dest, os.path.dirname(dest)),
                size=int(size),
            )
        )

    # -------------------------------------------------------------- transfer
    def execute_plan(
        self,
        plan: TransferPlan,
        overwrite: bool,
        cancel_event: threading.Event,
        progress_callback: Callable[[dict], None] | None = None,
    ) -> TransferResult:
        mpy = self._require_mpy()
        if plan.blocked:
            preview = "、".join(plan.blocked[:3])
            more = "…" if len(plan.blocked) > 3 else ""
            raise TransferError(
                f"目标中存在无法覆盖的类型冲突：{preview}{more}\n请先手动处理这些项目。"
            )

        started = time.monotonic()
        completed_bytes = 0
        completed = 0
        skipped = 0
        failed = 0
        errors: list[str] = []
        last_emit = [0.0]
        current_index = 0

        def emit(phase: str, item: TransferItem | None, file_done: int,
                 message: str = "", force: bool = False):
            now = time.monotonic()
            if not force and now - last_emit[0] < 0.05:
                return
            last_emit[0] = now
            elapsed = max(0.001, now - started)
            total = plan.total_bytes
            done = min(total, completed_bytes + max(0, file_done))
            speed = done / elapsed if elapsed > 0 else 0.0
            payload = {
                "phase": phase,
                "direction": plan.direction,
                "file_index": current_index,
                "file_total": plan.file_count,
                "file_name": item.relative if item is not None else "",
                "file_size": item.size if item is not None else 0,
                "file_done": min(item.size, file_done) if item is not None else 0,
                "done_bytes": done,
                "total_bytes": total,
                "speed": speed,
                "elapsed": elapsed,
                "message": message,
                "completed": completed,
                "skipped": skipped,
                "failed": failed,
            }
            if progress_callback:
                progress_callback(payload)

        try:
            emit("preparing", None, 0, "正在准备目标文件夹…", force=True)
            if plan.direction == "upload":
                self._ensure_remote_dirs(plan.dirs)
            else:
                for directory in plan.dirs:
                    os.makedirs(directory, exist_ok=True)

            for index, item in enumerate(plan.items, start=1):
                if cancel_event.is_set():
                    raise TransferCancelled
                current_index = index
                emit("file", item, 0, "", force=True)
                will_skip = False
                if plan.direction == "upload":
                    will_skip = (not overwrite) and item.dest in plan.conflict_set
                else:
                    will_skip = (not overwrite) and os.path.lexists(item.dest)
                if will_skip:
                    skipped += 1
                    emit("skipped", item, item.size, "已跳过同名文件", force=True)
                    completed_bytes += item.size
                    continue

                if plan.direction == "upload":
                    try:
                        with open(item.source, "rb") as handle:
                            data = handle.read()
                    except OSError as exc:
                        failed += 1
                        errors.append(f"{item.relative}: {_short_error(exc)}")
                        emit("error", item, item.size, errors[-1], force=True)
                        completed_bytes += item.size
                        continue

                    def on_put_progress(transferred, total, _item=item, _size=len(data)):
                        if cancel_event.is_set():
                            raise TransferCancelled
                        emit("transfer", _item, min(transferred, _size))

                    try:
                        mpy.put(
                            data,
                            item.dest,
                            progress_callback=on_put_progress,
                            compress=bool(self.info.get("compression")),
                        )
                    except TransferCancelled:
                        self._discard_partial_upload(item.dest)
                        raise
                    except ConnError as exc:
                        self._close_download_handle()
                        raise DeviceConnectionLost(str(exc)) from exc
                    except Exception as exc:
                        self._close_download_handle()
                        failed += 1
                        errors.append(f"{item.relative}: {_short_error(exc)}")
                        emit("error", item, item.size, errors[-1], force=True)
                        completed_bytes += item.size
                        continue
                    completed += 1
                    emit("file_done", item, len(data), "", force=True)
                    completed_bytes += len(data)
                else:
                    def on_get_progress(transferred, total, _item=item):
                        if cancel_event.is_set():
                            raise TransferCancelled
                        emit("transfer", _item, transferred)

                    try:
                        data = self._download_file(
                            item.source, item.size, on_get_progress, cancel_event
                        )
                    except TransferCancelled:
                        raise
                    except ConnError as exc:
                        raise DeviceConnectionLost(str(exc)) from exc
                    except Exception as exc:
                        failed += 1
                        errors.append(f"{item.relative}: {_short_error(exc)}")
                        emit("error", item, item.size, errors[-1], force=True)
                        completed_bytes += item.size
                        continue

                    if cancel_event.is_set():
                        raise TransferCancelled
                    if item.size > 0 and len(data) != item.size:
                        failed += 1
                        errors.append(
                            f"{item.relative}: 大小校验失败（设备 {item.size} B，接收 {len(data)} B）"
                        )
                        emit("error", item, item.size, errors[-1], force=True)
                        completed_bytes += item.size
                        continue
                    try:
                        os.makedirs(os.path.dirname(item.dest), exist_ok=True)
                        temp_dest = item.dest + ".mpypart"
                        with open(temp_dest, "wb") as handle:
                            handle.write(data)
                        os.replace(temp_dest, item.dest)
                    except OSError as exc:
                        failed += 1
                        errors.append(f"{item.relative}: {_short_error(exc)}")
                        emit("error", item, len(data), errors[-1], force=True)
                        completed_bytes += len(data)
                        continue
                    completed += 1
                    emit("file_done", item, len(data), "", force=True)
                    completed_bytes += len(data)

            if cancel_event.is_set():
                raise TransferCancelled
            elapsed = time.monotonic() - started
            emit("done", None, 0, "", force=True)
            return TransferResult(
                direction=plan.direction,
                completed=completed,
                skipped=skipped,
                failed=failed,
                canceled=False,
                elapsed=elapsed,
                errors=errors,
                total_files=plan.file_count,
            )
        except TransferCancelled:
            elapsed = time.monotonic() - started
            emit("cancelled", None, 0, "传输已取消", force=True)
            return TransferResult(
                direction=plan.direction,
                completed=completed,
                skipped=skipped,
                failed=failed,
                canceled=True,
                elapsed=elapsed,
                errors=errors,
                total_files=plan.file_count,
            )

    # ----------------------------------------------------- download internals
    def _download_file(self, remote_path, expected_size, progress_callback, cancel_event):
        mpy = self._require_mpy()
        mpy.import_module("ubinascii as ub")
        try:
            mpy.comm.exec(f"f = open({remote_path!r}, 'rb')", timeout=10)
        except ConnError as exc:
            raise DeviceConnectionLost(str(exc)) from exc
        data = bytearray()
        try:
            while True:
                if cancel_event.is_set():
                    raise TransferCancelled
                try:
                    chunk64 = mpy.comm.exec_eval(
                        f"ub.b2a_base64(f.read({DOWNLOAD_CHUNK_SIZE}))", timeout=20
                    )
                except ConnError:
                    raise
                except Exception as exc:
                    raise TransferError(f"读取设备文件失败：{_short_error(exc)}") from exc
                if not chunk64:
                    break
                try:
                    raw = base64.b64decode(chunk64)
                except Exception as exc:
                    raise TransferError("设备返回的数据格式错误") from exc
                # MicroPython returns b"\n" for b2a_base64(b"") at EOF.
                # Treat an empty decoded chunk as the end of the file.
                if not raw:
                    break
                data.extend(raw)
                if progress_callback:
                    progress_callback(len(data), expected_size or len(data))
        finally:
            try:
                mpy.comm.exec("f.close()", timeout=5)
            except Exception:
                pass
        return bytes(data)

    def _close_download_handle(self):
        if self._mpy is None:
            return
        try:
            self._mpy.comm.exec("f.close()", timeout=5)
        except Exception:
            pass

    def _discard_partial_upload(self, remote_path):
        if self._mpy is None:
            return
        try:
            self._mpy.comm.exec("f.close()", timeout=5)
        except Exception:
            pass
        try:
            if self._mpy.stat(remote_path) is not None:
                self._mpy.delete(remote_path)
        except Exception:
            pass


def _chip_name(machine: str, platform: str) -> str:
    match = re.search(r"(ESP32[-A-Za-z0-9]*)", machine)
    if match:
        chip = match.group(1).replace("ESP32S3", "ESP32-S3")
        return chip
    if platform:
        return platform.upper()
    return "MicroPython"


def _micropython_version(version: str) -> str:
    match = re.search(r"MicroPython\s+v?([^\s;]+)", version)
    if match:
        return match.group(1)
    return version.split(";")[0].strip()
