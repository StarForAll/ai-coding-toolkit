"""cli.py — 子命令面、显式对象解析与输出（实现稿 §2、机制稿 §11.1）。

语义层入口：只负责解析请求、解析显式对象（--task/--run）、分派固定处理器与渲染结果。
不设写权/绑定；对象只由显式 `--task`/`--run` 给出（设计稿 §4.4、§1.3）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import traceback

from . import actions, assets, attestation as attestation_mod, codes, config, decisions as decisions_mod, eligibility, lock, protocol as protocol_mod, records, session as session_mod
from . import judgments as judgments_mod
from .paths import join

# 决定文件的必填字段：`source`/`quote` 是可选的来源留痕，不再要求人逐字填写
# （2026-12-21 产品裁决：内容摘要与绑定负责机械一致性，文本来源不具备可核实性）。
DECISION_FIELDS = ("at", "subject", "object_digest", "choice", "reason")

# `judgments` 的 kind 取值域由 `judgments.KINDS` 生成：帮助是唯一自述面，但取值域
# 不许在第二处手写（`test_help_domains` 锁派生关系；`test_help_contract` 锁读取面）。
_JUDGMENT_KIND_DOMAIN = "|".join(judgments_mod.KINDS)
# 处置取值域（review-decide 的 `--plan[].decision`）：帮助与校验同源（R5）。
# 跨模块取常量不引入循环：`review` 只在函数内延迟导入 `cli`。
from . import review as _review_mod  # noqa: E402  （放在其它模块级常量之后，保持原导入区不动）

_DISPOSITION_DOMAIN = "|".join(_review_mod.disposition_choices())

# 无对象时的会话级下一步（唯一实现）。
SESSION_UNBOUND_NEXT = "人显式选择对象：task-new 新建，或直接带 --task <id> 指既有对象 / run create 开实例"
# Finish 中交付内容/规范变化使旧 Check 失效时的下一步（措辞在 protocol，实例视图共用）。
STALE_CHECK_NEXT = protocol_mod.STALE_CHECK_NEXT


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


def archive_pending_next(ctx, task):
    """归档终态已落、记录组仍未入库时的下一步（唯一实现）。

    归档在**记录段**提交失败时，任务已经是 `archived`/`terminal`：位置表只会说"对象已终态，
    直接 task-new"，而那会把 AI 送离未完成的提交。判据与出口判据同源（`tasks.settlement_facts`），
    不另写"记录是否已提交"的第二套口径。

    **续做入口按原操作类型**（`settlement.resume`）：正常归档续做 `archive`，放弃（异常
    归档）续做 `task-abandon`。只按 `pending_record=True` 统一给 `archive`，会把人送进一个
    必然回 "finish decision required" 的入口（0.0.76 复现的 F04）。
    """
    if not isinstance(task, dict):
        return None
    from . import tasks as _tasks_mod

    if task.get("commit_failure"):
        failure_state = _tasks_mod.task_commit_failure_state(ctx.root, task)
        if failure_state.get("state") == "unresolved":
            failure = failure_state.get("failure") or task.get("commit_failure") or {}
            return ("该任务存在已证明的不合规提交（" + str(failure.get("commit") or "unknown")
                    + "）：按 `inspect` 只读核对实际 HEAD/Index 与偏离路径，"
                    "由人合法处置（git revert/重置或恢复原字节）后重新核实；"
                    "不因重入或干净克隆把它重新认定为成功")
    if task.get("status") != "archived":
        return None
    try:
        settlement = _tasks_mod.settlement_facts(ctx.root, task)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        return None
    if settlement.get("settled"):
        return None
    if settlement.get("violation"):
        return ("归档记录存在已证明的不合规提交：按 `inspect` 只读核对任务记录、"
                "完整提交区间与固定文件映射，由人合法处置后重新核实；"
                "不重复 archive，也不把它当作已持久化")
    if settlement.get("unverifiable"):
        # 记录不在 HEAD、工作树也没有差异：不能证明已完成，也不等于已经证明需要重新提交。
        return ("归档记录无法核实（" + str(settlement.get("reason") or "unknown")
                + "）：按 `inspect` 的治理问题核对归档目录与历史下界；"
                "不要重复 archive（提交不能证明的事实），也不要把对象当作已持久化")
    if not settlement.get("pending_record"):
        return None
    resume = settlement.get("resume") or {}
    if resume.get("operation") in ("task-abandon", "task-replace"):
        return ("归档记录组尚未入库（异常归档已落、提交未闭合）：先核可达提交，再重入 "
                f"`{resume.get('command')}` 续做记录组提交（原决定与逐项处置都在记录里，"
                "不需要重新决定）；不要用 `archive`（它只续做正常归档），也不要用 `run advance`")
    return ("归档记录组尚未入库（终态已落、提交未闭合）：先核可达提交，再重入 `archive` "
            "续做记录组提交；不要用 `task-new` 另开对象（记录不闭合会一直留在工作区）")


def archive_provenance_note(ctx, task):
    """已归档对象在完成之外还需要表达的来源边界/人工处置事实。"""
    if not isinstance(task, dict) or task.get("status") != "archived":
        return None
    from . import tasks as _tasks_mod

    try:
        settlement = _tasks_mod.settlement_facts(ctx.root, task)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        return None
    if not settlement.get("settled"):
        return None
    if settlement.get("provenance") == "insufficient":
        return ("；记录来源证据不足（见 facts.task.record_provenance）：只读 `inspect` 核对"
                "当前内容与历史边界；不要据此 revert、重置或改写已完成记录")
    if settlement.get("resolved_violation"):
        return "；历史上已证明的提交偏离已由人合法处置并经当前内容核实"
    return None


def pending_records_next(records, instances=None):
    """未闭合归档记录组的恢复下一步（唯一措辞）。

    记录组提交失败后任务已经是终态，位置表只会说"选择对象/建新对象"；这里点名**原操作**的
    续做入口（正常归档 → `archive`，放弃 → `task-abandon`；实例 → `run finish`/`run terminate`），
    并保留其余待续做对象的计数。
    **它不是新对象的前置**（多会话并行下，别的会话的记录失败不阻断本会话的独立任务）：
    文案只说"要接续这些对象或推进依赖它们的步骤时先续做"，并明确独立对象可直接 `task-new`。
    非当前 schema 的记录不作为可推进对象，也不提供续做入口；这里只处理当前记录/实例的
    未闭合与不可核实状态。
    """
    records = [item for item in (records or []) if isinstance(item, dict)]
    instances = [item for item in (instances or []) if isinstance(item, dict)]
    if not records and not instances:
        return None
    if not records:
        commands = [(item.get("resume") or {}).get("command") for item in instances]
        commands = [item for item in commands if item]
        unverifiable = [item for item in instances if item.get("state") == "unverifiable"]
        if not commands:
            return ("有实例记录组未闭合、提交事实不可核实（见 facts.pending_instances）：要接续这些实例时按 "
                    "`inspect` 的治理问题核对记录，再决定补提交或交人裁定；它们只作待恢复事实、不算已持久化。"
                    "独立对象可直接 task-new")
        extra = "" if len(commands) == 1 else f"（另有 {len(commands) - 1} 个，见 pending_instances）"
        tail = ("；另有 " + str(len(unverifiable)) + " 个实例记录不可核实（state=unverifiable）："
                "按 `inspect` 核对，不要重复提交") if unverifiable else ""
        return (f"有 {len(instances)} 个实例的记录组未入库（见 facts.pending_instances）："
                f"要接续它们或推进依赖它们的步骤时，先重入 `{commands[0]}` 续做记录组提交{extra}；"
                f"独立对象可直接 task-new（恢复不是新对象的前置，也不要把它们当作已持久化）{tail}")
    commands = [(item.get("resume") or {}).get("command") for item in records]
    commands = [item for item in commands if item]
    unverifiable = [item for item in records if item.get("state") == "unverifiable"]
    violations = [item for item in records if item.get("state") == "violation"]
    if not commands:
        if violations:
            return ("有归档记录存在已证明的不合规提交（state=violation，见 facts.pending_records）："
                    "要接续这些对象时先按 `inspect` 只读核对实际 HEAD/Index 与偏离路径，由人合法处置后重新核实；"
                    "不重复 archive，也不要把它们当作已持久化。独立对象可直接 task-new")
        return ("有归档记录未闭合、提交事实不可核实（见 facts.pending_records）：要接续这些对象时先按 "
                "`inspect` 的治理问题核对记录目录，再决定补提交或交人裁定；它们只作待恢复事实、不算已持久化。"
                "独立对象可直接 task-new")
    extra = "" if len(commands) == 1 else f"（另有 {len(commands) - 1} 个，见 pending_records）"
    tail = ("；另有 " + str(len(unverifiable)) + " 个记录不可核实（state=unverifiable）："
            "按 `inspect` 核对，不要重复提交") if unverifiable else ""
    if violations:
        tail += (f"；另有 {len(violations)} 个记录存在已证明的不合规提交（state=violation）："
                 "按 `inspect` 核对并由人合法处置后重新核实")
    _instances = [item for item in (instances or []) if isinstance(item, dict)]
    if _instances:
        _icmd = [((item.get("resume") or {}).get("command")) for item in _instances]
        _icmd = [item for item in _icmd if item]
        tail += (f"；另有 {len(_instances)} 个实例记录组未入库（见 pending_instances）：先重入 "
                 f"`{_icmd[0]}`" if _icmd else
                 f"；另有 {len(_instances)} 个实例记录不可核实（见 pending_instances）：按 `inspect` 核对")
    return (f"有 {len(records)} 个归档记录组未入库（见 facts.pending_records）："
            f"要接续它们或推进依赖它们的步骤时，先重入 `{commands[0]}` 续做记录组提交{extra}；"
            f"独立对象可直接 task-new（恢复不是新对象的前置，也不要把它们当作已持久化）{tail}")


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


def maintenance_snapshot(root):
    """维护标记快照：与状态/写入口/repair 共用同一投影；损坏返回 `({}, True)`。"""
    from . import maintenance as maintenance_mod

    state = maintenance_mod.project(root)
    marker = state.get("marker") if isinstance(state.get("marker"), dict) else {}
    return marker, state.get("state") == "corrupt"


def _maintenance_view_next(maintenance):
    """只读视图（status/ready/gate）的维护阻断说明：与实际写入口同一状态与出口。"""
    maintenance = maintenance or {}
    state = maintenance.get("state")
    exits = maintenance.get("exits") or []
    return (
        f"维护标记状态={state}：写命令按维护窄互斥被拒（WF_WRITER_BUSY），"
        "读命令照常；先按 facts.maintenance.exits 处置"
        + (f"（{exits[0]}）" if exits else "")
    )


def _maintenance_view_facts(root):
    from . import maintenance as _maintenance_mod

    state = _maintenance_mod.diagnostic(root)
    return {key: state.get(key) for key in ("state", "status", "operation", "blocks_writes",
                                             "path", "exits", "lock_busy")}


class Args:
    """极简参数解析：`--key value`、`--key=value` 与位置参数。"""

    def __init__(self, argv):
        self.argv = list(argv)
        self.used = set()

    def value(self, name, default=None):
        for index, token in enumerate(self.argv):
            if token == name:
                if index + 1 >= len(self.argv):
                    raise CliError("WF_USAGE_INVALID", {"reason": f"{name} requires a value"})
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


# 2026-12-10：信封缓存（`.wf/.runtime/envelopes/`）随身份旗标一并退役。
# `--envelope <file>` / stdin 只承载 `inputs`，不再缓存、不再承担会话身份。
_ACTIVE_ROOT = None
_ACTIVE_TASK_ID = None


class Context:
    def __init__(self, root, argv):
        self.root = str(root)
        self.args = Args(argv)
        self.json_output = "--json" in argv
        self._envelope = None
        self._session = None
        self._key = None
        self._manifest = None

    # -- inputs 载体 ------------------------------------------------------
    # 2026-12-10：请求信封的**身份**语义退役（会话写权/激活均已退役，对象由显式
    # `--task`/`--run` 给出）。`--envelope <file>` 与 stdin 只作为 `inputs` 的载体保留：
    # 决定文件内联、`--plan-answers` 等输入走这里，不再承载 provider/identity/activation。
    def envelope(self, required=False):
        """读 inputs 载体（`--envelope <file>` 或 stdin）；缺失返回 None。"""
        data = self._read_explicit(required=required)
        if data is not None:
            return data
        if not required:
            return None
        raise CliError(
            "WF_USAGE_INVALID",
            {"reason": "inputs payload missing",
             "exits": ["用 stdin 传 JSON（`... --json <<'JSON' {...} JSON`），或 `--envelope <文件>`"]},
            next_="按出口传 inputs；对象仍由显式 `--task`/`--run` 给出",
        )

    def _read_explicit(self, required=False):
        """读取 `inputs` 载体（stdin 或 `--envelope <file>`）；没有信道时返回 None。"""
        if self._envelope is not None:
            return self._envelope
        path = self.args.value("--envelope")
        text = ""
        if path:
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    text = handle.read()
            except OSError as exc:
                raise CliError("WF_PATH_INVALID", {"reason": f"inputs file unreadable: {exc}", "path": path},
                               next_="核对 --envelope 的路径与权限后重跑")
        else:
            try:
                if sys.stdin is None or sys.stdin.isatty():
                    # 人手直接跑命令时不要静默挂起：没有显式信道 ⇒ 视为没有 inputs
                    return None
                text = sys.stdin.read()
            except OSError:
                text = ""
        if not text.strip():
            return None
        try:
            data = records.loads(text)
        except records.RecordInvalid as exc:
            raise CliError("WF_RECORD_INVALID", {"reason": f"inputs payload invalid: {exc}"})
        if not isinstance(data, dict):
            raise CliError("WF_RECORD_INVALID", {"reason": "inputs payload is not a JSON object"})
        self._envelope = data
        return data

    def _first_positional(self):
        """命令后的第一个位置参数（子命令）；不含命令自身。"""
        command = getattr(self, "command", "")
        parts = [item for item in self.args.positional() if isinstance(item, str)]
        if parts and parts[0] == command:
            parts = parts[1:]
        return parts[0] if parts else None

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
        """对象会话：key 直接编码显式对象（`task:<id>`/`run:<id>`/`project`），不承载宿主身份。"""
        kind, ident = self._stateless_object()
        if kind is None:
            return None
        return {"source": "object", "object": {"kind": kind, "id": ident}}

    def session(self, required=True):
        """对象解析：只由显式 `--task`/`--run`（或对象产生前的 project 键）决定。"""
        if self._session is None:
            self._session = self._stateless_session()
        if self._session is None and required:
            raise CliError(
                "WF_USAGE_INVALID",
                {"reason": "no explicit object selected",
                 "exits": ["带显式 `--task <id>`/`--run <id>` 重跑（对象由命令行给出）",
                           "读命令不带对象时只列活动任务与全局事实"]},
                next_="带显式对象（`--task`/`--run`）重跑",
            )
        return self._session

    def object_ref(self):
        """显式对象指针 `{kind, id}`；无对象返回 None（不是写许可）。"""
        session = self.session(required=False) or {}
        obj = session.get("object") or {}
        if obj.get("kind") in ("task", "run") and obj.get("id"):
            return {"kind": obj["kind"], "id": obj["id"]}
        return None

    def key(self, required=True):
        session = self.session(required=required)
        if session is None:
            return None
        obj = session.get("object") or {}
        if obj.get("kind") in ("task", "run") and obj.get("id"):
            return f"{obj['kind']}:{obj['id']}"
        return "project"

    def inputs(self):
        envelope = self.envelope(required=False) or {}
        value = envelope.get("inputs")
        return value if isinstance(value, dict) else {}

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

    # -- 对象身份（不做门禁）--------------------------------------------
    def require_held(self, *, task=None, run=None):
        """返回 `({}, holder_view)`；holder 只是动作 owner 的规范形状，不做任何门禁。"""
        key = self.key()
        obj = self.object_ref()
        holder = {"kind": "session", "id": key, "scope": {"object": obj,
                                                          "preparation": None}}
        return {}, holder


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------


def emit(payload, json_output=False, executor_warning=None):
    if executor_warning:
        payload.setdefault("warnings", []).append(executor_warning)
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
        if isinstance(warning, dict) and warning.get("project_executors_entry"):
            message = warning["message"]
            entry = records.canonical(warning["project_executors_entry"])
            lines.append(f"提示: {message}。核实路径后合并到 project_executors 的对象内容 {entry}")
        else:
            lines.append(f"提示: {warning}")
    return "\n".join(lines)


def ok(facts=None, position=None, next_=None, object_ref=None, warnings=None):
    return codes.result("WF_OK", object=object_ref, position_=position, next_=next_, facts=facts, warnings=warnings)


# --------------------------------------------------------------------------
# 公共辅助
# --------------------------------------------------------------------------


def _lock(root, hint=None, scopes=None):
    try:
        return lock.acquire(root, holder_hint=hint, scopes=scopes)
    except lock.LockBusy as exc:
        raise CliError("WF_WRITER_BUSY",
                       {"reason": "lock busy", "path": exc.path,
                        "wait_seconds": lock.WAIT_LIMIT_SECONDS},
                       next_="等 5 秒窗口结束后重试同一命令；持续占用时核对是否另有 wf 写命令正在执行"
                             "（status）或按 repair 预览核对；不要删锁或抢占")
    except lock.LockUnavailable as exc:
        raise CliError("WF_CAPABILITY_UNAVAILABLE",
                       dict({"reason": str(exc), "path": exc.path}, **(getattr(exc, "facts", {}) or {})),
                       next_="锁对象不可识别：运行 .wf/bin/repair.py 预览；确认后备份原文并重建标记")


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


def cmd_version(ctx, args):
    _check_layout(ctx.root)
    manifest = ctx.manifest()
    installation = ctx.installation()
    facts = {
        "version": manifest.get("version"),
        "release_ref": installation.get("release_ref"),
        "manifest_digest": installation.get("manifest_digest"),
        "rules_digest": (manifest.get("compatibility") or {}).get("rules_digest"),
        "judgment_digest": (manifest.get("compatibility") or {}).get("judgment_digest"),
        "python_min": (manifest.get("compatibility") or {}).get("python_min"),
    }
    return ok(facts=facts, next_="人显式调用 `wf-start` skill（项目内 .agents/skills/wf-start；不是 `wf` 子命令）")


def cmd_status(ctx, args):
    _check_layout(ctx.root)
    # 规划期的下一步取决于"批准是否覆盖当前 PRD"，不是纯位置事实：批准后仍报
    # `task-approve`（未批准）会把 AI 送进一次必然被拒的重复批准（回归：批准后 status 指回批准）。
    plan_approved = None
    # writer state/generation/holder 已退役；status 只报维护回执事实（writer_record）。
    # 诊断口径：只报告活配置的结构问题；不作为普通任务的决策默认值。
    _, config_problems = config.load_project_config(ctx.root, allow_missing=True)
    config_diagnostic = config.diagnostic(config_problems)
    config_recovery = (config_diagnostic or {}).get("recovery")
    facts = {"project_config": config_diagnostic} if config_diagnostic else {}
    # 本次选中的对象记录（完整 dict，供"记录组未入库"这类需要整份记录的子判定用；
    # 与 `facts.task` 的投影分开——投影是视图，判据必须读原记录）。
    status_task = None
    # S1：支持显式 --task 只读指定任务（不再要求绑定）；显式对象即本页的 binding 投影。
    # 实例同理用显式 --run：绑定/会话身份退役后，这是实例状态页**唯一**的公开入口。
    explicit_task = (args.value("--task") or "").strip() or None
    explicit_run = (args.value("--run") or "").strip() or None
    if explicit_task:
        from . import tasks as _tasks_mod
        _explicit_record = _tasks_mod.load_task(ctx.root, explicit_task)
        if _explicit_record is None:
            raise CliError("WF_TARGET_COLLISION",
                           {"reason": "task not found", "task": explicit_task})
        _require_current_task_schema_read(_explicit_record, explicit_task)
        _binding_now = {"object": {"kind": "task", "id": explicit_task}}
    elif explicit_run:
        _binding_now = {"object": {"kind": "run", "id": explicit_run}}
    else:
        # 2026-12-04 盲审 F6：同一对象的**推进者**是可计算事实，必须在只读面可见
        # （写权诊断化后，绑定是唯一依据；此前只在 bind 内核对，status 看不到）。
        _binding_now = {"object": session_mod.object_ref(ctx.key(required=False) or "") or {}}
    _bound_obj = _binding_now.get("object") or {}
    if not _bound_obj.get("id"):
        # S1：没有默认指针时，status 列出活动任务，供人/AI 取 id 后带 `--task`。
        from . import tasks as _tasks_mod
        _active = []
        for _path, _task in _tasks_mod.iter_tasks(ctx.root):
            if not isinstance(_task, dict) or not eligibility.task_record(_task)["recommendable"]:
                continue
            _active.append({"id": _task.get("id"), "title": _task.get("title"),
                            "kind": _task.get("kind"), "status": _task.get("status"),
                            "phase": _task.get("phase"),
                            "paused": bool(_task.get("paused")),
                            "suspended": bool(_task.get("suspended"))})
        facts["active_tasks"] = sorted(_active, key=lambda item: str(item.get("id") or ""))
        # 归档记录组未入库的任务**不在**活动任务里（它已经终态），但它的记录还没闭合：
        # 只看 active_tasks 的新会话找不到该恢复对象（0.0.76 复现的 F05）。这里按一个
        # git 事实（`.wf/tasks/` 下仍有未提交路径）筛候选，不逐条扫描历史提交。
        facts["pending_records"] = _tasks_mod.pending_record_tasks(ctx.root)
        # 实例记录组同样可能未闭合（`run finish` 未获提交授权 / 提交失败 / 终止的父记录
        # 提交失败）。此前只有任务面发现入口，终态实例对新会话完全不可见（H04）。
        from . import runs as _runs_mod

        facts["pending_instances"] = _runs_mod.pending_record_runs(ctx)
    # `wf-continue` 让 AI 在 status 里核 `vendor_dirty`；事实只从维护 journal 派生。
    try:
        from . import fingerprint as _fp, scope as _scope_mod, tasks as _tasks_mod
        _expected = {}
        for _receipt in _tasks_mod.task_receipts(ctx.root):
            if _receipt.get("state") == "reverted":
                continue
            _expected.update((_receipt.get("facts") or {}).get("expected") or {})
        _dirty = []
        for _path, _digest in _expected.items():
            if _scope_mod.is_project_data(_path):
                continue
            try:
                if (_fp.item(ctx.root, _path) or {}).get("digest") != _digest:
                    _dirty.append(_path)
            except Exception:      # noqa: BLE001 — 读不到按“被改过”处理（只报事实）
                _dirty.append(_path)
        facts["vendor_dirty"] = sorted(_dirty)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        facts["vendor_dirty"] = None
    # 不设 writer/绑定/交接投影；只报对象与维护标记事实（与写入口/repair 同一投影）。
    facts["maintenance"] = _maintenance_view_facts(ctx.root)
    _maintenance_active = facts["maintenance"]["blocks_writes"]
    _maintenance_next = (_maintenance_view_next(facts["maintenance"])
                         if _maintenance_active else None)
    position = codes.position(scope="maintenance" if _maintenance_active else None)
    key = ctx.key(required=False)
    if key:
        object_ref = session_mod.object_ref(key) or {}
        if object_ref:
            task_id = object_ref.get("id") if object_ref.get("kind") == "task" else None
            # 2026-12-05 人裁（A）：`lease` 是纯展示投影，无门禁/路由/写入消费点；
            # 写权诊断化后它也不再改变任何动作，整块删除（含 lease_state 与四态枚举）。
            if task_id:
                from . import tasks as tasks_mod
                from . import taskfiles as task_files_mod

                task = tasks_mod.load_task(ctx.root, task_id)
                if task is None:
                    raise CliError("WF_RECORD_INVALID", {"missing_task": task_id, "binding": object_ref})
                _require_current_task_schema_read(task, task_id)
                status_task = task
                position = _archive_display_position(ctx, task, _position_for(task, "task"))
                facts["startup"] = tasks_mod.startup_check(ctx, task)
                if ctx.args.flag("--short"):
                    # 只回"我该知道什么"，避免整份 task.json 进上下文（dogfood：13 次全量 cat）。
                    # ⑥：三条件 + `exits`（原样，含 round）+ 与 D4 预检**同一个函数**给出的确定阻断。
                    from . import review as review_mod

                    plan = task.get("plan") or {}
                    # D4 预检只在 finish 阶段求值：其他阶段它会把"还没做"报成"确定阻断"，
                    # 等于用 status 试归档探路（wf-repair-loop 明令禁止）。
                    precheck = _status_precheck(ctx, task, tasks_mod)
                    # --short 保持轻量（envelope-cache-and-short 契约：避免整份 task.json 进上下文）；
                    # directory/plan_version 是标量字段（2026-11-29 人裁逐项处理），不引入整块记录。
                    short_scope = _repair_view(
                        review_mod.repair_scope(ctx, task), precheck,
                        review_mod.acceptance_echo(task),
                        terminal=task.get("status") == "archived", task=task)
                    _short_pending_proj = (
                        tasks_mod.pending_operation_projection(ctx.root, task)
                        if task.get("status") != "archived" else None)
                    _short_pending_next = (
                        tasks_mod.pending_operation_next(task, _short_pending_proj)
                        if _short_pending_proj else None)
                    _short_next = (archive_pending_next(ctx, task)
                                   or (_short_pending_next if
                                       (_short_pending_proj or {}).get("operation") == "spec.update"
                                       or (_short_pending_proj or {}).get("record_problem") else None)
                                   or finish_check_stale_next(task, short_scope)
                                   or _short_pending_next
                                   or tasks_mod.terminal_next(ctx, task)
                                   or protocol_mod.next_for_task(
                                       task, approved=tasks_mod._is_approved_plan(task, ctx.root)))
                    _prov_note = archive_provenance_note(ctx, task)
                    if _prov_note:
                        _short_next += _prov_note
                    return ok(facts={"task": {"id": task_id, "title": task.get("title"),
                                              "status": task.get("status"), "phase": task.get("phase"),
                                              "complexity": plan.get("complexity"), "tdd": plan.get("tdd"),
                                              "directory": _task_directory_fact(ctx, task_id),
                                              "plan_version": tasks_mod.normalized_plan_version(task),
                                              **_short_check(ctx, task)},
                                     "repair_scope": short_scope,
                                     "startup": facts.get("startup") or [],
                                     **({"project_config": config_diagnostic} if config_diagnostic else {})},
                              position=position,
                              next_=_maintenance_next or config_recovery or _short_next)
                facts["task"] = _task_facts(ctx, task)
                plan_approved = tasks_mod._is_approved_plan(task, ctx.root)
                from . import check as check_mod, fingerprint as fingerprint_mod, review as review_mod

                facts["delivery"] = _delivery_facts(ctx, task, check_mod, fingerprint_mod)
                facts["repair_scope"] = _repair_scope_facts(ctx, task, tasks_mod)
                facts["unknown_acceptances"] = review_mod.acceptance_echo(task)
            else:
                from . import runs as runs_mod

                run = runs_mod.load_run(ctx.root, object_ref.get("id"))
                if run is None:
                    # 记录不在这份检出里（未提交的记录、克隆、或 id 打错）。**完成语义**仍须
                    # 有结论：读不到记录只可能"不完整"，不可能是"已完成"——干净克隆必须与
                    # 原目录对同一实例给出同一结论（原则 C；0.0.80 的 done 半份提交在克隆里
                    # 被当成完成，正是这里没有投影）。
                    raise CliError(
                        "WF_RECORD_INVALID",
                        {"missing_run": object_ref.get("id"),
                         "run": protocol_mod.run_view(
                             ctx, {"id": object_ref.get("id")})},
                         next_=protocol_mod.MISSING_RUN_NEXT)
                if not eligibility.run_record(run)["schema_current"]:
                    raise CliError("WF_RECORD_INVALID", {
                        "reason": "unsupported run schema_version",
                        "run": object_ref.get("id"),
                        "record_schema": run.get("schema_version"),
                        "current_schema": eligibility.RUN_SCHEMA_VERSION})
                cursor = run.get("cursor") or {}
                position = codes.position(
                    scope="run",
                    step_id=cursor.get("step_id"),
                    task_id=cursor.get("task_id"),
                    action_id=(run.get("action") or {}).get("id"),
                    action_state=(run.get("action") or {}).get("state"),
                )
                # 实例自身的位置事实：下一步文案要按它判（游标/暂停/终态），不能只看任务事实。
                # 投影只有一份（`protocol.run_view`），`gate --run` 读同一份。
                facts["run"] = protocol_mod.run_view(ctx, run)
                # 实例内的当前任务也是**同一个**任务：状态页必须给出与任务绑定同形的
                # 任务事实（含 `plan_version`/`delivery.content_digest`/`repair_scope`），
                # 否则人工验收在实例里拿不到 `content_digest`，只能去猜（六轮审查 c-1）。
                from . import tasks as tasks_mod

                current_task_id = cursor.get("task_id")
                current_task = (tasks_mod.load_task(ctx.root, current_task_id)
                                if current_task_id else None)
                status_task = current_task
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
                    facts["startup"] = tasks_mod.startup_check(ctx, current_task)
                    facts["repair_scope"] = _repair_view(
                        review_mod.repair_scope(ctx, current_task),
                        _status_precheck(ctx, current_task, tasks_mod),
                        review_mod.acceptance_echo(current_task),
                        terminal=current_task.get("status") == "archived", task=current_task)
                    # 短视图与完整视图同一批准口径：否则已批准的实例任务在 --short 下
                    # 仍提示 task-approve（r3 后续审查 a.6）。
                    plan_approved = tasks_mod._is_approved_plan(current_task, ctx.root)
                elif isinstance(current_task, dict):
                    from . import check as check_mod, fingerprint as fingerprint_mod, review as review_mod

                    facts["task"] = _task_facts(ctx, current_task)
                    plan_approved = tasks_mod._is_approved_plan(current_task, ctx.root)
                    facts["delivery"] = _delivery_facts(ctx, current_task, check_mod,
                                                        fingerprint_mod)
                    facts["repair_scope"] = _repair_scope_facts(ctx, current_task, tasks_mod)
                    facts["unknown_acceptances"] = review_mod.acceptance_echo(current_task)
    if "startup" not in facts:
        from . import tasks as tasks_mod

        _bound_task = facts.get("task") or {}
        facts["startup"] = tasks_mod.startup_check(
            ctx, exclude_ids=[_bound_task.get("id")] if _bound_task.get("id") else [])
    # 无论有没有提示都投影这个键：`null` 也是事实（"没有最近对象"），
    # 免得读 §1.3 的人以为 `status` 漏了字段（2026-12-08 盲审 P5）。
    task_facts = facts.get("task") or {}
    # 归档记录组未入库要优先于位置表（终态已落的对象在位置表里只剩"开新对象"）。
    pending_next = (archive_pending_next(ctx, status_task)
                    if isinstance(status_task, dict) else None)
    if isinstance(facts.get("run"), dict) and facts["run"]:
        # 游标任务终态已落、记录组未入库：实例视图必须把"可续做"与"可推进"分开
        # （同一判据 `archive_pending_next` → `tasks.settlement_facts`）。
        facts["run"]["cursor_task_record_pending"] = bool(pending_next)
    # 绑定实例时 `task_facts` 可能为空（实例本身不是任务，游标也还没指向任何任务）：
    # 实例分支优先：有实例游标时下一步是 `run advance`，不落到任务的下一步文案。
    _check_valid = ((facts.get("repair_scope") or {}).get("conditions") or {}).get(
        "C1_check_valid")
    run_next = _run_next_text(facts, task_facts, approved=plan_approved,
                              check_valid=_check_valid)
    _run_mapping = (facts.get("run") or {}).get("rework_mapping_pending") or []
    _mapping_next = (_run_mapping[0].get("command") if _run_mapping else None)
    # 记录组待提交**优先于**实例推进：照着 `run advance` 做只会被拒（P02）。
    # 已归档对象的下一步按**真实业务关系**分档（被替换 → 继任者；实例在途 → advance；
    # 实例已结束且记录组未入库 → 续做结案提交）。有实例事实时由实例视图回答（同一投影）。
    _terminal_next = (None if facts.get("run")
                      else _tasks_terminal_next(ctx, status_task))
    from . import tasks as _tasks_pending_mod

    _pending_op_projection = (
        None if not isinstance(status_task, dict) or status_task.get("status") == "archived"
        else _tasks_pending_mod.pending_operation_projection(ctx.root, status_task))
    _pending_op_next = (
        _tasks_pending_mod.pending_operation_next(status_task, _pending_op_projection)
        if _pending_op_projection else None)
    _rework_next = (
        _tasks_pending_mod.rework_control_next(ctx.root, status_task)
        if isinstance(status_task, dict) and status_task.get("status") != "archived"
        else None)
    next_text = pending_next \
        or _terminal_next \
        or _mapping_next \
        or run_next \
        or (_pending_op_next if (_pending_op_projection or {}).get("operation") == "spec.update"
            or (_pending_op_projection or {}).get("record_problem") else None) \
        or finish_check_stale_next(task_facts, facts.get("repair_scope")) \
        or _pending_op_next \
        or _rework_next \
        or protocol_mod.next_for_task(task_facts, approved=plan_approved)
    if not task_facts and not facts.get("run"):
        # 没有任何对象（连实例也没有）：下一步只由显式选择给出。
        # 显式选中实例时 run_next 才是位置事实的投影——不能因为"实例还没有子任务"
        # 就把 next 覆盖成"选择对象"（0.0.74 复现的 P04：run create 后 status --run 丢下一步）。
        # 有未闭合的归档记录时先指向它们的续做入口（F05：否则新会话只会看到"选择对象"）。
        next_text = (pending_records_next(facts.get("pending_records"),
                                          facts.get("pending_instances"))
                     or SESSION_UNBOUND_NEXT)
    if isinstance(status_task, dict):
        _prov_note = archive_provenance_note(ctx, status_task)
        if _prov_note:
            next_text += _prov_note
    if _maintenance_active:
        next_text = _maintenance_next
    if not args.flag("--short"):
        from . import check as check_mod, tasks as tasks_mod

        if isinstance(status_task, dict):
            notes = check_mod._spec_coverage(ctx, status_task, [])
            facts["spec_verification"] = {key: notes[key]
                                          for key in ("needs", "period_days", "period_problems")}
        elif not _bound_obj.get("id"):
            facts["inspection_hint"] = tasks_mod._inspection_hint(ctx)
    if config_recovery and not _maintenance_active:
        next_text = config_recovery
    return ok(facts=facts, position=position, next_=next_text,
              warnings=config.warnings_of(config_problems) or None)


def _tasks_terminal_next(ctx, task):
    """已归档对象的下一步（`tasks.terminal_next` 的容错调用面：只读失败不阻断状态页）。"""
    if not isinstance(task, dict) or task.get("status") != "archived":
        return None
    from . import tasks as _tasks_mod

    try:
        return _tasks_mod.terminal_next(ctx, task)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        return None


def _run_next_text(facts, task_facts, approved=None, check_valid=None):
    """对象是实例时的下一步：`protocol.next_for_run` 的调用面（唯一实现放在 protocol）。

    实例事实只有一个投影面：`facts.run`（`status --run` 或显式 `--run`）。这里曾先读
    `facts.binding`——绑定/会话身份已退役，`status` 从不写该键，于是整段实例下一步是
    **不可达代码**（2026-12-13 案例 D）。判据与文案现在与 `gate --run` 共用同一函数；
    `check_valid` 让"游标任务的 Check 已失效"与 `status --task` 给同一句"先重检"。
    """
    return protocol_mod.next_for_run(facts.get("run") or {}, task_facts, approved=approved,
                                     check_valid=check_valid)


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
    failure_state = (tasks_mod.task_commit_failure_state(ctx.root, task)
                     if task.get("commit_failure") else {"state": "none"})
    persisted = None
    if task.get("status") == "archived":
        try:
            persisted = tasks_mod.archive_persisted(ctx.root, task)
        except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
            persisted = None
    pending_op = tasks_mod.pending_operation_projection(ctx.root, task)
    facts = {
        "files": task_files_mod.summary(ctx.root, task_id),
        **({"record_provenance": persisted.get("provenance")} if persisted else {}),
        # 任务目录的真实相对路径（`<id>-<slug>`）：help 的 --review-notes/--decision
        # 指引与 task-new 回显都指"status 回显的 directory"，这是该承诺的落点。
        "directory": _task_directory_fact(ctx, task.get("id")),
        "status": task.get("status"),
        "phase": task.get("phase"),
        "paused": task.get("paused"),
        "suspended": task.get("suspended"),
        "terminal": task.get("terminal"),
        "title": task.get("title"),
        **({"commit_failure": failure_state.get("failure"),
            "violation": True} if failure_state.get("state") == "unresolved" else {}),
        **({"resolved_violation": True,
            "commit_failure_resolution": failure_state.get("resolution")}
           if failure_state.get("state") == "resolved" else {}),
        # 人工验收决定可用它绑定规划版本（等价链归一后的值，不是 plan.version 原文）。
        "plan_version": tasks_mod.normalized_plan_version(task),
        # 直批要用的摘要（= `--draft` 回显的 object_digest，PRD 原始字节的 sha256）：
        # 只放 facts 时人得先跑一次 draft 才拿得到，等于"快通道"没有快路径（2026-12-08 盲审 P5）。
        "prd_digest": _safe_prd_digest(ctx.root, task),
        # 有项目规则但本任务未策展：可计算事实，提示 AI 明确"不相关"而不是静默跳过。
        "spec_uncurated": _spec_uncurated(ctx.root, task),
        # 规则有效性统一投影（与 Check/审查/门禁/归档同一判据）：是否可读/可解析/
        # 元数据合法/适用/依赖/可作为旧 Check 依据。
        "rules": tasks_mod.task_rule_states(ctx, task),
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
    if pending_op:
        if pending_op.get("operation") == "spec.update":
            facts["pending_spec_update"] = pending_op
        else:
            facts["pending_operation"] = pending_op
    return facts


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
        # 路径清单取**实际交付集合**（与归档的确认集合 `commit_contents` 同口径）；
        # 摘要仍取内容域（含谱系/步骤产物/外部提交），供人工验收绑定"人当时看到的内容"。
        delivery_paths = check_mod.object_paths(ctx, task, classified=classified)
        content = check_mod.content_paths(ctx, task, classified=classified)
        facts = {"paths": len(delivery_paths),
                 # 路径清单本身（不只是计数）：人不必先跑一次 `--draft` 才看到交付路径
                 # （2026-12-08 盲审 P5）；归档草稿把它写进 `commit_contents`。
                 "path_list": sorted(delivery_paths),
                 "content_digest": fingerprint_mod.content_digest(
                     fingerprint_mod.items(ctx.root, content)),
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


def _status_precheck(ctx, task, tasks_mod):
    """`status`（两个视图共用）的 D4 预检面：只对**未归档**的 finish 任务求值。

    归档会把任务目录移到 `.wf/tasks/archive/...`，而批准的规划版本绑定的是产物路径；
    重算版本因此必然失配。归档成功后 `status --short` 再跑预检，会把框架自己的目录移动
    报成 `task.plan-approved` 的确定阻断（2026-11-29 实测，exits 为空）。终态对象不再需要
    before_archive 预检；历史对象的批准有效性应按归档记录读，不在这里重算。
    """
    if task.get("phase") != "finish" or task.get("status") == "archived":
        return {"blocking": []}
    return tasks_mod.archive_precheck(ctx, task)


def _repair_view(scope, precheck, acceptances=(), *, terminal=False, task=None):
    """修复态投影（**唯一实现**，`status` 与 `status --short` 共用）：三条件 + `exits` +
    D4 预检的确定阻断。

    不重新推导任何判据：条件取自 `repair_scope`（本身来自共享子判定），`exits` 原样过滤。
    `next` 文案里引用的 `repair_scope.<字段>` 必须在两个视图里都存在——完整视图曾直接回
    `review.repair_scope()` 原样（没有 `conditions`/`blocking`），于是同一个 next 文案在
    完整视图里指向不存在的字段、`finish_check_stale_next` 也永远读不到 C1（2026-12-13 案例 C）。
    """
    # C3 分两档（2026-12-11 R4）：已通过判定的报告不可核只作事实（`evidence_unavailable`），
    # 未判定轮次的不可核证据仍是阻断（由归档预检报出，`blocking` 里可见）。
    evidence_unavailable = list(scope.get("evidence_unavailable") or [])
    # 三条件取自 `review.repair_scope` 的**唯一计算**（`review.conditions_for`）；
    # 这里不再重写一遍 C1/C2/C4 的表达式（2026-12-13 收敛：同一条条件曾有两份实现）。
    conditions = dict(scope.get("conditions") or {})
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
        "复核 `archive --draft` 的 finish 摘要与提交路径；提交集合与内容身份由 finish 条目的 commit_contents 承载",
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
            # 判定后报告不可核：只作事实（判定时不可读仍会被 review-decide 拒）。
            "evidence_unavailable": evidence_unavailable,
            "rounds": [{"round": item.get("round"), "verdict": item.get("verdict")}
                       for item in scope.get("rounds") or []],
            # 收窄审查材料是判断，必须在人看的一屏里可见；不是新的门禁
            "launch_scope": [{"round": item.get("round"), "scope": item.get("scope")}
                             for item in scope.get("launches") or []
                             if isinstance(item, dict) and item.get("scope")],
            # 放行清单是"强制回显"（§6 cli ④/#46），--short 也列（by/at/quote 都很短）
            "unknown_acceptances": list(acceptances)}


def _repair_scope_facts(ctx, task, tasks_mod):
    """`status` 完整视图的修复态：与 `--short` 同一个投影 + 明细（单一实现）。

    两个视图共用 `_repair_view`，因此 `conditions`/`blocking`/`exits` 在两处同形同值；
    完整视图只追加 `conclusion`（判定证据）、`review_required`、`launches`、`undecided`。
    """
    from . import review as review_mod

    scope = review_mod.repair_scope(ctx, task)
    view = _repair_view(scope, _status_precheck(ctx, task, tasks_mod),
                        review_mod.acceptance_echo(task),
                        terminal=task.get("status") == "archived", task=task)
    view["conclusion"] = scope.get("conclusion") or {}
    view["review_required"] = bool(scope.get("review_required"))
    view["launches"] = list(scope.get("launches") or [])
    view["undecided"] = list(scope.get("undecided") or [])
    return view


# `gate --due` 的可查询时点（帮助与本元组必须一致；`operation_end` 是内部 control 步骤的终态，
# 不作为查询面）。六轮复核 b.1：切点此前写成两份清单，`after_archive` 帮助里有、实现里没有。
GATE_DUE_VALUES = ("before_execute", "before_check", "before_archive", "after_archive")


def cmd_gate(ctx, args):
    from . import gates as gates_mod

    due = args.value("--due") or "before_archive"
    if due not in GATE_DUE_VALUES:
        raise CliError("WF_USAGE_INVALID",
                       {"reason": "gate --due must be one of " + "|".join(GATE_DUE_VALUES),
                        "known": list(GATE_DUE_VALUES)})
    task_id = args.value("--task")
    run_id = args.value("--run")
    if task_id and run_id:
        raise CliError("WF_USAGE_INVALID", {"reason": "gate takes --task or --run, not both"})
    target = ({"kind": "task", "id": task_id} if task_id else
              {"kind": "run", "id": run_id} if run_id else None)
    payload = gates_mod.evaluate_cli(ctx, due, target=target)
    _maint = _maintenance_view_facts(ctx.root)
    if isinstance(payload, dict):
        payload.setdefault("facts", {})["maintenance"] = _maint
        if _maint.get("blocks_writes"):
            payload["next"] = _maintenance_view_next(_maint)
    return payload


def cmd_inspect(ctx, args):
    from . import tasks as tasks_mod

    return tasks_mod.inspect(ctx, short=args.flag("--short"))


# --------------------------------------------------------------------------
# 会话启用与绑定
# --------------------------------------------------------------------------


def _eligible_task_bind(ctx, task):
    """只读资格投影（ready 使用）：在途实例成员不得按独立任务接续。"""
    from . import runs as runs_mod

    _require_current_task_schema_read(task, task.get("id"))
    record_eligibility = eligibility.task_record(task)
    if record_eligibility["frozen"]:
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "task is archived or terminal", "task": task.get("id")})
    state = runs_mod.binding_state(ctx.root, task)
    kind = state["state"]
    if kind in (runs_mod.BINDING_NORMAL, runs_mod.BINDING_ABNORMAL_UNLICENSED,
                runs_mod.BINDING_IN_FLIGHT):
        raise CliError("WF_BINDING_MISMATCH",
                       {"reason": "task belongs to a run", "run_id": state.get("run_id")})
    if kind == runs_mod.BINDING_MISSING:
        raise CliError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing"})
    return None


def _require_current_task_schema_read(task, task_id):
    if isinstance(task, dict) and not eligibility.task_record(task)["schema_current"]:
        raise CliError("WF_RECORD_INVALID", {
            "reason": "unsupported task schema_version",
            "task": task_id, "record_schema": task.get("schema_version"),
            "current_schema": eligibility.TASK_SCHEMA_VERSION})


def _eligible_run_bind(ctx, run_id):
    """只读资格投影：实例存在即可提示（不写判定）。"""
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise CliError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    record_eligibility = eligibility.run_record(run)
    if not record_eligibility["schema_current"]:
        raise CliError("WF_RECORD_INVALID", {
            "reason": "unsupported run schema_version",
            "run": run_id, "record_schema": run.get("schema_version"),
            "current_schema": eligibility.RUN_SCHEMA_VERSION})
    if run.get("terminal") is not None:
        raise CliError("WF_BINDING_MISMATCH", {"reason": "run already terminal", "run": run_id})
    return {"kind": "run", "id": run_id}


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

    return blocked


def _task_scoped_input_problem(root, resolved):
    """落在 `.wf/tasks/` 下、但不是当前任务目录的读入目标 → 事实与出口。

    2026-12-10 dogfood：把 `review-notes.json` 写进 `.wf/tasks/<id>/`（少了目录 slug）
    时，入口把它当成"其他任务的路径"拒绝，AI 会去查归属而不是查自己写错了目录。
    这里把"不是本任务目录"作为可核事实直接说出来，并指向 `--out` 的回显路径。
    """
    task_id = _ACTIVE_TASK_ID
    if not task_id or not root or not resolved:
        return None
    root_real = os.path.realpath(root)
    target = os.path.realpath(resolved)
    tasks_root = os.path.join(root_real, ".wf", "tasks")
    if not (target == tasks_root or target.startswith(tasks_root + os.sep)):
        return None
    try:
        from . import tasks as tasks_mod
        current = tasks_mod.task_dir(root, task_id)
    except Exception:      # noqa: BLE001 — 解析不出当前任务目录时不扩大阻断
        current = None
    if not current:
        return None
    current_real = os.path.realpath(current)
    if target == current_real or target.startswith(current_real + os.sep):
        return None
    rel = lambda value: os.path.relpath(value, root_real).replace(os.sep, "/")
    return {"path": rel(target), "current_task_dir": rel(current_real),
            "exits": ["用该命令 `--out` 回显的 `facts.path`（裸文件名先草稿区、再任务目录）",
                      "或改用绝对路径指向当前任务目录内的文件"]}


def resolve_input_path(path):
    """读入用的相对路径解析（2026-12-04 盲审 F2）：`.wf/` 开头按项目根，其余按 CWD。

    写端（`--out`）已经按「`.wf/` 前缀是项目根」落盘；读端如果仍按 CWD，就在非项目根的
    目录里读不回机制自己刚写出的文件（`session-flow` 明确支持其他 cwd 用脚本绝对路径）。
    项目根以本次进程的上下文为准；解析结果不存在而 CWD 下的同名文件存在时沿用旧行为，
    读不到时报出的仍是项目根口径的路径，便于一眼看出该写在哪。

    解析出结果后再过一道任务目录守卫：落在 `.wf/tasks/` 下却不是当前任务目录时直接拒绝，
    不让它变成"其他任务的路径"这种误导性结论。
    """
    resolved = _resolve_input_path(path)
    problem = _task_scoped_input_problem(_ACTIVE_ROOT or os.environ.get("WF_PROJECT_ROOT"),
                                         resolved)
    if problem:
        raise CliError("WF_PATH_INVALID",
                       dict(problem, reason="input path is under .wf/tasks but not the current task directory"),
                       next_="按出口改用当前任务目录内的路径")
    return resolved


def _resolve_input_path(path):
    if not path or os.path.isabs(path):
        return path
    root = _ACTIVE_ROOT or os.environ.get("WF_PROJECT_ROOT")
    # 裸文件名先草稿区、再任务目录、再 cwd：与 `--out` 的落点同一规则。
    # 带目录的相对路径仍按 cwd/`.wf/` 规则。
    if (os.path.normpath(path).split(os.sep)[0] != ".wf"
            and os.sep not in path and "/" not in path):
        task_id = _ACTIVE_TASK_ID
        if task_id and root:
            try:
                from . import tasks as tasks_mod
                for directory in (tasks_mod.drafts_dir(root, task_id),
                                  tasks_mod.task_dir(root, task_id)):
                    candidate = os.path.join(directory, path) if directory else None
                    if candidate and os.path.exists(candidate):
                        return candidate
            except Exception:
                pass
        return path
    if os.path.normpath(path).split(os.sep)[0] != ".wf":
        return path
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
                                 "object_digest": "按决定语义填写（run advance/terminate 的实例绑定用 `run:<本实例 id>`；"
                                                 "task-approve 必填：用 `--draft --out` 预填；"
                                                 "缺/不等即 WF_APPROVAL_MISSING。"
                                                 "archive 必填：finish 条目取 `archive --draft` 预填的"
                                                 " Check/内容绑定摘要，缺/空/不符即 WF_PREVIEW_STALE；"
                                                 "commit 授权条目的摘要由各自草稿预填或按语义留空；"
                                                 "stop 同样要求字段存在（commit 条目取 `stop --draft` 预填摘要））"},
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
                          "archive 的 finish 条目与 stop 的 commit 条目取对应 --draft 预填摘要；"
                          "只有不消费摘要的条目才可留空"]})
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
        # `source`/`quote` 是可选留痕；照抄草稿里的 TODO 占位不构成错误，直接按未提供处理。
        for optional_key in ("source", "quote"):
            if "TODO" in str(item.get(optional_key) or ""):
                item.pop(optional_key, None)
        decisions.append(item)
    return decisions




def _decisions_from_draft(path, quote, task_id=None, source=None):
    """按 `--draft` 的条目生成决定：at 取当前、reason 取 `--quote`/已填 reason；
    `--source` 可选，只作来源留痕。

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
            "hint": "按 `--draft --out` 回显的 facts.path 取草稿确切落点；`--out` 的裸文件名落任务目录、"
                    "带目录的相对路径按 cwd（`.wf/` 前缀按项目根）；`--from-draft` 在任务上下文同样"
                    "裸文件名先草稿区、再任务目录、再 cwd，带目录按 cwd——以 facts.path 为准"})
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
    out = []
    for item in data:
        if not isinstance(item, dict):
            raise CliError("WF_RECORD_INVALID", {"reason": "draft entry must be an object",
                                                 "entry": item})
        copy = dict(item)
        copy["at"] = records.now_str()
        if source:
            copy["source"] = str(source)
        else:
            copy.pop("source", None)
        draft_reason = str(copy.get("reason") or "").strip()
        reason = str(quote or "").strip()
        if not reason:
            reason = draft_reason if draft_reason and "TODO" not in draft_reason else "按草稿确认"
        copy["reason"] = reason
        # 不再静默改写：把占位句换成 `finish <id>` 等于替人写了一句零信息的话，
        # 校验层随后也会拒（占位句必须由人替换）。
        if "TODO" in str(copy.get("subject") or ""):
            raise CliError("WF_RECORD_INVALID",
                           {"reason": "decision subject still carries a draft placeholder (TODO)",
                            "subject": str(copy.get("subject"))[:200],
                            "exits": ["把 subject 里的 `TODO（人写：…）` 换成人的真实表述后重试"]})
        out.append(copy)
    return _validate_decisions(out, require_human=True)

