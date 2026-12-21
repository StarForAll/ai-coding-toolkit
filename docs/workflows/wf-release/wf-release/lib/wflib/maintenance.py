"""maintenance.py — 维护回执的**提交层账本**（机制稿 §4.5）。

为什么需要独立账本：`.wf/writer.json` 是运行态（v42 S10 明确忽略），把它当"回执是否已持久化"
的证据，会让所有回执永远停在 `applied_pending_commit`（实测：探针读不到它 → 永远 pending）。
账本放到 `.wf/install/`——它已是 protocol 里的**项目数据**（committed 层），与
`release-manifest.json` / `installation.json` 同层，不新增层、不改 S10。

一行一条 append-only 记录：
`{operation, preview_digest, head_before, changes: [{path, before, after}], at}`
"""

from __future__ import annotations

import errno
import fcntl
import json
import os

from . import records

JOURNAL_REL = ".wf/install/maintenance.jsonl"
MAINTENANCE_REL = ".wf/.runtime/maintenance.json"
MARKER_REL = MAINTENANCE_REL


def _marker_path(root):
    return os.path.join(str(root), ".wf", ".runtime", "maintenance.json")


def _boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id", "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return None


def _alive(marker):
    if not isinstance(marker, dict) or marker.get("__invalid__"):
        return False
    pid = marker.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    boot = marker.get("boot_id")
    current = _boot_id()
    if boot and current and boot != current:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def maintenance_projection(marker, alive):
    """维护标记状态分类的唯一纯函数（四个入口保持同一文本块）。

    独立脚本（install/uninstall/repair）必须能在运行时损坏时单文件运行、不能导入 wflib；
    分类逻辑因此以同一文本块存在，由测试逐字一致与跨入口等价断言；读写/存活探测是
    各入口环境的薄包装，不再各自维护状态分类。
    """
    path = MAINTENANCE_REL
    if marker is None:
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": None, "marker": None, "path": path, "alive": False,
                "exits": []}
    if not isinstance(marker, dict) or marker.get("__invalid__"):
        return {"state": "corrupt", "status": "corrupt", "blocks_writes": True,
                "operation": None, "marker": None, "path": path, "alive": False,
                "exits": ["维护标记不可解析：不能自动清理；运行 .wf/bin/repair.py 预览，确认后备份并隔离"]}
    status = str(marker.get("status") or "").lower()
    if status in ("done", "finished", "completed"):
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": marker.get("operation"), "marker": marker,
                "path": path, "alive": False, "exits": []}
    if status not in ("running", "aborting"):
        state = "unknown"
        exits = ["维护标记状态未知：不能自动清理；运行 .wf/bin/repair.py 预览，确认后备份并隔离"]
    elif alive:
        state = "active"
        exits = ["等维护结束（人跑完 upgrade/repair/uninstall）后再重试；维护期间不排队、不接管"]
    else:
        state = "interrupted"
        exits = ["上一次维护中断：重跑原维护命令续做；或运行 .wf/bin/repair.py 清理标记并保留现场"]
    return {"state": state, "status": state, "blocks_writes": True,
            "operation": marker.get("operation"), "marker": marker, "path": path,
            "alive": bool(alive), "exits": exits}


def lock_busy(root):
    """只读观察正在持有的文件锁；读不到时如实返回未知。"""
    path = os.path.join(str(root), ".wf-lock")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError as exc:
        return True if exc.errno in (errno.EACCES, errno.EAGAIN) else None
    finally:
        os.close(fd)


def project(root):
    """维护标记事实投影（I/O 薄包装）：状态分类统一走 maintenance_projection。"""
    try:
        with open(_marker_path(root), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        marker = data if isinstance(data, dict) else {"__invalid__": True}
    except FileNotFoundError:
        marker = None
    except (OSError, ValueError):
        marker = {"__invalid__": True}
    return maintenance_projection(marker, _alive(marker))


def diagnostic(root):
    state = project(root)
    if state["blocks_writes"]:
        state["lock_busy"] = lock_busy(root)
        if state["state"] == "active" and state["lock_busy"] is False:
            state["exits"] = ["标记中的 PID 仍存在，当前路径未观测到 flock；"
                              "运行 .wf/bin/repair.py 预览，核对是否仍有维护后再处置"]
    return state


def append(root, entry):
    """把一次维护操作的结果追加进账本（调用方负责把它纳入同一次提交）。"""
    record = {
        "operation": entry.get("operation"),
        "kind": entry.get("kind"),
        "preview_digest": entry.get("preview_digest"),
        "head_before": entry.get("head_before"),
        "changes": [dict(item) for item in entry.get("changes") or [] if isinstance(item, dict)],
        "receipt_git_state": entry.get("receipt_git_state"),
        "result": entry.get("result"),
        "disposition": entry.get("disposition"),
        "lock_removed": entry.get("lock_removed"),
        "at": entry.get("at") or records.now_str(),
    }
    path = os.path.join(str(root), JOURNAL_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def parse(text):
    """解析账本文本；坏行**跳过并计数**（不因一行坏了就当整本没有）。"""
    entries, problems = [], []
    for number, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            problems.append({"line": number, "reason": "unparsable journal line"})
            continue
        if isinstance(item, dict) and item.get("operation"):
            entries.append(item)
        else:
            problems.append({"line": number, "reason": "journal line lacks operation"})
    return entries, problems


def load(root):
    """读工作树里的账本（用于展示与统计；判定持久化要读**提交树**那份）。"""
    path = os.path.join(str(root), JOURNAL_REL)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return parse(handle.read())
    except FileNotFoundError:
        return [], []


def find(entries, operation):
    """按 `operation` 找最后一条记录（同一操作可能重入多次，以最后一次为准）。"""
    found = None
    for entry in entries:
        if entry.get("operation") == operation:
            found = entry
    return found
