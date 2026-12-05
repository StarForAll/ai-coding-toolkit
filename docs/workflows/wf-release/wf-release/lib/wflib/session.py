"""session.py — 会话身份、SessionKey 与持久绑定（机制稿 §1.4）。

身份只来自请求信封，不读环境变量或命令行。W3-2（三轮）不变量补句：宿主映射文件
（`.wf/.runtime/host-session-map/`）是适配层持久化的宿主标识通道——入口读它的逻辑
等价于读信封的宿主会话标识，仅作宿主身份来源，不得用作其他身份通道（机制稿 §1.4）。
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

PROVIDERS = ("host", "wf")


class IdentityError(Exception):
    """身份字段缺失/非法（对应 WF_IDENTITY_UNRESOLVED 的事实面）。"""


def _identity_value(session: dict) -> dict:
    provider = session.get("provider")
    identity = session.get("identity")
    if provider not in PROVIDERS:
        raise IdentityError(f"unknown provider: {provider!r}")
    if not isinstance(identity, dict):
        raise IdentityError("identity missing")
    if provider == "host":
        host_id = identity.get("host_id")
        session_id = identity.get("session_id")
        if not isinstance(host_id, str) or not HOST_ID_RE.match(host_id):
            raise IdentityError("host_id missing or invalid")
        if not isinstance(session_id, str) or not session_id.strip():
            raise IdentityError("session_id missing")
        return {"host_id": host_id, "session_id": session_id}
    issued_id = identity.get("issued_id")
    if not isinstance(issued_id, str) or not UUID4_HEX_RE.match(issued_id):
        raise IdentityError("issued_id missing or not a UUID4 hex")
    return {"issued_id": issued_id}


def validate_session(session) -> dict:
    if not isinstance(session, dict):
        raise IdentityError("session object missing")
    value = _identity_value(session)
    instance_id = session.get("instance_id")
    if instance_id is not None and not isinstance(instance_id, str):
        raise IdentityError("instance_id must be a string or null")
    activation = session.get("activation")
    if activation is not None:
        if not isinstance(activation, dict) or activation.get("enabled") is not True:
            raise IdentityError("activation invalid")
    return {
        "provider": session["provider"],
        "identity": value,
        "instance_id": instance_id,
        "activation": activation,
    }


def session_key(session: dict) -> str:
    value = _identity_value(session)
    return records.sha256_hex(records.canonical_bytes({"provider": session["provider"], "identity": value}))


def binding_path(root, key: str):
    return join(root, f".wf/session-bindings/{key}.json")


def load_binding(root, key: str, default=None):
    return records.load_json(binding_path(root, key), default)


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
    """绑定了同一对象的其他会话键（事实投影：同一在途对象**可以有多个绑定**，

    写权只作诊断，不构成单写者互斥——2026-12-05 人裁删除“只允许一个推进者”的规则）。
    """
    base = join(root, ".wf/session-bindings")
    if not os.path.isdir(base):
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


def object_terminal_state(root, binding) -> str:
    """绑定对象是否已终态：`"terminal"` / `"in_flight"` / `"unknown"`（终态判据的唯一实现）。

    在途**解析**另有 `cli._inflight_session`：那里问的是"这是不是可续用会话"，记录缺失
    按"没有要保护的对象"处理（不算在途）；这里问的是"能不能换会话"，记录缺失证明不了
    终态，按 `unknown` 交核对。同一事实两个问题，两个答案都是对的。
    

    轮换（`enable --new-session`）与普通启用问的是同一个问题——"这个对象还占着本会话吗"。
    两处各判会把"找不到记录"读成两件事：轮换当终态放行、enable 标 unknown，于是同一事实
    既能换会话又会在 state 里被报成待核对。`unknown` 只表示**无法证明**终态（记录缺失/
    读不了），须交核对或恢复，不冒充终态。
    """
    try:
        # 形状防御在 try 内：绑定文件可能被写成非对象或 `{"object": "x"}`，
        # 那是"无法证明"而不是内部错误（旧实现整块 try 被删后这里会抛 AttributeError）。
        if not isinstance(binding, dict):
            return "unknown"
        obj = binding.get("object")
        obj = obj if isinstance(obj, dict) else {}
        kind = obj.get("kind")
        if kind == "task":
            from . import tasks as tasks_mod

            record = tasks_mod.load_task(root, str(obj.get("id")))
            if not isinstance(record, dict):
                return "unknown"
            return "terminal" if record.get("status") == "archived" else "in_flight"
        if kind == "run":
            from . import runs as runs_mod

            run = runs_mod.load_run(root, str(obj.get("id")))
            if not isinstance(run, dict):
                return "unknown"
            return "terminal" if run.get("terminal") is not None else "in_flight"
    except Exception:  # noqa: BLE001 — 只读探测失败只降级为 unknown，不阻断 enable
        return "unknown"
    return "unknown"


def object_rotation_ready(root, binding):
    """绑定对象是否处于"可安全留待后续接续"的状态：True/False/None(无法证明)。

    2026-11-29 人裁：暂停/未开工并释放写权后允许同边界 `enable --new-session` 换新会话
    （旧绑定保留为历史），新会话可 task-new/bind；写权未释放仍由 _rotate_session 的
    writer 检查拒绝。这里只回答问题，不做写权判断。
    """
    try:
        if not isinstance(binding, dict):
            return None
        obj = binding.get("object")
        obj = obj if isinstance(obj, dict) else {}
        kind = obj.get("kind")
        if kind == "task":
            from . import tasks as tasks_mod

            record = tasks_mod.load_task(root, str(obj.get("id")))
            if not isinstance(record, dict):
                return None
            status = record.get("status")
            if status == "not_started":
                # 已创建但尚未开工：没有业务改动，释放写权后可安全留待后续 bind。
                return True
            return status == "in_progress" and bool(record.get("paused") or record.get("suspended"))
        if kind == "run":
            from . import runs as runs_mod

            run = runs_mod.load_run(root, str(obj.get("id")))
            if not isinstance(run, dict):
                return None
            return bool(run.get("paused")) and run.get("terminal") is None
        return None
    except Exception:  # noqa: BLE001
        return None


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


def check_platforms(platforms, session: dict):
    """运行期身份判定：只看**宿主是否在本项目已安装的平台里**。

    机制稿 §1.4 修订后：能力由平台表静态声明，不再要求人现场提供证据，也不要求
    "与安装时那一个宿主逐字相等"——项目不属于任何单个 agent。
    真实异常（实例丢失、绑定不符、代次过期、检查锚点失效）由各自路径即时报错，fail-closed。
    """
    provider = session.get("provider")
    host = (session.get("identity") or {}).get("host_id")
    installed = [item for item in (platforms or []) if isinstance(item, str)]
    facts = {"host_id": host, "provider": provider, "installed_platforms": installed}
    if provider == "wf":
        # 自动身份模式（R3）：身份由锚点派生、`issued_id` 落附件，本地已自校验；
        # 显式传 wf 信封（无 source=auto 标记）仍按原语义拒绝——那条路没有本地证据。
        if session.get("source") == "auto":
            return None, {**facts, "identity_source": "auto"}
        facts["reason"] = "显式 wf 信封未被本地证据支持；自动模式请留空信封由锚点派生"
        return "WF_IDENTITY_UNRESOLVED", facts
    if not installed:
        facts["reason"] = "installation declares no platforms"
        facts["next"] = "install（已装齐全部平台）"
        return "WF_IDENTITY_UNRESOLVED", facts
    if host not in installed:
        facts["reason"] = "host not installed for this project"
        facts["next"] = "install（已装齐全部平台）"
        return "WF_IDENTITY_UNRESOLVED", facts
    return None, facts


# --------------------------------------------------------------------------
# 锚点与唯一裁决（R1，见 identity-redesign.md v3.31 §2.2/§2.2a/§2.2b/§2.3d）
#
# 支持范围以 R0 结论为准（r0-results.md §九）：Linux；P1 覆盖终端/单聊天与
# 多聊天宿主（须为每聊天派生独立 shell/pty），tmux 仅 L1（P3），
# 容器逐命令与 leader 先死无锚（fail loud）。
# --------------------------------------------------------------------------

BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"

# 通用工具分类：不是 agent 名单。口径见 §2.2c——basename(readlink(exe)) 全等匹配。
SHELLS_OR_UTILS = frozenset({
    "bash", "sh", "zsh", "dash", "fish", "env", "timeout", "xargs", "setsid",
    "nohup", "sudo", "runuser", "script", "stdbuf", "nice", "ionice", "unshare",
    "tmux", "screen",
})

PATHS = ("P1", "P2", "P3")

# 三值证据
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


def _is_kernel_thread(probe: Probe, pid: int) -> bool:
    try:
        info = probe.stat_of(pid)
    except OSError:
        return False
    return bool(info) and info["ppid"] == 2


def l2_anchor(probe: Probe | None = None):
    """进程锚：最近的长命非工具祖先（§2.2）。

    规则（逐条对应文档）：
    - 跳过自身与**同一解释器可执行文件**的祖先（不按名字前缀跳过，避免跳过 python 系 agent）；
    - 跳过 SHELLS_OR_UTILS；
    - 排除 pid 1 / 内核线程 / **init 的直接子进程**（服务进程）；
    - start 必须早于调用者。
    """
    probe = probe or Probe()
    try:
        me = probe.stat_of(os.getpid())
    except OSError:
        return None
    if me is None:
        return None
    interpreters = set()
    try:
        interpreters.add(os.path.realpath(sys.executable))
    except OSError:
        pass
    pid = me["ppid"]
    seen = 0
    while pid > 1 and seen < 32:
        seen += 1
        try:
            info = probe.stat_of(pid)
        except OSError:
            return None
        if info is None:
            return None
        if _is_kernel_thread(probe, pid):
            return None
        if info["ppid"] == 1:
            return None
        try:
            real = os.path.realpath(f"/proc/{pid}/exe")
        except OSError:
            real = ""
        if real and real in interpreters:
            pid = info["ppid"]
            continue
        name = probe.name_of(pid) or info["comm"]
        if name in SHELLS_OR_UTILS:
            pid = info["ppid"]
            continue
        if int(info["start"]) >= int(me["start"]):
            pid = info["ppid"]
            continue
        return {
            "kind": "pid",
            "boot": probe.boot,
            "exe": name,
            "pid": pid,
            "start": info["start"],
        }
    return None


def candidates(probe: Probe | None = None):
    """返回 [L1?, L2?]（不判定命中，见 §2.2b）。"""
    probe = probe or Probe()
    found = []
    for anchor in (l1_anchor(probe), l2_anchor(probe)):
        if anchor:
            found.append(anchor)
    return found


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