def _irreversible_projection(root, task):
    """收工预览/草稿上的**审查独立性提示**（K6 不可逆确认已退役）。

    K6 第 2/5 类（删除 / 仓库级规则文件）的第二份确认已于 2026-12-13 人裁退役：提交授权
    （归档为 `finish.commit_contents`，stop/放弃为 commit 条目的 `subject`）覆盖每个路径即可，
    未被覆盖的路径由归档守卫报 `WF_WIP_UNRESOLVED`。规则文件的 `repo_rules` 确认也于同日**彻底退役**（动作/记录/清单/
    预览投影全部删除）。因此这里不再产出 `missing_authorizations`/`deleted_paths` 等承诺门禁的
    投影。

    保留下来的只有"本轮审查独立性"这条**人判提示**：人数/同名靠人自觉（2026-12-08 人裁），
    但收工预览上必须看得见。投影失败不阻断预览。
    """
    payload = {}
    try:
        from . import review as _review_mod

        _result = ((task.get("reviews") or {}).get("result") or {})
        _facts = (_result.get("facts") or {})
        if _result.get("verdict") in ("pass", "fail"):
            _items = list(_facts.get("advisory") or [])
            if _items:
                payload["review_advisory"] = {
                    "items": _items,
                    "note": "本轮审查的独立性提示：是否另开独立 reviewer 会话再核一遍由人把握（同一 CLI 新会话即可）",
                }
    except Exception:   # noqa: BLE001 — 投影失败不阻断预览
        pass
    return payload


