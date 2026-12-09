"""lock.py — 最小互斥与存活线索（机制稿 §4.1）。

锁对象固定为项目根 `.wf-lock`：只创建、不删除，内容固定 `wf-lock-v1\\n`。
"""

from __future__ import annotations

import errno
import fcntl
import os
import time
import uuid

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
            # 释放即撤销持锁者事实：保留标记行，避免陈旧 pid 被当成存活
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
    """读首段，用于判定标记；允许其后跟持锁者事实行。"""
    os.lseek(fd, 0, os.SEEK_SET)
    return os.read(fd, len(LOCK_MARK) + 1)


def _write_mark(fd):
    """写标记行；随后追加持锁者进程事实（供只读存活探测），不改标记本身。"""
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, LOCK_MARK)
    os.ftruncate(fd, len(LOCK_MARK))
    detail = _holder_line()
    if detail:
        os.write(fd, detail.encode("utf-8"))
    os.fsync(fd)


def _holder_detail(path):
    """锁忙时读真实持锁者（pid/start），不把等待者自己的 hint 冒充成持锁者。

    2026-12-06 盲审 P2：`WF_WRITER_BUSY` 的消息此前写的是等待命令的 `holder_hint`
    （如 `holder: task-curate`），并行时指向受害者自己，找不到真正阻塞的会话。
    """
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read(256)
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("holder "):
            return line.strip()
    return None


def _holder_line():
    try:
        start = proc_start(os.getpid())
    except Exception:
        start = None
    return f"holder pid={os.getpid()} start={start or 'unknown'}\n"


def _open_exclusive(path):
    """首次创建用排他创建；已存在则只读打开（不创建、不截断）。"""
    try:
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644), True
    except FileExistsError:
        return os.open(path, os.O_RDWR), False


def acquire(root, timeout=WAIT_LIMIT_SECONDS, holder_hint=None):
    """有界等待的排他获取；返回 LockHandle（机制稿 §4.1：排他创建、不认领未知内容）。"""
    import stat as stat_mod

    root_real = os.path.realpath(str(root))
    path = os.path.join(root_real, LOCK_NAME)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd, created = _open_exclusive(path)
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
                detail = _holder_detail(path)
                suffix = (f" ({detail})" if detail else
                          f" (waiter: {holder_hint})" if holder_hint else "")
                raise LockBusy(f"lock busy{suffix}; waited {timeout:.1f}s", path)
            time.sleep(RETRY_INTERVAL_SECONDS)
            continue
        info = os.fstat(fd)
        if not stat_mod.S_ISREG(info.st_mode):
            os.close(fd)
            raise LockUnavailable("lock object is not a regular file", path)
        real = os.path.realpath(path)
        if not (real == root_real or real.startswith(root_real + os.sep)):
            os.close(fd)
            raise LockUnavailable("lock object real path escapes the project root", path, {"resolved": real})
        content = _read_mark(fd)
        if created:
            if content:
                os.close(fd)
                raise LockUnavailable("lock object appeared during exclusive creation", path,
                                      {"mark": content[:32].decode("latin-1")})
            _write_mark(fd)
        elif not content.startswith(LOCK_MARK):
            os.close(fd)
            raise LockUnavailable(
                "lock mark incomplete or unknown (initialization unfinished)", path,
                {"mark": content[:32].decode("latin-1") or "<empty>"})
        else:
            # 既有锁文件：刷新持锁者事实，别把上一任的 pid 当成当前持有者
            _write_mark(fd)
        try:
            on_disk = os.stat(path)
            opened = os.fstat(fd)
            if (on_disk.st_dev, on_disk.st_ino) != (opened.st_dev, opened.st_ino):
                raise LockUnavailable("lock object replaced or removed during acquire", path)
        except FileNotFoundError as exc:
            os.close(fd)
            raise LockUnavailable("lock object removed during acquire", path) from exc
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

# --------------------------------------------------------------------------
# 存活探测（机制稿 §4.1：持锁标记 + 存活探测 + 人工确认）
# --------------------------------------------------------------------------

def stat_fields(raw):
    """`/proc/<pid>/stat` 的唯一解析实现：从**最后一个** `)` 之后切分字段。

    comm（第 2 字段）可含空格与括号（`prctl(PR_SET_NAME)` 允许），整行按空白切分会让
    第 22 字段错位；授予与探测读同一字段必须走这里（2026-12-01 r1 审查 R1-01：两处解析
    不一致时活持有者会被误判成 PID 复用）。返回 `{comm, state, ppid, session, tty_nr, start}`；
    字段不足抛 ValueError（调用方按不可判处理）。
    """
    close = raw.rindex(")")
    comm = raw[raw.index("(") + 1:close]
    fields = raw[close + 2:].split()
    if len(fields) <= 19:
        raise ValueError("short stat line")
    return {"comm": comm, "state": fields[0], "ppid": int(fields[1]),
            "session": int(fields[3]), "tty_nr": int(fields[4]), "start": fields[19]}


def stat_record(pid):
    """读并解析 `/proc/<pid>/stat`；进程不存在抛 FileNotFoundError，读不到抛 OSError。"""
    with open(f"/proc/{int(pid)}/stat", "r", encoding="utf-8", errors="replace") as handle:
        return stat_fields(handle.read())


def proc_state(pid):
    """读 /proc/<pid>/stat 的三态事实：`(state, start)`，state ∈ running|gone|unknown。

    `gone` 只表示内核明确回答"该 pid 不存在"（FileNotFoundError）；权限拒绝、/proc
    不可读、字段不足都是 `unknown`——不可判不得当判死（2026-11-30 复核 F6）。
    """
    try:
        record = stat_record(pid)
    except FileNotFoundError:
        return "gone", None
    except (OSError, ValueError, TypeError):
        return "unknown", None
    return "running", record["start"]


def proc_start(pid):
    """该 pid 的进程启动时刻（/proc/<pid>/stat 第 22 字段）；不可得返回 None。"""
    return proc_state(pid)[1]


def holder_mark(root):
    """锁文件里登记的持锁事实（pid / 进程启动时刻），供只读探测；无登记返回 None。"""
    path = lock_path(root)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return None
    body = text.split("\n", 1)[1] if "\n" in text else ""
    if not body.startswith("holder "):
        return None
    fields = {}
    for token in body.strip().split():
        if "=" in token:
            key, value = token.split("=", 1)
            fields[key] = value
    return fields or None
