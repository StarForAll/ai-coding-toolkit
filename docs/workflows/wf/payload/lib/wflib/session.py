"""session.py — 对象键、旧绑定只读与可丢弃侧车（S1b 后不再承载宿主身份）。

S1b 删除了 anchors/attachments/host-map/auto identity；`load_binding` 的合成对象指针
只回答“这个 key 指向哪个对象”，不是持久绑定、不是写入许可。
"""

from __future__ import annotations

import os
import uuid

from . import records
from .paths import join




def session_key(session: dict) -> str:
    """对象/显式会话的稳定键（只作记录归属，不是宿主身份）。"""
    provider = (session or {}).get("provider")
    identity = (session or {}).get("identity") or {}
    return records.sha256_hex(records.canonical_bytes({"provider": provider, "identity": identity}))


STATELESS_KEYS = frozenset({"definition", "review-context", "run", "bind"})


def binding_path(root, key: str):
    return join(root, f".wf/session-bindings/{key}.json")


def load_binding(root, key: str, default=None):
    """读会话绑定；S1 的显式对象键（`task:<id>`/`run:<id>`）返回合成指针。

    合成指针只回答“这个 key 指向哪个对象”，不是持久绑定、不参与写入许可；
    真实绑定文件存在时始终优先（旧 enable/bind 会话保持原行为）。
    """
    data = records.load_json(binding_path(root, key), None)
    if data is not None:
        return data
    if key in STATELESS_KEYS:
        return None
    if isinstance(key, str) and ":" in key:
        kind, _, ident = key.partition(":")
        if kind in ("task", "run") and ident:
            return {
                "schema_version": 1,
                "id": key,
                "revision": 0,
                "created_at": None,
                "updated_at": None,
                "write_mark": None,
                "action": None,
                "identity": {"provider": "wf", "value": {"issued_id": "stateless"}},
                "instance_id": "stateless",
                "object": {"kind": kind, "id": ident},
                "bound_at": None,
                "stateless": True,
            }
    return default


def archive_binding(root, key: str, binding) -> str | None:
    """把即将被覆盖的旧绑定留档（2026-12-04 人裁：同会话可选新对象，旧绑定保留为历史）。

    落点 `.wf/session-bindings/history/<key>-<时间戳>.json`；同一秒内重复写按序号补齐。
    """
    if not isinstance(binding, dict) or not binding:
        return None
    history = join(root, ".wf/session-bindings/history")
    os.makedirs(history, exist_ok=True)
    stamp = records.now_str().replace(":", "").replace("-", "").replace(".", "")
    rel = f".wf/session-bindings/history/{key}-{stamp}.json"
    target = join(root, rel)
    suffix = 1
    while os.path.exists(target):
        rel = f".wf/session-bindings/history/{key}-{stamp}-{suffix}.json"
        target = join(root, rel)
        suffix += 1
    records.write_json(target, binding)
    # 留档同时解除 live 绑定：旧绑定只作历史提示，不保留一个会继续被读命令当成默认对象的
    # 指针。绑定不是写许可——同一对象仍可被其他聊天显式处理（见 `binding_owners`）。
    live = join(root, f".wf/session-bindings/{key}.json")
    try:
        if os.path.exists(live):
            os.remove(live)
    except OSError:
        pass
    return rel


def save_binding(root, key: str, payload: dict):
    records.write_json(binding_path(root, key), payload)
    return payload


def binding_owners(root, kind: str, object_id: str, exclude_key: str | None = None):
    """绑定了同一对象的其他会话键（事实投影：同一对象**可以有多个绑定**）。

    绑定只是每会话的默认对象指针，不是写入许可；同一对象的并发记录写由 `.wf-lock` 串行化。
    """
    base = join(root, ".wf/session-bindings")
    if not os.path.isdir(base):
        return []
    if exclude_key in STATELESS_KEYS:
        # stateless 对象的真实绑定文件不引入其他会话（它们不是“另一个聊天”）。
        return []
    owners = []
    for name in sorted(os.listdir(base)):
        if not name.endswith(".json"):
            continue
        key = name[:-5]
        if exclude_key and key == exclude_key:
            continue
        record = records.load_json(join(base, name), None) or {}
        obj = record.get("object") or {}
        if obj.get("kind") == kind and obj.get("id") == object_id:
            owners.append(key)
    return owners