def _stop_requires_explicit_task(entry, explicit_task):
    """只读入口（`--draft`/`--preview`）的显式对象要求（R3，唯一实现）。

    读命令可以只读，但不能**替人猜对象**：旧 `session-bindings` 只作历史提示，不再补默认
    对象。缺 `--task` 时给用法错误与可执行出口（`status` 列活动任务 → 带 `--task` 重跑）。
    """
    if explicit_task:
        return
    raise CliError("WF_USAGE_INVALID", {
        "reason": f"{entry} requires an explicit --task <id>",
        "exits": ["用 `wf status` 列活动任务，带 `--task <id>` 重跑",
                  "对象由命令行给出：不推断默认对象"]},
        next_="对象由命令行给出：带 `--task <id>` 重跑")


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
        # R3（2026-12-11）：只读草稿同样不替人选对象——旧 binding 不再补默认对象。
        _stop_requires_explicit_task("stop --draft", explicit_task)
        object_ref = {"kind": "task", "id": explicit_task}
        from . import tasks as _tasks_mod

        task = _tasks_mod.load_task(ctx.root, object_ref.get("id"))
        if task is None:
            raise CliError("WF_RECORD_INVALID", {"missing_task": object_ref.get("id")})
        # 与 stop 的提交归属门禁同口径，列本任务未提交交付及本任务回执路径。
        from . import scope as _scope_mod

        try:
            _classified = _scope_mod.classify_candidates(
                ctx.root, task, receipts=_tasks_mod.task_receipts(ctx.root))
        except Exception as exc:  # noqa: BLE001 — 分类失败不得静默退回全量（设计稿 §1.5）
            raise CliError("WF_SCOPE_UNRESOLVED", {
                "reason": "draft classification failed; refusing to prefill the unfiltered set",
                "error": str(exc)[:300],
                "exits": ["先修复工作区/记录后重取草稿"]})
        buckets = _classified["buckets"]
        dirty = set(_scope_mod.uncommitted_paths(ctx.root))
        pending = sorted(dirty & set(buckets["e"]))
        commit_contents = _tasks_mod.delivery_blob_ids(ctx.root, dirty & (set(buckets["e"]) | set(buckets["a"])))
        entry = {"source": "TODO human:<来源>", "at": records.now_str(),
                 "subject": pending or [],   # 形状与 stop 契约一致：路径数组（不是自由文本）
                 "object_digest": "", "choice": "TODO（人选一个：commit|keep|reverse|transfer）",
                 "reason": "TODO（人填写：为什么这样处置）"}
        draft = [entry]
        if commit_contents:
            # 每条决定只按自身 choice+subject 解释：提交路径填 commit 条目、保留路径填 keep 条目。
            draft.extend(_tasks_mod.delivery_grant_draft("session.stop", explicit_task, commit_contents))
        if pending:
            draft.append({"source": "TODO human:<来源>", "at": records.now_str(),
                          "subject": [], "object_digest": "",
                          "choice": "keep",
                          "reason": "TODO（要保留哪些路径；不保留就删掉本条目）"})
        out = args.value("--out")
        written = None
        if out:
            written = _tasks_mod.write_draft_checked(
                ctx, task.get("id"), out, draft, force=args.flag("--force"))
        facts = {"draft": draft, "commit_contents": commit_contents,
                 "note": "草稿只读；逐路径选择 commit 条目，保留其 subject 与 object_digest；"
                         "keep 条目的 subject 是保留子集；reverse/transfer 用单条整任务去向且不混用；"
                         "照抄 TODO 会被预检拒绝，无关条目可删掉",
}
        if written:
            facts["path"] = written
            facts["written"] = written
            next_ = f"草稿已写到 {written}；按人的明确答复填写后，去掉 --draft 重跑"
        else:
            next_ = "草稿只打印不落盘；人确认后把内容写成决定文件，去掉 --draft 重跑；要直接落盘用 --out <路径>"
        _pending_op = _tasks_mod.pending_operation_projection(ctx.root, task)
        if _pending_op and _pending_op.get("operation") == "spec.update":
            facts["pending_spec_update"] = _pending_op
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

        # R3：只读预览也不再从旧 binding 推断对象（与 `--draft` 同一口径）。
        _stop_requires_explicit_task("stop --preview", explicit_task)
        object_ref = {"kind": "task", "id": explicit_task}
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
        _pending_op = tasks_mod.pending_operation_projection(ctx.root, task)
        if _pending_op and _pending_op.get("operation") == "spec.update":
            facts["pending_spec_update"] = _pending_op
            return ok(facts=facts,
                      position=codes.position(scope="task", phase=task.get("phase"),
                                              task_id=task.get("id")),
                      next_="按预览结果选定处置后写决定文件，去掉 --preview 重跑")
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

    # 诊断口径：只报告活配置的结构问题；不作为普通任务的决策默认值。
    _, config_problems = config.load_project_config(ctx.root, allow_missing=True)
    config_diagnostic = config.diagnostic(config_problems) or {}
    config_recovery = config_diagnostic.get("recovery")
    entries = []
    _pending_spec = []
    _effective_config = None
    run_of = {}
    unreadable_runs = []
    run_records = []
    for record, path in runs_mod.iter_runs(ctx.root):
        if not isinstance(record, dict):
            unreadable_runs.append(os.path.relpath(path, str(ctx.root)).replace(os.sep, "/"))
            continue
        run_records.append(record)
    for _path, task in tasks_mod.iter_tasks(ctx.root):
        if not isinstance(task, dict) or not eligibility.task_record(task)["recommendable"]:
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
        if tasks_mod.dependency_blockers(ctx.root, task):
            blockers.append("WF_DEPENDENCY_UNMET")
        if task.get("kind") == "ordinary":
            if _effective_config is None:
                _effective_config = tasks_mod.effective_baseline_config(ctx.root)
            if config_recovery or not _effective_config.get("effective"):
                blockers.append("WF_CAPABILITY_UNAVAILABLE")
        # 「进行中且未暂停」不是可接续对象：它仍被原会话推进（设计稿 §5.6）
        if task.get("status") == "in_progress" and not (task.get("paused") or task.get("suspended")):
            blockers.append("in_progress")
        # 2026-12-04 盲审（r46 P3）：暂停是**人的休息决定**，设计稿 §5.6 明写“暂停任务不参与
        # 就绪选择”——不能让新会话按 ready 把被人搁置的活捡起来。
        if task.get("paused") or task.get("suspended"):
            blockers.append("paused")
        _pending_op = tasks_mod.pending_operation_projection(ctx.root, task)
        if _pending_op and _pending_op.get("record_problem"):
            blockers.append("WF_RECORD_INVALID")
        if _pending_op and _pending_op.get("operation") == "spec.update":
            blockers.append("WF_ACTION_INCOMPLETE")
            _pending_next = tasks_mod.pending_operation_next(task, _pending_op)
            _pending_spec.append((task, _pending_op, _pending_next))

        entry = {
            "id": task.get("id"),
            "title": task.get("title"),
            "status": task.get("status"),
            "phase": task.get("phase"),
            "created_at": task.get("created_at"),
            "eligible": not any(str(item).startswith("WF_") for item in blockers),
            "ready": not blockers,
            "blockers": blockers,
        }
        if _pending_op:
            if _pending_op.get("operation") == "spec.update":
                entry["pending_spec_update"] = _pending_op
            else:
                entry["pending_operation"] = _pending_op
        entries.append(entry)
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
        if not record.get("terminal"):
            if _effective_config is None:
                _effective_config = tasks_mod.effective_baseline_config(ctx.root)
            if not _effective_config.get("effective") \
                    and runs_mod.next_task_requires_effective_config(ctx, record):
                blockers_for_run.append("WF_CAPABILITY_UNAVAILABLE")
        # 游标任务终态已落、记录组未入库：`run advance` 会被拒（可续做），
        # 就绪视图不能把它报成可接续（P02 的 ready 面）。
        _cursor_task = (record.get("cursor") or {}).get("task_id")
        if _cursor_task:
            try:
                _cursor_record = tasks_mod.load_task(ctx.root, _cursor_task)
                if not isinstance(_cursor_record, dict):
                    # 缺失的游标任务不是"没有待提交记录"，而是无法证明就绪：
                    # 不能把读不出的事实折成空结果（0.0.79 复现的 J03 同类）。
                    blockers_for_run.append("cursor_task_missing")
                _cursor_settlement = tasks_mod.settlement_facts(ctx.root, _cursor_record or {})
            except Exception:      # noqa: BLE001 — 读不出即不可核实，不当作无问题
                _cursor_settlement = {}
                if "record_unverifiable" not in blockers_for_run:
                    blockers_for_run.append("record_unverifiable")
            if _cursor_settlement.get("pending_record"):
                blockers_for_run.append("record_pending")
            elif _cursor_settlement.get("unverifiable"):
                blockers_for_run.append("record_unverifiable")
            # 游标只指一个任务；实例的持久化完成条件覆盖全部已归档子任务（含被替换的旧任务）。
            try:
                from . import runs as _runs_mod
                _child_records = _runs_mod.pending_task_records(ctx, record)
            except Exception:      # noqa: BLE001 — 只读投影失败不新增阻断
                _child_records = []
            if any(item.get("state") == "pending" for item in _child_records) \
                    and "record_pending" not in blockers_for_run:
                blockers_for_run.append("record_pending")
            if any(item.get("state") == "unverifiable" for item in _child_records) \
                    and "record_unverifiable" not in blockers_for_run:
                blockers_for_run.append("record_unverifiable")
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
    # 只有唯一在途任务时才能点名；多个时只给候选清单（读命令不替调用者挑对象）。
    _in_progress = [(item.get("id"), item.get("phase")) for item in entries
                    if item.get("status") == "in_progress"]
    suggested_phase = _in_progress[0] if len(_in_progress) == 1 else None
    suggested_approval = next((item.get("id") for item in entries
                               if (item.get("status") == "not_started"
                                   or (item.get("status") == "in_progress"
                                       and item.get("phase") == "plan"))
                               and set(item.get("blockers") or []) == {"WF_APPROVAL_MISSING"}), None)
    from . import runs as runs_mod

    _blocked_tasks = [item for item in entries if item.get("blockers")]
    _blocked_runs = [item for item in run_candidates if item.get("blockers")]
    _maint = _maintenance_view_facts(ctx.root)
    facts = {"tasks": entries, "suggested": suggested,
             "run_candidates": run_candidates, "suggested_run": suggested_run,
             "runs": groups,
             # 未闭合的归档记录组：它们**不是**活动任务（不得当成就绪对象），但必须能被
             # 正常恢复路径发现（0.0.76 复现的 F05）。只列事实，不阻断新任务。
             "pending_records": tasks_mod.pending_record_tasks(ctx.root),
             # 实例记录组同理（H04）：终态实例的未提交记录必须能被新会话发现。
             "pending_instances": runs_mod.pending_record_runs(ctx),
             "maintenance": _maint}
    if config_diagnostic:
        facts["project_config"] = config_diagnostic
    warnings = []
    if unreadable_runs:
        warnings.append({"area": "runs", "unreadable": unreadable_runs})
    _pending_next = pending_records_next(facts.get("pending_records"), facts.get("pending_instances"))
    if _maint.get("blocks_writes"):
        _next_text = _maintenance_view_next(_maint)
    elif _pending_spec:
        _next_text = (_pending_spec[0][2] + (
            f"（另有 {len(_pending_spec) - 1} 个未完成规范更新任务）"
            if len(_pending_spec) > 1 else ""))
    elif suggested:
        _next_text = f"直接带 `--task {suggested}` 接着推进该对象（不需要先 bind）"
    elif suggested_run:
        _next_text = f"直接带 `--run {suggested_run}` 接续在途实例（不需要先 bind）"
    elif suggested_phase:
        _next_text = (f"在途对象只有 {suggested_phase[0]}（{suggested_phase[1]}）：按它的 "
                      f"`status --task {suggested_phase[0]}` 推进")
    elif suggested_approval:
        _next_text = f"待批准的规划：`task-approve --task {suggested_approval}`（人批后 `task-start`）"
    elif _pending_next:
        _next_text = _pending_next
    elif _blocked_tasks:
        _first = _blocked_tasks[0]
        _next_text = (f"候选 `{_first.get('id')}` 当前被 {', '.join(_first.get('blockers') or [])} "
                      f"阻断：先 `status --task {_first.get('id')}` 核对待核事实，按对应出口处理后再推进")
    elif _blocked_runs:
        _first = _blocked_runs[0]
        _next_text = (f"候选实例 `{_first.get('id')}` 当前被 {', '.join(_first.get('blockers') or [])} "
                      f"阻断：先 `status --run {_first.get('id')}` 核对待核事实，按对应出口处理后再推进")
    else:
        _next_text = (config_recovery
                      or "当前没有可直接接续的对象：用 `task-new` 建新对象（或 `definition validate` 后 `run create` 开实例）")
    return ok(facts=facts, position=codes.position(scope="session"), next_=_next_text, warnings=warnings)

