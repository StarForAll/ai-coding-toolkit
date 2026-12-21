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
            # 首行是固定标记；其后是持锁者事实行（供只读存活探测）
            self.assertTrue(content.startswith(lock.LOCK_MARK))
            self.assertIn(b"holder pid=", content)
        finally:
            handle.release()
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), lock.LOCK_MARK)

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


if __name__ == "__main__":
    unittest.main()
