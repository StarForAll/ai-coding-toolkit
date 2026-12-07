"""session.py — 对象键、旧绑定只读与可丢弃侧车（S1b 后不再承载宿主身份）。

S1b 删除了 anchors/attachments/host-map/auto identity；`load_binding` 的合成对象指针
只回答“这个 key 指向哪个对象”，不是持久绑定、不是写入许可。
"""

from __future__ import annotations

import os
import re
import sys
import uuid

from . import records
from .paths import join

HOST_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
UUID4_HEX_RE = re.compile(r"^[0-9a-f]{32}$")

BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"
PROVIDERS = ("host", "wf")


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
    # 2026-12-04 盲审（r43 P1/P7）：留档必须同时**解除 live 绑定**——只复制不删会让
    # “同一在途对象只允许一个会话推进”失效（接管/轮换后旧会话仍能推进同一对象）。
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

MATCH, GONE, UNVERIFIED = "match", "gone", "unverified"
ALIVE, DEAD = "alive", "dead"

# 裁决结果
USE, NEW = "USE", "NEW"
BLOCK_EVIDENCE = "evidence_unknown"
BLOCK_AMBIGUOUS = "ambiguous_shared_root"
BLOCK_OTHER_BOUNDARY = "other_boundary_alive"
BLOCK_OTHER_ROOT = "other_root_alive"