def _files_arg_entries(files_arg):
    """多值路径的唯一切分：逗号/分号/换行，空格属于路径本身（唯一实现）。"""
    return [item.strip() for item in re.split(r"[,;\n]+", files_arg or "") if item.strip()]


def _cmd_spec_batch(ctx, args, files_arg, spec_mod):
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
    # 输出预算/提示口径：spec_output_codepoints 只影响一次读取的输出预算，不是门禁默认值。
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
        if meta["problems"]:
            warnings.append({"path": item["path"], "note": "metadata not parseable",
                             "problems": meta["problems"]})
        entries.append(entry)
    next_text = "按正文执行；Check 期会按策展清单与 spec 哈希核对版本"
    if batch["truncated"]:
        next_text = ("预算已满：其余文件只有索引/短提醒；依赖前用 `spec --file <path>` "
                     "逐个读全，或缩小本次策展范围")
    payload = ok(
        facts={"files": entries, "budget": budget,
               "total_codepoints": batch["total_codepoints"],
               "over_budget": batch["over_budget"],
               "truncated": batch["truncated"], "loaded": batch["loaded"]},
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
    # 只读读取不要求会话身份：没有 `--task`/信封时仍应返回正文。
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
                          "只为读正文时用 `spec --file <路径>`（不需要 --task）"],
            })
        paths = tasks_mod.approved_touch_paths(task) or []
        matched, unparsed = spec_mod.match(ctx.root, paths)
        # 不可解析条目**一律回显**（2026-12-08 盲审 P2）：此前这里拿"规则文件路径"去比
        # 触碰面（方向反了——规则与任务是通过规则声明的 `paths` 关联的），于是元数据坏掉的
        # 规则被静默丢掉、`--matched` 报"本任务无相关规则"，规则就此不参与策展/覆盖/读取。
        # 现在：全部列为 facts.unparsed 并提示先修；不阻断已匹配规则的正文输出（那些是另一批文件）。
        blocking_unparsed = [item for item in unparsed
                             if item.get("kind") == "metadata" and item.get("matches")]
        if blocking_unparsed:
            raise CliError("WF_SPEC_INCOMPLETE", {
                "reason": "有 spec 条目元数据不可解析，或路径错误命中本任务：无法判断/读取它们",
                "unparsed": blocking_unparsed,
                "matched": matched,
                "exits": ["按 `.wf/templates/spec/rule.md` 修好这些文件的 frontmatter 后重跑 `spec --matched`",
                          "`author` 只接受 `human|ai`（不是 `human:<来源>`）；`verified_at` 用 ISO 时间"],
            }, next_="修 frontmatter 后重跑；这些规则现在既不能策展也不能被读全")
        if not matched:
            # 与 task-flow 同一口径：只有"含通配段且无具体命中"时推迟到 Check（`deferred=wildcard`），
            # 不记 `none`、不阻断；具体路径全部无命中才是"无相关规则"（可 `task-curate --none`）。
            wildcard_only = bool(paths) and all(any(ch in str(item) for ch in "*?[") for item in paths)
            if wildcard_only:
                return ok(facts={"matched": [], "unparsed": unparsed, "deferred": "wildcard",
                                 "task": task_id, "touch_paths": paths},
                          next_="通配触碰面暂无可核规则：按实际交付路径在 Check 时判定；"
                                "现在不需要 `task-curate --none`")
            # 无通配段且无命中 = "本任务没有相关规则"：开工入口会自动记 `curation_declared_none`
            # （2026-11-30 人裁 A），这里不阻断、也不要求先跑 `task-curate --none`
            # （2026-12-08 盲走：此前 `spec --matched` 与速查表/开工口径三处不一致）。
            return ok(facts={"matched": [], "unparsed": unparsed, "deferred": "no-match",
                             "task": task_id, "touch_paths": paths,
                             "note": "触碰面无通配段且无命中：开工/Check 会按同一判据自动登记 none，"
                                     "不需要额外的 task-curate --none"},
                      next_="直接开工；需要自证无相关规则时再 `task-curate --none --purpose <依据>`")
        # `spec.match` 返回的是规则对象（含 metadata/排序键），批量读取只接受路径字符串。
        # 无关条目的路径错误只作 facts.unparsed 回显，不阻断本任务。
        payload = _cmd_spec_batch(ctx, args, [item["path"] for item in matched], spec_mod)
        if unparsed:
            payload.setdefault("facts", {})["unparsed"] = unparsed
            payload["next"] = (payload.get("next") or "") + "；另有无关 spec 路径错误见 facts.unparsed"
        return payload
    if files_arg:
        return _cmd_spec_batch(ctx, args, files_arg, spec_mod)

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
    # 输出预算/提示口径：spec_output_codepoints 只影响一次读取的输出预算，不是门禁默认值。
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
            "content": loaded["text"],
        },
        position=codes.position(scope="session"),
        next_="按正文执行；Check 期会按策展清单与 spec 哈希核对版本",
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
    "definition": ("validate",),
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
            raise CliError("WF_USAGE_INVALID", {"reason": f"review-{kind} requires --task <id>"})
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        # 2026-12-05（写权降级批 1）：写轮次/判定记录的入口必须核会话绑定。
        # 门禁放在**命令入口**（与 `cmd_task_check` 同层），不放域函数：`review.decide`
        # 之类的域函数只算判定，直接调用它的场景不该被要求完整会话事实。
        # `context` 只写项目树外暂存材料，不写项目记录，故只核路径边界。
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
                                          reset=args.flag("--reset"), as_value=args.value("--as"))
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        if kind == "import":
            # 2026-11-07：--round/--slot/--report 全部可省（身份取文件名，轮次取当前轮）
            round_no = args.value("--round")
            try:
                return review_mod.import_report(ctx, task, int(round_no) if round_no else None,
                                                None, None,
                                                as_value=args.value("--as"),
                                                )
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        round_no = args.value("--round")
        draft = args.value("--main-review-draft")
        if draft:
            try:
                facts = review_mod.main_review_draft(ctx, task, int(round_no) if round_no else None,
                                                     draft)
                return codes.result(
                    "WF_OK",
                    object={"id": task.get("id"), "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                    next_="最小复核：填 verdict 与每条 blocking 的 check/basis，再用 --main-review <同一文件> 重跑",
                    facts=facts,
                )
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        plan_draft = args.value("--plan-draft")
        if plan_draft:
            # 五轮审查 b5 尾项：处置数组只读骨架——当前轮未关闭 blocking 逐条占位，
            # decision=TODO 占位照抄会被 dispositions 校验拒（取值域由 disposition_choices 生成）
            from . import review as _review_mod

            _open = _review_mod.open_findings(ctx, task)["blocking"]
            skeleton = [{"finding_id": item.get("id"),
                         "decision": "TODO（" + _DISPOSITION_DOMAIN + "——只有 resolved/invalid 关闭）",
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
        waiver_draft = args.value("--waiver-draft")
        if waiver_draft:
            try:
                facts = review_mod.waiver_draft(
                    ctx, task, int(round_no) if round_no else None, waiver_draft,
                    force=args.flag("--force"))
                return codes.result(
                    "WF_OK",
                    object={"id": task.get("id"), "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"),
                                             task_id=task.get("id")),
                    next_=("豁免骨架已写到 facts.path：由人确认并填写 by/at/quote/source 后，"
                           f"用 `review-decide --task {task.get('id')} --round {facts.get('round')} "
                           "--unavailable <声明> --waiver <该文件>` 提交"),
                    facts=facts,
                )
            except review_mod.ReviewError as exc:
                raise CliError(exc.code, exc.facts)
        try:
            return review_mod.decide(ctx, task, int(round_no) if round_no else None,
                                     resolve_input_path(args.value("--plan")), args.value("--unavailable"),
                                     register_only=args.flag("--register-only"),
                                     gap_acceptance_path=resolve_input_path(args.value("--gap-acceptance")),
                                     main_review_path=resolve_input_path(args.value("--main-review")),
                                     form_tolerant=True,
                                     waiver_path=resolve_input_path(args.value("--waiver")))
        except review_mod.ReviewError as exc:
            raise CliError(exc.code, exc.facts)

    return handler


# 帮助里的取值域由 `decisions.DOMAINS` 生成（唯一登记处）：dogfood 里 `approve-light`/
# `mechanical` 的残留就是帮助与登记域各写一份造成的。
PLAN_APPROVAL_CHOICES = "|".join(decisions_mod.DOMAINS["plan_approval"])
MECHANICAL_REVISION_CHOICES = "|".join(decisions_mod.DOMAINS["mechanical_revision"])

COMMAND_HELP = {
    "task-new": {
        "purpose": "建任务（ordinary/initialize/bootstrap）；返回新 id，后续写命令带 --task（对象只由命令行给出，没有绑定/默认对象）",
        "args": {"--kind": "ordinary|initialize|bootstrap（必填）", "--title": "标题（必填）",
                 "--template": "任务模板目录（缺省 `.wf/templates/task`；自定义目录时显式传）",
                 "--request-id": "可选：显式请求 id。**创建中断后重跑同一条命令**（带或不带该参数）都按内容身份命中未结案意图、续做同一任务（facts.resumed）；"
                                "两者只在「已经建成之后」分叉：带同一 --request-id 重跑幂等返回同一任务，不带的裸调用是人的新请求、会新建第二份（不按标题判重；同名在途任务只回显 same_title_in_flight）"},
        "example": "wf.py task-new --kind \"ordinary\" --title \"补边界用例\" --json",
    },
    "task-approve": {
        "purpose": "记录人的规划批准（含复杂度与 TDD 的人工确认）",
        "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--decision": "决定文件（必填，JSON 数组）",
                 "--draft": "只读生成批准决定草稿：先按正式入口同判据预检 PRD，问题逐项给 facts.repairs（where/got/expect/fix），修完再请人批准（模板/plan 块/占位/"
                            "touch_paths，不合格拒绝并给问题清单），通过后 object_digest 预填当前 PRD 摘要；"
                            "**机读块的验证项**：argv 用 {kind:argv, argv:[...]}；需要人判断的用 "
                            "{kind:manual, criterion:'人看什么算通过'}——criterion 在 invocation 内（不是条目顶层）；"
                            "复杂提议时 facts.complex_artifacts 是 design/implement 的逐项问题清单"
                            "（空数组 = 无问题，不是产物清单）；"
                            "加 --out 直接落盘，供 --from-draft 转录。TODO 占位须人替换。草稿只含批准条目"
                            "（已有批准时附机械修订）；同批 replan 需按 inputs 自行补一条，草稿不默认生成"
                            "（避免普通重批被误当回 Plan）",
                 "--complexity": "人把入口提议改成另一级时用：`--draft` 时按该级生成产物骨架；与 `--approve` 同给时直接记成人选定的分级（`confirmed_source=decision`）。取值 light|complex（"
                                 "缺省取入口提议）",
                 "--from-draft": "读取 --draft 保存的 JSON，按 approve 条目转录成决定"
                                 "（at 取当前、reason 取已填 reason 或可选的 --quote）；有 plan-q 时用 --plan-answers 批量作答"
                                 "（与 --from-draft 同用即可，不需要另写 --decision 数组）",
                 "--quote": "可选：与 --from-draft 同用的人的原话（草稿里的 TODO reason/source 由它填；"
                            "不写时使用草稿已填 reason 或默认确认语）",
                 "--source": "可选：与 --from-draft 同用的来源留痕（不写不阻断；内容身份由摘要绑定）",
                 "--plan-answers": "plan-q 批量作答文件：{prd_digest: <值就是 --draft 回显的 object_digest（同一串 sha256）>, "
                                   "plan-q-1: {choice, reason}, ...}；空 choice 拒绝；摘要与当前 PRD 不符拒绝"
                                   "（防旧答案填新问题）；无需提供 --source；仍需 --decision/--from-draft 提供批准条目"
                                   "（有未答 plan-q 时直接批准会被拒）",
                 "--normalize-equivalent": "只读核对可证明的规范化等价（行尾/PRD 机读块 JSON 空白与键序/"
                                           "implement 进度勾选）；成立则衔接版本、不需要决定文件；"
                                           "范围未变时保留批准身份与旧快照，旧 Check 不因格式修订失效；"
                                           "不可证明时拒绝，走机械修订（人签）或重批",
                 "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））",
                 "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）"},
        "inputs": {"decision[]": {"source": "人答复来源（必填）", "at": "时间（必填）",
                                  "subject": "人读的线索，**必须含任务 id**：摘要只绑内容，"
                                             "两份字节相同的 PRD 靠它区分任务（次级绑定，不是替代摘要）",
                                  "artifacts": "**必填**：`{路径: 摘要}`，草稿按当时适用的产物预填"
                                               "（light 只有 prd；complex 含 design/implement）。核当前值且必须覆盖当前产物集——"
                                               "产物被改、被删或**新增**都算没看过，一律拒；"
                                               "缺 artifacts 或旧 schema 决定重导被拒时，按 `expected_artifacts` 补即可",
                                  "plan.contract_changes": "可选：声明本次改变对外契约（要求 plan.complexity=complex；自动模式下这是声明载体）",
                                  "plan.review_environment": "复杂任务可选：人确认的**审查** CLI 可用名单（不是实施 CLI）；review-launch 核对本次声明的 reviewer CLI 是否在名单里，不在只给 warning，不阻断发起。人数与独立性靠人自觉（只作 advisory），不是完成条件",
                                  "resolutions": "可选：与批准同批提交的未核实项处置数组（形状同 task-replan；机械修订决定不接受）；入口复用 verify resolve 的同一判据",
                                  "object_digest": "当前 PRD 的 sha256（**必填**：缺或不等即 "
                                                   "WF_APPROVAL_MISSING 并回显 expected_prd_digest。"
                                                   "用 `--draft --out <文件>` 预填；`--from-draft` 转录，"
                                                   "不要按批准时刻现算——人看 A、批准 B 会被这条拦住）",
                                  "choice": f"批准：{PLAN_APPROVAL_CHOICES}；"
                                            f"机械修订：{MECHANICAL_REVISION_CHOICES}（必填）",
                                  "plan-q 答复": "PRD 里每个 plan-q-<n> 要一条 subject 含该编号的答复；"
                                               "识别靠 subject 编号，答复项的 choice 任写"
                                               "（未知 choice 校验不作用于 plan-q 答复项）",
                                  "reason": "理由（必填）",
                                  "同批 replan（非 plan 阶段）": "人明确要求改方案时，同一决定文件可再含一条 "
                                                               "choice=replan（subject 含任务 id、object_digest 绑当前规划版本或 PRD 摘要）；"
                                                               "入口先失效旧批准再批准新规划，单独 task-replan 开关签不是必需。"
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
    "task-start": {"purpose": "开工（需要已批准规划；写入范围不是前置）",
                   "args": {"--task": "任务 id（必填；对象只由命令行给出）",
                            "--workspace-exclusion": "外来改动排除声明文件：数组元素 {choice: \"排除外来改动\", paths: [具体路径], by: \"human:<来源>\", at, quote, source: \"user-declared\", owner_task?, action?}（人确认不属于本任务；按记录时摘要绑定、内容一变即失效；`owner_task` 绑定他任务归属证据——该任务仍在进行且批准面覆盖时内容变化只作提示，`action: \"release\"` 撤回排除）"},
                   "example": "wf.py task-start --task \"<id>\" --json"},
    "task-check": {
        "purpose": "按批准验证实际执行并写 check 结果（复杂任务要双轴内部审查文件；轻量任务可内联一句或省略）",
        "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--review-notes": "双轴内部审查结论 JSON（**复杂任务必填**：复杂/行为变更的双轴仍是固定步骤；推荐先 `--prepare` 取证再写，也可单段调用前写好；结论与 basis 必须由实施者填写，验证退出码/外部 review 报告不自动推导）。路径：绝对路径；裸文件名先草稿区、再任务目录、再 cwd；带目录的相对路径按 cwd（`.wf/` 前缀按项目根）。以 `--review-notes-draft --out` 回显的 `facts.path` 为准。TDD 开启且 `tdd_applicability=code` 时，同一文件顶层还要写 `tdd_evidence`（形状见 inputs；`--review-notes-draft` 骨架在适用时已含该块）",
                 "--self-review": "轻量任务的内部双轴自评（可选；与 `--review-notes` 互斥，复杂任务不接受）：一句结论同时作为两轴 pass 的依据并绑定本次 Check 锚点；不写则记 `not_required` 事实，不阻断 Check",
                 "--review-notes-draft": "只读生成双轴审查结论骨架（TDD 适用时含 `tdd_evidence` 块并回显 `tdd_required`；"
                                        "打印目标路径与 TODO；加 --out 可直接落盘；与 --workspace-exclusion 同用，"
                                        "锚点按排除后的分类）",
                 "--prepare": "两段式准备：只跑批准验证（argv）并保存证据（不要求 notes）；复杂任务推荐先执行它取得证据，再由实施者写双轴 notes 后 --finalize 复用，"
                              "同一锚点/内容下不重跑。复用只覆盖锚点已声明的输入/内容；未在 input_refs 声明的"
                              "fixture、测试配置或解释器环境变化不会被发现——先声明进验证输入，或变更后重新 --prepare",
                 "--finalize": "用 --prepare 保存的验证结果定稿；要求 --review-notes；锚点/内容变化即 WF_CHECK_STALE（单段自审先行仍可直接 task-check --review-notes）",
                 "--reuse": "已有成果复用声明文件 {paths, reason, by}：路径须在批准触碰面内且当前存在；"
                            "记录摘要后由 work-satisfied 核，Check 仍按验收/验证逐条核",
                 "--post-pass-adoption": "审查通过后采纳建议的一次修订声明文件 {round, finding_ids, basis}："
                                         "**只在定稿那一步消费**（一次 Check 或 `--finalize`；采纳要绑定新 Check 的锚点，"
                                         "`--prepare` 提交会被 WF_USAGE_INVALID 拒并指回定稿）；"
                                         "只覆盖该轮**已判定 pass** 且 severity=suggestion 的建议（blocking 走正常关闭路径）；"
                                         "`passed_check_id` 由入口从该轮结论取、`check_id` 取本次新 Check；"
                                         "同一轮可多次采纳：每次改完重跑 Check 并记一条，不必为此开新一轮（超出建议范围仍要新轮）。"
                                         "可与 `--review-notes` 同批提交（复杂任务采纳后重跑 Check 仍需双轴 notes；文件只写 {round, finding_ids, basis}）",
                 "--out": "与 --review-notes-draft / --decision-draft 同用：把骨架写到该路径"
                          "（裸文件名按 `.wf/.runtime/drafts/<task-id>/`；带目录的相对路径按 cwd；`.wf/` 前缀按项目根；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））；"
                          "默认不覆盖已有文件。不给则只打印。写的是输入骨架，不产生判定字段",
                 "--force": "与 --out 同用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）",
                 "--decision-draft": "只读生成决定骨架：人工验证/直接验收项预填 plan_version/object_digest 与 content_digest"
                                     "（分项按 content_paths 取；与 --workspace-exclusion 同用，摘要按排除后的分类）；"
                                     "人工验证项声明了本地 input_refs 时同时预填 `inputs_digest`（按当前声明输入计算）；"
                                     "触及批准面的外部提交也给出 `commit`/`diff_digest` 与提交后通过的验证候选（`v:<id>`）。"
                                     "不落盘、不要求写入范围；与 --review-notes-draft 互斥",
                 "--decision": "可选：决定文件（数组，每条满足必填字段；`source`/`quote` 可选留痕）。"
                               "步骤动作结果和步骤内人判答复须带当前 `plan_version` 或批准决定的 `object_digest`，"
                               "非空绑定均须匹配。可从 `task-check --decision-draft` 的 facts 取当前 `plan_version`。"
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
                               "人工验证项声明了本地 `input_refs` 时，决定还须绑定 `inputs_digest`（`--decision-draft` 按当前声明输入预填）："
                               "声明输入变化或缺失后，旧决定不能重新证明通过；未声明本地输入时该字段为 null（不额外要求重复确认）。"
                               "失败次数由 Check 记录与 `--run-verification` 的运行事实自动统计，"
                               "--decision 不读取人工调试声明。",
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
                                  "plan_version": "status --task <id> --json 的 facts.task.plan_version（等价链归一后的值）",
                                  "content_digest": "status --task <id> --json 的 facts.delivery.content_digest；该项声明 content_paths 时取 item_content_digests[该项id]（分项摘要）"},
                       "acceptance-direct": {"choice": "passed|failed", "subject": "以整词含验收项 id",
                                             "object_digest": "规划批准的对象摘要",
                                             "plan_version": "status --task <id> --json 的 facts.task.plan_version（归一后的值）",
                                             "content_digest": "status --task <id> --json 的 facts.delivery.content_digest；该项声明 content_paths 时取 item_content_digests[该项id]（分项摘要）"}}},
        # 示例路径按进程 CWD（项目根）解析，结论文件按本命令的指引放在任务目录内——
        # 裸 `notes.json` 照抄必然读不到（2026-11-27 独立审查）：示例写成任务目录内的路径形状，
        # 确切路径以 `--review-notes-draft` 回显为准。
        "example": "wf.py task-check --task \"<id>\" --review-notes \".wf/tasks/<id>-<slug>/notes.json\" --json",
    },
    "task-knowledge": {"purpose": "记录知识处置（可判无更新）",
                       "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--decision": "no-update|updated",
                                "--no-update": "简写：等价于 --decision no-update",
                                "--changes": "updated 时的知识变更清单 JSON 数组。可省略：decision=updated 且任务已有 "
                                             "spec-update 的 knowledge_activity 时，入口从该活动事实派生（无需手抄，"
                                             "facts.changes_derived_from_activity=true）。提供时只接受 spec-update 形状 "
                                             "{operation,old_paths,new_paths}；{action,path} 形状明确拒绝",
                                "--changes-draft": "只读生成 changes 骨架（打印目标路径与 TODO；加 --out 直接落盘）",
                                "--out": "changes-draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））",
                                "--force": "changes-draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                       "inputs": {"--changes[]": {"operation": "add|update|merge|rename|delete|disable",
                                                  "old_paths/new_paths": "字符串数组（仓库相对）",
                                                  "reason": "变更理由"}},
                       "example": "wf.py task-knowledge --task \"<id>\" --decision \"updated\" --changes \"changes.json\" --json",
                       "changes_example": [{"operation": "update", "old_paths": [".wf/spec/guides/x.md"],
                                            "new_paths": [".wf/spec/guides/x.md"],
                                            "reason": "补充本轮新契约"}]},
    "stop": {"purpose": "收工：先 --preview 看逐路径归属，再按处置执行",
             "args": {"--decision": "决定文件（正式执行必填；--preview/--draft 可不带）",
                      "--preview": "只读预览（不写任何记录、不要求写入范围）",
                      "--draft": "按字面路径生成 commit 条目，预填绑定当前 Git 内容的 object_digest；"
                                 "加 --out 直接落盘。展示后内容变化时，重取草稿并重新取得授权",
                      "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                               "写文件只核路径边界与 --force（对象由显式 --task 给出））",
                      "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）",
                     "--task": "收工对象 id（必填）"},
             "inputs": {"decision[]": "每个 choice=commit 条目的 subject 与 object_digest 取自草稿，"
                                      "提交子集由人按路径选择条目并补来源和理由；"
                                      "choice=keep 条目的 subject 是**保留子集**（handoff.wip 记 keep 组）；顺序无关。"
                                      "单独 reverse/transfer 是整任务去向（记移交路径 + 承接方）；"
                                      "两组不得重叠或遗漏本次待处置路径；subject 是字面路径——真实文件名含 "
                                      "`[`/`*`/`?` 时按字面接受，只有真正的通配声明才拒；已有未处置 handoff.wip 时，"
                                      "任一条目显式 `replace_previous=true` 才允许覆盖上一次去向"},
             "example": "wf.py stop --decision \"stop.json\" --preview --json",
             "example_file": [
                 {"source": "human:chat", "at": "2026-11-21T02:00:00Z",
                  "subject": ["src/a.py"], "object_digest": "<保留草稿中该条目的摘要>",
                  "choice": "commit", "reason": "收工去向：提交本次 WIP"},
                 {"source": "human:chat", "at": "2026-11-21T02:00:01Z",
                  "subject": ["tests/test_a.py"], "object_digest": "",
                  "choice": "keep", "reason": "其余路径保留，待后续任务处置"}]},
    "archive": {"note": "finish 的 object_digest 由归档草稿填入（必填，缺/空/手改即拒）；首次应用与业务未落地重试均核当前 Check 与提交内容，业务已落地后只补固定记录后置（可仅凭任务 id 续做）。"
                        "Check 日志默认保存在任务记录目录但由 .gitignore 托管段排除（/.wf/tasks/**/check-logs/）：默认只记摘要、由 record_ignored 列出；要强制纳入最后一轮有效日志时在草稿与首次应用均指定 --include-check-logs。显式强制日志成员若在重试期间变化，固定记录集合不默默扩大，需重新 --draft 确认。归档决定只接受 `choice=finish` 条目（给出 commit 条目即 `WF_RECORD_INVALID`）；"
                          "`--from-draft <草稿>` 可直接转录 --draft 的摘要/集合（免手抄；`--quote`/`--source` 可选）",
"purpose": "正常归档（最终门禁 + 内容绑定提交）",
                "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--decision": "决定文件（正式执行必填；--draft 期间可免）",
                         "--draft": "生成决定文件草稿（免 --decision；不要求写入范围，对象由显式 --task 给出；--out 只按路径边界与 --force 落盘；"
                                    "可同时给 --from-draft <刚展示的草稿>：人确认的就是那份，入口原样复用为决定，不再重出；"
                                    "并预演 before_archive 缺项 facts.missing_gates；"
                                    "草稿只含 finish 条目（提交集合由 commit_contents 预填，不输出可编辑的 commit 条目）；"
                                    "内容已变的开工前路径默认写入确认集合（含本任务修复；人的原改动一并提交，授权里说明），"
                                    "内容未变的只作 preexisting_suggested_entry；"
                                    "加 --out 直接落盘，供 --from-draft 转录；facts.summary 给出人可读收工摘要（wf-finish 直接呈现，不手工转录）；人确认后把草稿写成决定文件即授权）",
                         "--include-preexisting": "与 --draft 同用：把开工前已存在的路径一并写入本次确认集合（显式接手；"
                                                  "确认集合在预览时固定——要在已有草稿上接手须重新 --draft，"
                                                  "同路径加 --force；临时加旗标不会扩大已确认集合）",
                         "--include-check-logs": "可选：把最后一轮有效 Check 日志强制纳入记录组提交（默认日志留任务记录目录但由托管忽略段排除，只记摘要）",
                         "--from-draft": "读取 --draft 保存的 JSON，按条目转录成决定"
                                         "（at 取当前、reason 取已填 reason 或可选的 --quote）",
                         "--quote": "可选：与 --from-draft/--decision 同用的人的原话",
                         "--source": "可选：与 --from-draft/--decision 同用的来源留痕（不写不阻断；内容身份由摘要绑定）",
                         "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                  "写文件只核路径边界与 --force——对象由显式 --task 给出）",
                         "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝，避免把已填结论改回 TODO）"},
                "inputs": {"decision[]": "每条决定都只能是 choice=finish（归档决定域没有别的条目）；提交授权随 finish 条目确认，"
                                         "**提交集合只由 finish 条目的 commit_contents 决定**（预览时人确认的逐路径内容身份；"
                                         "正式入口按它恢复完整集合，不按当前工作树重新推导；新决定缺该字段即 WF_PREVIEW_STALE，"
                                         "中断续做按首次固定路径/身份）。finish 条目的 object_digest 必须保留 `archive --draft` "
                                         "预填的 Check/内容绑定摘要（不得省略/置空/手改）；finish 条目的 task 是结构化操作对象。"
                                         "**不接受 choice=commit 条目**（给出即 WF_RECORD_INVALID）：它不选路，不能选择/缩小/扩大集合；"
                                         "要改集合先处置归属，再重新 --draft（同路径加 --force）并请人确认"},
                "example": "wf.py archive --task \"<id>\" --decision \"finish.json\" --json",
                "example_file": [
                    {"source": "human:chat", "at": "2026-11-21T02:00:00Z",
                     "subject": "finish t-20261121-1 已了解结果与未核实项",
                     "task": "t-20261121-1",
                     "object_digest": "<archive --draft 的 finish 条目预填值（不要省略/留空）>",
                     "commit_contents": {"<路径>": "<archive --draft 预填的 mode:blob>"},
                     "choice": "finish", "reason": "结果符合预期，未核实项已在 next 声明"}],
                "draft_example": "wf.py archive --task <id> --draft --out finish.json --json"},
    "baseline-apply": {"purpose": "把已批准提案成组应用到基线/配置/spec",
                       "args": {"--task": "任务 id（必填；对象只由命令行给出）",
                                "--preview": "只读：按 --files 生成提案摘要供人批准；不带 --out 时不落盘（--out 只写决定骨架，不写提案/业务文件）；"
                                              "facts.draft 是预填好 object_digest 的决定骨架（人只填语义字段）；"
                                              "加 --out <路径> 直接把骨架落盘",
                                "--out": "preview 专用：把决定骨架写到该路径（相对任务目录；以 `.wf/` 开头按项目根）",
                                "--force": "preview 专用：覆盖已存在的草稿目标（默认拒绝）",
                                "--files": "逗号/分号/换行分隔的路径（推荐：由入口读工作树生成提案）",
                                "--files-from": "路径清单文件（一行一个；路径含逗号/分号时用）",
                                "--proposal": "提案 JSON（必须自带完整 Decision approval；推荐用 --files + --decision）",
                                "--decision": "人的批准决定文件（与 --files 一起用；优先用 "
                                              "`--preview --out <路径>` 落盘的骨架，object_digest 已预填；"
                                              "不带 --out 时回显 facts.draft 的预填值）。"
                                              "**本命令没有独立的 --quote 通道**：人的原话写进决定的 reason 字段",
                                },
                       "inputs": {"--proposal": {"files": "[{path, before, content}]",
                                                 "approval": "完整 Decision（source/at/subject/choice/reason/object_digest）"},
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
                    "args": {"--task": "任务 id（必填；对象只由命令行给出）",
                             "--changes": "变更数组（必填；--changes-draft 时除外）"
                                          "（字段形状见下方 inputs；"
                                          "与 `task-knowledge --changes` 形状不同，不可互填）",
                             "--changes-draft": "只读生成 changes 骨架（打印目标路径与 TODO；加 --out 直接落盘）",
                             "--out": "changes-draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））",
                             "--force": "changes-draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    # 知识写入口径（设计稿 §6.1）：`.wf/spec/**`、`.wf/out-of-scope/**` 是固定职责，
                    # 不需要写进批准 touch_paths；其余目标仍按批准范围/expand 核。
                    "inputs": {"--changes[]": {"operation": "add|update|merge|rename|delete|disable",
                                               "new_paths": "新路径（数组或逗号/分号/空白分隔的字符串，单条可直写字符串）",
                                               "old_paths": "旧路径（同上：数组或分隔字符串）",
                                               "content": "add/update 时的完整正文（含 frontmatter）",
                                               "before_digests": "起草依据（update/merge/rename/delete/disable 必填）："
                                                                 "按适用路径顺序填 `wf spec --file <path>` 返回的 "
                                                                 "facts.digest（不需要手算 SHA-256）。入口会把起草依据与"
                                                                 "正式动作开始时从真实文件取得的执行前像分开核对；"
                                                                 "目标已变化或依据缺失时拒绝静默覆盖并给出重新读取/合并/重起草出口；"
                                                                 "add 不需要它（目标不存在保护仍在）",
                                               "after_digests": "可选：应用后的文件摘要"
                                                                "（输入值不参与校验；一般留空由入口按实况回填记录）",
                                               "reference_dispositions": "delete/disable 可选：已解除依赖的处置条目"
                                                                         " [{task_id, path, released}]，只能处理本次 "
                                                                         "old_paths 所列规则；无关规则处置会被拒绝并回显 "
                                                                         "allowed_paths；活动任务仍引用目标时被拦并给"
                                                                         "先解除/推迟/替代出口"}},
                    "example": "wf.py spec-update --task \"<id>\" --changes \"changes.json\" --json"},
    "review-launch": {"purpose": "发起一轮审查（不声明份数：报告按 CLI 名各自到位；实施 CLI 显式声明，缺省复用上一轮）。"
                                 "**正式调用即发起新一轮**：旧的未决轮会被新轮取代；只读现状用 `review-status`，核对请求/外发范围用 `--preview`",
                      "args": {"--task": "任务 id（必填；对象只由命令行给出）",
                               "--implementation-cli": "可选：本次实施所用 CLI（只写入 launch 记录并进独立性 advisory；缺省为空/复用上一轮值，facts.implementation_cli_source 标 declared/reused）。不影响发起或判定资格",
                               "--export-ok": "可选：人已同意本轮材料外发（无需 --quote/--source；内容身份由摘要绑定）",
                               "--quote": "可选：人的原话留痕",
                               "--source": "可选：人的来源留痕（如 human:terminal）",
                               "--launch-request": "可选：覆盖/补充入口自动生成的请求",
                               "--preview": "只读预览：回显生成/合并后的请求与外发授权状态，"
                                            "不落盘、不启动轮次（人签 export 前核对路径清单）"},
                      "inputs": {"--launch-request": {
                          "export_decision": "可选：留痕标签；权威是已入库的外发确认（task + materials）",
                          "submitted_scope": "可选：入口默认生成 {diff:{paths}, requirement, test_results:{check}}；可省略，由入口按当前事实重建",
                          "reviewers": "不声明份数：请求中出现 reviewers/slots/implementation_clis/attempts 即 WF_REVIEW_INVALID 拒绝；报告文件名即身份，来几份按几份判定"}},
                      "example": "wf.py review-launch --task \"<id>\" --implementation-cli \"codex\" --json"},
    "review-context": {"purpose": "reviewer 侧唯一入口：占位 + 物化材料 + 给出报告路径（最小报告）",
                       "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--round": "轮次（缺省取**最新轮**；旧轮已被新轮取代时不能取材料/建骨架——报告判不了）",
                                "--reset": "清掉本 agent 本轮的占位/报告",
                                "--as": "评审者标识（必填；没有宿主身份回退）：决定报告文件名 review-<as>.md；"
                                        "同一 CLI 的第二个独立会话用不同标识（如 codex-b）即可，不必换 CLI、也不必谎称另一个 CLI；"
                                        "没有可辨识的宿主 CLI 名时用稳定自拟标识（如 reviewer-a）"},
                       "inputs": {"report": {"header": "最小报告用默认骨架：首行 `<!-- wf-review-agent:v1 status=in-progress|done -->`、"
                                             "次行 `<!-- wf-review-report:v1 -->`，随后一个 JSON 块（protocol=wf-review-min-v1）",
                                             "findings": "最小报告条目写 id/severity/statement/evidence；blocking 还必须带 assertion_ref（验收/验证裸 id 如 a1/v1，spec 路径或 path#clause-id，或 t:<触碰面路径>），suggestion 可省",
                                             "verdict": "pass|fail|unavailable"}},
                       "example": "wf.py review-context --task \"<id>\" --round \"1\" --as \"pi\" --json"},
    "review-import": {"purpose": "导入本轮已完成的报告（按文件名发现，免路径）",
                      "args": {"--task": "任务 id（必填；对象只由命令行给出）",
                               "--round": "轮次（缺省取**最新轮**；导入较早/已判定的轮必须显式给——旧轮"
                                          "报告只作留档，判定只认最新轮。无报告时 facts.undecided_rounds 列出待处理轮次）",
                               "--as": "可选（显式声明报告署名）"},
                      "example": "wf.py review-import --task \"<id>\" --json"},
    "project": {"purpose": "可重建投影（K8）：open-items / attribution / audit / skeleton；--check 断言等值",
                "args": {"--kind": "投影类型（必填）", "--task": "任务 id（必填；对象只由命令行给出）", "--check": "断言重建等值"},
                "example": "wf.py project --kind \"open-items\" --task \"2026-xxxx\" --check --json"},
    "verify": {"purpose": "未核实项处置（S8/S5b）：resolve 收窄口径或记录人工核验；同一批处置也可写进 task-replan/task-approve 决定的 resolutions，一次人签",
               "args": {"resolve": "子命令", "--task": "任务 id", "--id": "验收项 id",
                        "--kind": "narrow|inspection", "--evidence": "核验/收窄证据",
                        "--reason": "收窄的客观原因", "--impact": "影响与被放弃的保障",
                        "--compensation": "补偿措施", "--by": "human:<来源>（必填）",
                        "--quote": "人的原话（必填）", "--at": "时间（缺省取记录时间）"},
               "example": "wf.py verify resolve --task \"2026-xxxx\" --id \"a5\" --kind \"narrow\" --evidence \"...\" --by \"human:terminal\" --quote \"确认\" --json"},
    "authorize": {"purpose": "K6 不可逆动作的确认入口：record 落盘（脱敏入库）/ show 查看已确认（只接受 delete/export/expand 三类；delete 仅作审计留痕，当前无提交面门禁消费；提交授权由归档/stop/abandon/实例结案决定与内容身份承载）",
                  "args": {"record|show": "子命令", "--task": "任务 id（必填；对象只由命令行给出）",
                           "--file": "决定文件（record 必填，每条含 choice∈三类 + quote + by: human:<来源>；at/source 也必填；delete 仅留痕、当前无门禁消费）",
                           "--draft": "record：只读生成三类确认骨架（TODO 占位；加 --out 直接落盘）",
                           "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                    "写文件只核路径边界与 --force（对象由显式 --task 给出））",
                           "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                  "inputs": {"--file": {
                      "choice": "delete|export|expand（只接受这三类取值，其他 choice 报 WF_USAGE_INVALID；expand/export 有运行期门禁消费，delete 仅审计留痕）",
                      "task": "任务 id",
                      "paths": ["delete/expand 的覆盖路径；export 的 paths 仅审计留痕，不构成逐文件过滤——实际外发范围是 materials 类；"
                                "delete 的审计记录仍按确认时内容摘要绑定"],
                      "quote": "人给出的原话（谁在什么范围确认了什么）",
                      "by": "human:<来源>（必填，不由 source 合成）",
                      "at": "时间", "source": "user-declared", "reason": "为什么需要该确认",
                      "materials": "export 必填：外发材料类集合，取值 `diff`|`requirement`|`test_results`"
                                "（其他值 WF_SEMANTIC_DECISION，facts.known_materials 列出合法值）"}},
                  "example": "wf.py authorize record --task \"2026-xxxx\" --file \"decisions.json\" --json"},
    "judgments": {"purpose": "判断清单：add 追加一条（append-only）/ show 渲染收工预览",
                  "args": {"add|show": "子命令", "--task": "任务 id（必填；对象只由命令行给出）", "--file": "判断 JSON（add 必填）",
                           "--attestation": "add：豁免（waived_by=human:…）时的人确认文件",
                                  "--draft": "add：只读生成判断条目骨架（TODO 占位；加 --out 直接落盘）",
                           "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；"
                                    "写文件只核路径边界与 --force（对象由显式 --task 给出））",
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
    "review-status": {"purpose": "查看本轮审查到位状态（只读：报告标识、文件状态与可否导入/判定）",
                      "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--round": "轮次（缺省取最新已发起轮）"},
                      "example": "wf.py review-status --task \"2026-xxxx\" --json"},
    "review-decide": {"purpose": "判定本轮审查（审查者取报告文件名，实施 CLI 取 launch 时人声明的值）。"
                                 "一份报告即可判定：人数、是否换了另一个 agent/CLI、审查署名是否与实施 CLI 相同"
                                 "都只作 `facts.advisory`（靠人自觉），机制只核报告有效性（结构/锚点/摘要/关闭证据/主会话复核）；"
                                 "报告的新鲜度由当前 Check 锚点判定",

                      "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--round": "轮次：缺省取**最新轮**（它必须未判定）；已判定/被取代的旧轮不能判定，"
                                                              "查看用 review-status --round，补复核/登记须显式给 --round",
                               "--main-review": "主会话复核（产生 verdict 时必填）。用 adopt 声明采信范围，逐条核实 blocking；axes 只需填写亲自复核的轴",
                               "--main-review-draft": "按本轮已导入报告生成本轮**最小复核**待填骨架（`wf-main-min-v1`：task/round/adopt/verdict/findings[blocking]，"
                                                      "填完即用；必填一个输出路径）。路径解析：裸文件名按草稿区、带目录的相对路径按 cwd、"
                                                      "`.wf/` 前缀按项目根；回显 `facts.path` 是绝对路径",
                               "--plan": "逐条 finding 处置（元素形状见 inputs；--plan-draft 生成骨架）", "--unavailable": "不可用声明（与 --plan 互斥）",
                               "--waiver": "人明确豁免不可用审查的确认文件（by/at/quote/source + round + task/check_id/check_anchor；"
                                           "仅随 --unavailable 使用；用 --waiver-draft 生成预填当前 Check 身份的骨架）",
                               "--waiver-draft": "按当前任务/轮次/有效 Check 生成人签豁免骨架（预填 task/round/check_id/check_anchor，"
                                                 "人只填 by/at/quote/source；必填一个输出路径）",
                               "--register-only": "只登记复核关闭或主会话 finding，不产生结论"
                                                  "（需 --plan 或 --main-review；关闭的硬条件照旧）",
                               "--gap-acceptance": "人接受覆盖缺口的确认文件"
                                                   "（by/at/quote/source + round + task/check_id/check_anchor + axes；"
                                                   "直接保存 facts.gap_acceptance_draft 并由人填写确认字段）",

                               "--plan-draft": "生成处置数组骨架并写到该路径（当前未关闭 blocking 逐条占位；"
                                               "相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））",
                               "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                      "inputs": {"--main-review": {
                                     "protocol": "可选：写 `wf-main-min-v1` 即最小复核（task/round/adopt/verdict/findings；"
                                                 "findings 逐条 {finding_id, slot, check: verified|disputed|unable, basis}，只覆盖 blocking）",
                                     "adopt": "最小复核的采信表达：`all`（全采信）/ `none` / 槽位数组（只采信列出的）。"
                                              "不写 = 不采信（报告轴不贡献覆盖，未声明轴走缺口通道）；"
                                              "要逐报告写理由时改用 report_review",
                                     "task": "任务 id（与 --task 一致）",
                                     "round": "轮次（与 --round 或唯一未决轮一致）",
                                     "axes": "五轴 {range,acceptance,contract,regression,testability}；每轴 "
                                             "{conclusion: pass|fail|uncovered, basis, sources[], finding_refs[]}；"
                                             "`sources[]` 只接受 `main` 与本轮**已导入报告的槽位名**"
                                             "（如 reviewer-a），其他值一律 WF_REVIEW_INVALID；省略的轴由采信报告或缺口流程处理",
                                     "report_review": "[{slot, reliance: primary|partial|none, notes}]；"
                                                      "reliance=none 不贡献覆盖，partial 只贡献 sources 列出的轴",
                                     "finding_review": "[{finding_id, slot, check: verified|disputed|unable, basis}]；"
                                                       "只有 blocking finding 必须逐条",
                                     "main_findings": "可选：主会话自己提出的 finding 数组",
                                     "skeleton": "先跑 `--main-review-draft <文件>` 取预填骨架（含槽位与轴事实）"},
                                 "--plan": [{"finding_id": "待处置 finding 的 id（必填）",
                                             "round": "提出该 finding 的轮次；同 id 跨轮/跨槽位时必填，否则拒并给候选",
                                             "slot": "该轮导入报告的槽位名（同 round 必填）",
                                             "decision": _DISPOSITION_DOMAIN + "（必填；"
                                                         "只接受 resolved/invalid/deferred/rejected）",
                                             "reason": "处置理由（必填、非空；写清自己复现/核实的事实）",
                                             "evidence_refs": "verified 的 accepted 关闭必填：至少一条修复侧自己的执行/产物证据"
                                                              "（v:<本次 Check 通过的验证> / p:<交付或触碰面内路径> / d:<当前锚点差异位置>）；"
                                                              "a:/j:/f: 只能随附，f: 不得指向被关闭的 finding 自己",
                                             "recheck_by": "复核人（finding_id 可解析即必填，不限 decision；不得等于提出该 finding 的报告槽位）"}],
                                    "校验": "finding_id 必须属已导入报告；只有 resolved 且复核为 verified 的关闭"
                                          "须带可解析 evidence_refs，且至少一条是修复侧自己的执行/产物证据"
                                          "（v: 本次 Check 通过的验证 / p: 交付或触碰面内路径 / d: 当前锚点差异位置）；"
                                          "a:/j:/f: 只说明报告或计划里有这条东西，不能单独关闭；f: 指向被关闭的"
                                          "finding 自己按自证拒绝。报告陈述不是修复证据；没有改动的误报/重分类用"
                                          "finding_review.check=disputed（写清本地核实依据）。"
                                          "invalid 关闭误报/重分类（需 disputed 复核 + 理由，不需修复证据）；"
                                          "deferred/rejected 不关闭、不需要证据；unable 的 resolved 不关闭 blocking"},
                      "example": "wf.py review-decide --task \"<id>\" --main-review \"main-review.json\" "
                                 "--gap-acceptance \"gap.json\" --json"},
    # ---- 2026-11-21（五轮审查 P0-1）：help 覆盖补全至全命令面（47/47；upgrade 已移到系统命令）----
    # 参数面以各 handler 实际消费为准；子命令以 dispatch 分支为准。
    "status": {"purpose": "只读总览：活动任务/阶段/门禁/步骤状态/下一步",
               "args": {"--short": "可选：只输出单行摘要（同一修复态投影 + 明细；业务结论与完整视图一致）",
                        "--task": "可选：只看指定任务（缺省列活动任务；写命令须显式给 --task）",
                        "--run": "可选：只看指定实例（含游标与当前任务事实；实例对象只由显式 --run 给出）"},
               "example": "wf.py status --json"},
    "gate": {"purpose": "按 due 时点只读核对 required 步骤（不写任何记录）",
             "args": {"--due": "可选：before_execute | before_check | before_archive | after_archive（缺省 before_archive）",
                      "--task": "可选：显式任务 id",
                      "--run": "可选：显式实例"},
             "example": "wf.py gate --due \"before_archive\" --json"},
    "spec": {"purpose": "读取 spec 规则正文（不依赖 MCP 的本地主路径）",
             "args": {"--file": "单文件：spec 相对路径（如 .wf/spec/guides/x.md）",
                      "--files": "多文件：逗号/分号/换行分隔的项目相对路径（**不接受空格分词**，路径含这些字符时用清单文件）；按 spec_output_codepoints "
                                 "对一次加载的总量走降级阶梯（先减本批，余下给索引/短提醒）",
                      "--files-from": "多文件清单：一行一个项目相对路径（路径含空格/逗号时用这个）",
                      "--matched": "按当前任务批准触碰面匹配全部规则并一次返回命中正文（不写回执）",
                      "--task": "任务 id：`--matched` 必填；`--file/--files/--files-from` 只读正文，不写回执、不依赖它"},
             "inputs": {"--files": {"paths": "项目相对路径列表（逗号/分号/换行分隔；不接受空格分词）",
                                    "budget": "取项目配置 spec_output_codepoints（正整数）",
                                    "truncated": "未完整装载的路径；依赖前须逐个 --file 读全",
                                    "single_over": "单个文件超预算时整文件完整输出并标注"}},
             "example": "wf.py spec --files \".wf/spec/index.md,.wf/spec/guides/x.md\""},
    "dep": {"purpose": "任务依赖边维护（建边/删边校验）",
            "args": {"add|rm": "子命令（位置参数）", "--task": "任务 id（必填；对象只由命令行给出）",
                     "--prereq": "必填：前置任务 id"},
            "example": "wf.py dep add --task \"2026-xxxx\" --prereq \"2026-yyyy\" --json"},
    "inspect": {"purpose": "只读诊断：工作区候选分类、冲突与治理面核对明细（`--short` 省略回执逐项哈希）",
                "args": {"--short": "省略维护回执的逐项哈希，只给 receipts_count"},
                "example": "wf.py inspect --json"},
    "ready": {"purpose": "只读：每个活动/暂停任务的 eligible/ready/blockers 与建议（不写记录）",
              "example": "wf.py ready --json"},
    "help": {"purpose": "命令自述：purpose/args/inputs/example 与决定文件示例",
             "args": {"<command>": "可选：命令名；缺省列出全部命令"},
             "example": "wf.py help archive --json"},
    "version": {"purpose": "只读：框架版本与运行环境",
                "example": "wf.py version --json"},
    "definition": {"purpose": "工作流实例定义：validate 只读静态校验（只读文件，不写项目记录）",
                   "args": {"validate": "子命令", "--id": "必填：工作流定义 id"},
                   # 定义文件格式的唯一定位（entry usage 单描述面）：骨架与字段闭集在模板，
                   # 结构问题由 `definition validate` 按 stage 返回；help 不复制第二份 schema。
                   "format": "定义文件 = 唯一 `<!-- wf-definition:v1 -->` 标记 + 紧邻 json 块；"
                             "以 `.wf/templates/user-workflow.md` 为骨架，字段闭集与引用规则由 "
                             "`definition validate` 的 problems[].stage 逐项给出",
                   "example": "wf.py definition validate --id \"<wf-id>\" --json"},
    "run": {"purpose": "实例生命周期：create / advance / pause / resume / locate / finish / terminate",
            "args": {"create": "子命令：创建实例并返回实例 id",
                     "advance|pause|resume|finish": "子命令（pause 必填理由）",
                     "--keep-task-paused": "resume：只解除实例暂停，保留当前任务的暂停态（默认连同一并恢复由 `run pause` 暂停的任务）",
                     "locate": "子命令：只读回读",
                     "terminate": "子命令：批量处置",
                     "--run": "实例 id（子命令用）", "--creation": "create：创建输入 JSON",
                     "--request-id": "create：可选。显式请求 id：同一请求重试返回原在途实例；裸创建（不带）即使内容相同也新建独立实例（与 task-new 同一边界）",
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
                                   "finish/terminate：**实例记录组**通道。结案主决定即授权固定记录组。"
                                   "只接受能对本次结案解释清楚的条目：choice=commit 只覆盖本实例记录组的"
                                   "路径（摘要 run:<本实例> 或路径集合规范摘要），choice=finish/完成/pass 的"
                                   "主决定必须绑定本实例；错对象/错操作/错实例摘要/带 task 字段一律拒绝。"
                                   "子任务的业务文件授权写在 plan[].decision_ref，两个作用域不合并",
                     "--reason": "pause：暂停原因（必填）", "--plan": "terminate：处置计划 JSON（任务已生成且未终态时必填；中断续做带**原计划**即可，不需要重新预览/重新决定；终态后只补记录组提交，可省）。"
                              "返工父子同批处置：父任务放弃时活动返工子任务必须也放弃；"
                              "父任务保留而放弃返工子任务允许，但父任务保持挂起，后续需显式 `dep rm`、`task-reassess`、`task-resume`，不自动删边",
                     "--preview": "terminate：只读预览（不落盘），逐任务列出 uncommitted/commit_contents/"
                                  "带预览内容身份的 disposition_draft，以及预填了结构化 task 的 "
                                  "decision_draft",
                     "--draft": "finish：只读列出记录组（记录 + 定义快照 + 已落盘的声明产物），"
                                "并给出 decision_draft（结案主决定骨架）；不落盘、不取锁"},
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
                               "finish": "结案决定；主决定授权整个固定记录组；显式 choice=commit 条目是**可选的范围限制**"
                                         "（只提交其覆盖的记录组路径，必需路径未覆盖时停在 persist_pending 并列出 uncovered）。"
                                         "只接受 commit（记录组路径）与 finish/完成/pass（绑定本实例）两类条目；"
                                         "骨架见 `run finish --draft` 的 decision_draft",
                               "terminate": "结案决定；固定记录组随主决定授权提交（只在本通道生效，"
                                            "不并入子任务业务授权）"},
                "--plan": {"array": "每个已生成任务一条 {object, decision_ref, reason}；中断续做带**原计划**即可（入口按首次读取的绝对路径记住它，不需要重新预览/重新决定）",
                           "object": "任务 id（也是内联决定的结构化对象）",
                           "decision_ref": "内联 Decision（首条 choice=放弃|保留；给出 commit 授权条目"
                                            "即 WF_RECORD_INVALID 拒绝）。"
                                           "必填字段齐全、source`/`quote` 可选、拒绝 TODO。"
                                           "决定必须带结构化 `task`（`--preview` 的 decision_draft 已预填），"
                                           "且等于计划条目的 `object`；`subject` 只是人读线索",
                           "reason": "处置理由",
                           "disposition": "仅放弃任务适用：任务有未提交 WIP 时须带逐路径去向"
                                          "（原样用 `--preview` 的 disposition_draft：{preview_digest, contents, changes}；"
                                          "只改 action/reason）。保留任务**不接受** disposition"
                                          "（保留=脱离实例继续开发；文件去向用 `stop` 或任务归档处理）"}},
                "example": "wf.py run locate --run \"<run-id>\" --json"},
    "task-pause": {"purpose": "受控暂停任务（挂起点等实际答复）",
                   "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--reason": "可选：暂停原因"},
                   "example": "wf.py task-pause --task \"2026-xxxx\" --reason \"等人答复\" --json"},
    "task-resume": {"purpose": "解除任务暂停（恢复推进）",
                    "args": {"--task": "任务 id（必填；对象只由命令行给出）"},
                    "example": "wf.py task-resume --task \"2026-xxxx\" --json"},
    "task-replan": {"purpose": "实质规划变更：回 Plan（只做状态迁移，不改写 PRD）",
                    "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--decision": "必填：choice=replan 的决定文件"
                                                            "（机械修订走 task-approve，不经本命令）",
                             "--draft": "只读生成 replan 决定草稿；加 --out 直接落盘",
                             "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））",
                             "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "inputs": {"--decision": {
                        "resolutions": "可选：与 replan 同批提交的未核实项处置数组；每条 {id, kind: narrow|inspection, evidence, by: human:<来源>, quote, reason?, impact?, compensation?}。"
                                       "入口复用 verify resolve 的同一判据；narrow 四项缺一即拒，failed 项不能收窄。给了就不再需要单独跑 verify resolve"}},
                    "example": "wf.py task-replan --task \"2026-xxxx\" --decision \"replan.json\" --json"},
    "task-rework": {"purpose": "返工：新建返工任务并挂起原任务（继承前置与上下文）",
                    "args": {"--task": "原任务 id（必填；对象只由命令行给出）", "--decision": "必填：返工决定文件",
                             "--draft": "只读生成返工决定草稿；加 --out 直接落盘",
                             "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析；只允许任务目录或 .wf/.runtime；写文件只核路径边界与 --force（对象由显式 --task 给出））",
                             "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                    "inputs": {"--decision": {
                        "source": "human:<来源>", "at": "时间", "subject": "人读的线索（含原任务 id）",
                        "object_digest": "", "choice": "返工|rework",
                        "reason": "为什么返工、返工范围（必填）"}},
                    "example": "wf.py task-rework --task \"2026-xxxx\" --decision \"rework.json\" --json"},
    "task-replace": {"purpose": "替换：按固定候选关系与单一持久意图废弃 T、由 S 承接并异常归档 T（支持 --preview、幂等续做与未落地撤回）",
                     "args": {"--task": "原任务 id（必填；对象只由命令行给出）", "--decision": "首次替换必填：替换决定文件（choice=替换/replace）；已登记意图续做可省略（直接 --task）；已有意图时 preview 也可省略（用登记决定作种子并按当前内容/摘要重算）；未落地期间可用 choice=撤回/cancel 的决定撤回（恢复 T 原状态与下游/实例映射，S 转为独立任务）；撤回决定必须带当前操作的 successor_id 与 operation_id",
                              "--preview": "可选：只读预览，不写记录；回显 facts.decision_draft"
                                           "（结构化 task/object_digest/touch_paths/disposition 与绑定的"
                                           " successor_id/expected_downstream/expected_prerequisites/relation_digest 已预填；"
                                           "已有未落地意图时另带 operation_id 与 facts.cancel_draft）与 disposition_draft",
                              "--refresh-object-digest": "预览专用：按当前批准对象/PRD 重算种子摘要（用于旧草稿摘要漂移后的重新预览；正式入口仍精确绑定）"},
                     "inputs": {"--decision": {
                         "source": "human:<来源>", "at": "时间", "subject": "人读的线索（含原任务与继任者）",
                         "task": "结构化操作对象（等于命令的 --task；--preview 的 decision_draft 已预填）。"
                                 "`subject` 只是人读线索，可自由表述；对象只由 `task` 判定",
                         "object_digest": "已批准任务：当前批准的对象摘要；未批准任务：当前 PRD 摘要；撤回决定可留空", "choice": "替换（替换操作）或 撤回/cancel（撤回未落地的替换；只需 task/choice/reason 等基础字段，无需 touch_paths/disposition）",
                         "touch_paths": "必填：继任者 S 的拟触碰面（字符串数组），须覆盖统一继承路径 inherited_paths（T 已有归属路径 ∪ disposition=commit 交付路径，剔除控制记录）；正式入口按最终确认 disposition 重算并在预检阶段核对",
                         "disposition": "有未提交改动时必填：原样用 --preview 的 disposition_draft"
                                        "（{preview_digest, contents, changes}，只改 action/reason）。"
                                        "正式入口只核预览时的内容身份，不按当前工作树重新生成；缺失在创建继任者前拒绝",
                         "后续条目": "只接受首条替换决定：给出 commit 授权条目即 WF_RECORD_INVALID；disposition 的 commit 去向由去向里的内容身份授权提交。正式首次执行必须具备完整关系预览身份：successor_id/expected_downstream/expected_prerequisites/relation_digest 缺一不可，缺字段或与锁内候选不一致报 WF_PREVIEW_STALE 零写入并给重新 --preview 出口；successor_id 已被其他任务占用报 WF_TARGET_COLLISION（不冒用既有任务）。中断后可直接 task-replace --task <id> 续做；未落地（not_landed）内容变化须重新 --preview 取得带 operation_id 的草稿，新决定必须绑定当前操作、固定继任者与关系快照，不同预览不得交叉使用；未落地期间 T/S 上的 archive/task-abandon 在入口检查前即按 WF_ACTION_INCOMPLETE 拒绝（→ task-replace），普通任务 stop 同拒；实例内 stop 仍按实例语义拒绝，防止覆盖固定恢复意图；未落地时可另用 choice=撤回/cancel 且带当前 successor_id/operation_id 的决定撤回，S 保留为独立任务，已落地/已归档拒绝。当前记录缺少固定关系或前态时按 WF_RECORD_INVALID 拒绝，指向 inspect 与当前任务重建，不推断历史关系或授权",
                         "reason": "为什么替换、继承范围与后继承接方式"}},
                     "example": "wf.py task-replace --task \"2026-xxxx\" --decision \"r.json\" --preview --json"},
    "task-reassess": {"purpose": "挂起任务复评（单任务复评：核该任务的挂起条件并清挂起（未挂起时幂等返回））",
                      "args": {"--task": "任务 id（必填；对象只由命令行给出）"},
                      "example": "wf.py task-reassess --task \"2026-xxxx\" --json"},
    "task-attribute": {"purpose": "历史提交归属裁决（已提交改动归属本任务/他人）",
                       "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--commit": "必填：提交 sha",
                                 "--decision": "可选：归属决定（source=human:* 或 ai:*；缺省按提交事实记 ai:task-attribute）"},
                       "example": "wf.py task-attribute --task \"2026-xxxx\" --commit \"<sha>\" --decision \"attribute.json\" --json"},
    "task-curate": {"purpose": "策展：选用 spec 规则并记录目的（停用/释放走 spec-update 的 disable）",
                    "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--spec": "单条规则相对路径（与 --specs/--none 二选一）",
                             "--specs": "多条规则相对路径，逗号分隔（批量策展；与 --spec/--none 二选一）",
                             "--purpose": "必填：选用目的/无相关规则的依据",
                             "--none": "声明本任务无相关规则（与机制命中冲突时阻断 spec-loaded）"},
                    "example": "wf.py task-curate --task \"2026-xxxx\" --spec \".wf/spec/guides/x.md\" "
                               "--purpose \"本轮适用\" --json"},
    "task-abandon": {"purpose": "异常归档（放弃）：逐项去向 + 停止决定",
                     "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--decision": "必填：停止决定",
                              "--disposition": "有未提交改动或需逐项处置时必填：逐项去向计划"
                                               "（形状见下方 inputs；原样使用 --draft 的 disposition_draft，"
                                               "只改 action/reason）",
                              "--draft": "生成停止决定骨架（结构化 task 已预填）并回显 disposition_draft。"
                                         "disposition_draft 是带**预览内容身份**的对象（preview_digest + contents + changes）："
                                         "正式入口只核这份身份，不按当前工作树重新生成。不附 commit 授权条目"
                                         "（给出即 WF_RECORD_INVALID）。--out 仅保存停止决定骨架",
                              "--out": "draft 专用：把骨架写到该路径（相对任务目录，以 `.wf/` 开头的相对路径按项目根解析）",
                              "--force": "draft 专用：覆盖已存在的草稿目标（默认拒绝）"},
                     "inputs": {"--decision": {
                                    "source": "human:<来源>", "at": "时间",
                                    "task": "结构化操作对象（必须等于当前命令的 `--task`；`--draft` 已预填，缺该字段即 WF_RECORD_INVALID）",
                                    "subject": "人读线索（可写自然语言、可引用别的对象）；不参与操作对象判定",
                                    "object_digest": "放弃条目可留空（不消费）",
                                    "choice": "放弃（唯一一条；给出 commit 授权条目即 WF_RECORD_INVALID）",
                                    "reason": "停止决定与逐项去向的依据"},
                                "--disposition": {
                                    "preview_digest": "必填（随 --draft 生成）：这份去向对应的预览内容身份摘要，不要手改",
                                    "contents": "必填（随 --draft 生成）：{路径: \"mode:blob\"|null} 的人确认内容身份；正式入口据此恢复确认集合并在首个副作用前核当前内容",
                                    "changes": [
                         {"object": "覆盖 preview.uncommitted 的路径或 glob；每个实际路径必须恰好一条去向（按仓库相对规范化判重，缺失去向/重复/重叠都拒绝）",
                          "object_digest": "该路径的预览内容身份（随 --draft 生成；不要手改）",
                          "action": "必填：commit|reverse|transfer|retain（retain=保留现状，路径留在工作树并记入 disposition.retained；commit 由去向携带的内容身份（contents/preview_digest）核验，正式入口不重新生成；同一路径不得既 commit 又 retain）",
                          "decision_ref": "可选：字符串引用（不是 Decision 对象）；随处置留痕，不参与门禁",
                          "reason": "可选：去向理由（随处置留痕）"}]}},
                     "example": "wf.py task-abandon --task \"2026-xxxx\" --decision \"stop.json\" "
                                "--disposition \"disp.json\" --json"},
    "task-retrospect": {"purpose": "复盘结论留痕（可选：由 AI 判断是否值得回看）",
                        "args": {"--task": "任务 id（必填；对象只由命令行给出）",
                                 "--evidence": "必填：复盘证据文件（conclusion 记入复盘；refs 按需引用返工等事实；"
                                                "复盘不阻断归档，不强制覆盖触发集合）"},
                        "inputs": {"--evidence": {"conclusion": "复盘结论（必填，字符串）。这是**判断留痕**，不是长文要求："
                                                              "机械修复类返工写一句「不需要复盘 + 理由」即可；判断该复盘时才记录真实轨迹与规则缺口",
                                                  "refs": "可选：事实引用清单（如 [{kind: 'rework', ref: '<返工任务 id>'}]），"
                                                          "按你的判断记录，不作归档门禁"}},
                        "example": "wf.py task-retrospect --task \"2026-xxxx\" --evidence \"r.json\" --json"},
    "review-accept-unknown": {"purpose": "不可核实证据（unverifiable）的人裁放行/撤销（批次全有或全无；码级留痕）",
                              "args": {"--task": "任务 id（必填；对象只由命令行给出）", "--file": "accept：放行决定文件（必填）",
                                       "--batch": "可选：批量接受", "--revoke": "可选：撤销已接受",
                                       "--round": "可选：目标轮次",
                                       "--slot": "可选：匹配某份不可核实证据的报告标识（缺省按当前 unverifiable 列表）",
                                       "--digest": "revoke：声明的原文摘要（按 slot 定位时也可给该报告的登记摘要）",
                                       "--draft": "只读生成放行决定骨架（按当前 unverifiable 预填 round/slot/report_digest）",
                                       "--out": "草稿落点（.wf/.runtime/ 或任务目录）", "--force": "覆盖已有草稿"},
                              # 决定文件形状在此登记（设计稿 §0.1「入口用法只有一个描述面」）：skill 不再复制该形状，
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
                        next_="等值即投影未漂移；不等值说明投影不是纯函数（同一记录两算不同）" if facts["equal"]
                        else "按 problems 核对记录后再重算；投影不落盘，没有缓存副本可对",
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
    tasks_mod.write_scope(ctx, task_id)
    entry = {"id": acceptance_id, "kind": args.value("--kind"), "evidence": args.value("--evidence"),
             "reason": args.value("--reason"), "impact": args.value("--impact"),
             "compensation": args.value("--compensation"), "by": args.value("--by"),
             "quote": args.value("--quote"), "source": "user-declared", "at": args.value("--at")}
    with _lock(ctx.root, hint="verify resolve", scopes=[f"task:{task_id}"]):
        _record, holder = tasks_mod.action_holder(ctx)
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
            _reasons = [str(item.get("reason") or "") for item in problems
                        if isinstance(item, dict)]
            if any("没有该验收项结果" in reason for reason in _reasons):
                _code = "WF_ACTION_INCOMPLETE"
            elif any("failed 是已核实缺陷" in reason for reason in _reasons):
                _code = "WF_CHECK_FAILED"
            else:
                _code = "WF_RECORD_INVALID"
            raise CliError(_code,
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

    K6 不可逆动作的**人执行确认入口**：决定文件是人写的，入口把每一类落成
    `authorization-<action>.json`（脱敏后进任务目录=committed，敏感原文留 runtime）。
    当前门禁消费 expand/export 时只认这些文件，不认"模型说的已获授权"；delete 记录
    按 2026-12-13 人裁 Q1 仅作审计留痕，提交面不再消费；规则文件的
    `repo_rules` 确认已彻底退役（2026-12-13）；
    K6 第①类（提交/推送）不经本入口——逐次提交授权已退役：归档 finish、stop commit、
    abandon disposition、run finish/terminate 的主决定绑定路径与内容身份即授权提交。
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
            _reason = ("TODO（人填写：为什么留档该删除记录（仅审计，当前无门禁消费）；不需要的条目删除）"
                       if action == "delete" else
                       f"TODO（人填写：为什么需要{action_zh}确认；不需要的条目删除）")
            entry = {"choice": action,
                     "task": task_id,
                     "paths": ["TODO（人填写：本确认覆盖的具体路径/glob）"],
                     "quote": "TODO（人填写：谁在什么范围确认了什么）",
                     "by": "TODO human:<来源>",
                     "at": records.now_str(),
                     "source": "user-declared",
                     "reason": _reason}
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
    tasks_mod.write_scope(ctx, task_id)
    loaded = records.load_json(file_value if os.path.isabs(file_value) else join(ctx.root, file_value))
    entries = loaded if isinstance(loaded, list) else [loaded]
    recorded = []
    with _lock(ctx.root, hint="authorize record", scopes=[f"task:{task_id}"]):
        _record, holder = tasks_mod.action_holder(ctx)
        fresh = records.load_json(os.path.join(directory, "task.json"))
        for entry in entries:
            if not isinstance(entry, dict):
                raise CliError("WF_PATH_INVALID", {"reason": "each entry must be an object"})
            action = entry.get("choice") or entry.get("action")
            if action not in authorize_mod.ACTIONS:
                known = sorted(authorize_mod.ACTIONS)
                raise CliError("WF_USAGE_INVALID",
                               {"reason": "unknown action in decision file", "action": action,
                                "known": known,
                                "exits": [f"把 choice 改成 {'|'.join(known)} 之一后重跑；"
                                          "repo_rules 已彻底退役（不再接受该动作）"]},
                               next_="按 facts.known 改成三类之一后重跑")
            if not str(entry.get("quote") or "").strip():
                raise CliError("WF_RECORD_INVALID",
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
                    raise CliError("WF_RECORD_INVALID",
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
    tasks_mod.write_scope(ctx, task_id)
    entry = records.load_json(path_value if os.path.isabs(path_value) else join(ctx.root, path_value))
    if not isinstance(entry, dict):
        # 路径本身有效，是内容形状不成立：用记录类原因码（此前报 WF_PATH_INVALID，出口词不达意）。
        raise CliError("WF_RECORD_INVALID",
                       {"reason": "判断文件必须是单个 JSON 对象（不是数组）", "path": path_value,
                        "actual": type(entry).__name__},
                       next_="按 `wf help judgments` 的 --draft 骨架写单个对象后重试")
    with _lock(ctx.root, hint="judgments add", scopes=[f"task:{task_id}"]):
        _record, holder = tasks_mod.action_holder(ctx)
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
            raise CliError("WF_RECORD_INVALID",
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
    # 材料身份已退役（2026-12-12，R4）：旧报告的 `materials.identity` 按忽略处理，不再要求
    # 用 --task 解析轮次；--task 仍用于 read-scope/排除面核对。
    if task_id:
        task = tasks_mod.load_task(ctx.root, task_id)
        if task is None:
            raise CliError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    facts = review_mod.lint_report(ctx, task, text_value)
    return codes.result(
        "WF_OK" if facts["ok"] else "WF_REVIEW_INVALID",
        object={"id": (task or {}).get("id"), "name": (task or {}).get("title"), "file": path},
        position_=codes.position(scope="task", phase=(task or {}).get("phase")),
        next_=("按 problems 一次改全后重跑；lint 通过不等于门禁通过（锚点/材料/人数在导入与判定处核）"
               + ("；注意：" + "；".join(item["reason"] for item in facts.get("warnings") or [])
                  if facts.get("warnings") else "")),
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
    # R9（2026-12-12）：审查通过后采纳建议的一次修订记录（供 AI/人核对"这轮改过什么"）。
    facts["post_pass_adoptions"] = [
        entry for entry in (task.get("reviews") or {}).get("post_pass_adoptions") or []
        if isinstance(entry, dict) and int(entry.get("round") or 0) == int(facts["round"])]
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
    # 材料身份已退役（2026-12-12，R4）：状态页不再有"材料漂移/身份强弱"分支——材料是纯派生
    # 数据，新鲜度只由锚点判；`review-context` 按当前 Check 确定性重建。
    pending_import = list(facts.get("ready_to_import") or [])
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
            _current_result_round = ((task.get("reviews") or {}).get("result") or {}).get("round")
            next_ = (f"第 {facts['round']} 轮已判定（{_verdict_now}），结论只读；"
                     f"当前记录结论属于第 {_current_result_round} 轮，旧轮重判不会改写它。"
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
        else:
            next_ = "本轮已产生判定；如需改结论请开新一轮（review-launch），不覆盖已判轮次" + _base
    elif _latest_round is not None and int(facts["round"]) != int(_latest_round):
        # 旧轮未判定：结论只属于最新一轮，判旧轮会被拒（2026-12-08 评审点 2）。
        next_ = (f"第 {facts['round']} 轮尚未判定，但结论只属于最新一轮（第 {int(_latest_round)} 轮）："
                 "请用最新轮的记录 review-decide；要保留这一轮，先 review-launch 开新一轮")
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
        elif facts.get("writing") or facts.get("staged_unknown"):
            next_ = ("报告正在写或状态未知：等 reviewer 把文件头改成 `status=done` 后 review-import；"
                     "不要重复 review-launch")
        elif facts.get("ready_to_import"):
            next_ = ("报告已写完待导入（%s）：先 review-import"
                     % "、".join(facts.get("ready_to_import") or []))
        elif not facts.get("arrived"):
            next_ = ("本轮已发起，还没有报告：让 reviewer 先 review-context 取材料并写 "
                     "`review-<agent>.md`，完成后 review-import；不要重复 review-launch")
        else:
            next_ = ("报告在位但当前不可用（stale/unreadable）：按 facts.slots 的 cause 修复，"
                     "或由 reviewer 重写后 review-import")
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
    _text.append("全局旗标: --json（所有子命令）；--envelope <文件> 只承载 inputs（stdin 同），"
                 "不承载身份、不参与对象判定")
    if entry.get("example"):
        _text.append(f"示例: {entry['example']}")
    facts["text"] = "\n".join(_text)
    facts["envelope"] = ("对象由命令行显式给出：写命令带 `--task <id>`（实例用 `--run <id>`），"
                         "审查侧用 `--as <cli>` 自报署名。没有自动身份/执行边界派生；"
                         "定义见 `session-flow` 运行约定；"
                         "`--envelope`/stdin 只承载 inputs（决定内联等），不承载身份、不参与对象判定。")
    return ok(facts=facts, position=codes.position(scope="session"), next_="按 example 调用")


COMMANDS = {
    "status": cmd_status,
    "help": cmd_help,
    "ready": cmd_ready,
    "gate": cmd_gate,
    "spec": cmd_spec,
    "inspect": cmd_inspect,
    "version": cmd_version,
    "stop": cmd_stop,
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


# ---- 命令用法注册表（2026-11-21 五轮审查 P0-2/P0-3）----
# 唯一口径：flags 来自各 handler 实际消费（args.value/flag 静态提取），subs 来自 dispatch 分支。
# dispatch() 据此拒绝未知参数与多余/未知位置参数（WF_USAGE_INVALID）——入口对"输入不成立"不再沉默。
GLOBAL_FLAGS = ("--json", "--envelope")

COMMAND_FLAGS = {
    "archive": {"--task", "--decision", "--draft", "--from-draft", "--quote", "--source", "--include-check-logs",
                "--out", "--force", "--include-preexisting"},
    "authorize": {"--task", "--file", "--draft", "--out", "--force"},
    "baseline-apply": {"--task", "--files", "--files-from", "--decision", "--proposal", "--preview",
                       "--out", "--force"},
    "definition": {"--id"},
    "dep": {"--task", "--prereq"},
    "gate": {"--due", "--task", "--run"},
    "inspect": {"--short"},
    "judgments": {"--task", "--file", "--attestation", "--draft", "--out", "--force"},
    "lint": {"--file", "--task"},
    "project": {"--kind", "--task", "--check"},
    "ready": set(),
    "review-accept-unknown": {"--task", "--file", "--batch", "--revoke", "--round", "--slot", "--digest", "--draft", "--out", "--force"},
    "review-context": {"--task", "--round", "--reset", "--as"},
    "review-decide": {"--task", "--round", "--plan", "--unavailable", "--waiver", "--gap-acceptance",
                      "--main-review", "--main-review-draft", "--register-only",
                      "--plan-draft", "--waiver-draft", "--force"},
    "review-import": {"--task", "--round", "--as"},
    "review-launch": {"--task", "--launch-request", "--implementation-cli", "--preview",
                      "--export-ok", "--quote", "--source"},
    "review-status": {"--task", "--round"},
    "run": {"--run", "--creation", "--creation-draft", "--authorization", "--authorization-draft",
            "--id", "--request-id", "--decision", "--reason", "--plan", "--preview", "--draft", "--out", "--force",
            "--keep-task-paused"},
    "spec": {"--file", "--files", "--files-from", "--matched", "--task"},
    "spec-update": {"--task", "--changes", "--changes-draft", "--out", "--force"},
    "status": {"--short", "--task", "--run"},
    "stop": {"--decision", "--preview", "--draft", "--out", "--force", "--task"},
    "task-abandon": {"--task", "--decision", "--disposition", "--draft", "--out", "--force"},
    "task-approve": {"--task", "--decision", "--draft", "--complexity", "--from-draft", "--quote", "--source",
                     "--plan-answers", "--normalize-equivalent", "--out", "--force"},
    "task-attribute": {"--task", "--commit", "--decision"},
    "task-check": {"--task", "--decision", "--decision-draft", "--review-notes", "--self-review", "--review-notes-draft",
                   "--decision-draft", "--workspace-exclusion", "--run-verification",
                   "--prepare", "--finalize", "--reuse", "--post-pass-adoption",
                   "--out", "--force"},
    "task-curate": {"--task", "--spec", "--specs", "--purpose", "--none"},
    "task-knowledge": {"--task", "--decision", "--no-update", "--changes", "--changes-draft",
                       "--out", "--force"},
    "task-new": {"--kind", "--template", "--title", "--request-id"},
    "task-pause": {"--task", "--reason"},
    "task-reassess": {"--task"},
    "task-replace": {"--task", "--decision", "--preview", "--refresh-object-digest"},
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
                   "--authorization-draft", "--id", "--request-id", "--out", "--force"},
        "advance": {"--run", "--decision"},
        "pause": {"--run", "--reason", "--decision"},
        "resume": {"--run", "--decision", "--keep-task-paused"},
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
GLOBAL_BOOL_FLAGS = frozenset({"--json"})
COMMAND_BOOL_FLAGS = {
    "project": {"--check"},
    "authorize": {"--draft", "--force"},
    "judgments": {"--draft", "--force"},
    "review-accept-unknown": {"--revoke", "--draft", "--force"},
    "review-context": {"--reset"},
    "review-decide": {"--register-only", "--force"},
    "review-launch": {"--preview", "--export-ok"},
    "review-import": set(),
    "run": {"--preview", "--draft", "--creation-draft", "--authorization-draft", "--force",
            "--keep-task-paused"},
    "status": {"--short"},
    "stop": {"--preview", "--draft", "--force"},
    "archive": {"--draft", "--force", "--include-preexisting", "--include-check-logs"},
    "task-approve": {"--draft", "--normalize-equivalent", "--force"},
    "task-replan": {"--draft", "--force"},
    "task-rework": {"--draft", "--force"},
    "task-knowledge": {"--no-update", "--changes-draft", "--force"},
    "spec-update": {"--changes-draft", "--force"},
    "task-check": {"--review-notes-draft", "--decision-draft", "--prepare", "--finalize", "--force"},
    "task-curate": {"--none"},
    "task-abandon": {"--draft", "--force"},

    "spec": {"--matched"},
    "task-replace": {"--preview", "--refresh-object-digest"},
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
    # task-check 的只读/局部模式：草稿与单项验证分支会提前返回，随同给出的真实输入
    # 一律不会被消费（2026-12-13 复核 P03：`--prepare --post-pass-adoption` 被预检通过后
    # 静默丢弃）。这里把"会丢输入"的组合一次列全，由 `reject_draft_conflicts` 统一拒绝。
    "task-check": {"--review-notes-draft": ("--review-notes", "--decision", "--post-pass-adoption",
                                            "--reuse", "--prepare", "--finalize"),
                   "--decision-draft": ("--decision", "--post-pass-adoption", "--reuse",
                                        "--prepare", "--finalize"),
                   "--run-verification": ("--decision", "--review-notes", "--workspace-exclusion",
                                          "--post-pass-adoption", "--reuse", "--self-review",
                                          "--prepare", "--finalize")},
    "spec-update": {"--changes-draft": ("--changes",)},
    # `--changes-draft` 是 `--changes` 的骨架（`--decision` 与 `--no-update` 同给同样会被草稿分支忽略）
    "task-knowledge": {"--changes-draft": ("--changes", "--decision", "--no-update")},
    "review-accept-unknown": {"--draft": ("--file", "--revoke")},
    "review-decide": {"--main-review-draft": ("--main-review", "--plan", "--unavailable", "--waiver",
                                              "--waiver-draft"),
                      "--plan-draft": ("--plan",),
                      "--waiver-draft": ("--main-review", "--plan", "--unavailable", "--waiver",
                                         "--gap-acceptance")},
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


def _argv_has_flag(argv, name):
    return any(token == name or token.startswith(name + "=") for token in argv)


EXPLICIT_TASK_COMMANDS = frozenset({
    "task-approve", "task-start", "task-check", "archive", "task-rework", "task-replan",
    "task-resume", "task-pause", "task-abandon", "task-knowledge", "task-curate",
    "task-reassess", "spec-update", "baseline-apply",
    "review-launch", "review-import", "review-decide", "review-context",
})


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
    global _ACTIVE_TASK_ID
    argv = _normalize_task_alias(ctx.root, argv)
    _ACTIVE_TASK_ID = _argv_value(argv, "--task")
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
    ctx.args = Args(argv[1:])
    reject_draft_conflicts(command, ctx.args)
    payload = handler(ctx, ctx.args)
    if payload is None:
        raise CliError("WF_PERSISTENCE_FAILED", {"reason": "handler returned no result"})
    return payload



def _normalize_task_alias(root, argv):
    """把精确的任务目录 basename 解析成记录 id；其他形态原样返回。"""
    from . import records as records_mod
    from . import tasks as tasks_mod

    out = list(argv)
    for index, token in enumerate(out):
        prefix = None
        value = None
        if token == "--task" and index + 1 < len(out):
            value = out[index + 1]
            prefix = None
        elif token.startswith("--task="):
            value = token.split("=", 1)[1]
            prefix = "--task="
        if not value or os.path.isabs(value) or "/" in value or "\\" in value:
            continue
        try:
            path = tasks_mod.task_dir(root, value)
        except records_mod.RecordInvalid:
            continue
        if not path or os.path.basename(path) != value:
            continue
        try:
            record = records_mod.load_json(os.path.join(path, "task.json"))
        except records_mod.RecordInvalid:
            continue
        record_id = (record or {}).get("id") if isinstance(record, dict) else None
        if record_id and record_id != value:
            out[index + 1 if prefix is None else index] = (
                f"{prefix}{record_id}" if prefix else record_id)
    return out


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
        # 2026-12-10：不再从旧信封/绑定推断被阻断对象——对象只由显式 `--task`/`--run` 给出，
        # 推断出来的"对象"会让错误输出指向调用者没指定的东西。
        binding = None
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
    value_flags = {"--envelope"}
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--json":
            index += 1
            continue
        if token in value_flags:
            index += 2
            continue
        if token.startswith("--envelope="):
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
    "review-decide": {"--main-review-draft", "--plan-draft", "--waiver-draft"},
    "review-launch": {"--preview"},
    "baseline-apply": {"--preview"},
    "task-replace": {"--preview", "--refresh-object-digest"},
    "task-knowledge": {"--changes-draft"},
    "spec-update": {"--changes-draft"},
    "task-check": {"--review-notes-draft", "--decision-draft"},
    "run": {"--draft", "--preview", "--creation-draft", "--authorization-draft"},
    "stop": {"--draft", "--preview"},
}
READ_ONLY_BRANCH_VETO = {
    "archive": {"--from-draft", "--decision"},
    "task-approve": {"--from-draft", "--decision"},
    "task-replan": {"--decision"},
    "task-rework": {"--decision"},
    "task-abandon": {"--decision", "--disposition"},
    "authorize": {"--file"},
    "judgments": {"--file"},
    "review-accept-unknown": {"--file", "--revoke"},
    "review-decide": {"--plan", "--main-review", "--unavailable", "--waiver", "--gap-acceptance"},
    "task-knowledge": {"--changes", "--decision", "--no-update"},
    "spec-update": {"--changes", "--decision"},
    "task-check": {"--decision", "--review-notes",
                   "--prepare", "--finalize", "--run-verification"},
    "run": {"--decision", "--plan", "--creation", "--authorization"},
    "stop": {"--decision"},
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
    if not command or command in _READ_ONLY_COMMANDS or _declared_read_only(command, argv):
        return None
    from . import maintenance as _maintenance_mod

    state = _maintenance_mod.diagnostic(ctx.root)
    if not state.get("blocks_writes"):
        return None
    exits = state["exits"]
    return codes.result(
        "WF_WRITER_BUSY",
        next_=(exits[0] if exits else
               "等维护结束（人跑完 upgrade/repair/uninstall）后再重试；维护期间不排队、不接管"),
        facts={"reason": "maintenance in progress", "state": state.get("state"),
               "operation": state.get("operation"), "status": state.get("status"),
               "marker": MAINTENANCE_REL, "exits": exits})


def main(argv=None):
    try:
        executor_warning = json.loads(os.environ.pop("WF_EXECUTOR_WARNING", "null"))
    except ValueError:
        executor_warning = None
    if not isinstance(executor_warning, dict):
        executor_warning = None
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.environ.get("WF_PROJECT_ROOT")
    if not root:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    ctx = Context(root, argv)
    global _ACTIVE_ROOT
    _ACTIVE_ROOT = ctx.root
    _maintenance = _maintenance_block(ctx, argv)
    if _maintenance is not None:
        return emit(_maintenance, json_output="--json" in argv, executor_warning=executor_warning)
    try:
        payload = dispatch(ctx, argv)
    except CliError as exc:
        payload = _attach_error_target(ctx, argv, exc.result())
    except records.RecordInvalid as exc:
        # carries_id（load_task 的目录名/id 错配）给结构化出口（actual_id + task_dir +
        # 可执行 exit）；其余 RecordInvalid 原因（duplicate/unreadable 等）不扩权，保持纯 reason。
        carries_id = getattr(exc, "carries_id", None)
        facts = {"reason": str(exc)}
        if carries_id:
            facts["actual_id"] = carries_id
            facts["task_dir"] = getattr(exc, "task_dir", None)
            facts["exits"] = [
                f"改用记录 id {carries_id} 重试（传入的可能是目录名）",
                "目录名只用于定位；不要把它写进 --task",
            ]
        payload = _attach_error_target(
            ctx, argv, codes.result("WF_RECORD_INVALID", facts=facts))
    except lock.LockBusy as exc:
        payload = _attach_error_target(
            ctx, argv, codes.result("WF_WRITER_BUSY",
                                    facts={"reason": str(exc), "path": exc.path}))
    except lock.LockUnavailable as exc:
        payload = _attach_error_target(
            ctx, argv,
            codes.result("WF_CAPABILITY_UNAVAILABLE",
                         facts=dict({"reason": str(exc), "path": exc.path}, **exc.facts),
                         next_="运行 .wf/bin/repair.py 预览；确认后备份未知锁并重建标记"))
    except decisions_mod.UnknownDomain as exc:
        # 未登记的判定域是入口/实现写错：给结构化码，不落 traceback/exit 70。
        # `UnknownDomain` 类保留（`decisions.domain()` 仍抛它），这里只做顶层转换。
        payload = _attach_error_target(
            ctx, argv,
            codes.result("WF_RECORD_INVALID",
                         facts={"reason": "unregistered decision domain", "domain": str(exc)},
                         next_="核对判定域登记（decisions.DOMAINS）后重跑；这是入口缺陷，不是数据问题"))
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
    if _first_command(argv) in ("status", "ready", "gate"):
        from . import tasks as tasks_mod

        lock_fact = tasks_mod._lock_startup_finding(ctx)
        if lock_fact.get("code") == "WF_CAPABILITY_UNAVAILABLE":
            payload.setdefault("facts", {})["lock"] = lock_fact
            payload["next"] = lock_fact["exits"][0]
    return emit(payload, json_output="--json" in argv, executor_warning=executor_warning)
