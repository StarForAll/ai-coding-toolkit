"""session.py — 对象键与可丢弃侧车（不承载宿主身份，也不读旧绑定文件）。

S1b 删除了 anchors/attachments/host-map/auto identity；R12（2026-12-12）删除了
`.wf/session-bindings/*.json` 的读取、巡检与修复已删除；`object_ref` 只把显式对象键
（`task:<id>`/`<run>:<id>`）合成为指针，只回答“这个 key 指向哪个对象”，不是持久绑定、
不是写入许可。
"""

from __future__ import annotations

import os

from . import records
from .paths import join




def object_ref(key):
    """对象键 → `{kind, id}`（`task:<id>`/`run:<id>`）；其他键返回 None。

    对象只由显式 `--task`/`--run` 给出；本函数只合成指针，不读任何文件，
    也不是持久绑定或写入许可。
    """
    if isinstance(key, str) and ":" in key:
        kind, _, ident = key.partition(":")
        if kind in ("task", "run") and ident:
            return {"kind": kind, "id": ident}
    return None


def runtime_path(root, key: str):
    return join(root, f".wf/.runtime/objects/{key}.json")


def _replace_runtime(root, key: str, payload: dict):
    """整份写侧车（**只由 `update_runtime` 调用**，不对外）。

    侧车承载该对象/请求键的本地意图（`pending_action`/`stop_request`）；按 key 共享而非
    单会话私有，同键写入走合并写以免一个调用点抹掉另一个调用点刚写的意图。
    """
    try:
        records.write_json(runtime_path(root, key), payload)
        return True
    except OSError:
        return False


def load_runtime(root, key: str):
    """读本对象侧车（可丢弃定位缓存）；缺失或不可解析返回 None，不阻断读取。"""
    try:
        return records.load_json(runtime_path(root, key))
    except OSError:
        return None


def update_runtime(root, key: str, **fields):
    """**合并写**本对象侧车：不同意图字段共用同一条记录，写者不得互相覆盖。

    这是侧车的唯一公开写入 API；调用点只提交自己要更新的字段，不构造整份记录。
    写失败按机制稿只降级可见（返回 None），不阻断读取或写入判定。
    """
    current = load_runtime(root, key)
    payload = dict(current) if isinstance(current, dict) else {}
    payload.update(fields)
    return payload if _replace_runtime(root, key, payload) else None


# --------------------------------------------------------------------------
# 会话本地意图（pending_action）
# --------------------------------------------------------------------------
# 2026-12-05（写权降级批 1）：`task-new` / `run create` / `bind` 的父动作原本记在
# `.wf/writer.json` 上。那是**共享**记录，写入必须避让他人（task-new 为此长出
# `_skip_writer_write`，run create 漏了守卫直接覆盖别人的 action）。这些意图按定义
# 就是**该对象/请求键的**（目标固定、按同一 key 续做），所以归侧车：写入不再需要避让，
# 中断续做语义不变（同一 key 同一文件；同键并发依赖合并写，不承诺跨会话隔离）。
PENDING_ACTION = "pending_action"


def load_pending_action(root, key: str):
    """读该对象/请求键未结案的父动作；缺失/损坏返回 None（不阻断，按无意图处理）。"""
    runtime = load_runtime(root, key)
    action = (runtime or {}).get(PENDING_ACTION) if isinstance(runtime, dict) else None
    return action if isinstance(action, dict) else None


def save_pending_action(root, key: str, action):
    """写回该对象/请求键的父动作（每步落盘，中断可续）。写失败只降级可见。"""
    return update_runtime(root, key, **{PENDING_ACTION: action})


def clear_pending_action(root, key: str):
    return update_runtime(root, key, **{PENDING_ACTION: None})
