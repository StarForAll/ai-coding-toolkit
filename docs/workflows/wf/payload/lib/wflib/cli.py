"""cli.py — 子命令面、请求信封、代次核验与输出（实现稿 §2、机制稿 §11.1）。

语义层入口：只负责解析请求、核验身份/绑定/写权、分派固定处理器与渲染结果。
"""

from __future__ import annotations

import json
import os
import re
import sys
import traceback
import uuid

from . import actions, assets, attestation as attestation_mod, codes, config, decisions as decisions_mod, lock, protocol as protocol_mod, records, session as session_mod, writer as writer_mod
from . import judgments as judgments_mod
from .paths import join

# 身份出口的唯一文案（机制稿 §1.4）：显式 `provider=wf` 信封**会被拒**（无本地证据），
# 唯一可用的显式通道是 `provider=host` 且宿主能给出稳定 `session_id`。
# 此前四处出口写「用显式信封」而未点明 provider，读者会以为 wf 信封可行（实现稿 §2.3.11 文案债）。
EXPLICIT_ENVELOPE_EXIT = (
    "改用 provider=host 的显式信封（--envelope/stdin，需宿主提供 session_id；"
    "provider=wf 的显式信封会被拒）"
)

# `judgments` 的 kind 取值域由 `judgments.KINDS` 生成：帮助是唯一自述面，但取值域
# 不许在第二处手写（`test_help_domains` 锁派生关系；`test_help_contract` 锁读取面）。
_JUDGMENT_KIND_DOMAIN = "|".join(judgments_mod.KINDS)

# 已启用、无绑定对象时的会话级下一步（唯一实现）：启用入口与只读状态页共用。
SESSION_UNBOUND_NEXT = "人显式选择对象：task-new、bind --task，或 run create"
# Finish 中交付内容/规范变化使旧 Check 失效时的下一步：位置表的 finish 文案是"归档"，
# 但 C1 已 false，直接按它去试归档只会被 WF_CHECK_STALE 拒（不要试归档探路）。
STALE_CHECK_NEXT = "检查已失效：先重跑 `wf task-check` 修复并重检，再考虑归档（不要试归档探路）"


def finish_check_stale_next(task, scope):
    """finish 且旧 Check 失效时的下一步；暂停/挂起交给位置表（恢复优先）。"""
    if not isinstance(task, dict) or task.get("phase") != "finish":
        return None
    # 终态对象没有可执行的重检：归档后旧 Check 因规则/路径变化失效是历史事实，
    # 不能再把 AI 送进"重跑 task-check"（归档目录已移动，入口必拒）。
    if task.get("status") == "archived":
        return None
    if task.get("paused") or task.get("suspended"):
        return None
    conditions = (scope or {}).get("conditions") or {}
    if conditions.get("C1_check_valid") is False:
        return STALE_CHECK_NEXT
    return None


def resolve_generation(ctx, key):
    """写权代次的来源解析（唯一实现）：显式请求 → 本会话运行态 → `(None, None)`。

    代次属于**会话运行态**：取得写权时由 `writer.save` 记进该会话侧车（机制稿 §1.4）。
    这里的侧车值是"本会话取得写权时拿到的代次"，不是 writer 的当前值——侧车陈旧仍会被拦。
    """
    generation = ctx.inputs().get("generation")
    if generation is not None:
        return generation, "request"
    runtime = session_mod.load_runtime(ctx.root, key) or {}
    return runtime.get("writer_generation"), "session-runtime"


class CliError(Exception):
    def __init__(self, code, facts=None, next_=None, position=None):
        super().__init__(code)
        self.code = code
        self.facts = facts or {}
        self.next = next_
        self.position = position

    def result(self, object_ref=None):
        return codes.result(
            self.code,
            object=object_ref,
            position_=self.position,
            next_=self.next,
            facts=self.facts,
        )


def writer_handover_projection(record):
    """`WF_WRITER_BUSY` 与 `status` 共用的交接投影（唯一实现，2026-11-28 终审 F1/F3.1）。

    只投影审计与发现所需字段：谁发起、接收会话 key、对象、失效代次。决定内容留在
    `writer.handover.decision`（审计面），不扩大投影面。
    """
    handover = (record or {}).get("handover") or {}
    if not handover:
        return None
    return {
        "from": handover.get("from"),
        "receiver_session_key": handover.get("receiver_session_key"),
        "object": handover.get("object_or_preparation"),
        "invalidated_generation": handover.get("invalidated_generation"),
    }


def handover_next_text(record, key):
    """交接中间态的下一步文案（唯一实现）：`enable` 与 `status` 共用。

    返回 `(handover, for_me, text)`；非 recovering 时 `text=None`。接收方必须被点名
    `writer-handover accept`，不能落到位置表的通用 next（bind/task-new）。
    """
    handover = writer_handover_projection(record)
    state = (record or {}).get("state")
    for_me = bool(handover and state == "recovering" and key
                  and handover.get("receiver_session_key") == key)
    if not handover or state != "recovering":
        return handover, for_me, None
    if for_me:
        text = ("写权交接已就绪：运行 `writer-handover accept` 接收对象"
                f"（对象 {handover_object_label(handover)}，发起方 {handover.get('from')}）；"
                "接收前不要 task-new/bind")
    elif key and key == handover.get("from"):
        text = ("发起方：等待接收方 accept；接收前可用正确 key 重发 begin 更正，"
                "或 `writer-handover cancel` 取消")
    else:
        text = ("写权处于交接中间态：本会话不是接收者；若你应是接收方，"
                "核对 key 后由发起方用正确 key 重发 begin（发起方已消失、无法重发时，"
                "由人确认交接中断后走 `wf repair` 复位再重新绑定/取写权）；"
                "接收前不要 `wf repair`")
    return handover, for_me, text


def handover_object_label(handover):
    """面向人的对象标签（`next_` 里不要塞整份 dict）。"""
    obj = (handover or {}).get("object") or {}
    if isinstance(obj, dict) and obj.get("id"):
        kind = obj.get("kind")
        return f"{kind}:{obj.get('id')}" if kind else str(obj.get("id"))
    return str(obj)


def writer_snapshot(root):
    """容错读 writer 记录：缺失返回空、损坏返回 `(空, True)`，供只读/enable 事实面使用。

    只读面不能因运行态文件缺失/损坏在写盘后才拒绝；损坏要如实报告（由 repair 处置），
    但 enable 的启用核对不应因此写后失败。
    """
    try:
        record = writer_mod.load(root, {}) or {}
    except Exception:  # noqa: BLE001 — 运行态损坏按事实上报，不阻断只读/启用核对
        return {}, True
    if not isinstance(record, dict):
        return {}, True
    return record, False


def handover_begin_scope_problem(binding, object_ref):
    """交接第一段的资格（唯一实现）：未绑定会话只能交接 preparation 范围。

    准备通道按设计只给未绑定会话（§5.7），因此准备范围的交接不能要求 instance_id；
    反过来，未绑定会话也不得借交接把任务/实例对象交出去（§4.4 不凭准备范围建立绑定）。
    """
    if binding:
        return None
    if (object_ref or {}).get("kind") != "preparation":
        return {"reason": "未绑定会话只能交接准备范围（preparation）",
                "object": object_ref,
                "exits": ["任务/实例交接由持有该对象绑定的会话发起",
                          "准备范围交接只核准备授权，不建立任务/实例绑定"]}
    return None


def handover_accept_creates_binding(object_ref):
    """交接第二段是否建立会话绑定：只有 task/run 对象；preparation 不建立（§1.3/§4.4）。"""
    return (object_ref or {}).get("kind") in ("task", "run")


def writer_busy_error(record, extra=None, caller=None):
    """构造写权占用的统一 `WF_WRITER_BUSY`（主要入口共用；run 族在 require_held 之后的自有兜底保留）。

    交接中间态（recovering）的 `holder` 已清空：这里点名唯一可执行入口
    `writer-handover accept`，并给出发起方不可写的事实；其他状态按维护/会话持有分档。
    facts 带 `checkpoint`，供设计稿 §4.4 的"报告检查点"消费（`status` 同源投影）。
    """
    state = (record or {}).get("state")
    holder = (record or {}).get("holder") or {}
    handover = writer_handover_projection(record)
    if state == "recovering":
        exits = ["接收方运行 `wf writer-handover accept`（只有 handover.receiver_session_key 声明的会话可接收）",
                 "发起方已让出写权、不能继续写；交接中断由人确认后走 `wf repair` 恢复"]
        next_ = ("recovering：接收方运行 `writer-handover accept`；发起方/第三方等其接收或按 `wf repair`"
                 "（按 facts.handover 的 from/receiver_session_key 判断你属于哪一方）")
    elif holder.get("kind") == "maintenance":
        exits = ["维护操作持有写权：等其完成/释放，或按 `wf repair` 处置残留",
                 "恢复后重入本条命令"]
        next_ = exits[0]
    elif holder:
        exits = ["等持有者释放写权",
                 "持有者已消失（关终端/崩溃）时：直接重跑 `wf writer acquire`——锁内机械存活探测判死"
                 "（holder.process 进程不在/PID 复用）会自动复位并授予，无需人工 repair",
                 "探测判活或不可判才由人确认旧写者停止后走 `wf repair` 恢复（不要删记录或改 writer）"]
        next_ = exits[0]
    else:
        exits = ["写权记录不完整：按 `wf repair` 核对写者后再重入本条命令"]
        next_ = exits[0]
    facts = {"writer_state": state, "holder": holder or None,
             "checkpoint": (record or {}).get("checkpoint"), "exits": exits}
    if handover:
        facts["handover"] = handover
        # 调用者角色：同一 busy 由发起方/接收方/第三方都会命中，事实里给出"你是哪一方"，
        # 让判读不必从两个 key 反推（终审 F2.2）。
        facts["you_are"] = ("receiver" if caller == handover.get("receiver_session_key")
                            else "initiator" if caller == handover.get("from") else "other")
    if extra:
        facts.update(extra)
    return CliError("WF_WRITER_BUSY", facts, next_=next_)


class Args:
    """极简参数解析：`--key value`、`--key=value` 与位置参数。"""

    def __init__(self, argv):
        self.argv = list(argv)
        self.used = set()

    def value(self, name, default=None):
        for index, token in enumerate(self.argv):
            if token == name:
                if index + 1 >= len(self.argv):
                    raise CliError("WF_PATH_INVALID", {"reason": f"{name} requires a value"})
                self.used.update({index, index + 1})
                return self.argv[index + 1]
            if token.startswith(name + "="):
                self.used.add(index)
                return token.split("=", 1)[1]
        return default

    def flag(self, name):
        if name in self.argv:
            self.used.add(self.argv.index(name))
            return True
        return False

    def positional(self):
        return [token for index, token in enumerate(self.argv) if index not in self.used and not token.startswith("--")]

    def rest(self):
        return [token for index, token in enumerate(self.argv) if index not in self.used]


ENVELOPE_CACHE_DIR = ".wf/.runtime/envelopes"


def envelope_cache_dir(root):
    return os.path.join(str(root), *ENVELOPE_CACHE_DIR.split("/"))


def envelope_cache_path(root, session_id):
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", str(session_id or "unknown"))[:64]
    return os.path.join(envelope_cache_dir(root), f"{safe}.json")


def envelope_cache_candidates(root):
    directory = envelope_cache_dir(root)
    if not os.path.isdir(directory):
        return []
    return sorted(os.path.join(directory, name) for name in os.listdir(directory) if name.endswith(".json"))


def remember_envelope(root, envelope, payload):
    """把本次生效的信封与回显事实写回缓存（会话内免重复拼装，2026-11-07）。

    只缓存"身份 + activation + instance_id + generation"，不缓存业务输入；
    目录 `.wf/.runtime/` 已在安装器的 gitignore 托管段里，不会被提交。
    """
    if not isinstance(envelope, dict):
        return
    facts = (payload or {}).get("facts") or {}
    session = dict(envelope.get("session") or {})
    if isinstance(facts.get("activation"), dict):
        session["activation"] = facts["activation"]
    if isinstance(facts.get("generation"), int):
        inputs = dict(envelope.get("inputs") or {})
        inputs["generation"] = facts["generation"]
        envelope = dict(envelope, inputs=inputs)
    if isinstance(facts.get("instance_id"), str) and facts["instance_id"]:
        session["instance_id"] = facts["instance_id"]
    merged = dict(envelope, session=session)
    # 缓存按会话分文件：host 用 session_id，wf 用 issued_id；两者都没有时宁可不缓存，
    # 也不共用 `unknown.json`（两个会话会互相读到对方的身份/activation）。
    identity = session.get("identity") or {}
    session_id = identity.get("session_id") or identity.get("issued_id")
    if not session_id:
        return
    try:
        path = envelope_cache_path(root, session_id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(merged, handle, ensure_ascii=False, indent=2)
            handle.write(chr(10))
    except OSError:
        # 缓存不可写不影响业务结果：下一次显式给信封即可
        return


class Context:
    def __init__(self, root, argv):
        self.root = str(root)
        self.args = Args(argv)
        self.json_output = "--json" in argv
        self._envelope = None
        self._session = None
        self._key = None
        self._manifest = None

    # -- 自动身份模式（R3）------------------------------------------------
    def identity_path(self) -> str:
        """身份兜底证据策略（`identity_path`，机制稿 §8.1；缺省 P1）。

        只在宿主未提供会话标识时才起作用：P1 覆盖终端/单聊天与为每聊天派生独立 shell 的
        多聊天，P2 处置 l1-drift，P3 用于 tmux（只认 L1）。非法值按 WF_RECORD_INVALID，
        不静默取 P1（机制稿 §8.1「未知/非法项仅阻断依赖该项的判断」）。
        """
        from . import config as config_mod

        config, problems = config_mod.load_project_config(self.root, allow_missing=True)
        value, problem = config_mod.value_of(config, problems, "identity_path")
        if problem:
            raise CliError("WF_RECORD_INVALID", {"key": "identity_path", "reason": problem})
        return value or "P1"

    def _auto_resolve(self):
        """四态解析（W3-2，三轮 P0-1）——返回**单一结构**，三处消费不重判。

        `{state, key, attachment, evidence, host_identity_present}`：
        - `host_resume`（①）：映射命中且 host 会话有附件 → 续用；
        - `inflight_reuse`（②）：映射命中、host 无附件、锚点路由有在途会话
          （有附件 + 绑定文件存在可读 + 实例标识匹配 + 对象未终态）→ 续用该会话，
          不改写不接管——在途会话的身份不因 hook 上线/换聊天被夺走；
        - `host_establish`（③）：映射命中、host 无附件、路由无在途会话 → 由
          `cmd_enable` 以 host 身份建立并接管路由（本结构只报状态）；
        - `anchor_resume`（④）：无映射时按锚点路由解析（既有语义不变）；
        - `no_session`：无锚点/无路由可命中；
        - `unresolved`：绑定不可读/实例标识与附件不符——**只在写/推进入口阻断**
          （抛错由消费方决定），只读面降级为 facts 可见事实继续运行。
        """
        from . import identity_store as store

        resolution = self._auto_resolve_inner()
        self._resolution = resolution
        return resolution

    def _auto_resolve_inner(self):
        from . import identity_store as store

        candidates = session_mod.candidates()
        if not candidates:
            return {"state": "no_session", "key": None, "attachment": None,
                    "evidence": {"reason": "no execution boundary"},
                    "host_identity_present": False}
        keys = [session_mod.anchor_key(item) for item in candidates]
        routes = store.load_routes(self.root)
        path = self.identity_path()
        current_root = candidates[-1] if candidates[-1]["kind"] == "pid" else candidates[0]

        # 宿主映射前置查询（W3-2）：命中即宿主提供了会话标识。
        mapping = store.load_host_map(self.root, keys)
        host_present = mapping["status"] == "hit"
        if host_present:
            payload = mapping["payload"]
            host_id = str(payload.get("host_id"))
            installed = self.platforms()
            if host_id not in [item for item in installed if isinstance(item, str)]:
                # host_id 按安装记录 platforms 清单校验（设计 §3.2.1③）——不在清单即
                # 无法核实宿主身份来源，回落锚点路由（④）并在 facts 如实报告，
                # 不因映射不可核而丢掉锚点上仍可续用的会话。
                resolution = self._anchor_resolve(candidates, keys, routes, path, current_root,
                                                  host_present=False, import_error=False)
                resolution["evidence"] = dict(resolution.get("evidence") or {},
                                              host_mapping_rejected="host_id not in installed platforms",
                                              host_id=host_id)
                return resolution
            host_key = session_mod.session_key(
                {"provider": "host",
                 "identity": {"host_id": host_id, "session_id": str(payload.get("session_id"))}})
            host_attachment = store.load_attachment(self.root, host_key)
            if host_attachment is not None:
                # ① 映射命中 + host 身份有附件：按既有解析续用该 host 会话。
                return {"state": "host_resume", "key": host_key, "attachment": host_attachment,
                        "evidence": {"host_mapping": "hit", "session_id": payload.get("session_id"),
                                     "host_id": host_id},
                        "host_identity_present": True}
            # ②/③ 分流：查锚点路由上的在途会话（绑定文件存在且可读、实例标识匹配、
            # 绑定对象未终态——paused/suspended 都算在途）。
            inflight = self._inflight_session(routes, keys)
            if inflight["state"] == "inflight_reuse":
                return {"state": "inflight_reuse", "key": inflight["key"],
                        "attachment": inflight["attachment"],
                        "evidence": dict(inflight["evidence"],
                                         host_mapping="hit",
                                         host_session_id=payload.get("session_id"),
                                         note="宿主会话标识已变化；当前边界按既有在途会话续用",
                                         exits=["继续当前对象",
                                                "完成/放弃对象后，或暂停并释放写权后，用 `wf enable --new-session` 换新会话"]),
                        "host_identity_present": True}
            if inflight["state"] == "unresolved":
                return {"state": "unresolved", "key": None, "attachment": None,
                        "evidence": dict(inflight["evidence"],
                                         host_mapping="hit",
                                         host_session_id=payload.get("session_id")),
                        "host_identity_present": True}
            # ③ 映射命中、host 无附件、路由无在途会话（全部终态/无附件）：
            # 建立 host 身份会话并接管路由——由 enable 承载；非 enable 命令按"无会话"处理。
            return {"state": "host_establish", "key": None, "attachment": None,
                    "evidence": {"host_mapping": "hit", "host_id": host_id,
                                 "session_id": payload.get("session_id"),
                                 "host_session_key": host_key,
                                 "reason": "no inflight session on this boundary"},
                    "host_identity_present": True}

        # ④ 无映射：锚点路由解析（既有语义原样保留）。
        return self._anchor_resolve(candidates, keys, routes, path, current_root,
                                    host_present=host_present,
                                    import_error=mapping["status"] == "import-error")

    def _anchor_resolve(self, candidates, keys, routes, path, current_root,
                        *, host_present=False, import_error=False):
        """④：锚点路由命中判定（原 `_auto_resolve` 主体，语义不变）。"""
        from . import identity_store as store

        l1_owners = store.owners_of(routes, keys[0]) if candidates[0]["kind"] == "sid" else []
        l2_owners = []
        for key, item in zip(keys, candidates):
            if item["kind"] == "pid":          # 锚点 kind 是 pid；路由 via 才叫 proc
                l2_owners = store.owners_of(routes, key)

        base = {"host_identity_present": host_present,
                "evidence": {"host_mapping_import_error": True} if import_error else {}}
        if len(l1_owners) == 1:                       # #1 / #2：L1 单主命中即以此为准
            return dict(base, state="anchor_resume", key=l1_owners[0],
                        attachment=store.load_attachment(self.root, l1_owners[0]))
        if l2_owners:
            states = []
            for owner in l2_owners:
                attachment = store.load_attachment(self.root, owner)
                if attachment is None:
                    continue
                states.append(attachment)
            if not states:
                raise CliError("WF_HISTORY_UNRESOLVED",
                               {"reason": "route exists but attachment missing",
                                "owners": l2_owners},
                               next_="按 §3.5 的附件恢复流程重跑 /wf-start")
            verdict = session_mod.adjudicate(states, current_root, path)
            if verdict["verdict"] == session_mod.USE:
                owner = verdict["session_key"]
                return dict(base, state="anchor_resume", key=owner,
                            attachment=store.load_attachment(self.root, owner))
            raise CliError("WF_IDENTITY_UNRESOLVED",
                           {"reason": verdict["reason"], "facts": verdict.get("facts"),
                            "owners": l2_owners,
                            "exits": ["由人调用 /wf-start 显式登记当前调用者（启用入口是唯一登记通道；"
                                      "机制不核调用者身份）",
                                      "结束另一个调用者后重试",
                                      EXPLICIT_ENVELOPE_EXIT]},
                           next_="按 facts.reason 的出口处置后重试")
        return dict(base, state="no_session", key=None, attachment=None,
                    evidence=dict(base["evidence"], reason="no route matched"))

    def _inflight_session(self, routes, keys):
        """② 的边界输入判定：锚点路由上有无**在途会话**（W3-2）。

        在途 = 路由命中的会话有附件、绑定文件存在且可读、实例标识匹配
        （`instance_expected ∈ {None, "", binding.instance_id}`——None/空以
        binding.instance_id 回填附件，`sync_attachment_instance` 唯一写回实现）、
        且绑定对象未终态（task 非 archived / run terminal 为 null；paused/suspended
        都算在途）。绑定文件缺失 ⇒ 启用未绑定 ⇒ **不算在途**（没有要保护的对象）；
        绑定不可读 / 实例已有不同值 ⇒ `unresolved`（需人裁，只读面降级可见）。
        """
        from . import identity_store as store
        from . import session as session_mod_
        from . import tasks as tasks_mod

        seen_owners = []
        for key in keys:
            for owner in store.owners_of(routes, key):
                if owner not in seen_owners:
                    seen_owners.append(owner)
        for owner in seen_owners:
            attachment = store.load_attachment(self.root, owner)
            if attachment is None:
                continue
            binding = session_mod_.load_binding(self.root, owner)
            if binding is None:
                continue          # 启用未绑定：没有要保护的对象，不算在途
            if not isinstance(binding, dict) or not isinstance(binding.get("object"), dict):
                return {"state": "unresolved",
                        "evidence": {"reason": "binding_unreadable", "session_key": owner}}
            expected = attachment.get("instance_expected")
            bound_instance = binding.get("instance_id")
            if expected not in (None, "", bound_instance):
                return {"state": "unresolved",
                        "evidence": {"reason": "instance_mismatch",
                                     "session_key": owner,
                                     "instance_expected": expected,
                                     "binding_instance_id": bound_instance}}
            if expected in (None, "") and bound_instance:
                # 历史会话 instance_expected 为空：以 binding.instance_id 回填附件
                # （既有唯一写回实现）——否则 auto_session 把 None 作 instance_id，
                # 写入口因 carried 缺失拒绝。
                store.sync_attachment_instance(self.root, owner, bound_instance)
                attachment["instance_expected"] = bound_instance
            obj = binding.get("object") or {}
            obj_kind, obj_id = obj.get("kind"), str(obj.get("id"))
            if obj_kind == "task":
                record = tasks_mod.load_task(self.root, obj_id)
                if record is not None and isinstance(record, dict) and record.get("status"):
                    if record.get("status") == "archived":
                        continue      # 已终态：不算在途
                    evidence = {"task_status": record.get("status"), "binding_id": obj_id,
                                "session_key": owner}
                else:
                    # 记录缺失/不可解析：对象已不在，没有要保护的东西——不算在途
                    continue
            elif obj_kind == "run":
                from . import runs as runs_mod

                run = runs_mod.load_run(self.root, obj_id)
                if run is not None and isinstance(run, dict):
                    if run.get("terminal") is not None:
                        continue      # 已终态：不算在途
                    evidence = {"run_terminal": run.get("terminal"), "binding_id": obj_id,
                                "session_key": owner}
                else:
                    continue
            else:
                continue              # 未知对象类别：不猜，不算在途
            return {"state": "inflight_reuse", "key": owner, "attachment": attachment,
                    "evidence": evidence}
        return {"state": "none", "evidence": {"reason": "no inflight session"}}

    def auto_session(self, establish=False):
        """自动身份模式：返回合成 session（`source="auto"`）或 None。

        只消费 `_auto_resolve` 的单一结构，不重判四态（W3-2 单实现纪律）。
        `host_establish`/`no_session`：非 establish 返回 None（由调用方报"需 /wf-start"）；
        establish 时也返回 None——建立由 `cmd_enable`/`_establish_auto_session` 承载。
        `unresolved`：返回 None 并把证据挂到 `self._resolution` 供 facts 投影
        （只读面不在此抛错——写入口的阻断由 `session(required=True)` 的既有路径给出）。
        """
        resolution = self._auto_resolve()
        state = resolution["state"]
        if state in ("host_resume", "inflight_reuse", "anchor_resume"):
            key, attachment = resolution["key"], resolution["attachment"]
            session = {"provider": (attachment or {}).get("provider") or "wf",
                       "identity": (attachment or {}).get("identity") or {},
                       "instance_id": (attachment or {}).get("instance_expected"),
                       "activation": (attachment or {}).get("activation"),
                       "source": "auto"}
            if attachment and attachment.get("activation_stale") and getattr(self, "command", "") != "enable":
                # 启用入口是刷新激活状态的通道（它会把 stale 清掉并重新启用）；
                # 其他命令仍按 WF_NOT_ENABLED 阻断，不因"人重新调用 /wf-start"而绕开写权。
                raise CliError("WF_NOT_ENABLED",
                               {"reason": "activation_stale", "session_key": key,
                                "roots": attachment.get("roots")},
                               next_="人重新调用 /wf-start（旧调用者已停或无法核实）")
            self._auto_attachment = attachment
            self._auto_key = key
            self._auto_root = next((item for item in session_mod.candidates()
                                    if item["kind"] == "pid"), None) or \
                               (session_mod.candidates() or [None])[-1]
            return session
        return None

    # -- 信封 ------------------------------------------------------------
    def envelope(self, required=True):
        data = self._read_explicit(required=required)
        if data is not None:
            return data
        if not required:
            return None
        # 没有任何显式信道时交给自动模式：由 session() 从锚点解析
        auto = self.auto_session()
        if auto is not None:
            self._session = auto
            return {"session": None, "inputs": {}}
        raise CliError(
            "WF_IDENTITY_UNRESOLVED",
            {"reason": "request envelope missing",
             "fields": ["session.provider", "session.identity"],
             "exits": ["在保留的终端里重跑 /wf-start（自动身份模式）",
                       "或从标准输入 / --envelope 提供会话请求信封"]},
            next_="人调 /wf-start 建立执行会话后重试",
        )

    def _read_explicit(self, required=True):
        """读取显式信封（stdin/--envelope/--envelope-last）；没有信道时返回 None。"""
        if self._envelope is not None:
            return self._envelope
        path = self.args.value("--envelope")
        if not path and self.args.flag("--envelope-last"):
            # 缓存按会话分文件（2026-11-07）：同一项目里主会话与多个 reviewer 会话并存，
            # 单一"最后写入者"的缓存会让 A 用上 B 的身份（实测可复现）。
            session_id = self.args.value("--session")
            candidates = envelope_cache_candidates(self.root)
            if session_id:
                path = envelope_cache_path(self.root, session_id)
                if not os.path.isfile(path):
                    raise CliError("WF_IDENTITY_UNRESOLVED",
                                   {"reason": "no cached envelope for this session", "session": session_id,
                                    "known": [os.path.basename(item) for item in candidates]},
                                   next_="先成功调用一次该会话的命令，或用 --envelope/stdin 提供")
            elif len(candidates) == 1:
                path = candidates[0]
            elif not candidates:
                raise CliError("WF_IDENTITY_UNRESOLVED",
                               {"reason": "no cached envelope yet", "expected": envelope_cache_dir(self.root)},
                               next_="先成功调用一次带完整信封的命令（会缓存），或用 --envelope/stdin 提供")
            else:
                raise CliError("WF_IDENTITY_UNRESOLVED",
                               {"reason": "multiple cached sessions; pass --session <id>",
                                "known": [os.path.basename(item) for item in candidates]},
                               next_="用 --session <会话 id> 指定要复用哪个会话的信封")
        text = ""
        if path:
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    text = handle.read()
            except OSError as exc:
                raise CliError("WF_IDENTITY_UNRESOLVED", {"reason": f"envelope unreadable: {exc}", "path": path})
        else:
            try:
                if sys.stdin is None or sys.stdin.isatty():
                    # 人手直接跑命令时不要静默挂起：没有显式信道 ⇒ 交给自动模式判定
                    return None
                text = sys.stdin.read()
            except OSError:
                text = ""
        if not text.strip():
            return None
        try:
            data = records.loads(text)
        except records.RecordInvalid as exc:
            raise CliError("WF_IDENTITY_UNRESOLVED", {"reason": f"envelope invalid: {exc}"})
        if not isinstance(data, dict):
            raise CliError("WF_IDENTITY_UNRESOLVED", {"reason": "envelope is not a JSON object"})
        self._envelope = data
        return data

    def explicit_session(self):
        """显式模式：信封里**有 session 对象**（无则返回 None，交给自动模式）。"""
        envelope = self._read_explicit(required=False)
        if not isinstance(envelope, dict):
            return None
        payload = envelope.get("session")
        if not isinstance(payload, dict):
            return None
        try:
            return session_mod.validate_session(payload)
        except session_mod.IdentityError as exc:
            raise CliError(
                "WF_IDENTITY_UNRESOLVED",
                {"reason": str(exc), "fields": ["session.provider", "session.identity"]},
                next_="核实宿主身份字段，或改用 wf 签发路径",
            )

    def session(self, required=True):
        explicit = self.explicit_session()
        if explicit is not None:
            self._session = explicit
            return explicit
        if self._session is None:
            self._session = self.auto_session()
            if self._session is not None and self._needs_roots():
                self._enforce_roots()
        if self._session is None and required:
            raise CliError(
                "WF_IDENTITY_UNRESOLVED",
                {"reason": "no execution boundary resolved",
                 "exits": ["在保留的终端里重跑 /wf-start", EXPLICIT_ENVELOPE_EXIT]},
                next_="人调 /wf-start 建立执行会话后重试",
            )
        return self._session

    # 需要 activation 且参与 roots 的写业务命令（§4.2b 四分类）
    ROOTS_COMMANDS = frozenset({
        "task-new", "task-approve", "task-start", "task-check", "stop", "archive",
        "bind", "writer", "writer-handover", "dep", "spec-update", "definition",
        "run", "baseline-apply", "task-knowledge", "review-launch", "review-import",
        "review-decide",
        # 启用入口也是 roots 的**登记通道**（设计稿 §1.3）：C2 阻断的出口指向它，
        # 它必须在写盘前经过同一维护点，否则"由人调用 /wf-start 时启用入口登记"永远不会发生。
        "enable",
    })

    def _needs_roots(self) -> bool:
        return getattr(self, "command", "") in self.ROOTS_COMMANDS

    def _enforce_roots(self):
        """§3.4：snapshot → 判定 → 维护；阻断时**不 upsert**，并给出结构化出口。"""
        from . import identity_store as store

        attachment = getattr(self, "_auto_attachment", None)
        root = getattr(self, "_auto_root", None)
        if not isinstance(attachment, dict) or root is None:
            return
        verdict = store.maintain_roots(attachment, root, self.identity_path(),
                                       allow_concurrent=(getattr(self, "command", "") == "enable"))
        store.save_attachment(self.root, self._auto_key, attachment)
        self._auto_attachment = attachment
        self._roots_verdict = verdict
        if verdict["action"] == "block":
            reason = verdict["reason"]
            facts = dict(verdict.get("facts") or {})
            facts["reason"] = reason
            if reason == store.CONCURRENT_CALLER:
                facts["exits"] = ["由人调用 /wf-start 显式登记当前调用者（启用入口是唯一登记通道；"
                                  "机制不核调用者身份）",
                                  "结束另一个调用者后重试"]
                next_ = "按 C2 分级：未登记的调用者不得自动继承会话"
            else:
                facts["exits"] = ["人核实旧调用者已停止后，运行已安装的 `.wf/bin/repair.py`"
                                  "（预览 → `--apply` + 预览指纹）恢复写权记录",
                                  EXPLICIT_ENVELOPE_EXIT]
                next_ = "证据未知：先人核实再重试"
            raise CliError("WF_IDENTITY_UNRESOLVED", facts, next_=next_)
        if verdict["action"] == "stale":
            facts = dict(verdict.get("facts") or {})
            facts["reason"] = "activation_stale"
            if getattr(self, "command", "") == "enable":
                # 启用入口是刷新激活状态的通道：旧根全 dead 时重跑 enable 应重新启用，
                # 而不是让"人重新调用 /wf-start"这条出口永远撞回同一阻断。
                attachment["activation_stale"] = False
                store.save_attachment(self.root, self._auto_key, attachment)
                self._auto_attachment = attachment
            else:
                raise CliError("WF_NOT_ENABLED", facts, next_="人重新调用 /wf-start")

    def key(self, required=True):
        session = self.session(required=required)
        if session is None:
            return None
        if self._key is None:
            self._key = session_mod.session_key(
                {"provider": session["provider"], "identity": session["identity"]}
            )
        return self._key

    def inputs(self):
        envelope = self.envelope(required=False) or {}
        value = envelope.get("inputs")
        return value if isinstance(value, dict) else {}

    def activation(self):
        session = self.session(required=False)
        return (session or {}).get("activation")

    def require_activation(self):
        """会话类入口前置：activation 缺失/非法即 WF_NOT_ENABLED（机制稿 §1.4）。"""
        activation = self.activation()
        if not isinstance(activation, dict) or activation.get("enabled") is not True:
            raise CliError(
                "WF_NOT_ENABLED",
                {"reason": "activation missing or not enabled", "session_key": self.key(required=False)},
                next_="人显式调用 /wf-start 重新启用后重试；不从持久绑定补 enabled",
            )
        return activation

    def debug_threshold(self):
        """阈值不可用时抛错：非法值不得静默用缺省继续判断（设计稿 §3）。"""
        config_record, problems = config.load_project_config(self.root, allow_missing=True)
        value, problem = config.value_of(config_record, problems, "debug_repeat_threshold")
        if problem:
            raise CliError("WF_CAPABILITY_UNAVAILABLE",
                           {"reason": problem, "key": "debug_repeat_threshold"},
                           next_="修正 project-config.json 的该键后重试")
        return value

    # -- 安装事实 --------------------------------------------------------
    def manifest(self):
        if self._manifest is None:
            try:
                self._manifest = assets.load_installed_manifest(self.root)
            except assets.AssetError as exc:
                raise CliError("WF_ASSET_DECISION", {"reason": str(exc), "asset": ".wf/install/release-manifest.json"})
        return self._manifest

    def installation(self):
        record = assets.load_installation(self.root)
        if record is None:
            raise CliError("WF_CAPABILITY_UNAVAILABLE", {"missing": ".wf/install/installation.json"})
        return record

    def rule_version(self):
        manifest = self.manifest()
        installation = self.installation()
        entries = assets.installed_asset_entries(manifest, installation, self.root)
        return assets.effective_rule_version(manifest, entries)

    def platforms(self):
        """本项目已安装的平台（唯一身份事实，见机制稿 §1.4 修订后）。"""
        installation = self.installation() or {}
        return [item for item in (installation.get("platforms") or []) if isinstance(item, str)]

    # -- 写者 ------------------------------------------------------------
    def writer(self):
        record = writer_mod.load(self.root)
        if record is None:
            raise CliError(
                "WF_CAPABILITY_UNAVAILABLE",
                {"missing": ".wf/writer.json", "reason": "project not installed"},
            )
        writer_mod.require_supported(record, CliError)
        return record

    def require_held(self, *, task=None, run=None):
        """核会话写者身份与代次（不做业务判定）。"""
        key = self.key()
        record = self.writer()
        if record.get("state") != "held":
            # 2026-12-04 人裁：写权是诊断事实，**不是任何业务写入的前置**。空闲、被他人持有、
            # 交接中间态都直接放行——为本次调用合成一个会话视图（不改记录、不改代次），
            # 对象/范围/绑定仍由调用方核对；记录文件本身的原子写由 `.wf-lock` 保护。
            holder = record.get("holder") or {}
            synthetic = dict(holder) if holder else {}
            synthetic["kind"] = "session"
            synthetic["id"] = key
            synthetic.setdefault("generation", record.get("generation"))
            synthetic["scope"] = {"object": None, "preparation": None}
            synthetic["writer_state"] = record.get("state")
            return record, synthetic
        holder = record.get("holder") or {}
        # 代次三处一致：顶层、holder、请求；不一致即所有权事实矛盾，不按「未知字段保留」放行
        top_generation = record.get("generation")
        holder_generation = holder.get("generation")
        if top_generation != holder_generation:
            raise CliError("WF_RECORD_INVALID",
                           {"reason": "writer generation inconsistent",
                            "writer_generation": top_generation, "holder_generation": holder_generation},
                           next_="按受控修复核对写者记录后重试")
        if holder.get("kind") != "session":
            # 2026-12-05 盲审（r57 P1）：设计稿 §1.1/§4.4 明确“写权只作诊断、不阻断任何写入”，
            # 但这里对维护持有者仍抛 WF_WRITER_BUSY——维护中断时全项目卡住，且唯一出口
            # （wf repair）需要人 TTY，AI 无路可走。改为与“他人持有”同口径：合成视图放行，
            # 把“维护进行中”作为事实留在 facts 里，由使用者判断。
            synthetic = dict(holder)
            synthetic["synthetic"] = True
            synthetic["kind"] = "session"
            synthetic["id"] = key
            synthetic["maintenance_note"] = (
                "维护操作持有写权：本次写入照常，但维护完成前不要与维护动作交叉改动同一批记录")
            # 契约是二元组（record, holder）：只返回 holder 会让调用点解包崩溃
            # （2026-12-05 盲审 r59 P1：`too many values to unpack`，维护期间全部写命令直接 internal error）。
            return record, synthetic
        if holder.get("id") != key:
            # 2026-12-04 人裁：多会话并行，不再做单写者互斥——别的会话持有写权不阻止本会话
            # 写入。为本次调用合成一个本会话视图（不改写权记录、不改代次）；对象/作用域仍由
            # 调用方按其自身绑定与批准范围核对。
            synthetic = dict(holder)
            synthetic["id"] = key
            synthetic["scope"] = {"object": None, "preparation": None}
            synthetic["parallel"] = True
            return record, synthetic
        # 2026-12-04 盲审（r35 问题 1）：写权作用域**不再**用于判定能不能写这个对象——
        # 写权是记录级事实，同一会话换过对象后旧 scope 会残留在另一对象上；用它拦写入
        # 等于把诊断事实重新变回前置（设计稿 §4.4 / 机制稿 §4.4）。
        scope = holder.get("scope")
        target = task or run
        generation, source = resolve_generation(self, key)
        if generation is None:
            # 2026-12-04 盲审（r36 问题 2）：侧车（`.wf/.runtime/sessions/**`）是被声明为
            # “可丢弃重建”的缓存；它丢了不该变成硬阻断（那会把写权重新变成前置）。
            # 直接把当前 holder.generation 同步回侧车后继续。
            try:
                writer_mod.sync_session_generation(self.root, record)
            except Exception:      # noqa: BLE001 — 侧车写失败只降级可见，不阻断
                pass
            generation, source = holder.get("generation"), "resynced"
        # 2026-12-04 人裁：代次只作诊断投影，不再作为写入判定（自己持有时也放行）。
        if source == "request":
            # 升级前已持权的会话没有侧车：一次显式携带成功后幂等补齐（不改变判定）。
            writer_mod.sync_session_generation(self.root, record)
        return record, holder


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------


def emit(payload, json_output=False):
    if payload.pop("__rendered__", False):
        sys.stdout.flush()
        return codes.process_exit(payload["code"])
    if json_output:
        sys.stdout.write(records.canonical(payload) + "\n")
    else:
        sys.stdout.write(render(payload) + "\n")
    sys.stdout.flush()
    return codes.process_exit(payload["code"])


def render(payload) -> str:
    lines = [f"{payload['tier'].upper()}  {payload['code']}"]
    object_ref = payload.get("object")
    if object_ref:
        if isinstance(object_ref, dict):
            name = object_ref.get("name") or object_ref.get("id")
            identifier = object_ref.get("id")
            lines.append(f"对象: {name}（{identifier}）" if name and identifier != name else f"对象: {name}")
        else:
            lines.append(f"对象: {object_ref}")
    position = payload.get("position") or {}
    visible = [f"{key}={value}" for key, value in position.items() if value is not None]
    if visible:
        lines.append("位置: " + " ".join(visible))
    if payload.get("next"):
        lines.append(f"下一步: {payload['next']}")
    _facts = payload.get("facts")
    _fact_exits = _facts.get("exits") if isinstance(_facts, dict) else None
    _show_facts = _facts
    # 具体出口优先于码级通用文案，且不在“事实”行重复打印（文本模式）：
    # 码表 exit 是这一类错误的概括，raise 点给的 facts.exits 才是本次可执行的下一步
    # （2026-12-03 盲审 C3/C5）。
    if payload.get("exit") and payload.get("tier") != "pass" and isinstance(_fact_exits, (list, tuple)) and _fact_exits:
        _show_facts = {key: value for key, value in _facts.items() if key != "exits"}
    if _show_facts:
        lines.append("事实: " + records.canonical(_show_facts))
    if payload.get("exit") and payload.get("tier") != "pass":
        if isinstance(_fact_exits, (list, tuple)) and _fact_exits:
            lines.append("出口: " + "；".join(str(item) for item in _fact_exits))
        else:
            lines.append(f"出口: {payload['exit']}")
    if payload.get("prohibited_repairs"):
        lines.append(f"禁止的修复: {payload['prohibited_repairs']}")
    for warning in payload.get("warnings") or []:
        lines.append(f"提示: {warning}")
    return "\n".join(lines)


def ok(facts=None, position=None, next_=None, object_ref=None, warnings=None):
    return codes.result("WF_OK", object=object_ref, position_=position, next_=next_, facts=facts, warnings=warnings)


# --------------------------------------------------------------------------
# 公共辅助
# --------------------------------------------------------------------------


def _lock(root, hint=None):
    try:
        return lock.acquire(root, holder_hint=hint)
    except lock.LockBusy as exc:
        raise CliError("WF_WRITER_BUSY", {"reason": "lock busy", "path": exc.path}, next_="等待或走已确认出口")
    except lock.LockUnavailable as exc:
        raise CliError("WF_CAPABILITY_UNAVAILABLE",
                       dict({"reason": str(exc), "path": exc.path}, **(getattr(exc, "facts", {}) or {})),
                       next_="锁对象不可识别：人工核实后删除该文件并重新运行（普通入口不认领、不覆写）")


def _check_layout(root):
    missing = []
    if not os.path.isdir(join(root, ".wf")):
        missing.append(".wf/")
    if not os.path.isfile(join(root, ".wf/bin/wf.py")):
        missing.append(".wf/bin/wf.py")
    if not os.path.isdir(join(root, ".wf/lib/wflib")):
        missing.append(".wf/lib/wflib/")
    if missing:
        raise CliError(
            "WF_CAPABILITY_UNAVAILABLE",
            {"missing": missing, "root": root},
            next_="按恢复说明重取入口，或用显式 --project 指向真实项目",
        )


def _binding_for(ctx):
    key = ctx.key()
    record = session_mod.load_binding(ctx.root, key)
    return key, record


def _position_for(record, scope):
    if not record:
        return codes.position(scope=scope)
    return codes.position(
        scope=scope,
        phase=record.get("phase"),
        task_id=record.get("id") if scope == "task" else record.get("_task_id"),
        action_id=((record.get("action") or {}) or {}).get("id"),
        action_state=((record.get("action") or {}) or {}).get("state"),
    )


def _write_mark(ctx, operation, owner, generation, before_head, changed_fields, action):
    return {
        "operation": operation,
        "owner": owner,
        "generation": generation,
        "before_head": before_head,
        "changed_fields": changed_fields,
        "action_id": action.get("id"),
        "invocation": {"entry": operation.split(".")[0], "scope_digest": action.get("inputs_digest")},
    }


def _owner_ref(holder):
    return writer_mod.owner_ref(holder.get("kind"), holder.get("id"), holder.get("scope"))


def _atomic_writer_action(ctx, record, operation, owner_ref, inputs, steps, mutate, evidence_refs=None):
    """在 writer 主记录上登记并完成一个状态动作。"""
    action = actions.new_action(
        operation,
        owner_ref,
        int(record.get("revision", 0)),
        inputs,
        steps=steps,
        head_before=actions.head_of(ctx.root),
        targets=[{"kind": "writer", "id": "writer"}],
    )
    record = dict(record)
    record["action"] = action
    writer_mod.save(ctx.root, record)
    evidence = mutate(record)
    if evidence is False:
        raise CliError("WF_PERSISTENCE_FAILED", {"operation": operation})
    action = actions.complete(action, summary=operation)
    record = winner = dict(record)
    winner["action"] = action
    winner["write_mark"] = _write_mark(
        ctx,
        operation,
        owner_ref,
        (winner.get("holder") or {}).get("generation"),
        action.get("head_before"),
        sorted(list(inputs.keys())),
        action,
    )
    writer_mod.save(ctx.root, winner)


# --------------------------------------------------------------------------
# 只读命令
# --------------------------------------------------------------------------


def cmd_version(ctx, args):
    _check_layout(ctx.root)
    manifest = ctx.manifest()
    installation = ctx.installation()
    facts = {
        "version": manifest.get("version"),
        "release_ref": installation.get("release_ref"),
        "manifest_digest": installation.get("manifest_digest"),
        "rules_digest": (manifest.get("compatibility") or {}).get("rules_digest"),
        "python_min": (manifest.get("compatibility") or {}).get("python_min"),
    }
    return ok(facts=facts, next_="人显式调用 /wf-start（宿主 skill；不是 `wf` 子命令）")


def cmd_status(ctx, args):
    _check_layout(ctx.root)
    # 规划期的下一步取决于"批准是否覆盖当前 PRD"，不是纯位置事实：批准后仍报
    # `task-approve`（未批准）会把 AI 送进一次必然被拒的重复批准（回归：批准后 status 指回批准）。
    plan_approved = None
    record = ctx.writer()
    facts = {
        "writer_state": record.get("state"),
        "generation": record.get("generation"),
        "holder": record.get("holder"),
        # 设计稿 §4.4：已有写者时报告标识/对象/范围/检查点；交接中间态另报接收方与对象。
        # 这是 checkpoint 的读取消费点（不只在写侧落盘）——2026-11-28 终审 F1.4。
        "checkpoint": record.get("checkpoint"),
    }
    # 2026-12-04 盲审 F6：同一对象的**推进者**是可计算事实，必须在只读面可见
    # （写权诊断化后，绑定是唯一依据；此前只在 bind 内核对，status 看不到）。
    _binding_now = session_mod.load_binding(ctx.root, ctx.key(required=False) or "") or {}
    _bound_obj = _binding_now.get("object") or {}
    if _bound_obj.get("id"):
        _others = [owner for owner in session_mod.binding_owners(
            ctx.root, _bound_obj.get("kind"), str(_bound_obj.get("id")),
            exclude_key=ctx.key(required=False)) if owner != ctx.key(required=False)]
        facts["object_owners"] = _others
        if _others:
            facts["object_shared_note"] = ("该对象同时被同机另一终端绑定：两边都能推进，"
                                           "改状态前先核对方进度（需要换手时走 writer-handover）")
    # 交接发现面（与 enable 共用 `handover_next_text`）：recovering 时接收方在只读状态页
    # 就要看到"有交接给我"与 accept 出口，不能被位置表的通用 next（bind/task-new）指走
    # （wf-start 的接收四步第③步读的就是 status --short）。
    handover, handover_for_me, handover_next = handover_next_text(record, ctx.key(required=False))
    facts["handover_for_me"] = handover_for_me
    # 2026-12-04 盲审（r45 P6）：`wf-continue` 让 AI 在 status 里核 `vendor_dirty`，
    # 而 status 从来没这个键（只在 Check/归档出现）→ 补上只读投影。
    try:
        from . import fingerprint as _fp, scope as _scope_mod
        _record = ctx.writer() or {}
        _expected = {}
        for _op in ("install", "upgrade", "repair"):
            _expected.update(writer_mod.receipt_expected_digests(_record, _op) or {})
        _dirty = []
        for _path, _digest in _expected.items():
            # 2026-12-04 盲审（r51 P2）：框架资产不只在 `.wf/` 下——`.agents/skills/**`、
            # `.claude/skills/**`、`.codex/**` 同样是发行资产，改了就偏离发行版本，
            # 必须在 `vendor_dirty` 里可见（此前只认 `.wf/`，skill 漂移完全静默）。
            if _scope_mod.is_project_data(_path):
                continue
            try:
                if (_fp.item(ctx.root, _path) or {}).get("digest") != _digest:
                    _dirty.append(_path)
            except Exception:      # noqa: BLE001 — 读不到按“被改过”处理（fail-closed 只报事实）
                _dirty.append(_path)
        facts["vendor_dirty"] = sorted(_dirty)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        facts["vendor_dirty"] = None
    if handover:
        facts["handover"] = handover
        # 统一投影：未绑定/实例绑定的只读面也要看到交接与检查点（不能只在 task 绑定的
        # --short 分支里出现）。
        facts["writer"] = {"state": record.get("state"), "generation": record.get("generation"),
                           "holder": record.get("holder"), "checkpoint": record.get("checkpoint"),
                           "handover": handover}
    else:
        facts["writer"] = ({"state": record.get("state"), "generation": record.get("generation"),
                            "holder": record.get("holder"), "checkpoint": record.get("checkpoint"),
                            "handover": None}
                           if record.get("state") != "idle" else None)
    # W3-2 可见性：宿主映射状态投影（hit/absent/import-error）——映射缺失/导入失败
    # 不再不可见；只读 facts，不参与判定。
    try:
        from . import identity_store as _store_mod

        _keys = [session_mod.anchor_key(item) for item in session_mod.candidates()]
        mapping = _store_mod.load_host_map(ctx.root, _keys)
        facts["host_mapping"] = {"status": mapping["status"],
                                 "session_id": (mapping["payload"] or {}).get("session_id"),
                                 "host_id": (mapping["payload"] or {}).get("host_id"),
                                 "import_error": (mapping["payload"] or {}).get("error")
                                 if mapping["status"] == "import-error" else None}
    except Exception:   # noqa: BLE001 — 投影失败不阻断只读状态页
        pass
    position = codes.position(scope="maintenance" if (record.get("holder") or {}).get("kind") == "maintenance" else None)
    key = ctx.key(required=False)
    if key:
        binding = session_mod.load_binding(ctx.root, key)
        if binding:
            object_ref = binding.get("object") or {}
            task_id = object_ref.get("id") if object_ref.get("kind") == "task" else None
            facts["binding"] = {"object": object_ref, "instance_id": binding.get("instance_id")}
            # 2026-12-05 人裁（A）：`lease` 是纯展示投影，无门禁/路由/写入消费点；
            # 写权诊断化后它也不再改变任何动作，整块删除（含 lease_state 与四态枚举）。
            if task_id:
                from . import tasks as tasks_mod
                from . import taskfiles as task_files_mod

                task = tasks_mod.load_task(ctx.root, task_id)
                if task is None:
                    raise CliError("WF_RECORD_INVALID", {"missing_task": task_id, "binding": object_ref})
                position = _archive_display_position(ctx, task, _position_for(task, "task"))
                from . import tasks as tasks_mod  # noqa: F811  (上面已局部导入)
                facts["startup"] = tasks_mod.startup_check(ctx, task)
                if ctx.args.flag("--short"):
                    # 只回"我该知道什么"，避免整份 task.json 进上下文（dogfood：13 次全量 cat）。
                    # ⑥：四条件 + `exits`（原样，含 round）+ 与 D4 预检**同一个函数**给出的确定阻断。
                    from . import review as review_mod

                    plan = task.get("plan") or {}
                    # D4 预检只在 finish 阶段求值：其他阶段它会把"还没做"报成"确定阻断"，
                    # 等于用 status 试归档探路（wf-repair-loop 明令禁止）。
                    precheck = _short_status_precheck(ctx, task, tasks_mod)
                    # --short 保持轻量（envelope-cache-and-short 契约：避免整份 task.json 进上下文）；
                    # directory/plan_version 是标量字段（2026-11-29 人裁逐项处理），不引入整块记录。
                    short_scope = _short_repair(
                        review_mod.repair_scope(ctx, task), precheck,
                        review_mod.acceptance_echo(task),
                        terminal=task.get("status") == "archived")
                    return ok(facts={"task": {"id": task_id, "title": task.get("title"),
                                              "status": task.get("status"), "phase": task.get("phase"),
                                              "complexity": plan.get("complexity"), "tdd": plan.get("tdd"),
                                              "directory": _task_directory_fact(ctx, task_id),
                                              "plan_version": tasks_mod.normalized_plan_version(task),
                                              **_short_check(ctx, task)},
                                     "writer": facts.get("writer"),
                                     "handover_for_me": facts.get("handover_for_me"),
                                     "repair_scope": short_scope,
                                     # A6 裁定：缺登记摘要的遗留记录不计入 C3 阻断，单列在 status
                                     "legacy_unverifiable": review_mod.legacy_unverifiable(ctx, task)},
                              position=position,
                              next_=handover_next or finish_check_stale_next(task, short_scope)
                              or protocol_mod.states().next_for(
                                  task.get("status"), task.get("phase"),
                                  paused=bool(task.get("paused")), suspended=bool(task.get("suspended")),
                                  approved=tasks_mod._is_approved_plan(task, ctx.root)))
                facts["task"] = _task_facts(ctx, task)
                plan_approved = tasks_mod._is_approved_plan(task, ctx.root)
                from . import check as check_mod, fingerprint as fingerprint_mod, review as review_mod

                facts["delivery"] = _delivery_facts(ctx, task, check_mod, fingerprint_mod)
                facts["repair_scope"] = review_mod.repair_scope(ctx, task)
                facts["unknown_acceptances"] = review_mod.acceptance_echo(task)
                facts["legacy_unverifiable"] = review_mod.legacy_unverifiable(ctx, task)
            else:
                from . import runs as runs_mod

                run = runs_mod.load_run(ctx.root, object_ref.get("id"))
                if run is None:
                    raise CliError("WF_RECORD_INVALID", {"missing_run": object_ref.get("id")})
                cursor = run.get("cursor") or {}
                position = codes.position(
                    scope="run",
                    step_id=cursor.get("step_id"),
                    task_id=cursor.get("task_id"),
                    action_id=(run.get("action") or {}).get("id"),
                    action_state=(run.get("action") or {}).get("state"),
                )
                # 实例自身的位置事实：下一步文案要按它判（游标/暂停/终态），不能只看任务事实
                facts["run"] = {"id": object_ref.get("id"), "terminal": run.get("terminal"),
                                "paused": bool(run.get("paused")),
                                "action_state": (run.get("action") or {}).get("state"),
                                "closing_mode": (run.get("closing") or {}).get("mode"),
                                "cursor": {"step_id": cursor.get("step_id"),
                                           "task_id": cursor.get("task_id")}}
                # 实例内的当前任务也是**同一个**任务：状态页必须给出与任务绑定同形的
                # 任务事实（含 `plan_version`/`delivery.content_digest`/`repair_scope`），
                # 否则人工验收在实例里拿不到 `content_digest`，只能去猜（六轮审查 c-1）。
                from . import tasks as tasks_mod

                current_task_id = cursor.get("task_id")
                current_task = (tasks_mod.load_task(ctx.root, current_task_id)
                                if current_task_id else None)
                if isinstance(current_task, dict) and ctx.args.flag("--short"):
                    # 实例绑定的 `--short` 同样要给当前任务的修复态：wf-finish 的收尾预检
                    # 读的就是它（八轮审查 b-4：此前实例下缺 repair_scope）。
                    from . import review as review_mod

                    facts["task"] = {"id": current_task_id, "title": current_task.get("title"),
                                     "status": current_task.get("status"),
                                     "phase": current_task.get("phase"),
                                     "directory": _task_directory_fact(ctx, current_task_id),
                                     "plan_version": tasks_mod.normalized_plan_version(current_task),
                                     **_short_check(ctx, current_task)}
                    facts["repair_scope"] = _short_repair(
                        review_mod.repair_scope(ctx, current_task),
                        _short_status_precheck(ctx, current_task, tasks_mod),
                        review_mod.acceptance_echo(current_task),
                        terminal=current_task.get("status") == "archived")
                    facts["legacy_unverifiable"] = review_mod.legacy_unverifiable(ctx, current_task)
                    # 短视图与完整视图同一批准口径：否则已批准的实例任务在 --short 下
                    # 仍提示 task-approve（r3 后续审查 a.6）。
                    plan_approved = tasks_mod._is_approved_plan(current_task, ctx.root)
                elif isinstance(current_task, dict):
                    from . import check as check_mod, fingerprint as fingerprint_mod, review as review_mod

                    facts["task"] = _task_facts(ctx, current_task)
                    plan_approved = tasks_mod._is_approved_plan(current_task, ctx.root)
                    facts["delivery"] = _delivery_facts(ctx, current_task, check_mod,
                                                        fingerprint_mod)
                    facts["repair_scope"] = review_mod.repair_scope(ctx, current_task)
                    facts["unknown_acceptances"] = review_mod.acceptance_echo(current_task)
                    facts["legacy_unverifiable"] = review_mod.legacy_unverifiable(ctx, current_task)
    if "startup" not in facts:
        from . import tasks as tasks_mod

        _bound_task = facts.get("task") or {}
        facts["startup"] = tasks_mod.startup_check(
            ctx, exclude_ids=[_bound_task.get("id")] if _bound_task.get("id") else [])
    task_facts = facts.get("task") or {}
    # 绑定实例时 `task_facts` 可能为空（实例本身不是任务，游标也还没指向任何任务）：
    # 直接落到位置表的会话条目会给出 "wf enable / wf bind"——对本会话是错的动作，
    # 真正下一步是 `run advance`（r3 后续审查 a.6）。实例分支优先。
    run_next = _run_next_text(facts, task_facts, handover_next, approved=plan_approved)
    next_text = run_next or handover_next \
        or finish_check_stale_next(task_facts, facts.get("repair_scope")) \
        or protocol_mod.states().next_for(
            task_facts.get("status"), task_facts.get("phase"),
            paused=bool(task_facts.get("paused")), suspended=bool(task_facts.get("suspended")),
            approved=plan_approved)
    if not task_facts and not facts.get("binding") and handover_next is None:
        # 已启用但没有绑定对象：位置表的会话文案还写着"wf enable"（未启用的口径），
        # 会被读成"本会话没启用"（回归：已启用会被读成未启用）。按实际启用事实改口径。
        try:
            session = ctx.session(required=False)
        except CliError:
            # 身份/启用问题由各自出口报告；只读状态页不在这里改写成错误页。
            session = None
        if session is not None and (session.get("activation") or {}).get("enabled") is True:
            next_text = SESSION_UNBOUND_NEXT
    return ok(facts=facts, position=position, next_=next_text)


def _run_next_text(facts, task_facts, handover_next, approved=None):
    """绑定实例时的下一步（唯一实现）：只描述**位置与可用入口**，不给业务判断。

    - 交接中间态优先交给 `handover_next`（它不是实例推进问题）；
    - 实例暂停 → 先恢复；实例已终态但记录组还在 `persist_pending` → 补授权续做提交；
    - 游标指向任务且该任务还在途 → 推进那个任务（四阶段的下一步仍由任务状态表给，
      `approved` 与任务绑定同一口径传入，避免已批准的任务被提示再批准）；
    - 其余情况（尚未生成任务、人判步骤、可略步骤、任务已归档待结案）→ `run advance`。
    """
    binding = facts.get("binding") or {}
    object_ref = binding.get("object") or {}
    if handover_next or object_ref.get("kind") != "run":
        return None
    run = facts.get("run") or {}
    if not isinstance(run, dict) or not run:
        return None
    if run.get("terminal"):
        if run.get("action_state") == "persist_pending":
            if run.get("closing_mode") == "abnormal":
                return ("实例已异常终止但记录组尚未提交：按 `run terminate` 的处置/授权续做提交"
                        "（不要用 run finish）")
            return ("实例已结束但记录组尚未提交：按 `run finish --draft` 的记录组补 commit 授权后"
                    "重入 `run finish` 续做提交")
        return "实例已结束：只读 `run locate` 查看结果"
    if run.get("closing_mode"):
        resume = "run terminate" if run.get("closing_mode") == "abnormal" else "run finish"
        return f"实例正在结案：用 `{resume}` 续做结案，不用 advance"
    if run.get("paused"):
        return "wf run resume（实例已暂停：继续前先恢复；不要用 advance 绕过）"
    if task_facts.get("status") and task_facts.get("status") != "archived":
        phase = task_facts.get("phase")
        if phase in ("plan", "execute", "check", "finish"):
            return protocol_mod.states().next_for(
                task_facts.get("status"), phase, paused=bool(task_facts.get("paused")),
                suspended=bool(task_facts.get("suspended")), approved=approved)
    return "wf run advance（实例游标的下一步：生成/结案当前步骤）"


def _archive_display_position(ctx, task, position):
    """归档动作成功且记录已持久化时，状态页把 `action_state` 显示为 done。

    记录本身保留 `persist_pending`（崩溃安全：提交未完成时不能提前写 done）；这里只是
    读取面按 `archive_persisted` 的事实派生，避免成功归档永远显示待提交（2026-11-29）。
    """
    if task.get("status") != "archived" or (task.get("action") or {}).get("kind") != "task.archive":
        return position
    try:
        from . import tasks as tasks_mod

        persisted = tasks_mod.archive_persisted(ctx.root, task)
    except Exception:  # noqa: BLE001 — 只读投影失败不阻断状态页
        return position
    return dict(position, action_state="done") if persisted.get("persisted") else position


def _spec_uncurated(root, task):
    from . import spec as spec_mod

    try:
        has_rules = bool(spec_mod.all_specs(root))
    except Exception:  # noqa: BLE001 — 只读提示不阻断
        return None
    curated = [entry for entry in (task.get("curation") or [])
               if not entry.get("released") and entry.get("path")]
    return bool(has_rules and not curated)


def _task_directory_fact(ctx, task_id):
    """任务目录的项目相对路径（唯一实现；help 的输入指引与 task-new 回显都指它）。"""
    from . import tasks as tasks_mod

    base = tasks_mod.task_dir(ctx.root, task_id)
    return os.path.relpath(str(base), str(ctx.root)).replace(os.sep, "/") if base else None


def _task_facts(ctx, task):
    """任务事实（唯一实现）：任务绑定与实例内当前任务共用，避免两套状态页。"""
    from . import taskfiles as task_files_mod, tasks as tasks_mod

    task_id = task.get("id") or ""
    return {
        "files": task_files_mod.summary(ctx.root, task_id),
        # 任务目录的真实相对路径（`<id>-<slug>`）：help 的 --review-notes/--decision
        # 指引与 task-new 回显都指"status 回显的 directory"，这是该承诺的落点。
        "directory": _task_directory_fact(ctx, task.get("id")),
        "status": task.get("status"),
        "phase": task.get("phase"),
        "paused": task.get("paused"),
        "suspended": task.get("suspended"),
        "terminal": task.get("terminal"),
        "title": task.get("title"),
        # 人工验收决定可用它绑定规划版本（等价链归一后的值，不是 plan.version 原文）。
        "plan_version": tasks_mod.normalized_plan_version(task),
        # 有项目规则但本任务未策展：可计算事实，提示 AI 明确"不相关"而不是静默跳过。
        "spec_uncurated": _spec_uncurated(ctx.root, task),
        # 知识处置与活动事实：finish 人判要看到“无更新”与 spec-update 是否矛盾
        # （2026-11-30 盲审 F4 的可见性缺口）。
        "knowledge": task.get("knowledge"),
        "knowledge_activity": task.get("knowledge_activity") or [],
        # 实例任务的产物契约：开工前就能看到必须产出哪些路径（含实例专属落点），
        # 不必回读定义或等归档预检才发现漏了（r3 后续审查 b.2）。
        "step_outputs": list(((task.get("execution") or {}).get("step") or {}).get("outputs") or []),
    }


def _delivery_facts(ctx, task, check_mod, fingerprint_mod):
    """"人看到的交付内容"摘要（只读投影，不参与判定；失败不阻断状态页）。"""
    try:
        from . import scope as scope_mod

        classified = scope_mod.classify_candidates(ctx.root, task)
        delivery = check_mod.content_paths(ctx, task, classified=classified)
        facts = {"paths": len(delivery),
                 "content_digest": fingerprint_mod.content_digest(
                     fingerprint_mod.items(ctx.root, delivery)),
                 "granted_preexisting": classified.get("granted_preexisting") or []}
        # 分项摘要（P3）：声明 content_paths 的 manual/直验项在此回显其绑定摘要，
        # 人工验收决定按项取这里（全局 content_digest 只覆盖未声明项）。
        item_digests = {}
        item_scopes = {}
        plan = task.get("plan") or {}
        for item in (plan.get("verifications") or []) + (plan.get("acceptance") or []):
            if isinstance(item, dict) and item.get("content_paths"):
                digest = check_mod._verification_content_digest(
                    ctx, task, item, default_digest=facts["content_digest"])
                item_id = str(item.get("id"))
                item_digests[item_id] = digest
                # 2026-11-30 盲审 ②-3：回退全任务摘要必须可见；部分声明路径不在交付集合
                # 时不再静默缩小子集，而是回退并在这里列出缺失项。
                if isinstance(digest, check_mod._ContentDigestFallback):
                    item_scopes[item_id] = {
                        "fallback": "full-task",
                        "reason": "declared content_paths not all in delivery set",
                        "declared": digest.fallback_declared,
                        "missing": digest.fallback_missing,
                    }
        if item_digests:
            facts["item_content_digests"] = item_digests
        if item_scopes:
            facts["item_content_digest_scopes"] = item_scopes
        return facts
    except Exception as exc:      # noqa: BLE001
        return {"error": str(exc)}


def _short_status_precheck(ctx, task, tasks_mod):
    """`status --short` 的 D4 预检面：只对**未归档**的 finish 任务求值。

    归档会把任务目录移到 `.wf/tasks/archive/...`，而批准的规划版本绑定的是产物路径；
    重算版本因此必然失配。归档成功后 `status --short` 再跑预检，会把框架自己的目录移动
    报成 `task.plan-approved` 的确定阻断（2026-11-29 实测，exits 为空）。终态对象不再需要
    before_archive 预检；历史对象的批准有效性应按归档记录读，不在这里重算。
    """
    if task.get("phase") != "finish" or task.get("status") == "archived":
        return {"blocking": []}
    return tasks_mod.archive_precheck(ctx, task)


def _short_repair(scope, precheck, acceptances=(), *, terminal=False):
    """`--short` 的修复态投影：四条件 + `exits` 原样 + D4 预检的确定阻断。

    不重新推导任何判据：条件取自 `repair_scope`（本身来自共享子判定），`exits` 原样过滤。
    """
    conclusion = scope.get("conclusion") or {}
    unreleased = [item for item in scope.get("unverifiable") or [] if not item.get("released")]
    conditions = {
        "C1_check_valid": bool(conclusion.get("check_valid")),
        "C2_no_open_blocking": not scope.get("open_blocking"),
        "C3_no_unreleased_evidence": not unreleased,
        "C4_review_bound_pass": (not scope.get("review_required")) or (
            conclusion.get("verdict") == "pass" and bool(conclusion.get("binding"))),
    }
    # 2026-12-05 盲审（r56 P6）：提交授权类的确定阻断必须自带可执行出口，
    # 否则这一屏“点名了但没法动”，AI 只能去 archive 探路（而 skill 明令禁止探路）。
    _authorization_exits = [
        "交付路径已存在或需人授权：出 `archive --draft` 看 `preexisting_note` 的处置"
        "（`--include-preexisting` 重出草稿，或人签 `--workspace-exclusion`）",
        "把人对本次提交及其精确路径的授权写进决定（`choice=commit` 的 subject 逐条列路径）",
    ]
    _needs_authorization = any(
        isinstance(item, dict) and str(item.get("code")) == "WF_COMMIT_NOT_AUTHORIZED"
        for item in (precheck.get("blocking") or []))
    return {"conditions": conditions,
            # 终态对象的历史失效不是可执行出口：归档后重检入口必拒，不再把 AI 送回那里。
            "exits": ([] if terminal else
                      (list(scope.get("exits") or []) + (_authorization_exits if _needs_authorization else []))),
            "blocking": precheck.get("blocking") or [],
            "blocking_scope": "finish",
            "open_blocking": scope.get("open_blocking") or [],
            "unverifiable": scope.get("unverifiable") or [],
            "rounds": [{"round": item.get("round"), "verdict": item.get("verdict"),
                        "inferred": bool(item.get("inferred"))}
                       for item in scope.get("rounds") or []],
            # 收窄审查材料是判断，必须在人看的一屏里可见；不是新的门禁
            "launch_scope": [{"round": item.get("round"), "scope": item.get("scope")}
                             for item in scope.get("launches") or []
                             if isinstance(item, dict) and item.get("scope")],
            # 放行清单是"强制回显"（§6 cli ④/#46），--short 也列（by/at/quote 都很短）
            "unknown_acceptances": list(acceptances)}


# `gate --due` 的可查询时点（帮助与本元组必须一致；`operation_end` 是内部 control 步骤的终态，
# 不作为查询面）。六轮复核 b.1：切点此前写成两份清单，`after_archive` 帮助里有、实现里没有。
GATE_DUE_VALUES = ("before_execute", "before_check", "before_archive", "after_archive")


def cmd_gate(ctx, args):
    from . import gates as gates_mod

    due = args.value("--due")
    if due not in GATE_DUE_VALUES:
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "gate requires --due " + "|".join(GATE_DUE_VALUES),
                        "known": list(GATE_DUE_VALUES)})
    return gates_mod.evaluate_cli(ctx, due)


def cmd_inspect(ctx, args):
    from . import tasks as tasks_mod

    return tasks_mod.inspect(ctx)


# --------------------------------------------------------------------------
# 会话启用与绑定
# --------------------------------------------------------------------------


TRELLIS_INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "CONTEXT.md")
# 宿主 → 该宿主的 hook/配置文件落点（含目录形式）；用于区分「当前宿主可适用」与「适用性未知」
# 平台名与 `installation.platforms` 同一取值域（2026-11-05 修正：原先只扫 3 个宿主、
# 且用 "claude" 而非平台名 "claudecode"，导致 cursor/geminicli/copilot 与 claudecode 的
# "仅 hook 激活、无托管块"场景漏检并直接放行，属互斥检查的假阴性）。
TRELLIS_HOST_CONFIGS = {
    "claudecode": (".claude/settings.json", ".claude/settings.local.json", ".claude/hooks"),
    "codex": (".codex/hooks.json", ".codex/config.toml"),
    "dsh": (".dsh/hooks.json", ".dsh/settings.json", ".dsh/plugins"),
    "cursor": (".cursor/hooks.json", ".cursor/mcp.json", ".cursor/rules"),
    "geminicli": (".gemini/settings.json", ".gemini/hooks"),
    "copilot": (".github/copilot-instructions.md", ".github/instructions"),
}


def _mentions_trellis(path):
    """只读判断落点是否出现 Trellis 线索；目录按其下文件逐个看。"""
    def hit(text):
        lower = text.lower()
        # 只认托管块标记/配置键/路径引用；普通说明文字里的 "trellis" 不是激活线索
        # （盲14 P1：一句"历史上用过 trellis，现已停用"不应卡死 enable）。
        return ("trellis:start" in lower or "trellis:end" in lower
                or re.search(r'"trellis"|\btrellis[/"\]]|/trellis[/"]|trellis[-_]', lower) is not None)

    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                return hit(handle.read())
        if os.path.isdir(path):
            for base, _dirs, files in os.walk(path):
                for name in files:
                    try:
                        with open(os.path.join(base, name), "r", encoding="utf-8", errors="replace") as handle:
                            if hit(handle.read()):
                                return True
                    except OSError:
                        continue
    except OSError:
        return False
    return False


def _trellis_state(root, host_id):
    """返回托管块、数据线索与宿主配置文件三类事实（设计稿 §3 的「线索 ≠ 激活」）。"""
    blocks = []
    for name in TRELLIS_INSTRUCTION_FILES:
        path = join(root, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                if "TRELLIS:START" in handle.read():
                    blocks.append(name)
        except OSError:
            continue
    data = [".trellis/"] if os.path.isdir(join(root, ".trellis")) else []
    host_files = []
    for host, paths in TRELLIS_HOST_CONFIGS.items():
        for relative in paths:
            path = join(root, relative)
            if os.path.exists(path) and _mentions_trellis(path):
                host_files.append({"path": relative, "host": host})
    return {"blocks": blocks, "data": data, "host_files": host_files, "host_id": host_id}


def _sync_attachment_instance(ctx, key, instance_id):
    """把（首次）绑定的 instance_id 写回自动模式的附件（§3.6）。

    只在自动模式下有附件；显式模式没有附件，直接跳过。
    若附件里已有不同值 ⇒ 保留差异（由 §3.5 的 S1/S2 处置），不覆盖。
    """
    from . import identity_store as store

    attachment = store.sync_attachment_instance(ctx.root, key, instance_id)
    if not isinstance(attachment, dict):
        return
    if getattr(ctx, "_auto_key", None) == key:
        ctx._auto_attachment = attachment
    if getattr(ctx, "_session", None) is not None:
        ctx._session["instance_id"] = instance_id


def _establish_auto_session(ctx, host_establish=None, identity=None):
    """自动模式首次启用：签发身份、写附件、登记路由（§3.1/§2.2a）。

    只在"当前锚点没有任何路由"时调用；已有路由由 `_auto_resolve` 命中，不走这里。
    W3-2③：`host_establish` 非空（映射命中且路由无在途会话）时以 **host 身份**建立——
    `session_key = H({provider:"host", identity:{host_id, session_id}})`，host_id 按
    安装记录 platforms 清单核过；建立前对同锚点既有其他 owner 先 `replace_owner`
    组更新（否则 sid 锚点撞 register 的 L1 单主 StoreError）；接管启用未绑定的会话时
    facts 点明"旧会话路由已让出，后续要重新 enable"，不静默丢弃。
    """
    from . import identity_store as store

    candidates = session_mod.candidates()
    if not candidates:
        raise CliError(
            "WF_IDENTITY_UNRESOLVED",
            {"reason": "no execution boundary resolved",
             "exits": ["在保留的终端里重试", EXPLICIT_ENVELOPE_EXIT]},
            next_="换到支持的终端形态后重跑 /wf-start",
        )
    at = records.now_str()
    if identity is not None:
        # 调用方已经算好身份（enable 要在写盘前用同一把会话 key 核锚点冲突）：
        # 生成身份是纯计算，抽到调用点不改变落盘语义。
        provider, identity_value = identity
        issued_id = identity_value.get("issued_id")
    elif host_establish is not None:
        identity_value = {"host_id": host_establish["host_id"],
                          "session_id": host_establish["session_id"]}
        provider = "host"
        issued_id = None
    else:
        issued_id = uuid.uuid4().hex
        identity_value = {"issued_id": issued_id}
        provider = "wf"
    session_key = records.sha256_hex(
        records.canonical_bytes({"provider": provider, "identity": identity_value}))
    current_root = candidates[-1]
    activation = {"enabled": True, "start_source": "entry:enable", "enabled_at": at}
    attachment = store.new_attachment(identity_value, provider, session_key, current_root, activation, at)
    l1 = next((item for item in candidates if item["kind"] == "sid"), None)
    if l1:
        attachment["attached_l1"] = {"kind": "sid", "boot": l1["boot"], "sid": l1["sid"],
                                     "sid_start": l1["sid_start"]}
    routes = store.load_routes(ctx.root)
    took_over = []
    for item in candidates:
        key = session_mod.anchor_key(item)
        for other in store.owners_of(routes, key):
            if other != session_key and other not in took_over:
                took_over.append(other)
    # ③ 接管路由：同锚点既有其他 owner 先 replace_owner 组更新（轮换=组更新，
    # 且必须先于 register——L1 单主 register 撞既有 owner 会抛 StoreError）。
    # 旧附件/绑定保留为历史，不改写。
    for other in took_over:
        store.replace_owner(routes, other, session_key)
    for item in candidates:
        key = session_mod.anchor_key(item)
        store.register(routes, key, session_key,
                       "session" if item["kind"] == "sid" else "proc", item["boot"], at)
    store.save_attachment(ctx.root, session_key, attachment)   # ① 先写附件
    store.save_routes(ctx.root, routes)                        # ② 再提交路由（组原子）
    ctx._auto_key = session_key
    ctx._auto_attachment = attachment
    ctx._session = {"provider": provider, "identity": identity_value,
                    "instance_id": None, "activation": activation, "source": "auto"}
    ctx._envelope = {"session": None, "inputs": {}}
    facts = {"session_key": session_key, "roots": attachment["roots"]}
    if provider == "host":
        facts["issued_id"] = None
        facts["host_id"] = host_establish["host_id"]
        facts["host_session_id"] = host_establish["session_id"]
    else:
        facts["issued_id"] = identity_value["issued_id"]
    if took_over:
        # 接管启用未绑定的会话：旧会话路由已让出——没有绑定对象要保护，
        # 但旧会话下次想用时须重新 enable（诚实可见，不静默丢弃）。
        unbound_taken = [other for other in took_over
                         if session_mod.load_binding(ctx.root, other) is None]
        facts["route_taken_over_from"] = took_over
        if unbound_taken:
            facts["note"] = "旧会话路由已让出；旧会话后续要重新 enable"
    return facts


def _rotate_session(ctx):
    """W3-1：`enable --new-session` —— 同边界显式换新会话身份（宿主无关）。

    前置：本边界已有可续用会话；其绑定对象已终态（或绑定为空）——在途时
    `WF_BINDING_MISMATCH`（完成/放弃对象，或先 stop 释放写权后重试；暂停/未开工（写权不是前置，不再要求空闲）的对象允许轮换）。
    写权语义：轮换不触碰写权——对象终态但写权未释放 ⇒ 拒绝并给 release 出口
    （防把在途写权带进新会话）。
    动作：签发新 `issued_id`，`replace_owner(old, new)` 组更新（既有"轮换=组更新"），
    旧附件/绑定保留为历史（结束不解除绑定）；同锚点的宿主映射条目一并移除
    （适配层通道状态：不移除会让下一次映射命中把旧身份接回来，轮换形同虚设）。
    """
    from . import identity_store as store
    from . import writer as writer_mod

    resolution = ctx._auto_resolve()
    if resolution["state"] in ("no_session", "host_establish"):
        # 锚点无路由（或仅待建立）＝普通 enable（等价首次启用），不存在"旧身份"可轮换。
        if ctx.explicit_session() is not None:
            raise CliError("WF_SEMANTIC_DECISION",
                           {"reason": "--new-session 只在自动身份模式下轮换本边界会话；"
                                      "显式信封会话由宿主承载，不经本命令"},
                           next_="自动模式直接跑 enable；显式模式换信封身份即可")
        evidence = resolution.get("evidence") or {}
        host_establish = None
        if resolution["state"] == "host_establish":
            host_establish = {"host_id": evidence.get("host_id"),
                              "session_id": evidence.get("session_id")}
        # 首次启用等价的这条路也要过同一套前置（Trellis 互斥、平台），不因走的是
        # `--new-session` 就少核。这两态 `ctx.session()` 还是 None，按将要签发的身份合成
        # （与 `cmd_enable` 同一构造）。
        guard_session = ({"provider": "host", "identity": dict(host_establish), "source": "auto"}
                         if host_establish is not None
                         else {"provider": "wf", "identity": {}, "source": "auto"})
        first_guards = _enable_guards(ctx, guard_session)
        facts = _establish_auto_session(ctx, host_establish=host_establish)
        facts["rotated"] = False
        facts["note"] = "本边界此前无会话：本次为首次启用，不属轮换"
        # 与轮换/普通启用同一份自述面：身份能力与 Trellis 线索不能只在这个分支缺席
        first_identity = _identity_facts(ctx, facts["session_key"])
        first_applicable = [item for item in first_guards["trellis"]["host_files"]
                            if item["host"] == first_guards["trellis"]["host_id"]]
        first_disabled = bool((ctx.inputs() or {}).get("trellis_disabled_confirmed"))
        facts["identity"] = first_identity
        facts["trellis_data"] = first_guards["trellis"]["data"]
        facts["trellis_disabled_confirmed"] = first_disabled
        first_warnings = _identity_warnings(first_identity, first_guards["trellis"],
                                            first_applicable, first_disabled)
        return codes.result("WF_OK", position_=codes.position(scope="session"),
                             next_="新会话已启用；继续 task-new 选择对象",
                             facts=facts, warnings=first_warnings)
    if resolution["state"] == "unresolved":
        raise CliError("WF_IDENTITY_UNRESOLVED",
                       dict(resolution.get("evidence") or {},
                            exits=["按 §5.4/repair 修复绑定/附件后重试",
                                   "人核实对象终态后走 enable --new-session"]),
                       next_="绑定不可读或实例不符：先修复再轮换")
    # 前置在**写任何记录之前**：轮换与普通 enable 共用一套（此前轮换整段前置都不跑）。
    # 身份取自解析出的附件，不经 `ctx.session()`——stale 激活会让它在核对完轮换资格前就拒。
    old_key = resolution["key"]
    current_attachment = resolution.get("attachment") or {}
    guards = _enable_guards(ctx, _session_like(current_attachment.get("provider"),
                                               current_attachment.get("identity")))
    binding = session_mod.load_binding(ctx.root, old_key)
    if binding is not None:
        # 非 dict（形状坏了）也算有绑定但对象未知：helper 返回 unknown ⇒ 按未知拒绝。
        raw_obj = binding.get("object") if isinstance(binding, dict) else None
        obj = raw_obj if isinstance(raw_obj, dict) else {}
        # 终态判据与普通 enable 同一个实现（session.object_terminal_state）：
        # 找不到绑定对象记录既不是终态也不是在途，须先核对，不能当成"可以换会话"。
        state = session_mod.object_terminal_state(ctx.root, binding)
        if state == "unknown":
            raise CliError("WF_BINDING_MISMATCH",
                           {"reason": "绑定对象记录缺失或不可读：无法证明已到终态，不得轮换会话身份",
                            "object": obj, "session_key": old_key,
                            "exits": ["`status`（或 `wf status`）核对绑定对象记录后重试",
                                      "确认对象记录已丢失时按 repair 恢复；不要直接换会话把原对象丢在旧身份上",
                                      "对象确实存在且未结束时继续当前对象后再轮换"]},
                           next_="先核对绑定对象记录（status/repair），再重试 enable --new-session")
        # 2026-12-04 盲审（r52 1.1）：归档记录段提交失败时 action 处于 `persist_pending`，
        # 对象虽已是 archived（terminal），但记录还没入库——此时轮换会把未提交的归档记录
        # 留在旧身份上，且新会话看不到它。必须先续做归档。
        if obj.get("kind") == "task":
            from . import tasks as _tasks_mod
            _task_now = _tasks_mod.load_task(ctx.root, str(obj.get("id"))) or {}
            if ((_task_now.get("action") or {}).get("state") == "persist_pending"):
                raise CliError("WF_ACTION_INCOMPLETE",
                               {"reason": "归档记录尚未提交（persist_pending）：先续做归档再换会话",
                                "task": obj.get("id"),
                                "exits": ["重入 `archive` 用同一决定续做（记录组提交）",
                                          "提交成功后再 `enable --new-session`"]},
                               next_="先续做归档（archive）把记录组提交，再换会话身份")
        paused = session_mod.object_rotation_ready(ctx.root, binding)
        if state != "terminal" and paused is not True:
            raise CliError("WF_BINDING_MISMATCH",
                           {"reason": "绑定对象仍在途且未暂停，不得轮换会话身份",
                            "object": obj, "session_key": old_key, "paused": paused,
                            "exits": ["继续当前对象直至完成/归档后重试",
                                      "task-abandon 放弃对象后重试",
                                      "先 `stop --decision <keep/commit/...>` 保存进度并释放写权，"
                                      "再重试 enable --new-session（暂停对象保留）"]},
                           next_="完成/放弃当前对象，或先 stop 释放写权后重试 enable --new-session")
    # 写权语义：轮换不触碰写权；它也不再是轮换的前置（2026-12-04 人裁：写权只作诊断事实）。
    writer_record = writer_mod.load(ctx.root) or {}
    # 2026-12-04 人裁：写权是诊断事实，轮换不做写权前置（他会话持有 / 交接中间态都不阻断）。
    _renewed_attachment, renewed = _renew_activation(ctx, old_key, current_attachment)
    candidates = session_mod.candidates()
    keys = [session_mod.anchor_key(item) for item in candidates]
    at = records.now_str()
    issued_id = uuid.uuid4().hex
    identity_value = {"issued_id": issued_id}
    new_key = records.sha256_hex(
        records.canonical_bytes({"provider": "wf", "identity": identity_value}))
    routes = store.load_routes(ctx.root)
    store.replace_owner(routes, old_key, new_key)
    attachment = store.new_attachment(identity_value, "wf", new_key,
                                      candidates[-1] if candidates else None,
                                      {"enabled": True, "start_source": "auto:new-session",
                                       "enabled_at": at}, at)
    store.save_attachment(ctx.root, new_key, attachment)
    store.save_routes(ctx.root, routes)
    removed_mapping = store.remove_host_map(ctx.root, keys)
    ctx._auto_key = new_key
    ctx._auto_attachment = attachment
    ctx._session = {"provider": "wf", "identity": identity_value, "instance_id": None,
                    "activation": attachment["activation"], "source": "auto"}
    facts = {"rotated": True, "old_session_key": old_key, "session_key": new_key,
             "issued_id": issued_id,
             "old_binding_preserved": binding is not None,
             "rotated_from_paused": bool(binding is not None
                                         and session_mod.object_rotation_ready(ctx.root, binding) is True),
             "removed_host_mapping": removed_mapping}
    if removed_mapping:
        facts["note"] = "宿主映射条目已随轮换移除；下次宿主 SessionStart 会按新会话标识重建"
    # 与普通 enable 同口径的事实面（身份能力、Trellis 线索、停用确认）：轮换也要如实报
    # 「这个宿主看不见同进程新会话」这类边界，否则两个入口的自述面分叉。
    trellis_state = guards["trellis"]
    applicable = [item for item in trellis_state["host_files"]
                  if item["host"] == trellis_state["host_id"]]
    disabled = bool((ctx.inputs() or {}).get("trellis_disabled_confirmed"))
    identity_facts = _identity_facts(ctx, new_key)
    facts["identity"] = identity_facts
    if renewed:
        facts["identity"] = dict(identity_facts, activation_renewed=True)
    facts["trellis_data"] = trellis_state["data"]
    facts["trellis_disabled_confirmed"] = disabled
    return codes.result("WF_OK", position_=codes.position(scope="session"),
                         next_="新会话已生效；旧附件/绑定保留为历史，新对象用 task-new 选择",
                         facts=facts,
                         warnings=_identity_warnings(identity_facts, trellis_state, applicable, disabled,
                                                    rotated=True))


def _identity_facts(ctx, session_key):
    """K1：宿主会话标识优先、进程锚只作冲突判据；缺宿主标识时显式报告看不见 /clear。

    W3-2（三轮 P0-1）拆两字段、不覆盖 `source`：
    - `host_identity_present`：显式信封**或**宿主映射命中即 true（宿主是否提供会话标识的客观事实）；
    - `session_provider`：**实际解析到的会话身份**的 provider（②续用时是 wf，不得报 host）；
    - `source`：保持实际来源语义（host=显式信封 / anchor=自动解析）。
    "无法区分 /clear"警告只在 host_identity_present=false 时出现。
    """
    from . import identity_store as store

    explicit = ctx.explicit_session()
    resolution = getattr(ctx, "_resolution", None) or {}
    host_present = explicit is not None or bool(resolution.get("host_identity_present"))
    anchor_keys = [session_mod.anchor_key(item) for item in session_mod.candidates()]
    facts = {
        "source": "host" if explicit is not None else "anchor",
        "host_identity_present": host_present,
        "host_identity_absent": not host_present,
        "anchor_candidates": len(anchor_keys),
        "anchor_conflict": store.conflicting_owners(store.load_routes(ctx.root), anchor_keys, session_key),
    }
    session = (ctx.session(required=False) or {}) if hasattr(ctx, "session") else {}
    facts["session_provider"] = session.get("provider")
    if host_present and resolution.get("state") == "inflight_reuse":
        facts["host_session_changed"] = True
        facts["inflight_reuse"] = resolution.get("evidence") or {}
    if not host_present:
        # 只有进程锚时，同一进程内新开的会话（宿主自带的新会话命令如 /clear、或同一终端再开一个聊天）
        # 不换进程 ⇒ 框架无法区分（设计稿 §1.3 的已知限制）。措辞不绑定具体宿主命令：
        # 各宿主是否提供会话标识由安装记录 platforms 清单与宿主映射文件承载（2026-11-05 起取消
        # 逐宿主 session_identity 声明；当前仅 codex 有已交付适配层）。
        facts["new_session_indistinguishable"] = True
    return facts


def _pin_identity(ctx, session_key, facts):
    """把"以宿主标识为准"钉进本会话附件（runtime 层，S10）；钉住是人的一次性决定。"""
    from . import identity_store as store

    attachment = store.load_attachment(ctx.root, session_key)
    if attachment is None:
        # 2026-12-04 盲审 P4：`--identity host` 是身份冲突时给出的**唯一官方出口**，而冲突恰好
        # 发生在宿主 key 尚无附件时。这里按本次身份事实建立附件（不是“伪造”：值来自当前会话
        # 的宿主标识），否则该出口不可达、人只能换终端丢掉绑定。
        _session = ctx.session() if hasattr(ctx, "session") else None
        attachment = store.new_attachment(
            (_session or {}).get("identity"), (_session or {}).get("provider"),
            session_key, (_session or {}).get("root"),
            {"enabled": True, "enabled_at": records.now_str(), "start_source": "entry:enable"},
            records.now_str())
    attachment["identity_pin"] = {
        "choice": "host",
        "at": records.now_str(),
        "conflict_with": list(facts.get("anchor_conflict") or []),
    }
    store.save_attachment(ctx.root, session_key, attachment)


def _enable_guards(ctx, session_like):
    """启用前置（唯一实现）：Trellis 互斥 + 平台可用性。**只读，两个启用入口共用**。

    必须在写任何记录之前跑完：此前普通 `enable` 先写附件/路由再查冲突，命令拒绝了却留下
    `activation.enabled=true`，后续命令的 `require_activation` 就会放行；`--new-session`
    则整段前置都不跑。`session_like` 只需 `{provider, identity, source}`——会话还没建立时
    由调用方按将要签发的身份合成。
    """
    state = _trellis_state(ctx.root, (session_like.get("identity") or {}).get("host_id"))
    host_id = state["host_id"]
    applicable = [item for item in state["host_files"] if item["host"] == host_id]
    unknown = [item for item in state["host_files"] if item["host"] != host_id]
    # 「已确认有效」需本会话确实加载：只有人声明本次已加载 Trellis 指令才按冲突阻断（机制稿 §2.1）
    loaded = bool((ctx.inputs() or {}).get("trellis_loaded"))
    # 设计稿 §3 的「停用」分支：人核实「有效性已移除/停用」后可以继续（此前无输入通道，不可达）
    disabled = bool((ctx.inputs() or {}).get("trellis_disabled_confirmed"))
    if applicable and loaded:
        raise CliError(
            "WF_FLOW_CONFLICT",
            {"trellis_host_config": applicable, "host_id": host_id, "trellis_loaded": True,
             "trellis_managed_blocks": state["blocks"], "trellis_data": state["data"]},
            next_="清理 Trellis 有效指令后在新会话重新启用；不以人工豁免继续混跑",
        )
    if state["blocks"] or unknown or (applicable and not disabled):
        raise CliError(
            "WF_SEMANTIC_DECISION",
            {"trellis_managed_blocks": state["blocks"], "trellis_other_host_config": unknown,
             "trellis_host_config": applicable, "host_id": host_id, "trellis_data": state["data"],
             "trellis_loaded": loaded,
             "exits": ["核实该托管块/配置对当前宿主是否生效并清理后换新会话",
                       "确认仅是残留数据与历史引用后重入"]},
            next_="人核实适用性；已确认激活则清理后换新会话，仅残留可继续",
        )
    code, profile_facts = session_mod.check_platforms(ctx.platforms(), session_like)
    if code:
        raise CliError(code, profile_facts, next_="install（已装齐全部平台）后重试，或换用已安装的宿主")
    return {"trellis": state, "platforms": profile_facts}


def _renew_activation(ctx, key, attachment):
    """人重新 enable 即"重新启用"：`activation_stale` 由本命令清掉并刷新 activation。

    此前 stale 只把出口写成"重新调用 /wf-start"，而 enable 自己的 `ctx.session()` 也会
    撞同一标记 ⇒ 出口走不通（等于死锁）。续期只清这一个标记，roots 维护照旧。
    """
    from . import identity_store as store

    if not isinstance(attachment, dict) or not attachment.get("activation_stale"):
        return attachment, False
    attachment = dict(attachment)
    attachment["activation"] = {"enabled": True, "start_source": "entry:enable",
                                "enabled_at": records.now_str()}
    attachment["activation_stale"] = False
    store.save_attachment(ctx.root, key, attachment)
    ctx._auto_attachment = attachment
    return attachment, True


def _session_like(provider, identity, source="auto"):
    """按**真实来源**合成会话形状：`source=auto` 是自动身份模式的判据，不能被显式信封借用。

    显式 `provider=wf` 信封没有本地证据（机制稿 §1.4），`check_platforms` 只在
    `source=auto` 时放行；这里曾把入参无条件标成 auto，等于把该拒绝通道改成恒真。
    """
    return {"provider": provider, "identity": dict(identity or {}), "source": source}


def _enable_guard_session(explicit, base):
    """启用前置的会话形状：来源必须是**真实**的，显式信封与自动派生共用这一判据。

    显式信封（`explicit is not None`）没有本地证据，按 `explicit` 送检；附件/自动派生
    才是 `auto`。此前调用点把两者都合成 `auto`，使 `provider=wf` 的显式信封在
    启用前置里被当成自动身份模式放行。
    """
    return _session_like(base.get("provider"), base.get("identity"),
                         source=("explicit" if explicit is not None else "auto"))


def _anchor_conflict(ctx, key):
    """本会话 key 在现有路由上的同锚点冲突（写盘前的身份门禁用）。"""
    from . import identity_store as store

    keys = [session_mod.anchor_key(item) for item in session_mod.candidates()]
    return store.conflicting_owners(store.load_routes(ctx.root), keys, key)


def _identity_warnings(identity_facts, state, applicable, disabled, rotated=False):
    """身份类警告（事实不是门禁）：两个启用入口共用同一份，避免轮换少了自述面。"""
    warnings = []
    if identity_facts.get("host_identity_absent") and not rotated:
        warnings.append({"reason": "host_identity_absent",
                         "note": ("本会话身份只能由进程锚派生；该宿主未提供会话标识，"
                                  "框架无法区分同一进程内的新会话（宿主自带的新会话命令、或同终端新开聊天），"
                                  "换会话优先用 `wf enable --new-session`（同边界轮换）；确实要并行才另开终端"),
                         "new_session_indistinguishable": True})
    if state.get("data"):
        warnings.append({"clue": state["data"], "note": "仅数据线索；不构成当前激活指令"})
    if applicable and disabled:
        warnings.append({"reason": "trellis_files_present_but_disabled_confirmed",
                         "host_id": state["host_id"],
                         "trellis_host_config": applicable,
                         "note": "人已确认这些配置在本宿主不生效（停用/残留）；日后重新启用前必须先清理"})
    return warnings


def cmd_enable(ctx, args):
    """启用本会话：**所有拒绝都在写盘之前**（被拒时不留 `enabled=true`）。"""
    _check_layout(ctx.root)
    # 先读 writer 快照（写盘之前）：运行态缺失/损坏不能让 enable 在写附件后拒绝。
    writer_record, writer_corrupt = writer_snapshot(ctx.root)
    writer_state = writer_record.get("state")
    # W3-1：`--new-session` —— 人在当前执行边界显式换新会话身份（宿主无关）。
    if args.flag("--new-session"):
        return _rotate_session(ctx)
    # 纯参数校验也前移：`--identity` 打错是首次启用最常见的拒绝形态，不能先写后拒。
    choice = (args.value("--identity") or "").strip() or None
    if choice is not None and choice != "host":
        raise CliError("WF_PATH_INVALID",
                       {"reason": "--identity accepts only 'host'", "known": ["host"], "actual": choice},
                       next_="用 --identity host 确认以宿主标识为准，或换新会话")
    # 自动模式且尚无可续用会话 ⇒ 本次 enable 就是"建立执行会话"（§3.1）。
    # W3-2③：映射命中且路由无在途会话时也走建立（以 host 身份接管路由）。
    established_facts = None
    pending = None
    resolution = None
    explicit = ctx.explicit_session()
    if explicit is None:
        resolution = ctx._auto_resolve()
        if resolution["state"] == "no_session":
            pending = _session_like("wf", {"issued_id": uuid.uuid4().hex})
        elif resolution["state"] == "host_establish":
            evidence = resolution.get("evidence") or {}
            pending = _session_like("host", {"host_id": evidence.get("host_id"),
                                             "session_id": evidence.get("session_id")})
    if pending is not None:
        # 首次/接管形态：前置在写盘前跑；锚点冲突不阻断——建立本来就接管同锚点路由
        # （`established.route_taken_over_from` 如实报让出来源）。
        guards = _enable_guards(ctx, pending)
        host_establish = None
        if pending["provider"] == "host":
            host_establish = dict(pending["identity"])
        established_facts = _establish_auto_session(
            ctx, host_establish=host_establish,
            identity=(pending["provider"], pending["identity"]))
        renewed = False
    else:
        # 续用分支：身份来自显式信封，或解析出的附件；stale 激活由本命令续期。
        base = explicit or (resolution or {}).get("attachment") or {}
        session_key = (session_mod.session_key(explicit) if explicit is not None
                       else (resolution or {}).get("key"))
        guards = _enable_guards(ctx, _enable_guard_session(explicit, base))
        conflict = _anchor_conflict(ctx, session_key)
        if conflict and choice is None:
            raise CliError(
                "WF_IDENTITY_UNRESOLVED",
                {"host_session_key": session_key, "anchor_conflict": conflict,
                 "exits": ["wf enable --identity host（确认以宿主标识为准并钉住）",
                           "换新终端/新会话后重试"]},
                next_="人确认本次会话身份来源；不以锚点或环境变量猜",
            )
        attachment, renewed = _renew_activation(ctx, session_key, base)
    session = ctx.session()
    session_key = ctx.key(required=False)
    identity_facts = _identity_facts(ctx, session_key)
    if renewed:
        identity_facts["activation_renewed"] = True
    if choice == "host":
        _pin_identity(ctx, session_key, identity_facts)
        identity_facts["pinned"] = True
    state = guards["trellis"]
    host_id = state["host_id"]
    applicable = [item for item in state["host_files"] if item["host"] == host_id]
    disabled = bool((ctx.inputs() or {}).get("trellis_disabled_confirmed"))
    warnings = _identity_warnings(identity_facts, state, applicable, disabled)
    ctx._extra_warnings = warnings
    if writer_corrupt:
        warnings.append({"reason": "writer record unreadable",
                         "note": "writer.json 损坏：只读启用事实已降级，写权相关动作按 `wf repair` 核对后再做"})
    # 首次启用时调用方通常还没带 activation：这里给出**可直接缓存的模板**，
    # 由适配层在后续每次请求里重放（机制稿 §1.4：由宿主/skill 按本次真实调用形成缓存）
    binding = session_mod.load_binding(ctx.root, session_key)
    # 绑定文件形状可能被写坏（字符串 / 非对象）：存在即算"有绑定"，对象事实按未知报，
    # 不把形状问题落成 AttributeError。`_bound` 才是可安全读的视图。
    _bound = binding if isinstance(binding, dict) else {}
    activation = ctx.activation()
    template = activation or {
        "enabled": True,
        "start_source": "entry:enable",
        "enabled_at": records.now_str(),
    }
    # 终态绑定出口（2026-11-21）：绑定对象已到终态是可机械判定的事实——
    # 不让 AI 再查一次 status/run locate 才知道本会话没有可推进对象（dogfood 会话 3/4 卡点）。
    # 任务看 status=archived；实例看 terminal（normal/abnormal 均为终态，四阶段设计稿 §5.9）。
    # 探测失败时标记 unknown 并如实说明，不冒充"未结束"。
    binding_terminal = False
    binding_terminal_unknown = False
    if binding is not None:
        # 与轮换同一判据（session.object_terminal_state）：unknown 只表示无法证明，
        # 出口是核对/恢复，不冒充"已结束"。
        terminal_state = session_mod.object_terminal_state(ctx.root, binding)
        binding_terminal = terminal_state == "terminal"
        binding_terminal_unknown = terminal_state == "unknown"
    # 交接发现面（设计稿 §4.4 的"报告标识/对象/范围/检查点"）：接收方在 enable 就能看到
    # "有交接给我"，不必先 bind/task-new 撞一圈；发起方也能看到接收方是谁。
    # writer 快照在函数入口已读（写盘之前）；这里只投影，不再二次读盘。
    handover, handover_for_me, handover_next = handover_next_text(writer_record, ctx.key())
    enable_next = handover_next
    if enable_next and not handover_for_me and binding_terminal:
        enable_next += "；之后再 `enable --new-session` 轮换已终态对象"
    return ok(
        facts={
            "session_key": ctx.key(),
            "identity": identity_facts,
            "identity_mode": (session or {}).get("source") == "auto" and "auto" or "explicit",
            "activation": template,
            "activation_source": ("formed_by_enable"
                                  if (pending is not None or established_facts)
                                  else ("carried" if activation else "formed_by_enable")),
            "cache_hint": "把 facts.activation 原样缓存进本会话，并随每次请求放入 session.activation",
            "binding": ({"object": _bound.get("object"),
                         "instance_id": _bound.get("instance_id"),
                         "terminal": binding_terminal,
                         "terminal_state": ("archived-or-terminated" if binding_terminal
                                            else "unknown" if binding_terminal_unknown else "active")}
                        if binding is not None else None),
            "platforms": ctx.platforms(),
            "trellis_data": state["data"],
            "trellis_disabled_confirmed": disabled,
            # W3-2③：建立/接管事实透传（旧会话路由让出须可见，不静默丢弃）
            **({"established": established_facts} if established_facts else {}),
            "writer": ({"state": "unknown", "corrupt": True, "checkpoint": None, "handover": None}
                       if writer_corrupt else
                       {"state": writer_state,
                        "generation": writer_record.get("generation"),
                        "holder": writer_record.get("holder"),
                        "checkpoint": writer_record.get("checkpoint"),
                        "handover": handover}
                       if writer_state not in (None, "idle") else None),
            "handover_for_me": handover_for_me,
            # 启用登记（设计稿 §1.3）：启用入口登记并发调用者时，事实必须可见。
            **(_roots_registration_facts(ctx)),
        },
        position=codes.position(scope="session"),
        next_=(enable_next if enable_next else
               ("绑定的对象已到终态：本会话不能继续推进它。"
                "同边界开新对象用 `wf enable --new-session` 换新会话后 task-new；"
                "或开新执行边界/新会话（同进程无法区分时开新终端）" if binding_terminal else
                "绑定对象状态暂无法确认：先跑 `status`（任务）或 `run locate`（实例）核实后再决定；"
                "不据猜测推进" if binding_terminal_unknown else
                "已绑定对象：继续当前对象；要开新任务请在新执行边界/新会话里选择"
                "（同进程内无法区分时开新终端）") if binding is not None
               else SESSION_UNBOUND_NEXT),
        warnings=warnings,
    )


def _roots_registration_facts(ctx):
    """`enable` 的 roots 登记事实（C2 的唯一登记通道，设计稿 §1.3）。"""
    verdict = getattr(ctx, "_roots_verdict", None) or {}
    facts = verdict.get("facts") or {}
    if verdict.get("action") not in ("disclose", "normal"):
        return {}
    payload = {"roots": facts.get("roots") or (getattr(ctx, "_auto_attachment", None) or {}).get("roots")}
    if facts.get("registered"):
        registered = facts.get("concurrent_callers") or []
        payload["roots_registered"] = registered
        warnings = getattr(ctx, "_extra_warnings", None)
        if isinstance(warnings, list):
            warnings.append({"reason": "concurrent_caller_registered",
                             "note": "并发调用者已由本次启用登记（C2 的唯一登记通道）",
                             "roots": registered})
    return payload


def _runtime_current_task(ctx, kind, target):
    """运行态缓存里的 `current_task`：任务绑定就是它本身；实例绑定取实例游标所指的任务。"""
    if kind == "task":
        return target
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, target) or {}
    return (run.get("cursor") or {}).get("task_id")


def _eligible_run_bind(ctx, run_id):
    """实例绑定的资格（机制稿 §6.1 的绑定面）：实例存在、未终态。

    不核 `cursor.task_id`——那是**推进**的前置（`tasks.bind_task_for_write` 在写入口核），
    绑定只确认"这个会话要接的是哪个在途实例"。已结束的实例不给绑定：正常结束只回报结果，
    异常结束要在新会话绑定**保留任务**（`independent_resume`），不是重新绑这个实例。
    """
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise CliError("WF_HISTORY_UNRESOLVED",
                       {"reason": "run record missing or unreadable", "run": run_id},
                       next_="只读核对实例记录；不新建同名实例覆盖")
    if run.get("terminal") == "normal":
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "run ended normally", "run": run_id},
                       next_="正常结束的实例只回报结果；同边界用 `wf enable --new-session` 换新会话"
                             "后选择下一对象（真正并行才另开终端）")
    if run.get("terminal") == "abnormal":
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "run ended abnormally; bind its retained task instead",
                        "run": run_id, "terminal": "abnormal"},
                       next_="在新会话绑定保留任务（其 task.independent_resume 记录了许可）")
    return {"kind": "run", "id": run_id}


def _eligible_task_bind(ctx, task):
    """独立接续资格（机制稿 §6.1）的绑定面。

    判定本体在 `runs.binding_state`（唯一实现）：本函数只把状态映射成原因码与出口，
    `cmd_ready` 用同一状态做归组与阻断项，两处不各写一套「在途/保留/无许可」的判断。
    """
    from . import runs as runs_mod

    if task.get("status") == "archived":
        raise CliError("WF_BINDING_MISMATCH", {"reason": "task archived", "task": task.get("id")})
    state = runs_mod.binding_state(ctx.root, task)
    kind = state["state"]
    if kind == runs_mod.BINDING_NONE:
        # 在途实例的受控返工 R 不写 run_id（binding_state 看不到），但经 sequence_changes 同属该实例：
        # 不允许 task 绑定独立接续（2026-11-28 人裁 §48），只能绑实例。
        from . import tasks as tasks_mod

        for _rid, run in runs_mod.iter_runs(ctx.root):
            if not isinstance(run, dict) or run.get("terminal") is not None:
                continue
            if tasks_mod._task_in_run(task, task.get("id"), run.get("id"), run, ctx.root):
                raise CliError(
                    "WF_BINDING_MISMATCH",
                    {"reason": "task belongs to an in-flight run via rework sequence",
                     "run_id": run.get("id"), "exits": ["`wf bind --run <id>` 绑定该实例后由实例推进"]},
                    next_="`wf bind --run <id>` 绑定该实例",
                )
        return None
    if kind == runs_mod.BINDING_MISSING:
        raise CliError("WF_HISTORY_UNRESOLVED",
                       {"reason": "run record missing", "run_id": state["run_id"]})
    if kind == runs_mod.BINDING_NORMAL:
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "run ended normally", "run_id": state["run_id"]})
    if kind == runs_mod.BINDING_ABNORMAL_LICENSED:
        return state["permission"]
    if kind == runs_mod.BINDING_ABNORMAL_UNLICENSED:
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "no independent resume permission", "run_id": state["run_id"]})
    raise CliError(
        "WF_BINDING_MISMATCH",
        {"reason": "task belongs to an in-flight run; bind the run instead", "run_id": state["run_id"]},
        next_="由绑定该实例的会话推进当前任务",
    )



def _resume_bind(ctx, key, session, object_ref, target, kind, record):
    """本会话遗留的 session.bind 意图：补完绑定/运行态与结案，返回同一对象。

    目标一律取自意图本身（`normalized_inputs` 固定目标）；请求目标不符即拒绝，
    不允许"用旧意图结案、绑到另一个对象"（机制稿 §5.1/§5.2）。
    """
    action = record.get("action") or {}
    if action.get("kind") != "session.bind" or action.get("state") == "done":
        return None
    holder = record.get("holder") or {}
    if holder.get("id") != key:
        return None
    intended = [item for item in (action.get("targets") or [])
                if isinstance(item, dict) and item.get("kind") in ("task", "run")]
    wanted = intended[0].get("id") if intended else None
    if wanted and target and wanted != target:
        raise CliError("WF_RECORD_INVALID",
                       {"reason": "resume target differs from the recorded intent",
                        "intended": wanted, "requested": target},
                       next_="按原意图续做同一对象；换对象需先结束当前绑定")
    instance_id = session.get("instance_id") or session_mod.new_instance_id()
    binding = session_mod.load_binding(ctx.root, key)
    if binding is None:
        binding = {
            "schema_version": 1,
            "id": key,
            "revision": 0,
            "created_at": records.now_str(),
            "updated_at": records.now_str(),
            "write_mark": None,
            "action": None,
            "identity": {"provider": session["provider"], "value": session["identity"]},
            "instance_id": instance_id,
            "object": object_ref,
            "bound_at": records.now_str(),
        }
        session_mod.save_binding(ctx.root, key, binding)
        _sync_attachment_instance(ctx, key, instance_id)   # §3.6：首次绑定写回附件
    session_mod.update_runtime(
        ctx.root,
        key,
        binding_digest=records.plain_digest(binding),
        instance_id=binding.get("instance_id"),
        object=object_ref,
        current_task=_runtime_current_task(ctx, kind, target),
        cursor=None,
    )
    done = actions.complete(action, summary="session.bind")
    record = dict(record)
    record["action"] = done
    writer_mod.save(ctx.root, record)
    return ok(
        facts={"binding": binding, "resumed": True},
        position=codes.position(scope=object_ref.get("kind"), task_id=target),
        next_="继续当前对象",
    )

def cmd_bind(ctx, args, kind="task"):
    _check_layout(ctx.root)
    if kind == "task" and args.value("--run"):
        kind = "run"      # `--run` 走实例分支（此前该分支不可达，属死代码）
    target = args.value("--task") or args.value("--run")
    if not target:
        raise CliError("WF_USAGE_INVALID", {"reason": "bind requires --task <id> or --run <id>"})
    session = ctx.session()
    key = ctx.key()
    code, profile_facts = session_mod.check_platforms(ctx.platforms(), session)
    if code:
        raise CliError(code, profile_facts, next_="先完成身份能力核实")
    existing = session_mod.load_binding(ctx.root, key)
    if existing:
        # 已有绑定：与日常写入口同一契约——实例标识必须携带且匹配（缺失进需人裁决）
        _require_instance_match(ctx, existing)
        # R50-04：绑定已写但动作未结案时，重入必须续做并结案，不能提前返回成功。
        # 该恢复路径会写 writer.json，必须与写权动作同处一个原子互斥（设计稿 §4.4）：
        # 与 `_writer_release` 同款「锁外快检 + 锁内重核」。
        live = ctx.writer()
        action_ref = (live.get("action") or {})
        if isinstance(action_ref, dict) and action_ref.get("kind") == "session.bind":
            with _lock(ctx.root, hint="bind-resume"):
                fresh = ctx.writer()
                resumed = _resume_bind(ctx, key, session, existing.get("object") or {},
                                       target, kind, fresh)
                if resumed is not None:
                    return resumed
        # 走到这里说明 writer 上没有未结案的 session.bind（上面的快检已排除），
        # 不需要重复调用 `_resume_bind`（第十二轮复审：该 else 分支恒为死逻辑）。

        object_ref = existing.get("object") or {}
        if object_ref.get("id") != target:
            # 2026-12-04 盲审 F4：与 `task-new` 同一口径——旧对象暂停/未开工时同会话可直接
            # 选择新对象（旧绑定留档），只有**在途**对象不允许会话内改绑。
            _paused_ok = False
            if object_ref.get("kind") == "task":
                from . import tasks as tasks_mod
                _old = tasks_mod.load_task(ctx.root, str(object_ref.get("id"))) or {}
                _paused_ok = bool(_old.get("paused")) or _old.get("status") == "not_started"
            if not _paused_ok:
                raise CliError(
                    "WF_BINDING_MISMATCH",
                    {"bound": object_ref, "requested": target},
                    next_="当前对象仍在途：先 task-pause 再选新对象，或用 `wf enable --new-session` 换新会话",
                )
            session_mod.archive_binding(ctx.root, ctx.key(), existing)
            existing = None
        if existing is not None:
            _recovering_now = ctx.writer()
            _accept_for_me = (_recovering_now.get("state") == "recovering"
                              and ((_recovering_now.get("handover") or {}).get("receiver_session_key")
                                   == ctx.key()))
            return ok(
                facts={"binding": existing,
                       "handover": _recovering_now.get("handover") or {},
                       "handover_for_me": _accept_for_me,
                       "you_are": "receiver" if _accept_for_me else None},
                position=codes.position(scope=object_ref.get("kind"), task_id=target),
                next_=("写权交接已就绪：先运行 `writer-handover accept` 接收对象，再继续当前对象"
                       if _accept_for_me else "继续当前对象"),
            )
    if kind == "task":
        from . import tasks as tasks_mod

        task = tasks_mod.load_task(ctx.root, target)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": target})
        _eligible_task_bind(ctx, task)
        object_ref = {"kind": "task", "id": target}
    else:  # 实例绑定：新会话接续在途实例（机制稿 §6.1 的绑定面）
        object_ref = _eligible_run_bind(ctx, target)
    with _lock(ctx.root, hint="bind"):
        # 2026-12-04 盲审 F3：同一**在途**对象只允许一个会话绑定/推进（锁内复核，避免两条
        # 并发 bind 同时通过）。不同对象并行不受影响。
        _owners = ([owner for owner in session_mod.binding_owners(
            ctx.root, object_ref.get("kind"), str(object_ref.get("id")), exclude_key=key)
            if owner != key] if object_ref.get("kind") == "task" else [])
        if _owners:
            _in_flight = True
            if object_ref.get("kind") == "task":
                from . import tasks as tasks_mod
                _task = tasks_mod.load_task(ctx.root, str(object_ref.get("id"))) or {}
                _in_flight = bool(_task.get("status") == "in_progress" and not _task.get("paused"))
            if _in_flight:
                if args.flag("--takeover"):
                    # 2026-12-04 盲审（r38 P2）：原会话已消失（关终端/崩溃）时必须有可执行接管路径，
                    # 否则在途对象永久锁死。`--takeover` 把旧绑定留档后由本会话接管。
                    for owner in _owners:
                        session_mod.archive_binding(ctx.root, owner,
                                                    session_mod.load_binding(ctx.root, owner))
                else:
                    raise CliError("WF_BINDING_MISMATCH",
                                   {"reason": "object is in flight and already bound by another session",
                                    "object": object_ref, "owners": _owners},
                                   next_="该对象正在被另一个会话推进：需要换手时走 `writer-handover`（留痕），"
                                         "等它暂停/归档后再 bind；原会话已消失（关终端/崩溃）时用 "
                                         "`bind --takeover` 接管（旧绑定留档）")
        record = ctx.writer()
        # 中断恢复：本会话已有未完成的 session.bind 时续做，不报 WRITER_BUSY
        resumed = _resume_bind(ctx, key, session, object_ref, target, kind, record)
        if resumed is not None:
            return resumed
        # 2026-12-04 人裁：写权是诊断事实，**不是绑定/创建的前置**——别的会话持有写权、
        # 或交接中间态都不再阻断本会话绑定自己的对象（绑定是会话侧记录，不动他人写权）。
        # 只有写权空闲时才顺带授予；已持有/中间态一律只建绑定。
        _writer_idle = record.get("state") == "idle"
        generation = record.get("generation")
        if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
            raise CliError("WF_HISTORY_UNRESOLVED", {"reason": "writer generation not readable",
                                                     "generation": generation})
        owner_scope = {"object": object_ref, "preparation": None}
        updated = record
        if ((record.get("holder") or {}).get("id") == key
                and (record.get("holder") or {}).get("scope") != owner_scope):
            # 2026-12-04 盲审（r40 P1）：本会话自持写权时，换对象后把诊断 scope 跟着绑定走，
            # 免得 status/repair 读到过期作用域。
            holder_now = dict(record.get("holder") or {})
            holder_now["scope"] = owner_scope
            updated = dict(record, holder=holder_now)
            writer_mod.save(ctx.root, updated)
        if _writer_idle:
            updated = writer_mod.acquire(
                record,
                kind="session",
                ident=key,
                scope=owner_scope,
                checkpoint={"step": "bound", "at": records.now_str()},
                process_fact=writer_mod.process_fact(),
            )
        # R50-03：写权授予与动作意图**同一次写入**——不再有"已取写权、无意图"的窗口
        bind_inputs = {"task": target if kind == "task" else None,
                       "run": target if kind == "run" else None, "session_key": key}
        bind_targets = [{"kind": "writer", "id": "writer"},
                        {"kind": kind, "id": target}]
        if _writer_idle:
            updated = dict(updated)
            updated["action"] = actions.new_action(
                "session.bind",
                _owner_ref(updated.get("holder") or {}),
                int(updated.get("revision", 0)),
                bind_inputs,
                steps=["binding", "writer_grant"],
                head_before=actions.head_of(ctx.root),
                targets=bind_targets,
            )
            writer_mod.save(ctx.root, updated)
        instance_id = session.get("instance_id") or session_mod.new_instance_id()
        binding = {
            "schema_version": 1,
            "id": key,
            "revision": 0,
            "created_at": records.now_str(),
            "updated_at": records.now_str(),
            "write_mark": None,
            "action": None,
            "identity": {"provider": session["provider"], "value": session["identity"]},
            "instance_id": instance_id,
            "object": object_ref,
            "bound_at": records.now_str(),
        }

        def _write_binding(_current):
            # 意图（session.bind 动作）已先写进 writer 主记录，这里才做跨记录写入；
            # 覆盖前把旧绑定留档（2026-12-04 人裁：同会话可选新对象，旧绑定保留为历史）
            _prev = session_mod.load_binding(ctx.root, key)
            if isinstance(_prev, dict) and (_prev.get("object") or {}).get("id") != target:
                session_mod.archive_binding(ctx.root, key, _prev)
            session_mod.save_binding(ctx.root, key, binding)
            # 与交接 accept 同形：附件也必须拿到 instance_id，否则下一条写命令
            # _require_instance_match 会以 WF_IDENTITY_UNRESOLVED 拒绝（新会话 bind 后实测）。
            _sync_attachment_instance(ctx, key, instance_id)
            session_mod.update_runtime(
                ctx.root,
                key,
                binding_digest=records.plain_digest(binding),
                instance_id=instance_id,
                object=object_ref,
                current_task=_runtime_current_task(ctx, kind, target),
                cursor=None,
            )
            return f".wf/session-bindings/{key}.json"

        holder = updated.get("holder") or {}
        evidence = _write_binding(updated)
        if evidence is False:
            raise CliError("WF_PERSISTENCE_FAILED", {"operation": "session.bind"})
        # 2026-12-04 盲审 P1-2：写权不是本会话的（他人持有/中间态）时**不得**改写共享记录：
        # 那里的 action/write_mark 是别人的续做与归属凭据，侧车也只能写自己的。
        if _writer_idle:
            action_done = actions.complete(updated.get("action") or {}, summary="session.bind")
            winner = dict(updated)
            winner["action"] = action_done
            winner["write_mark"] = _write_mark(
                ctx, "session.bind", _owner_ref(holder),
                (holder.get("generation")), (action_done.get("head_before")),
                sorted(list(bind_inputs.keys())), action_done,
            )
            writer_mod.save(ctx.root, winner)
    _rec_now = ctx.writer()
    _handover_for_me = (_rec_now.get("state") == "recovering"
                        and ((_rec_now.get("handover") or {}).get("receiver_session_key") == key))
    inherited = None
    if kind == "task":
        from . import tasks as tasks_mod

        bound_task = tasks_mod.load_task(ctx.root, target)
        if bound_task:
            retained = tasks_mod.wip_paths(bound_task)
            registered = bool(retained)
            if not retained:
                # 未登记的脏改动同样交回新会话核对（与授予前置同一判据）
                from . import scope as scope_mod

                try:
                    classified = scope_mod.classify_candidates(ctx.root, bound_task, receipts=())
                    dirty = set(scope_mod.uncommitted_paths(ctx.root))
                    retained = sorted(set(classified["buckets"]["e"]) & dirty)
                except Exception:
                    retained = []
            if retained:
                inherited = {"task": target, "paths": retained, "registered": registered,
                             "wip": (bound_task.get("handoff") or {}).get("wip")}
    return ok(
        facts={
            "binding": binding,
            "generation": updated.get("generation"),
            "instance_id": instance_id,
            "inherited_wip": inherited,
            "handover": _rec_now.get("handover") or {},
            "handover_for_me": bool(_handover_for_me),
            "you_are": "receiver" if _handover_for_me else None,
        },
        position=codes.position(scope=kind, task_id=target),
        next_=("写权交接已就绪：先运行 `writer-handover accept` 接收对象，再按对象状态继续；"
               "若带保留 WIP，先核验指纹与归属"
               if _handover_for_me else
               ("按对象状态继续（task-approve / task-start 等）；若带保留 WIP，先核验指纹与归属"
                if inherited else "按对象状态继续（task-approve / task-start 等）")),
    )


# --------------------------------------------------------------------------
# 写权
# --------------------------------------------------------------------------


def cmd_writer(ctx, args):
    sub = (args.positional() or [None])[0]
    if sub == "acquire":
        return _writer_acquire(ctx)
    if sub == "release":
        return _writer_release(ctx)
    raise CliError("WF_USAGE_INVALID", {"reason": "writer requires acquire|release"})


def retained_wip(task):
    """读任务真实保留的 WIP：stop --choice keep 写入 handoff.wip，另有 disposition.pending。"""
    from . import tasks as tasks_mod

    wip = ((task.get("handoff") or {}).get("wip")) or {}
    return {"paths": tasks_mod.wip_paths(task),
            "pending": (task.get("disposition") or {}).get("pending") or [],
            "resolved": wip.get("resolved"), "step_id": wip.get("step_id"), "has_wip": bool(wip)}


def wip_blockers(root, exclude_id=None, exclude_scope=None):
    """其他活动任务里仍未处置的保留 WIP：路径仍留在工作树差异中，或 disposition.pending 非空。

    `exclude_scope` 是**绑定对象**（`{kind, id}`）：`kind=task` 排除该任务本身，并（返工谱系）
    排除其 `rework_of` 来源任务；`kind=run` 只排除实例的**当前任务**（`cursor.task_id`）与
    `sequence_changes` 登记的返工谱系（R 及其恢复目标）——不是实例内全部任务
    （2026-11-27 人裁口径乙：聚焦＋谱系）。此前只按任务 id 比较，实例内当前任务重新取写权时
    会被自己的 `e∩dirty` 挡成"外来改动"（第五轮独立审查 F2）。
    """
    from . import scope as scope_mod
    from . import tasks as tasks_mod

    dirty = set(scope_mod.uncommitted_paths(root))
    all_records = [task for _directory, task in tasks_mod.iter_tasks(root)]
    tasks = [task for task in all_records if task.get("status") != "archived"]
    archived = [task for task in all_records if task.get("status") == "archived"]
    scope_kind = (exclude_scope or {}).get("kind")
    scope_id = (exclude_scope or {}).get("id")
    run_record = None
    if scope_kind == "run" and scope_id:
        from . import runs as runs_mod

        run_record = runs_mod.load_run(root, scope_id)
        if not isinstance(run_record, dict):
            # 绑定对象记录缺失是历史事实不明，不是"工作区有外来 WIP"（第六轮独立审查 F6）。
            raise CliError("WF_HISTORY_UNRESOLVED",
                           {"reason": "bound run record missing", "run": scope_id},
                           next_="先按 `status` 核实例记录，或由人走 `wf repair` 后再重试")

    bound_record = None
    if scope_kind == "task" and scope_id:
        bound_record = tasks_mod.load_task(root, scope_id)

    def _mine(task):
        if scope_kind == "task":
            if task.get("id") == scope_id:
                return True
            # 返工谱系（机制稿 §6.2，2026-11-27 人裁方案①）：绑定 R 时，其**来源 T** 的保留 WIP
            # 由 R 承接，不构成 R 取得写权的阻断。
            # 谱系闭包（2026-11-28 人裁 §45）：沿 rework_of 上溯全部祖先，不只一层。
            source_id = (bound_record or {}).get("rework_of")
            seen = set()
            while source_id and source_id not in seen:
                if task.get("id") == source_id:
                    return True
                seen.add(source_id)
                try:
                    ancestor = tasks_mod.load_task(root, source_id)
                except Exception:
                    break
                source_id = (ancestor or {}).get("rework_of")
            return False
        if scope_kind == "run" and isinstance(run_record, dict):
            # 聚焦＋谱系（机制稿 §4.3/§4.4，2026-11-27 人裁口径乙）：只排除当前任务与
            # 返工谱系（R 及其恢复目标 T），不再把实例内所有任务都算"自己"。
            if task.get("id") == (run_record.get("cursor") or {}).get("task_id"):
                return True
            for entry in run_record.get("sequence_changes") or []:
                if isinstance(entry, dict) and task.get("id") in (entry.get("task_id"),
                                                                 entry.get("resume_task")):
                    return True
            return False
        return bool(exclude_id) and task.get("id") == exclude_id
    # 已保存的 WIP 归属优先于 glob 重叠：显式记录过的路径不再算到别的任务头上
    explicit = {}
    for task in tasks:
        for path in tasks_mod.wip_paths(task):
            explicit.setdefault(path, task.get("id"))
    # 已处置（resolved，含 transfer）的登记路径：**只**豁免该任务自己已处置的那部分，
    # 不写全局 `explicit`——否则第三方（无任何 WIP 登记）把同一路径改脏时会被这行掩盖，
    # 其未提交改动可被别的任务捎带（2026-11-27 第八轮独立审查 F1，只改一处即可复现）。
    # `stop --transfer` 把 `transferred_to` 写进 `resolved.evidence`（唯一写入点 tasks.stop_work），
    # 本函数消费它：路径归属承接方——第三方被承接方挡、承接方自取写权不被挡
    # （2026-11-27 人裁 §13 落地；requrer 匹配按写权作用域，见下）。
    # 已处置豁免**绑内容**：只豁免登记时摘要仍匹配的路径；之后再变脏即恢复阻断
    # （第十三轮复审 F2：按路径永久的豁免会让第三方把重新变脏的改动捎带入库）。
    settled_by = {}
    transfers = {}
    # 归属事实要跨归档保留：transfer 的承接方与已处置路径在原持有方归档后仍是"谁拥有这条路径"
    # 的唯一证据（活动任务列表会丢掉它们，导致第三方在写权前置面畅通——R19 F2）。
    for task in tasks + archived:
        wip = ((task.get("handoff") or {}).get("wip")) or {}
        resolved = wip.get("resolved")
        if not resolved:
            continue
        own_id = task.get("id")
        evidence = resolved.get("evidence") if isinstance(resolved, dict) else None
        target = (evidence or {}).get("transferred_to") if isinstance(evidence, dict) else None
        for item in wip.get("paths") or []:
            if not isinstance(item, dict):
                continue
            path, digest = item.get("path"), item.get("digest")
            if not path:
                continue
            # transfer 后归属承接方（机制稿 §4.3，2026-11-27 人裁 §13）：第三方被该承接方挡，
            # 承接方自己取写权不被挡。
            if target:
                # 链式 transfer：归属收敛到**最近一次**（按 resolved.at），不按目录名顺序；
                # 否则后处理的归档记录会覆盖较新的承接方（第二十轮复审 F1）。
                # 承接方失效（归档/记录不存在）时回落原持有方（2026-11-28 人裁 §32+§44）。
                at = str(resolved.get("at") or "")
                previous = transfers.get(str(path))
                if previous is None or at >= previous[0]:
                    transfers[str(path)] = (at, target, own_id)
            if digest:
                settled_by.setdefault(own_id, {})[str(path)] = digest
    for path, (_at, target, _own) in transfers.items():
        explicit.setdefault(path, target)

    from . import fingerprint as fp_mod

    def _settled(own_id, path):
        digest = (settled_by.get(own_id) or {}).get(path)
        if not digest:
            return False
        try:
            return fp_mod.item(root, path).get("digest") == digest
        except Exception:      # 读不到就不豁免（fail-closed）
            return False
    blocked = []
    for other in tasks:
        if _mine(other):
            continue
        own_id = other.get("id")
        info = retained_wip(other)
        remaining = [path for path in info["paths"]
                     if path in dirty and not _settled(own_id, path)
                     and explicit.get(path, own_id) == own_id]
        owned_dirty = []
        # 没开工过的任务（无 entry_snapshot）不可能产出脏文件：批准触碰面只说明"允许改哪里"，
        # 拿它去证明"是谁改的"会把别人新建的文件算成它的保留 WIP，报出不存在的冲突
        # （2026-12-04 盲审 F1）。开工过的任务仍按 new_since_start 口径 fail-closed。
        has_snapshot = isinstance(other.get("entry_snapshot"), dict)
        try:
            classified = (scope_mod.classify_candidates(root, other, receipts=())
                          if has_snapshot else {"buckets": {"e": []}})
            owned_dirty = sorted(path for path in set(classified["buckets"]["e"]) & dirty
                                 if not _settled(own_id, path) and explicit.get(path, own_id) == own_id)
        except Exception:  # 分类失败不放大为阻断，按登记事实处理
            owned_dirty = []
        paths = sorted(set(remaining) | set(owned_dirty))
        if paths or info["pending"]:
            blocked.append({"task": own_id, "paths": paths, "pending": info["pending"],
                            "registered": bool(remaining)})
    # 准备通道保留的草稿也占工作区：指名归属并按摘要核（内容变了就要人重新处置，
    # 不能把"写过的摘要"当装饰；也不再让同一个文件在任务侧被当成来路不明的外来改动）。
    # transfer 承接的路径：写权前置把归属记在承接方名下（即使承接方尚未登记自己的 WIP）。
    # 请求方是否就是承接方要按**写权作用域**判：run 绑定的 requester 是实例 id，而 transfers 的键是
    # 任务 id——直接比较会把实例内的承接任务误判成"别人"（第十四轮复审 F1）。
    def _requester_matches(target):
        if scope_kind == "task":
            return target == scope_id
        if scope_kind == "run" and isinstance(run_record, dict):
            if target == (run_record.get("cursor") or {}).get("task_id"):
                return True
            for entry in run_record.get("sequence_changes") or []:
                if isinstance(entry, dict) and target in (entry.get("task_id"), entry.get("resume_task")):
                    return True
            return False
        return target == exclude_id

    active_ids = {task.get("id") for task in tasks}
    for path, (_at, target, own_id) in sorted(transfers.items()):
        if path not in dirty:
            continue
        effective = target if target in active_ids else own_id
        if _requester_matches(effective):
            continue
        blocked.append({"task": effective, "paths": [path], "pending": [],
                        "registered": False, "transferred": True})

    from . import runs as runs_mod

    for item in runs_mod.retained_preparation_wip(root):
        if not item["paths"]:
            continue
        blocked.append({"preparation": item["preparation"], "paths": item["paths"],
                        "pending": item["pending"], "risk": item["risk"],
                        "record": item["record"], "registered": True,
                        "stale": item["stale"]})
    return blocked


def _requester_touch_paths(ctx, object_ref):
    """已批准任务的触碰面；未批准/读不到时 None（按原规则阻断）。"""
    from . import tasks as tasks_mod
    obj = object_ref or {}
    task = None
    if obj.get("kind") == "task":
        task = tasks_mod.load_task(ctx.root, obj.get("id"))
    elif obj.get("kind") == "run":
        from . import runs as runs_mod
        run = runs_mod.load_run(ctx.root, obj.get("id"))
        cursor_task = ((run or {}).get("cursor") or {}).get("task_id")
        if cursor_task:
            task = tasks_mod.load_task(ctx.root, cursor_task)
    if not isinstance(task, dict) or not (task.get("plan") or {}).get("approval"):
        return None
    try:
        return tasks_mod.approved_touch_paths(task)
    except Exception:  # noqa: BLE001 — 读不到就按原规则阻断，不猜
        return None


def _require_instance_match(ctx, binding):
    """实例标识与身份能力状态：缺失/不同/未核实都不继续依赖它的写入（机制稿 §1.4）。"""
    carried = (ctx.session(required=False) or {}).get("instance_id")
    stored = binding.get("instance_id")
    if not stored:
        raise CliError("WF_RECORD_INVALID", {"reason": "binding lost instance_id", "session_key": ctx.key()})
    if not carried:
        raise CliError("WF_IDENTITY_UNRESOLVED",
                       {"reason": "instance_id not carried by request", "bound_instance": stored},
                       next_=(f"把 binding 的 instance_id（{stored}）作为 session.instance_id 随请求重放"
                              "（显式信封补该键；自动模式重跑 `enable` 会带回）后重入；不要改绑或重建对象"))
    if carried != stored:
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "instance_id differs from binding", "carried": carried, "bound": stored},
                       next_="新会话请走受控恢复/交接，不改绑既有对象")
    code, platform_facts = session_mod.check_platforms(ctx.platforms(), ctx.session())
    if code:
        raise CliError(code, platform_facts, next_="install（已装齐全部平台）后重试")


def _writer_acquire(ctx):
    key = ctx.key()
    binding = session_mod.load_binding(ctx.root, key)
    if not binding:
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "no persistent binding", "session_key": key,
                        "exits": ["由人选择对象：bind / task-new（先 enable 取得本会话身份）",
                                  "若收到他人交接：用 `writer-handover accept` 接收（本会话 key 由发起方转交）"]},
                       next_="先获得对象：bind/task-new，或收到交接时用 `writer-handover accept`")
    session = ctx.session()
    code, profile_facts = session_mod.check_platforms(ctx.platforms(), session)
    if code:
        raise CliError(code, profile_facts)
    _require_instance_match(ctx, binding)
    object_ref = binding.get("object") or {}
    with _lock(ctx.root, hint="writer acquire"):
        record = ctx.writer()
        # 写权状态先于 WIP：recovering 下接收方要先看到 accept 出口，而不是被发送方的 WIP 挡住。
        auto_reset_fact = None
        if record.get("state") != "idle":
            holder = record.get("holder") or {}
            if record.get("state") == "held" and holder.get("kind") == "session":
                # 机械复位（设计稿 §4.4 修订：探测判死→锁内程序化复位；判活/不可判仍走人工 repair）。
                # 判据是 writer.holder.process 登记的持锁者进程事实（授予时落、不随锁覆写）：
                # alive=False 且 reason 明确（进程不在/PID 复用）才复位；无登记/不可判维持人工出口。
                # 复位事实只走回显（本地变量），绝不写进 record——bump/save 会把未登记字段
                # 原样带进持久记录（盲审 B1）。
                alive, probe_facts = writer_mod.probe_holder(record)
                if alive is False and probe_facts.get("reason") in (
                        "holder process not running", "pid reused by another process"):
                    record = writer_mod.save(
                        ctx.root, writer_mod.dead_holder_reset(record, probe_facts))
                    auto_reset_fact = probe_facts
            if record.get("state") != "idle":
                raise writer_busy_error(record, caller=key)
        updated = writer_mod.acquire(
            record,
            kind="session",
            ident=key,
            scope={"object": object_ref, "preparation": None},
            checkpoint={"step": "acquired", "at": records.now_str()},
            process_fact=writer_mod.process_fact(),
        )
        writer_mod.save(ctx.root, updated)
        holder = updated.get("holder") or {}
        _atomic_writer_action(
            ctx,
            updated,
            "writer.acquire",
            _owner_ref(holder),
            {"session_key": key, "object": object_ref.get("id")},
            ["verify_identity", "grant"],
            lambda current: True,
        )
    return ok(
        facts={"generation": updated.get("generation"), "holder": updated.get("holder"),
               "dead_holder_reset": auto_reset_fact},
        position=codes.position(scope=object_ref.get("kind"), task_id=object_ref.get("id")),
        next_="继续当前对象步骤",
    )


def _ensure_run_releasable(ctx, run_id):
    """实例写权释放的前置（机制稿 §4.4 的同一口径）：实例已暂停或已终态，且当前任务无保留 WIP。"""
    from . import runs as runs_mod, tasks as tasks_mod

    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise CliError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    if not run.get("terminal") and not run.get("paused"):
        raise CliError("WF_ACTION_INCOMPLETE",
                       {"reason": "release requires a paused or ended instance",
                        "run": run_id, "paused": bool(run.get("paused")),
                        "terminal": run.get("terminal")},
                       next_="先 run pause（或 run terminate / run finish）再释放写权")
    # 机制稿 §5.3「归档成功后处理写权释放」：终态已落盘但记录组固定提交步骤未完成时，
    # 写权是续做的唯一在途权威——释放会把它变成 idle，重入只能撞 WF_WRITER_BUSY
    # （2026-11-27 独立审查 F1 实测死路）。先补提交授权续做，再释放。
    if run.get("terminal") and runs_mod._run_persist_pending(ctx, run, run_id):
        raise CliError("WF_SEMANTIC_DECISION",
                       {"reason": "instance ended but record group not persisted; writer is the recovery authority",
                        "run": run_id, "terminal": run.get("terminal")},
                       next_="先按 `run finish`/`run terminate` 的出口补提交授权（`--decision`）重入续做，"
                             "持久化完成后再释放写权")
    task_id = (run.get("cursor") or {}).get("task_id")
    if not task_id:
        return
    task = tasks_mod.load_task(ctx.root, task_id) or {}
    # 已登记的保留 WIP（`run pause --decision keep`）是 §4.4 的同对象例外：保留后释放
    # 正是它的用途，不能因为"WIP 仍然脏"就阻断（2026-12-01 盲审 #3——此前实例暂停后
    # 没有任何"保留改动并释放写权"的正常出口）。只有**未登记**的归属未提交路径才拦：
    # 释放它们会丢掉交接事实。
    retained = set(tasks_mod.wip_paths(task))
    if not task.get("terminal"):
        from . import scope as scope_mod

        try:
            receipts = tasks_mod.task_receipts(ctx.root)
            classified = scope_mod.classify_candidates(ctx.root, task, receipts=receipts)
            dirty = set(scope_mod.uncommitted_paths(ctx.root))
        except Exception as exc:  # noqa: BLE001 — 证据不可读按阻断（不静默放行）
            if isinstance(exc, (CliError, tasks_mod.TaskError)):
                raise
            raise CliError("WF_WORKSPACE_UNRESOLVED",
                           {"reason": "cannot classify workspace before release",
                            "task": task_id, "error": f"{type(exc).__name__}: {exc}",
                            "exits": ["先 `status`/`wf repair` 核对工作区与写权记录",
                                      "保持写权，不带证据释放"]},
                           next_="先恢复可读的工作区事实，再决定是否释放")
        owned = set(classified["buckets"].get("e") or []) | set(classified["buckets"].get("a") or [])
        unregistered = sorted((owned & dirty) - retained)
        if unregistered:
            raise CliError("WF_WORKSPACE_UNRESOLVED",
                           {"reason": "run task has uncommitted work not registered as WIP; "
                                     "releasing would lose handover facts",
                            "task": task_id, "paths": unregistered,
                            "registered_wip": retained,
                            "exits": ["保持写权（不释放），先在该任务处置这些路径（提交/反向修正/具名承接）",
                                      "处置后重跑 writer release",
                                      "需要跨会话交接时用 writer-handover（不释放写权）"]},
                           next_="先处置或登记这些路径；不要把未登记的 WIP 留在工作区后释放")


def _release_writer_locked(ctx, holder):
    """释放写权并登记 `writer.release` 动作；调用方必须已持有项目锁。"""
    record = ctx.writer()
    updated = writer_mod.release(record)
    writer_mod.save(ctx.root, updated)
    _atomic_writer_action(
        ctx,
        updated,
        "writer.release",
        _owner_ref(holder),
        {"session_key": ctx.key()},
        ["verify_scope", "release"],
        lambda current: True,
    )
    return updated


def _writer_release(ctx):
    # 释放是幂等的：正常归档成功后入口已自动释放，调用方再跑一次不应变成
    # "写权空闲且本会话未持有"的需人裁决。空闲时只回报事实，不写记录。
    current = ctx.writer()
    if current.get("state") == "idle":
        return ok(
            facts={"already_idle": True, "generation": current.get("generation")},
            next_="写权已空闲；同边界用 `wf enable --new-session` 换新会话后选择下一对象"
                  "（真正并行才另开终端）",
        )
    _real = ctx.writer()
    if (_real.get("state") == "held"
            and ((_real.get("holder") or {}).get("id") != ctx.key())):
        raise CliError("WF_WRITER_BUSY",
                       {"reason": "release 只能释放本会话自己的写权",
                        "writer_state": _real.get("state"),
                        "holder": (_real.get("holder") or {}).get("id"),
                        "exits": ["写权不是业务写入前置：直接继续你的对象，无需释放别人的记录",
                                  "确实要接管：等持有人释放，或持有人终端消失后 `wf repair`"]},
                       next_="别人持有的写权不由本会话释放；继续做自己的对象即可")
    record, holder = ctx.require_held()
    key = ctx.key()
    bind = session_mod.load_binding(ctx.root, key) or {}
    if bind:
        _require_instance_match(ctx, bind)
    object_ref = bind.get("object") or {}
    if object_ref.get("kind") == "task":
        from . import tasks as tasks_mod

        task = tasks_mod.load_task(ctx.root, object_ref.get("id"))
        if task is None:
            raise CliError("WF_RECORD_INVALID", {"missing_task": object_ref.get("id")})
        tasks_mod.ensure_releasable(task, ctx.root)
    elif object_ref.get("kind") == "run":
        _ensure_run_releasable(ctx, object_ref.get("id"))
    else:
        # 空绑定（task-new/run create 意图中断态）也能到这里（2026-12-01 F2）：
        # 给出可执行出口而不是裸错误。
        _pending = ((ctx.writer().get("action") or {}).get("kind")
                    if isinstance(ctx.writer(), dict) else None)
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "bound object is neither task nor run", "object": object_ref},
                       next_=("本会话绑定不完整（创建意图未完成 bind）：重入原入口（task-new / "
                              "run create）按已登记意图续做后再释放" if _pending in ("task.create", "run.create")
                              else "绑定对象缺失：先 `wf enable --json` 查看当前绑定；创建中断用原入口续做"))
    with _lock(ctx.root, hint="writer release"):
        # 锁内重新执行完整核验：状态、持有者、范围与代次（机制稿 §4.2）
        ctx.require_held()
        _state_now = (ctx.writer() or {}).get("state")
        if _state_now != "held":
            # 2026-12-04 盲审（r39 P1）：交接中间态/空闲时 release 不是错误——写权只作诊断，
            # 这里给可执行出口，而不是抛 `writer not held` 的内部错误（`--json` 契约会失效）。
            return ok(
                facts={"released": False, "writer_state": _state_now, "already": True},
                position=codes.position(scope=(object_ref or {}).get("kind"),
                                        task_id=(object_ref or {}).get("id")),
                next_=("当前没有可释放的写权记录（写权只作诊断，不影响任何写入）；"
                       "交接中间态要收口：接收方 `writer-handover accept`，或发起方 "
                       "`writer-handover cancel`；确认旧写者已停止时才用 `wf repair`"))
        updated = _release_writer_locked(ctx, holder)
    # 出口按对象状态分档：终态/暂停/未开工（写权不是前置，不再要求空闲） → 同边界轮换（旧绑定保留）；
    # 写权未释放才需要先恢复或完成。
    if object_ref.get("kind") == "task":
        released_obj = tasks_mod.load_task(ctx.root, object_ref.get("id")) or {}
    else:
        from . import runs as runs_mod

        released_obj = runs_mod.load_run(ctx.root, object_ref.get("id")) or {}
    ended = bool(released_obj.get("terminal"))
    return ok(
        facts={"generation": updated.get("generation")},
        position=codes.position(scope=object_ref.get("kind"), task_id=object_ref.get("id")),
        next_=( "写权已空闲；同边界用 `wf enable --new-session` 换新会话后选择下一对象（真正并行才另开终端）"
               if ended else
               "写权已空闲；对象已暂停/未开工：可直接用 `wf enable --new-session` 轮换到新会话"
               "（旧绑定保留为历史），或 task-resume 继续当前对象；需要交接时先 `writer acquire`"
               " 再 `writer-handover begin`"),
    )


def cmd_writer_handover(ctx, args):
    sub = (args.positional() or [None])[0]
    if sub == "begin":
        return _handover_begin(ctx, args)
    if sub == "accept":
        # activation 由 dispatch 的 `_needs_activation` 统一核（begin/accept 同口径），不在 handler 重复。
        return _handover_accept(ctx)
    if sub == "cancel":
        return _handover_cancel(ctx)
    raise CliError("WF_USAGE_INVALID",
                   {"reason": "writer-handover requires begin --to <session-key>|accept|cancel"})


def _handover_cancel(ctx):
    """发起方在 accept 前取消交接：清 recovering，写权回到空闲（需重新 acquire）。"""
    from . import writer as writer_mod

    record = ctx.writer()
    handover = record.get("handover") or {}
    if record.get("state") != "recovering" or not handover:
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "no handover in progress", "writer_state": record.get("state")},
                       next_="当前没有交接可取消；日常写权释放走 `writer release`")
    if handover.get("from") != ctx.key():
        raise writer_busy_error(record, caller=ctx.key())
    with _lock(ctx.root, hint="handover cancel"):
        fresh = ctx.writer()
        if fresh.get("state") != "recovering" or (fresh.get("handover") or {}).get("from") != ctx.key():
            raise writer_busy_error(fresh, caller=ctx.key())
        try:
            updated = writer_mod.handover_cancel(fresh, from_session_key=ctx.key())
        except writer_mod.WriterError:
            raise writer_busy_error(fresh, caller=ctx.key())
        writer_mod.save(ctx.root, updated)
    return ok(facts={"writer_state": "idle", "generation": updated.get("generation")},
              position=codes.position(scope="session"),
              next_="交接已取消，写权空闲：发起方 `writer acquire` 重新取得后继续，"
                    "或 `enable --new-session` 轮换；接收方不再能 accept")


SESSION_KEY_RE = re.compile(r"^[0-9a-f]{64}$")


def handover_receiver_key_problem(receiver):
    """交接接收者必须是 64 位小写十六进制的 session-key。

    只核**形态**，不核存在性（显式信封模式没有附件，存在性不可靠）；形态错的 key
    进入 recovering 后只能 repair，且说明转抄已明显损坏。调用点放在"进度已保存"
    之后：未保存进度的调用仍先报它自己的语义出口。
    """
    if isinstance(receiver, str) and SESSION_KEY_RE.match(receiver):
        return None
    return {
        "reason": "handover --to must be the receiver's session-key (64 lowercase hex)",
        "actual": str(receiver or "")[:128],
        "expected": "接收方 `enable --json` 的 facts.session_key",
    }


def _receiver_attachment_fact(ctx, receiver):
    """接收者是否有附件可核（auto 模式有，显式信封可能不落附件）。

    只报事实；混合模式无法安全拒绝（显式接收方合法地没有附件），出口是让接收方
    回显 status --short/enable 的 handover_for_me 后再 accept。
    旧轮换/已终态会话的附件按设计保留为历史，附件存在不等于"接收方现时在场"——
    对绑定已终态的历史会话给 warning 提示（begin 不据此拒绝：显式信封接收方合法无附件，
    无法机械区分"旧 key"与"显式接收方"）。
    """
    from . import identity_store as store

    try:
        attachment = store.load_attachment(ctx.root, receiver)
    except Exception:  # noqa: BLE001
        attachment = None
    return "present" if isinstance(attachment, dict) else "absent"


def _receiver_staleness_warning(ctx, receiver):
    """接收 key 已有绑定时给一句提示（终态标 stale、在途标 bound）；无绑定则 None。

    提示只报事实、不拒绝：显式信封接收方合法地没有附件；有绑定的 key 也可能是
    原会话交回。误指到旧 key 时，接收方的 `status --short` 仍是唯一可靠的核对。
    """
    from . import runs as runs_mod, session as session_mod, tasks as tasks_mod

    binding = session_mod.load_binding(ctx.root, receiver)
    if not isinstance(binding, dict):
        return None
    obj = binding.get("object") or {}
    kind = obj.get("kind")
    if kind not in ("task", "run"):
        return None
    if kind == "task":
        record = tasks_mod.load_task(ctx.root, obj.get("id")) or {}
        terminal = bool(record.get("terminal")) or record.get("status") == "archived"
    else:
        record = runs_mod.load_run(ctx.root, obj.get("id")) or {}
        terminal = bool(record.get("terminal"))
    if terminal:
        return {"receiver_attachment": "stale",
                "note": "该 key 的绑定已终态（历史会话）。若这不是你要的接收方，"
                        "先让接收方在它自己的会话 enable --json 取现时 session_key 后重发 begin 更正"}
    return {"receiver_attachment": "bound",
            "note": "该 key 已有绑定（可能是原会话，也可能是旧轮换的在途会话）。"
                    "若这不是你要的接收方，先让接收方 `status --short` 核对 handover_for_me，"
                    "再让发起方用正确 key 重发 begin 更正"}


def _handover_begin(ctx, args):
    receiver = args.value("--to")
    decision_path = args.value("--decision")
    if not receiver or not decision_path:
        raise CliError("WF_USAGE_INVALID", {"reason": "handover begin requires --to <session-key> --decision <path>"})
    # 交接对象由写权作用域固定，`object_digest` 在本命令没有消费点：不要求该键，
    # 避免"写了但从不比对"的假绑定与手抄 64 位摘要（2026-12-03 盲审 C2）。
    # 2026-12-05 盲审（r57）：先核 key 形态再读决定文件——否则"key 抄错"会被报成
    # "decision file missing"，把排查方向带偏（实测三个错 key 首测全报后者）。
    _key_problem = handover_receiver_key_problem(receiver)
    if _key_problem:
        raise CliError("WF_USAGE_INVALID", _key_problem,
                       next_="核对接收方 key 的形态（64 位小写十六进制）后重发 begin")
    decision = _load_decision(decision_path, fields=("source", "at", "subject", "choice", "reason"))
    # 只有**真实持有者**能发起交接（2026-12-04 盲审 P2）：写权不再阻断业务写入后，
    # `require_held` 会对他人持有合成会话视图；若沿用那条路径，任意会话都能把别人的
    # 写权记录改成 recovering 并把对象清空。这里按记录原文核，不看合成视图。
    _real = ctx.writer()
    _real_holder = (_real.get("holder") or {}).get("id")
    _recovering_mine = (_real.get("state") == "recovering"
                        and ((_real.get("handover") or {}).get("from") == ctx.key()))
    if not _recovering_mine and (_real.get("state") != "held" or _real_holder != ctx.key()):
        raise CliError("WF_WRITER_BUSY",
                       {"reason": "handover requires the caller to hold the writer",
                        "exits": ["交接由**当前持有者**发起：持有者已消失（关终端/崩溃）时，"
                                  "新会话直接 `bind --takeover`（在途对象）或继续做事，不需要交接",
                                  "确实要留痕换手：先让持有者（若还在）发起 begin，或由人确认后 `wf repair` 复位写者记录"],
                        "writer_state": _real.get("state"),
                        "holder": (_real.get("holder") or {}).get("id")},
                       next_="交接由**当前持有者**发起；不持有写权时直接继续写即可，无需交接")
    # 2026-12-05 人裁 ②(a)：把“交接前是否已保存进度”提到接收方 key 校验之前——
    # 对使用者更有用（“先暂停”比“接收方没附件”可执行）；顺序前置后
    # `--allow-unverified-receiver` 失去用途，已一并删除。
    from . import tasks as _tasks_mod
    _scope_obj = ((_real.get("holder") or {}).get("scope") or {}).get("object") or {}
    if _scope_obj.get("kind") == "task":
        _task_now = _tasks_mod.load_task(ctx.root, _scope_obj.get("id"))
        if _task_now is None:
            raise CliError("WF_RECORD_INVALID", {"missing_task": _scope_obj.get("id")})
        if _task_now.get("status") == "archived":
            raise CliError("WF_BINDING_MISMATCH", {"reason": "object already archived"})
        if not (bool(_task_now.get("paused")) or bool((_task_now.get("handoff") or {}).get("wip"))):
            raise CliError(
                "WF_SEMANTIC_DECISION",
                {"reason": "交接前须先保存进度、暂停与 WIP 处置", "task": _task_now.get("id"),
                 "paused": _task_now.get("paused"),
                 "wip": (_task_now.get("handoff") or {}).get("wip")},
                next_="先 task-pause 或记录 WIP，再发起 handover begin",
            )
    if receiver == ctx.key():
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "handover --to is the initiator's own session-key",
                        "session_key": receiver,
                        "exits": ["接收方必须是另一个执行边界/终端会话；同会话不需要交接",
                                  "先让接收方 enable --json 取它自己的 session_key 再 begin"]},
                       next_="换接收方会话的 key；不要把发起方自己的 key 当接收者")
    # 2026-12-04 盲审（r46 交接盲走）：形态校验先于附件校验，否则 63 位的 key 会报
    # “没有附件（可能抄错）”而不是“必须是 64 位小写 hex”，把排查引到错误方向。
    # 形态已在入口核过（2026-12-05 盲审 r57：把 key 校验提到决定文件之前），
    # 这里保留存在性/绑定核验。
    _problem = None
    if _problem:
        raise CliError("WF_USAGE_INVALID", _problem,
                       next_="核对接收方 key 的形态（64 位小写十六进制）后重发 begin")
    attachment_state = _receiver_attachment_fact(ctx, receiver)
    if attachment_state == "absent" and not args.flag("--allow-unverified-receiver"):
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "receiver has no attachment in this project (likely a typo)",
                        "receiver_session_key": receiver,
                        "receiver_attachment": "absent",
                        "exits": ["先让接收方在它自己的会话运行 enable --json，核对 session_key 后重发 begin",
                                  "接收方必须在本项目 `enable` 过（附件是本地运行态，跨机/跨 clone 不可核）"]},
                       next_="让接收方在它自己的会话跑 `enable --json`，原样转抄 session_key 后重发 begin")
    _receiver_binding = session_mod.load_binding(ctx.root, receiver) or {}
    _receiver_bound = (_receiver_binding.get("object") or {}).get("id")
    # 2026-12-04 盲评（r47 交接盲走 P0）：这里不能用还没赋值的 `object_ref`
    # （它在后面的持有者分支里才取），否则接收方 key 一旦有绑定就 UnboundLocalError
    # → exit 70。改用写权记录的作用域判断“是不是同一个对象”。
    _scope_object = (((_real.get("holder") or {}).get("scope") or {}).get("object") or {})
    _same_object = bool(_receiver_bound) and _receiver_bound == _scope_object.get("id")
    if _receiver_bound and not _same_object and not args.flag("--allow-unverified-receiver"):
        # 2026-12-04 盲审 C7：key 恰好命中一个已有绑定/历史的会话时，原来只给 warning 就放行，
        # 而 `accept` 只比 key 相等——打错 key 会让错的人按一下就真接手。这里要求显式确认。
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "receiver key already has a binding (likely the wrong session)",
                        "receiver_session_key": receiver,
                        "receiver_attachment": "bound",
                        "receiver_object": _receiver_binding.get("object"),
                        "exits": ["核对接收方 key：让接收方在它自己的会话运行 enable --json 后原样转抄",
                                  "确认这就是你要的接收方（例如旧轮换会话）时，重跑并加 "
                                  "确实要交给它：让它先结束手上的对象（或换一个未绑定的会话）"]},
                       next_="核对接收方 key：绑定在别的对象上的会话不能当接收方")
    # 接收前更正接收者：发起方在 recovering 中重发 begin 只改 handover 的接收 key/决定，
    # 不授予写权、不动代次；这样一次转抄错误可在本步内修正，不必升级到交互式 repair。
    # 接收后（handover 已消费）只能 repair，不能再改接收者。
    record = ctx.writer()
    if record.get("state") == "recovering":
        handover = record.get("handover") or {}
        if handover.get("from") != ctx.key():
            raise writer_busy_error(record, caller=ctx.key())
        key_problem = handover_receiver_key_problem(receiver)
        if key_problem:
            raise CliError("WF_USAGE_INVALID", key_problem,
                           next_="从接收方 `enable --json` 的 facts.session_key 原样转抄"
                                 "（64 位小写十六进制），再用正确 key 重发 begin 更正")
        object_ref = handover.get("object_or_preparation") or {}
        binding = session_mod.load_binding(ctx.root, ctx.key())
        if binding:
            _require_instance_match(ctx, binding)
        if object_ref.get("kind") == "task":
            from . import tasks as tasks_mod

            task = tasks_mod.load_task(ctx.root, object_ref.get("id"))
            if task is None:
                raise CliError("WF_RECORD_INVALID", {"missing_task": object_ref.get("id")})
            if task.get("status") == "archived":
                raise CliError("WF_BINDING_MISMATCH", {"reason": "object already archived"})
        with _lock(ctx.root, hint="handover begin"):
            record = ctx.writer()
            handover = record.get("handover") or {}
            if record.get("state") != "recovering" or handover.get("from") != ctx.key():
                raise writer_busy_error(record, caller=ctx.key())
            handover = dict(handover, receiver_session_key=receiver, decision=decision)
            record["handover"] = handover
            writer_mod.save(ctx.root, record)
        projection = writer_handover_projection(record)
        attachment_fact = _receiver_attachment_fact(ctx, receiver)
        # 2026-12-04 盲审（r41 交接盲走）：接收方有附件时机制只能核"这个 key 存在"，
        # 无法核"这是你想交给的那个人"——静默放行会让错的人 accept 后真接手。
        # 给一条可核提示：唯一可靠的确认点是接收方自己的 status --short。
        warnings = ([] if attachment_fact == "present" else
                    [{"receiver_attachment": attachment_fact,
                      "note": "接收方没有附件可核（显式信封可能不落附件）：先让接收方 "
                              "status --short/enable 回显 handover_for_me，再 accept"}])
        if attachment_fact == "present":
            warnings = [{"receiver_attachment": "present",
                         "note": "机制只核到该 key 在本项目有附件，不能证明它是你想交给的那个会话："
                                 "让接收方 `status --short` 核 handover_for_me=true 再 accept；"
                                 "打错时接收前重发 begin 更正（不动代次）"}]
        stale_warning = _receiver_staleness_warning(ctx, receiver)
        if stale_warning:
            warnings = list(warnings) + [stale_warning]
        return ok(
            facts={"writer_state": "recovering", "handover": projection, "redeclared": True,
                   "receiver_attachment": attachment_fact},
            position=codes.position(scope="session"),
            next_="接收方在新会话执行 writer-handover accept；接收前可再次重发 begin 更正 key",
            warnings=warnings,
        )
    record, holder = ctx.require_held()
    object_ref = (holder.get("scope") or {}).get("object") or {}
    binding = session_mod.load_binding(ctx.root, ctx.key())
    if binding:
        _require_instance_match(ctx, binding)
    else:
        problem = handover_begin_scope_problem(None, object_ref)
        if problem:
            raise CliError("WF_BINDING_MISMATCH", problem,
                           next_="核对写权作用域：未绑定会话只能交接准备范围")
    # 接收 key 形态校验对所有对象形态统一前置（2026-12-01 F3：此前只在 task 分支内，
    # preparation 对象的首次 begin 不校验，打错的 key 直接进入 recovering 交接中间态）。
    # 放在对象核验之后、idle 拒绝之前：对象级语义出口（未保存进度/已归档）仍优先。
    key_problem = handover_receiver_key_problem(receiver)
    if key_problem:
        raise CliError("WF_USAGE_INVALID", key_problem,
                       next_="从接收方 `enable --json` 的 facts.session_key 原样转抄"
                             "（64 位小写十六进制）；确认后重跑 begin")
    # （进度前置检查已上移到持有者核验之后，见上）
    if ctx.writer().get("state") == "idle":
        raise CliError("WF_WRITER_BUSY",
                       {"reason": "handover requires a held writer", "writer_state": "idle",
                        "exits": ["先 `writer acquire` 取得写权，再重入 begin"]},
                       next_="先 `writer acquire` 后重入 writer-handover begin")
    with _lock(ctx.root, hint="handover begin"):
        ctx.require_held()
        record = ctx.writer()
        updated = writer_mod.handover_begin(
            record,
            to_session_key=receiver,
            object_ref=object_ref,
            decision=decision,
        )
        writer_mod.save(ctx.root, updated)
    attachment_fact = _receiver_attachment_fact(ctx, receiver)
    # 2026-12-04 盲审（r45 交接盲走）：首次 begin 也要给这条可核提示——机制只能核到
    # “该 key 在本项目有附件”，不能证明它是你想交给的那个会话；静默放行会让错的人接手。
    warnings = ([{"receiver_attachment": "present",
                  "note": "机制只核到该 key 在本项目有附件，不能证明它是你想交给的那个会话："
                          "让接收方 `status --short` 核 handover_for_me=true 再 accept；"
                          "打错时接收前重发 begin 更正（不动代次）"}]
                if attachment_fact == "present"
                else [{"receiver_attachment": attachment_fact,
                       "note": "接收方没有附件可核（显式信封可能不落附件）：先让接收方 "
                               "status --short/enable 回显 handover_for_me，再 accept"}])
    stale_warning = _receiver_staleness_warning(ctx, receiver)
    if stale_warning:
        warnings = list(warnings) + [stale_warning]
    return ok(
        facts={"writer_state": updated.get("state"), "handover": updated.get("handover"),
               "receiver_attachment": attachment_fact},
        position=codes.position(scope="session"),
        next_="接收会话在新会话执行 writer-handover accept；接收前 key 打错可由发起方重发 begin 更正，"
              "接收后按 `wf repair` 恢复",
        warnings=warnings,
    )


def _accept_binding_state(ctx, key, object_ref, binding):
    """交接接收后的绑定/附件/运行态（唯一实现）：与首次 `bind` 同形。

    只写 `session-bindings/<key>.json` 会让自动身份模式下的接收方**拿不到 instance_id**：
    附件仍缺 `instance_expected`，下一条写命令被 `_require_instance_match` 以
    `WF_IDENTITY_UNRESOLVED` 拒绝，而 `enable --new-session`/显式信封/`writer release`
    都被同一门禁挡住——接收方持权却无法写、也无法释放（实测：接收方持权后第一条写命令被同一门禁拒绝）。
    """
    session_mod.save_binding(ctx.root, key, binding)
    instance_id = binding.get("instance_id")
    _sync_attachment_instance(ctx, key, instance_id)
    session_mod.update_runtime(
        ctx.root,
        key,
        binding_digest=records.plain_digest(binding),
        instance_id=instance_id,
        object=object_ref,
        current_task=_runtime_current_task(ctx, object_ref.get("kind"), object_ref.get("id")),
        cursor=None,
    )
    return binding


def _handover_accept(ctx):
    key = ctx.key()
    session = ctx.session()
    code, profile_facts = session_mod.check_platforms(ctx.platforms(), session)
    if code:
        raise CliError(code, profile_facts)
    with _lock(ctx.root, hint="handover accept"):
        record = ctx.writer()
        if record.get("state") != "recovering":
            # accept 的 activation 检查统一由 dispatch 的 `_needs_activation` 承担（单一判定），
            # 这里不再调用 `require_activation`。
            if record.get("state") == "idle":
                # idle/无 handover 不是"写者忙"：码要和事实一致（终审盲走 H3）。
                raise CliError("WF_BINDING_MISMATCH",
                               {"reason": "no pending handover", "writer_state": "idle",
                                "holder": record.get("holder"),
                                "exits": ["核对发起方是否已 `begin`（被 cancel 后要重新发起）",
                                          "写者记录异常时按 `wf repair` 核对旧写者"]},
                               next_="当前没有待接收的交接：让发起方重新 begin，或确认是否已被 cancel")
            raise CliError("WF_WRITER_BUSY",
                           {"writer_state": record.get("state"), "holder": record.get("holder"),
                            "exits": ["交接只能从 recovering 状态接收",
                                      "核对发起方是否已执行 `wf writer-handover begin`",
                                      "写者记录异常时按 `wf repair` 核对旧写者"]},
                           next_="当前无待接收的交接：核对 begin 是否完成，或按 `wf repair` 核对写者记录")
        handover = record.get("handover") or {}
        if handover.get("receiver_session_key") != key:
            raise CliError(
                "WF_BINDING_MISMATCH",
                {"reason": "not the declared receiver", "handover": handover},
                next_="用 `handover.receiver_session_key` 声明的会话接收；接收前 key 打错由发起方"
                      "重发 begin 更正，接收后按 `wf repair` 恢复写者记录")
        object_ref = handover.get("object_or_preparation") or {}
        binding = session_mod.load_binding(ctx.root, key)
        if binding:
            # 接收入口同样核实例标识与能力状态（统一实现，不在个别入口补检查）
            _require_instance_match(ctx, binding)
        if binding and (binding.get("object") or {}).get("id") not in (None, object_ref.get("id")):
            raise CliError(
                "WF_BINDING_MISMATCH",
                {"binding": binding.get("object"), "handover": object_ref},
                next_="本会话已绑定另一对象：用未绑定的新会话接收，或完成/放弃当前对象后按交接范围内对象接续")
        # 接收方也要核真实工作区：外来未处置 WIP 不得随交接一并接收（设计稿 §4.4）。
        # preparation 对象不在任务/实例工作区语义内，不套该门禁。
        updated = writer_mod.handover_accept(
            record,
            session_key=key,
            scope={"object": object_ref, "preparation": None},
            # session-flow 的「补检查点」：交接后写权属于新会话，检查点必须记录这次接收
            # （原实现传 None，status/占用提示里的 checkpoint 被抹掉——2026-11-28 独立复审 F3.1）。
            checkpoint={"step": "handover-accepted", "at": records.now_str(),
                        "from": handover.get("from"), "object": object_ref.get("id")},
            # 接收同样是一次授予：不落存活事实，接收方崩溃后探测不可判、只能人工 repair
            # （2026-12-01 r1 审查：acquire 已登记、交接接收漏了这一步）。
            process_fact=writer_mod.process_fact(),
        )
        writer_mod.save(ctx.root, updated)
        if not binding and handover_accept_creates_binding(object_ref):
            accepted_binding = {
                "schema_version": 1,
                "id": key,
                "revision": 0,
                "created_at": records.now_str(),
                "updated_at": records.now_str(),
                "write_mark": None,
                "action": None,
                "identity": {"provider": session["provider"], "value": session["identity"]},
                "instance_id": session.get("instance_id") or session_mod.new_instance_id(),
                "object": object_ref,
                "bound_at": records.now_str(),
            }
            _accept_binding_state(ctx, key, object_ref, accepted_binding)
    kind = (object_ref or {}).get("kind")
    if kind == "preparation":
        workflow_id = object_ref.get("id")
        return ok(
            facts={"generation": updated.get("generation"), "object": object_ref},
            position=codes.position(scope="maintenance"),
            next_=f"在本会话重跑 `definition prepare --id {workflow_id}` 接续准备"
                  "（准备记录转属本会话后 `run create` 才可用）",
        )
    # 2026-12-04 盲审 K9：交接决定（含人的原话）随 accept 写进**对象记录**，不再只活在
    # `writer.handover`（那里 accept 后就会被消费清空，事后无法审计谁把对象交给了谁）。
    if kind == "task":
        from . import tasks as tasks_mod

        _task_obj = tasks_mod.load_task(ctx.root, str(object_ref.get("id") or ""))
        if isinstance(_task_obj, dict):
            _decisions = list(((_task_obj.get("handoff") or {}).get("decisions")) or [])
            _decisions.append({"kind": "handover-accepted",
                               "at": records.now_str(),
                               "from": (handover or {}).get("from"),
                               "to": key,
                               "object": object_ref,
                               "invalidated_generation": (handover or {}).get("invalidated_generation"),
                               "decision": (handover or {}).get("decision") or []})
            _handoff = dict(_task_obj.get("handoff") or {})
            _handoff["decisions"] = _decisions
            _task_obj["handoff"] = _handoff
            _dir = tasks_mod.task_dir(ctx.root, str(object_ref.get("id")))
            if _dir:
                tasks_mod.save_task(ctx.root, _dir, _task_obj)
    accepted_binding = session_mod.load_binding(ctx.root, key) or {}
    return ok(
        # instance_id 随回显缓存（remember_envelope）：显式信封接收方没有附件，
        # 不带这个事实时 accept 之后的第一条写命令会撞 WF_IDENTITY_UNRESOLVED
        # （2026-12-03 交接盲走实测：接收方要手工从 binding 读值再重放）。
        facts={"generation": updated.get("generation"), "object": object_ref,
               "instance_id": accepted_binding.get("instance_id")},
        position=codes.position(scope=kind, task_id=object_ref.get("id")),
        next_="按原对象记录继续：对象若处于暂停态，先 `task-resume` 再推进（直接 task-check 会被暂停态挡回）",
    )


# --------------------------------------------------------------------------
# 人的决定输入
# --------------------------------------------------------------------------

# 决定文件的必填键（唯一事实源，2026-11-21 从 _load_decision 局部元组上升为模块常量）：
# 预检、草稿生成（archive --draft）与帮助断言共用；测试不再 import 私有函数或抄清单。
DECISION_FIELDS = ("source", "at", "subject", "object_digest", "choice", "reason")


_ACTIVE_ROOT = None


def resolve_input_path(path):
    """读入用的相对路径解析（2026-12-04 盲审 F2）：`.wf/` 开头按项目根，其余按 CWD。

    写端（`--out`）已经按「`.wf/` 前缀是项目根」落盘；读端如果仍按 CWD，就在非项目根的
    目录里读不回机制自己刚写出的文件（`session-flow` 明确支持其他 cwd 用脚本绝对路径）。
    项目根以本次进程的上下文为准；解析结果不存在而 CWD 下的同名文件存在时沿用旧行为，
    读不到时报出的仍是项目根口径的路径，便于一眼看出该写在哪。
    """
    if not path or os.path.isabs(path):
        return path
    if os.path.normpath(path).split(os.sep)[0] != ".wf":
        return path
    root = _ACTIVE_ROOT or os.environ.get("WF_PROJECT_ROOT")
    if not root:
        return path
    candidate = os.path.join(root, path)
    if os.path.exists(candidate) or not os.path.exists(path):
        return candidate
    return path


def _load_decision(path, require_human=True, fields=None):
    path = resolve_input_path(path)
    try:
        data = records.load_json(path)
    except records.RecordInvalid as exc:
        raise CliError("WF_RECORD_INVALID", {"reason": f"decision file invalid: {exc}", "path": path})
    except OSError as exc:
        raise CliError("WF_RECORD_INVALID",
                       {"reason": f"decision unreadable: {exc}", "path": path,
                        "exits": ["核对 --decision 的路径与权限；缺文件时先用对应命令的 --draft 生成骨架"]})
    if data is None:
        raise CliError("WF_RECORD_INVALID",
                       {"reason": "decision file missing", "path": path,
                        "exits": ["核对 --decision 的路径；缺文件时先用对应命令的 --draft 生成骨架"]})
    return _validate_decisions(data, require_human=require_human, fields=fields)


def _validate_decisions(data, require_human=True, fields=None):
    items = data if isinstance(data, list) else [data]
    decisions = []
    for item in items:
        if not isinstance(item, dict):
            raise CliError("WF_RECORD_INVALID", {"reason": "decision must be an object or array of objects"})
        required_fields = tuple(fields) if fields is not None else DECISION_FIELDS
        missing = [key for key in required_fields if key not in item]
        if missing:
            raise CliError("WF_RECORD_INVALID", {
                "reason": "decision missing fields", "missing": missing,
                "field_notes": {"at": f"人答复时刻（ISO8601）；无法确知时写当前时刻 {records.now_str()}",
                                "artifacts": "批准类必填：{路径: 摘要}，取 task-approve --draft 的预填值；"
                                             "缺或与当前产物不符都会被拒（expected_artifacts 为准）",
                                "object_digest": "按决定语义填写（task-approve 必填：用 `--draft --out` 预填；"
                                                 "缺/不等即 WF_APPROVAL_MISSING。"
                                                 "archive 可省略（该字段不被消费）；stop 仍要求字段存在）"},
                "required_fields": list(required_fields),
            })
        if not item.get("choice"):
            raise CliError("WF_RECORD_INVALID", {"reason": "decision choice is empty"})
        # 值形态校验（2026-11-21 五轮审查 P2-11）：占位文案照抄进记录会污染时间排序与摘要比对。
        at_value = str(item.get("at") or "")
        if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$", at_value):
            raise CliError("WF_RECORD_INVALID", {
                "reason": "decision at must be ISO8601 (YYYY-MM-DDTHH:MM:SS…)",
                "value": at_value[:80],
                "exits": [f"写人答复时刻；无法确知时写当前时刻 {records.now_str()}"]})
        digest_value = str(item.get("object_digest") or "")
        # run 作用域的决定允许 `run:<id>`（机制稿 §7.3 / runs._decision_bound_to_run）；
        # 其余命令仍按各自语义比对，接受形态不等于接受该命令的语义。
        if digest_value and not (re.match(r"^sha256:[0-9a-f]{64}$", digest_value)
                                 or re.match(r"^run:[A-Za-z0-9][A-Za-z0-9._-]{0,127}$", digest_value)):
            raise CliError("WF_RECORD_INVALID", {
                "reason": "decision object_digest must be 'sha256:' + 64 hex chars, 'run:<run-id>', or empty when the command allows",
                "value": digest_value[:80],
                "exits": ["按决定语义填写：approve=PRD 摘要（错误回显 expected_prd_digest）",
                          "run advance 可用 object_digest=run:<本实例 id> 绑定实例",
                          "archive/stop 可留空"]})
        if not str(item.get("reason") or "").strip():
            raise CliError("WF_RECORD_INVALID", {"reason": "decision reason is empty",
                                                 "exits": ["写明为什么这样处置（人可读的理由）"]})
        # 十轮审查 P2-3：草稿占位（TODO 前缀）不得照抄进决定——
        # "人已了解结果与未核实项 / 为什么这样处置"正是决定存在的理由，占位句不算人签字。
        todo_fields = [key for key in DECISION_FIELDS
                       if str(item.get(key) or "").strip().startswith("TODO")]
        if todo_fields:
            raise CliError("WF_RECORD_INVALID",
                           {"reason": "decision still carries draft placeholders (TODO)",
                            "todo_fields": todo_fields,
                            "exits": ["把 TODO 占位逐项替换为人的真实表述后重试",
                                      "来源写 human:<来源>；理由/结论写人可读的原文"]})
        source_value = str(item.get("source") or "").strip()
        if require_human and not source_value.lower().startswith("human"):
            raise CliError("WF_RECORD_INVALID",
                           {"reason": "decision source must be human:<来源>",
                            "source": source_value,
                            "exits": ["由人给出 source=human:<来源>；不要写 model/ai 等非人来源",
                                      "人的决定内容可由 AI 转录，但来源必须是人的署名"]},
                           next_="把 source 改成 human:<来源>（人给出）后重跑")
        decisions.append(item)
    return decisions




def _decisions_from_draft(path, quote, task_id=None, source=None):
    """按 `--draft` 的条目生成决定：来源写 human:quote、at 取当前、reason 取人的原话。

    摘要/路径/choice 原样转录，避免手抄 64 位摘要；草稿里的 TODO 主题按任务重写。
    """
    path = resolve_input_path(path)
    if not os.path.exists(path):
        # 缺失与"内容不是列表"分开归因（2026-12-03 盲审 P1）：`load_json` 对不存在的文件返回
        # None，若只报"must contain a non-empty decision list"，AI 会去改草稿内容而不是改路径
        # ——真实原因（草稿写到了别处/相对路径解析根不同）被掩盖成格式问题，白跑一轮。
        raise CliError("WF_RECORD_INVALID", {
            "reason": f"draft file not found: {path}",
            "path": path,
            "hint": "按 `--draft --out` 回显的 facts.path 取草稿确切落点；`--out` 的相对路径以 `.wf/` "
                    "开头的落在项目根、其余落在任务目录，而 `--from-draft` 按进程 CWD 解析——"
                    "对不上时把同一个绝对路径交给两端"})
    try:
        data = records.load_json(path)
    except records.RecordInvalid as exc:
        raise CliError("WF_RECORD_INVALID", {"reason": f"draft file invalid: {exc}", "path": path})
    except OSError as exc:
        raise CliError("WF_RECORD_INVALID", {"reason": f"draft unreadable: {exc}", "path": path})
    if isinstance(data, dict):
        data = ((data.get("facts") or {}).get("draft")
                or data.get("draft") or data.get("entries"))
    if not isinstance(data, list) or not data:
        raise CliError("WF_RECORD_INVALID", {"reason": "draft must contain a non-empty decision list",
                                             "path": path})
    if not source or not str(source).lower().startswith("human"):
        raise CliError("WF_RECORD_INVALID",
                       {"reason": "--from-draft requires --source human:<来源>（谁批准/授权）",
                        "exits": ["把批准/授权人的身份写进 --source human:<来源>；--quote 只放原话"]})
    out = []
    for item in data:
        if not isinstance(item, dict):
            raise CliError("WF_RECORD_INVALID", {"reason": "draft entry must be an object",
                                                 "entry": item})
        copy = dict(item)
        copy["source"] = str(source)
        copy["at"] = records.now_str()
        copy["reason"] = quote
        if str(copy.get("subject") or "").strip().startswith("TODO") and task_id:
            copy["subject"] = f"finish {task_id}"
        out.append(copy)
    return _validate_decisions(out, require_human=True)

def _irreversible_projection(root, task):
    """本次拟提交会触发的 K6 不可逆确认与缺口（与归档门禁同源，预览/草稿共用）。

    十轮审查 P1-1：输入集合与归档守卫一致——守卫核的是 `grant_paths`（提交授权路径）
    的规则文件命中与未提交删除；预览尚无决定文件时按"待提交路径 ∪ 已登记提交授权"
    投影同一集合（repo_rule_paths / _deleted_paths 同一实现，不另写口径）。
    计算失败显式标 unavailable（不与"确实没有"混同，§1.5 降级可见）。
    """
    from . import authorize as authorize_mod
    from . import tasks as tasks_mod

    unavailable = []
    try:
        _pending = tasks_mod.pending_delivery_paths(
            type("C", (), {"root": str(root)})(), task) or []
        grant_paths = sorted(set(_pending) | set(tasks_mod.commit_grant_paths(task) or []))
    except Exception as exc:  # noqa: BLE001 — 只读投影失败不阻断预览，但必须可见
        return {"repo_rule_files": [], "deleted_paths": [], "missing_authorizations": [],
                "unavailable": f"拟提交路径不可得：{exc}",
                "exits": ["先跑 `status`/`stop --preview` 的 buckets 确认交付面后重试"]}
    rule_hits, deleted = [], []
    try:
        # 真上下文（十一轮 a P1-1 附带）：不传 None——helper 现在恰好不读 ctx，
        # 一旦读取会被外层 except 折成"不可得"预览静默降级。
        rule_hits = authorize_mod.repo_rule_paths(
            type("C", (), {"root": str(root)})(), grant_paths)
    except Exception as exc:  # noqa: BLE001
        unavailable.append(f"规则文件命中不可得：{exc}")
    try:
        deleted = tasks_mod._deleted_paths_in_scope(str(root), grant_paths)
    except Exception as exc:  # noqa: BLE001
        unavailable.append(f"删除路径不可得：{exc}")
    missing = []
    task_dir = tasks_mod.task_dir(str(root), task.get("id"))
    if rule_hits:
        covered, uncovered = authorize_mod.covers(task_dir, "repo_rules", rule_hits, root=str(root))
        if not covered:
            missing.append({"action": "repo_rules", "paths": uncovered,
                            "exits": ["把人的确认写成文件（choice=repo_rules + paths + quote/by/source），"
                                      "经 `wf authorize record --task <id> --file <文件>` 登记后重入"]})
    if deleted:
        covered, uncovered = authorize_mod.covers(task_dir, "delete", deleted, root=str(root))
        if not covered:
            missing.append({"action": "delete", "paths": uncovered,
                            "exits": ["删除须在删除前确认：`authorize record` 一条 choice=delete"
                                      "（paths 覆盖被删路径，绑定被删内容）"]})
    payload = {"repo_rule_files": rule_hits, "deleted_paths": deleted,
               "missing_authorizations": missing}
    if unavailable:
        payload["unavailable"] = "; ".join(unavailable)
    # 三轮二审：单 reviewer 留痕降级随收工预览上抛——人判点必须看到"这轮是接受过
    # 残余风险的单 reviewer 审查"，不能只看 verdict=pass（与放行清单 unknown_acceptances 同型）。
    try:
        _result = ((task.get("reviews") or {}).get("result") or {})
        if (_result.get("verdict") in ("pass", "fail")
                and (_result.get("facts") or {}).get("degraded") == "single-provider"):
            payload["review_degraded"] = {
                "kind": "single-provider",
                "accepted": (_result.get("facts") or {}).get("single_reviewer_accepted"),
                "note": "本轮审查为人签残余风险接受的单 reviewer 留痕降级（非两异种 reviewer）",
            }
    except Exception:   # noqa: BLE001 — 投影失败不阻断预览
        pass
    return payload


def cmd_stop(ctx, args):
    path = args.value("--decision")
    if args.flag("--draft"):
        # 十六轮批V：收工决定草稿——commit 条目的 subject 预填待提交路径，
        # choice/reason 由人定（TODO 占位，照抄会被预检拒）；不要求写权，只读绑定。
        import os as _os

        binding = session_mod.load_binding(ctx.root, ctx.key())
        object_ref = (binding or {}).get("object") or {}
        if object_ref.get("kind") != "task":
            # 实例绑定会话的正确出口与 `stop_work` 主路径同口径（六轮复核 A5）：
            # 停止/收工不作用于实例；实例内暂停用 task-pause，实例整体用 run pause/terminate。
            raise CliError("WF_BINDING_MISMATCH",
                           {"reason": ("本会话没有绑定对象" if not object_ref else "实例对象不用 stop 收工"),
                            "bound": object_ref},
                           next_=("先选择对象：`bind --task <id>`（既有）或 `task-new`（新建）；"
                                  "没有绑定就没有可收工的对象" if not object_ref else
                                  "实例内任务用 task-pause 保存暂停；实例整体用 run pause（可 run resume）"
                                  "或 run terminate"))
        from . import tasks as _tasks_mod

        task = _tasks_mod.load_task(ctx.root, object_ref.get("id"))
        if task is None:
            raise CliError("WF_RECORD_INVALID", {"missing_task": object_ref.get("id")})
        pending_all = _tasks_mod.pending_delivery_paths(
            type("C", (), {"root": ctx.root})(), task) or []
        # 预填面与 `--commit` 的归属门禁同口径（2026-11-28 人裁 §29）：只列本任务 e 桶里
        # 仍未提交的路径；交付面里落在 c 桶的（策展/baseline 等）不进 draft，避免"照抄必被拒"。
        from . import scope as _scope_mod

        try:
            _classified = _scope_mod.classify_candidates(
                ctx.root, task, receipts=_tasks_mod.task_receipts(ctx.root))
        except Exception as exc:  # noqa: BLE001 — 分类失败不得静默退回全量（设计稿 §1.5）
            raise CliError("WF_SCOPE_UNRESOLVED", {
                "reason": "draft classification failed; refusing to prefill the unfiltered set",
                "error": str(exc)[:300],
                "exits": ["先修复工作区/记录后重取草稿", "或按 `wf help stop` 手写决定"]})
        _e = set(_classified.get("buckets", {}).get("e") or [])
        pending = [path for path in pending_all if path in _e]
        if not pending and _e:
            pending = sorted(_e)
        entry = {"source": "TODO human:<来源>", "at": records.now_str(),
                 "subject": pending or [],   # 形状与 stop 契约一致：路径数组（不是自由文本）
                 "object_digest": "", "choice": "TODO（人选一个：commit|keep|reverse|transfer）",
                 "reason": "TODO（人填写：为什么这样处置）"}
        draft = [entry]
        if pending:
            # commit 去向需要**第二条**独立授权（decisions[1:] 的 commit_grant）；
            # 只给一条会让照抄草稿的人必被 WF_COMMIT_NOT_AUTHORIZED 拒。
            draft.append({"source": "TODO human:<来源>", "at": records.now_str(),
                          "subject": list(pending), "object_digest": "",
                          "choice": "commit",
                          "reason": "TODO（仅当收工选择为 commit 时保留：逐路径提交授权）"})
        out = args.value("--out")
        written = None
        if out:
            written = _tasks_mod.write_draft_checked(
                ctx, task.get("id"), out, draft, force=args.flag("--force"))
        facts = {"draft": draft,
                 "note": "草稿只读；第一条是收工选择，choice=commit 时其后每条是提交授权；"
                         "照抄 TODO 会被预检拒绝，非 commit 去向可删掉授权条目",
                 "pilot_sampling_pending": None}
        if written:
            facts["path"] = written
            facts["written"] = written
            next_ = f"草稿已写到 {written}；按人的明确答复填写后，去掉 --draft 重跑"
        else:
            next_ = "草稿只打印不落盘；人确认后把内容写成决定文件，去掉 --draft 重跑；要直接落盘用 --out <路径>"
        return ok(facts=facts,
                  position=codes.position(scope="task", phase=task.get("phase"),
                                         task_id=task.get("id")),
                  next_=next_)
    if args.flag("--preview"):
        # 只读预览（设计稿 §4.4）：**免决定**——预览与决定的顺序是"先看再定"，
        # 对齐 archive --draft 的只读语义（在 _load_decision 之前返回，不写任何记录、
        # 不要求写权）。带了 --decision 时一并显示拟用处置；不带则 choice 为 null。
        choice = None
        if path:
            decisions = _load_decision(path)
            _choices = [item.get("choice") for item in decisions]
            if not _choices:
                raise CliError("WF_RECORD_INVALID", {"reason": "收工决定文件为空，需要一条 choice",
                                                        "choices": [],
                                                        "accepted": list(decisions_mod.domain("stop_choice"))})
            if not decisions_mod.accepts("stop_choice", _choices[0]):
                raise CliError("WF_RECORD_INVALID", {"choices": _choices, "reason": "收工选择必须是 commit/keep/reverse/transfer"})
            choice = _choices[0]
        from . import scope as scope_mod

        binding = session_mod.load_binding(ctx.root, ctx.key())
        object_ref = (binding or {}).get("object") or {}
        if object_ref.get("kind") != "task":
            # 与 `stop --draft` / `stop_work` 主路径同口径（三轮审查 b-2）
            raise CliError("WF_BINDING_MISMATCH",
                           {"reason": ("本会话没有绑定对象" if not object_ref else "实例对象不用 stop 收工"),
                            "bound": object_ref},
                           next_=("先选择对象：`bind --task <id>`（既有）或 `task-new`（新建）；"
                                  "没有绑定就没有可收工的对象" if not object_ref else
                                  "实例内任务用 task-pause 保存暂停；实例整体用 run pause（可 run resume）"
                                  "或 run terminate"))
        from . import tasks as tasks_mod

        task = tasks_mod.load_task(ctx.root, object_ref.get("id"))
        if task is None:
            raise CliError("WF_RECORD_INVALID", {"missing_task": object_ref.get("id")})
        classified = scope_mod.classify_candidates(ctx.root, task)
        _buckets = dict(classified.get("buckets") or {})
        _installed = scope_mod.installed_asset_paths(ctx.root)
        _b_all = list(_buckets.get("b") or [])
        _b_visible = [path for path in _b_all if path not in _installed]
        _buckets["b"] = _b_visible
        _buckets["b_omitted"] = len(_b_all) - len(_b_visible)
        facts = {
            "task": {"id": task.get("id"), "phase": task.get("phase"), "title": task.get("title")},
            "choice": choice,
            "buckets": _buckets,
            "uncommitted": sorted(scope_mod.uncommitted_paths(ctx.root)),
            "note": "预览只读；本次未写入任何记录",
        }
        # P1-1（九轮）：不可逆确认投影——提交会触发哪类 K6 确认、缺哪条 record，
        # 在"先看后定"的决策位就要给（不要等 archive 拒绝时才暴露）。
        facts["irreversible"] = _irreversible_projection(ctx.root, task)
        # b-1（九轮，事实不阻断）：开工前已存在的交付路径——归属要人确认
        if classified.get("preexisting_in_scope"):
            facts["preexisting_in_scope"] = classified["preexisting_in_scope"]
        # §0.2 试点期抽样提示（2026-11-21 降档为建议，不阻断；无 picks 时附注）
        from . import sampling as sampling_mod

        if not sampling_mod.selection(task)["picks"]:
            facts["pilot_sampling_pending"] = True
        return ok(facts=facts, position=codes.position(scope="task", phase=task.get("phase"),
                                                       task_id=task.get("id")),
                  next_="按预览结果选定处置后写决定文件，去掉 --preview 重跑"
                        + ("；" + sampling_mod.PILOT_HINT
                           if facts.get("pilot_sampling_pending") else ""))
    if not path:
        raise CliError("WF_USAGE_INVALID", {"reason": "stop requires --decision <path>"})
    decisions = _load_decision(path)
    choices = [item.get("choice") for item in decisions]
    if not choices:
        # 空决定文件是业务输入错误，不能走到 IndexError/退出 70（第二十五轮复审外部 2）
        raise CliError("WF_RECORD_INVALID", {"reason": "收工决定文件为空，需要一条 choice",
                                                "choices": [],
                                                "accepted": list(decisions_mod.domain("stop_choice"))})
    if not decisions_mod.accepts("stop_choice", choices[0]):
        raise CliError("WF_RECORD_INVALID", {"choices": choices, "reason": "收工选择必须是 commit/keep/reverse/transfer"})
    from . import tasks as tasks_mod

    return tasks_mod.stop_work(ctx, decisions, choices[0])


def cmd_ready(ctx, args):
    """就绪视图（设计稿 §5.6 / §5.1）：无绑定新会话按创建时间给出最早就绪建议。

    只读：不写任何判定字段。每个活动/暂停任务给出 eligible（独立接续资格）、
    ready（能否直接开工）与 blockers；suggested 取 ready 中创建时间最早的一个。
    """
    from . import tasks as tasks_mod

    from . import runs as runs_mod

    entries = []
    run_of = {}
    unreadable_runs = []
    run_records = []
    for record, path in runs_mod.iter_runs(ctx.root):
        if not isinstance(record, dict):
            unreadable_runs.append(os.path.relpath(path, str(ctx.root)).replace(os.sep, "/"))
            continue
        run_records.append(record)
    _ready_record, _ = writer_snapshot(ctx.root)
    _ready_handover = writer_handover_projection(_ready_record)
    for _path, task in tasks_mod.iter_tasks(ctx.root):
        if task.get("status") == "archived":
            continue
        if task.get("run_id"):
            run_of[task.get("id")] = task.get("run_id")
        blockers = []
        try:
            _eligible_task_bind(ctx, task)
        except CliError as exc:
            blockers.append(exc.code)
            # 实例轴上的细分事实：`WF_BINDING_MISMATCH` 同时覆盖在途实例、正常结束、
            # 无许可的异常结束，人看不出该找实例还是该走 repair（机制稿 §6.1）
            state = runs_mod.binding_state(ctx.root, task)
            if state["state"] == runs_mod.BINDING_IN_FLIGHT:
                blockers.append("run_in_flight")
            elif (state["state"] == runs_mod.BINDING_NONE
                  and (exc.facts or {}).get("reason")
                  == "task belongs to an in-flight run via rework sequence"):
                # 受控返工 R：binding_state 看不到（无 run_id），但 §48 已拒绝 task 绑定；
                # 细分事实与实例内任务同形，人才看得出"应绑哪个实例"（R27 F5）。
                blockers.append("run_in_flight")
        if not tasks_mod._is_approved_plan(task, ctx.root):
            blockers.append("WF_APPROVAL_MISSING")
        # 「进行中且未暂停」不是可接续对象：它仍被原会话推进（设计稿 §5.6）
        if task.get("status") == "in_progress" and not (task.get("paused") or task.get("suspended")):
            blockers.append("in_progress")
        # 2026-12-04 盲审（r46 P3）：暂停是**人的休息决定**，设计稿 §5.6 明写“暂停任务不参与
        # 就绪选择”——不能让新会话按 ready 把被人搁置的活捡起来。
        if task.get("paused") or task.get("suspended"):
            blockers.append("paused")
        record = _ready_record
        # 2026-12-04 人裁：写权是诊断事实，不是就绪前置——他会话持有写权不再算阻断。

        # 交接中间态不是"就绪"：目标被交接给某个接收方时，先列 handover_pending（细节见
        # status/enable 的 writer.handover），不要让接收方按 ready 去 bind 撞零出口（终审 F1.6）。
        _handover = writer_handover_projection(record) if isinstance(record, dict) else None
        if (_handover and (record or {}).get("state") == "recovering"
                and (_handover.get("object") or {}).get("kind") == "task"
                and (_handover.get("object") or {}).get("id") == task.get("id")):
            blockers.append("handover_pending")
        entries.append({
            "id": task.get("id"),
            "title": task.get("title"),
            "status": task.get("status"),
            "phase": task.get("phase"),
            "created_at": task.get("created_at"),
            "eligible": not any(str(item).startswith("WF_") for item in blockers),
            "ready": not blockers,
            "blockers": blockers,
        })
    entries.sort(key=lambda item: (str(item.get("created_at") or ""), str(item.get("id") or "")))

    # 实例归组（机制稿 §6.1）：人要先看清「这些任务属于哪个实例、那个实例到哪一步」，
    # 才知道该绑实例还是绑普通任务。只做实例归组——**不按子仓库归组**：嵌套仓库是
    # charter T3 B2 的硬边界（触碰面、spec 与检查对象一律以本仓库工作树为界）。
    by_run = {}
    for task_id, run_id in run_of.items():
        by_run.setdefault(run_id, []).append(task_id)
    groups = []
    for record in run_records:
        run_id = record.get("id")
        groups.append({
            "run_id": run_id,
            "workflow_id": record.get("workflow_id"),
            "terminal": record.get("terminal"),
            "paused": record.get("paused"),
            "tasks": sorted(by_run.pop(run_id, [])),
        })
    for run_id in sorted(by_run):
        # 悬空的 run_id 不静默丢弃：它可能正是「记录被移动/删除」的现场
        groups.append({"run_id": run_id, "workflow_id": None, "terminal": None,
                       "paused": None, "tasks": sorted(by_run[run_id]),
                       "unknown": "run record missing or unreadable"})

    # 实例作为**可绑定候选**（`bind --run` 交付后）：人要先看到"这个实例现在能不能接"，
    # 而不只是"这个实例下有哪些任务"。资格与阻断项按 `_eligible_run_bind` 的同一判据。
    run_candidates = []
    for record in run_records:
        run_id = record.get("id")
        blockers_for_run = []
        try:
            _eligible_run_bind(ctx, run_id)
        except CliError as exc:
            blockers_for_run.append(exc.code)
        if record.get("paused"):
            blockers_for_run.append("paused")
        if (_ready_handover and _ready_record.get("state") == "recovering"
                and (_ready_handover.get("object") or {}).get("kind") == "run"
                and (_ready_handover.get("object") or {}).get("id") == run_id):
            blockers_for_run.append("handover_pending")
        run_candidates.append({
            "id": run_id,
            "workflow_id": record.get("workflow_id"),
            "terminal": record.get("terminal"),
            "paused": record.get("paused"),
            "created_at": (record.get("creation_decision") or {}).get("at"),
            "steps_settled": sorted((record.get("step_results") or {}).keys()),
            "ready": not blockers_for_run,
            "blockers": blockers_for_run,
        })
    run_candidates.sort(key=lambda item: (str(item.get("created_at") or ""), str(item.get("id") or "")))
    suggested = next((item["id"] for item in entries if item.get("ready")), None)
    suggested_run = next((item["id"] for item in run_candidates if item.get("ready")), None)
    facts = {"tasks": entries, "suggested": suggested,
             "run_candidates": run_candidates, "suggested_run": suggested_run,
             "runs": groups}
    warnings = []
    if unreadable_runs:
        warnings.append({"area": "runs", "unreadable": unreadable_runs})
    return ok(
        facts=facts,
        position=codes.position(scope="session"),
        next_=(("用 `bind --task <id>` 绑定建议任务 " + str(suggested)) if suggested else
               ("用 `bind --run <id>` 接续在途实例 " + str(suggested_run)) if suggested_run else
               "当前没有可直接接续的对象：用 `task-new` 建新对象（或 `definition prepare` → `run create` 开实例）"),
        warnings=warnings,
    )


def _files_arg_entries(files_arg):
    """多值路径的唯一切分：逗号/分号/换行，空格属于路径本身（唯一实现）。"""
    return [item.strip() for item in re.split(r"[,;\n]+", files_arg or "") if item.strip()]


def _cmd_spec_batch(ctx, args, files_arg, key, spec_mod):
    """多文件读取：按 `spec_output_codepoints` 一次加载的总量走降级阶梯（设计稿 §6.2）。"""
    from .paths import normalize

    raw = files_arg if isinstance(files_arg, list) else _files_arg_entries(files_arg)
    if not raw:
        raise CliError("WF_USAGE_INVALID", {"reason": "--files is empty"})
    relatives, metadatas = [], []
    for item in raw:
        try:
            relative = normalize(item)
        except Exception as exc:
            raise CliError("WF_PATH_INVALID", {"reason": str(exc), "path": item})
        meta = spec_mod.load_spec(ctx.root, relative)
        if meta.get("violation"):
            raise CliError("WF_PATH_INVALID", {"reason": meta["violation"], "path": relative},
                           next_="spec 只能读取项目根内、且不跨越嵌套仓库的真实文件")
        if meta["digest"] is None:
            raise CliError("WF_PATH_INVALID", {"reason": "spec file missing", "path": relative})
        relatives.append(relative)
        metadatas.append(meta)
    config_record, config_problems = config_mod().load_project_config(ctx.root, allow_missing=True)
    budget, budget_problem = config_mod().value_of(config_record, config_problems, "spec_output_codepoints")
    if budget_problem or not budget or budget <= 0:
        raise CliError("WF_RECORD_INVALID",
                       {"reason": budget_problem or "spec_output_codepoints must be a positive integer",
                        "key": "spec_output_codepoints", "file": ".wf/project-config.json"},
                       next_="修正 project-config.json 的该键（正整数）后重试")
    try:
        batch = spec_mod.batch_load_with_budget(ctx.root, relatives, budget)
    except OSError as exc:
        raise CliError("WF_PATH_INVALID", {"reason": f"unreadable: {exc}"})
    entries, sidecars, warnings = [], [], []
    for item, meta in zip(batch["files"], metadatas):
        entry = {"path": item["path"], "codepoints": item["codepoints"],
                 "complete": item["complete"], "over_budget": item["over_budget"],
                 "truncated": item["truncated"], "digest": item["digest"],
                 "metadata": meta["metadata"]}
        if item["complete"]:
            entry["content"] = item["text"]
            sidecars.append(spec_mod.record_read(
                ctx.root, key, item["path"], complete=True,
                deliver_codepoints=item["codepoints"], budget=budget,
                digest=item["digest"]))
            if item["over_budget"]:
                warnings.append({"path": item["path"], "note": "超预算完整读取",
                                 "codepoints": item["codepoints"], "budget": budget})
        else:
            entry["reminder"] = item["reminder"]
            warnings.append({"path": item["path"], "note": "预算降级：短提醒，未完整读取",
                             "codepoints": item["codepoints"], "budget": budget})
        if meta["problems"]:
            warnings.append({"path": item["path"], "note": "metadata not parseable",
                             "problems": meta["problems"]})
        entries.append(entry)
    next_text = ("预算已满：其余文件只有索引/短提醒；依赖前用 `spec --file <path>` 逐个读全，"
                 "或缩小本次策展范围" if batch["truncated"]
                 else "按正文执行；Check 期会核对读取记录与版本")
    payload = ok(
        facts={"files": entries, "budget": budget,
               "total_codepoints": batch["total_codepoints"],
               "over_budget": batch["over_budget"],
               "truncated": batch["truncated"], "loaded": batch["loaded"],
               "sidecar": sidecars},
        position=codes.position(scope="session"),
        next_=next_text,
        warnings=warnings,
    )
    if not ctx.json_output:
        for entry in entries:
            if entry["complete"]:
                sys.stdout.write(entry["content"])
                if not entry["content"].endswith("\n"):
                    sys.stdout.write("\n")
                sys.stdout.write(f"{entry['path']}  {entry['digest']}  codepoints={entry['codepoints']}"
                                 f"{'  超预算完整读取' if entry['over_budget'] else ''}\n")
                sys.stderr.write("")
            else:
                sys.stdout.write(f"{entry['path']}  {entry['digest']}  codepoints={entry['codepoints']}"
                                 f"  预算降级短提醒：{entry['reminder']}\n")
        payload["__rendered__"] = True
    return payload


def cmd_spec(ctx, args):
    path = args.value("--file")
    files_arg = args.value("--files")
    files_from = args.value("--files-from")
    given = [name for name, value in (("--file", path), ("--files", files_arg),
                                      ("--files-from", files_from)) if value]
    if len(given) > 1:
        raise CliError("WF_USAGE_INVALID", {"reason": f"spec accepts one of {given}, not several",
                                            "given": given})
    if not given:
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "spec requires --file <RepoPath>, --files <a,b,...> or --files-from <清单文件>",
                        "exits": ["路径含空格/逗号时把逐行路径写进清单文件，用 --files-from 传入"]})
    key = ctx.key()
    from . import spec as spec_mod
    if files_from:
        list_path = files_from if os.path.isabs(files_from) else join(ctx.root, files_from)
        try:
            with open(list_path, "r", encoding="utf-8") as handle:
                files_arg = [line.strip() for line in handle.read().splitlines() if line.strip()]
        except OSError as exc:
            raise CliError("WF_PATH_INVALID", {"reason": f"file list unreadable: {exc}",
                                               "path": files_from,
                                               "exits": ["清单文件用一行一个仓库相对路径；空行忽略"]})
    if files_arg:
        return _cmd_spec_batch(ctx, args, files_arg, key, spec_mod)

    try:
        from .paths import normalize

        relative = normalize(path)
    except Exception as exc:
        raise CliError("WF_PATH_INVALID", {"reason": str(exc), "path": path})
    loaded_meta = spec_mod.load_spec(ctx.root, relative)
    if loaded_meta.get("violation"):
        raise CliError("WF_PATH_INVALID",
                       {"reason": loaded_meta["violation"], "path": relative},
                       next_="spec 只能读取项目根内、且不跨越嵌套仓库的真实文件")
    if loaded_meta["digest"] is None:
        raise CliError("WF_PATH_INVALID", {"reason": "spec file missing", "path": relative})
    config_record, config_problems = config_mod().load_project_config(ctx.root, allow_missing=True)
    budget, budget_problem = config_mod().value_of(config_record, config_problems, "spec_output_codepoints")
    if budget_problem or not budget or budget <= 0:  # 0 也是非法（正整数键）
        # 配置错误不是"能力未交付"：用记录/配置类原因码，避免误导到"等轮次交付"
        raise CliError("WF_RECORD_INVALID",
                       {"reason": budget_problem or "spec_output_codepoints must be a positive integer",
                        "key": "spec_output_codepoints", "file": ".wf/project-config.json"},
                       next_="修正 project-config.json 的该键（正整数）后重试")
    try:
        loaded = spec_mod.load_one_with_budget(ctx.root, relative, budget)
    except OSError as exc:
        raise CliError("WF_PATH_INVALID", {"reason": f"unreadable: {exc}", "path": relative})
    sidecar = spec_mod.record_read(
        ctx.root, key, relative,
        complete=True,
        deliver_codepoints=loaded["codepoints"],
        budget=budget,
        digest=loaded["digest"],
    )
    warnings = []
    if loaded["over_budget"]:
        warnings.append({"path": relative, "note": "超预算完整读取", "codepoints": loaded["codepoints"],
                         "budget": budget})
    if loaded_meta["problems"]:
        warnings.append({"path": relative, "note": "metadata not parseable", "problems": loaded_meta["problems"]})
    payload = ok(
        facts={
            "path": relative,
            "digest": loaded["digest"],
            "codepoints": loaded["codepoints"],
            "budget": budget,
            "complete": True,
            "metadata": loaded_meta["metadata"],
            # 正文两路都交付：读取留痕记「完整读取」就必须真的把正文交出去，
            # 不能只给摘要却留下成功读取事实（设计稿 §6.2 读取留痕）
            "content": loaded["text"],
            "sidecar": sidecar,
        },
        position=codes.position(scope="session"),
        next_="按正文执行；Check 期会核对读取记录与版本",
        warnings=warnings,
    )
    if not ctx.json_output:
        sys.stdout.write(loaded["text"])
        if not loaded["text"].endswith("\n"):
            sys.stdout.write("\n")
        sys.stderr.write(
            f"{relative}  {loaded_meta['digest']}  codepoints={loaded['codepoints']}"
            f"{'  超预算完整读取' if loaded['over_budget'] else ''}\n"
        )
        payload["__rendered__"] = True
    return payload


def config_mod():
    from . import config as config_mod

    return config_mod


# `definition` 与 `run` 的子动作均由 runs.py 承接；不可用分支由对应 handler 抛 `WF_CAPABILITY_UNAVAILABLE`
SUBACTIONS = {
    "definition": ("prepare", "validate"),
    "run": ("create", "advance", "pause", "resume", "locate", "terminate", "finish"),
}


def _runs_command(prefix):
    """`definition <子动作>` 的分派：子动作取自位置参数，处理器固定在该模块里。"""

    def handler(ctx, args):
        from . import runs as runs_mod

        sub = (args.positional() or [None])[0]
        if sub not in SUBACTIONS[prefix]:
            raise CliError("WF_USAGE_INVALID",
                           {"reason": f"{prefix} requires a subaction: "
                                      f"{'|'.join(SUBACTIONS[prefix])}", "got": sub,
                            "known": list(SUBACTIONS[prefix]),
                            "exits": [f"按 `wf help {prefix}` 选一个子动作后重试"]})
        return getattr(runs_mod, sub)(ctx, args)

    # 委托目标自省（2026-11-23）：子动作 → 真实实现。与 `_task_command` 的 `__wf_target__`
    # 同一用途——帮助/注册表与"真实消费"的一致性断言必须能定位到真正读参数的函数，
    # 否则断言对委托型命令只是空跑（dogfood 五轮发现的盲区）。
    handler.__wf_target_map__ = {sub: f"runs:{sub}" for sub in SUBACTIONS[prefix]}
    return handler


def _task_command(name):
    def handler(ctx, args):
        from . import tasks as tasks_mod

        return getattr(tasks_mod, name)(ctx, args)

    handler.__wf_target__ = f"tasks:{name}"
    return handler


def _unavailable(round_no, capability):
    def handler(ctx, args):
        from . import assets

        raise assets.CapabilityUnavailable(capability, round_no)

    # 交付轮次标记（机制/实现 2026-11-05 人裁 B）：安装自检据此判定
    # "清单声明本轮已交付、但承接命令仍是桩" 的情形，不再只核对命令名存在。
    handler.wf_delivery_round = round_no
    handler.wf_capability = capability
    return handler


def _review_command(kind):
    def handler(ctx, args):
        from . import review as review_mod, tasks as tasks_mod

        task_id = args.value("--task")
        if not task_id:
            raise CliError("WF_PATH_INVALID", {"reason": f"review-{kind} requires --task <id>"})
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        if kind == "launch":
            # `--launch-request` 可选：三类材料/只读范围/排除面由入口按当前对象生成；
            # 给了就作为覆盖/补充（例如人工缩小材料面）。
            # `--preview`（三轮三审 b8）：只读回显生成后的请求与外发授权状态，
            # 不落盘、不启动轮次——人签 export 前先看到将外发的路径清单。
            if args.flag("--preview"):
                try:
                    facts = review_mod.launch_preview(ctx, task, resolve_input_path(args.value("--launch-request")),
                                                      implementation_cli=args.value("--implementation-cli"))
                except review_mod.ReviewError as exc:
                    raise CliError(exc.code, exc.facts)
                return codes.result(
                    "WF_OK", object={"id": task.get("id"), "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                    next_=("外发授权已入库：可直接 review-launch" if facts["export_authorization"]["recorded"]
                           else "先 authorize record choice=export（人核对 preview 的路径清单后签）再 review-launch"),
                    facts=facts,
                )
            try:
                return review_mod.launch(ctx, task, resolve_input_path(args.value("--launch-request")),
                                         implementation_cli=args.value("--implementation-cli"))
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        if kind == "context":
            round_no = args.value("--round")
            try:
                return review_mod.context(ctx, task, int(round_no) if round_no else None,
                                          reset=args.flag("--reset"), as_value=args.value("--as"))
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        if kind == "import":
            # 2026-11-07：--round/--slot/--report 全部可省（身份取文件名，轮次取当前轮）
            round_no = args.value("--round")
            try:
                return review_mod.import_report(ctx, task, int(round_no) if round_no else None,
                                                args.value("--slot"), args.value("--report"),
                                                as_value=args.value("--as"),
                                                restore=args.flag("--restore"))
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        round_no = args.value("--round")
        draft = args.value("--main-review-draft")
        if draft:
            try:
                facts = review_mod.main_review_draft(ctx, task, int(round_no) if round_no else None, draft)
                return codes.result(
                    "WF_OK",
                    object={"id": task.get("id"), "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                    next_="填五轴结论/依据、逐报告信赖度与逐 finding 复核后，用 --main-review <同一文件> 重跑",
                    facts=facts,
                )
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        plan_draft = args.value("--plan-draft")
        if plan_draft:
            # 五轮审查 b5 尾项：处置数组只读骨架——当前轮未关闭 blocking 逐条占位，
            # decision=TODO 占位照抄会被 dispositions 校验拒（decision 只认 accepted/rejected/amended）
            from . import review as _review_mod

            _open = _review_mod.open_findings(ctx, task)["blocking"]
            skeleton = [{"finding_id": item.get("id"),
                         "decision": "TODO（accepted|rejected|amended——只有 accepted 关闭）",
                         "reason": "TODO（处置依据：已修复并重查通过 / 经复核认定误报 / 已重分类）",
                         "recheck_by": "TODO human:<来源>（不得等于提出者槽位）"}
                        for item in _open]
            if not skeleton:
                skeleton = [{"finding_id": "TODO（无未关闭 blocking 时本文件不需要）",
                             "decision": "TODO", "reason": "TODO", "recheck_by": "TODO"}]
            written = tasks_mod.write_draft_checked(
                ctx, task.get("id"), plan_draft, skeleton, force=args.flag("--force"))
            return codes.result(
                "WF_OK", object={"id": task.get("id"), "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                next_=f"骨架已写到 {written}；逐条填完后用 --plan {written} 随 review-decide 提交",
                facts={"draft": skeleton, "path": written, "written": written,
                       "open_blocking": len(_open)},
            )
        acceptance_draft = args.value("--single-reviewer-acceptance-draft")
        if acceptance_draft:
            # 三轮三审 b9：单 reviewer 接受文件只读骨架（与其他 --draft 同型，只打印不落盘）
            _launches = [entry for entry in ((task.get("reviews") or {}).get("launches") or [])
                         if isinstance(entry, dict)]
            _round = int(round_no) if round_no else (max((int(e.get("round") or 0) for e in _launches),
                                                         default=0))
            skeleton = {"by": "TODO human:<来源>", "at": records.now_str(),
                        "quote": "TODO（人填写：接受只审一遍的原话）",
                        "source": "user-declared",
                        "residual_risk": "TODO（人填写：接受的残余风险具体是什么）",
                        "round": _round, "task": task.get("id")}
            written = tasks_mod.write_draft_checked(
                ctx, task.get("id"), acceptance_draft, skeleton, force=args.flag("--force"))
            return codes.result(
                "WF_OK", object={"id": task.get("id"), "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                next_=f"骨架已写到 {written}；人填 TODO 后用 --single-reviewer-acceptance {written} 判定",
                facts={"draft": skeleton, "path": written, "written": written},
            )
        try:
            return review_mod.decide(ctx, task, int(round_no) if round_no else None,
                                     resolve_input_path(args.value("--plan")), args.value("--unavailable"),
                                     register_only=args.flag("--register-only"),
                                     gap_acceptance_path=resolve_input_path(args.value("--gap-acceptance")),
                                     main_review_path=resolve_input_path(args.value("--main-review")),
                                     single_reviewer_acceptance_path=resolve_input_path(args.value("--single-reviewer-acceptance")),
                                     single_reviewer_revoke_path=resolve_input_path(args.value("--single-reviewer-acceptance-revoke")),
                                     form_tolerant=args.flag("--form-tolerant"))
        except review_mod.ReviewError as exc:
            raise CliError(exc.code, exc.facts)

    return handler


def cmd_confirm_executor(ctx, args):
    raise CliError(
        "WF_CAPABILITY_UNAVAILABLE",
        {"reason": "confirm-executor is handled by the bootstrap layer (.wf/bin/wf.py)"},
        next_="直接运行 wf.py confirm-executor --scope system|global|project",
    )


# 帮助里的取值域由 `decisions.DOMAINS` 生成（唯一登记处）：dogfood 里 `approve-light`/
# `mechanical` 的残留就是帮助与登记域各写一份造成的。
PLAN_APPROVAL_CHOICES = "|".join(decisions_mod.DOMAINS["plan_approval"])
MECHANICAL_REVISION_CHOICES = "|".join(decisions_mod.DOMAINS["mechanical_revision"])

COMMAND_HELP = {
    "task-new": {
        "purpose": "建任务（ordinary/initialize/bootstrap）并建立绑定（写权记录顺带建立，只作诊断）",
        "args": {"--kind": "ordinary|initialize|bootstrap（必填）", "--title": "标题（必填）",
                 "--template": "任务模板目录（缺省 `.wf/templates/task`；自定义目录时显式传）"},
        "example": "wf.py task-new --kind \"ordinary\" --title \"补边界用例\" --json",
    },
    "task-approve": {
        "purpose": "记录人的规划批准（含复杂度与 TDD 的人工确认）",
        "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "决定文件（必填，JSON 数组）",
                 "--draft": "只读生成批准决定草稿：先按正式入口同判据预检 PRD，问题逐项给 facts.repairs（where/got/expect/fix），修完再请人批准（模板/plan 块/占位/"
                            "touch_paths，不合格拒绝并给问题清单），通过后 object_digest 预填当前 PRD 摘要；"
                            "**机读块的验证项**：argv 用 {kind:argv, argv:[...]}；需要人判断的用 "
                            "{kind:manual, criterion:'人看什么算通过'}——criterion 在 invocation 内（不是条目顶层）；"
                            "加 --out 直接落盘，供 --from-draft 转录。TODO 占位须人替换。草稿只含批准条目"
                            "（已有批准时附机械修订）；同批 replan 需按 inputs 自行补一条，草稿不默认生成"
                            "（避免普通重批被误当回 Plan）",
                 "--complexity": "draft 专用：按 light|complex 生成对应产物骨架（人把入口提议改成另一级时用；"
                                 "缺省取入口提议）",
                 "--from-draft": "读取 --draft 保存的 JSON，按 approve 条目转录成决定"
                                 "（at 取当前、reason 取 --quote）；有 plan-q 时仍需用 --decision 逐条作答",
                 "--quote": "与 --from-draft 同用：人对本次批准的原话",
                 "--source": "与 --from-draft 同用：批准人身份 human:<来源>（必填）",
                 "--plan-answers": "plan-q 批量作答文件：{prd_digest: <从 --draft 取的摘要>, "
                                   "plan-q-1: {choice, reason}, ...}；空 choice 拒绝；摘要与当前 PRD 不符拒绝"
                                   "（防旧答案填新问题）；需 --source human:<来源>；仍需 --decision/--from-draft 提供批准条目",
                 "--normalize-equivalent": "只读核对可证明的规范化等价（行尾/PRD 机读块 JSON 空白与键序/"
                                           "implement 进度勾选）；成立则衔接版本、不需要决定文件；"
                                           "范围未变时保留批准身份与旧快照，旧 Check 不因格式修订失效；"
                                           "不可证明时拒绝，走机械修订（人签）或重批",
                 "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                 "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）"},
        "inputs": {"decision[]": {"source": "人答复来源（必填）", "at": "时间（必填）",
                                  "subject": "人读的线索，**必须含任务 id**：摘要只绑内容，"
                                             "两份字节相同的 PRD 靠它区分任务（次级绑定，不是替代摘要）",
                                  "artifacts": "**必填**（0.0.1 起）：`{路径: 摘要}`，草稿按当时适用的产物预填"
                                               "（light 只有 prd；complex 含 design/implement）。核当前值且必须覆盖当前产物集——"
                                               "产物被改、被删或**新增**都算没看过，一律拒；"
                                               "0.1.7 及更早的决定重导会被拒，按 `expected_artifacts` 补即可",
                                  "plan.contract_changes": "可选：声明本次改变对外契约（要求 plan.complexity=complex；自动模式下这是声明载体）",
                                  "plan.review_environment": "复杂任务可选：人确认的**审查** CLI 可用名单（不是实施 CLI）；review-launch 核对本次声明的 reviewer CLI 是否在名单里，不在只给 warning，不阻断发起",
                                  "object_digest": "当前 PRD 的 sha256（**必填**：缺或不等即 "
                                                   "WF_APPROVAL_MISSING 并回显 expected_prd_digest。"
                                                   "用 `--draft --out <文件>` 预填；`--from-draft` 转录，"
                                                   "不要按批准时刻现算——人看 A、批准 B 会被这条拦住）",
                                  "choice": f"批准：{PLAN_APPROVAL_CHOICES}；"
                                            f"机械修订：{MECHANICAL_REVISION_CHOICES}（必填）",
                                  "生成代次": "inputs.generation 可显式覆盖；缺省取本会话运行态记录的代次"
                                            "（取得写权时写入）。代次只作诊断投影，过期不影响写入",
                                  "plan-q 答复": "PRD 里每个 plan-q-<n> 要一条 subject 含该编号的答复；"
                                               "识别靠 subject 编号，答复项的 choice 任写"
                                               "（未知 choice 校验不作用于 plan-q 答复项）",
                                  "reason": "理由（必填）",
                                  "同批 replan（非 plan 阶段）": "人明确要求改方案时，同一决定文件可再含一条 "
                                                               "choice=replan（subject 含任务 id、object_digest 绑当前规划版本或 PRD 摘要）；"
                                                               "入口先失效旧批准再批准新规划，单独 task-replan 开关签不再是必需。"
                                                               "草稿不默认生成该条目：只有确实回 Plan 时才补",
                                  "plan": "可选：{complexity: light|complex, tdd: bool, downgrade: {reason, evidence}}——"
                                          "复杂分级必须由人在此确认；`tdd` 只在要偏离项目/发行缺省时写"
                                          "（照抄示例的 tdd 会把缺省记成人的选择）；"
                                          "未登记的键会原样留痕进 plan.human_inputs"}},
        "example": "wf.py task-approve --task \"<id>\" --decision \"approve.json\" --json",
        "example_file": [{"source": "human:terminal", "at": "2026-11-07T00:00:00.000000Z",
                          "subject": "approve <id>", "object_digest": "sha256:<PRD 摘要>",
                          "artifacts": {"<产物路径>": "sha256:<摘要>"},
                          "choice": "approve", "reason": "范围清楚",
                          "plan": {"complexity": "complex"}}],
    },
    "task-start": {"purpose": "开工（需要已批准规划；写权不是前置）",
                   "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                            "--workspace-exclusion": "外来改动排除声明文件：数组元素 {choice: \"排除外来改动\", paths: [具体路径], by: \"human:<来源>\", at, quote, source: \"user-declared\"}（人确认不属于本任务；按记录时摘要绑定，内容一变即失效）"},
                   "example": "wf.py task-start --task \"<id>\" --json"},
    "task-check": {
        "purpose": "按批准验证实际执行并写 check 结果（所有任务都要双轴内部审查）",
        "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--review-notes": "双轴内部审查结论 JSON（**所有任务必填**：Check 的双轴是固定步骤；结论在调用前写好——Check 会按批准定义重跑验证，先拿到本轮证据再写结论；放在当前任务目录内——用 `wf.py status` 回显的 directory（形如 `<id>-<slug>`），如 .wf/tasks/<id>-<slug>/notes.json；相对路径先按任务目录解析、找不到再按进程 CWD，任务目录内的 `notes.json` 可直接写；放错目录会被当成外来改动）。TDD 开启且 `tdd_applicability=code` 时，同一文件顶层还要写 `tdd_evidence`（形状见 inputs；`--review-notes-draft` 骨架在适用时已含该块）",
                 "--review-notes-draft": "只读生成双轴审查结论骨架（TDD 适用时含 `tdd_evidence` 块并回显 `tdd_required`；"
                                        "打印目标路径与 TODO；加 --out 可直接落盘；与 --workspace-exclusion 同用，"
                                        "锚点按排除后的分类）",
                 "--prepare": "两段式准备：只跑批准验证（argv）并保存证据（不要求 notes）；之后 --finalize 复用，"
                              "同一锚点/内容下不重跑。复用只覆盖锚点已声明的输入/内容；未在 input_refs 声明的"
                              "fixture、测试配置或解释器环境变化不会被发现——先声明进验证输入，或变更后重新 --prepare",
                 "--finalize": "用 --prepare 保存的验证结果定稿；要求 --review-notes；锚点/内容变化即 WF_CHECK_STALE",
                 "--reuse": "已有成果复用声明文件 {paths, reason, by}：路径须在批准触碰面内且当前存在；"
                            "记录摘要后由 work-satisfied 核，Check 仍按验收/验证逐条核",
                 "--out": "与 --review-notes-draft / --decision-draft 同用：把骨架写到该路径"
                          "（相对路径按任务目录解析；只允许任务目录或 .wf/.runtime；写文件会核本会话写权）；"
                          "默认不覆盖已有文件。不给则只打印。写的是输入骨架，不产生判定字段",
                 "--force": "与 --out 同用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）",
                 "--decision-draft": "只读生成决定骨架：人工验证/直接验收项预填 plan_version/object_digest 与 content_digest（分项按 content_paths 取；与 --workspace-exclusion 同用，摘要按排除后的分类）；"
                                     "触及批准面的外部提交也给出 `commit`/`diff_digest` 与提交后通过的验证候选（`v:<id>`）。"
                                     "不落盘、不要求写权；与 --review-notes-draft 互斥",
                 "--decision": "可选：决定文件（数组，每条仍须满足 Decision 六字段）。**外部提交影响核对**：条目带 `choice=已核对无影响`、"
                               "`commit`（全长）、`diff_digest`（`sha256(git show --format= --no-color --patch --no-ext-diff --no-textconv --root <commit>)`）、"
                               "`evidence_refs:[\"v:<id>\"]`（该运行须在提交之后、当前内容上通过）、当前 `plan_version`；`source` 可为 `ai:<来源>`（证据成立即生效）或 `human:<来源>`（人签）。"
                               "**人工验收**（`kind=manual` 或空 `verification_ids` 的直接验收）"
                               "每条给 `choice=passed|failed`、`subject` **以整词**含该验证项 id、"
                               "主观结论用 `source=human:<来源>`；验证/验收项声明 `observation_allowed: true` 时，"
                               "AI 可观察证据用 `source=ai:observation` + `observation:{paths,digests}`"
                               "（路径须在项目内、存在且摘要匹配；digests 可省略，入口按 paths 机械补），"
                               "`object_digest` 取规划批准的对象摘要（或给 `plan_version` = `status --json` 的 `facts.task.plan_version`）、"
                               "`content_digest` = `status --json` 的 `facts.delivery.content_digest`——该项声明了 `content_paths` 时改取 `facts.delivery.item_content_digests[该项id]`（分项摘要：其他路径的修复不影响本项结论，未声明项仍取全任务摘要）"
                               "（人看到的交付内容变了，旧结论不沿用；缺 `content_digest`：manual 项 `not_run`、直接验收 `pending`）。"
                               "重复调试声明另有结构化形态（推荐）：决定条目带 `debug_declaration` 对象（{verification_id, counted, evidence_refs[], dedupe_refs[{check_id, verification_id}]}），与 subject 字符串 `debug-declaration:<vid>:count=…` 同判据校验。"
                               "除人工验收外还承载重复调试两处落账——"
                               "声明 subject `debug-declaration:<verification_id>:count=<n>[:dedupe=<check_id>/<vid>,…][:evidence=<ref>,…]`、"
                               "裁定 subject `debug-ruling-<verification_id>-<multiple>`（choice=同一问题/不同问题，主会话按根因裁定，依据与证据入 reason；"
                               "未跨阈值倍数前无需裁定）",
                 "--workspace-exclusion": "外来改动排除声明文件：数组元素 {choice: \"排除外来改动\", paths: [具体路径], by: \"human:<来源>\", at, quote, source: \"user-declared\"}（人确认不属于本任务；按记录时摘要绑定，内容一变即失效）",
                 "--run-verification": "只跑一条已批准验证并记一次运行（不产生 Check 结论、不动 check/锚点；供 TDD 红证据/取证），"
                                       "与 --decision/--review-notes/--workspace-exclusion 互斥。运行带内容/会话/锚点事实；"
                                       "正式 Check **不复用**它（会按批准定义现场重跑，避免输入变化后假通过）"},
        "inputs": {"--review-notes": {"check_anchor": "sha256: 本次检查锚点（`--review-notes-draft` 预填）——"
                                                     "结论绑定整份证据（内容/规划版本/验收/spec/基线配置）；"
                                                     "与当前锚点不一致即拒",
                                      "content_digest": "sha256: 本次交付内容摘要（draft 预填；与当前交付不一致即拒）",
                                      "standard": {"conclusion": "pass|fail|undecided", "basis": "依据"},
                                      "requirement": {"conclusion": "pass|fail|undecided", "basis": "依据"},
                                      "tdd_evidence": {
                                          "assertion": "先红的断言（TDD 开启且 applicability=code 时必填）",
                                          "red_command_ref": "`--run-verification` 记录的失败运行所用验证 id",
                                          "red_reason": "为什么这次失败源于行为缺失（不是环境启动失败）",
                                          "green_command_ref": "同一验证 id 在本次 Check 中的通过运行",
                                          "properties": {"可红": "说明", "确定性": "说明",
                                                         "快速": "说明", "可无人执行": "说明"}}},
                   "--decision": {
  "source": "human:<来源>（每条决定必填）",
  "at": "时间（必填）",
  "subject": "人读的线索；人工验收须以整词含验收项 id",
  "object_digest": "规划批准的对象摘要（人工验收）",
  "reason": "决定依据（必填）",
                       "manual": {"choice": "passed|failed", "subject": "以整词含该验证项 id",
                                  "object_digest": "规划批准的对象摘要",
                                  "plan_version": "status --json 的 facts.task.plan_version（等价链归一后的值）",
                                  "content_digest": "status --json 的 facts.delivery.content_digest；该项声明 content_paths 时取 item_content_digests[该项id]（分项摘要）"},
                       "acceptance-direct": {"choice": "passed|failed", "subject": "以整词含验收项 id",
                                             "object_digest": "规划批准的对象摘要",
                                             "plan_version": "status --json 的 facts.task.plan_version（归一后的值）",
                                             "content_digest": "status --json 的 facts.delivery.content_digest；该项声明 content_paths 时取 item_content_digests[该项id]（分项摘要）"},
                       "debug-declaration": "subject 形状见 --decision args",
                       "debug-ruling": "subject 形状见 --decision args"}},
        # 示例路径按进程 CWD（项目根）解析，结论文件按本命令的指引放在任务目录内——
        # 裸 `notes.json` 照抄必然读不到（2026-11-27 独立审查）：示例写成任务目录内的路径形状，
        # 确切路径以 `--review-notes-draft` 回显为准。
        "example": "wf.py task-check --task \"<id>\" --review-notes \".wf/tasks/<id>-<slug>/notes.json\" --json",
    },
    "task-knowledge": {"purpose": "记录知识处置（可判无更新）",
                       "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "no-update|updated",
                                "--no-update": "简写：等价于 --decision no-update",
                                "--changes": "updated 时的知识变更清单 JSON 数组。可省略：decision=updated 且任务已有 "
                                             "spec-update 的 knowledge_activity 时，入口从该活动事实派生（不再手抄，"
                                             "facts.changes_derived_from_activity=true）。提供时接受两种形状：legacy "
                                             "{action,path,reason,summary} 或 spec-update {operation,old_paths,new_paths}；"
                                             "条目缺 action/operation 或路径字段类型不对即拒绝",
                                "--changes-draft": "只读生成 changes 骨架（打印目标路径与 TODO；加 --out 直接落盘）",
                                "--out": "changes-draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                                "--force": "changes-draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                       "inputs": {"--changes[]": {"action": "add|update|merge|rename|delete（legacy 形状）",
                                                  "path": "spec 相对路径（legacy）", "reason": "变更理由",
                                                  "summary": "≤80 字摘要",
                                                  "operation": "可选：spec-update 形状（add|update|merge|rename|delete|disable）",
                                                  "old_paths/new_paths": "可选：spec-update 形状的字符串数组"}},
                       "example": "wf.py task-knowledge --task \"<id>\" --decision \"updated\" --changes \"changes.json\" --json",
                       "changes_example": [{"action": "update", "path": ".wf/spec/guides/x.md",
                                            "reason": "补充本轮新契约", "summary": "新增骨架预填口径"}]},
    "stop": {"purpose": "收工：先 --preview 看逐路径归属，再按处置执行",
             "args": {"--decision": "决定文件（正式执行必填；--preview/--draft 可不带）",
                      "--preview": "只读预览（不写任何记录、不要求写权）",
                      "--draft": "只读生成收工决定草稿（commit 条目预填待提交路径；"
                                 "加 --out 直接落盘）。**finish/commit 条目的 object_digest 留空是口径**："
                                 "收工决定与提交授权只按对象/路径与范围绑定，内容是否变化由当次 Check 锚点兜底"
                                 "（设计稿 §1.1）——与 task-approve 必填的对象摘要不是同一字段语义",
                      "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                               "写文件核写权）",
                      "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
             "inputs": {"decision[]": "第一条＝收工选择（commit|keep|reverse|transfer，subject 列路径/承接对象）；"
                                      "choice=commit 时其后每条＝commit 授权（subject 精确路径，须逐项覆盖）"},
             "example": "wf.py stop --decision \"stop.json\" --preview --json",
             "example_file": [
                 {"source": "human:chat", "at": "2026-11-21T02:00:00Z",
                  "subject": ["src/a.py", "tests/test_a.py"], "object_digest": "",
                  "choice": "commit", "reason": "收工去向：提交本次 WIP"},
                 {"source": "human:chat", "at": "2026-11-21T02:00:01Z",
                  "subject": ["src/a.py", "tests/test_a.py"], "object_digest": "",
                  "choice": "commit", "reason": "授权提交以上精确路径"}]},
    "archive": {"note": "commit 的 subject 可写数组，或用逗号/分号/换行/空格分隔的多路径字符串；"
                          "`--from-draft <草稿> --quote <人的原话>` 可直接转录 --draft 的摘要/路径（免手抄）",
"purpose": "正常归档（最终门禁 + 提交授权）",
                "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "决定文件（必填）",
                         "--draft": "只读生成决定文件草稿（免 --decision，不要求写权与绑定；"
                                    "并预演 before_archive 缺项 facts.missing_gates；"
                                    "开工前已存在的路径默认只作 preexisting_suggested_entry，不写进 commits；"
                                    "加 --out 直接落盘，供 --from-draft 转录；人确认后把草稿写成决定文件即授权）",
                         "--include-preexisting": "与 --draft 同用：把开工前已存在的路径一并写入 commits（显式接手）",
                         "--from-draft": "读取 --draft 保存的 JSON，按条目转录成决定"
                                         "（at 取当前、reason 取 --quote）",
                         "--quote": "与 --from-draft 同用：人对 finish/commit 的原话",
                         "--source": "与 --from-draft 同用：批准/授权人身份 human:<来源>（必填）",
                         "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                  "写文件核写权）",
                         "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）"},
                "inputs": {"decision[]": "至少一条 choice=finish；提交需 choice=commit 的授权条目；"
                                         "object_digest 可省略（该字段不被消费）"},
                "example": "wf.py archive --task \"<id>\" --decision \"finish.json\" --json",
                "example_file": [
                    {"source": "human:chat", "at": "2026-11-21T02:00:00Z",
                     "subject": "t-20261121-1 已了解结果与未核实项", "object_digest": "",
                     "choice": "finish", "reason": "结果符合预期，未核实项已在 next 声明"},
                    {"source": "human:chat", "at": "2026-11-21T02:00:00Z",
                     "subject": ["src/a.py", "tests/test_a.py"], "object_digest": "",
                     "choice": "commit", "reason": "授权提交以上交付路径"}],
                "draft_example": "wf.py archive --task <id> --draft --out finish.json --json"},
    "baseline-apply": {"purpose": "把已批准提案成组应用到基线/配置/spec",
                       "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                                "--preview": "只读：按 --files 生成提案摘要供人批准，不落盘；"
                                              "facts.draft 是预填好 object_digest 的决定骨架（人只填语义字段）",
                                "--files": "逗号/分号/换行分隔的路径（推荐：由入口读工作树生成提案）",
                                "--files-from": "路径清单文件（一行一个；路径含逗号/分号时用）",
                                "--decision": "人的批准决定文件（与 --files 一起用；"
                                              "object_digest 用 --preview 回显 facts.draft 的预填值，"
                                              "不必誊写 proposal_digest）",
                                "--proposal": "既有格式的提案 JSON（可选，兼容；必须自带 approval 且 "
                                              "object_digest=提案摘要——正常流程用 --files + --preview/--decision 由入口生成）"},
                       "inputs": {"--proposal": {"files": "[{path, before, content}]",
                                                 "approval": "{choice, subject} 人的批准引用"},
                                  "--decision": {"source": "human:<来源>",
                                                 "at": "时间",
                                                 "subject": "人的批准线索（含任务/提案标识）",
                                                 "object_digest": "= --preview 的 proposal_digest",
                                                 "choice": "approve|批准",
                                                 "reason": "批准理由"}},
                       "example": "wf.py baseline-apply --task \"<id>\" --files \".wf/baseline.md,.wf/spec/index.md\" --preview --json"},
    "spec-update": {"purpose": "spec 增改删/合并/停用，并同步三段索引",
                    "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                             "--changes": "变更数组（必填；--changes-draft 时除外）"
                                          "（字段形状见下方 inputs；"
                                          "与 `task-knowledge --changes` 形状不同，不可互填）",
                             "--changes-draft": "只读生成 changes 骨架（打印目标路径与 TODO；加 --out 直接落盘）",
                             "--out": "changes-draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                             "--force": "changes-draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "inputs": {"--changes[]": {"operation": "add|update|merge|rename|delete|disable",
                                               "new_paths": "新路径（数组或逗号/分号/空白分隔的字符串，单条可直写字符串）",
                                               "old_paths": "旧路径（同上：数组或分隔字符串）",
                                               "content": "add/update 时的完整正文（含 frontmatter）",
                                               "before_digests": "可选：批准时各目标文件的内容摘要"
                                                                 "（delete/disable/rename 对 old_paths、"
                                                                 "其余对 new_paths 逐位核对，rename 与续做分支同核 source；"
                                                                 "缺省跳过前像比对——批准与写入之间文件被改过会被覆盖）",
                                               "after_digests": "可选：应用后的文件摘要"
                                                                "（输入值不参与校验；一般留空由入口按实况回填记录）",
                                               "reference_dispositions": "delete/disable 可选：已解除依赖的处置条目"
                                                                         " [{task_id, path, released}]；活动任务仍引用目标时"
                                                                         "被拦并给先解除/推迟/替代出口"}},
                    "example": "wf.py spec-update --task \"<id>\" --changes \"changes.json\" --json"},
    "review-launch": {"purpose": "发起一轮审查（默认要两份；实施 CLI 由 --implementation-cli 声明）",
                      "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                               "--implementation-cli": "本次实施所用 CLI（必填，异种审查的判定输入）",
                               "--launch-request": "可选：覆盖/补充入口自动生成的请求",
                               "--preview": "只读预览：回显生成/合并后的请求与外发授权状态，"
                                            "不落盘、不启动轮次（人签 export 前核对路径清单）"},
                      "inputs": {"--launch-request": {
                          "export_decision": "可选：留痕标签；权威是已入库的外发确认（task + materials）",
                          "submitted_scope": "可选：入口默认生成 {diff:{paths}, requirement, test_results:{check}}；旧请求可省略本参数让入口重建",
                          "reviewers": "可选：要几份审查（默认 2）"}},
                      "example": "wf.py review-launch --task \"<id>\" --implementation-cli \"codex\" --json"},
    "review-context": {"purpose": "reviewer 侧唯一入口：占位 + 物化材料 + 给出报告路径",
                       "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--round": "轮次（缺省取**唯一的未决轮**；多个或没有未决轮必须显式给）",
                                "--reset": "清掉本 agent 本轮的占位/报告",
                                "--as": "本次审查的 CLI（自动身份模式必填）"},
                       "inputs": {"report": {"axes": "五轴结论（pass|fail|unavailable）",
                                             "findings": "数组；条目字段 id/severity/statement/basis/location/assertion_ref；"
                                                         "blocking 必填 assertion_ref（t:/s:/a:/v:）——跨层回归在触碰面外且无可绑断言时只能作 suggestion 或人裁缺口",
                                             "verdict": "pass|fail|unavailable",
                                             "materials.identity": "本轮材料身份（由骨架预填，重物化后更新）"}},
                       "example": "wf.py review-context --task \"<id>\" --round \"1\" --as \"pi\" --json"},
    "review-import": {"purpose": "导入本轮已完成的报告（按文件名发现，免路径）",
                      "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                               "--round": "轮次（缺省取**唯一的未决轮**；恢复较早/已判定轮时必须显式给，"
                                          "无报告时 facts.undecided_rounds 列出待处理轮次）",
                               "--slot": "可选（指定某个 agent）",
                               "--report": "可选（显式路径，兼容旧槽位制）",
                               "--as": "可选（显式声明报告署名）",
                               "--restore": "只在恢复**已存在的记录**时用（缺登记摘要的遗留记录重导；"
                                            "保留原登记的报告摘要与材料身份，不按当前材料冒充）"},
                      "example": "wf.py review-import --task \"<id>\" --json"},
    "project": {"purpose": "可重建投影（K8）：open-items / attribution / audit / skeleton；--check 断言等值",
                "args": {"--kind": "投影类型（必填）", "--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--check": "断言重建等值"},
                "example": "wf.py project --kind \"open-items\" --task \"2026-xxxx\" --check --json"},
    "verify": {"purpose": "未核实项处置（S8/S5b）：resolve 收窄口径或记录人工核验",
               "args": {"resolve": "子命令", "--task": "任务 id", "--id": "验收项 id",
                        "--kind": "narrow|inspection", "--evidence": "核验/收窄证据",
                        "--reason": "收窄的客观原因", "--impact": "影响与被放弃的保障",
                        "--compensation": "补偿措施", "--by": "human:<来源>（必填）",
                        "--quote": "人的原话（必填）", "--at": "时间（缺省取记录时间）"},
               "example": "wf.py verify resolve --task \"2026-xxxx\" --id \"a5\" --kind \"narrow\" --evidence \"...\" --by \"human:terminal\" --quote \"确认\" --json"},
    "authorize": {"purpose": "K6 不可逆动作的确认入口：record 落盘（脱敏入库）/ show 查看已确认（四类：delete/export/expand/repo_rules；提交授权唯一通道是 finish 决定的 commit_grants）",
                  "args": {"record|show": "子命令", "--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                           "--file": "决定文件（record 必填，每条含 choice∈四类 + quote + by: human:<来源>；at/source 也必填）",
                           "--draft": "record：只读生成四类确认骨架（TODO 占位；加 --out 直接落盘）",
                           "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                    "写文件核写权）",
                           "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                  "inputs": {"--file": {
                      "choice": "delete|export|expand|repo_rules",
                      "task": "任务 id",
                      "paths": ["delete/expand/repo_rules 的覆盖路径；export 的 paths 仅审计留痕，不构成逐文件过滤——实际外发范围是 materials 类"],
                      "quote": "人给出的原话（谁在什么范围确认了什么）",
                      "by": "human:<来源>（必填，不由 source 合成）",
                      "at": "时间", "source": "user-declared", "reason": "为什么需要该确认",
                      "materials": "export 必填：外发材料类集合"}},
                  "example": "wf.py authorize record --task \"2026-xxxx\" --file \"decisions.json\" --json"},
    "prefs": {"purpose": "判断偏好（只在本机，set 需人签决定文件）：ask_always 强制交人 / ai_decides 自己定",
              "args": {"set|show": "子命令", "--kind": "判断类（归属/关闭/沿用/扩面/标准变更/缺口/未核实/规模/框架改动）",
                       "--value": "ask_always|ai_decides",
                       "--decision": "set 必填：human:<来源> 的决定文件；其 choice 必须等于 --value"
                                     "（人签绑定本次取值，旧决定不能复用）"},
              "example": "wf.py prefs set --kind \"标准变更\" --value \"ask_always\" --decision prefs.json --json"},
    "sampling": {"purpose": "试点期判断抽样：pick 冻结事件集与种子并选样 / report 出按类统计 / "
                             "evaluate 写人的评估结果 / reviewed 登记人的复核声明（结束强化期）/ confirm 规模确认",
                  "args": {"pick|report|evaluate|reviewed|confirm": "子命令",
                           "--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                           "--freeze": "pick：首次选样前冻结事件集与种子（写任务记录）",
                           "--file": "evaluate：评估 JSON（必填）",
                           "--attestation": "evaluate/reviewed：人确认文件（该两子命令必填；含 by/at/quote/source）",
                           "--quote": "confirm：人的确认原文（遮罩摘要入库；reviewed 的原话取自确认文件）"},
                  # evaluate 的评估文件形状（设计稿 §1.1 单描述面）：键是 pick 的 <class>:<event>，
                  # 值是评价结论；未列出的抽选按"未评价"留痕（不进成功率）。
                  "inputs": {"--file": {
                      "<class>:<event>": "ok | wrong | missing（评价结论；未列出的抽选按未评价处理）"}},
                  "example": "wf.py sampling pick --task \"2026-xxxx\" --freeze --json"},
    "judgments": {"purpose": "判断清单：add 追加一条（append-only）/ show 渲染收工预览",
                  "args": {"add|show": "子命令", "--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--file": "判断 JSON（add 必填）",
                           "--attestation": "add：豁免（waived_by=human:…）时的人确认文件",
                                  "--draft": "add：只读生成判断条目骨架（TODO 占位；加 --out 直接落盘）",
                           "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                    "写文件核写权）",
                           "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                  "inputs": {"--file": {
                   "kind": _JUDGMENT_KIND_DOMAIN + "（取值域由 judgments.KINDS 生成，与实现同源）",
                   "decision": "判断内容/归属去向",
                   "basis": "依据（可核实的理由）",
                   "outcome": "applied|escalated（escalated 须写 escalated_question）",
                   "by": "ai|human",
                   "at": "时间",
                   "escalated_question": "交人时的问题",
                   "waived_by": "human:<来源>（豁免时）",
                   "waiver": {"attestation_digest": "人给出的确认摘要（豁免必填）"},
                   "evidence_refs": ["可解析引用（v:/a:/f:/p:/j:/d:）"]}},
                  "example": "wf.py judgments show --task \"2026-xxxx\" --json",
                  # v42 §4：判断指引写进 skill 与 help，不写进代码逻辑。
                  # 2026-11-12 人裁：**不单独成 skill**——十条散在"用得上它的那一步"的流程 skill 判据位上，
                  # 这里只给「哪条口径在哪」的指针；同一口径的完整论述只写一处，不跨文件复制。
                  "guidance": {
                      "where": "各流程 skill 的判据位点（不另设指引 skill）",
                      "topics": ["交付面 → `wf-continue` 实施期要自己判的几件事",
                                 "扩面（先确认再改）→ `wf-continue` 同上",
                                 "与人的限制冲突（停下报告）→ `wf-continue` 同上 / 各 skill「纪律」",
                                 "blocking 关闭：证据指回问题 → `wf-repair-loop` 0 节",
                                 "报告有效性：沿用必须点名 d: 位置 → `wf-review-action`",
                                 "影响面 / 规模 / 计划没覆盖的缺口 / 未核实项 → `wf-finish` 收工四项",
                                 "标准变更：改的是尺子还是判断 → `wf-spec-update`",
                                 "框架改动（vendor 去向确认，judgments add）→ `wf-continue`「vendor_dirty」段"],
                      "escalate": "判断不了就 write outcome=escalated + 一个具体问题；人回答后用新条目 supersedes 收口"}},
    "lint": {"purpose": "报告一次性全量预检（格式/轴/verdict 一致性/引用/回执），不是门禁",
             "args": {"report": "子命令（唯一支持值）", "--file": "报告路径", "--task": "任务 id（给定时可核批准集合与规则状态）"},
             "example": "wf.py lint report --file \"review/draft.md\" --task \"2026-xxxx\" --json"},
    "review-status": {"purpose": "查看本轮审查到位状态（只读：已到 n/2、缺哪份、文件状态）",
                      "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--round": "轮次（缺省取最新已发起轮）"},
                      "example": "wf.py review-status --task \"2026-xxxx\" --json"},
    "review-decide": {"purpose": "判定本轮审查（人数/异种按报告文件名；实施 CLI 取 launch 时人声明的值）。"
                                 "报告带 `materials.identity`，结论只对它绑定的那批材料成立：与当前不符即拒",

                      "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--round": "轮次：缺省取**唯一的未决轮**；多个或没有未决轮都拒绝——"
                                                              "已判定轮的补复核/登记须显式给 --round",
                               "--main-review": "主会话五轴复核文件（产生 verdict 时必填；也可与 --register-only 登记 main findings）",
                               "--main-review-draft": "按本轮已导入报告生成主会话复核待填骨架后退出（必填一个输出路径：`--main-review-draft <文件>`）",
                               "--plan": "逐条 finding 处置（元素形状见 inputs；--plan-draft 生成骨架）", "--unavailable": "不可用声明（与 --plan 互斥）",
                               "--register-only": "只登记复核关闭或主会话 finding：不产生结论、不校验人数/异种"
                                                  "（需 --plan 或 --main-review；关闭的硬条件照旧）",
                               "--gap-acceptance": "人接受覆盖缺口的确认文件"
                                                   "（by/at/quote/source + round + axes）",
                               "--single-reviewer-acceptance": "单 reviewer 判定的留痕降级：人接受残余风险的"
                                                              "确认文件（by/at/quote/source + round + residual_risk）——"
                                                              "不默认；两位异种 reviewer 仍是复杂任务默认要求",
                               "--single-reviewer-acceptance-draft": "生成上述接受文件骨架并写到该路径"
                                                                    "（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                               "--single-reviewer-acceptance-revoke": "撤回单 reviewer 残余风险接受（人签撤回决定文件：by/at/quote/source + revoke_round；"
                                                                      "该轮接受标记 revoked 不删除，之后判定不再复用它；按任务持续有效的复用随之终止）",

                               "--plan-draft": "生成处置数组骨架并写到该路径（当前未关闭 blocking 逐条占位；"
                                               "相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                               "--form-tolerant": "主会话复核只把表单形制问题（sources/finding_refs/"
                                                  "report_review 形状、reliance/notes、缺报告评估）降为 warnings；"
                                                  "覆盖缺口、未关闭 blocking、结构缺失仍硬拒",
                               "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                      "inputs": {"--main-review": {
                                     "task": "任务 id（与 --task 一致）",
                                     "round": "轮次（与 --round 或唯一未决轮一致）",
                                     "axes": "五轴 {range,acceptance,contract,regression,testability}；每轴 "
                                             "{conclusion: pass|fail|uncovered, basis, sources[], finding_refs[]}",
                                     "report_review": "[{slot, reliance: primary|partial|none, notes}]；"
                                                      "reliance=none 不贡献覆盖，partial 只贡献 sources 列出的轴",
                                     "finding_review": "[{finding_id, slot, check: verified|disputed|unable, basis}]；"
                                                       "只有 blocking finding 必须逐条",
                                     "main_findings": "可选：主会话自己提出的 finding 数组",
                                     "skeleton": "先跑 `--main-review-draft <文件>` 取预填骨架（含槽位与轴事实）"},
                                 "--plan": [{"finding_id": "待处置 finding 的 id（必填）",
                                             "round": "提出该 finding 的轮次；同 id 跨轮/跨槽位时必填，否则拒并给候选",
                                             "slot": "该轮导入报告的槽位名（同 round 必填）",
                                             "decision": "accepted|rejected|amended（必填）",
                                             "reason": "处置理由（必填、非空）",
                                             "recheck_by": "复核人（finding_id 可解析即必填，不限 decision；不得等于提出该 finding 的报告槽位）"}],
                                    "校验": "finding_id 必须属已导入报告；只有 accepted 且复核为 verified 的关闭"
                                          "须带可解析 evidence_refs（v/a/f/p/j 或当前锚点差异中的 d:）；"
                                          "rejected/amended 不关闭、不需要证据；unable 的 accepted 不关闭 blocking"},
                      "example": "wf.py review-decide --task \"<id>\" --main-review \"main-review.json\" "
                                 "--gap-acceptance \"gap.json\" --json"},
    # ---- 2026-11-21（五轮审查 P0-1）：help 覆盖补全至全命令面（47/47；upgrade 已移到系统命令）----
    # 参数面以各 handler 实际消费为准；子命令以 dispatch 分支为准。
    "enable": {"purpose": "启用本会话：身份确认 + 激活登记 + 回显绑定对象与代次",
               "args": {"--identity": "可选，仅接受 host（显式确认以宿主标识为准）",
                        "--new-session": "可选：本执行边界显式换新会话身份（宿主无关）。"
                                          "前置＝旧绑定对象已终态，或已暂停/未开工（写权不是前置，不再要求空闲）；"
                                          "保留了 WIP 的对象仍拒绝；旧附件/绑定保留为历史"},
               # 显式信封的字段形状唯一登记处（设计稿 §1.1 入口用法单描述面）：
               # wf-start 等 skill 只写"要携带哪些事实"，不复制这些路径与形状。
               "inputs": {"envelope": {
                   "inputs.generation": "写权代次；缺省取本会话运行态（取得写权时记入）——代次只作诊断投影，不作为写入判定",
                   "session.activation": "启用事实（把 enable 回显的 activation 原样缓存后随每次请求重放）",
                   "session.identity": "provider=host + identity.host_id + identity.session_id（显式模式）",
                   "session.instance_id": "首次绑定生成的实例标识（启用/绑定回显，随请求重放）"}},
               "example": "wf.py enable --new-session --json"},
    "status": {"purpose": "只读总览：绑定对象、阶段、门禁/步骤状态、待决与下一步",
               "args": {"--short": "可选：只输出单行摘要"},
               "example": "wf.py status --json"},
    "gate": {"purpose": "按 due 时点只读核对 required 步骤（不写任何记录）",
             "args": {"--due": "必填：before_execute | before_check | before_archive | after_archive"},
             "example": "wf.py gate --due \"before_archive\" --json"},
    "spec": {"purpose": "读取 spec 规则正文（不依赖 MCP 的本地主路径）",
             "args": {"--file": "单文件：spec 相对路径（如 .wf/spec/guides/x.md）",
                      "--files": "多文件：逗号/分号/换行分隔的项目相对路径；按 spec_output_codepoints "
                                 "对一次加载的总量走降级阶梯（先减本批，余下给索引/短提醒）",
                      "--files-from": "多文件清单：一行一个项目相对路径（路径含空格/逗号时用这个）"},
             "inputs": {"--files": {"paths": "项目相对路径列表（逗号/分号/空白分隔）",
                                    "budget": "取项目配置 spec_output_codepoints（正整数）",
                                    "truncated": "未完整装载的路径；依赖前须逐个 --file 读全",
                                    "single_over": "单个文件超预算时整文件完整输出并标注"}},
             "example": "wf.py spec --files \".wf/spec/index.md,.wf/spec/guides/x.md\""},
    "bind": {"purpose": "把本会话绑定到既有对象（不新建）",
             "args": {"--task": "二选一：任务 id", "--run": "二选一：实例 id", "--takeover": "在途对象已被他会话绑定时，留档旧绑定并由本会话接管（原会话已消失时用）" },
             "example": "wf.py bind --task \"2026-xxxx\" --json"},
    "dep": {"purpose": "任务依赖边维护（建边/删边校验）",
            "args": {"add|rm": "子命令（位置参数）", "--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                     "--prereq": "必填：前置任务 id",
                     "--op": "等价于位置子命令（add|rm，兼容写法）"},
            "example": "wf.py dep add --task \"2026-xxxx\" --prereq \"2026-yyyy\" --json"},
    "inspect": {"purpose": "只读诊断：工作区候选分类、冲突与治理面核对明细",
                "example": "wf.py inspect --json"},
    "ready": {"purpose": "只读：每个活动/暂停任务的 eligible/ready/blockers 与建议（不写记录）",
              "example": "wf.py ready --json"},
    "help": {"purpose": "命令自述：purpose/args/inputs/example 与决定文件示例",
             "args": {"<command>": "可选：命令名；缺省列出全部命令"},
             "example": "wf.py help archive --json"},
    "version": {"purpose": "只读：框架版本与运行环境",
                "example": "wf.py version --json"},
    "confirm-executor": {"purpose": "人显式确认执行器（写本机确认记录，模型不代填）",
                         "args": {"--scope": "必填：system | global | project"},
                         "example": "wf.py confirm-executor --scope \"project\""},
    "definition": {"purpose": "工作流实例定义：prepare 建准备代次（需人授予准备范围）/ validate 静态校验",
                   "args": {"prepare|validate": "子命令", "--id": "必填：工作流定义 id",
                            "--authorization": "prepare：人给出的准备范围授权（choice=准备定义 + scope_paths）",
                            "--authorization-draft": "prepare：只读生成授权文件骨架（含范围摘要）。加 `--out <项目内路径>` 直接落盘（默认不覆盖，覆盖用 `--force`）；不给只打印 facts.draft，抄成文件后用 --authorization 重跑",
                            "--end": "prepare：处置未提交定义并释放准备写权（幂等）",
                            "--disposition": "prepare --end：逐路径去向文件（changes[].object）",
                            "--out": "draft 专用：把骨架写到该路径（相对路径按项目根；只允许项目内；默认不覆盖）",
                            "--force": "与 --out 同用：覆盖已存在的草稿目标"},
                   "inputs": {
                       "--authorization": {"source": "human:<来源>", "at": "时间", "subject": "人读的线索（含定义 id）",
                                           "object_digest": "sha256:准备范围摘要（--authorization-draft 预填）",
                                           "choice": "准备定义", "scope_paths": ["项目相对路径（须覆盖该定义）"],
                                           "reason": "为什么允许准备这份定义、范围是什么"},
                       "--disposition": {"changes": [{"object": "项目相对路径", "action": "commit|delete|retain",
                                                      "risk": "retain 必填", "pending": ["retain 必填的待处置项"]}]}},
                   # 定义文件格式的唯一定位（entry usage 单描述面）：骨架与字段闭集在模板，
                   # 结构问题由 `definition validate` 按 stage 返回；help 不复制第二份 schema。
                   "format": "定义文件 = 唯一 `<!-- wf-definition:v1 -->` 标记 + 紧邻 json 块；"
                             "以 `.wf/templates/user-workflow.md` 为骨架，字段闭集与引用规则由 "
                             "`definition validate` 的 problems[].stage 逐项给出",
                   "example": "wf.py definition prepare --id \"<wf-id>\" --authorization \"auth.json\" --json"},
    # `prepare --end` 结束准备代次：与 `prepare` 同命令，属于同一入口的动作切换（见 args）。
    "run": {"purpose": "实例生命周期：create / advance / pause / resume / locate / finish / terminate",
            "args": {"create": "子命令：建实例并首次绑定",
                     "advance|pause|resume|finish": "子命令（pause 必填理由）",
                     "locate": "子命令：只读回读",
                     "terminate": "子命令：批量处置",
                     "--run": "实例 id（子命令用）", "--creation": "create：创建输入 JSON",
                     "--creation-draft": "create：只读生成创建输入骨架（需 --id；摘要/步骤预填）。加 `--out <项目内路径>` 直接落盘（默认不覆盖，覆盖用 `--force`）；不给只打印 facts.draft，抄成文件后用 --creation 重跑",
                     "--authorization": "create：人确认本次创建的决定文件（choice=创建实例 + 创建输入摘要）",
                     "--authorization-draft": "create：只读生成创建授权骨架（需 --creation；摘要预填）。加 `--out <项目内路径>` 直接落盘（默认不覆盖，覆盖用 `--force`）；不给只打印 facts.draft，抄成文件后用 --authorization 重跑",
                     "--id": "create --creation-draft：工作流定义 id",
                     "--out": "draft 专用（create --creation-draft / --authorization-draft）：把骨架写到该路径"
                              "（相对路径按项目根；只允许项目内；默认不覆盖）",
                     "--force": "与 --out 同用：覆盖已存在的草稿目标",
                     "--decision": "advance/resume：人判决定（可选；subject 须含本实例 id 或 "
                                   "object_digest=run:<本实例 id>，否则视为其他实例的答复）；"
                                   "pause：保留当前任务 WIP 的人签决定（choice=keep，与 --reason 同给；"
                                   "记录后 `writer release` 按同对象 WIP 例外放行，供人离场/换执行边界）；"
                                   "finish：记录组提交授权（人给的 commit 决定，覆盖记录 + 定义快照 + "
                                   "已落盘声明产物；先用 `run finish --draft` 取全路径；不给只落终态并停在 "
                                   "persist_pending、写权不释放）；terminate：记录组提交授权"
                                   "（空计划时是唯一授权通道，与 finish 同形）",
                     "--reason": "pause：暂停原因（必填）", "--plan": "terminate：处置计划 JSON",
                     "--preview": "terminate：只读预览（不落盘）",
                     "--draft": "finish：只读列出记录组（记录 + 定义快照 + 已落盘的声明产物），"
                                "不落盘、不取锁；人据此给覆盖全部路径的 commit 授权"},
            "inputs": {
                "--creation": {"definition_id": "工作流定义 id", "definition_digest": "sha256:确认时的定义字节",
                               "inputs": {"<输入名>": "值（secret_ref 只接受引用）"},
                               "steps": {"<step id>": "可选：applicable|skipped（只写人已明确表态的步骤；必需步骤默认 applicable，可略步骤省略即 deferred，首次推进时由 skip.decision_point 决定）"}},
                "--authorization": {"source": "human:<来源>", "at": "时间", "subject": "人读的线索",
                                    "object_digest": "sha256:创建输入摘要（--authorization-draft 预填）",
                                    "choice": "创建实例", "reason": "为什么确认这组版本/输入/适用性"},
                "--decision": {"advance": "人判步骤的答复：Decision 数组；subject 含该 step id，"
                                          "choice 命中该步骤声明的 choices",
                               "pause": "保留当前任务 WIP：单条 Decision，choice=keep，subject 写对象线索；"
                                        "只登记批准触碰面内的归属未提交路径",
                               "finish": "记录组提交授权：Decision 数组，choice=commit，subject 写精确路径"
                                         "（实例记录与定义快照；一条可写多路径）",
                               "terminate": "记录组提交授权（与 plan 内联决定同列；空计划时唯一通道）"},
                "--plan": {"array": "每个已生成任务一条 {object, decision_ref, reason}",
                           "object": "任务 id",
                           "decision_ref": "内联 Decision（choice=放弃|保留，subject 含任务 id）",
                           "reason": "处置理由",
                           "disposition": "任务有未提交 WIP 时，放弃决定须带逐路径去向"
                                          "（JSON 数组/对象；形状同 task-abandon --disposition）"}},
                "example": "wf.py run locate --run \"<run-id>\" --json"},
    "writer": {"purpose": "项目写入权：acquire 获取 / release 释放（锁内核验）",
               "args": {"acquire|release": "子命令（二者都只影响写权**记录**，不阻断业务写入）"},
        "notes": ["release 只释放**本会话自己**的写权：对象需暂停/未开工/终态；他人持有的记录不被代释（WF_WRITER_BUSY）",
                  "acquire 在他人持有时返回 WF_WRITER_BUSY；写权不是业务写入前置，通常不需要 acquire"],
               "example": "wf.py writer acquire --json"},
    "writer-handover": {"purpose": "写权交接两段式：begin 出交按声明 / accept 接收方核验后授予 / cancel 发起方接收前取消",
                        "args": {"begin|accept|cancel": "子命令（cancel 只需发起方会话，不需 --to/--decision）",
                                 "--to": "begin：接收会话标识（必填，取自接收方 `enable --json` 的 `facts.session_key`）；"
                                         "前置＝发起方先 `task-pause` 保存进度（未暂停会被拒并提示顺序）",
                                 "--decision": "begin：交接决定文件（必填；五字段 source/at/subject/choice/reason；"
                                               "object_digest 不要求——交接对象由写权作用域固定，写了也不消费；"
                                               "choice/subject 建议写清接收会话标识；accept 只核接收者、不收该旗标）",
                                                                }, 
                        "example": "wf.py writer-handover begin --to \"<session-key>\" --decision \"handover.json\" --json"},
    "task-pause": {"purpose": "受控暂停任务（挂起点等实际答复）",
                   "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--reason": "可选：暂停原因"},
                   "example": "wf.py task-pause --task \"2026-xxxx\" --reason \"等人答复\" --json"},
    "task-resume": {"purpose": "解除任务暂停（恢复推进）",
                    "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）"},
                    "example": "wf.py task-resume --task \"2026-xxxx\" --json"},
    "task-replan": {"purpose": "实质规划变更：回 Plan（只做状态迁移，不改写 PRD）",
                    "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "必填：choice=replan 的决定文件"
                                                            "（机械修订走 task-approve，不经本命令）",
                             "--draft": "只读生成 replan 决定草稿；加 --out 直接落盘",
                             "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                             "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "example": "wf.py task-replan --task \"2026-xxxx\" --decision \"replan.json\" --json"},
    "task-rework": {"purpose": "返工：新建返工任务并挂起原任务（继承前置与上下文）",
                    "args": {"--task": "原任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "必填：返工决定文件",
                             "--draft": "只读生成返工决定草稿；加 --out 直接落盘",
                             "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件核写权）",
                             "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "inputs": {"--decision": {
                        "source": "human:<来源>", "at": "时间", "subject": "人读的线索（含原任务 id）",
                        "object_digest": "", "choice": "返工|rework",
                        "reason": "为什么返工、返工范围（必填）"}},
                    "example": "wf.py task-rework --task \"2026-xxxx\" --decision \"rework.json\" --json"},
    "task-replace": {"purpose": "替换：废弃原任务并由新任务承接（支持 --preview）",
                     "args": {"--task": "原任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "必填：替换决定文件",
                              "--preview": "可选：只读预览，不写记录"},
                     "inputs": {"--decision": {
                         "source": "human:<来源>", "at": "时间", "subject": "人读的线索（含原任务与继任者）",
                         "object_digest": "已批准任务：当前批准的对象摘要；未批准任务：当前 PRD 摘要", "choice": "替换",
                         "touch_paths": "必填：继任者 S 的拟触碰面（字符串数组），须覆盖 --preview 给出的 inherited_paths；应用时逐项核对",
                         "reason": "为什么替换、继承范围与后继承接方式"}},
                     "example": "wf.py task-replace --task \"2026-xxxx\" --decision \"r.json\" --preview --json"},
    "task-reassess": {"purpose": "挂起任务复评（单任务复评：核该任务的挂起条件并清挂起（未挂起时幂等返回））",
                      "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）"},
                      "example": "wf.py task-reassess --task \"2026-xxxx\" --json"},
    "task-quarantine": {"purpose": "把开工后新出现、未跟踪、不在批准触碰面的临时路径移到 .wf/.runtime/quarantine（移动不删除，可恢复）",
                        "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--paths": "必填：逗号/分号/换行分隔的项目相对路径"},
                        "example": "wf.py task-quarantine --task \"2026-xxxx\" --paths \"scratch.txt\" --json"},
    "task-attribute": {"purpose": "历史提交归属裁决（已提交改动归属本任务/他人）",
                       "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--commit": "必填：提交 sha",
                                 "--decision": "可选：归属决定（source=human:* 或 ai:*；缺省按提交事实记 ai:task-attribute）"},
                       "example": "wf.py task-attribute --task \"2026-xxxx\" --commit \"<sha>\" --decision \"attribute.json\" --json"},
    "task-curate": {"purpose": "策展：选用 spec 规则并记录目的（停用/释放走 spec-update 的 disable）",
                    "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--spec": "单条规则相对路径（与 --specs/--none 二选一）",
                             "--specs": "多条规则相对路径，逗号分隔（批量策展；与 --spec/--none 二选一）",
                             "--purpose": "必填：选用目的/无相关规则的依据",
                             "--none": "声明本任务无相关规则（不再真空通过 spec-loaded）"},
                    "example": "wf.py task-curate --task \"2026-xxxx\" --spec \".wf/spec/guides/x.md\" "
                               "--purpose \"本轮适用\" --json"},
    "task-abandon": {"purpose": "异常归档（放弃）：逐项去向 + 停止决定",
                     "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--decision": "必填：停止决定",
                              "--disposition": "有未提交改动或需逐项处置时必填：逐项去向计划"
                                               "（形状见下方 inputs）"},
                     "inputs": {"--decision": {
                                    "source": "human:<来源>", "at": "时间",
                                    "subject": "人读的线索（含任务 id 与放弃范围）",
                                    "object_digest": "规划批准的对象摘要（当前版本）",
                                    "choice": "放弃", "reason": "停止决定与逐项去向的依据"},
                                "--disposition": {"changes": [
                         {"object": "覆盖 preview.uncommitted 的路径或 glob（逐项都要覆盖）",
                          "action": "可选：commit|reverse|transfer|retain（retain=保留现状，路径留在工作树并记入 disposition.retained）",
                          "decision_ref": "可选：字符串引用（不是 Decision 对象）；随处置留痕，不参与门禁",
                          "reason": "可选：去向理由（随处置留痕）"}]}},
                     "example": "wf.py task-abandon --task \"2026-xxxx\" --decision \"stop.json\" "
                                "--disposition \"disp.json\" --json"},
    "task-retrospect": {"purpose": "复盘结论留痕（覆盖触发事实集合）",
                        "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）",
                                 "--evidence": "必填：复盘证据文件（conclusion 记入复盘；refs 必须覆盖门禁回显的全部 uncovered_triggers——"
                                                "每条 {kind, ref}，ref 原样使用触发事实的 ref 值（如 debug-ruling-v2-1），"
                                                "缺 refs 或未覆盖时归档前门禁持续报 WF_SEMANTIC_DECISION uncovered_triggers）"},
                        "inputs": {"--evidence": {"conclusion": "复盘结论（必填，字符串）",
                                                  "refs": "触发事实覆盖清单（门禁要求必填）：[{kind: 'debug_repeat', ref: 'debug-ruling-v2-1'}]——"
                                                          "取 status --short / gate 回显的 uncovered_triggers 逐条转写"}},
                        "example": "wf.py task-retrospect --task \"2026-xxxx\" --evidence \"r.json\" --json"},
    "review-accept-unknown": {"purpose": "不可核实证据（unverifiable）的人裁放行/撤销（批次全有或全无；码级留痕）",
                              "args": {"--task": "任务 id（已绑定会话可省略；入口按绑定对象补齐）", "--file": "accept：放行决定文件（必填）",
                                       "--batch": "可选：批量接受", "--revoke": "可选：撤销已接受",
                                       "--round": "可选：目标轮次", "--slot": "可选：目标槽位",
                                       "--digest": "revoke：声明的原文摘要"},
                              # 决定文件形状在此登记（§1.1「入口用法只有一个描述面」）：skill 不再复制该形状，
                              # 只留判断与指针（放行资格、报告损坏时 findings 一并豁免等语义）。
                              "inputs": {"--file": {
                                              "batch": "批次标识（字符串，必填；同批内一致）",
                                              "acceptances": [{"round": "轮次（正整数）",
                                                              "slot": "导入记录里的槽位名",
                                                              "report_digest": "必须等于导入记录登记摘要，不是损坏文件当前摘要；不等整批拒",
                                                              "quote": "人对放行风险的确认原文（必填；能看出知道 findings 被一并豁免）",
                                                              "by": "human:<来源>（必填，必须 human: 前缀）",
                                                              "at": "时间（必填）",
                                                              "source": "来源声明（必填；沿用乙口径写 user-declared）",
                                                              "waive_unknown_findings": "必须 true；缺失即整批拒绝"}],
                                              "校验": "批次全有或全无：任一项不合法即零写入并报 bad_items；"
                                                      "该 (round, slot, report_digest) 必须当前在 unverifiable 里，不做预放行；"
                                                      "complex 的引用证据（release_allowed=false）不可放行，先完成一次新审查；"
                                                      "幂等：同键未撤销未消费回报 already_accepted，不新增"}},
                              "example": "wf.py review-accept-unknown --task \"2026-xxxx\" --file \"u.json\" --json"},
}


def cmd_project(ctx, args):
    """`project --kind open-items|attribution|audit|skeleton --task [--check]`（K8 投影，`--check` 断言等值）。"""
    from . import projection as projection_mod, tasks as tasks_mod

    kind = args.value("--kind")
    if kind not in ("open-items", "attribution", "audit", "skeleton"):
        raise CliError("WF_USAGE_INVALID", {"reason": "unknown projection kind", "kind": kind,
                                          "known": ["open-items", "attribution", "audit", "skeleton"]})
    task_id = args.value("--task")
    if not task_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "project requires --task <id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    if not args.flag("--check"):
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_="投影由记录派生、不落盘；`--check` 可断言重建等值",
                            facts={"kind": kind, "projection": projection_mod.build(ctx, task, kind)})
    facts = projection_mod.check(ctx, task, kind)
    code = "WF_OK" if facts["equal"] else "WF_TARGET_COLLISION"
    return codes.result(code, object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_="等值即投影未漂移；不等值说明缓存/记录已分叉" if facts["equal"]
                        else "按 problems 核对缓存或记录后再重算",
                        facts=facts)


def cmd_verify(ctx, args):
    """`verify resolve --task --id --kind narrow|inspection`（S8/S5b 未核实项处置）。"""
    from . import projection as projection_mod, tasks as tasks_mod

    sub = (args.positional() or [None])[0]
    if sub != "resolve":
        raise CliError("WF_USAGE_INVALID", {"reason": "verify requires resolve", "known": ["resolve"]})
    task_id = args.value("--task")
    acceptance_id = args.value("--id")
    if not task_id or not acceptance_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "verify resolve requires --task <id> --id <acceptance-id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    by = args.value("--by")
    quote = args.value("--quote")
    if not isinstance(by, str) or not by.startswith("human:") or not str(quote or "").strip():
        raise CliError("WF_SEMANTIC_DECISION",
                       {"reason": "verify resolve needs a human attestation",
                        "required": {"--by": "human:<来源>", "--quote": "人的原话"},
                        "exits": ["由人给出 --by human:<来源> 与 --quote（原话）后重跑",
                                  "不要让模型自填 human 署名"]},
                       next_="补齐人的 --by/--quote 后重跑 verify resolve")
    with _lock(ctx.root, hint="verify resolve"):
        _record, holder = tasks_mod.require_held_for(ctx, task_id)
        directory = tasks_mod.task_dir(ctx.root, task_id)
        fresh = records.load_json(os.path.join(directory, "task.json"))
        record, problems = projection_mod.resolve(
            fresh, acceptance_id, kind=args.value("--kind"), evidence=args.value("--evidence"),
            reason=args.value("--reason"), impact=args.value("--impact"),
            compensation=args.value("--compensation"), by=by,
            quote=quote, source="user-declared", at=args.value("--at"))
        if problems:
            raise CliError("WF_SEMANTIC_DECISION",
                           {"problems": problems,
                            "exits": ["补齐四项依据后重跑（required 不接受『接受风险』结案）",
                                      "failed 是已核实缺陷：修复后重检，不能收窄",
                                      "pending 项记录依据后按 task-replan 收窄规划并重批重检",
                                      "按设计稿 §5.6 异常归档"]})
        fresh, action_ref = tasks_mod._start_task_action(
            ctx, directory, fresh, "task.verify.resolve", holder,
            {"task": task_id, "acceptance": acceptance_id}, ["resolve"])
        fresh = tasks_mod._finish_task_action(
            ctx, directory, fresh, "task.verify.resolve", holder,
            {"task": task_id, "acceptance": acceptance_id}, action_ref,
            evidence_refs=[str(acceptance_id)])
    return codes.result("WF_OK", object={"id": task_id, "name": fresh.get("title")},
                        position_=codes.position(scope="task", phase=fresh.get("phase"), task_id=task_id),
                        next_=("处置依据已落档；它不改变当前 Check。要实际收窄 required 验收项："
                               "按 task-replan 修改 PRD 验收口径 → 重新批准 → 重跑 task-check；"
                               "失败项先修复后重检，不能以收窄结案；放弃目标按设计稿 §5.6 异常归档"),
                        facts={"resolution": record, "changes_check": False,
                               })


def cmd_authorize(ctx, args):
    """`authorize record --task <id> --file <决定.json>` / `authorize show --task <id>`。

    K6 五类不可逆动作的**人执行确认入口**：决定文件是人写的，入口把每一类落成
    `authorization-<action>.json`（脱敏后进任务目录=committed，敏感原文留 runtime）。
    守卫（delete/expand/repo_rules/export）只认这些文件，不认"模型说的已获授权"；
    K6 第①类（提交/推送）不经本入口——提交授权唯一通道是 finish 决定的
    `commit_grants`（choice=commit 的授权条目在 finish/stop 归档守卫消费）。
    """
    from . import authorize as authorize_mod, tasks as tasks_mod

    sub = (args.positional() or [None])[0]
    task_id = args.value("--task")
    if not task_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "authorize requires --task <id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    directory = tasks_mod.task_dir(ctx.root, task_id)
    if sub == "show":
        # record_log 消费点（十三→十五轮 P2-1/P2-2）：show 是机制稿登记的审计视图——
        # 折叠计数必须在此可见（否则"计数可见"的声明边界不成立）；export 的当前生效范围
        # 一并投影，审计不必打开 JSON 原件。键名按形状命名：records 为对象（digest+log+计数）。
        def _projection(action):
            stored = authorize_mod.require(directory, action) or {}
            entry = {"original_digest": stored.get("original_digest"),
                     "record_log": stored.get("record_log") or []}
            if stored.get("record_log_truncated"):
                entry["record_log_truncated"] = stored["record_log_truncated"]
            if stored.get("materials") is not None:
                entry["materials"] = stored["materials"]
                entry["scope_digest"] = stored.get("scope_digest")
            return entry

        found = {action: _projection(action) for action in authorize_mod.ACTIONS
                 if authorize_mod.require(directory, action) is not None}
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_="缺哪一类就用 authorize record 补哪一类",
                            facts={"recorded": {name: digest for name, digest in found.items() if digest},
                                   "actions": dict(authorize_mod.ACTIONS)})
    if sub != "record":
        raise CliError("WF_USAGE_INVALID", {"reason": "authorize requires record|show",
                                          "known": ["record", "show"]})
    if args.flag("--draft"):
        # 三轮三审 b9：人签确认文件的只读骨架（与 task-approve --draft 同型）——
        # 只打印不落盘；TODO 占位照抄会被入口预检拒（quote/by 缺失即拒）。
        draft = []
        for action, action_zh in authorize_mod.ACTIONS.items():
            entry = {"choice": action,
                     "task": task_id,
                     "paths": ["TODO（人填写：本确认覆盖的具体路径/glob）"],
                     "quote": "TODO（人填写：谁在什么范围确认了什么）",
                     "by": "TODO human:<来源>",
                     "at": records.now_str(),
                     "source": "user-declared",
                     "reason": f"TODO（人填写：为什么需要{action_zh}确认；不需要的条目删除）"}
            if action == "export":
                entry["materials"] = ["diff", "requirement", "test_results"]
            draft.append(entry)
        out = args.value("--out")
        written = None
        if out:
            written = tasks_mod.write_draft_checked(ctx, task_id, out, draft,
                                                    force=args.flag("--force"))
        facts = {"draft": draft}
        if written:
            facts["path"] = written
            facts["written"] = written
            next_ = f"草稿已写到 {written}；按需保留条目、填 TODO 后以 authorize record --file {written} 落档"
        else:
            next_ = "人按需保留条目、填 TODO 后存成文件，再 authorize record --file 落档；要直接落盘用 --out <路径>"
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_=next_,
                            facts=facts)
    file_value = args.value("--file")
    if not file_value:
        raise CliError("WF_USAGE_INVALID", {"reason": "authorize record requires --file <决定.json>"})
    loaded = records.load_json(file_value if os.path.isabs(file_value) else join(ctx.root, file_value))
    entries = loaded if isinstance(loaded, list) else [loaded]
    recorded = []
    with _lock(ctx.root, hint="authorize record"):
        _record, holder = tasks_mod.require_held_for(ctx, task_id)
        fresh = records.load_json(os.path.join(directory, "task.json"))
        for entry in entries:
            if not isinstance(entry, dict):
                raise CliError("WF_PATH_INVALID", {"reason": "each entry must be an object"})
            action = entry.get("choice") or entry.get("action")
            if action not in authorize_mod.ACTIONS:
                raise CliError("WF_PATH_INVALID",
                               {"reason": "unknown action in decision file", "action": action,
                                "known": sorted(authorize_mod.ACTIONS)})
            if not str(entry.get("quote") or "").strip():
                raise CliError("WF_SEMANTIC_DECISION",
                               {"reason": "确认必须带人的 quote（谁在什么范围确认了什么）",
                                "action": action})
            # 乙口径：K6 的信任根不能只靠"决定文件里有 quote"。要求显式的来源声明
            # （`source: user-declared` + `by: human:<来源>`），并在入库副本里留下摘要可审计。
            # `by` 必须由决定文件显式给出：不从 `source` 合成 `human:<source>`——
            # 那会让"谁给的"退化成"写了 source 字段"，且入库副本反而没有 `by`
            # （attestation 的 REQUIRED_FIELDS 本就要求它）。
            _problems = attestation_mod.problems_of(
                {"by": entry.get("by"), "at": entry.get("at"), "quote": entry.get("quote"),
                 "source": entry.get("source")}, action=action)
            if _problems:
                raise CliError("WF_SEMANTIC_DECISION",
                               {"reason": '授权确认要能指明"谁给的"（乙口径：by=human:<来源>）',
                                "action": action, "problems": _problems,
                                "exits": ["在决定文件里补 by: human:<来源> 与 source: user-declared",
                                          "由人重写该决定文件（AI 不得代写）"]})
            if action == "export":
                # 外发授权必须绑定"本次范围"：任务 + 材料类集合。任务缺省取本次记录所在任务，
                # 材料类必须显式——否则旧授权会被复用给新增材料。
                entry = dict(entry)
                entry.setdefault("task", task_id)
                _scope_problems = authorize_mod.export_decision_problems(entry)
                if _scope_problems:
                    raise CliError("WF_SEMANTIC_DECISION",
                                   {"reason": "外发确认必须写明任务与材料类集合",
                                    "action": action, "problems": _scope_problems,
                                    "known_materials": list(authorize_mod.EXPORT_MATERIALS),
                                    "exits": ["在决定文件里补 task 与 materials"
                                              "（例如 [\"diff\",\"requirement\",\"test_results\"]）后重跑",
                                              "由人重写该决定文件（AI 不得代写）"]})
            info = authorize_mod.record_authorization(
                directory, action, entry,
                raw_copy_dir=join(ctx.root, ".wf/.runtime/decisions"), root=ctx.root)
            recorded.append({"action": action, "path": os.path.relpath(info["path"], str(ctx.root)),
                             "digest": info["digest"]})
        fresh, action_ref = tasks_mod._start_task_action(
            ctx, directory, fresh, "task.authorize", holder, {"task": task_id}, ["record"])
        fresh = tasks_mod._finish_task_action(
            ctx, directory, fresh, "task.authorize", holder, {"task": task_id}, action_ref,
            evidence_refs=[item["path"] for item in recorded])
    return codes.result("WF_OK", object={"id": task_id, "name": fresh.get("title")},
                        position_=codes.position(scope="task", phase=fresh.get("phase"), task_id=task_id),
                        next_="按需要继续推进；守卫会认这些确认",
                        facts={"recorded": recorded})


def cmd_sampling(ctx, args):
    """`sampling pick --task`（冻结事件集 + 选样）/ `sampling report`（试点期统计，只读）。"""
    from . import judgments as judgments_mod, sampling as sampling_mod, tasks as tasks_mod

    sub = (args.positional() or [None])[0]
    if sub == "report":
        tasks = [task for _directory, task in tasks_mod.iter_tasks(ctx.root)]
        history = sampling_mod.history_from_tasks(tasks)
        return codes.result("WF_OK", position_=codes.position(scope="task"),
                            next_="按统计决定保留/降频/取消；样本不足时门槛不激活",
                            facts={"report": sampling_mod.report(history), "history": history})
    if sub == "evaluate":
        task_id = args.value("--task")
        file_value = args.value("--file")
        if not task_id or not file_value:
            raise CliError("WF_PATH_INVALID",
                           {"reason": "sampling evaluate requires --task <id> --file <评价.json>"})
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        path_value = file_value if os.path.isabs(file_value) else join(ctx.root, file_value)
        evaluations = records.load_json(path_value)
        if not isinstance(evaluations, dict):
            # 此前把数组喂给 `dict(...)`：TypeError 冒到 main 的兜底 70，用户只看到
            # "dictionary update sequence element #0 has length 5; 2 is required"。
            raise CliError("WF_RECORD_INVALID",
                           {"reason": "评估文件必须是 JSON 对象（不是数组）", "path": path_value,
                            "actual": type(evaluations).__name__,
                            "shape": {"<class>:<event>": "ok | wrong | missing"}},
                           next_="按 `wf help sampling` 的 inputs 形状写评估对象后重试")
        selection = sampling_mod.selection(task)
        if not selection["picks"]:
            raise CliError("WF_SEMANTIC_DECISION",
                           {"reason": "还没有落盘的选样：先跑 sampling pick --freeze",
                            "exits": ["跑 `wf sampling pick --task %s --freeze` 后重入" % task_id]})
        with _lock(ctx.root, hint="sampling evaluate"):
            _record, holder = tasks_mod.require_held_for(ctx, task_id)
            directory = tasks_mod.task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(directory, "task.json"))
            _payload, _digest, _problems = attestation_mod.load(
                resolve_input_path(args.value("--attestation")), action="sampling.evaluate")
            if _problems:
                raise CliError("WF_SEMANTIC_DECISION",
                               {"reason": "抽样评价要有人确认（否则等于 AI 给自己打分）",
                                "problems": _problems,
                                "exits": ["让人确认评价结果后用 --attestation 传入确认文件",
                                          "没有人确认就不写结果：未评价的选样不会计入样本（不会变成假成功）"]},
                               next_="由人给出确认文件后再执行本命令")
            evaluations = dict(evaluations or {})
            evaluations["__attestation__"] = attestation_mod.stamp(_payload, _digest)
            state = sampling_mod.record_result(task, sampling_mod.selection(task)["picks"],
                                               evaluations if isinstance(evaluations, dict) else {})
            task, action = tasks_mod._start_task_action(
                ctx, directory, task, "task.sampling.evaluate", holder,
                {"task": task_id}, ["record_evaluations"])
            records.write_json(os.path.join(directory, "task.json"), task)
            task = tasks_mod._finish_task_action(
                ctx, directory, task, "task.sampling.evaluate", holder,
                {"task": task_id}, action)
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_="强化期由人的声明结束（sampling reviewed）",
                            facts={"results": state.get("results")})
    if sub == "confirm":
        # 4.6/S6：规模确认此前**没有任何入口**（`scale.record` 是死代码，`history_max` 永远为 None，
        # 预览永远提示"首个任务收工须确认一次"却无从确认）。这里补上唯一的写入路径。
        task_id = args.value("--task")
        if not task_id:
            raise CliError("WF_USAGE_INVALID", {"reason": "sampling confirm requires --task <id>"})
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        with _lock(ctx.root, hint="sampling confirm"):
            _record, holder = tasks_mod.require_held_for(ctx, task_id)
            directory = tasks_mod.task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(directory, "task.json"))
            from . import scale as scale_mod

            current = scale_mod.changes_since(ctx, task)
            _quote = args.value("--quote")
            if not str(_quote or "").strip():
                raise CliError("WF_RECORD_INVALID",
                               {"reason": "sampling confirm requires --quote (the human's actual words)",
                                "exits": ["由人给出原话后用 --quote 重跑；机制不代写人的确认"]},
                               next_="补人的 --quote 后重跑 sampling confirm")
            payload = scale_mod.record(task, current, by="human", quote=_quote)
            task, action = tasks_mod._start_task_action(
                ctx, directory, task, "task.scale.confirm", holder,
                {"net": payload.get("confirmed_net")}, ["record_confirm"])
            records.write_json(os.path.join(directory, "task.json"), task)
            task = tasks_mod._finish_task_action(
                ctx, directory, task, "task.scale.confirm", holder,
                {"net": payload.get("confirmed_net")}, action)
            task = records.load_json(os.path.join(directory, "task.json"))
        return codes.result("WF_OK", facts={"cumulative": payload})

    if sub == "reviewed":
        task_id = args.value("--task")
        if not task_id:
            raise CliError("WF_USAGE_INVALID", {"reason": "sampling reviewed requires --task <id>"})
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        with _lock(ctx.root, hint="sampling reviewed"):
            _record, holder = tasks_mod.require_held_for(ctx, task_id)
            directory = tasks_mod.task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(directory, "task.json"))
            _payload, _digest, _problems = attestation_mod.load(
                resolve_input_path(args.value("--attestation")), action="sampling.reviewed")
            if _problems:
                raise CliError("WF_SEMANTIC_DECISION",
                               {"reason": "'人已看过预览'必须由人给出确认文件（乙口径）",
                                "problems": _problems,
                                "exits": ["让人把确认写成 JSON（by/at/quote/source）后用 --attestation 传入",
                                          "无人可确认时不要结束强化期：按 §0.2 顺手记失败并写根因"]},
                               next_="由人给出确认文件后再执行本命令")
            declaration = sampling_mod.mark_reviewed(
                task, quote=_payload.get("quote"),
                attestation=attestation_mod.stamp(_payload, _digest))
            task, action = tasks_mod._start_task_action(
                ctx, directory, task, "task.sampling.reviewed", holder,
                {"task": task_id}, ["record_review"])
            records.write_json(os.path.join(directory, "task.json"), task)
            task = tasks_mod._finish_task_action(
                ctx, directory, task, "task.sampling.reviewed", holder,
                {"task": task_id}, action)
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_="强化期由本次人声明结束", facts={"reviewed": declaration})
    if sub != "pick":
        raise CliError("WF_USAGE_INVALID", {"reason": "sampling requires pick|report|evaluate|reviewed|confirm",
                                          "known": ["pick", "report", "evaluate", "reviewed", "confirm"]})
    task_id = args.value("--task")
    if not task_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "sampling pick requires --task <id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    facts = judgments_mod.skeleton(ctx, task)
    state = sampling_mod.frozen(task)
    if not state.get("seed"):
        if not args.flag("--freeze"):
            raise CliError("WF_SEMANTIC_DECISION",
                           {"reason": "事件集与种子尚未冻结：收工预览时先冻结再抽",
                            "exits": ["加 --freeze 冻结事件集与种子后选样"]},
                           next_="冻结写进任务记录（committed），此后 AI 改 judgments 不影响选样")
        with _lock(ctx.root, hint="sampling freeze"):
            _record, holder = tasks_mod.require_held_for(ctx, task_id)
            directory = tasks_mod.task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(directory, "task.json"))
            facts = judgments_mod.skeleton(ctx, task)
            state = sampling_mod.freeze(task, facts)
            task, action = tasks_mod._start_task_action(
                ctx, directory, task, "task.sampling.freeze", holder,
                {"task": task_id}, ["freeze_events"])
            records.write_json(os.path.join(directory, "task.json"), task)
            task = tasks_mod._finish_task_action(
                ctx, directory, task, "task.sampling.freeze", holder,
                {"task": task_id}, action)
    _all_tasks = [item for _directory, item in tasks_mod.iter_tasks(ctx.root)]
    history = sampling_mod.history_from_tasks(_all_tasks)
    open_items = __import__("wflib.review", fromlist=["review"]).open_findings(ctx, task)
    picks = sampling_mod.select_for(task, history, first_task=sampling_mod.is_first_task(_all_tasks),
                                    open_blocking=bool(open_items["blocking"]))
    # 选样必须落盘：门禁 `task.sampled` 读的是记录里的 picks，只回显等于没抽（P1 死锁根因）
    if (picks or {}).get("picks") and not sampling_mod.selection(task)["picks"]:
        with _lock(ctx.root, hint="sampling picks"):
            _record, holder = tasks_mod.require_held_for(ctx, task_id)
            directory = tasks_mod.task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(directory, "task.json"))
            sampling_mod.record_picks(task, picks["picks"])
            task, action = tasks_mod._start_task_action(
                ctx, directory, task, "task.sampling.freeze", holder,
                {"task": task_id}, ["freeze_events", "record_picks"])
            records.write_json(os.path.join(directory, "task.json"), task)
            task = tasks_mod._finish_task_action(
                ctx, directory, task, "task.sampling.freeze", holder,
                {"task": task_id}, action, evidence_refs=[str(len(picks["picks"]))])
            state = sampling_mod.frozen(task)
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_="人只评抽到的这两条（结论对/错 × 依据充分/不充分）；用 "
                              "`sampling evaluate --task <id> --file <评估.json> --attestation <人确认文件>` 落结果",
                        facts={"seed": state.get("seed"), "selection": picks,
                               "backfill": sampling_mod.backfill_status(
                                   (picks or {}).get("picks") or [], task.get("judgments") or []),
                               "preview_line": "本次抽样：" + "、".join(
                                   f"{item['class']}（{item['rule']}）" for item in (picks or {}).get("picks") or [])})


def cmd_prefs(ctx, args):
    """`prefs set --kind <类> --value ask_always|ai_decides` / `prefs show`（偏好只在本机）。"""
    from . import judgments as judgments_mod

    sub = (args.positional() or [None])[0]
    if sub == "show":
        prefs = judgments_mod.load_prefs(ctx.root)
        return codes.result("WF_OK", position_=codes.position(scope="task"),
                            next_="缺失的类按默认（ai_decides）处理；ask_always 的类一律交人",
                            facts={"prefs": prefs, "kinds": list(judgments_mod.KINDS),
                                   "path": judgments_mod.prefs_path(ctx.root)})
    if sub != "set":
        raise CliError("WF_USAGE_INVALID", {"reason": "prefs requires set|show", "known": ["set", "show"]})
    kind = args.value("--kind")
    value = args.value("--value")
    if not kind or not value:
        raise CliError("WF_USAGE_INVALID", {"reason": "prefs set requires --kind <类> --value <值>"})
    if kind not in judgments_mod.KINDS:
        raise CliError("WF_USAGE_INVALID", {"reason": "unknown judgment kind", "kind": kind,
                                           "known": list(judgments_mod.KINDS)})
    if value not in judgments_mod.PREFS:
        raise CliError("WF_USAGE_INVALID", {"reason": "preference must be one of the registered values",
                                           "value": value, "known": list(judgments_mod.PREFS)})
    decision_path = args.value("--decision")
    if not decision_path:
        raise CliError("WF_SEMANTIC_DECISION",
                       {"reason": "prefs set is a local user preference; a human decision file is required",
                        "exits": [f"写一条 human:<来源> 的决定文件（choice 必须是本次要设的 {value}）后用 --decision 重跑"]})
    decisions = _load_decision(decision_path)
    # 人签必须绑定本次取值：决定文件的 choice 是偏好值域本身，不是自由形状的橡皮章。
    if not any(str(item.get("choice") or "").strip() == value for item in decisions):
        raise CliError("WF_RECORD_INVALID",
                       {"reason": "decision choice does not match the preference being set",
                        "value": value,
                        "choices": [str(item.get("choice") or "") for item in decisions],
                        "exits": [f"把决定文件的 choice 写成 {value}（与 --value 一致）后重跑",
                                  "同一决定文件不能复用到另一种偏好"]})
    prefs = judgments_mod.set_pref(ctx.root, kind, value)
    return codes.result("WF_OK", position_=codes.position(scope="task"),
                        next_="偏好只在本机，不入库；ask_always 的类会强制交人",
                        facts={"prefs": prefs})


def cmd_judgments(ctx, args):
    """`judgments add --task <id> --file <json>` / `judgments show --task <id>`（只读渲染）。"""
    from . import judgments as judgments_mod, tasks as tasks_mod

    sub = (args.positional() or [None])[0]
    task_id = args.value("--task")
    if not task_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "judgments requires --task <id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    if sub == "show":
        facts = judgments_mod.skeleton(ctx, task)
        from . import review as review_mod, sampling as sampling_mod

        state = sampling_mod.frozen(task)
        sampling_line = None
        if state.get("seed"):
            _all = [item for _d, item in tasks_mod.iter_tasks(ctx.root)]
            picked = sampling_mod.select_for(
                task, sampling_mod.history_from_tasks(_all),
                first_task=sampling_mod.is_first_task(_all),
                open_blocking=bool(review_mod.open_findings(ctx, task)["blocking"]))
            if picked and picked.get("picks"):
                sampling_line = "本次抽样：" + "、".join(
                    f"{item['class']}（{item['rule']}）" for item in picked["picks"])
        else:
            sampling_line = "本次抽样：尚未冻结事件集与种子（收工前用 `sampling pick --freeze` 冻结后再抽）"
        if state.get("seed"):
            backfill = sampling_mod.backfill_status((picked or {}).get("picks") or [],
                                                    task.get("judgments") or [])
            if backfill["missing"]:
                sampling_line += (f"\n[补写]    抽到 {backfill['count']} 条无对应判断（漏报失败）："
                                  "需补写两条（漏报说明 + 该类判断，带 backfill，原失败记录保留）")
            if backfill["over_limit"]:
                sampling_line += "\n[二次失败] 补写超过 2 条：记失败 + 写根因，由人裁"
        return codes.result(
            "WF_OK", object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
            next_="按预览逐条核对；被驳回未处置项只能 resolved 或由你 waived",
            facts={"preview": judgments_mod.render_preview(task, facts, sampling_line=sampling_line,
                                                                    root=ctx.root),
                   "judgments": task.get("judgments") or [], "skeleton": facts},
        )
    if sub != "add":
        raise CliError("WF_USAGE_INVALID", {"reason": "judgments requires add|show", "known": ["add", "show"]})
    if args.flag("--draft"):
        # 五轮审查 b5 尾项：判断条目只读骨架（kind 列全合法类，TODO 占位照抄会被校验拒）
        draft = {"kind": "TODO（人填：" + "、".join(judgments_mod.KINDS) + "）",
                 "decision": "TODO（判断内容/归属去向）",
                 "basis": "TODO（依据：留下可核实的理由，不规定结论）",
                 "outcome": "applied",
                 "by": "human",
                 "at": records.now_str(),
                 "note": "TODO 与非法 kind 在 validate 处被拒；escalated 才必须写 escalated_question"}
        out = args.value("--out")
        written = None
        if out:
            written = tasks_mod.write_draft_checked(ctx, task_id, out, draft,
                                                    force=args.flag("--force"))
        facts = {"draft": draft, "known_kinds": list(judgments_mod.KINDS)}
        if written:
            facts["path"] = written
            facts["written"] = written
            next_ = f"草稿已写到 {written}；填完 TODO 后以 `judgments add --task <id> --file {written}` 入库"
        else:
            next_ = "填完 TODO 存成 JSON 文件，再 `judgments add --task <id> --file <文件>` 入库；要直接落盘用 --out <路径>"
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_=next_,
                            facts=facts)
    path_value = args.value("--file")
    if not path_value:
        raise CliError("WF_USAGE_INVALID", {"reason": "judgments add requires --file <json>"})
    entry = records.load_json(path_value if os.path.isabs(path_value) else join(ctx.root, path_value))
    if not isinstance(entry, dict):
        # 路径本身有效，是内容形状不成立：用记录类原因码（此前报 WF_PATH_INVALID，出口词不达意）。
        raise CliError("WF_RECORD_INVALID",
                       {"reason": "判断文件必须是单个 JSON 对象（不是数组）", "path": path_value,
                        "actual": type(entry).__name__},
                       next_="按 `wf help judgments` 的 --draft 骨架写单个对象后重试")
    with _lock(ctx.root, hint="judgments add"):
        _record, holder = tasks_mod.require_held_for(ctx, task_id)
        directory = tasks_mod.task_dir(ctx.root, task_id)
        fresh = records.load_json(os.path.join(directory, "task.json"))
        facts = judgments_mod.skeleton(ctx, fresh)
        # 豁免要带人给出的确认摘要（乙口径）：`waived_by: human:` 只是字符串约定
        if isinstance(entry, dict) and str(entry.get("waived_by") or "").startswith("human:"):
            _payload, _digest, _problems = attestation_mod.load(
                resolve_input_path(args.value("--attestation")), action="waive")
            if _problems:
                raise CliError("WF_SEMANTIC_DECISION",
                               {"reason": "豁免必须由人给出确认文件（乙口径）",
                                "problems": _problems,
                                "exits": ["让人把确认写成 JSON（by/at/quote/source）后用 --attestation 传入",
                                          "人认为无需豁免就删掉 waived_by 字段"]},
                               next_="由人给出确认文件后重跑本命令")
            entry = dict(entry)
            entry["waiver"] = attestation_mod.stamp(_payload, _digest)
        record, problems = judgments_mod.append(fresh, entry, facts)
        if problems:
            raise CliError("WF_SEMANTIC_DECISION",
                           {"problems": problems,
                            "exits": ["按 problems 改字段或改引用（引用只能取骨架里的 id）",
                                      "判断不了就把 outcome 改成 escalated 并写清问题"]},
                           next_="补齐后重跑；框架不判断 decision 对不对，只核对引用与字段")
        fresh, action = tasks_mod._start_task_action(ctx, directory, fresh, "task.judge", holder,
                                                     {"task": task_id, "judgment": record.get("id")},
                                                     ["append"])
        fresh = tasks_mod._finish_task_action(ctx, directory, fresh, "task.judge", holder,
                                                         {"task": task_id, "judgment": record.get("id")},
                                                         action)
    return codes.result(
        "WF_OK", object={"id": task_id, "name": fresh.get("title")},
        position_=codes.position(scope="task", phase=fresh.get("phase"), task_id=task_id),
        next_="继续判断或收工时看 `judgments show`",
        facts={"judgment": record},
    )


def cmd_lint(ctx, args):
    """`lint report --file <path> [--task <id>]`：一次性全量预检（不是门禁）。"""
    from . import review as review_mod, tasks as tasks_mod

    what = (args.positional() or [None])[0]
    if what != "report":
        raise CliError("WF_USAGE_INVALID", {"reason": "lint requires `report`", "known": ["report"]})
    path = args.value("--file")
    if not path:
        raise CliError("WF_USAGE_INVALID", {"reason": "lint report requires --file <path>"})
    target = path if os.path.isabs(path) else join(ctx.root, path)
    try:
        with open(target, "r", encoding="utf-8") as handle:
            text_value = handle.read()
    except FileNotFoundError:
        raise CliError("WF_TARGET_MISSING", {"reason": "report file not found", "path": path})
    except OSError as exc:
        raise CliError("WF_PATH_INVALID", {"reason": f"report unreadable: {exc}", "path": path})
    task = None
    task_id = args.value("--task")
    if (not task_id and re.search(r'"materials"\s*:', text_value)
            and re.search(r'"identity"\s*:\s*"sha256:[0-9a-f]{64}"', text_value)):
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "lint report sees materials.identity but no --task to resolve the round",
                        "exits": ["补 --task <任务 id> 后重跑 lint report"]})
    if task_id:
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    facts = review_mod.lint_report(ctx, task, text_value)
    return codes.result(
        "WF_OK" if facts["ok"] else "WF_REVIEW_INVALID",
        object={"id": (task or {}).get("id"), "name": (task or {}).get("title"), "file": path},
        position_=codes.position(scope="task", phase=(task or {}).get("phase")),
        next_="按 problems 一次改全后重跑；lint 通过不等于门禁通过（锚点/材料/人数在导入与判定处核）",
        facts=facts,
    )


def cmd_review_accept_unknown(ctx, args):
    """人裁放行（⑥）：决定文件整批提交或撤销；只标记，不删除。"""
    from . import review as review_mod
    from . import tasks as tasks_mod

    task_id = args.value("--task")
    if not task_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "review-accept-unknown requires --task <id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    round_no = args.value("--round")
    try:
        return review_mod.accept_unknown(
            ctx, task, args.value("--file"),
            revoke=bool(args.flag("--revoke")), batch=args.value("--batch"),
            round_no=int(round_no) if round_no not in (None, "") else None,
            slot=args.value("--slot"), digest=args.value("--digest"))
    except review_mod.ReviewError as exc:
        raise CliError(exc.code, exc.facts)


def _short_check(ctx, task):
    """`--short` 的 check 投影（B2）：报"能不能用"，不报记录的 `result`。

    记录的 `result` 是**当时**的结论；锚点漂移/失效之后它仍是 `pass`，直接显示会与事实
    矛盾。派生值来自 `gates.check_validity`（与门禁同一个函数），原始值另列 `check_result`
    供追溯。
    """
    from . import gates as gates_mod

    validity = gates_mod.check_validity(ctx, task)
    if validity["valid"]:
        token = "usable"
    else:
        token = ((validity.get("blockers") or [None])[0]
                 or validity.get("code") or "invalid")
    return {"check": token, "check_result": (task.get("check") or {}).get("result")}


def cmd_review_status(ctx, args):
    """`review-status`：审查到位状态（S9；只读，人不必再当传声筒）。"""
    from . import review as review_mod, tasks as tasks_mod

    task_id = args.value("--task")
    if not task_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "review-status requires --task <id>"})
    task = tasks_mod.load_task(ctx.root, task_id)
    if task is None:
        raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    round_no = args.value("--round")
    try:
        facts = review_mod.status_of_round(ctx, task, int(round_no) if round_no else None)
    except review_mod.ReviewError as exc:
        raise CliError(exc.code, exc.facts)
    # A9：无法归属到精确身份的历史处置**不关闭**任何 finding，在这里单列待人裁
    facts["pending_dispositions"] = review_mod.open_findings(ctx, task)["ambiguous"]
    # 审查入口的前置事实（对象终态 / 外部审查是否必需）：只读投影，供只看 JSON 的调用方核对。
    # 与 review.launch 的首报共用 `review.round_entry_gate`（同一判定，不在这里另写一套）。
    gate = review_mod.round_entry_gate(task)
    facts["entry_gate"] = gate
    # A6（三轮二审）：实施宿主与最近 launch 的实施 CLI 是否一致是可稳定计算的客观事实——
    # 换宿主后未重新 launch 时提前可见（F18 残余），不留给 AI 临场发现。
    latest_launch_cli = None
    for entry in (task.get("reviews") or {}).get("launches") or []:
        if isinstance(entry, dict) and int(entry.get("round") or 0) == facts["round"]:
            latest_launch_cli = review_mod.review_cli(entry.get("implementation_cli"))
    facts["implementation_cli_of_round"] = latest_launch_cli
    # B1：status 只报材料与资格，不承诺判定资格（结论只能由 review-decide 产生）
    coverage = facts.get("coverage") or {}
    uncovered = list(coverage.get("uncovered") or [])
    accepted = set(coverage.get("accepted") or [])
    result_record = (task.get("reviews") or {}).get("result") or {}
    _round_imported = [item for item in (task.get("reviews") or {}).get("imported") or []
                       if isinstance(item, dict) and int(item.get("round") or 0) == facts["round"]]
    _materials_identity = review_mod.round_materials_identity(ctx, task, facts["round"])
    # 基线口径与 decide/check_next_hint 同一实现（review.round_materials_basis）
    _basis = review_mod.round_materials_basis(_round_imported, _materials_identity)
    material_stale = [str(item.get("slot")) for item in _basis["live_mismatch"]]
    restored_only = [str(item.get("slot")) for item in _basis["restored"]]
    mixed = _basis["mixed"]
    pending_import = list(facts.get("ready_to_import") or [])
    import_note = (("；另有报告已写完待导入（%s）：导入不改变上述基线问题，按上面处置"
                    % ", ".join(pending_import)) if pending_import else "")
    materials_state = (facts.get("materials") or {}).get("state")
    materials_present = list((facts.get("materials") or {}).get("present") or [])
    waiting = sorted(set(facts["missing"]) | set(facts["writing"]) | set(facts["staged_unknown"]))
    # decide 的 drift 豁免判据（唯一实现）：全部 restored 或无身份才是历史轮。
    history_round = review_mod.round_is_history(_round_imported)
    if gate["terminal"]:
        # 终态对象：无论此前有没有判定，都不能再发起或重判（2026-11-25 第四轮复审 F2）。
        # 本轮事实上面的 facts 照常报告；这里只固定出口。
        next_ = ("对象已归档：审查轮次已关闭，不再发起或重判；结论看归档记录；"
                 "需要再审请对新对象（新任务）发起")
    elif result_record.get("round") == facts["round"]:
        # 已判定轮优先：资格/材料分支对已判轮只会给出不可修复或重复轮次的出口。
        if result_record.get("verdict") == "fail":
            next_ = ("本轮已 fail：先核实是否误报/漏处置；误报可在本轮用 --plan + --main-review "
                     "同轮重判，已实质修复则重跑 Check 后发新轮")
            if materials_state == "drift" or _materials_identity is None:
                next_ += ("；同轮重判前必须先把原字节放回材料目录（drift）或恢复材料（缺失），"
                          "否则只能开新一轮")
        else:
            next_ = "本轮已产生判定；如需改结论请开新一轮（review-launch），不覆盖已判轮次"
    elif materials_state == "drift" and (pending_import or not history_round):
        # 材料在物化后被改动：live 报告必被 decide 拒；有报告待导入时 import 也会拒。
        next_ = ("本轮材料在物化后被改动（drift）：有备份就把原字节放回材料目录并重跑"
                 "review-context；没有备份则删 materials/ 下内容与 manifest 后重跑 review-context "
                 "重建（同 Check 身份会逐字节复现，原报告继续有效），再 review-decide；"
                 + ("待导入报告（%s）也要等材料重建后再 review-import；" % ", ".join(pending_import)
                    if pending_import else "")
                 + "只有锚点或交付面/规格已变才需重写报告/开新一轮；"
                 "直接 review-decide 会被拒")
    elif materials_state == "drift" and history_round:
        # 全部 restored/无身份：drift 不阻断 decide；仍可放回原字节恢复可核身份。
        if waiting:
            next_ = ("本轮材料在物化后被改动（drift），报告都是还原记录/无现场身份的历史证据，"
                     "但还有槽位未到（%s）：等齐后再 review-decide" % ", ".join(waiting))
        else:
            next_ = ("本轮材料在物化后被改动（drift），但报告都是还原记录/无现场身份的历史证据："
                     "可直接 review-decide")
        next_ += "；要恢复可核身份就把原字节放回材料目录并重跑 review-context"
    elif materials_state == "unmaterialized" and materials_present:
        next_ = ("本轮材料包不完整（缺必需文件）：删除 materials/ 下全部内容后重跑 review-context "
                 "按当前 Check 重建（同 Check 身份会复现）；不要按旧包采纳")
        if pending_import:
            next_ += "，重建后先 review-import（%s）" % ", ".join(pending_import)
        if waiting:
            next_ += "，等槽位到齐（%s）" % ", ".join(waiting)
        next_ += "，再 review-decide" + import_note
    elif _materials_identity is None and (material_stale or restored_only):
        # 当前轮没有材料身份，但报告绑着身份（含 restore）：材料目录被清/丢失或只剩旧包。
        if materials_state in ("legacy", "legacy_adopted"):
            next_ = ("当前无材料身份（目录仍在、缺 manifest 或按现场字节采纳）：重跑 review-context "
                     "采纳现场字节（现场字节未改过时身份会复现，原报告继续有效；采纳沿用导入记录的"
                     "被审 check_id；字节改过才需重写/新轮）")
            if pending_import:
                next_ += "，先 review-import（%s）" % ", ".join(pending_import)
            if waiting:
                next_ += "，等槽位到齐（%s）" % ", ".join(waiting)
            next_ += ("，再 review-decide" if (pending_import or waiting) else "后直接 review-decide")
            next_ += "；有备份也可放回原字节" + import_note
        elif material_stale:
            next_ = ("本轮材料目录已不在（当前无材料身份，报告仍绑定原身份）：有备份就把原字节"
                     "放回材料目录；没有备份则重跑 review-context 重建（同 Check 身份会逐字节复现，"
                     "原报告继续有效），再 review-decide；只有锚点或交付面/规格已变"
                     "才需按新材料重写报告/开新一轮" + import_note)
        else:
            next_ = ("本轮材料目录已不在（当前无材料身份，报告含按记录还原的历史证据）："
                     "重跑 review-context 按当前 Check 重建材料（同 Check 身份会复现）")
            if pending_import:
                next_ += "，先 review-import（%s）" % ", ".join(pending_import)
            if waiting:
                next_ += "，等槽位到齐（%s）" % ", ".join(waiting)
            next_ += ("，再 review-decide（还原记录仍有效）" if (pending_import or waiting)
                      else "后直接 review-decide（还原记录仍有效）")
            next_ += "；有原字节也可放回材料目录" + import_note
    elif mixed:
        next_ = (f"本轮既有还原记录（{', '.join(restored_only)}）也有对不上当前材料的正常条目"
                 f"（{', '.join(material_stale)}）：把后者也按 `--restore` 重导，"
                 "或按新材料重写并开新一轮；直接判定会撞混合基线" + import_note)
    elif material_stale:
        next_ = (f"材料身份已变（{', '.join(material_stale)}）：同轮不能重导——"
                 "有备份就把原字节放回材料目录并重跑 review-context；"
                 "没有备份则按新材料重写报告并开新一轮" + import_note)
    elif pending_import:
        next_ = (f"报告已写完待导入（{', '.join(pending_import)}）："
                 "先 review-import；其余槽位可继续写，不必等齐再导入")
    elif not facts["material_ready"]:
        if facts["round"] < 1:
            # 尚未发起任何审查轮。此前无条件劝 review-launch：对已归档对象与轻量任务都是错话
            # （2026-11-25 第四轮复审 F2——归档对象的 launch 会报「规划批准已失效」）。
            if gate["complexity"] == "light":
                # 与 wf-review「轻量任务不发起审查」同口径：这里不给"临时加一轮"的出口，
                # 因为审查强度由分级决定——实际需要异种审查，说明分级不成立（回 Plan 重新分级）。
                next_ = ("轻量任务没有必需的外部审查轮（结论以 task-check 的双轴内部审查为准）；"
                         "需要额外意见时可直接 review-launch（可选，不改变分级与完成条件）——"
                         "但一轮发起后，报告里的未关闭 blocking 会进入归档门禁（与复杂任务同口径），"
                         "fail 后须逐条关闭或修复重查")
            else:
                # 尚未发起任何审查轮：此时"等 reviewer 产出"永远等不到，正确动作是先发起。
                next_ = ("本轮尚未发起审查：复杂任务 Check pass 后先 review-launch（取人外发确认与实施 CLI），"
                         "再让 reviewer 取材料写报告")
        elif not facts.get("required"):
            # 已发起但旧 launch 没有声明槽位：不能再说"尚未发起"，也不能让 AI 重复 launch。
            next_ = ("本轮已发起但未声明槽位（旧 launch 兼容）：先 review-context 取材料，"
                     "再由 reviewer 写报告后 review-import；不要重复 review-launch")
        elif restored_only and waiting:
            next_ = (f"本轮报告按记录还原（{', '.join(restored_only)}），但还有槽位未到"
                     f"（{', '.join(waiting)}）：等这些报告到齐后直接 review-decide，"
                     "不必重导还原项")
        elif restored_only:
            # 还原记录的身份来自记录本身：可直接判定，不必等也不必开新轮；但主会话复核仍是前置。
            if facts.get("main_review_ready"):
                next_ = (f"本轮报告按记录还原（{', '.join(restored_only)}），可直接 review-decide；"
                         "要恢复可核身份再放回原字节并重跑 review-context")
            else:
                next_ = (f"本轮报告按记录还原（{', '.join(restored_only)}），材料齐；"
                         "先生成并填写主会话复核（review-decide --main-review-draft <file>），再 review-decide")
        else:
            next_ = (f"材料未齐（已到 {facts['arrived']}/{facts['required']}）："
                     "等 reviewer 产出后 review-import")
    elif facts["eligibility"]["problems"]:
        next_ = ("材料已齐，但判定资格不足："
                 + "；".join(item["reason"] for item in facts["eligibility"]["problems"]))
    elif not facts.get("main_review_ready"):
        next_ = ("材料已齐、资格检查通过：先生成并填写主会话复核"
                 "（review-decide --main-review-draft <file>），再带 --main-review 判定；"
                 "未覆盖轴由你先补证，补不了再交人")
    elif uncovered and not set(uncovered) <= accepted:
        missing = sorted(set(uncovered) - accepted)
        next_ = (f"材料与主会话复核已齐，但本轮仍有未覆盖轴（{', '.join(missing)}）："
                 "先判断能否同轮补证；仍补不了再请人接受缺口后用 --gap-acceptance 重判")
    else:
        next_ = "材料与主会话复核已齐：下一步 review-decide（结论以判定为准）"
    return codes.result(
        "WF_OK",
        object={"id": task.get("id"), "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
        next_=next_,
        facts=facts,
    )


def cmd_help(ctx, args):
    """`help [<命令>]`：输出该命令的输入结构、最小示例与常见出口（只读）。"""
    name = None
    for token in args.argv:
        if not token.startswith("-"):
            name = token
            break
    if name is None:
        return ok(facts={"commands": sorted(COMMAND_HELP),
                         "hint": ".wf/bin/wf.py help <命令> 看输入结构与最小示例"
                                 "（示例里的 `wf.py` 指项目脚本；定义见 `session-flow` 运行约定）"},
                  position=codes.position(scope="session"),
                  next_="按需要查看具体命令")
    entry = COMMAND_HELP.get(name)
    if entry is None:
        raise CliError("WF_USAGE_INVALID", {"reason": "unknown command for help", "command": name,
                                           "known": sorted(COMMAND_HELP)})
    facts = dict(entry)
    facts["command"] = name
    facts["envelope"] = ("自动模式（默认）不手写信封：示例里的 `wf.py` 指项目脚本"
                         "（定义见 `session-flow` 运行约定），身份由执行边界派生、"
                         "写权代次由会话运行态携带。仅显式信封模式（拿不到执行边界时）才从 stdin 或 "
                         "--envelope <file> 提供请求信封（provider=host + identity.host_id + session_id）")
    return ok(facts=facts, position=codes.position(scope="session"), next_="按 example 调用")


COMMANDS = {
    "status": cmd_status,
    "help": cmd_help,
    "ready": cmd_ready,
    "gate": cmd_gate,
    "spec": cmd_spec,
    "inspect": cmd_inspect,
    "version": cmd_version,
    "enable": cmd_enable,
    "bind": cmd_bind,
    "writer": cmd_writer,
    "writer-handover": cmd_writer_handover,
    "stop": cmd_stop,
    "confirm-executor": cmd_confirm_executor,
    "task-new": _task_command("cmd_task_new"),
    "task-approve": _task_command("cmd_task_approve"),
    "task-start": _task_command("cmd_task_start"),
    "task-replan": _task_command("cmd_task_replan"),
    "task-pause": _task_command("cmd_task_pause"),
    "task-resume": _task_command("cmd_task_resume"),
    "task-curate": _task_command("cmd_task_curate"),
    "task-check": _task_command("cmd_task_check"),
    "task-knowledge": _task_command("cmd_task_knowledge"),
    "task-retrospect": _task_command("cmd_task_retrospect"),
    "task-attribute": _task_command("cmd_task_attribute"),
    "task-quarantine": _task_command("cmd_task_quarantine"),
    "task-abandon": _task_command("cmd_task_abandon"),
    "task-reassess": _task_command("cmd_task_reassess"),
    "archive": _task_command("cmd_archive"),
    "baseline-apply": _task_command("cmd_baseline_apply"),
    "spec-update": _task_command("cmd_spec_update"),
    "dep": _task_command("cmd_dep"),
    # `task-rework` 已实现（返工建 R、挂起 T、继承前置）。机制稿 §6.2 与
    # `workflows/instance-flow.md` 把 `control.task.rework` 声明为 [required] 步骤；机制稿是
    # 本框架权威，v42 §4 的删除要求属审查稿意见，不再作为待裁冲突。保留命令；要删除须按
    # 设计稿 §0 的维护协议同批改机制稿、部署声明与 handler 自检。
    "task-rework": _task_command("cmd_task_rework"),
    "task-replace": _task_command("cmd_task_replace"),
    "review-context": _review_command("context"),
    "review-launch": _review_command("launch"),
    "review-import": _review_command("import"),
    "review-decide": _review_command("decide"),
    "review-accept-unknown": cmd_review_accept_unknown,
    "review-status": cmd_review_status,
    "lint": cmd_lint,
    "judgments": cmd_judgments,
    "sampling": cmd_sampling,
    "prefs": cmd_prefs,
    "authorize": cmd_authorize,
    "project": cmd_project,
    "verify": cmd_verify,
    "definition": _runs_command("definition"),
    "run": _runs_command("run"),
}


# 只读豁免面（2026-12-01 终轮人裁 #5：activation 判定反转为 **fail-closed**）。
# 此前三批白名单补齐（第三/四轮/终轮盲审）后枚举漂移仍被抓三次——按裁定一次收口：
# 写命令**默认要求 activation**，只此清单显式豁免。豁免面小且稳定（只读查询 + 引导层入口 +
# 材料暂存），新增命令默认进入需启用集合，不再依赖逐轮补登记。
# 豁免语义：help/version/confirm-executor 为引导层入口（执行器未确认时也须可达）；
# status/ready/inspect/lint/gate/project/review-status/spec 为只读查询（spec 的读取留痕
# 落 .wf/.runtime/，gitignore 运行态，不触碰工作区分类）；review-context 只写项目树外的
# 审查材料暂存（材料身份由 review-launch/decide 核验，不触碰项目记录）。
ACTIVATION_EXEMPT = frozenset({
    "help", "version", "confirm-executor",
    # enable 是启用登记通道本身（§1.3 唯一登记入口，allow_concurrent 路径）——不能要求已启用。
    "enable",
    "status", "ready", "inspect", "lint", "gate", "project", "review-status", "spec",
    "review-context",
})


def _needs_activation(command, argv):
    """写命令默认需 activation（fail-closed）；只读豁免见 ACTIVATION_EXEMPT。

    历史口径：2026-12-01 三轮盲审（第三 P1/第四 #8/终轮 1）先后补齐 task-rework/replace/
    judgments add、run 族、verify resolve、sampling/prefs set 等写命令——fail-open 白名单
    的枚举漂移每轮都漏命令，第三次被抓后按人裁反转为默认拦截。当前命令集分类与反转前
    完全一致（写=拦、读=放）；差异只在未来：新命令默认需启用，豁免须显式登记并写明理由。
    混合命令的子命令级豁免：writer query/writer（无子命令=只读快照）、judgments show、
    authorize show、sampling report、run locate、prefs show。
    """
    if command in ACTIVATION_EXEMPT:
        return False
    sub = (argv[1:2] or [None])[0]
    if command == "writer":
        # acquire/release 写权状态；无子命令与 query 为只读快照（status 同口径）。
        return sub in ("release", "acquire")
    if command == "writer-handover":
        return sub in ("begin", "accept", "cancel")
    if command == "authorize":
        return sub == "record"
    if command == "run":
        return sub != "locate"
    if command == "verify":
        return sub == "resolve"
    if command == "sampling":
        return sub != "report"
    if command == "prefs":
        return sub == "set"
    if command == "judgments":
        return sub == "add"
    # fail-closed：未分类命令一律要求启用（含未来新增命令）。
    return True



# ---- 命令用法注册表（2026-11-21 五轮审查 P0-2/P0-3）----
# 唯一口径：flags 来自各 handler 实际消费（args.value/flag 静态提取），subs 来自 dispatch 分支。
# dispatch() 据此拒绝未知参数与多余/未知位置参数（WF_USAGE_INVALID）——入口对"输入不成立"不再沉默。
GLOBAL_FLAGS = ("--json", "--envelope", "--envelope-last", "--session")

COMMAND_FLAGS = {
    "archive": {"--task", "--decision", "--draft", "--from-draft", "--quote", "--source",
                "--out", "--force", "--include-preexisting"},
    "authorize": {"--task", "--file", "--draft", "--out", "--force"},
    "baseline-apply": {"--task", "--files", "--files-from", "--decision", "--proposal", "--preview"},
    "bind": {"--task", "--run", "--takeover"},
    "confirm-executor": {"--scope"},
    "definition": {"--id", "--authorization", "--authorization-draft", "--end", "--disposition",
                   "--out", "--force"},
    "dep": {"--task", "--op", "--prereq"},
    "enable": {"--identity", "--new-session"},
    "gate": {"--due"},
    "inspect": set(),
    "judgments": {"--task", "--file", "--attestation", "--draft", "--out", "--force"},
    "lint": {"--file", "--task"},
    "prefs": {"--kind", "--value", "--decision"},
    "project": {"--kind", "--task", "--check"},
    "ready": set(),
    "review-accept-unknown": {"--task", "--file", "--batch", "--revoke", "--round", "--slot", "--digest"},
    "review-context": {"--task", "--round", "--reset", "--as"},
    "review-decide": {"--task", "--round", "--plan", "--unavailable", "--gap-acceptance",
                      "--main-review", "--main-review-draft", "--register-only",
                      "--single-reviewer-acceptance", "--single-reviewer-acceptance-draft",
                      "--single-reviewer-acceptance-revoke",
                      "--plan-draft", "--form-tolerant", "--force"},
    "review-import": {"--task", "--round", "--slot", "--report", "--as", "--restore"},
    "review-launch": {"--task", "--launch-request", "--implementation-cli", "--preview"},
    "review-status": {"--task", "--round"},
    "run": {"--run", "--creation", "--creation-draft", "--authorization", "--authorization-draft",
            "--id", "--decision", "--reason", "--plan", "--preview", "--draft", "--out", "--force"},
    "sampling": {"--task", "--freeze", "--file", "--attestation", "--quote"},
    "spec": {"--file", "--files", "--files-from"},
    "spec-update": {"--task", "--changes", "--changes-draft", "--out", "--force"},
    "status": {"--short"},
    "stop": {"--decision", "--preview", "--draft", "--out", "--force"},
    "task-abandon": {"--task", "--decision", "--disposition"},
    "task-approve": {"--task", "--decision", "--draft", "--complexity", "--from-draft", "--quote", "--source",
                     "--plan-answers", "--normalize-equivalent", "--out", "--force"},
    "task-attribute": {"--task", "--commit", "--decision"},
    "task-quarantine": {"--task", "--paths"},
    "task-check": {"--task", "--decision", "--review-notes", "--review-notes-draft",
                   "--decision-draft", "--workspace-exclusion", "--run-verification",
                   "--prepare", "--finalize", "--reuse", "--out", "--force"},
    "task-curate": {"--task", "--spec", "--specs", "--purpose", "--none"},
    "task-knowledge": {"--task", "--decision", "--no-update", "--changes", "--changes-draft",
                       "--out", "--force"},
    "task-new": {"--kind", "--template", "--title"},
    "task-pause": {"--task", "--reason"},
    "task-reassess": {"--task"},
    "task-replace": {"--task", "--decision", "--preview"},
    "task-replan": {"--task", "--decision", "--draft", "--out", "--force"},
    "task-resume": {"--task"},
    "task-retrospect": {"--task", "--evidence"},
    "task-rework": {"--task", "--decision", "--draft", "--out", "--force"},
    "task-start": {"--task", "--workspace-exclusion"},
    "verify": {"--task", "--id", "--kind", "--reason", "--impact", "--compensation",
               "--by", "--quote", "--at", "--evidence"},
    "help": set(),
    "version": set(),
    "writer": set(),
    "writer-handover": {"--to", "--decision", "--allow-unverified-receiver"},
}

# 子命令级参数集（九轮审查 b-2）：run 各子命令只认自己的参数——
# 共用并集会放过"finish --preview"这类对当前子命令无效的参数（被静默忽略成真实动作）。
COMMAND_SUB_FLAGS = {
    "run": {
        "create": {"--creation", "--creation-draft", "--authorization",
                   "--authorization-draft", "--id", "--out", "--force"},
        "advance": {"--run", "--decision"},
        "pause": {"--run", "--reason"},
        "resume": {"--run", "--decision"},
        "locate": {"--run"},
        # finish 本身没有预览；登记 --preview 只为把"帮助里见过它"的误用
        # 变成明确出口（runs.finish 拒绝并指向 terminate 的只读预览）。
        "finish": {"--run", "--decision", "--preview", "--draft"},   # --draft：只读列出记录组（instance-flow/help 已登记）
        # `--decision`：终止记录组的提交授权通道（与 `run finish` 同形）。空计划（实例一步未展开）
        # 没有任务条目可承载内联 `decision_ref`，缺它则记录组永久停在 persist_pending（无出口）。
        "terminate": {"--run", "--plan", "--preview", "--decision"},
    },
    # 交接两段式的参数面按子命令收窄：`--decision` 只在 begin 被读（accept 是核验事实，
    # 不写决定）；不登记子命令集合会让 accept 静默吞掉 --decision（2026-11-28 独立复审 F1.4）。
    "writer-handover": {
        "begin": {"--to", "--decision", "--allow-unverified-receiver"},
        "accept": set(),
        "cancel": set(),
    },
}

# 布尔旗标注册表（十一轮 a P1-1 重构）：**按命令**登记（--check 在 project 是布尔、
# 在 task-curate 取值——全局名单无法表达）；未列出的该命令 flag 一律要求紧跟值。
# 来源：各 handler 的 args.flag(...) 静态提取；升级由系统级 wf 命令承接，本层不注册 upgrade。
GLOBAL_BOOL_FLAGS = frozenset({"--json", "--envelope-last"})
COMMAND_BOOL_FLAGS = {
    "project": {"--check"},
    "authorize": {"--draft", "--force"},
    "enable": {"--new-session"},
    "judgments": {"--draft", "--force"},
    "review-accept-unknown": {"--revoke"},
    "review-context": {"--reset"},
    "review-decide": {"--register-only", "--form-tolerant", "--force"},
    "review-launch": {"--preview"},
    "review-import": {"--restore"},
    "bind": {"--takeover"},
    "definition": {"--authorization-draft", "--end", "--force"},
    "run": {"--preview", "--draft", "--creation-draft", "--authorization-draft", "--force"},
    "sampling": {"--freeze"},
    "status": {"--short"},
    "stop": {"--preview", "--draft", "--force"},
    "archive": {"--draft", "--force", "--include-preexisting"},
    "task-approve": {"--draft", "--normalize-equivalent", "--force"},
    "task-replan": {"--draft", "--force"},
    "task-rework": {"--draft", "--force"},
    "task-knowledge": {"--no-update", "--changes-draft", "--force"},
    "spec-update": {"--changes-draft", "--force"},
    "task-check": {"--review-notes-draft", "--decision-draft", "--prepare", "--finalize", "--force"},
    "task-curate": {"--none"},
    "writer-handover": {"--allow-unverified-receiver"},
    "task-replace": {"--preview"},
    "baseline-apply": {"--preview"},
    # 同一命令只允许登记一次：重复键会被后一条静默覆盖（`--creation-draft` 曾这样丢过一次）
}

# 草稿/预览旗标与"真实输入"互斥（2026-11-26 六轮复核 B3）：此前只有 archive 显式拒绝，
# task-approve/task-replan/task-rework/stop/authorize/judgments/task-check/spec-update 是
# `--draft` 静默胜出——人写的决定文件被无声忽略，与「入口对输入不成立不再沉默」自相矛盾。
# 形态：命令 → {草稿旗标: (与它互斥的值旗标, …)}；只登记草稿分支会真正丢弃输入的那些命令。
DRAFT_CONFLICTS = {
    "task-approve": {"--draft": ("--decision",)},
    "task-replan": {"--draft": ("--decision",)},
    "task-rework": {"--draft": ("--decision",)},
    "stop": {"--draft": ("--decision",)},
    "authorize": {"--draft": ("--file",)},
    "judgments": {"--draft": ("--file",)},
    "task-check": {"--review-notes-draft": ("--review-notes",),
                   "--run-verification": ("--decision", "--review-notes", "--workspace-exclusion")},
    "spec-update": {"--changes-draft": ("--changes",)},
    # `--changes-draft` 是 `--changes` 的骨架（`--decision` 与 `--no-update` 同给同样会被草稿分支忽略）
    "task-knowledge": {"--changes-draft": ("--changes", "--decision", "--no-update")},
    "review-decide": {"--main-review-draft": ("--main-review", "--plan", "--unavailable"),
                      "--single-reviewer-acceptance-draft": ("--single-reviewer-acceptance",),
                      "--plan-draft": ("--plan",)},
    "definition": {"--authorization-draft": ("--authorization",)},
    "run": {"--draft": ("--decision", "--plan"),
            "--creation-draft": ("--creation",), "--authorization-draft": ("--authorization",)},
}


def reject_draft_conflicts(command, args):
    """`--draft`/`--*-draft` 不许与同名真实输入同时出现（dispatch 前统一核，一处实现）。"""
    booleans = set(GLOBAL_BOOL_FLAGS) | set(COMMAND_BOOL_FLAGS.get(command) or ())
    problems = []
    for draft_flag, conflicts in (DRAFT_CONFLICTS.get(command) or {}).items():
        if not args.flag(draft_flag):
            continue
        # 冲突项既可能是取值旗标，也可能是布尔旗标（如 `--no-update`）：两种"给出"都要认。
        present = [flag for flag in conflicts
                   if args.value(flag) or (flag in booleans and args.flag(flag))]
        if present:
            problems.append({"draft_flag": draft_flag, "conflicts_with": present})
    if problems:
        raise CliError("WF_USAGE_INVALID", {
            "reason": "互斥的输入/动作同时给出，入口不猜哪个为准",
            "problems": problems,
            "exits": ["按 wf help <命令> 的互斥说明只保留一种输入",
                      "需要草稿骨架时只带草稿旗标；需要真实执行时去掉草稿旗标"]})


COMMAND_SUBS = {
    "definition": set(SUBACTIONS["definition"]),
    "run": set(SUBACTIONS["run"]),
    "writer": {"acquire", "release"},
    "writer-handover": {"begin", "accept", "cancel"},
    "sampling": {"pick", "report", "evaluate", "reviewed", "confirm"},
    "judgments": {"add", "show"},
    "prefs": {"set", "show"},
    "authorize": {"record", "show"},
    "lint": {"report"},
    "verify": {"resolve"},
    "dep": {"add", "rm"},
}


def validate_usage(command, rest):
    """dispatch 前的用法校验（唯一实现）：未知 flag / 多余或未知位置参数一律 WF_USAGE_INVALID。

    值消费启发：flag 后紧跟的非 flag token 视为该 flag 的值——与所有现存调用一致
    （子命令都是第一个位置参数，布尔 flag 不带值）。
    """
    subs = COMMAND_SUBS.get(command)
    sub_flags_map = COMMAND_SUB_FLAGS.get(command)
    # 子命令级收窄前置（九轮 b-2）：首位置参数是已知子命令时，参数面收窄到该子命令集合——
    # 否则"finish --preview"会先按并集放行、被 handler 静默忽略成真实动作。
    first_positional = next((tok for tok in rest if not tok.startswith("--")), None)
    if sub_flags_map and first_positional in sub_flags_map:
        allowed = GLOBAL_FLAGS + tuple(sub_flags_map[first_positional])
    else:
        allowed = GLOBAL_FLAGS + tuple(COMMAND_FLAGS.get(command, ()))
    positionals = []
    seen_value_flags = set()
    index = 0
    while index < len(rest):
        token = rest[index]
        if token.startswith("--"):
            # 值内联形态（Args.value 支持 --flag=value）：flag 名取 = 前缀（九轮审查 b-2）
            flag_name = token.split("=", 1)[0]
            if flag_name in seen_value_flags:
                raise CliError("WF_USAGE_INVALID", {
                    "reason": "value flag repeated; later value would be silently ignored",
                    "flag": flag_name,
                    "exits": ["同一取值旗标只写一次；多个值用逗号/列表形式"]})
            seen_value_flags.add(flag_name)
            if flag_name not in allowed:
                import difflib

                near = difflib.get_close_matches(flag_name, allowed, n=1, cutoff=0.6)
                hint = f"；最接近的合法参数是 {near[0]}" if near else ""
                raise CliError("WF_USAGE_INVALID", {
                    "reason": f"unknown flag {flag_name} for `{command}`{hint}",
                    "known_flags": sorted(allowed),
                    "exits": ["按 wf help <命令> 修正参数拼写后重试",
                              "不改触碰面、不绕过参数校验"]})
            is_bool = (flag_name in GLOBAL_BOOL_FLAGS
                       or flag_name in COMMAND_BOOL_FLAGS.get(command, ()))
            if "=" in token:
                # 十一轮 b-1：布尔旗标不接受赋值形态——Args.flag() 只认裸旗标，
                # `--preview=true` 会绕过只读分支变成真实操作。
                if is_bool:
                    raise CliError("WF_USAGE_INVALID",
                                   {"reason": f"boolean flag {flag_name} takes no value",
                                    "known_flags": sorted(allowed),
                                    "exits": [f"去掉 =…，写裸 {flag_name}"]})
                index += 1
                continue
            if is_bool:
                index += 1
                continue
            index += 1
            if index >= len(rest):
                raise CliError("WF_USAGE_INVALID",
                               {"reason": f"flag {flag_name} requires a value (nothing follows)",
                                "known_flags": sorted(allowed),
                                "exits": ["补上该参数的值后重试"]})
            nxt = rest[index]
            if nxt.startswith("--"):
                nxt_name = nxt.split("=", 1)[0]
                if nxt_name in allowed:
                    raise CliError("WF_USAGE_INVALID",
                                   {"reason": f"flag {flag_name} requires a value, got flag {nxt_name}",
                                    "known_flags": sorted(allowed),
                                    "exits": [f"给 {flag_name} 补上值（它不吞下一个参数）"]})
                # 未注册的 `--x` 不是值，是拼错的旗标：吞下去会让下游拿 "--taks" 当任务 id，
                # 报出与真实原因无关的错误（六轮复核 b.3）。值本身以 `--flag=--value` 传入。
                import difflib

                near = difflib.get_close_matches(nxt_name, allowed, n=1, cutoff=0.6)
                hint = f"；最接近的合法参数是 {near[0]}" if near else ""
                raise CliError("WF_USAGE_INVALID", {
                    "reason": f"unknown flag {nxt_name} for `{command}`{hint}",
                    "known_flags": sorted(allowed),
                    "exits": ["按 wf help <命令> 修正参数拼写后重试",
                              f"若 {nxt_name} 确是 {flag_name} 的值，用 {flag_name}=<值> 形式传入"]})
            index += 1     # flag 的值
            continue
        positionals.append(token)
        index += 1
    if positionals:
        if subs is not None:
            if positionals[0] not in subs:
                raise CliError("WF_USAGE_INVALID", {
                    "reason": f"`{command}` requires subcommand: {'|'.join(sorted(subs))}",
                    "got": positionals[0], "known": sorted(subs),
                    "exits": ["补合法子命令后重试"]})
            if len(positionals) > 1:
                raise CliError("WF_USAGE_INVALID", {
                    "reason": f"`{command}` takes at most one subcommand", "got": positionals,
                    "exits": ["去掉多余位置参数（路径等一律用 flag 传）"]})
        elif command == "help":
            if len(positionals) > 1:
                raise CliError("WF_USAGE_INVALID", {"reason": "help takes at most one command",
                                                    "got": positionals})
        else:
            raise CliError("WF_USAGE_INVALID", {
                "reason": f"`{command}` takes no positional argument", "got": positionals,
                "exits": ["路径与取值一律用 flag 传；子命令见 wf help <命令>"]})


def _default_task_id(ctx):
    """已绑定会话的默认任务：任务绑定取对象 id；实例绑定取游标所指任务。"""
    try:
        binding = session_mod.load_binding(ctx.root, ctx.key())
    except Exception:  # noqa: BLE001 — 无身份/未启用时不给默认，后续入口按原错误报
        return None
    obj = (binding or {}).get("object") or {}
    if obj.get("kind") == "task":
        return obj.get("id")
    if obj.get("kind") == "run":
        from . import runs as runs_mod
        try:
            run = runs_mod.load_run(ctx.root, obj.get("id"))
        except Exception:  # noqa: BLE001
            return None
        return ((run or {}).get("cursor") or {}).get("task_id")
    return None


def _can_default_task(command, argv):
    """`--task` 已绑定可省：只对登记了 `--task` 的命令，且调用方没有显式给出。"""
    if command == "bind" or "--task" not in COMMAND_FLAGS.get(command, ()):
        return False
    return not any(token == "--task" or token.startswith("--task=") for token in argv)


def dispatch(ctx, argv):
    # `--help` / `-h` 是第一次接触入口的通用写法：此前落进 "unknown subcommand"
    # （dogfood 会话 4 实录），AI 要先吃一次失败再改用 `wf.py help`。别名到同一命令，
    # 不新增输出面；带命令名时仍可 `--help <命令>`。
    if argv and argv[0] in ("--help", "-h"):
        argv = ["help"] + list(argv[1:])
    if not argv:
        raise CliError("WF_USAGE_INVALID", {"reason": "missing subcommand", "commands": sorted(COMMANDS)})
    command = argv[0]
    ctx.command = command
    handler = COMMANDS.get(command)
    if handler is None:
        import difflib

        near = difflib.get_close_matches(command, sorted(COMMANDS), n=1, cutoff=0.6)
        raise CliError(
            "WF_USAGE_INVALID",
            {"reason": f"unknown subcommand: {command}" + (f"；最接近的命令是 {near[0]}" if near else ""),
             "commands": sorted(COMMANDS),
             "exits": ["wf.py help（无参）列出全部命令"]},
        )
    if _can_default_task(command, argv):
        default_task = _default_task_id(ctx)
        if default_task:
            # 追加到末尾，保持子命令仍是第一个位置参数：`authorize record` 等
            # 启用判据/子命令解析不能被注入的 --task 改变。
            argv = [command, *list(argv[1:]), "--task", default_task]
    validate_usage(command, list(argv[1:]))
    if _needs_activation(command, argv):
        ctx.require_activation()
    ctx.args = Args(argv[1:])
    reject_draft_conflicts(command, ctx.args)
    payload = handler(ctx, ctx.args)
    if payload is None:
        raise CliError("WF_PERSISTENCE_FAILED", {"reason": "handler returned no result"})
    if (payload or {}).get("code") == "WF_OK" and command != "review-context":
        # reviewer 的身份不需要被后续复用；不写缓存可避免与主会话互相覆盖
        remember_envelope(ctx.root, ctx._envelope, payload)
    return payload


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.environ.get("WF_PROJECT_ROOT")
    if not root:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    ctx = Context(root, argv)
    global _ACTIVE_ROOT
    _ACTIVE_ROOT = ctx.root
    try:
        payload = dispatch(ctx, argv)
    except CliError as exc:
        payload = exc.result()
    except assets.CapabilityUnavailable as exc:
        payload = codes.result(
            "WF_CAPABILITY_UNAVAILABLE",
            next_=f"等第 {exc.round_no} 轮交付，或改用已交付路径",
            facts=dict(exc.facts, capability=exc.capability, round=exc.round_no),
        )
    except records.RecordInvalid as exc:
        # carries_id（load_task 的目录名/id 错配）给结构化出口；其余 RecordInvalid
        # 原因（duplicate/unreadable 等）不扩权，保持纯 reason（2026-11-21）。
        carries_id = getattr(exc, "carries_id", None)
        facts = {"reason": str(exc)}
        if carries_id:
            facts["actual_id"] = carries_id
            facts["exits"] = [f"改用记录 id {carries_id} 重试（传入的可能是目录名）"]
        payload = codes.result("WF_RECORD_INVALID", facts=facts)
    except lock.LockBusy as exc:
        payload = codes.result("WF_WRITER_BUSY", facts={"reason": str(exc), "path": exc.path})
    except lock.LockUnavailable as exc:
        # 锁对象内容不可识别/初始化未完成：机制稿 §4.1 指定 WF_CAPABILITY_UNAVAILABLE，不覆盖、不认领
        payload = codes.result("WF_CAPABILITY_UNAVAILABLE",
                               facts=dict({"reason": str(exc), "path": exc.path},
                                          **(getattr(exc, "facts", {}) or {})))
    except Exception as exc:  # 子模块的领域错误按各自原因码输出；其余为实现内部错误（70）
        code = getattr(exc, "code", None)
        if isinstance(code, str) and code.startswith("WF_") and code in codes.CODES:
            payload = codes.result(
                code,
                next_=getattr(exc, "next", None) or getattr(exc, "exit_hint", None),
                facts=getattr(exc, "facts", {}) or {},
            )
        else:
            sys.stderr.write(f"internal error: {exc}\n")
            if os.environ.get("WF_DEBUG"):
                traceback.print_exc()
            return codes.INTERNAL_ERROR_EXIT
    return emit(payload, json_output="--json" in argv)