def boot_id() -> str:
    try:
        with open(BOOT_ID_PATH, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


class Probe:
    """读取进程事实的唯一入口；测试可替换 ``stat_of``/``exe_of``/``boot``。"""

    def __init__(self, boot: str | None = None):
        self.boot = boot if boot is not None else boot_id()

    def stat_of(self, pid: int):
        """返回 None（**确认不存在**）或 dict；读不到时抛 OSError（unverified）。

        `ENOENT`/`ProcessLookupError` 必须映射成 None（= dead/gone），不能与 `EACCES`
        等读取失败混为一谈——否则"进程已死"会被当成"证据未知"，续接路径被永久阻断
        （identity-redesign §2.3d 的三值要求）。
        字段解析只有 `lock.stat_fields` 一处（2026-12-01 r1 审查 R1-01）：授予端与探测端
        必须读同一个字段，comm 含空格/括号时不能各自按空白切分。
        """
        from . import lock as lock_mod

        try:
            record = lock_mod.stat_record(pid)
        except (FileNotFoundError, ProcessLookupError):
            return None
        except (OSError, ValueError, TypeError) as exc:
            raise OSError(f"/proc/{int(pid)}/stat unreadable: {exc}") from exc
        record["pid"] = int(pid)
        return record

    def exe_of(self, pid: int):
        try:
            return os.path.basename(os.readlink(f"/proc/{int(pid)}/exe"))
        except OSError:
            return None

    def name_of(self, pid: int):
        """basename(readlink(exe))；readlink 失败时退化为 comm（仍不参与"是否 agent"的推断）。"""
        return self.exe_of(pid) or (self.stat_of(pid) or {}).get("comm")


def _anchor_key(payload: dict) -> str:
    return records.sha256_hex(records.canonical_bytes(payload))


def l1_anchor(probe: Probe | None = None):
    """会话锚：getsid(0) 指向的会话 leader（§2.2）。

    不再用 tty（R0 实测 pty 编号与 inode 都会复用），tty 仅作审计。
    """
    probe = probe or Probe()
    sid = os.getsid(0)
    if sid <= 1:
        return None
    try:
        leader = probe.stat_of(sid)
    except OSError:
        return None
    if leader is None:
        return None
    if leader["state"] == "Z":
        return None
    return {
        "kind": "sid",
        "boot": probe.boot,
        "sid": sid,
        "sid_start": leader["start"],
        "leader": probe.name_of(sid) or leader["comm"],
    }


def candidates(probe: Probe | None = None):
    """只返回 L1（会话 leader）；L2 祖先链已删除（2026-12-05 收敛）。

    无 L1 的环境用显式信封或宿主映射；不再用进程祖先链猜终端。
    """
    probe = probe or Probe()
    anchor = l1_anchor(probe)
    return [anchor] if anchor else []


def anchor_key(anchor: dict):
    if not anchor:
        return None
    if anchor["kind"] == "sid":
        payload = {"boot": anchor["boot"], "kind": "sid", "sid": anchor["sid"],
                   "sid_start": anchor["sid_start"]}
    else:
        payload = {"boot": anchor["boot"], "kind": "pid", "exe": anchor["exe"],
                   "pid": anchor["pid"], "start": anchor["start"]}
    return _anchor_key(payload)


def state_of_l1(recorded, current_boot: str, probe: Probe | None = None) -> str:
    """attached_l1 的三值：null=gone、boot 不同=gone、ENOENT=gone、start 不符=gone、读不到=unverified。"""
    if recorded is None:
        return GONE
    if not isinstance(recorded, dict):
        return UNVERIFIED
    if recorded.get("boot") and recorded.get("boot") != current_boot:
        return GONE
    sid = recorded.get("sid")
    sid_start = recorded.get("sid_start")
    if not isinstance(sid, int) or sid_start is None:
        return UNVERIFIED
    probe = probe or Probe(current_boot)
    try:
        leader = probe.stat_of(sid)
    except OSError:
        return UNVERIFIED
    if leader is None:
        return GONE
    if leader["state"] == "Z":
        return GONE
    return MATCH if leader["start"] == str(sid_start) else GONE


def state_of_root(root, current_boot: str, probe: Probe | None = None) -> str:
    """根的三值：pid 型 alive/dead/unverified；sid 型按 (boot,sid,sid_start) 全等。"""
    if not isinstance(root, dict):
        return UNVERIFIED
    kind = root.get("kind")
    if root.get("boot") and root.get("boot") != current_boot:
        return DEAD
    if kind == "sid":
        # 与 L1 锚同一套判定（唯一实现）：sid 型根此前只凭 `sid_start` 字段就判 ALIVE，
        # 同一 boot 内会话已死亡也看不出来，会让写权/并发判定永久卡住（六轮复核 b.8）。
        state = state_of_l1({"boot": root.get("boot"), "sid": root.get("sid"),
                             "sid_start": root.get("sid_start")}, current_boot, probe)
        if state == MATCH:
            return ALIVE
        return DEAD if state == GONE else UNVERIFIED
    pid = root.get("pid")
    if not isinstance(pid, int):
        return UNVERIFIED
    probe = probe or Probe(current_boot)
    try:
        info = probe.stat_of(pid)
    except OSError:
        return UNVERIFIED
    if info is None:
        return DEAD
    if info["state"] == "Z":
        return DEAD
    return ALIVE if info["start"] == str(root.get("start")) else DEAD


def _same_root(left, right) -> bool:
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    if left.get("kind") != right.get("kind"):
        return False
    if left.get("boot") != right.get("boot"):
        return False
    if left["kind"] == "sid":
        return left.get("sid") == right.get("sid") and \
            str(left.get("sid_start")) == str(right.get("sid_start"))
    return left.get("pid") == right.get("pid") and \
        str(left.get("start")) == str(right.get("start"))


def other_roots(session_state: dict, current_root) -> list:
    """other_roots(S) = S.roots − {current_root}（§2.3d 的唯一定义）。"""
    roots = (session_state or {}).get("roots") or []
    return [root for root in roots if not _same_root(root, current_root)]


def adjudicate(candidates_state, current_root, path: str = "P1", probe: Probe | None = None) -> dict:
    """唯一裁决函数（§2.3d）。

    candidates_state：[{session_key, attached_l1, roots}]；命中分支传 owners，
    miss 分支传"有效会话 ∩ roots 含当前 root"。
    """
    if path not in PATHS:
        raise ValueError(f"unknown identity path: {path!r}")
    probe = probe or Probe()
    boot = probe.boot
    cands = [item for item in (candidates_state or []) if isinstance(item, dict)]

    if not cands:
        return {"verdict": NEW, "reason": None, "session_key": None, "facts": {}}

    l1_states = {id(item): state_of_l1(item.get("attached_l1"), boot, probe) for item in cands}
    other_state = {}
    alive_any = False
    unknown_any = False
    for item in cands:
        states = []
        for root in other_roots(item, current_root):
            state = state_of_root(root, boot, probe)
            states.append(state)
            if state == ALIVE:
                alive_any = True
            elif state == UNVERIFIED:
                unknown_any = True
        other_state[id(item)] = states

    l1_unknown_any = (path != "P2") and any(s == UNVERIFIED for s in l1_states.values())
    evidence_unknown = l1_unknown_any or unknown_any

    if path == "P2":
        gone = list(cands)
    else:
        gone = [item for item in cands if l1_states[id(item)] == GONE]

    single_gone = len(cands) == 1 and len(gone) == 1

    if single_gone and not alive_any and not evidence_unknown:
        return {"verdict": USE, "reason": None, "session_key": cands[0].get("session_key"),
                "facts": {"anchor_degraded": "l2-only" if path != "P2" else "l1-drift"}}

    if single_gone and not alive_any and evidence_unknown:
        return {"verdict": BLOCK_EVIDENCE, "reason": BLOCK_EVIDENCE,
                "session_key": None, "facts": {"l1_unknown": l1_unknown_any, "roots_unknown": unknown_any}}

    if len(gone) > 1:
        return {"verdict": BLOCK_AMBIGUOUS, "reason": BLOCK_AMBIGUOUS, "session_key": None,
                "facts": {"candidates": len(cands), "gone": len(gone)}}

    if not gone and l1_unknown_any:
        return {"verdict": BLOCK_EVIDENCE, "reason": BLOCK_EVIDENCE, "session_key": None,
                "facts": {"l1_unknown": True}}

    if not gone:
        return {"verdict": BLOCK_OTHER_BOUNDARY, "reason": BLOCK_OTHER_BOUNDARY,
                "session_key": None, "facts": {"candidates": len(cands)}}

    if len(cands) > len(gone):
        return {"verdict": BLOCK_OTHER_BOUNDARY, "reason": BLOCK_OTHER_BOUNDARY,
                "session_key": None, "facts": {"candidates": len(cands), "gone": len(gone)}}

    if alive_any:
        return {"verdict": BLOCK_OTHER_ROOT, "reason": BLOCK_OTHER_ROOT,
                "session_key": None, "facts": {}}

    return {"verdict": BLOCK_AMBIGUOUS, "reason": BLOCK_AMBIGUOUS, "session_key": None, "facts": {}}
