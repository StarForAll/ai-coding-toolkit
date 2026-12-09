"""cli.py — 子命令面、显式对象解析与输出（实现稿 §2、机制稿 §11.1）。

语义层入口：只负责解析请求、解析显式对象（--task/--run）、分派固定处理器与渲染结果。
写权/绑定只作诊断，不参与写入判定（设计稿 §4.4、§1.3）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import traceback

from . import actions, assets, attestation as attestation_mod, codes, config, decisions as decisions_mod, lock, protocol as protocol_mod, records, session as session_mod, writer as writer_mod
from . import judgments as judgments_mod
from . import trellis as trellis_mod
from .paths import join

DECISION_FIELDS = ("source", "at", "subject", "object_digest", "choice", "reason")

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
SESSION_UNBOUND_NEXT = "人显式选择对象：task-new 新建，或直接带 --task <id> 指既有对象 / run create 开实例"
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


def handover_next_text(record, key):
    """旧 handover 记录只给历史事实出口（提示进 facts，不抢 next）；不再有 accept/cancel 协议。"""
    handover = writer_handover_projection(record)
    if not handover:
        return handover, False, None
    return handover, False, ("旧交接记录只作历史事实：接收方直接带 `--task <id>` 继续；"
                             "需要清理时 `wf repair`")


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

    只缓存"身份 + activation"，不缓存业务输入；
    目录 `.wf/.runtime/` 已在安装器的 gitignore 托管段里，不会被提交。
    """
    if not isinstance(envelope, dict):
        return
    facts = (payload or {}).get("facts") or {}
    session = dict(envelope.get("session") or {})
    if isinstance(facts.get("activation"), dict):
        session["activation"] = facts["activation"]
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

    # -- 兼容：旧自动身份已退役（S1b）--------------------------------------
    def auto_session(self, establish=False):
        """S1b：自动身份（anchors/host-map/attachments）已删除；只保留显式信封/stateless。"""
        return None

    # -- 信封 ------------------------------------------------------------
    def envelope(self, required=True):
        data = self._read_explicit(required=required)
        if data is not None:
            return data
        if not required:
            return None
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
        if "session" not in data and ("provider" in data or "identity" in data):
            raise CliError("WF_USAGE_INVALID",
                           {"reason": "envelope identity must be wrapped in a `session` object",
                            "got_keys": sorted(data.keys())},
                           next_="按 `wf help enable` 的 inputs.envelope 形状："
                                 "`{\"session\": {\"provider\": ..., \"identity\": {...}}}`")
        self._envelope = data
        return data

    def explicit_session(self):
        """显式信封：只校验身份字段本身；activation/实例不再是写前置。"""
        envelope = self._read_explicit(required=False)
        if not isinstance(envelope, dict):
            return None
        payload = envelope.get("session")
        if not isinstance(payload, dict):
            return None
        provider = payload.get("provider")
        identity = payload.get("identity")
        if provider not in ("host", "wf") or not isinstance(identity, dict):
            raise CliError("WF_IDENTITY_UNRESOLVED",
                           {"reason": "session.provider/identity invalid",
                            "fields": ["session.provider", "session.identity"]})
        return {"provider": provider, "identity": identity,
                "instance_id": payload.get("instance_id"),
                "activation": payload.get("activation"),
                "source": "explicit"}

    def _first_positional(self):
        """命令后的第一个位置参数（子命令）；不含命令自身。"""
        command = getattr(self, "command", "")
        parts = [item for item in self.args.positional() if isinstance(item, str)]
        if parts and parts[0] == command:
            parts = parts[1:]
        return parts[0] if parts else None

    def _has_explicit_object(self):
        task = (self.args.value("--task") or "").strip() or None
        run = (self.args.value("--run") or "").strip() or None
        return bool(task or run)

    def _stateless_object(self):
        """显式对象：`--task`/`--run` 直接决定对象；无对象的创建/编排入口用 project 键。"""
        task = (self.args.value("--task") or "").strip() or None
        if task:
            return "task", task
        run = (self.args.value("--run") or "").strip() or None
        if run:
            return "run", run
        command = getattr(self, "command", "")
        if command == "task-new":
            return "project", None
        # 定义准备/编辑与实例创建在对象产生之前运行：对象是项目本身，不需要信封身份。
        if command == "definition":
            return "project", None
        if command == "run" and self._first_positional() == "create":
            return "project", None
        return None, None

    def _stateless_session(self):
        """无 enable/binding 的对象会话：key 直接编码对象。"""
        kind, ident = self._stateless_object()
        if kind is None:
            return None
        raw = f"wf-stateless-v1:{kind}:{ident or ''}"
        issued = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
        return {
            "provider": "wf",
            "identity": {"issued_id": issued},
            "instance_id": None,
            "activation": {"enabled": True, "start_source": "stateless",
                           "enabled_at": records.now_str()},
            "source": "stateless",
            "stateless": {"kind": kind, "id": ident},
        }

    def _review_session(self):
        """审查侧（旧协议命令）的兜底会话：key 编码 `review:<task>`，只用于署名/路径定位。"""
        task = (self.args.value("--task") or "").strip() or None
        if not task:
            return None
        raw = f"wf-review-v1:task:{task}"
        issued = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
        return {
            "provider": "wf",
            "identity": {"issued_id": issued},
            "instance_id": None,
            "activation": {"enabled": True, "start_source": "review",
                           "enabled_at": records.now_str()},
            "source": "stateless",
            "stateless": {"kind": "review", "id": task},
        }

    def session(self, required=True):
        """S1 会话解析：显式对象/无对象创建入口一律 stateless。

        只有 `review-context` 在无 `--as` 时回退旧信封署名；其余命令（`--task`/`--run`/
        `task-new`/`definition`/`run create`）由命令行或 project 键决定，不读绑定。
        """
        _cmd = getattr(self, "command", "")
        # 显式对象（--task/--run/创建入口）优先：能由命令行给出对象时不需要任何身份通道。
        # 旧信封只在"没有对象可派生"的命令上作为兼容入口（2026-12-08 盲审 P3：
        # review-context 曾因命令名在 EXPLICIT_CONTEXT_COMMANDS 里而被强制走信封，
        # 于是带 `--task` 也报"没有执行边界"，出口还写着"带 --task 重跑"）。
        _legacy_identity = _cmd in EXPLICIT_CONTEXT_COMMANDS
        if self._session is None:
            self._session = self._stateless_session()
        if self._session is not None:
            return self._session
        if _legacy_identity:
            # 旧协议命令（审查侧）：先取 `--run` 的显式对象；否则用显式信封（署名兼容路径）；
            # 两者都没有时**不在这里报身份错误**——reviewer 的署名可由 `--as` 给出，对象由 `--task` 派生
            # （2026-12-08 盲审 P3：此前带 `--task` 也报"没有执行边界"，出口还写着"带 --task 重跑"）。
            self._session = self._stateless_session()
            if self._session is not None:
                return self._session
            _explicit = self.explicit_session()
            if _explicit is not None:
                self._session = _explicit
                return _explicit
            self._session = self._review_session()
        if self._session is None:
            self._session = self.auto_session()
        if self._session is None and required:
            raise CliError(
                "WF_IDENTITY_UNRESOLVED",
                {"reason": "no execution boundary resolved",
                 "exits": ["带显式 `--task <id>`/`--run <id>` 重跑（对象由命令行给出）",
                           "审查侧（`review-context`）用 `--as <cli>` 自报署名——它不需要信封",
                           EXPLICIT_ENVELOPE_EXIT]},
                next_="带显式对象（`--task`/`--run`）重跑；审查侧用 `--as <cli>`",
            )
        return self._session

    def key(self, required=True):
        session = self.session(required=required)
        if session is None:
            return None
        if session.get("source") == "stateless":
            state = session.get("stateless") or {}
            if state.get("kind") in ("task", "run") and state.get("id"):
                return f"{state['kind']}:{state['id']}"
            return "project"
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
        """**已退役**（2026-12-08）：会话启用是纪律约定，不是机制门禁。

        原实现按 `activation.enabled` 拦非 stateless 命令；而自动身份模式已删除
        （`auto_session()` 恒 None），这条路只能产出 `WF_NOT_ENABLED`——一道永远打不开、
        也从不被真实需要打开的门。设计稿 §1.3 明确「无宿主拦截时启用仍属纪律约定，不建常驻检测」，
        因此本方法只返回事实，不做判断；保留名字是为了让旧调用点与测试仍可引用。
        """
        session = self.session(required=False)
        if isinstance(session, dict):
            return session.get("activation") or {"enabled": True, "start_source": "stateless"}
        return {"enabled": True, "start_source": "unspecified"}

    def debug_threshold(self):
        """阈值不可用时抛错：非法值不得静默用缺省继续判断（设计稿 §3、§1.1「不能静默放宽门禁」）。"""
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
        """读诊断记录；缺失/损坏/不可解析都只作事实，不阻断业务写入（2026-12-05 收敛）。"""
        try:
            record = writer_mod.load(self.root)
        except records.RecordInvalid:
            # JSON 损坏发生在容错块之前：这里必须接住，否则会从业务写入口冒成内部错误。
            return {}
        if record is None:
            return {}
        try:
            writer_mod.require_supported(record, CliError)
        except CliError:
            return record
        return record

    def writer_record_facts(self):
        """writer.json 的诊断投影（status/enable 消费；不参与判定）。"""
        try:
            record = writer_mod.load(self.root)
        except records.RecordInvalid:
            return {"status": "unreadable", "detail": "writer.json is not valid JSON"}
        if record is None:
            return {"status": "missing", "receipts_count": 0}
        try:
            writer_mod.require_supported(record, CliError)
        except CliError as exc:
            return {"status": "unreadable", "detail": getattr(exc, "facts", None)}
        status = "ok"
        if record.get("state") == "recovering" or record.get("handover"):
            status = "legacy_handover"
        return {"status": status,
                "receipts_count": len(record.get("maintenance_results") or [])}

    def require_held(self, *, task=None, run=None):
        """返回 (record, holder_view)；只作诊断，不因记录缺失/损坏/代次不一致阻断。

        写权是诊断事实，**不是任何业务写入的前置**：记录缺失/损坏/代次不一致都只作 facts。
        """
        key = self.key()
        record = self.writer()
        holder = (record or {}).get("holder") or {}
        state = (record or {}).get("state")
        status = "ok"
        if not record:
            status = "missing"
        elif state == "recovering" or (record or {}).get("handover"):
            status = "legacy_handover"
        elif state not in ("idle", "held", "recovering"):
            status = "unreadable"
        elif state == "held" and holder.get("generation") != record.get("generation"):
            status = "inconsistent"
        elif state == "held" and holder.get("kind") != "session":
            status = "maintenance"
        elif state == "held" and holder.get("id") != key:
            status = "other_holder"
        elif state != "held":
            status = "idle"
        self._writer_record = {"status": status, "state": state,
                               "generation": (record or {}).get("generation"),
                               "holder": holder or None,
                               "checkpoint": (record or {}).get("checkpoint")}
        if status == "ok":
            return record, holder
        synthetic = dict(holder) if holder else {}
        synthetic["kind"] = "session"
        synthetic["id"] = key
        synthetic.setdefault("generation", (record or {}).get("generation"))
        synthetic["scope"] = {"object": None, "preparation": None}
        synthetic["writer_state"] = state or "missing"
        synthetic["synthetic"] = True
        synthetic["writer_record_status"] = status
        return record or {}, synthetic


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
    if isinstance(_show_facts, dict) and _show_facts.get("text"):
        lines.append(str(_show_facts["text"]))
    elif _show_facts:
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
        raise CliError("WF_WRITER_BUSY",
                       {"reason": "lock busy", "path": exc.path,
                        "wait_seconds": lock.WAIT_LIMIT_SECONDS},
                       next_="等 5 秒窗口结束后重试同一命令；持续占用时查 `.wf-lock` 的持锁者事实"
                             "（status）或按 repair 预览核对；不要删锁或抢占")
    except lock.LockUnavailable as exc:
        raise CliError("WF_CAPABILITY_UNAVAILABLE",
                       dict({"reason": str(exc), "path": exc.path}, **(getattr(exc, "facts", {}) or {})),
                       next_="锁对象不可识别：按 facts 核对现场；普通入口不认领、不覆写，不自动删除锁文件")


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


def _owner_ref(holder):
    return writer_mod.owner_ref(holder.get("kind"), holder.get("id"), holder.get("scope"))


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
    return ok(facts=facts, next_="人显式调用 `wf-start` skill（项目内 .agents/skills/wf-start；不是 `wf` 子命令）")


