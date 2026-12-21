"""maintenance.py — 维护回执的**提交层账本**（机制稿 §4.5）。

为什么需要独立账本：`.wf/writer.json` 是运行态（v42 S10 明确忽略），把它当"回执是否已持久化"
的证据，会让所有回执永远停在 `applied_pending_commit`（实测：探针读不到它 → 永远 pending）。
账本放到 `.wf/install/`——它已是 protocol 里的**项目数据**（committed 层），与
`release-manifest.json` / `installation.json` 同层，不新增层、不改 S10。

一行一条 append-only 记录：
`{operation, preview_digest, head_before, changes: [{path, before, after}], at}`
"""

from __future__ import annotations

import json
import os

from . import records

JOURNAL_REL = ".wf/install/maintenance.jsonl"
MAINTENANCE_REL = ".wf/.runtime/maintenance.json"
MARKER_REL = MAINTENANCE_REL


def _marker_path(root):
    return os.path.join(str(root), ".wf", ".runtime", "maintenance.json")


def maintenance_projection(marker, alive=False):
    """维护标记的简化投影：只有 normal / pending / corrupt。

    2026-12-21 产品裁决：删除 active/interrupted/unknown 四态与 boot_id/PID 存活探测；
    标记存在即表示上一次维护未完成，写入命令阻断并给出“重跑原命令/repair 清理”两个出口。
    旧 schema=1 的 done 标记兼容为 normal（避免升级后旧残留挡住业务）。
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
    if marker.get("schema_version") == 1 and str(marker.get("status") or "").lower() in (
            "done", "finished", "completed"):
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": marker.get("operation"), "marker": marker,
                "path": path, "alive": False, "exits": []}
    return {"state": "pending", "status": "pending", "blocks_writes": True,
            "operation": marker.get("operation"), "marker": marker, "path": path,
            "alive": False,
            "exits": ["上一维护未完成：重跑原维护命令续做（同一命令会沿用原操作）；"
                      "或运行 .wf/bin/repair.py 预览，确认后备份并清理标记"]}


def project(root):
    """维护标记事实投影（I/O 薄包装）：状态分类统一走 maintenance_projection。"""
    try:
        with open(_marker_path(root), "r", encoding="utf-8") as handle:
            import json as _json
            data = _json.load(handle)
        marker = data if isinstance(data, dict) else {"__invalid__": True}
    except FileNotFoundError:
        marker = None
    except (OSError, ValueError):
        marker = {"__invalid__": True}
    return maintenance_projection(marker, False)


def diagnostic(root):
    return project(root)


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
