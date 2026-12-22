"""lock.py — 最小互斥（机制稿 §4.1）。

锁对象固定为项目根 `.wf-lock`：只创建、不删除，内容固定 `wf-lock-v1\\n`。
互斥完全由内核 flock 承担；不再写入/探测持锁者进程线索（E1，2026-12-21）。
"""

from __future__ import annotations

import errno
import fcntl
import os
import re
import stat
import time

LOCK_NAME = ".wf-lock"
LOCK_MARK = b"wf-lock-v1\n"
WAIT_LIMIT_SECONDS = 5.0
RETRY_INTERVAL_SECONDS = 0.05


class LockError(Exception):
    pass


class LockBusy(LockError):
    def __init__(self, message, path):
        super().__init__(message)
        self.path = path


class LockUnavailable(LockError):
    """锁对象不可识别/初始化未完成：交人核实处置，普通入口不认领、不覆写（机制稿 §4.1）。"""

    def __init__(self, message, path, facts=None):
        super().__init__(message)
        self.path = path
        self.facts = facts or {}


LockMismatch = LockUnavailable


class LockHandle:
    def __init__(self, path, fd):
        self.path = path
        self.fd = fd
        self._released = False

    def adopt(self, other):
        """接管另一个句柄已经取得的锁，保持本对象身份不变（见 `outside`）。

        `outside()` 必须在提交后回锁，但调用方是用 `with lock.acquire(...) as handle`
        持有本对象的；若改成把"新句柄"赋回变量，`with` 退出时释放的仍是旧对象、新锁会泄漏。
        因此重新取到的锁装回同一个对象：句柄身份稳定，锁的所有权事实也稳定。
        """
        if not isinstance(other, LockHandle) or other._released or other.fd is None:
            raise LockError("cannot adopt a released lock handle")
        self.fd = other.fd
        self._released = False
        other.fd = None
        other._released = True

    def release(self):
        if self._released or self.fd is None:
            return
        try:
            # 释放即撤销历史持锁者事实（E1 起不再写入；保留裸标记，旧 holder 行不再出现）
            try:
                os.lseek(self.fd, 0, os.SEEK_SET)
                os.write(self.fd, LOCK_MARK)
                os.ftruncate(self.fd, len(LOCK_MARK))
                os.fsync(self.fd)
            except OSError:
                pass
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
            self._released = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def lock_path(root):
    return os.path.join(str(root), LOCK_NAME)


def _read_mark(fd):
    """读首段，用于判定标记；兼容其后可能跟历史 holder 行。"""
    os.lseek(fd, 0, os.SEEK_SET)
    return os.read(fd, 256)


def recognizable_mark(content):
    """固定标记的前缀可补写；兼容旧版留下的 holder 诊断行，下次取得锁时重写为裸标记。"""
    if LOCK_MARK.startswith(content):
        return True
    return (content.startswith(LOCK_MARK)
            and re.fullmatch(rb"holder pid=[0-9]+ start=(?:[0-9]+|unknown)\n",
                             content[len(LOCK_MARK):]) is not None)


def mark_readable(root):
    """只读核对锁路径与头部；异常类型不阻塞诊断进程。"""
    try:
        fd = os.open(lock_path(root), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    try:
        info = os.fstat(fd)
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and recognizable_mark(_read_mark(fd)))
    except OSError:
        return False
    finally:
        os.close(fd)


def _write_mark(fd):
    """写固定标记；E1 起不再追加持锁者进程事实。"""
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, LOCK_MARK)
    os.ftruncate(fd, len(LOCK_MARK))
    os.fsync(fd)


def _open_exclusive(path):
    """首次创建用排他创建；已存在则只读打开（不创建、不截断）。"""
    try:
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return os.open(path, os.O_RDWR)


def acquire(root, timeout=WAIT_LIMIT_SECONDS, holder_hint=None):
    """有界等待的排他获取；返回 LockHandle（机制稿 §4.1：排他创建、不认领未知内容）。"""
    root_real = os.path.realpath(str(root))
    path = os.path.join(root_real, LOCK_NAME)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = _open_exclusive(path)
        except OSError as exc:
            raise LockError(f"cannot open lock: {exc}") from exc
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                os.close(fd)
                raise LockError(f"flock failed: {exc}") from exc
            os.close(fd)
            if time.monotonic() >= deadline:
                suffix = f" (waiter: {holder_hint})" if holder_hint else ""
                raise LockBusy(f"lock busy{suffix}; waited {timeout:.1f}s", path)
            time.sleep(RETRY_INTERVAL_SECONDS)
            continue
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise LockUnavailable("lock object is not a regular file", path)
            real = os.path.realpath(path)
            if not real.startswith(root_real + os.sep):
                raise LockUnavailable("lock object real path escapes the project root", path)
            on_disk = os.stat(path)
            if (on_disk.st_dev, on_disk.st_ino) != (info.st_dev, info.st_ino):
                raise LockUnavailable("lock object replaced during acquire", path)
            content = _read_mark(fd)
            # 先抢到真实锁。创建进程可能在写首行前中断，或比本进程晚取得锁。
            if not recognizable_mark(content):
                raise LockUnavailable("unknown lock mark; use repair to preserve it", path)
            # 等锁期间前任维护进程可能中断；写入前重读标记。
            from . import maintenance

            state = maintenance.project(root)
            if state["blocks_writes"]:
                raise LockBusy(state["exits"][0], path)
            _write_mark(fd)
        except FileNotFoundError as exc:
            os.close(fd)
            raise LockUnavailable("lock object removed during acquire", path) from exc
        except BaseException:
            os.close(fd)
            raise
        return LockHandle(path, fd)


def outside(handle, root, run, holder_hint=None):
    """在**锁外**执行一次 git 子进程，随后把锁重新装回同一个句柄（机制稿 §4.1）。

    归档、收工与放弃的记录组提交都是 git 子进程（可能含 hook/签名），持锁时长不应等于
    提交时长——锁只保护控制记录的读改写。调用方必须先持有 `handle`；本函数释放它、
    执行 `run()`、再重新取得锁并装回同一对象，所以调用方的 `with` 退出仍会释放当前锁。

    期间别的写者有合法机会取锁：回锁后必须**重读记录**并按 revision/对象事实判定未被
    改写，不能拿锁外的内存快照继续写（`_apply_abandon` 的 reload 就是这个义务）。
    """
    if not isinstance(handle, LockHandle) or handle._released:
        raise LockError("outside() requires a held lock handle")
    handle.release()
    try:
        return run()
    finally:
        handle.adopt(acquire(root, holder_hint=holder_hint))