def cmd_status(ctx, args):
    _check_layout(ctx.root)
    # 规划期的下一步取决于"批准是否覆盖当前 PRD"，不是纯位置事实：批准后仍报
    # `task-approve`（未批准）会把 AI 送进一次必然被拒的重复批准（回归：批准后 status 指回批准）。
    plan_approved = None
    record = ctx.writer()
    # writer state/generation/holder 已退役；status 只报维护回执事实（writer_record）。
    facts = {}
    # S1：支持显式 --task 只读指定任务（不再要求绑定）；显式对象即本页的 binding 投影。
    explicit_task = (args.value("--task") or "").strip() or None
    if explicit_task:
        from . import tasks as _tasks_mod
        _explicit_record = _tasks_mod.load_task(ctx.root, explicit_task)
        if _explicit_record is None:
            raise CliError("WF_TARGET_COLLISION",
                           {"reason": "task not found", "task": explicit_task})
        _binding_now = {"object": {"kind": "task", "id": explicit_task},
                        "instance_id": None}
    else:
        # 2026-12-04 盲审 F6：同一对象的**推进者**是可计算事实，必须在只读面可见
        # （写权诊断化后，绑定是唯一依据；此前只在 bind 内核对，status 看不到）。
        _binding_now = session_mod.load_binding(ctx.root, ctx.key(required=False) or "") or {}
    _bound_obj = _binding_now.get("object") or {}
    if not _bound_obj.get("id"):
        # S1：没有默认指针时，status 列出活动任务，供人/AI 取 id 后带 `--task`。
        from . import tasks as _tasks_mod
        _active = []
        for _path, _task in _tasks_mod.iter_tasks(ctx.root):
            if not isinstance(_task, dict) or _task.get("status") == "archived" or _task.get("terminal"):
                continue
            _active.append({"id": _task.get("id"), "title": _task.get("title"),
                            "kind": _task.get("kind"), "status": _task.get("status"),
                            "phase": _task.get("phase"),
                            "paused": bool(_task.get("paused")),
                            "suspended": bool(_task.get("suspended"))})
        facts["active_tasks"] = sorted(_active, key=lambda item: str(item.get("id") or ""))
    if _bound_obj.get("id"):
        _others = [owner for owner in session_mod.binding_owners(
            ctx.root, _bound_obj.get("kind"), str(_bound_obj.get("id")),
            exclude_key=ctx.key(required=False)) if owner != ctx.key(required=False)]
        facts["object_owners"] = _others
        if _others:
            facts["object_shared_note"] = ("该对象同时被其他会话绑定：绑定只是默认指针，"
                                           "记录写由 `.wf-lock` 串行化；改状态前先核对方进度，"
                                           "必要时直接带 `--task <id>` 继续（旧绑定留档）")
    # 被接管/换手后 live 绑定已移除：从 history 报出"曾被接管"，不把同一身份重新解释为未绑定。
    _key_now = ctx.key(required=False)
    if _key_now and not session_mod.load_binding(ctx.root, _key_now):
        import glob as _glob
        _history = sorted(_glob.glob(os.path.join(ctx.root, ".wf/session-bindings/history",
                                                   f"{_key_now}-*.json")))
        if _history:
            facts["binding_history"] = os.path.relpath(_history[-1], ctx.root).replace(os.sep, "/")
            facts["binding_taken_over"] = True
            facts["binding_taken_over_note"] = ("本会话的 live 绑定已被另一会话接管/换手；"
                                                 "要回手直接带 `--task <id>` 继续，不要当成从未绑定")
    # 交接发现面（与 enable 共用 `handover_next_text`）：只把"有交接给我"与 accept 出口
    # 放进 facts；next 仍按真实位置给，不因 handover 抢走（wf-start 读 status --short 的 facts）。
    handover, handover_for_me, handover_hint = handover_next_text(record, ctx.key(required=False))
    facts["handover_for_me"] = handover_for_me
    if handover_hint:
        # 提示只作事实，不参与 next 路由（设计稿 §4.4：handover 只进 facts）。
        facts["legacy_handover_hint"] = handover_hint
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
    facts["writer_record"] = _writer_record_facts(ctx)
    position = codes.position(scope="maintenance" if (record.get("holder") or {}).get("kind") == "maintenance" else None)
    key = ctx.key(required=False)
    if key:
        binding = session_mod.load_binding(ctx.root, key)
        if binding:
            object_ref = binding.get("object") or {}
            task_id = object_ref.get("id") if object_ref.get("kind") == "task" else None
            facts["binding"] = {"object": object_ref, "instance_id": binding.get("instance_id")}
            # 2026-12-06 盲审 P1：同一 session key 的默认指针被另一个 agent/命令流改绑后，
            # 本流看不到 `rebound_from`。从 history 投影"当前指针从哪个对象切来"，让省略
            # `--task` 的命令在只读面就能发现自己会作用到新对象（事实，不阻断）。
            try:
                import glob as _glob

                _hist = sorted(_glob.glob(os.path.join(
                    ctx.root, ".wf/session-bindings/history", f"{key}-*.json")))
                if _hist:
                    _prev = records.load_json(_hist[-1]) or {}
                    _prev_obj = _prev.get("object") or {}
                    if (_prev_obj.get("id") and _prev_obj.get("id") != object_ref.get("id")):
                        facts["binding_rebound_from"] = _prev_obj
                        facts["binding_rebound_note"] = (
                            "本会话的旧默认指针已换过；S1 起写命令不再省略 --task，绑定只作提示。"
                            "要操作哪个对象就在命令里写 `--task <id>`")
            except Exception:  # noqa: BLE001 — 只读投影失败不阻断状态页
                pass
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
                        terminal=task.get("status") == "archived", task=task)
                    return ok(facts={"task": {"id": task_id, "title": task.get("title"),
                                              "status": task.get("status"), "phase": task.get("phase"),
                                              "complexity": plan.get("complexity"), "tdd": plan.get("tdd"),
                                              "directory": _task_directory_fact(ctx, task_id),
                                              "plan_version": tasks_mod.normalized_plan_version(task),
                                              **_short_check(ctx, task)},
                                     "writer": facts.get("writer"),
                                     "handover_for_me": facts.get("handover_for_me"),
                                     "legacy_handover_hint": facts.get("legacy_handover_hint"),
                                     "repair_scope": short_scope,
                                     "object_owners": facts.get("object_owners"),
                                     "object_shared_note": facts.get("object_shared_note"),
                                     "binding_rebound_from": facts.get("binding_rebound_from"),
                                     "binding_rebound_note": facts.get("binding_rebound_note"),
                                     # A6 裁定：缺登记摘要的遗留记录不计入 C3 阻断，单列在 status
                                     "legacy_unverifiable": review_mod.legacy_unverifiable(ctx, task)},
                              position=position,
                              next_=(facts.get("object_shared_note") and
                                     "另一会话也看过该对象（只是提示）：直接带 `--task <id>` 继续即可；"
                                     "不要按短视图的 task-check 继续")
                              or finish_check_stale_next(task, short_scope)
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
                        terminal=current_task.get("status") == "archived", task=current_task)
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
    # 无论有没有提示都投影这个键：`null` 也是事实（"没有最近对象"），
    # 免得读 §1.3 的人以为 `status` 漏了字段（2026-12-08 盲审 P5）。
    facts["last_object"] = last_object_hint(ctx.root)
    task_facts = facts.get("task") or {}
    # 绑定实例时 `task_facts` 可能为空（实例本身不是任务，游标也还没指向任何任务）：
    # 直接落到位置表的会话条目会给出 "wf enable / wf bind"——对本会话是错的动作，
    # 真正下一步是 `run advance`（r3 后续审查 a.6）。实例分支优先。
    run_next = _run_next_text(facts, task_facts, approved=plan_approved)
    next_text = run_next \
        or finish_check_stale_next(task_facts, facts.get("repair_scope")) \
        or protocol_mod.states().next_for(
            task_facts.get("status"), task_facts.get("phase"),
            paused=bool(task_facts.get("paused")), suspended=bool(task_facts.get("suspended")),
            approved=plan_approved)
    if not task_facts and not facts.get("binding"):
        # 已启用但没有绑定对象：位置表的会话文案还写着"wf enable"（未启用的口径），
        # 会被读成"本会话没启用"（回归：已启用会被读成未启用）。按实际启用事实改口径。
        try:
            session = ctx.session(required=False)
        except CliError:
            # 身份/启用问题由各自出口报告；只读状态页不在这里改写成错误页。
            session = None
        if session is not None and (session.get("activation") or {}).get("enabled") is True:
            next_text = SESSION_UNBOUND_NEXT
    # S1：无对象且无绑定时指向“带 --task 的下一步”；覆盖位置表的 "wf enable" 旧文案。
    if not task_facts and not facts.get("binding") and facts.get("active_tasks"):
        next_text = ("选择任务：带 `--task <id>` 重跑（`status` 已列活动任务），"
                     "或 `task-new` 新建；不需要先 `enable`")
    _trellis = trellis_mod.status_facts(
        ctx.root, deep=True if args.flag("--deep") else None,
        absorption=not args.flag("--short"))
    facts["trellis"] = _trellis
    if "absorption" in _trellis:
        facts["absorption"] = _trellis["absorption"]
    if _trellis["trellis"]["present"]:
        next_text = "先按 facts.trellis.checklist 完成 Trellis 迁移与卸载；业务命令会被阻断"
    return ok(facts=facts, position=position, next_=next_text)


def _run_next_text(facts, task_facts, approved=None):
    """绑定实例时的下一步（唯一实现）：只描述**位置与可用入口**，不给业务判断。

    - 交接事实只进 facts（`handover_for_me`），不抢 next；
    - 实例暂停 → 先恢复；实例已终态但记录组还在 `persist_pending` → 补授权续做提交；
    - 游标指向任务且该任务还在途 → 推进那个任务（四阶段的下一步仍由任务状态表给，
      `approved` 与任务绑定同一口径传入，避免已批准的任务被提示再批准）；
    - 其余情况（尚未生成任务、人判步骤、可略步骤、任务已归档待结案）→ `run advance`。
    """
    binding = facts.get("binding") or {}
    object_ref = binding.get("object") or {}
    if object_ref.get("kind") != "run":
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
        # 旧版隔离字段只作 legacy 事实；它不再阻断归档，也不产生独立状态。
        "legacy_isolated": task.get("isolated"),
        "terminal": task.get("terminal"),
        "title": task.get("title"),
        # 人工验收决定可用它绑定规划版本（等价链归一后的值，不是 plan.version 原文）。
        "plan_version": tasks_mod.normalized_plan_version(task),
        # 直批要用的摘要（= `--draft` 回显的 object_digest，PRD 原始字节的 sha256）：
        # 只放 facts 时人得先跑一次 draft 才拿得到，等于"快通道"没有快路径（2026-12-08 盲审 P5）。
        "prd_digest": _safe_prd_digest(ctx.root, task),
        # 有项目规则但本任务未策展：可计算事实，提示 AI 明确"不相关"而不是静默跳过。
        "spec_uncurated": _spec_uncurated(ctx.root, task),
        # 消费点：有规则却一条都没策展时，明确提示"判一下适不适用"（不是门禁）。
        **({"spec_uncurated_hint": "项目有规则但本任务没策展任何一条："
                                   "判一下这些规则是否适用于本任务，相关的读全（`spec --file`）、"
                                   "不相关的用 `task-curate --none --purpose <依据>` 说清"}
           if _spec_uncurated(ctx.root, task) else {}),
        # 知识处置与活动事实：finish 人判要看到“无更新”与 spec-update 是否矛盾
        # （2026-11-30 盲审 F4 的可见性缺口）。
        "knowledge": task.get("knowledge"),
        "knowledge_activity": task.get("knowledge_activity") or [],
        # 实例任务的产物契约：开工前就能看到必须产出哪些路径（含实例专属落点），
        # 不必回读定义或等归档预检才发现漏了（r3 后续审查 b.2）。
        "step_outputs": list(((task.get("execution") or {}).get("step") or {}).get("outputs") or []),
    }


def _safe_prd_digest(root, task):
    """PRD 摘要（只读投影；读不到就 None，不影响状态页）。"""
    from . import tasks as tasks_mod

    try:
        return tasks_mod.prd_digest(root, task)
    except Exception:      # noqa: BLE001
        return None


def _delivery_facts(ctx, task, check_mod, fingerprint_mod):
    """"人看到的交付内容"摘要（只读投影，不参与判定；失败不阻断状态页）。"""
    try:
        from . import scope as scope_mod

        classified = scope_mod.classify_candidates(ctx.root, task)
        delivery = check_mod.content_paths(ctx, task, classified=classified)
        facts = {"paths": len(delivery),
                 # 路径清单本身（不只是计数）：`archive --commit-delivery --seen-paths` 要用它，
                 # 否则人只能先跑一次 `--draft` 才拿到（2026-12-08 盲审 P5）。
                 "path_list": sorted(delivery),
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


def _short_repair(scope, precheck, acceptances=(), *, terminal=False, task=None):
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
    # 出口按**路径来源**分档（2026-12-08 盲审 P7）：例外路径（开工前就存在）才有
    # `--include-preexisting`/`--workspace-exclusion` 这类处置；本任务新交付的路径只缺
    # "人授权本次提交"这一步——把不适用的处置排第一会让 AI 先试错两次。
    _pending_paths = []
    for item in (precheck.get("blocking") or []):
        if isinstance(item, dict) and str(item.get("code")) == "WF_COMMIT_NOT_AUTHORIZED":
            _pending_paths.extend((item.get("facts") or {}).get("pending_paths") or [])
    _preexisting = set((((task or {}).get("execution") or {}).get("preexisting_paths")) or [])
    _foreign = [path for path in _pending_paths if path in _preexisting]
    _authorization_exits = [
        "把人对本次提交及其精确路径的授权写进决定（`archive --commit-delivery --seen-paths <路径>`，"
        "或 `archive --draft` 后给 `choice=commit` 的 subject 逐条列路径）",
    ] + ([
        "例外路径（开工前已存在）另有处置：出 `archive --draft` 看 `preexisting_note`"
        "（`--include-preexisting` 接手重出草稿，或人签 `--workspace-exclusion` 排除）",
    ] if _foreign else [])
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
    task_id = args.value("--task")
    run_id = args.value("--run")
    if task_id and run_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "gate takes --task or --run, not both"})
    target = ({"kind": "task", "id": task_id} if task_id else
              {"kind": "run", "id": run_id} if run_id else None)
    return gates_mod.evaluate_cli(ctx, due, target=target)


def cmd_inspect(ctx, args):
    from . import tasks as tasks_mod

    return tasks_mod.inspect(ctx, short=args.flag("--short"))


# --------------------------------------------------------------------------
# 会话启用与绑定
# --------------------------------------------------------------------------


def _enable_guards(ctx, session_like):
    """启用 doctor：Trellis 集成面 + 平台可用性。只读；Trellis 不豁免或阻断启用。"""
    trellis_facts = trellis_mod.status_facts(ctx.root)
    code, profile_facts = session_mod.check_platforms(ctx.platforms(), session_like)
    if code:
        raise CliError(code, profile_facts, next_="install（已装齐全部平台）后重试，或换用已安装的宿主")
    warnings = []
    if trellis_facts["trellis"]["present"]:
        warnings.append({
            "reason": "trellis_present",
            "note": ("Trellis 集成/未迁移资料仍在：业务命令会被阻断；按 "
                     "facts.doctor.checklist 先盘点并吸收 spec/研究记录/经验（未做完的 "
                     "Trellis 任务忽略，不新建 Trellis 任务），再写迁移记录并卸载 Trellis"),
            "trellis": trellis_facts["trellis"],
            "migration": trellis_facts["migration"],
        })
    return {"trellis": trellis_facts, "platforms": profile_facts, "warnings": warnings}


def cmd_enable(ctx, args):
    """兼容 doctor（S1b）：只诊断，不写 activation/附件/路由，不阻断写命令。"""
    _check_layout(ctx.root)
    # S1b：doctor 不再从身份/平台猜宿主；wf 的宿主是 dsh（其他宿主配置只作提示）。
    _host_id = "dsh"
    guards = _enable_guards(ctx, {"provider": "wf",
                                  "identity": {"issued_id": "doctor", "host_id": _host_id},
                                  "source": "stateless"})
    _warnings = list(guards.get("warnings") or [])
    _trellis = guards.get("trellis") or {}
    activation = {"enabled": True, "start_source": "doctor", "enabled_at": records.now_str()}
    _next = "enable 仅作诊断；写命令带 `--task <id>`，不需要启用"
    if (_trellis.get("trellis") or {}).get("present"):
        _next = ("先按 facts.doctor.checklist 盘点并吸收 spec/研究记录/经验，"
                 "再完成 Trellis 迁移与卸载；业务命令会被阻断")
    facts = {"enabled": True, "activation": activation, "doctor": _trellis,
             "trellis": _trellis.get("trellis"),
             "migration": _trellis.get("migration"),
             "platforms": guards.get("platforms"), "session_key": None, "binding": None,
             "template": {"session": None, "inputs": {}}}
    if "absorption" in _trellis:
        facts["absorption"] = _trellis["absorption"]
    return ok(warnings=_warnings, facts=facts, next_=_next)


def _runtime_current_task(ctx, kind, target):
    if kind == "task":
        return target
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, target) or {}
    return (run.get("cursor") or {}).get("task_id")


def _inherited_wip(ctx, kind, target):
    """绑定提示返回的保留 WIP；只读事实，不参与判定。"""
    if kind != "task":
        return None
    from . import tasks as tasks_mod

    task = tasks_mod.load_task(ctx.root, target)
    if not isinstance(task, dict):
        return None
    retained = tasks_mod.wip_paths(task)
    registered = bool(retained)
    if not retained:
        from . import scope as scope_mod

        try:
            classified = scope_mod.classify_candidates(ctx.root, task, receipts=())
            dirty = set(scope_mod.uncommitted_paths(ctx.root))
            retained = sorted(set(classified["buckets"]["e"]) & dirty)
        except Exception:  # noqa: BLE001
            retained = []
    if not retained:
        return None
    return {"task": target, "paths": retained, "registered": registered,
            "wip": (task.get("handoff") or {}).get("wip")}




def _eligible_task_bind(ctx, task):
    """只读资格投影（ready 使用）：在途实例成员不得按独立任务接续。"""
    from . import runs as runs_mod

    state = runs_mod.binding_state(ctx.root, task)
    kind = state["state"]
    if kind in (runs_mod.BINDING_NORMAL, runs_mod.BINDING_ABNORMAL_UNLICENSED,
                runs_mod.BINDING_IN_FLIGHT):
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "task belongs to a run", "run_id": state.get("run_id")})
    if kind == runs_mod.BINDING_MISSING:
        raise CliError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing"})
    return None


def _eligible_run_bind(ctx, run_id):
    """只读资格投影：实例存在即可提示（不写判定）。"""
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise CliError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    if run.get("terminal") is not None:
        raise CliError("WF_BINDING_MISMATCH", {"reason": "run already terminal", "run": run_id})
    return {"kind": "run", "id": run_id}


