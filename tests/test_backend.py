"""Integration test for the mpytool-backed device layer.

Run from the repository root while a MicroPython board is connected:

    python tests/test_backend.py --port COM7

The test only touches /__mpy_manager_test__ and cleans it up afterwards.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mpy_file_manager.device import DeviceSession

TEST_ROOT = "/__mpy_manager_test__"


def log(message):
    print(message, flush=True)


def make_tree(base):
    src = os.path.join(base, "sample")
    os.makedirs(os.path.join(src, "空目录"), exist_ok=True)
    os.makedirs(os.path.join(src, "sub", "deep"), exist_ok=True)
    files = {
        os.path.join(src, "hello.py"): b"print('hello from mPy manager')\n" * 200,
        os.path.join(src, "sub", "data.bin"): os.urandom(64 * 1024),
        os.path.join(src, "sub", "deep", "中文名称.txt"): "设备文件管理器".encode("utf-8") * 100,
        os.path.join(src, "sub", "empty.bin"): b"",
    }
    for path, data in files.items():
        with open(path, "wb") as handle:
            handle.write(data)
    return src, files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="COM7")
    args = parser.parse_args()
    base = tempfile.mkdtemp(prefix="mpy-manager-test-")
    session = DeviceSession(args.port)
    try:
        started = time.time()
        info = session.open()
        log(f"CONNECTED {info['chip']} MicroPython {info['micropython']} in {time.time()-started:.2f}s")
        log(f"CHUNK {info['chunk_size']} deflate={info['compression']}")
        log(f"STORAGE {info['storage']}")
        log(f"ROOT entries: {[e.name for e in session.list_dir('/')][:12]}")

        if session.stat(TEST_ROOT) is not None:
            session.delete_paths([TEST_ROOT])
        session.create_dir(TEST_ROOT)

        src, files = make_tree(base)
        log(f"UPLOAD PLAN: {src}")
        t0 = time.time()
        plan = session.prepare_upload([src], TEST_ROOT)
        log(
            f"  files={plan.file_count} bytes={plan.total_bytes} "
            f"dirs={len(plan.dirs)} conflicts={len(plan.conflicts)} "
            f"blocked={plan.blocked} prep={time.time()-t0:.2f}s"
        )
        assert plan.file_count == len(files), plan.file_count
        assert not plan.conflicts, plan.conflicts

        progress = []

        def on_progress(payload):
            progress.append(payload)

        t0 = time.time()
        result = session.execute_plan(plan, overwrite=False, cancel_event=threading.Event(), progress_callback=on_progress)
        elapsed = time.time() - t0
        log(
            f"UPLOAD: {result.summary} in {elapsed:.2f}s "
            f"({plan.total_bytes/elapsed/1024:.1f} KB/s), progress events={len(progress)}"
        )
        assert result.completed == len(files), result
        assert result.failed == 0, result.errors

        for path in files:
            rel = os.path.relpath(path, src).replace(os.sep, "/")
            remote = TEST_ROOT + "/sample/" + rel
            got = session.stat(remote)
            assert got == os.path.getsize(path), (remote, got)
        log("UPLOAD SIZE VERIFY OK")
        log(f"DEVICE TREE: {session._mpy.tree(TEST_ROOT + '/sample')}")

        # Plan again to verify conflict detection and skipping.
        plan2 = session.prepare_upload([src], TEST_ROOT)
        assert len(plan2.conflicts) == len(files), plan2.conflicts
        skipped = session.execute_plan(
            plan2, overwrite=False, cancel_event=threading.Event()
        )
        assert skipped.skipped == len(files) and skipped.completed == 0, skipped
        log(f"SKIP CONFLICTS OK: {skipped.summary}")

        # Download the complete directory and compare every file.
        out_dir = os.path.join(base, "downloads")
        os.makedirs(out_dir)
        plan3 = session.prepare_download([TEST_ROOT + "/sample"], out_dir)
        log(
            f"DOWNLOAD PLAN: files={plan3.file_count} bytes={plan3.total_bytes} "
            f"dirs={len(plan3.dirs)} conflicts={len(plan3.conflicts)}"
        )
        assert plan3.file_count == len(files)
        progress.clear()
        t0 = time.time()
        result3 = session.execute_plan(plan3, overwrite=False, cancel_event=threading.Event(), progress_callback=on_progress)
        elapsed = time.time() - t0
        log(
            f"DOWNLOAD: {result3.summary} in {elapsed:.2f}s "
            f"({plan3.total_bytes/elapsed/1024:.1f} KB/s), events={len(progress)}"
        )
        assert result3.completed == len(files), result3
        downloaded_root = os.path.join(out_dir, "sample")
        for path, data in files.items():
            rel = os.path.relpath(path, src)
            local = os.path.join(downloaded_root, rel)
            with open(local, "rb") as handle:
                got = handle.read()
            assert got == data, f"content mismatch: {rel}"
        log("DOWNLOAD CONTENT VERIFY OK")

        # Re-download into the populated folder: conflicts, skip and overwrite.
        plan3b = session.prepare_download([TEST_ROOT + "/sample"], out_dir)
        assert len(plan3b.conflicts) == len(files), plan3b.conflicts
        skipped_download = session.execute_plan(
            plan3b, overwrite=False, cancel_event=threading.Event()
        )
        assert skipped_download.skipped == len(files), skipped_download
        overwritten_download = session.execute_plan(
            plan3b, overwrite=True, cancel_event=threading.Event()
        )
        assert overwritten_download.completed == len(files), overwritten_download
        log("DOWNLOAD CONFLICT SKIP/OVERWRITE OK")

        # Overwrite pass should rewrite the files.
        plan4 = session.prepare_upload([src], TEST_ROOT)
        overwritten = session.execute_plan(
            plan4, overwrite=True, cancel_event=threading.Event()
        )
        assert overwritten.completed == len(files), overwritten
        log(f"OVERWRITE OK: {overwritten.summary}")

        # Cancellation should be honored during a larger transfer.
        big_dir = os.path.join(base, "big")
        os.makedirs(big_dir)
        with open(os.path.join(big_dir, "big.bin"), "wb") as handle:
            handle.write(os.urandom(256 * 1024))
        plan5 = session.prepare_upload([os.path.join(big_dir, "big.bin")], TEST_ROOT)
        cancel = threading.Event()

        def cancel_soon(payload):
            if payload.get("phase") == "transfer" and payload.get("file_done", 0) > 0:
                cancel.set()

        t0 = time.time()
        canceled = session.execute_plan(
            plan5, overwrite=True, cancel_event=cancel, progress_callback=cancel_soon
        )
        log(f"CANCEL TEST: canceled={canceled.canceled} after {time.time()-t0:.2f}s")
        assert canceled.canceled
        maybe_partial = TEST_ROOT + "/big.bin"
        if session.stat(maybe_partial) is not None:
            # Cleanup from the transfer should have removed the partial file.
            raise AssertionError("partial upload remained after cancellation")
        log("CANCEL CLEANUP OK")

        storage = session.refresh_storage()
        log(f"FINAL STORAGE {storage}")
        log("ALL BACKEND TESTS PASSED")
    except Exception:
        traceback.print_exc()
        raise
    finally:
        try:
            if session.stat(TEST_ROOT) is not None:
                session.delete_paths([TEST_ROOT])
                log("REMOTE CLEANUP OK")
        except Exception:
            pass
        try:
            session.close()
        except Exception:
            pass
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
