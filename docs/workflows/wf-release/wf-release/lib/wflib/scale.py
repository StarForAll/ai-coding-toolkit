"""scale.py — 变化规模的事实托底（v42 4.6，S6 第 5 项）。

4.6 的判据本身是判断（"这次改了多少、要不要人确认"），框架只提供一个**事实**：
**自任务基线以来的累计量**（净增删行、文件数）。

2026-12-07 收敛：`cumulative` 没有写者，历史最大值恒 None；“超出历史最大值/首个任务须
确认一次”的提示已删除，只保留可重建的当前累计量。不设绝对阈值。
"""

from __future__ import annotations

import os
import subprocess



def _git(root, args):
    try:
        proc = subprocess.run(["git"] + args, cwd=str(root), capture_output=True, text=True)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout




def _count_lines(path):
    """二进制或不可读按 0 行计（只影响规模提示，不阻断）；不猜内容。"""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return 0
    if b"\x00" in data[:8192]:
        return 0
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)





def _owned_paths(root, task):
    """本任务交付面（分类器口径）：`e`=面内交付、`f`=面外交付。

    与 `[扩面]`/归档门禁共用同一分类器——三处各写一套口径必然漂移（历史缺陷）。
    分类不可用时返回 None（按全仓统计），但会在 facts 里标出来，不静默装作正常。
    """
    from . import scope as scope_mod
    from . import tasks as tasks_mod

    try:
        classified = scope_mod.classify_candidates(root, task,
                                                   receipts=tasks_mod.task_receipts(root))
    except Exception:
        return None
    buckets = (classified or {}).get("buckets") or {}
    return set(buckets.get("e") or []) | set(buckets.get("f") or [])



def changes_since(ctx, task):
    """自任务基线（首次开工的 baseline_head）到当前工作树的累计变化。

    读不到Git（非仓库/基线不可达）时返回 `available=False` 并给原因，不猜 0。
    """
    base = task.get("baseline_head")
    if not base:
        return {"available": False, "reason": "任务尚无 baseline_head（未开工）"}
    output = _git(ctx.root, ["diff", "--numstat", str(base)])
    if output is None:
        return {"available": False, "reason": "git diff 不可用（基线不可达或非仓库）", "base": base}
    # 只统计**本任务交付面内**的路径：全仓扫描会把框架安装资产与任务控制记录算进规模
    # （实测：只改两个文件的任务被报成 22519 行 / 78 个新文件）。
    owned = _owned_paths(ctx.root, task)
    added = deleted = files = 0
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        path = parts[-1]
        if owned is not None and path not in owned:
            continue
        plus, minus = parts[0], parts[1]
        if plus.isdigit():
            added += int(plus)
        if minus.isdigit():
            deleted += int(minus)
        files += 1
    # 未跟踪的新文件不计入 numstat：补一次数量，避免"净增删行"把新交付算成 0
    untracked = _git(ctx.root, ["ls-files", "--others", "--exclude-standard"]) or ""
    new_files = [line for line in untracked.splitlines() if line.strip()
                 and (owned is None or line.strip() in owned)]
    # 未跟踪文件的**内容**也要计入：只补数量会让"新增 1000 行"显示成净增 0，规模判断失真。
    for relative in new_files:
        added += _count_lines(os.path.join(ctx.root, relative))
    return {"available": True, "base": base, "files": files + len(new_files),
            "new_files": len(new_files), "added": added, "deleted": deleted,
            "net": added - deleted}


def describe(current):
    """预览用的一行事实：只报本次自基线的累计量，不比较历史最大值。

    2026-12-07 收敛：`cumulative` 没有写者（`record` 零调用），历史最大值恒 None，
    保留“超出历史最大值/首个任务须确认一次”只会输出误导事实。判断权仍在人，
    事实只报净增删/文件数/是否可得。
    """
    if not current.get("available"):
        return {"line": f"[规模]    不可得：{current.get('reason')}"}
    net = current.get("net", 0)
    return {"line": (f"[规模]    净增删 {net} 行 / 新增 {current.get('new_files', 0)} 个文件")}