def last_object_hint(root):
    """读 `.wf/.runtime/last-object.json`（`bind` 写的"最近对象"提示）。

    它是**提示不是判定**：`status`/`ready` 回显它，帮人多会话时确认"上次看到的是哪个对象"；
    写命令仍要求显式 `--task`/`--run`，不从这里补默认对象。
    """
    try:
        data = records.load_json(join(root, ".wf/.runtime/last-object.json"), None)
    except records.RecordInvalid:
        return None
    if not isinstance(data, dict) or not data.get("id"):
        return None
    return data


def cmd_bind(ctx, args, kind="task"):
    """记"最近对象"提示（`status`/`ready` 会回显它）；**不参与任何判定**，也不补默认对象。"""
    _check_layout(ctx.root)
    if kind == "task" and args.value("--run"):
        kind = "run"
    target = args.value("--task") or args.value("--run")
    if not target:
        raise CliError("WF_USAGE_INVALID", {"reason": "bind requires --task <id> or --run <id>"})
    from . import runs as runs_mod
    from . import tasks as tasks_mod
    if kind == "task":
        record = tasks_mod.load_task(ctx.root, target)
    else:
        record = runs_mod.load_run(ctx.root, target)
    if not isinstance(record, dict):
        raise CliError("WF_TARGET_MISSING", {"reason": f"{kind} not found", kind: target})
    hint = {"kind": kind, "id": target, "at": records.now_str(), "authoritative": False}
    path = join(ctx.root, ".wf/.runtime/last-object.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    records.write_json(path, hint)
    binding = {"schema_version": 1, "id": f"{kind}:{target}", "object": {"kind": kind, "id": target},
               "instance_id": None, "hint": True, "updated_at": hint["at"]}
    return ok(
        facts={"binding": binding, "hint": hint, "inherited_wip": _inherited_wip(ctx, kind, target)},
        position=codes.position(scope=kind, task_id=target),
        next_="已记为「最近对象」提示（status/ready 会回显）；写命令仍带 `--task <id>`",
    )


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


def _writer_record_facts(ctx):
    fn = getattr(ctx, "writer_record_facts", None)
    return fn() if callable(fn) else {}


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
        # 占位句不只在开头：`archive --draft` 的 subject 是 `finish <id>：TODO（人写：…）`，
        # 只核前缀会让"人已了解结果与未核实项"原样留成占位（2026-12-08 盲审 F1）。
        todo_fields = [key for key in DECISION_FIELDS
                       if "TODO" in str(item.get(key) or "")]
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
        # 不再静默改写：把占位句换成 `finish <id>` 等于替人写了一句零信息的话，
        # 校验层随后也会拒（占位句必须由人替换）。
        if "TODO" in str(copy.get("subject") or ""):
            raise CliError("WF_RECORD_INVALID",
                           {"reason": "decision subject still carries a draft placeholder (TODO)",
                            "subject": str(copy.get("subject"))[:200],
                            "exits": ["把 subject 里的 `TODO（人写：…）` 换成人的真实表述后重试"]})
        out.append(copy)
    return _validate_decisions(out, require_human=True)

def _irreversible_projection(root, task, draft_grant_paths=None):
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
        grant_paths = sorted(set(_pending) | set(tasks_mod.commit_grant_paths(task) or [])
                             | {path for path in (draft_grant_paths or []) if isinstance(path, str)})
    except Exception as exc:  # noqa: BLE001 — 只读投影失败不阻断预览，但必须可见
        return {"repo_rule_files": [], "deleted_paths": [], "missing_authorizations": [],
                "unavailable": f"拟提交路径不可得：{exc}",
                "exits": ["先跑 `status`/`stop --preview` 的 buckets 确认交付面后重试"]}
    rule_hits, deleted = [], []
    try:
        # 真上下文（十一轮 a P1-1 附带）：不传 None——helper 现在恰好不读 ctx，
        # 一旦读取会被外层 except 折成"不可得"预览静默降级。
        # 已被本次提交授权精确覆盖的规则文件不再单列（与归档/stop 的守卫同一实现）。
        rule_hits = authorize_mod.repo_rule_paths(
            type("C", (), {"root": str(root)})(), grant_paths, granted=grant_paths)
    except Exception as exc:  # noqa: BLE001
        unavailable.append(f"规则文件命中不可得：{exc}")
    try:
        deleted = authorize_mod.delete_paths(
            None, tasks_mod._deleted_paths_in_scope(str(root), grant_paths), granted=grant_paths)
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
    # 单审查者/同名审查者的独立性提示随收工预览上抛：人判点该看到"本轮只有一位审查者"，
    # 但它是**提醒不是阻断**（2026-12-08 人裁：人数靠人自觉，不设准入）。
    try:
        from . import review as _review_mod

        _result = ((task.get("reviews") or {}).get("result") or {})
        _facts = (_result.get("facts") or {})
        if _result.get("verdict") in ("pass", "fail"):
            # 接受记录只作留痕：读**当前有效记录**（唯一实现），不读上一次判定的调用参数，
            # 否则"重试时没再传 --single-reviewer-acceptance"会让有效记录从预览里消失
            # （2026-12-08 评审点 2）。
            _projection = _review_mod.acceptance_projection(task, int(_result.get("round") or 0)) or {}
            _items = list(_facts.get("advisory") or [])
            if _items or _projection:
                payload["review_advisory"] = {
                    "items": _items,
                    "accepted": _projection.get("single_reviewer_accepted"),
                    "revoked": _projection.get("single_reviewer_acceptance_revoked"),
                    "note": "本轮审查的独立性提示：是否换个不同的 agent/CLI 再审一遍由人把握",
                }
    except Exception:   # noqa: BLE001 — 投影失败不阻断预览
        pass
    return payload


def cmd_stop(ctx, args):
    # 可识别的复用歧义下不替人选对象：显式 `--task` 或换会话；预览只读，仍可用。
    explicit_task = (args.value("--task") or "").strip() or None
    resolve_identity_quietly(ctx)
    if not explicit_task and ctx.key(required=False) is None:
        raise CliError(
            "WF_USAGE_INVALID",
            {"reason": "stop requires an explicit --task <id>",
             "exits": ["用 `wf status` 列活动任务，带 `--task <id>` 重跑",
                       "只读预览仍可用：`stop --task <id> --preview`"]},
            next_="对象由命令行给出：带 `--task <id>` 重跑")
    path = args.value("--decision")
    if args.flag("--draft"):
        # 十六轮批V：收工决定草稿——commit 条目的 subject 预填待提交路径，
        # choice/reason 由人定（TODO 占位，照抄会被预检拒）；不要求写权，只读绑定。
        import os as _os

        _key_now = ctx.key(required=False)
        binding = session_mod.load_binding(ctx.root, _key_now) if _key_now else None
        object_ref = (binding or {}).get("object") or {}
        if explicit_task:
            object_ref = {"kind": "task", "id": explicit_task}
        if object_ref.get("kind") != "task":
            # 实例绑定会话的正确出口与 `stop_work` 主路径同口径（六轮复核 A5）：
            # 停止/收工不作用于实例；实例内暂停用 task-pause，实例整体用 run pause/terminate。
            raise CliError("WF_BINDING_MISMATCH",
                           {"reason": ("本会话没有绑定对象" if not object_ref else "实例对象不用 stop 收工"),
                            "bound": object_ref},
                           next_=("先选择对象：直接带 `--task <id>`（既有）或 `task-new`（新建）；"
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
}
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

        binding = session_mod.load_binding(ctx.root, ctx.key()) if ctx.key(required=False) else None
        object_ref = (binding or {}).get("object") or {}
        if explicit_task:
            object_ref = {"kind": "task", "id": explicit_task}
        if object_ref.get("kind") != "task":
            # 与 `stop --draft` / `stop_work` 主路径同口径（三轮审查 b-2）
            raise CliError("WF_BINDING_MISMATCH",
                           {"reason": ("本会话没有绑定对象" if not object_ref else "实例对象不用 stop 收工"),
                            "bound": object_ref},
                           next_=("先选择对象：直接带 `--task <id>`（既有）或 `task-new`（新建）；"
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
        # 预览只列**本任务要处置的**路径：全工作区清单会让 AI 去给别的任务处置、再撞 foreign
        # （2026-12-08 盲审：6 个在途任务时列出 20+ 条别的任务的记录）。别处的未提交路径只给计数。
        _mine = set()
        for _bucket in ("e", "a", "c", "d"):
            _mine.update(_buckets.get(_bucket) or [])
        _all_uncommitted = sorted(scope_mod.uncommitted_paths(ctx.root))
        _others = [path for path in _all_uncommitted if path not in _mine]
        facts = {
            "task": {"id": task.get("id"), "phase": task.get("phase"), "title": task.get("title")},
            "choice": choice,
            "buckets": _buckets,
            "uncommitted": sorted(_mine),
            "uncommitted_other": {"count": len(_others),
                                  "note": "这些不在本任务的处置面内（别的对象/外来改动）；不要替它们处置"},
            "note": "预览只读；本次未写入任何记录",
        }
        # P1-1（九轮）：不可逆确认投影——提交会触发哪类 K6 确认、缺哪条 record，
        # 在"先看后定"的决策位就要给（不要等 archive 拒绝时才暴露）。
        facts["irreversible"] = _irreversible_projection(ctx.root, task)
        # b-1（九轮，事实不阻断）：开工前已存在的交付路径——归属要人确认
        if classified.get("preexisting_in_scope"):
            facts["preexisting_in_scope"] = classified["preexisting_in_scope"]
        return ok(facts=facts, position=codes.position(scope="task", phase=task.get("phase"),
                                                       task_id=task.get("id")),
                  next_="按预览结果选定处置后写决定文件，去掉 --preview 重跑")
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

    return tasks_mod.stop_work(ctx, decisions, choices[0], task_id=explicit_task)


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
    # 没有 ready 候选时的下一步必须**可执行**（2026-12-08 盲审 P3：此前一律回"用 task-new
    # 建新对象"，在"有对象但都在等批准/等自己推进"时会把 AI 送去建重复对象）。
    # 多候选时**不替调用者挑一个**（设计稿 §1.3：读命令列出事实、不选对象）：
    # 只有唯一在途任务时才能点名；多个时只给候选清单。有 `last_object` 提示时优先提它。
    _in_progress = [(item.get("id"), item.get("phase")) for item in entries
                    if item.get("status") == "in_progress"]
    _last_hint = last_object_hint(ctx.root) or {}
    if _last_hint.get("kind") == "task" and any(item[0] == _last_hint.get("id") for item in _in_progress):
        _in_progress = [item for item in _in_progress if item[0] == _last_hint["id"]] + [
            item for item in _in_progress if item[0] != _last_hint["id"]]
    suggested_phase = _in_progress[0] if len(_in_progress) == 1 else None
    suggested_approval = next((item.get("id") for item in entries
                               if item.get("status") == "not_started"
                               or (item.get("status") == "in_progress"
                                   and item.get("phase") == "plan")), None)
    facts = {"tasks": entries, "suggested": suggested, "last_object": last_object_hint(ctx.root),
             "run_candidates": run_candidates, "suggested_run": suggested_run,
             "runs": groups}
    warnings = []
    if unreadable_runs:
        warnings.append({"area": "runs", "unreadable": unreadable_runs})
    return ok(
        facts=facts,
        position=codes.position(scope="session"),
        next_=((f"直接带 `--task {suggested}` 接着推进该对象（不需要先 bind）") if suggested else
               (f"直接带 `--run {suggested_run}` 接续在途实例（不需要先 bind）") if suggested_run else
               (f"在途对象只有 {suggested_phase[0]}（{suggested_phase[1]}）：按它的 `status --task "
                f"{suggested_phase[0]}` 推进") if suggested_phase else
               (f"待批准的规划：`task-approve --task {suggested_approval}`（人批后 `task-start`）")
               if suggested_approval else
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
    entries, warnings = [], []
    reads = []
    for item, meta in zip(batch["files"], metadatas):
        entry = {"path": item["path"], "codepoints": item["codepoints"],
                 "complete": item["complete"], "over_budget": item["over_budget"],
                 "truncated": item["truncated"], "digest": item["digest"],
                 "metadata": meta["metadata"]}
        if item["complete"]:
            entry["content"] = item["text"]
            if item["over_budget"]:
                warnings.append({"path": item["path"], "note": "超预算完整读取",
                                 "codepoints": item["codepoints"], "budget": budget})
        else:
            entry["reminder"] = item["reminder"]
            warnings.append({"path": item["path"], "note": "预算降级：短提醒，未完整读取",
                             "codepoints": item["codepoints"], "budget": budget})
        if key:
            # 截断条目也入册（complete=false，机制稿 §8.3「不把提醒/摘要标为 complete」）：
            # 「正文被预算截断」是设计稿 §6.2 的门禁事实，不记下来就退化成"没读"（unread
            # 事实、不阻断），Check 无从核起。截断条目的 codepoints 记实际交付的提醒长度。
            reads.append({"path": item["path"], "digest": item["digest"],
                          "complete": item["complete"],
                          "codepoints": item["codepoints"] if item["complete"]
                          else len(item["reminder"]),
                          "budget": budget})
        if meta["problems"]:
            warnings.append({"path": item["path"], "note": "metadata not parseable",
                             "problems": meta["problems"]})
        entries.append(entry)
    # 一次读改写落盘整批回执：写失败如实回执（不因带 key 就报 written），并提示重读自愈。
    sidecar = (spec_mod.record_reads(ctx.root, key, reads)
               if key else {"written": False, "reason": "no task key"})
    receipt = "written" if sidecar.get("written") else "not_recorded"
    if key and not sidecar.get("written"):
        warnings.append({"note": "读取回执未写入", "reason": sidecar.get("reason"),
                         "effect": "开工/Check 按未读处理；重跑一次本命令即恢复"})
    next_text = "按正文执行；Check 期会核对读取记录与版本"
    if batch["truncated"]:
        next_text = ("预算已满：其余文件只有索引/短提醒（已按未完整读取留痕）；依赖前用 "
                     "`spec --file <path>` 逐个读全，或缩小本次策展范围")
    if key and not sidecar.get("written"):
        next_text += "；读取回执写入失败（见 warnings）：重跑一次本命令即恢复，否则开工/Check 按未读处理"
    if not key:
        next_text += "；本次读取未计入任何任务：要计入本任务读取，带 `--task <id>` 重跑"
    payload = ok(
        facts={"files": entries, "budget": budget,
               "total_codepoints": batch["total_codepoints"],
               "over_budget": batch["over_budget"],
               "truncated": batch["truncated"], "loaded": batch["loaded"],
               "sidecar": sidecar,
               "receipt": receipt},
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
    matched_flag = args.flag("--matched")
    given = [name for name, value in (("--file", path), ("--files", files_arg),
                                      ("--files-from", files_from), ("--matched", matched_flag)) if value]
    if len(given) > 1:
        raise CliError("WF_USAGE_INVALID", {"reason": f"spec accepts one of {given}, not several",
                                            "given": given})
    if not given:
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "spec requires --file <RepoPath>, --files <a,b,...> or --files-from <清单文件>",
                        "exits": ["路径含空格/逗号时把逐行路径写进清单文件，用 --files-from 传入"]})
    # 只读读取不要求会话身份：没有 `--task`/信封时仍应返回正文（回执只在有 key 时记）。
    key = ctx.key(required=False)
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
    if matched_flag:
        from . import tasks as tasks_mod

        task_id = args.value("--task")
        task = tasks_mod.load_task(ctx.root, task_id) if task_id else None
        if not isinstance(task, dict):
            raise CliError("WF_USAGE_INVALID", {
                "reason": "spec --matched requires an explicit --task <id>",
                "exits": ["`wf status` 列活动任务，取 id 后带 `--task <id> --matched` 重跑",
                          "只为读正文、不记读取回执时用 `spec --file <路径>`（不需要 --task）"],
            })
        paths = tasks_mod.approved_touch_paths(task) or []
        matched, unparsed = spec_mod.match(ctx.root, paths)
        # 不可解析条目**一律回显**（2026-12-08 盲审 P2）：此前这里拿"规则文件路径"去比
        # 触碰面（方向反了——规则与任务是通过规则声明的 `paths` 关联的），于是元数据坏掉的
        # 规则被静默丢掉、`--matched` 报"本任务无相关规则"，规则就此不参与策展/覆盖/读取。
        # 现在：全部列为 facts.unparsed 并提示先修；不阻断已匹配规则的正文输出（那些是另一批文件）。
        if unparsed:
            raise CliError("WF_SPEC_INCOMPLETE", {
                "reason": "有 spec 条目元数据不可解析：无法判断它们是否命中本任务",
                "unparsed": unparsed,
                "matched": matched,
                "exits": ["按 `.wf/templates/spec/rule.md` 修好这些文件的 frontmatter 后重跑 `spec --matched`",
                          "`author` 只接受 `human|ai`（不是 `human:<来源>`）；`verified_at` 用 ISO 时间"],
            }, next_="修 frontmatter 后重跑；这些规则现在既不能策展也不能被读全")
        if not matched:
            # 与 task-flow 同一口径：只有"含通配段且无具体命中"时推迟到 Check（`deferred=wildcard`），
            # 不记 `none`、不阻断；具体路径全部无命中才是"无相关规则"（可 `task-curate --none`）。
            wildcard_only = bool(paths) and all(any(ch in str(item) for ch in "*?[") for item in paths)
            if wildcard_only:
                return ok(facts={"matched": [], "unparsed": [], "deferred": "wildcard",
                                 "task": task_id, "touch_paths": paths},
                          next_="通配触碰面暂无可核规则：按实际交付路径在 Check 时判定；"
                                "现在不需要 `task-curate --none`")
            # 无通配段且无命中 = "本任务没有相关规则"：开工入口会自动记 `curation_declared_none`
            # （2026-11-30 人裁 A），这里不阻断、也不要求先跑 `task-curate --none`
            # （2026-12-08 盲走：此前 `spec --matched` 与速查表/开工口径三处不一致）。
            return ok(facts={"matched": [], "unparsed": [], "deferred": "no-match",
                             "task": task_id, "touch_paths": paths,
                             "note": "触碰面无通配段且无命中：开工/Check 会按同一判据自动登记 none，"
                                     "不需要额外的 task-curate --none"},
                      next_="直接开工；需要自证无相关规则时再 `task-curate --none --purpose <依据>`")
        # `spec.match` 返回的是规则对象（含 metadata/排序键），批量读取只接受路径字符串。
        # unparsed 非空已在上面对所有条目直接拒绝，这里不再有"无关不可解析"的分支。
        return _cmd_spec_batch(ctx, args, [item["path"] for item in matched], key, spec_mod)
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
    sidecar = (spec_mod.record_read(
        ctx.root, key, relative,
        complete=True,
        deliver_codepoints=loaded["codepoints"],
        budget=budget,
        digest=loaded["digest"],
    ) if key else {"written": False, "reason": "no task key"})
    warnings = []
    if loaded["over_budget"]:
        warnings.append({"path": relative, "note": "超预算完整读取", "codepoints": loaded["codepoints"],
                         "budget": budget})
    if loaded_meta["problems"]:
        warnings.append({"path": relative, "note": "metadata not parseable", "problems": loaded_meta["problems"]})
    if key and not sidecar.get("written"):
        # 回执写失败如实可见（设计稿 §6.2「写失败只降级可见并重读」），不因带 key 就报 written。
        warnings.append({"note": "读取回执未写入", "reason": sidecar.get("reason"),
                         "effect": "开工/Check 按未读处理；重跑一次本命令即恢复"})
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
            "receipt": "written" if sidecar.get("written") else "not_recorded",
        },
        position=codes.position(scope="session"),
        next_=("按正文执行；Check 期会核对读取记录与版本" if sidecar.get("written") else
               ("读取回执写入失败（见 warnings）：重跑一次本命令即恢复；不恢复则开工/Check 按未读处理"
                if key else
                "本次读取未计入任何任务：要计入本任务读取，带 `--task <id>` 重跑")),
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


def _review_command(kind):
    def handler(ctx, args):
        from . import review as review_mod, tasks as tasks_mod

        task_id = args.value("--task")
        if not task_id:
            raise CliError("WF_PATH_INVALID", {"reason": f"review-{kind} requires --task <id>"})
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        # 2026-12-05（写权降级批 1）：写轮次/判定记录的入口必须核会话绑定。
        # 门禁放在**命令入口**（与 `cmd_task_check` 同层），不放域函数：`review.decide`
        # 之类的域函数只算判定，直接调用它的场景不该被要求完整会话事实。
        # `context` 只写项目树外暂存材料，不写项目记录，故不核绑定。
        if kind in ("launch", "import", "decide"):
            tasks_mod.write_scope(ctx, task_id)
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
                                         implementation_cli=args.value("--implementation-cli"),
                                         export_ok=args.flag("--export-ok"),
                                         quote=args.value("--quote"), source=args.value("--source"))
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        if kind == "context":
            round_no = args.value("--round")
            try:
                return review_mod.context(ctx, task, int(round_no) if round_no else None,
                                          reset=args.flag("--reset"), as_value=args.value("--as"),
                                          minimal=args.flag("--minimal"))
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
        draft_full = args.value("--main-review-draft-full")
        if draft or draft_full:
            try:
                facts = review_mod.main_review_draft(ctx, task, int(round_no) if round_no else None,
                                                     draft or draft_full,
                                                     minimal=not bool(draft_full))
                return codes.result(
                    "WF_OK",
                    object={"id": task.get("id"), "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                    next_="最小复核：填 verdict 与每条 blocking 的 check/basis，再用 --main-review <同一文件> 重跑"
                          "（要写五轴/reliance 时用 --main-review-draft-full 取全量骨架）",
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
                         "evidence_refs": ["TODO（verified 关闭至少一条 v:<本次 Check 通过的验证> / "
                                           "p:<交付/触碰面内路径> / d:<当前锚点差异位置，有差异时>；"
                                           "报告陈述/验收项/判断记录不能单独关闭）"],
                         "reason": "TODO（处置依据：自己复现后修好并重查通过 / 经复核认定误报 / 已重分类）",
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
        args.flag("--form-tolerant")  # 兼容旧旗标：默认已容错；--strict-form 优先
        try:
            return review_mod.decide(ctx, task, int(round_no) if round_no else None,
                                     resolve_input_path(args.value("--plan")), args.value("--unavailable"),
                                     register_only=args.flag("--register-only"),
                                     gap_acceptance_path=resolve_input_path(args.value("--gap-acceptance")),
                                     main_review_path=resolve_input_path(args.value("--main-review")),
                                     single_reviewer_acceptance_path=resolve_input_path(args.value("--single-reviewer-acceptance")),
                                     single_reviewer_revoke_path=resolve_input_path(args.value("--single-reviewer-acceptance-revoke")),
                                     form_tolerant=not args.flag("--strict-form"),
                                     single_quote=args.value("--single-reviewer-acceptance-quote"),
                                     single_source=args.value("--single-reviewer-acceptance-source"))
        except review_mod.ReviewError as exc:
            raise CliError(exc.code, exc.facts)

    return handler


def cmd_confirm_executor(ctx, args):
    """兼容入口：真实核对当前解释器（配置键可用 + 版本满足），不写确认记录。"""
    import shutil
    import subprocess
    import sys as _sys

    from . import config as config_mod

    record, problems = config_mod.load_project_config(ctx.root, allow_missing=True)
    value, problem = config_mod.value_of(record, problems, "python_executable")
    candidate = value or shutil.which("python3")
    if problem or not candidate:
        raise CliError("WF_EXECUTOR_UNCONFIRMED",
                       {"reason": problem or "no python_executable configured and no system python3",
                        "key": "python_executable"},
                       next_="修正项目/全局 python_executable 键，或安装 Python>=3.11 后重试")
    if not os.path.isabs(candidate):
        candidate = os.path.join(str(ctx.root), candidate)
    if not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
        raise CliError("WF_EXECUTOR_UNCONFIRMED",
                       {"candidate": candidate, "reason": "not an executable file"},
                       next_="把 python_executable 指向可执行的 Python>=3.11")
    try:
        version_text = subprocess.run([candidate, "--version"], capture_output=True, text=True,
                                      check=False).stdout.strip()
    except OSError as exc:
        raise CliError("WF_EXECUTOR_UNCONFIRMED", {"candidate": candidate, "detail": str(exc)},
                       next_="修正配置后重试")
    if _sys.version_info < (3, 11) and "3.1" not in version_text:
        raise CliError("WF_EXECUTOR_UNCONFIRMED",
                       {"candidate": candidate, "version": version_text, "required": "Python >= 3.11"},
                       next_="改选已核实可用的 Python 3.11+ 解释器")
    return ok(facts={"confirmed": True, "mode": "config-and-version", "candidate": candidate,
                     "version": version_text,
                     "note": "已核对配置键与版本；无需确认记录"},
              next_="直接重入原操作")


# 帮助里的取值域由 `decisions.DOMAINS` 生成（唯一登记处）：dogfood 里 `approve-light`/
# `mechanical` 的残留就是帮助与登记域各写一份造成的。
PLAN_APPROVAL_CHOICES = "|".join(decisions_mod.DOMAINS["plan_approval"])
MECHANICAL_REVISION_CHOICES = "|".join(decisions_mod.DOMAINS["mechanical_revision"])

COMMAND_HELP = {
    "task-new": {
        "purpose": "建任务（ordinary/initialize/bootstrap）；返回新 id，后续写命令带 --task（绑定只是提示）",
        "args": {"--kind": "ordinary|initialize|bootstrap（必填）", "--title": "标题（必填）",
                 "--template": "任务模板目录（缺省 `.wf/templates/task`；自定义目录时显式传）",
                 "--request-id": "可选：显式请求 id，只有它参与幂等——同一次创建超时/回显丢失后，**用同一个 --request-id 重跑**会返回同一任务（facts.resumed）。不传则每次都新建（不按标题判重，所以照原命令重跑会写出第二份任务；同名在途任务只回显 same_title_in_flight）"},
        "example": "wf.py task-new --kind \"ordinary\" --title \"补边界用例\" --json",
    },
    "task-approve": {
        "purpose": "记录人的规划批准（含复杂度与 TDD 的人工确认）",
        "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--decision": "决定文件（必填，JSON 数组）",
                 "--draft": "只读生成批准决定草稿：先按正式入口同判据预检 PRD，问题逐项给 facts.repairs（where/got/expect/fix），修完再请人批准（模板/plan 块/占位/"
                            "touch_paths，不合格拒绝并给问题清单），通过后 object_digest 预填当前 PRD 摘要；"
                            "**机读块的验证项**：argv 用 {kind:argv, argv:[...]}；需要人判断的用 "
                            "{kind:manual, criterion:'人看什么算通过'}——criterion 在 invocation 内（不是条目顶层）；"
                            "加 --out 直接落盘，供 --from-draft 转录。TODO 占位须人替换。草稿只含批准条目"
                            "（已有批准时附机械修订）；同批 replan 需按 inputs 自行补一条，草稿不默认生成"
                            "（避免普通重批被误当回 Plan）",
                 "--complexity": "人把入口提议改成另一级时用：`--draft` 时按该级生成产物骨架；与 `--approve` 同给时直接记成人选定的分级（`confirmed_source=decision`）。取值 light|complex（"
                                 "缺省取入口提议）",
                 "--approve": "直接批准：入口按当前 PRD 算 object_digest/artifacts/plan_version，"
                              "人给 --quote 原话与 --seen-digest（缺摘要改走 --draft；与 --decision/--from-draft 互斥）",
                 "--seen-digest": "与 --approve 同用（必填）：人看到的那份 PRD 摘要（与当前不符即拒；缺它改走 --draft）",
                 "--from-draft": "读取 --draft 保存的 JSON，按 approve 条目转录成决定"
                                 "（at 取当前、reason 取 --quote）；有 plan-q 时用 --plan-answers 批量作答"
                                 "（与 --from-draft 同用即可，不需要另写 --decision 数组）",
                 "--quote": "与 --from-draft 同用：人对本次批准的原话（草稿里的 TODO reason/source 由它填；"
                            "两处不一致时以 --quote/--source 为准）",
                 "--source": "与 --from-draft/--approve 同用：批准人身份 human:<来源>（必填；直连通道不再默认）",
                 "--plan-answers": "plan-q 批量作答文件：{prd_digest: <值就是 --draft 回显的 object_digest（同一串 sha256）>, "
                                   "plan-q-1: {choice, reason}, ...}；空 choice 拒绝；摘要与当前 PRD 不符拒绝"
                                   "（防旧答案填新问题）；需 --source human:<来源>；仍需 --decision/--from-draft 提供批准条目"
                                   "（有未答 plan-q 时直接批准会被拒）",
                 "--normalize-equivalent": "只读核对可证明的规范化等价（行尾/PRD 机读块 JSON 空白与键序/"
                                           "implement 进度勾选）；成立则衔接版本、不需要决定文件；"
                                           "范围未变时保留批准身份与旧快照，旧 Check 不因格式修订失效；"
                                           "不可证明时拒绝，走机械修订（人签）或重批",
                 "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
                 "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）"},
        "inputs": {"decision[]": {"source": "人答复来源（必填）", "at": "时间（必填）",
                                  "subject": "人读的线索，**必须含任务 id**：摘要只绑内容，"
                                             "两份字节相同的 PRD 靠它区分任务（次级绑定，不是替代摘要）",
                                  "artifacts": "**必填**（0.0.1 起）：`{路径: 摘要}`，草稿按当时适用的产物预填"
                                               "（light 只有 prd；complex 含 design/implement）。核当前值且必须覆盖当前产物集——"
                                               "产物被改、被删或**新增**都算没看过，一律拒；"
                                               "0.1.7 及更早的决定重导会被拒，按 `expected_artifacts` 补即可",
                                  "plan.contract_changes": "可选：声明本次改变对外契约（要求 plan.complexity=complex；自动模式下这是声明载体）",
                                  "plan.review_environment": "复杂任务可选：人确认的**审查** CLI 可用名单（不是实施 CLI）；review-launch 核对本次声明的 reviewer CLI 是否在名单里，不在只给 warning，不阻断发起。人数与独立性靠人自觉（只作 advisory），不是完成条件",
                                  "resolutions": "可选：与批准同批提交的未核实项处置数组（形状同 task-replan；机械修订决定不接受）；入口复用 verify resolve 的同一判据",
                                  "object_digest": "当前 PRD 的 sha256（**必填**：缺或不等即 "
                                                   "WF_APPROVAL_MISSING 并回显 expected_prd_digest。"
                                                   "用 `--draft --out <文件>` 预填；`--from-draft` 转录，"
                                                   "不要按批准时刻现算——人看 A、批准 B 会被这条拦住）",
                                  "choice": f"批准：{PLAN_APPROVAL_CHOICES}；"
                                            f"机械修订：{MECHANICAL_REVISION_CHOICES}（必填）",
                                  "生成代次": "已退役：代次只作诊断投影，入口不再读取 inputs.generation，"
                                            "也不需要手填（2026-12-05）",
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
                   "args": {"--task": "任务 id（必填；不再从绑定补默认）",
                            "--workspace-exclusion": "外来改动排除声明文件：数组元素 {choice: \"排除外来改动\", paths: [具体路径], by: \"human:<来源>\", at, quote, source: \"user-declared\", owner_task?, action?}（人确认不属于本任务；按记录时摘要绑定、内容一变即失效；`owner_task` 绑定他任务归属证据——该任务仍在进行且批准面覆盖时内容变化只作提示，`action: \"release\"` 撤回排除）"},
                   "example": "wf.py task-start --task \"<id>\" --json"},
    "task-check": {
        "purpose": "按批准验证实际执行并写 check 结果（复杂任务要双轴内部审查文件；轻量任务可内联一句或省略）",
        "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--review-notes": "双轴内部审查结论 JSON（**复杂任务必填**：复杂/行为变更的双轴仍是固定步骤；结论在调用前写好——Check 会按批准定义重跑验证，先拿到本轮证据再写结论；放在当前任务目录内——用 `wf.py status` 回显的 directory（形如 `<id>-<slug>`），如 .wf/tasks/<id>-<slug>/notes.json；相对路径先按任务目录解析、找不到再按进程 CWD，任务目录内的 `notes.json` 可直接写；放错目录会被当成外来改动）。TDD 开启且 `tdd_applicability=code` 时，同一文件顶层还要写 `tdd_evidence`（形状见 inputs；`--review-notes-draft` 骨架在适用时已含该块）",
                 "--self-review": "轻量任务的内部双轴自评（可选；与 `--review-notes` 互斥，复杂任务不接受）：一句结论同时作为两轴 pass 的依据并绑定本次 Check 锚点；不写则记 `not_required` 事实，不再阻断 Check",
                 "--accept": "直接给一条人工/直接验收结论：验收项 id（与 --decision 互斥）",
                 "--source": "与 --accept 同用：人身份 human:<来源>（必填）",
                 "--seen-digest": "与 --accept 同用（必填）：人看到的内容摘要（与当前不符即拒；缺它改走 --decision-draft）",
                 "--seen-plan-version": "与 --accept 同用（必填）：人看到验收口径时的规划版本（口径变了即拒）",
                 "--conclusion": "与 --accept 同用：passed|failed",
                 "--reason": "与 --accept 同用：人的依据",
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
                          "（相对路径按任务目录解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定：绑定不是写权限））；"
                          "默认不覆盖已有文件。不给则只打印。写的是输入骨架，不产生判定字段",
                 "--force": "与 --out 同用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）",
                 "--decision-draft": "只读生成决定骨架：人工验证/直接验收项预填 plan_version/object_digest 与 content_digest（分项按 content_paths 取；与 --workspace-exclusion 同用，摘要按排除后的分类）；"
                                     "触及批准面的外部提交也给出 `commit`/`diff_digest` 与提交后通过的验证候选（`v:<id>`）。"
                                     "不落盘、不要求写权；与 --review-notes-draft 互斥",
                 "--decision": "可选：决定文件（数组，每条仍须满足 Decision 六字段）。**调试裁定**"
                               "（`subject=debug-ruling-<verification>-<multiple>`）也要 `object_digest`"
                               "（取 `status --json` 的 `facts.task.plan_version`；先跑 `--decision-draft` 可拿到预填值）。"
                               "**外部提交影响核对**：条目带 `choice=已核对无影响`、"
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
                 "--workspace-exclusion": "外来改动排除声明文件：数组元素 {choice: \"排除外来改动\", paths: [具体路径], by: \"human:<来源>\", at, quote, source: \"user-declared\", owner_task?, action?}（人确认不属于本任务；按记录时摘要绑定、内容一变即失效；`owner_task` 绑定他任务归属证据——该任务仍在进行且批准面覆盖时内容变化只作提示，`action: \"release\"` 撤回排除）",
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
                       "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--decision": "no-update|updated",
                                "--no-update": "简写：等价于 --decision no-update",
                                "--changes": "updated 时的知识变更清单 JSON 数组。可省略：decision=updated 且任务已有 "
                                             "spec-update 的 knowledge_activity 时，入口从该活动事实派生（不再手抄，"
                                             "facts.changes_derived_from_activity=true）。提供时接受两种形状：legacy "
                                             "{action,path,reason,summary} 或 spec-update {operation,old_paths,new_paths}；"
                                             "条目缺 action/operation 或路径字段类型不对即拒绝",
                                "--changes-draft": "只读生成 changes 骨架（打印目标路径与 TODO；加 --out 直接落盘）",
                                "--out": "changes-draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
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
                               "写文件只核路径边界与 --force（不核绑定））",
                      "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）",
                     "--task": "收工对象 id（必填）"},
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
                "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--decision": "决定文件（必填）",
                         "--draft": "生成决定文件草稿（免 --decision，不要求写权与绑定；--out 落盘要求已绑定；"
                                    "可同时给 --from-draft <刚展示的草稿>：人确认的就是那份，入口原样复用为决定，不再重出；"
                                    "并预演 before_archive 缺项 facts.missing_gates；"
                                    "内容已变的开工前路径默认写入 commits（含本任务修复；人的原改动一并提交，授权里说明），"
                                    "内容未变的只作 preexisting_suggested_entry；"
                                    "加 --out 直接落盘，供 --from-draft 转录；facts.summary 给出人可读收工摘要（wf-finish 直接呈现，不手工转录）；人确认后把草稿写成决定文件即授权）",
                         "--include-preexisting": "与 --draft/--commit-delivery 同用：把开工前已存在的路径一并写入 commits（显式接手）",
                         "--include-check-logs": "可选：把最后一轮 Check 日志强制纳入记录组提交（默认只记摘要，尊重 .gitignore）",
                         "--commit-delivery": "直接收工：入口按交付集合算 finish/commit 条目，人给 --quote 与 --seen-paths（缺路径改走 --draft；与 --decision/--from-draft 互斥）",
                         "--seen-paths": "与 --commit-delivery 同用（必填）：人看到的交付路径（逗号分隔；与当前不符即拒；缺它改走 --draft）",
                         "--from-draft": "读取 --draft 保存的 JSON，按条目转录成决定"
                                         "（at 取当前、reason 取 --quote）",
                         "--quote": "与 --from-draft/--commit-delivery 同用：人对 finish/commit 的原话",
                         "--source": "与 --from-draft/--commit-delivery 同用：批准/授权人身份 human:<来源>（必填；直连通道不再默认）",
                         "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                  "写文件只核路径边界与 --force（不核绑定），未绑定用不带 --out 的 --draft 打印）",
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
                       "args": {"--task": "任务 id（必填；不再从绑定补默认）",
                                "--preview": "只读：按 --files 生成提案摘要供人批准，不落盘；"
                                              "facts.draft 是预填好 object_digest 的决定骨架（人只填语义字段）；"
                                              "加 --out <路径> 直接把骨架落盘",
                                "--out": "preview 专用：把决定骨架写到该路径（相对任务目录；以 `.wf/` 开头按项目根）",
                                "--force": "preview 专用：覆盖已存在的草稿目标（默认拒绝）",
                                "--files": "逗号/分号/换行分隔的路径（推荐：由入口读工作树生成提案）",
                                "--files-from": "路径清单文件（一行一个；路径含逗号/分号时用）",
                                "--decision": "人的批准决定文件（与 --files 一起用；优先用 "
                                              "`--preview --out <路径>` 落盘的骨架，object_digest 已预填；"
                                              "不带 --out 时回显 facts.draft 的预填值）",
                                "--proposal": "既有格式的提案 JSON（可选，兼容；必须自带 approval 且 "
                                              "object_digest=提案摘要——正常流程用 --files + --preview/--decision 由入口生成）"},
                       "inputs": {"--proposal": {"files": "[{path, before, content}]",
                                                 "approval": "{choice, subject} 人的批准引用"},
                                  "--decision": {"[]（数组，元素形状如下）": "`--preview --out` 落盘的骨架就是数组；"
                                                                              "直接照填即可（单个对象也请包在数组里）",
                                                 "source": "human:<来源>",
                                                 "at": "时间",
                                                 "subject": "人的批准线索（含任务/提案标识）",
                                                 "object_digest": "= --preview 的 proposal_digest",
                                                 "choice": "approve|批准",
                                                 "reason": "批准理由"}},
                       "example": "wf.py baseline-apply --task \"<id>\" --files \".wf/baseline.md,.wf/spec/index.md\" --preview --json"},
    "spec-update": {"purpose": "spec 增改删/合并/停用，并同步三段索引",
                    "args": {"--task": "任务 id（必填；不再从绑定补默认）",
                             "--changes": "变更数组（必填；--changes-draft 时除外）"
                                          "（字段形状见下方 inputs；"
                                          "与 `task-knowledge --changes` 形状不同，不可互填）",
                             "--changes-draft": "只读生成 changes 骨架（打印目标路径与 TODO；加 --out 直接落盘）",
                             "--out": "changes-draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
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
    "review-launch": {"purpose": "发起一轮审查（默认要两份；实施 CLI 显式声明，缺省复用上一轮）",
                      "args": {"--task": "任务 id（必填；不再从绑定补默认）",
                               "--implementation-cli": "本次实施所用 CLI（写入 launch 记录，并与审查署名一起进 advisory；缺省复用同一任务上一轮的值，facts.implementation_cli_source 标 declared/reused）。与槽位/报告署名相同不拒绝，只提示",
                               "--export-ok": "可选：人已同意本轮材料外发（需 --quote/--source）",
                               "--quote": "人的原话（--export-ok 时必填）",
                               "--source": "人的来源（--export-ok 时必填，如 human:terminal）",
                               "--launch-request": "可选：覆盖/补充入口自动生成的请求",
                               "--preview": "只读预览：回显生成/合并后的请求与外发授权状态，"
                                            "不落盘、不启动轮次（人签 export 前核对路径清单）"},
                      "inputs": {"--launch-request": {
                          "export_decision": "可选：留痕标签；权威是已入库的外发确认（task + materials）",
                          "submitted_scope": "可选：入口默认生成 {diff:{paths}, requirement, test_results:{check}}；旧请求可省略本参数让入口重建",
                          "reviewers": "可选：要几份审查（默认 1；独立性交人——份数只是留痕与提示，不构成人数门禁）"}},
                      "example": "wf.py review-launch --task \"<id>\" --implementation-cli \"codex\" --json"},
    "review-context": {"purpose": "reviewer 侧唯一入口：占位 + 物化材料 + 给出报告路径（--minimal 用最小报告）",
                       "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--round": "轮次（缺省取**最新轮**；旧轮已被新轮取代时不能取材料/建骨架——报告判不了）",
                                "--reset": "清掉本 agent 本轮的占位/报告",
                                "--minimal": "可选：用最小报告（findings 只写 id/severity/statement/evidence）",
                                "--as": "本次审查的 CLI（自动身份模式必填）"},
                       "inputs": {"report": {"header": "最小报告用 `--minimal` 生成的骨架：首行 `<!-- wf-review-agent:v1 status=in-progress|done -->`、"
                                             "次行 `<!-- wf-review-report:v1 -->`，随后一个 JSON 块（protocol=wf-review-min-v1）",
                                             "findings": "最小报告条目只需 id/severity/statement/evidence；旧协议报告的 axes/basis/location/assertion_ref 仍可读（blocking 的 assertion_ref 是旧要求）",
                                             "verdict": "pass|fail|unavailable",
                                             "materials.identity": "旧协议的轮次材料身份（最小报告不写；旧报告按它核材料）"}},
                       "example": "wf.py review-context --task \"<id>\" --round \"1\" --as \"pi\" --json"},
    "review-import": {"purpose": "导入本轮已完成的报告（按文件名发现，免路径）",
                      "args": {"--task": "任务 id（必填；不再从绑定补默认）",
                               "--round": "轮次（缺省取**最新轮**；导入较早/已判定的轮必须显式给——旧轮"
                                          "报告只作留档，判定只认最新轮。无报告时 facts.undecided_rounds 列出待处理轮次）",
                               "--slot": "可选（指定某个 agent）",
                               "--report": "可选（显式路径，兼容旧槽位制）",
                               "--as": "可选（显式声明报告署名）",
                               "--restore": "只在恢复**已存在的记录**时用（缺登记摘要的遗留记录重导；"
                                            "保留原登记的报告摘要与材料身份，不按当前材料冒充）"},
                      "example": "wf.py review-import --task \"<id>\" --json"},
    "project": {"purpose": "可重建投影（K8）：open-items / attribution / audit / skeleton；--check 断言等值",
                "args": {"--kind": "投影类型（必填）", "--task": "任务 id（必填；不再从绑定补默认）", "--check": "断言重建等值"},
                "example": "wf.py project --kind \"open-items\" --task \"2026-xxxx\" --check --json"},
    "verify": {"purpose": "未核实项处置（S8/S5b）：resolve 收窄口径或记录人工核验；同一批处置也可写进 task-replan/task-approve 决定的 resolutions，一次人签",
               "args": {"resolve": "子命令", "--task": "任务 id", "--id": "验收项 id",
                        "--kind": "narrow|inspection", "--evidence": "核验/收窄证据",
                        "--reason": "收窄的客观原因", "--impact": "影响与被放弃的保障",
                        "--compensation": "补偿措施", "--by": "human:<来源>（必填）",
                        "--quote": "人的原话（必填）", "--at": "时间（缺省取记录时间）"},
               "example": "wf.py verify resolve --task \"2026-xxxx\" --id \"a5\" --kind \"narrow\" --evidence \"...\" --by \"human:terminal\" --quote \"确认\" --json"},
    "authorize": {"purpose": "K6 不可逆动作的确认入口：record 落盘（脱敏入库）/ show 查看已确认（四类：delete/export/expand/repo_rules；提交授权唯一通道是 finish 决定的 commit_grants）",
                  "args": {"record|show": "子命令", "--task": "任务 id（必填；不再从绑定补默认）",
                           "--file": "决定文件（record 必填，每条含 choice∈四类 + quote + by: human:<来源>；at/source 也必填）",
                           "--draft": "record：只读生成四类确认骨架（TODO 占位；加 --out 直接落盘）",
                           "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                    "写文件只核路径边界与 --force（不核绑定））",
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
    "judgments": {"purpose": "判断清单：add 追加一条（append-only）/ show 渲染收工预览",
                  "args": {"add|show": "子命令", "--task": "任务 id（必填；不再从绑定补默认）", "--file": "判断 JSON（add 必填）",
                           "--attestation": "add：豁免（waived_by=human:…）时的人确认文件",
                                  "--draft": "add：只读生成判断条目骨架（TODO 占位；加 --out 直接落盘）",
                           "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                    "写文件只核路径边界与 --force（不核绑定））",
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
                   "waiver": {"attestation_digest": "机制 stamp 的确认摘要（豁免必填；入口写入，不要手算）"},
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
                                 "blocking 关闭：报告是假设、关闭要有修复侧自己的证据 → `wf-repair-loop` 0 节",
                                 "报告有效性：沿用必须点名 d: 位置 → `wf-review-action`",
                                 "影响面 / 规模 / 计划没覆盖的缺口 / 未核实项 → `wf-finish` 收工四项",
                                 "标准变更：改的是尺子还是判断 → `wf-spec-update`",
                                 "框架改动（vendor 去向确认，judgments add）→ `wf-continue`「vendor_dirty」段"],
                      "escalate": "判断不了就 write outcome=escalated + 一个具体问题；人回答后用新条目 supersedes 收口"}},
    "lint": {"purpose": "报告一次性全量预检（格式/轴/verdict 一致性/引用/回执），不是门禁",
             "args": {"report": "子命令（唯一支持值）", "--file": "报告路径", "--task": "任务 id（给定时可核批准集合与规则状态）"},
             "example": "wf.py lint report --file \"review/draft.md\" --task \"2026-xxxx\" --json"},
    "review-status": {"purpose": "查看本轮审查到位状态（只读：已到 n/目标份数、缺哪份、文件状态）",
                      "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--round": "轮次（缺省取最新已发起轮）"},
                      "example": "wf.py review-status --task \"2026-xxxx\" --json"},
    "review-decide": {"purpose": "判定本轮审查（审查者取报告文件名，实施 CLI 取 launch 时人声明的值）。"
                                 "一份报告即可判定：人数、是否换了另一个 agent/CLI、审查署名是否与实施 CLI 相同"
                                 "都只作 `facts.advisory`（靠人自觉），机制只核报告有效性（结构/锚点/摘要/关闭证据/主会话复核）；"
                                 "最小报告不绑材料身份，旧报告的 `materials.identity` 仍按当前材料核",

                      "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--round": "轮次：缺省取**最新轮**（它必须未判定）；已判定/被取代的旧轮不能判定，"
                                                              "查看用 review-status --round，补复核/登记须显式给 --round",
                               "--main-review": "主会话复核（产生 verdict 时必填；最小形态一句话：采信哪些报告/每条 blocking 处置/verdict/未覆盖轴；旧五轴文件仍可读）",
                               "--main-review-draft": "按本轮已导入报告生成本轮**最小复核**待填骨架（`wf-main-min-v1`：task/round/verdict/findings[blocking]，"
                                                      "填完即用；必填一个输出路径）",
                               "--main-review-draft-full": "同上但生成**全量形态**骨架（五轴 + 逐报告 reliance + 逐 finding），只在需要写全量复核时用",
                               "--plan": "逐条 finding 处置（元素形状见 inputs；--plan-draft 生成骨架）", "--unavailable": "不可用声明（与 --plan 互斥）",
                               "--register-only": "旧协议兼容：只登记复核关闭或主会话 finding，不产生结论；新流程用最小复核 + review-decide"
                                                  "（需 --plan 或 --main-review；关闭的硬条件照旧）",
                               "--gap-acceptance": "人接受覆盖缺口的确认文件"
                                                   "（by/at/quote/source + round + axes；`task` 可省略，入口按 `--task` 填）",
                               "--single-reviewer-acceptance-quote": "单 reviewer 一次性接受：人的原话（与 source 同给）",
                               "--single-reviewer-acceptance-source": "单 reviewer 一次性接受：人的来源",
                               "--single-reviewer-acceptance": "单 reviewer 残余风险接受的**留痕**"
                                                              "（by/at/quote/source + round + residual_risk）——"
                                                              "它不是判定前置；写入后只在 facts/status 回显，撤回后重交同一签名不会复活",
                               "--single-reviewer-acceptance-draft": "生成上述接受文件骨架并写到该路径"
                                                                    "（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
                               "--single-reviewer-acceptance-revoke": "撤回单 reviewer 残余风险接受（人签撤回决定文件：by/at/quote/source + revoke_round；"
                                                                      "该轮接受标记 revoked 不删除，status/回显按撤回态呈现；判定本来就不依赖它）",

                               "--plan-draft": "生成处置数组骨架并写到该路径（当前未关闭 blocking 逐条占位；"
                                               "相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
                               "--strict-form": "可选：恢复严格表单校验；默认只把非核心形制问题降为 warning",
                               "--form-tolerant": "兼容保留：默认已是容错；只把 sources/finding_refs/report_review 形状、"
                                                  "reliance/notes、缺报告评估降为 warnings；覆盖缺口、未关闭 blocking、"
                                                  "结构缺失仍硬拒",
                               "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                      "inputs": {"--main-review": {
                                     "protocol": "可选：写 `wf-main-min-v1` 即最小复核（只需 task/round/verdict/findings 四项；"
                                                 "findings 逐条 {finding_id, slot, check: verified|disputed|unable, basis}，只覆盖 blocking）",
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
                                             "reason": "处置理由（必填、非空；写清自己复现/核实的事实）",
                                             "evidence_refs": "verified 的 accepted 关闭必填：至少一条修复侧自己的执行/产物证据"
                                                              "（v:<本次 Check 通过的验证> / p:<交付或触碰面内路径> / d:<当前锚点差异位置>）；"
                                                              "a:/j:/f: 只能随附，f: 不得指向被关闭的 finding 自己",
                                             "recheck_by": "复核人（finding_id 可解析即必填，不限 decision；不得等于提出该 finding 的报告槽位）"}],
                                    "校验": "finding_id 必须属已导入报告；只有 accepted 且复核为 verified 的关闭"
                                          "须带可解析 evidence_refs，且至少一条是修复侧自己的执行/产物证据"
                                          "（v: 本次 Check 通过的验证 / p: 交付或触碰面内路径 / d: 当前锚点差异位置）；"
                                          "a:/j:/f: 只说明报告或计划里有这条东西，不能单独关闭；f: 指向被关闭的"
                                          "finding 自己按自证拒绝。报告陈述不是修复证据；没有改动的误报/重分类用"
                                          "finding_review.check=disputed（写清本地核实依据）。"
                                          "rejected/amended 不关闭、不需要证据；unable 的 accepted 不关闭 blocking"},
                      "example": "wf.py review-decide --task \"<id>\" --main-review \"main-review.json\" "
                                 "--gap-acceptance \"gap.json\" --json"},
    # ---- 2026-11-21（五轮审查 P0-1）：help 覆盖补全至全命令面（47/47；upgrade 已移到系统命令）----
    # 参数面以各 handler 实际消费为准；子命令以 dispatch 分支为准。
    "enable": {"purpose": "兼容 doctor：只检查 Trellis/平台事实，不写 activation/附件/路由；"
                          "不是推进的前置（写命令带 `--task <id>`/`--run <id>` 即可）",
               "args": {},
               # 显式信封的字段形状唯一登记处（设计稿 §1.1 入口用法单描述面）：
               # wf-start 等 skill 只写"要携带哪些事实"，不复制这些路径与形状。
               "inputs": {"envelope": {
                   "inputs.generation": "已退役（2026-12-05）：代次只作诊断投影，入口不读取该输入；不需要填写",
                   "session.activation": "启用事实（由同一身份的附件回填；不需要每次重放，只有适配层读不到附件时才缓存）",
                   "session.provider": "显式模式填 host（顶层字段，不在 identity 内）",
                   "session.identity": "显式模式填 {host_id, session_id}；session_id 是逐流标识，"
                                       "同一聊天内并行多个 agent 时每个流给不同值",
                   "session.instance_id": "已退役：实例身份不再参与判定，入口不接受该字段作为事实"}},
               "example": "wf.py enable --json"},
    "status": {"purpose": "只读总览：活动任务/阶段/门禁/步骤状态/下一步",
               "args": {"--short": "可选：只输出单行摘要",
                        "--task": "可选：只看指定任务（缺省列活动任务；S1 写命令不再从绑定补对象）",
                        "--deep": "可选：迁移收尾的深度确认（遍历平台目录与宿主配置）；日常 status 用轻量结果"},
               "example": "wf.py status --json"},
    "gate": {"purpose": "按 due 时点只读核对 required 步骤（不写任何记录）",
             "args": {"--due": "必填：before_execute | before_check | before_archive | after_archive",
                      "--task": "可选：显式任务（S1 起不再依赖绑定）",
                      "--run": "可选：显式实例"},
             "example": "wf.py gate --due \"before_archive\" --json"},
    "spec": {"purpose": "读取 spec 规则正文（不依赖 MCP 的本地主路径）",
             "args": {"--file": "单文件：spec 相对路径（如 .wf/spec/guides/x.md）",
                      "--files": "多文件：逗号/分号/换行分隔的项目相对路径（**不接受空格分词**，路径含这些字符时用清单文件）；按 spec_output_codepoints "
                                 "对一次加载的总量走降级阶梯（先减本批，余下给索引/短提醒）",
                      "--files-from": "多文件清单：一行一个项目相对路径（路径含空格/逗号时用这个）",
                      "--matched": "按当前任务批准触碰面匹配全部规则并一次读全（逐文件留痕）",
                      "--task": "任务 id：读取留痕按任务归属。`--matched` 必填；`--file/--files/--files-from` 不带它时只返回正文、`facts.receipt=not_recorded`（不计入本任务读取）"},
             "inputs": {"--files": {"paths": "项目相对路径列表（逗号/分号/换行分隔；不接受空格分词）",
                                    "budget": "取项目配置 spec_output_codepoints（正整数）",
                                    "truncated": "未完整装载的路径；依赖前须逐个 --file 读全",
                                    "single_over": "单个文件超预算时整文件完整输出并标注"}},
             "example": "wf.py spec --files \".wf/spec/index.md,.wf/spec/guides/x.md\""},
    "bind": {"purpose": "把本会话绑定到既有对象（不新建）",
             "args": {"--task": "二选一：任务 id", "--run": "二选一：实例 id" },
             "example": "wf.py bind --task \"2026-xxxx\" --json"},
    "dep": {"purpose": "任务依赖边维护（建边/删边校验）",
            "args": {"add|rm": "子命令（位置参数）", "--task": "任务 id（必填；不再从绑定补默认）",
                     "--prereq": "必填：前置任务 id",
                     "--op": "等价于位置子命令（add|rm，兼容写法）"},
            "example": "wf.py dep add --task \"2026-xxxx\" --prereq \"2026-yyyy\" --json"},
    "inspect": {"purpose": "只读诊断：工作区候选分类、冲突与治理面核对明细（`--short` 省略回执逐项哈希）",
                "args": {"--short": "省略 writer.receipts 的逐项哈希，只给 receipts_count"},
                "example": "wf.py inspect --json"},
    "ready": {"purpose": "只读：每个活动/暂停任务的 eligible/ready/blockers 与建议（不写记录）",
              "example": "wf.py ready --json"},
    "help": {"purpose": "命令自述：purpose/args/inputs/example 与决定文件示例",
             "args": {"<command>": "可选：命令名；缺省列出全部命令"},
             "example": "wf.py help archive --json"},
    "version": {"purpose": "只读：框架版本与运行环境",
                "example": "wf.py version --json"},
    "confirm-executor": {"purpose": "兼容入口：执行器只做配置键 + 版本检查，不再写确认记录",
                         "args": {"--scope": "兼容保留：system | global | project（当前不消费）"},
                         "example": "wf.py confirm-executor --scope \"project\""},
    "definition": {"purpose": "工作流实例定义：prepare 建准备代次（需人授予准备范围）/ validate 静态校验",
                   "args": {"prepare|validate": "子命令", "--id": "必填：工作流定义 id",
                            "--authorization": "prepare：人给出的准备范围授权（choice=准备定义 + scope_paths）",
                            "--authorization-draft": "prepare：只读生成授权文件骨架（含范围摘要）。加 `--out <项目内路径>` 直接落盘（默认不覆盖，覆盖用 `--force`）；不给只打印 facts.draft，抄成文件后用 --authorization 重跑",
                            "--end": "prepare：处置未提交定义并收口准备记录（幂等）",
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
                                   "记录后按同对象 WIP 例外保留，供人离场/换执行边界）；"
                                   "finish：记录组提交授权（人给的 commit 决定，覆盖记录 + 定义快照 + "
                                   "已落盘声明产物；先用 `run finish --draft` 取全路径；不给只落终态并停在 "
                                   "persist_pending）；terminate：记录组提交授权"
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
    "task-pause": {"purpose": "受控暂停任务（挂起点等实际答复）",
                   "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--reason": "可选：暂停原因"},
                   "example": "wf.py task-pause --task \"2026-xxxx\" --reason \"等人答复\" --json"},
    "task-resume": {"purpose": "解除任务暂停（恢复推进）",
                    "args": {"--task": "任务 id（必填；不再从绑定补默认）"},
                    "example": "wf.py task-resume --task \"2026-xxxx\" --json"},
    "task-replan": {"purpose": "实质规划变更：回 Plan（只做状态迁移，不改写 PRD）",
                    "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--decision": "必填：choice=replan 的决定文件"
                                                            "（机械修订走 task-approve，不经本命令）",
                             "--draft": "只读生成 replan 决定草稿；加 --out 直接落盘",
                             "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
                             "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "inputs": {"--decision": {
                        "resolutions": "可选：与 replan 同批提交的未核实项处置数组；每条 {id, kind: narrow|inspection, evidence, by: human:<来源>, quote, reason?, impact?, compensation?}。"
                                       "入口复用 verify resolve 的同一判据；narrow 四项缺一即拒，failed 项不能收窄。给了就不再需要单独跑 verify resolve"}},
                    "example": "wf.py task-replan --task \"2026-xxxx\" --decision \"replan.json\" --json"},
    "task-rework": {"purpose": "返工：新建返工任务并挂起原任务（继承前置与上下文）",
                    "args": {"--task": "原任务 id（必填；不再从绑定补默认）", "--decision": "必填：返工决定文件",
                             "--draft": "只读生成返工决定草稿；加 --out 直接落盘",
                             "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（不核绑定））",
                             "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "inputs": {"--decision": {
                        "source": "human:<来源>", "at": "时间", "subject": "人读的线索（含原任务 id）",
                        "object_digest": "", "choice": "返工|rework",
                        "reason": "为什么返工、返工范围（必填）"}},
                    "example": "wf.py task-rework --task \"2026-xxxx\" --decision \"rework.json\" --json"},
    "task-replace": {"purpose": "替换：废弃原任务并由新任务承接（支持 --preview）",
                     "args": {"--task": "原任务 id（必填；不再从绑定补默认）", "--decision": "必填：替换决定文件",
                              "--preview": "可选：只读预览，不写记录"},
                     "inputs": {"--decision": {
                         "source": "human:<来源>", "at": "时间", "subject": "人读的线索（含原任务与继任者）",
                         "object_digest": "已批准任务：当前批准的对象摘要；未批准任务：当前 PRD 摘要", "choice": "替换",
                         "touch_paths": "必填：继任者 S 的拟触碰面（字符串数组），须覆盖 --preview 给出的 inherited_paths；应用时逐项核对",
                         "reason": "为什么替换、继承范围与后继承接方式"}},
                     "example": "wf.py task-replace --task \"2026-xxxx\" --decision \"r.json\" --preview --json"},
    "task-reassess": {"purpose": "挂起任务复评（单任务复评：核该任务的挂起条件并清挂起（未挂起时幂等返回））",
                      "args": {"--task": "任务 id（必填；不再从绑定补默认）"},
                      "example": "wf.py task-reassess --task \"2026-xxxx\" --json"},
    "task-attribute": {"purpose": "历史提交归属裁决（已提交改动归属本任务/他人）",
                       "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--commit": "必填：提交 sha",
                                 "--decision": "可选：归属决定（source=human:* 或 ai:*；缺省按提交事实记 ai:task-attribute）"},
                       "example": "wf.py task-attribute --task \"2026-xxxx\" --commit \"<sha>\" --decision \"attribute.json\" --json"},
    "task-curate": {"purpose": "策展：选用 spec 规则并记录目的（停用/释放走 spec-update 的 disable）",
                    "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--spec": "单条规则相对路径（与 --specs/--none 二选一）",
                             "--specs": "多条规则相对路径，逗号分隔（批量策展；与 --spec/--none 二选一）",
                             "--purpose": "必填：选用目的/无相关规则的依据",
                             "--none": "声明本任务无相关规则（不再真空通过 spec-loaded）"},
                    "example": "wf.py task-curate --task \"2026-xxxx\" --spec \".wf/spec/guides/x.md\" "
                               "--purpose \"本轮适用\" --json"},
    "task-abandon": {"purpose": "异常归档（放弃）：逐项去向 + 停止决定",
                     "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--decision": "必填：停止决定",
                              "--disposition": "有未提交改动或需逐项处置时必填：逐项去向计划"
                                               "（形状见下方 inputs）",
                              "--draft": "只读生成停止决定骨架（并回显 disposition_draft）；加 --out 直接落盘",
                              "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析）",
                              "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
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
                        "args": {"--task": "任务 id（必填；不再从绑定补默认）",
                                 "--evidence": "必填：复盘证据文件（conclusion 记入复盘；refs 必须覆盖门禁回显的全部 uncovered_triggers——"
                                                "每条 {kind, ref}，ref 原样使用触发事实的 ref 值（如 debug-ruling-v2-1），"
                                                "缺 refs 或未覆盖时归档前门禁持续报 WF_SEMANTIC_DECISION uncovered_triggers）"},
                        "inputs": {"--evidence": {"conclusion": "复盘结论（必填，字符串）",
                                                  "refs": "触发事实覆盖清单（门禁要求必填）：[{kind: 'debug_repeat', ref: 'debug-ruling-v2-1'}]——"
                                                          "取 status --short / gate 回显的 uncovered_triggers 逐条转写"}},
                        "example": "wf.py task-retrospect --task \"2026-xxxx\" --evidence \"r.json\" --json"},
    "review-accept-unknown": {"purpose": "不可核实证据（unverifiable）的人裁放行/撤销（批次全有或全无；码级留痕）",
                              "args": {"--task": "任务 id（必填；不再从绑定补默认）", "--file": "accept：放行决定文件（必填）",
                                       "--batch": "可选：批量接受", "--revoke": "可选：撤销已接受",
                                       "--round": "可选：目标轮次", "--slot": "可选：目标槽位",
                                       "--digest": "revoke：声明的原文摘要",
                                       "--draft": "只读生成放行决定骨架（按当前 unverifiable 预填 round/slot/report_digest）",
                                       "--out": "草稿落点（.wf/.runtime/ 或任务目录）", "--force": "覆盖已有草稿"},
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
    entry = {"id": acceptance_id, "kind": args.value("--kind"), "evidence": args.value("--evidence"),
             "reason": args.value("--reason"), "impact": args.value("--impact"),
             "compensation": args.value("--compensation"), "by": args.value("--by"),
             "quote": args.value("--quote"), "source": "user-declared", "at": args.value("--at")}
    with _lock(ctx.root, hint="verify resolve"):
        _record, holder = tasks_mod.require_held_for(ctx, task_id)
        directory = tasks_mod.task_dir(ctx.root, task_id)
        fresh = records.load_json(os.path.join(directory, "task.json"))
        applied, problems = projection_mod.apply_resolutions(fresh, [entry])
        if problems:
            # 分档（2026-12-08 盲审 P6）：id 对不上是**输入不成立**（人签也补不出记录），
            # 只有"依据不全 / 收窄不合法"才需要人给语义结论。此前一律 WF_SEMANTIC_DECISION，
            # 于是 AI 按"待人裁"处理一个永远补不上的 id。
            _unknown = [item for item in problems
                        if "不在当前批准 plan.acceptance" in str(item.get("reason") or "")]
            if _unknown:
                raise CliError("WF_RECORD_INVALID", {
                    "problems": problems,
                    "known_acceptance_ids": sorted(
                        {str(item.get("id")) for item in ((fresh.get("plan") or {}).get("acceptance") or [])
                         if isinstance(item, dict) and item.get("id")}
                        | {str(item.get("acceptance_id") or item.get("id"))
                           for item in ((fresh.get("check") or {}).get("acceptance_results") or [])
                           if isinstance(item, dict) and (item.get("acceptance_id") or item.get("id"))}),
                    "exits": ["按 `status --task <id>` 的验收项 id 重跑（目录名带 slug，不是 id）"],
                })
            raise CliError("WF_SEMANTIC_DECISION",
                           {"problems": problems,
                            "exits": ["补齐四项依据后重跑（required 不接受『接受风险』结案）",
                                      "failed 是已核实缺陷：修复后重检，不能收窄",
                                      "pending 项记录依据后按 task-replan 收窄规划并重批重检",
                                      "按设计稿 §5.6 异常归档"]})
        record = applied[0]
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
                                   # 任务记录里的最小授权条目（文件是原件，这里是一行摘要）。
                                   "entries": task.get("authorizations") or [],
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
            # 任务记录里的最小授权条目（S3/PRD R3）：action/paths/content_digest/quote/at/by。
            # 授权原件仍按既有脱敏口径存 committed 文件（可审计凭证不弱化）；此处只是把
            # “哪一类、覆盖哪些路径、签的是哪份内容、谁在何时确认”投影进任务记录，
            # 读取端（status/authorize show）不必再翻文件。敏感原文一律取脱敏后副本。
            stored = authorize_mod.require(directory, action) or {}
            entries_log = fresh.setdefault("authorizations", [])
            if not isinstance(entries_log, list):
                entries_log = []
                fresh["authorizations"] = entries_log
            entries_log.append(authorize_mod.minimal_entry(action, stored, info["digest"]))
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
        return codes.result(
            "WF_OK", object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
            next_="按预览逐条核对；被驳回未处置项只能 resolved 或由你 waived",
            facts={"preview": judgments_mod.render_preview(task, facts, root=ctx.root),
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
    # 2026-12-05（写权降级批 1）：人裁放行写任务记录，与 launch/import/decide 同核会话绑定。
    tasks_mod.write_scope(ctx, task_id)
    if args.flag("--draft"):
        draft = review_mod.accept_unknown_draft(ctx, task)
        out = args.value("--out")
        written = (tasks_mod.write_draft_checked(ctx, task_id, out, draft,
                                                 force=args.flag("--force"))
                   if out else None)
        return ok(
            facts={"draft": draft, **({"path": written, "written": written} if written else {}),
                   "note": "草稿只读；人补齐 quote/by/at/source 后以 --file 提交"},
            position=codes.position(scope="task", task_id=task_id),
            next_=(f"草稿已写到 {written}；补齐 TODO 后以 `review-accept-unknown --task {task_id} --file {written}` 提交"
                   if written else
                   "按人答复补齐 quote/by/at/source 后写成决定文件，再以 --file 提交；要直接落盘用 --out <路径>"))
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
    # `status_of_round` 只投影本轮槽位；收工/状态要回答"判定后又有报告导入/被替换"时必须看
    # 逐轮事实（`launch_facts`）。只读投影：取不到事实（记录不完整等）就留空，状态页照常出，
    # 不因为这条补充投影把只读查询变成报错（2026-12-08 评审点 2）。
    try:
        facts["launches"] = review_mod.launch_facts(ctx, task)
    except Exception:   # noqa: BLE001 — 只读投影失败：留空，逐轮事实见全量 facts/日志
        facts["launches"] = []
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
    # 状态页按**所查轮次自己的结论**给下一步：只读 result 会让 `--round <旧轮>` 落到
    # "材料已齐、去判定"，而旧轮重判会被"结论只属于最新一轮"拒绝（2026-12-08 评审点 2）。
    _round_decision = review_mod.latest_decision(task, facts["round"]) or None
    _launch_rounds = [int(item.get("round") or 0) for item in (facts.get("launches") or [])]
    _latest_round = max(_launch_rounds) if _launch_rounds else None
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
    elif _round_decision is not None:
        # 已判定轮优先：资格/材料分支对已判轮只会给出不可修复或重复轮次的出口。
        _verdict_now = _round_decision.get("verdict")
        _launch_now = next((item for item in (facts.get("launches") or [])
                            if int(item.get("round") or 0) == int(facts["round"])),
                           None) or {}
        _drift = list(_launch_now.get("evidence_drift") or [])
        _replaced = list(_launch_now.get("evidence_replaced") or [])
        _base = ""
        if _drift or _replaced:
            _parts = []
            if _drift:
                _parts.append("判定后新导入的报告（%s）" % ", ".join(_drift))
            if _replaced:
                _parts.append("判定后被替换的报告（%s）" % ", ".join(_replaced))
            _base = "；" + "、".join(_parts) + "不并入该轮结论"
        if _latest_round is not None and int(facts["round"]) != int(_latest_round):
            # 旧轮：结论只读，下一步只能是"看最新轮 / 开新一轮"，不能劝人重判旧轮。
            next_ = (f"第 {facts['round']} 轮已判定（{_verdict_now}），结论只读；"
                     f"当前结论属于最新一轮（第 {int(_latest_round)} 轮）——旧轮重判不会改写它。"
                     + _base.lstrip("；")
                     + ("；要改结论请在新一轮判定（review-launch）"))
        elif _verdict_now == "fail" and (_drift or _replaced):
            # 判定后证据集合已固定：同轮重判必被拒（2026-12-08 评审点 2），直接指向新轮；
            # 只是关闭/重分类 finding 仍可用 --register-only（它不产结论）。
            next_ = ("本轮已 fail，且判定后又出现了报告：" + _base.lstrip("；")
                     + "——该轮证据集合已固定，不能同轮重判；要纳入请开新一轮（review-launch）。"
                     "只是关闭/重分类 finding 可用 `review-decide --register-only --plan`（不产结论）")
        elif _verdict_now == "fail":
            next_ = ("本轮已 fail：先核实是否误报/漏处置；误报可在本轮用 --plan + --main-review "
                     "同轮重判，已实质修复则重跑 Check 后发新轮")
            if materials_state == "drift" or _materials_identity is None:
                next_ += ("；同轮重判前必须先把原字节放回材料目录（drift）或恢复材料（缺失），"
                          "否则只能开新一轮")
        else:
            next_ = "本轮已产生判定；如需改结论请开新一轮（review-launch），不覆盖已判轮次" + _base
    elif _latest_round is not None and int(facts["round"]) != int(_latest_round):
        # 旧轮未判定：结论只属于最新一轮，判旧轮会被拒（2026-12-08 评审点 2）。
        next_ = (f"第 {facts['round']} 轮尚未判定，但结论只属于最新一轮（第 {int(_latest_round)} 轮）："
                 "请用最新轮的记录 review-decide；要保留这一轮，先 review-launch 开新一轮")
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
            next_ = (f"本轮报告按记录还原（{', '.join(restored_only)}），还有槽位未到"
                     f"（{', '.join(waiting)}）：可直接 review-decide（按已导入报告判定），"
                     "也可等齐再判；判定后再补须开新一轮。还原项不必重导")
        elif restored_only:
            # 还原记录的身份来自记录本身：可直接判定，不必等也不必开新轮；但主会话复核仍是前置。
            if facts.get("main_review_ready"):
                next_ = (f"本轮报告按记录还原（{', '.join(restored_only)}），可直接 review-decide；"
                         "要恢复可核身份再放回原字节并重跑 review-context")
            else:
                next_ = (f"本轮报告按记录还原（{', '.join(restored_only)}），材料齐；"
                         "先生成并填写主会话复核（review-decide --main-review-draft <file>），再 review-decide")
        elif facts.get("arrived"):
            # 2026-12-08：判定按已导入报告进行，未到的槽位只作提示（不再要求等齐）。
            next_ = (f"还有槽位未到（已到 {facts['arrived']}/{facts['required']}）："
                     "可按已导入报告直接 review-decide，也可以等齐后再判；"
                     "判定后再补的报告要纳入结论须开新一轮（已判轮次的复核不可替换）")
        else:
            next_ = "本轮还没有已导入的报告：等 reviewer 产出后 review-import，或按 wf-review 重新发起"
    elif not facts.get("main_review_ready"):
        next_ = ("材料已齐：先生成并填写主会话复核"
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
    # 默认文本模式给可读帮助；`--json` 仍返回结构化 facts。
    _text = [f"{name}: {entry.get('purpose') or ''}".rstrip()]
    _args = entry.get("args") or {}
    if _args:
        _text.append("参数:")
        _text.extend(f"  {flag}: {desc}" for flag, desc in _args.items())
    _inputs = entry.get("inputs") or {}
    if _inputs:
        _text.append("输入:")
        for key, desc in _inputs.items():
            if isinstance(desc, dict):
                _text.append(f"  {key}:")
                _text.extend(f"    {sub}: {subdesc}" for sub, subdesc in desc.items())
            else:
                _text.append(f"  {key}: {desc}")
    _text.append("全局旗标: --json（所有子命令）；--envelope <文件>、--envelope-last、--session 只被"
                 "旧协议命令 `review-context` 消费（其余命令按显式对象键工作，给了也不参与判定；"
                 "信封形状见 `enable` 的 inputs）")
    if entry.get("example"):
        _text.append(f"示例: {entry['example']}")
    facts["text"] = "\n".join(_text)
    facts["envelope"] = ("自动模式（默认）不手写信封：示例里的 `wf.py` 指项目脚本"
                         "（定义见 `session-flow` 运行约定），身份由执行边界派生、"
                         "代次已退役、不需要携带。仅显式信封模式（拿不到执行边界，或同一聊天内"
                         "并行多个 agent/命令流）才从 stdin 或 --envelope <file> 提供请求信封；"
                         "形状：{\"session\": {\"provider\": \"host\", "
                         "\"identity\": {\"host_id\": \"<宿主>\", \"session_id\": \"<逐流标识>\"}}}"
                         "（provider 在 session 顶层，不在 identity 内）")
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
# 豁免语义：help/version/confirm-executor 为引导层入口（配置不可用时也须可达，便于诊断）；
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
    """**已退役**（2026-12-08）：不再有命令需要"先启用"。

    历史：2026-12-01 曾把按命令枚举的白名单反转为"默认拦截、豁免显式登记"，理由是新增写命令
    会漏；但自动身份模式删除后 activation 不再可能被机器证明，这道门只会把命令挡在
    `WF_NOT_ENABLED` 上（2026-12-08 盲审 P2：同一份"显式对象"语义被拆成两张枚举）。
    现在命令前置只有一条：需要对象就用 `--task/--run` 显式给。
    """
    return False



# ---- 命令用法注册表（2026-11-21 五轮审查 P0-2/P0-3）----
# 唯一口径：flags 来自各 handler 实际消费（args.value/flag 静态提取），subs 来自 dispatch 分支。
# dispatch() 据此拒绝未知参数与多余/未知位置参数（WF_USAGE_INVALID）——入口对"输入不成立"不再沉默。
GLOBAL_FLAGS = ("--json", "--envelope", "--envelope-last", "--session")

COMMAND_FLAGS = {
    "archive": {"--task", "--decision", "--draft", "--commit-delivery", "--from-draft", "--quote", "--source", "--seen-paths", "--include-check-logs",
                "--out", "--force", "--include-preexisting"},
    "authorize": {"--task", "--file", "--draft", "--out", "--force"},
    "baseline-apply": {"--task", "--files", "--files-from", "--decision", "--proposal", "--preview",
                       "--out", "--force"},
    "bind": {"--task", "--run"},
    "confirm-executor": {"--scope"},
    "definition": {"--id", "--authorization", "--authorization-draft", "--end", "--disposition",
                   "--out", "--force"},
    "dep": {"--task", "--op", "--prereq"},
    "enable": set(),
    "gate": {"--due", "--task", "--run"},
    "inspect": {"--short"},
    "judgments": {"--task", "--file", "--attestation", "--draft", "--out", "--force"},
    "lint": {"--file", "--task"},
    "project": {"--kind", "--task", "--check"},
    "ready": set(),
    "review-accept-unknown": {"--task", "--file", "--batch", "--revoke", "--round", "--slot", "--digest", "--draft", "--out", "--force"},
    "review-context": {"--task", "--round", "--reset", "--as", "--minimal"},
    "review-decide": {"--task", "--round", "--plan", "--unavailable", "--gap-acceptance",
                      "--single-reviewer-acceptance-quote", "--single-reviewer-acceptance-source",
                      "--main-review", "--main-review-draft", "--main-review-draft-full", "--register-only",
                      "--single-reviewer-acceptance", "--single-reviewer-acceptance-draft",
                      "--single-reviewer-acceptance-revoke",
                      "--plan-draft", "--form-tolerant", "--strict-form", "--force"},
    "review-import": {"--task", "--round", "--slot", "--report", "--as", "--restore"},
    "review-launch": {"--task", "--launch-request", "--implementation-cli", "--preview",
                      "--export-ok", "--quote", "--source"},
    "review-status": {"--task", "--round"},
    "run": {"--run", "--creation", "--creation-draft", "--authorization", "--authorization-draft",
            "--id", "--decision", "--reason", "--plan", "--preview", "--draft", "--out", "--force"},
    "spec": {"--file", "--files", "--files-from", "--matched", "--task"},
    "spec-update": {"--task", "--changes", "--changes-draft", "--out", "--force"},
    "status": {"--short", "--task", "--deep"},
    "stop": {"--decision", "--preview", "--draft", "--out", "--force", "--task"},
    "task-abandon": {"--task", "--decision", "--disposition", "--draft", "--out", "--force"},
    "task-approve": {"--task", "--decision", "--draft", "--approve", "--complexity", "--from-draft", "--quote", "--source", "--seen-digest",
                     "--plan-answers", "--normalize-equivalent", "--out", "--force"},
    "task-attribute": {"--task", "--commit", "--decision"},
    "task-check": {"--task", "--decision", "--accept", "--conclusion", "--reason", "--source", "--seen-digest", "--seen-plan-version", "--review-notes", "--self-review", "--review-notes-draft",
                   "--decision-draft", "--workspace-exclusion", "--run-verification",
                   "--prepare", "--finalize", "--reuse", "--out", "--force"},
    "task-curate": {"--task", "--spec", "--specs", "--purpose", "--none"},
    "task-knowledge": {"--task", "--decision", "--no-update", "--changes", "--changes-draft",
                       "--out", "--force"},
    "task-new": {"--kind", "--template", "--title", "--request-id"},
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
}

# 布尔旗标注册表（十一轮 a P1-1 重构）：**按命令**登记（--check 在 project 是布尔、
# 在 task-curate 取值——全局名单无法表达）；未列出的该命令 flag 一律要求紧跟值。
# 来源：各 handler 的 args.flag(...) 静态提取；升级由系统级 wf 命令承接，本层不注册 upgrade。
GLOBAL_BOOL_FLAGS = frozenset({"--json", "--envelope-last"})
COMMAND_BOOL_FLAGS = {
    "project": {"--check"},
    "authorize": {"--draft", "--force"},
    "enable": set(),
    "judgments": {"--draft", "--force"},
    "review-accept-unknown": {"--revoke", "--draft", "--force"},
    "review-context": {"--reset", "--minimal"},
    "review-decide": {"--register-only", "--form-tolerant", "--strict-form", "--force"},
    "review-launch": {"--preview", "--export-ok"},
    "review-import": {"--restore"},
    "bind": {},
    "definition": {"--authorization-draft", "--end", "--force"},
    "run": {"--preview", "--draft", "--creation-draft", "--authorization-draft", "--force"},
    "status": {"--short", "--deep"},
    "stop": {"--preview", "--draft", "--force"},
    "archive": {"--draft", "--force", "--include-preexisting", "--include-check-logs", "--commit-delivery"},
    "task-approve": {"--draft", "--approve", "--normalize-equivalent", "--force"},
    "task-replan": {"--draft", "--force"},
    "task-rework": {"--draft", "--force"},
    "task-knowledge": {"--no-update", "--changes-draft", "--force"},
    "spec-update": {"--changes-draft", "--force"},
    "task-check": {"--review-notes-draft", "--decision-draft", "--prepare", "--finalize", "--force"},
    "task-curate": {"--none"},
    "task-abandon": {"--draft", "--force"},

    "spec": {"--matched"},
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
    "review-accept-unknown": {"--draft": ("--file", "--revoke")},
    "review-decide": {"--main-review-draft": ("--main-review", "--plan", "--unavailable"),
                      "--main-review-draft-full": ("--main-review", "--plan", "--unavailable"),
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
    "judgments": {"add", "show"},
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
                "exits": ["路径与取值一律用 flag 传；子命令见 wf help <命令>",
                          "多值旗标用逗号/分号/换行分隔（如 `--files a,b`），不要用空格分隔"]})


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
    """兼容断言：显式对象后不再注入默认对象（测试锁此行为；不是门禁）。

    默认指针是跨聊天串对象的来源；现在对象由命令行给出，绑定只作非权威提示。
    保留函数名供调用点/测试识别，不再注入默认值。
    """
    return False


# reviewer 侧仍需 `--as` 署名与占位隔离；其余入口一律由显式对象或 project 键决定。
EXPLICIT_CONTEXT_COMMANDS = frozenset({"review-context"})


EXPLICIT_TASK_COMMANDS = frozenset({
    "task-approve", "task-start", "task-check", "archive", "task-rework", "task-replan",
    "task-resume", "task-pause", "task-abandon", "task-knowledge", "task-curate",
    "task-reassess", "spec-update", "baseline-apply",
    "review-launch", "review-import", "review-decide", "review-context",
})


def _argv_has_flag(argv, name):
    return any(token == name or token.startswith(name + "=") for token in argv)


def require_explicit_task(command, argv):
    """S1：这些写命令不再从绑定补默认；缺 --task 直接给用法错误。"""
    sub = (argv[1:2] or [None])[0]
    needs = (command in EXPLICIT_TASK_COMMANDS
             or (command, sub) in {("authorize", "record"), ("judgments", "add"),
                                   ("verify", "resolve")})
    if needs and not _argv_has_flag(argv, "--task"):
        raise CliError(
            "WF_USAGE_INVALID",
            {"reason": f"{command} requires an explicit --task <id>",
             "exits": ["用 `wf status` 列活动任务，取 id 后带 `--task <id>` 重跑",
                       "新对象用 `wf task-new ...` 创建，回显会给出 id"]},
            next_="对象由命令行给出：带 `--task <id>` 重跑")




def resolve_identity_quietly(ctx):
    """只读地触发一次身份解析（供不带 `--task` 的写入口自查歧义）。"""
    try:
        ctx.key()
    except Exception:      # noqa: BLE001 — 原有入口会给更具体的身份错误
        return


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
    require_explicit_task(command, argv)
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


def _argv_value(argv, name):
    for index, token in enumerate(argv):
        if token == name and index + 1 < len(argv):
            return argv[index + 1]
        if token.startswith(name + "="):
            return token.split("=", 1)[1]
    return None


def _error_target(ctx, argv):
    """错误输出也要点名对象（设计稿 §1.5/§4.1）：显式 `--task`/`--run` 优先，其次本会话默认指针。

    2026-12-06 盲审 P1：阻断时 `object`/`position.task_id` 恒为 null，多对象/同聊天多流下
    AI 不知道被阻断的是哪个任务。这里只补**入口本来就知道**的身份事实，不重判任何门禁。
    """
    kind = value = None
    for name, candidate in (("--task", "task"), ("--run", "run")):
        raw = _argv_value(argv, name)
        if raw:
            kind, value = candidate, raw
            break
    if value is None:
        try:
            from . import session as session_mod

            session = ctx.explicit_session()
            if session is None:
                session = ctx.auto_session()
            key = session_mod.session_key(session) if session else None
            binding = session_mod.load_binding(ctx.root, key) if key else None
        except Exception:  # 身份未解析/记录损坏时不让错误输出再抛
            binding = None
        obj = (binding or {}).get("object") or {}
        kind, value = obj.get("kind"), obj.get("id")
    if kind not in ("task", "run") or not value:
        return None
    target = {"object": {"kind": kind, "id": str(value)}}
    task_id = None
    phase = None
    if kind == "task":
        task_id = str(value)
        try:
            from . import tasks as tasks_mod

            task = tasks_mod.load_task(ctx.root, str(value)) or {}
            phase = task.get("phase")
            if task.get("title"):
                target["object"]["name"] = task.get("title")
        except Exception:
            pass
    else:
        try:
            from . import runs as runs_mod

            run = runs_mod.load_run(ctx.root, str(value)) or {}
            task_id = (run.get("cursor") or {}).get("task_id")
        except Exception:
            pass
    target["position"] = codes.position(scope=kind, task_id=task_id, phase=phase)
    return target


def _attach_error_target(ctx, argv, payload):
    if not isinstance(payload, dict):
        return payload
    target = _error_target(ctx, argv)
    if target is None:
        return payload
    if not payload.get("object"):
        payload["object"] = target["object"]
    position = payload.get("position") or codes.position()
    for key in ("scope", "task_id", "phase"):
        if not position.get(key):
            position[key] = target["position"].get(key)
    payload["position"] = position
    return payload


# 维护期互斥（设计稿 §4.4）：升级/修复/卸载正在替换 `.wf/lib`、`.wf/workflows` 与各平台 skill 时，
# 另一个会话不能继续导入运行时推进任务（会读到新旧混合的实现）。
# 只挡**写命令**：读命令（status/ready/help/version 等）照常，便于人观察。
MAINTENANCE_REL = ".wf/.runtime/maintenance.json"
_READ_ONLY_COMMANDS = {"status", "ready", "help", "version", "inspect", "gate", "review-status",
                       "spec"}


def _first_command(argv):
    """从 argv 里取命令名：跳过全局旗标及其取值；`--help`/`--version` 归一。"""
    if any(token in ("--help", "-h") for token in argv):
        return "help"
    if any(token in ("--version", "-V") for token in argv):
        return "version"
    value_flags = {"--envelope", "--session"}
    index = 0
    while index < len(argv):
        token = argv[index]
        if token in ("--json", "--envelope-last"):
            index += 1
            continue
        if token in value_flags:
            index += 2
            continue
        if token.startswith("--envelope=") or token.startswith("--session="):
            index += 1
            continue
        if token.startswith("-"):
            index += 1
            continue
        return token
    return None


# 入口声明为只读的草稿/预览分支与子命令。与 `COMMAND_BOOL_FLAGS` 同区维护：
# flags=触发只读分支的旗标；veto=同一调用里一旦出现就说明是正式动作的旗标。
READ_ONLY_SUBCOMMANDS = {
    "definition": {"validate"},
    "run": {"locate"},
    "judgments": {"show"},
    "authorize": {"show"},
}
READ_ONLY_BRANCH_FLAGS = {
    "archive": {"--draft"},
    "task-approve": {"--draft"},
    "task-replan": {"--draft"},
    "task-rework": {"--draft"},
    "task-abandon": {"--draft"},
    "authorize": {"--draft"},
    "judgments": {"--draft"},
    "review-accept-unknown": {"--draft"},
    "review-decide": {"--main-review-draft", "--main-review-draft-full",
                      "--plan-draft", "--single-reviewer-acceptance-draft"},
    "review-launch": {"--preview"},
    "baseline-apply": {"--preview"},
    "task-replace": {"--preview"},
    "task-knowledge": {"--changes-draft"},
    "spec-update": {"--changes-draft"},
    "task-check": {"--review-notes-draft", "--decision-draft"},
    "run": {"--draft", "--preview", "--creation-draft", "--authorization-draft"},
    "stop": {"--draft", "--preview"},
    "definition": {"--authorization-draft"},
}
READ_ONLY_BRANCH_VETO = {
    "archive": {"--from-draft", "--commit-delivery", "--decision"},
    "task-approve": {"--approve", "--from-draft", "--decision"},
    "task-replan": {"--decision"},
    "task-rework": {"--decision"},
    "task-abandon": {"--decision", "--disposition"},
    "authorize": {"--file"},
    "judgments": {"--file"},
    "review-accept-unknown": {"--file", "--revoke"},
    "review-decide": {"--plan", "--main-review", "--single-reviewer-acceptance"},
    "task-knowledge": {"--changes", "--decision", "--no-update"},
    "spec-update": {"--changes", "--decision"},
    "task-check": {"--decision", "--review-notes", "--accept", "--conclusion",
                   "--prepare", "--finalize", "--run-verification"},
    "run": {"--decision", "--plan", "--creation", "--authorization"},
    "stop": {"--decision"},
    "definition": {"--authorization", "--end"},
}


def _arg_tokens(command, argv):
    """返回命令后实际出现的旗标名与位置参数；取值旗标的值不算旗标。"""
    rest = _command_rest(argv, command)
    booleans = set(GLOBAL_BOOL_FLAGS) | set(COMMAND_BOOL_FLAGS.get(command) or ())
    flags, positionals = set(), []
    index = 0
    while index < len(rest):
        token = rest[index]
        if not token.startswith("--"):
            positionals.append(token)
            index += 1
            continue
        name = token.split("=", 1)[0]
        flags.add(name)
        if "=" in token or name in booleans:
            index += 1
            continue
        index += 2
    return flags, positionals


def _declared_read_only(command, argv):
    """命令是否落在入口声明的只读分支（子命令/草稿/预览）。"""
    if not command:
        return False
    flags, positionals = _arg_tokens(command, argv)
    sub = positionals[0] if positionals else None
    if sub and sub in (READ_ONLY_SUBCOMMANDS.get(command) or ()):
        return True
    # `run terminate --preview` 先于 `--plan`/`--decision` 返回，计划只用于展示。
    if command == "run" and sub == "terminate" and "--preview" in flags:
        return True
    if command == "stop" and "--preview" in flags:
        return True
    branch = READ_ONLY_BRANCH_FLAGS.get(command) or set()
    if not (flags & branch):
        return False
    return not (flags & (READ_ONLY_BRANCH_VETO.get(command) or set()))


def _command_rest(argv, command):
    """取命令名之后的参数；跳过前置全局旗标及其取值（与 `_first_command` 同口径）。"""
    for index, token in enumerate(argv):
        if token == command:
            return list(argv[index + 1:])
    return list(argv[1:])


def _maintenance_block(ctx, argv):
    command = _first_command(argv)
    if not command or command in _READ_ONLY_COMMANDS:
        return None
    path = os.path.join(str(ctx.root), MAINTENANCE_REL)
    if not os.path.isfile(path):
        return None
    try:
        marker = records.load_json(path) or {}
    except Exception:      # noqa: BLE001 — 标记坏了不该静默放行
        marker = {"status": "unknown"}
    status = str(marker.get("status") or "").lower()
    if status in ("", "done", "finished", "completed"):
        return None
    return codes.result(
        "WF_WRITER_BUSY",
        next_="等维护结束（人跑完 upgrade/repair/uninstall）后再重试；维护期间不排队、不接管",
        facts={"reason": "maintenance in progress", "operation": marker.get("operation"),
               "status": marker.get("status"), "marker": MAINTENANCE_REL,
               "exits": ["等 `wf upgrade`/`wf repair`/`wf uninstall` 结束（标记 status=done 或文件消失）后重跑",
                         "维护确实卡死：由人按 `wf repair` 的出口处理，不要删标记绕过"]})


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.environ.get("WF_PROJECT_ROOT")
    if not root:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    ctx = Context(root, argv)
    global _ACTIVE_ROOT
    _ACTIVE_ROOT = ctx.root
    _maintenance = _maintenance_block(ctx, argv)
    if _maintenance is not None:
        return emit(_maintenance, json_output="--json" in argv)
    _command = _first_command(argv)
    _trellis = trellis_mod.gate(ctx, _command,
                                read_only=_declared_read_only(_command, argv))
    if _trellis is not None:
        return emit(_trellis, json_output="--json" in argv)
    try:
        payload = dispatch(ctx, argv)
    except CliError as exc:
        payload = _attach_error_target(ctx, argv, exc.result())
    except records.RecordInvalid as exc:
        # carries_id（load_task 的目录名/id 错配）给结构化出口；其余 RecordInvalid
        # 原因（duplicate/unreadable 等）不扩权，保持纯 reason（2026-11-21）。
        carries_id = getattr(exc, "carries_id", None)
        facts = {"reason": str(exc)}
        if carries_id:
            facts["actual_id"] = carries_id
            facts["exits"] = [f"改用记录 id {carries_id} 重试（传入的可能是目录名）"]
        payload = _attach_error_target(
            ctx, argv, codes.result("WF_RECORD_INVALID", facts=facts))
    except lock.LockBusy as exc:
        payload = _attach_error_target(
            ctx, argv, codes.result("WF_WRITER_BUSY",
                                    facts={"reason": str(exc), "path": exc.path}))
    except lock.LockUnavailable as exc:
        # 锁对象内容不可识别/初始化未完成：机制稿 §4.1 指定 WF_CAPABILITY_UNAVAILABLE，不覆盖、不认领
        payload = _attach_error_target(
            ctx, argv,
            codes.result("WF_CAPABILITY_UNAVAILABLE",
                         facts=dict({"reason": str(exc), "path": exc.path},
                                    **(getattr(exc, "facts", {}) or {}))))
    except Exception as exc:  # 子模块的领域错误按各自原因码输出；其余为实现内部错误（70）
        code = getattr(exc, "code", None)
        if isinstance(code, str) and code.startswith("WF_") and code in codes.CODES:
            payload = _attach_error_target(
                ctx, argv,
                codes.result(
                    code,
                    next_=getattr(exc, "next", None) or getattr(exc, "exit_hint", None),
                    facts=getattr(exc, "facts", {}) or {},
                ))
        else:
            sys.stderr.write(f"internal error: {exc}\n")
            if os.environ.get("WF_DEBUG"):
                traceback.print_exc()
            return codes.INTERNAL_ERROR_EXIT
    return emit(payload, json_output="--json" in argv)
