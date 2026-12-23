"""锁原语与机制稿 §4.1 的排他创建/不认领语义。"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..",
                                "docs", "workflows", "wf", "payload", "lib"))

from wflib import lock  # noqa: E402


class LockContractTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-lock-")
        self.path = os.path.join(self.root, lock.LOCK_NAME)

    def test_first_acquire_creates_mark_exclusively(self):
        handle = lock.acquire(self.root)
        try:
            with open(self.path, "rb") as stream:
                content = stream.read()
            # E1（2026-12-21）：锁内容固定为标记，不再写 pid/start 诊断行
            self.assertEqual(content, lock.LOCK_MARK)
        finally:
            handle.release()
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), lock.LOCK_MARK)

    def test_legacy_holder_mark_is_unknown_and_refused(self):
        """旧格式不是"可复用标记"：wf 无正式用户，不保留旧 holder 行兼容。

        未知内容按 repair 出口拒绝，且**原字节保持**（不认领、不改写他人的锁文件）。
        """
        legacy = lock.LOCK_MARK + b"holder pid=123 start=456\n"
        with open(self.path, "wb") as stream:
            stream.write(legacy)
        with self.assertRaises(lock.LockUnavailable) as caught:
            lock.acquire(self.root)
        self.assertIn("unknown lock mark", str(caught.exception))
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), legacy)

    def test_existing_mark_is_reused(self):
        with open(self.path, "wb") as stream:
            stream.write(lock.LOCK_MARK)
        handle = lock.acquire(self.root)
        handle.release()

    def test_empty_mark_is_rebuilt_under_flock(self):
        open(self.path, "wb").close()
        with lock.acquire(self.root):
            with open(self.path, "rb") as stream:
                self.assertTrue(stream.read().startswith(lock.LOCK_MARK))

    def test_partial_mark_is_rebuilt_in_place(self):
        with open(self.path, "wb") as stream:
            stream.write(b"wf-lock")
        before = os.stat(self.path).st_ino
        with lock.acquire(self.root):
            self.assertEqual(os.stat(self.path).st_ino, before)
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), lock.LOCK_MARK)

    def test_unknown_mark_is_not_overwritten(self):
        content = b"wf-lock-other"
        with open(self.path, "wb") as stream:
            stream.write(content)
        with self.assertRaises(lock.LockUnavailable):
            lock.acquire(self.root)
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), content)

    def test_symlinked_lock_outside_root_is_refused(self):
        outside = tempfile.mkdtemp(prefix="wf-lock-out-")
        with open(os.path.join(outside, "target"), "wb") as stream:
            stream.write(lock.LOCK_MARK)
        os.symlink(os.path.join(outside, "target"), self.path)
        with self.assertRaises(lock.LockUnavailable):
            lock.acquire(self.root)


class ScopedLockTest(unittest.TestCase):
    """对象级锁（a.4）：不同对象并行、同对象排他、维护锁与全部对象互斥。"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-lock-scope-")
        self.path = os.path.join(self.root, lock.LOCK_NAME)

    def test_different_scopes_run_in_parallel(self):
        first = lock.acquire(self.root, scopes=["task:a"])
        try:
            with lock.acquire(self.root, scopes=["task:b"], timeout=0.5):
                with open(self.path, "rb") as stream:
                    self.assertEqual(stream.read(), lock.LOCK_MARK)
        finally:
            first.release()

    def test_same_scope_is_serialized(self):
        first = lock.acquire(self.root, scopes=["task:a"])
        try:
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["task:a"], timeout=0.15)
        finally:
            first.release()

    def test_project_exclusive_blocks_scoped_objects(self):
        global_lock = lock.acquire(self.root, holder_hint="maintenance")
        try:
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["task:a"], timeout=0.15)
        finally:
            global_lock.release()

    def test_scoped_object_blocks_project_exclusive(self):
        scoped = lock.acquire(self.root, scopes=["task:a"])
        try:
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, holder_hint="maintenance", timeout=0.15)
        finally:
            scoped.release()

    def test_outside_reacquires_the_same_object_scope(self):
        handle = lock.acquire(self.root, holder_hint="task-a", scopes=["task:a"])
        seen = []

        def commit():
            with lock.acquire(self.root, holder_hint="other", scopes=["task:a"],
                              timeout=0.5):
                seen.append("other")
            return "committed"

        try:
            self.assertEqual(lock.outside(handle, self.root, commit), "committed")
            self.assertEqual(seen, ["other"])
            # outside 回来后句柄仍持有同一对象锁，且可再次正常释放。
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["task:a"], timeout=0.15)
        finally:
            handle.release()
        with lock.acquire(self.root, scopes=["task:a"], timeout=0.5):
            pass


if __name__ == "__main__":
    unittest.main()
