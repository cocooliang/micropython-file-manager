"""Single-threaded Qt bridge around :class:`DeviceSession`.

All serial traffic for a board must be serialized.  A one-worker executor keeps
the GUI thread responsive while guaranteeing that listing, transfers and file
operations never talk to the REPL at the same time.
"""

from __future__ import annotations

import threading
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, Signal

from .device import DeviceConnectionLost, DeviceSession, TransferPlan, TransferResult


class DeviceService(QObject):
    task_finished = Signal(int, object, object)
    progress = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="mpytool-serial"
        )
        self._tasks: dict[int, tuple[Callable | None, Callable | None]] = {}
        self._task_lock = threading.Lock()
        self._next_task = 0
        self._shutting_down = False
        self.cancel_event = threading.Event()
        self.session: DeviceSession | None = None
        self.task_finished.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)

    # ------------------------------------------------------------- plumbing
    @property
    def has_session(self) -> bool:
        return self.session is not None

    def submit(
        self,
        work: Callable[[], Any],
        on_success: Callable[[Any], None] | None = None,
        on_error: Callable[[BaseException], None] | None = None,
    ) -> int:
        if self._shutting_down:
            raise RuntimeError("应用正在退出")
        self._next_task += 1
        task_id = self._next_task
        with self._task_lock:
            self._tasks[task_id] = (on_success, on_error)
        try:
            future = self._executor.submit(work)
        except RuntimeError:
            with self._task_lock:
                self._tasks.pop(task_id, None)
            raise
        future.add_done_callback(
            lambda done, tid=task_id: self._complete(tid, done)
        )
        return task_id

    def _complete(self, task_id: int, future: Future) -> None:
        try:
            result = future.result()
            error = None
        except BaseException as exc:  # noqa: BLE001 - forwarded to the GUI
            result = None
            error = exc
        if not self._shutting_down:
            self.task_finished.emit(task_id, result, error)

    def _dispatch(self, task_id: int, result: object, error: object) -> None:
        with self._task_lock:
            callbacks = self._tasks.pop(task_id, None)
        if callbacks is None:
            return
        on_success, on_error = callbacks
        try:
            if error is not None:
                if on_error is not None:
                    on_error(error)  # type: ignore[arg-type]
                else:
                    traceback.print_exception(type(error), error, None)
            elif on_success is not None:
                on_success(result)
        except Exception:
            traceback.print_exc()

    def require_session(self) -> DeviceSession:
        if self.session is None:
            raise DeviceConnectionLost("设备尚未连接")
        return self.session

    # ------------------------------------------------------------- lifecycle
    def connect_device(
        self,
        port: str,
        on_success: Callable[[dict], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work() -> dict:
            old_session = self.session
            self.session = None
            if old_session is not None:
                old_session.close()
            session = DeviceSession(port)
            try:
                info = session.open()
            except Exception:
                session.close()
                raise
            self.session = session
            return info

        return self.submit(work, on_success, on_error)

    def disconnect_device(
        self,
        on_success: Callable[[None], None] | None = None,
        on_error: Callable[[BaseException], None] | None = None,
    ) -> int:
        self.cancel_event.set()

        def work():
            session = self.session
            self.session = None
            if session is not None:
                session.close()
            return None

        return self.submit(work, on_success, on_error)

    def shutdown(self) -> None:
        """Do a best-effort close that also unblocks an active serial read."""
        self._shutting_down = True
        self.cancel_event.set()
        session = self.session
        self.session = None
        if session is not None:
            try:
                session.close()
            except Exception:
                pass
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass

    # ------------------------------------------------------------- operations
    def list_remote(
        self,
        path: str,
        on_success: Callable[[list], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().list_dir(path)

        return self.submit(work, on_success, on_error)

    def refresh_storage(
        self,
        on_success: Callable[[dict], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().refresh_storage()

        return self.submit(work, on_success, on_error)

    def create_remote_dir(
        self,
        path: str,
        on_success: Callable[[None], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().create_dir(path)

        return self.submit(work, on_success, on_error)

    def delete_remote(
        self,
        paths: list[str],
        on_success: Callable[[int], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().delete_paths(paths)

        return self.submit(work, on_success, on_error)

    def rename_remote(
        self,
        source: str,
        dest: str,
        on_success: Callable[[None], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().rename(source, dest)

        return self.submit(work, on_success, on_error)

    def stop_program(
        self,
        on_success: Callable[[None], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().stop_program()

        return self.submit(work, on_success, on_error)

    def restart_and_disconnect(
        self,
        on_success: Callable[[None], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            session = self.require_session()
            self.session = None
            try:
                session.restart_program()
            finally:
                session.close()
            return None

        return self.submit(work, on_success, on_error)

    def prepare_upload(
        self,
        sources: list[str],
        target: str,
        on_success: Callable[[TransferPlan], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().prepare_upload(sources, target)

        return self.submit(work, on_success, on_error)

    def prepare_download(
        self,
        sources: list[str],
        target: str,
        on_success: Callable[[TransferPlan], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        def work():
            return self.require_session().prepare_download(sources, target)

        return self.submit(work, on_success, on_error)

    def execute_plan(
        self,
        plan: TransferPlan,
        overwrite: bool,
        on_success: Callable[[TransferResult], None],
        on_error: Callable[[BaseException], None],
    ) -> int:
        cancel = threading.Event()
        self.cancel_event = cancel

        def work():
            session = self.require_session()
            return session.execute_plan(
                plan,
                overwrite,
                cancel,
                progress_callback=self.progress.emit,
            )

        return self.submit(work, on_success, on_error)

    def cancel_transfer(self) -> None:
        self.cancel_event.set()