def runtime_path(root, key: str):
    return join(root, f".wf/.runtime/sessions/{key}.json")


def _replace_runtime(root, key: str, payload: dict):
    """整份写侧车（**只由 `update_runtime` 调用**，不对外）。

    侧车同时承载"对象定位/游标"与"本次取得写权时的代次"两个生产者；任何调用点直接整份写
    都会把另一个生产者的字段抹掉（dogfood 实录：`run advance` 之后代次消失，下一步写操作被
    要求人工补协议）。因此对外只暴露合并写入口，整份替换下沉为内部实现。
    """
    try:
        records.write_json(runtime_path(root, key), payload)
        return True
    except OSError:
        return False


def load_runtime(root, key: str):
    """读本会话侧车（可丢弃定位缓存）；缺失或不可解析返回 None，不阻断读取。"""
    try:
        return records.load_json(runtime_path(root, key))
    except OSError:
        return None


def update_runtime_if_owned(root, key: str, **fields):
    """S1：只有记录里已有 `object` 时才合并写——防止 newer 侧车被旧宿主的空对象覆盖。"""
    current = load_runtime(root, key)
    if not isinstance(current, dict) or not current.get("object"):
        return None
    return update_runtime(root, key, **fields)


def update_runtime(root, key: str, **fields):
    """**合并写**本会话侧车：游标与写权代次共用同一条记录，写者不得互相覆盖。

    这是侧车的唯一公开写入 API；调用点只提交自己要更新的字段，不构造整份记录。
    写失败按机制稿只降级可见（返回 None），不阻断读取或写入判定。
    """
    current = load_runtime(root, key)
    payload = dict(current) if isinstance(current, dict) else {}
    payload.update(fields)
    return payload if _replace_runtime(root, key, payload) else None


def new_instance_id() -> str:
    return uuid.uuid4().hex


# --------------------------------------------------------------------------
# 会话本地意图（pending_action）
# --------------------------------------------------------------------------
# 2026-12-05（写权降级批 1）：`task-new` / `run create` / `bind` 的父动作原本记在
# `.wf/writer.json` 上。那是**共享**记录，写入必须避让他人（task-new 为此长出
# `_skip_writer_write`，run create 漏了守卫直接覆盖别人的 action）。这些意图按定义
# 就是**本会话的**（目标固定、只由本会话续做），所以归侧车：写入不再需要避让，
# 中断续做语义不变（同一 key 同一文件）。
PENDING_ACTION = "pending_action"


def load_pending_action(root, key: str):
    """读本会话未结案的父动作；缺失/损坏返回 None（不阻断，按无意图处理）。"""
    runtime = load_runtime(root, key)
    action = (runtime or {}).get(PENDING_ACTION) if isinstance(runtime, dict) else None
    return action if isinstance(action, dict) else None


def save_pending_action(root, key: str, action):
    """写回本会话的父动作（每步落盘，中断可续）。写失败只降级可见。"""
    return update_runtime(root, key, **{PENDING_ACTION: action})


def clear_pending_action(root, key: str):
    return update_runtime(root, key, **{PENDING_ACTION: None})


def check_platforms(platforms, session: dict):
    """S1b：平台在册不再是写前置；保留只读事实供 doctor/诊断。"""
    host = ((session or {}).get("identity") or {}).get("host_id")
    installed = [item for item in (platforms or []) if isinstance(item, str)]
    return None, {"host_id": host, "provider": (session or {}).get("provider"),
                  "installed_platforms": installed,
                  "identity_source": (session or {}).get("source")}
