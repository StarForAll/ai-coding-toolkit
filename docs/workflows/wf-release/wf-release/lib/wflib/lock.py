"""lock.py — 最小互斥（机制稿 §4.1）。

两类锁对象：
- 项目根 `.wf-lock`：维护/跨对象操作的排他互斥；只创建、不删除，内容固定
  `wf-lock-v1\\n`。对象级操作用共享锁持有它，维护流程用排他锁进入；
- 对象级锁文件（`.wf/.runtime/locks/<hash>.lock`，运行态、gitignore）：仅串行化
  同一对象（task/run/请求键）的记录读改写，不同对象可并行。
互斥完全由内核 flock 承担；不再写入/探测持锁者进程线索（E1，2026-12-21）。
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import stat
import time

LOCK_NAME = ".wf-lock"
LOCK_MARK = b"wf-lock-v1\n"
WAIT_LIMIT_SECONDS = 5.0
RETRY_INTERVAL_SECONDS = 0.05
SCOPED_LOCK_DIR = os.path.join(".wf", ".runtime", "locks")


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




class LockHandle:
    def __init__(self, path, fd, *, extra=None, scoped=False, scopes=None,
                 root=None, timeout=WAIT_LIMIT_SECONDS, holder_hint=None):
        self.path = path
        self.fd = fd
        self._extra = list(extra or [])
        self._scoped = bool(scoped)
        self._scopes = scopes
        self._root = root
        self._timeout = timeout
        self._holder_hint = holder_hint
        self._released = False

    def adopt(self, other):
        """接管另一个句柄已经取得的锁，保持本对象身份不变（见 `outside`）。

        `outside()` 必须在提交后回锁，但调用方是用 `with lock.acquire(...) as handle`
        持有本对象的；若改成把"新句柄"赋回变量，`with` 退出时释放的仍是旧对象、新锁会泄漏。
        因此重新取到的锁装回同一个对象：句柄身份稳定，锁的所有权事实也稳定。
        """
        if not isinstance(other, LockHandle) or other._released or other.fd is None:
            raise LockError("cannot adopt a released lock handle")
        self.path = other.path
        self.fd = other.fd
        self._extra = list(other._extra)
        self._scoped = other._scoped
        self._scopes = other._scopes
        self._root = other._root
        self._timeout = other._timeout
        self._holder_hint = other._holder_hint
        self._released = False
        other.fd = None
        other._extra = []
        other._released = True

    def release(self):
        if self._released:
            return
        try:
            for _path, fd in reversed(self._extra):
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    os.close(fd)
                except OSError:
                    pass
            self._extra = []
            if self.fd is not None:
                try:
                    if not self._scoped:
                        # 排他路径保留既有裸标记；共享路径不改写项目锁内容。
                        try:
                            os.lseek(self.fd, 0, os.SEEK_SET)
                            os.write(self.fd, LOCK_MARK)
                            os.ftruncate(self.fd, len(LOCK_MARK))
                            os.fsync(self.fd)
                        except OSError:
                            pass
                    fcntl.flock(self.fd, fcntl.LOCK_UN)
                finally:
                    try:
                        os.close(self.fd)
                    except OSError:
                        pass
        finally:
            self.fd = None
            self._released = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def lock_path(root):
    return os.path.join(str(root), LOCK_NAME)


def _read_mark(fd):
    """读首段，用于判定标记（固定标记或其前缀）。"""
    os.lseek(fd, 0, os.SEEK_SET)
    return os.read(fd, 256)


def recognizable_mark(content):
    """只认固定标记（或其前缀，便于创建中断后补写）；旧格式/未知内容不视为锁对象。"""
    return LOCK_MARK.startswith(content)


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


def _validate_project_fd(fd, path, root_real):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise LockUnavailable("lock object is not a regular file", path)
    real = os.path.realpath(path)
    if not real.startswith(root_real + os.sep):
        raise LockUnavailable("lock object real path escapes the project root", path)
    on_disk = os.stat(path)
    if (on_disk.st_dev, on_disk.st_ino) != (info.st_dev, info.st_ino):
        raise LockUnavailable("lock object replaced during acquire", path)
    return info


def _flock_wait(fd, operation, path, *, deadline, timeout, holder_hint):
    while True:
        try:
            fcntl.flock(fd, operation | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise LockError(f"flock failed: {exc}") from exc
            if time.monotonic() >= deadline:
                suffix = f" (waiter: {holder_hint})" if holder_hint else ""
                raise LockBusy(f"lock busy{suffix}; waited {timeout:.1f}s", path)
            time.sleep(RETRY_INTERVAL_SECONDS)


def _acquire_project_exclusive_fd(root_real, path, *, deadline, timeout, holder_hint):
    while True:
        try:
            fd = _open_exclusive(path)
        except OSError as exc:
            raise LockError(f"cannot open lock: {exc}") from exc
        try:
            _flock_wait(fd, fcntl.LOCK_EX, path, deadline=deadline, timeout=timeout,
                        holder_hint=holder_hint)
        except BaseException:
            os.close(fd)
            raise
        try:
            _validate_project_fd(fd, path, root_real)
            content = _read_mark(fd)
            # 先抢到真实锁。创建进程可能在写首行前中断，或比本进程晚取得锁。
            if not recognizable_mark(content):
                raise LockUnavailable("unknown lock mark; use repair to preserve it", path)
            _write_mark(fd)
        except FileNotFoundError as exc:
            os.close(fd)
            raise LockUnavailable("lock object removed during acquire", path) from exc
        except BaseException:
            os.close(fd)
            raise
        return fd


def _acquire_project_shared_fd(root_real, path, *, deadline, timeout, holder_hint):
    """持共享 `.wf-lock`：对象级操作可并行，但维护排他锁会等待全部对象操作退出。"""
    while True:
        try:
            fd = os.open(path, os.O_RDWR)
        except FileNotFoundError:
            fd = _acquire_project_exclusive_fd(
                root_real, path, deadline=deadline, timeout=timeout,
                holder_hint=holder_hint)
            try:
                _flock_wait(fd, fcntl.LOCK_SH, path, deadline=deadline, timeout=timeout,
                            holder_hint=holder_hint)
            except BaseException:
                os.close(fd)
                raise
            return fd
        except OSError as exc:
            raise LockError(f"cannot open lock: {exc}") from exc
        try:
            _flock_wait(fd, fcntl.LOCK_SH, path, deadline=deadline, timeout=timeout,
                        holder_hint=holder_hint)
            _validate_project_fd(fd, path, root_real)
            content = _read_mark(fd)
            if not recognizable_mark(content):
                raise LockUnavailable("unknown lock mark; use repair to preserve it", path)
            if content == LOCK_MARK:
                return fd
        except FileNotFoundError as exc:
            os.close(fd)
            raise LockUnavailable("lock object removed during acquire", path) from exc
        except BaseException:
            os.close(fd)
            raise
        # 空/前缀标记：释放共享后以排他锁补齐标记，再降回共享。
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        repaired = _acquire_project_exclusive_fd(
            root_real, path, deadline=deadline, timeout=timeout, holder_hint=holder_hint)
        try:
            _flock_wait(repaired, fcntl.LOCK_SH, path, deadline=deadline, timeout=timeout,
                        holder_hint=holder_hint)
        except BaseException:
            os.close(repaired)
            raise
        return repaired


def _object_lock_targets(root_real, scopes):
    base = os.path.join(root_real, SCOPED_LOCK_DIR)
    try:
        os.makedirs(base, exist_ok=True)
    except OSError as exc:
        raise LockUnavailable(f"cannot create object lock directory: {exc}", base) from exc
    base_real = os.path.realpath(base)
    if not base_real.startswith(root_real + os.sep) or not os.path.isdir(base_real):
        raise LockUnavailable("object lock directory escapes the project root", base)
    targets = []
    for scope in scopes:
        digest = hashlib.sha256(scope.encode("utf-8")).hexdigest()[:32]
        targets.append((scope, os.path.join(base_real, digest + ".lock")))
    return targets


def _acquire_object_locks(targets, *, deadline, timeout, holder_hint):
    acquired = []
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    for scope, path in targets:
        while True:
            try:
                fd = os.open(path, os.O_RDWR | os.O_CREAT | nofollow, 0o644)
            except OSError as exc:
                _release_fd_list(acquired)
                if exc.errno == errno.ELOOP:
                    raise LockUnavailable("object lock must not be a symlink", path) from exc
                raise LockError(f"cannot open object lock: {exc}") from exc
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise LockUnavailable("object lock is not a regular file", path)
                _flock_wait(fd, fcntl.LOCK_EX, path, deadline=deadline, timeout=timeout,
                            holder_hint=holder_hint)
            except BaseException as exc:
                os.close(fd)
                _release_fd_list(acquired)
                if isinstance(exc, LockBusy):
                    raise LockBusy(f"{exc} (scope: {scope})", path) from exc
                raise
            acquired.append((path, fd))
            break
    return acquired


def _release_fd_list(entries):
    for _path, fd in reversed(entries or []):
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass


def acquire(root, timeout=WAIT_LIMIT_SECONDS, holder_hint=None, scopes=None):
    """获取互斥；返回 LockHandle（机制稿 §4.1）。

    - `scopes=None`：项目根 `.wf-lock` 排他（维护/跨对象操作），沿用既有排他语义；
    - `scopes=[...]`：共享 `.wf-lock` + 按 scope 排序的对象级排他锁；不同对象可并行，
      同一对象串行，维护排他锁仍会阻断对象操作。
    """
    root_real = os.path.realpath(str(root))
    path = os.path.join(root_real, LOCK_NAME)
    deadline = time.monotonic() + timeout
    if scopes is None:
        fd = _acquire_project_exclusive_fd(
            root_real, path, deadline=deadline, timeout=timeout, holder_hint=holder_hint)
        return LockHandle(path, fd, scoped=False, root=root_real, timeout=timeout,
                          holder_hint=holder_hint)
    scopes_tuple = tuple(sorted({str(item) for item in scopes if str(item)}))
    if not scopes_tuple:
        raise LockError("object lock requires at least one non-empty scope")
    project_fd = _acquire_project_shared_fd(
        root_real, path, deadline=deadline, timeout=timeout, holder_hint=holder_hint)
    try:
        targets = _object_lock_targets(root_real, scopes_tuple)
        extras = _acquire_object_locks(targets, deadline=deadline, timeout=timeout,
                                       holder_hint=holder_hint)
    except BaseException:
        _release_fd_list([(path, project_fd)])
        raise
    return LockHandle(path, project_fd, extra=extras, scoped=True, scopes=scopes_tuple,
                      root=root_real, timeout=timeout, holder_hint=holder_hint)


def acquire_objects(root, scopes, *, timeout=WAIT_LIMIT_SECONDS, holder_hint=None):
    """只取得对象级锁（不持项目共享锁），供锁外 Git 提交的跨进程串行使用。"""
    root_real = os.path.realpath(str(root))
    scopes_tuple = tuple(sorted({str(item) for item in scopes if str(item)}))
    if not scopes_tuple:
        raise LockError("object lock requires at least one non-empty scope")
    targets = _object_lock_targets(root_real, scopes_tuple)
    deadline = time.monotonic() + timeout
    extra = _acquire_object_locks(targets, deadline=deadline, timeout=timeout,
                                  holder_hint=holder_hint)
    return LockHandle(os.path.join(root_real, LOCK_NAME), None, extra=extra,
                      scoped=True, scopes=scopes_tuple, root=root_real,
                      timeout=timeout, holder_hint=holder_hint)


def outside(handle, root, run, holder_hint=None):
    """在**锁外**执行一次 git 子进程，随后把锁重新装回同一个句柄（机制稿 §4.1）。

    记录写只保护记录的读改写；归档/收工/放弃的记录组提交与实例结案提交都是可能含
    hook/签名的 git 子进程。调用方必须先持有 `handle`；本函数释放它、执行 `run()`、
    再按同一作用域重新取得锁并装回同一对象，所以调用方的 `with` 退出仍会释放当前锁。

    期间别的写者有合法机会取锁：回锁后必须**重读记录**并按 revision/对象事实判定未被
    改写，不能拿锁外的内存快照继续写（`_apply_abandon` 的 reload 就是这个义务）。
    """
    if not isinstance(handle, LockHandle) or handle._released:
        raise LockError("outside() requires a held lock handle")
    scopes = handle._scopes
    timeout = handle._timeout
    hint = holder_hint or handle._holder_hint
    handle.release()
    try:
        return run()
    finally:
        replacement = acquire(root, timeout=timeout, holder_hint=hint, scopes=scopes)
        handle.adopt(replacement)
