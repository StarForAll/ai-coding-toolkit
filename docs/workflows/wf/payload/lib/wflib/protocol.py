"""protocol.py — `protocol/*.json` 的唯一加载与校验入口（v42 P0；单一口径见任务 design §2）。

`protocol/` 是状态、转移、阶段模型句、原因码、阈值与脱敏口径的机器事实源；
本模块只做加载、结构校验和派生查询，**不持有第二份枚举**。码值语义的权属仍在
机制稿 §11.1（`scripts/wf-protocol-docs.py --check` 负责反向核对）。

落点：`<root>/protocol/`，与 `lib/wflib/` 同级（源树 `payload/protocol`，
安装后 `.wf/protocol`）。
"""

from __future__ import annotations

import json
import os

SCHEMA_VERSION = 1
DIR_NAME = "protocol"

STATUS_VALUES = ("not_started", "in_progress", "archived")
PHASE_VALUES = ("plan", "execute", "check", "finish")
TIER_VALUES = ("pass", "blocked", "needs_decision")


class ProtocolError(Exception):
    """protocol 资产缺失或结构非法：属资产能力问题，不给业务判断。"""

    code = "WF_CAPABILITY_UNAVAILABLE"

    def __init__(self, message, facts=None):
        super().__init__(message)
        self.facts = facts or {}


def directory():
    """`lib/wflib/protocol.py` → 同级两层之上的 `protocol/`。"""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(os.path.dirname(here)), DIR_NAME)


def _load(name, root=None):
    path = os.path.join(root or directory(), f"{name}.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except OSError as exc:
        raise ProtocolError(f"protocol asset missing: {path}", {"asset": name, "path": path, "reason": str(exc)}) from exc
    except ValueError as exc:
        raise ProtocolError(f"protocol asset unreadable: {path}", {"asset": name, "path": path, "reason": str(exc)}) from exc
    if not isinstance(payload, dict):
        raise ProtocolError(f"protocol asset is not an object: {path}", {"asset": name, "path": path})
    version = payload.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ProtocolError(
            f"protocol asset schema_version mismatch: {path}",
            {"asset": name, "path": path, "expected": SCHEMA_VERSION, "actual": version},
        )
    return payload


# --------------------------------------------------------------------------
# 状态与转移
# --------------------------------------------------------------------------


class States:
    def __init__(self, payload):
        status = payload.get("status") or {}
        phase = payload.get("phase") or {}
        self.status_enum = tuple(status.get("enum") or ())
        self.status_initial = status.get("initial")
        self.status_display = dict(status.get("display") or {})
        self.phase_enum = tuple(phase.get("enum") or ())
        self.phase_initial = phase.get("initial")
        self.phase_display = dict(phase.get("display") or {})
        self.phase_model = payload.get("phase_model") or ""
        self.execution_candidate = payload.get("execution_candidate") or ""
        self.terminal = dict(payload.get("terminal") or {})
        self.transitions = tuple(payload.get("transitions") or ())
        self.legal_positions = dict(payload.get("legal_positions") or {})
        self.next_by_position = dict(payload.get("next_by_position") or {})
        self.next_by_mark = dict(payload.get("next_by_mark") or {})
        self._validate()

    def _validate(self):
        problems = []
        if self.status_enum != STATUS_VALUES:
            problems.append({"kind": "status_enum", "expected": list(STATUS_VALUES), "actual": list(self.status_enum)})
        if self.phase_enum != PHASE_VALUES:
            problems.append({"kind": "phase_enum", "expected": list(PHASE_VALUES), "actual": list(self.phase_enum)})
        if self.status_initial not in self.status_enum:
            problems.append({"kind": "status_initial", "actual": self.status_initial})
        if self.phase_initial not in self.phase_enum:
            problems.append({"kind": "phase_initial", "actual": self.phase_initial})
        if self.terminal.get("status") not in self.status_enum:
            problems.append({"kind": "terminal_status", "actual": self.terminal.get("status")})
        if not self.phase_model.strip():
            problems.append({"kind": "phase_model", "reason": "empty"})
        if not self.transitions:
            problems.append({"kind": "transitions", "reason": "empty"})
        required_next = {"session", "archived"}
        for status in self.status_enum:
            if status not in self.legal_positions:
                problems.append({"kind": "legal_positions", "missing_status": status})
        for entry in self.transitions:
            for position in list(entry.get("from") or ()) + list(entry.get("to") or ()):
                status = position.get("status")
                if status in self.status_enum and "phase" in position:
                    required_next.add(f"{status}/{position['phase']}")
                allowed = self.legal_positions.get(status)
                if allowed is None:
                    problems.append({"kind": "legal_positions", "missing_status": status})
                elif "phase" in position and position["phase"] not in allowed:
                    problems.append({"kind": "illegal_position", "id": entry.get("id"),
                                     "status": status, "phase": position.get("phase")})
        for key in sorted(required_next):
            if key not in self.next_by_position:
                problems.append({"kind": "next_by_position", "missing": key})
        for entry in self.transitions:
            name = entry.get("id") or "<unnamed>"
            if not entry.get("id") or not entry.get("action"):
                problems.append({"kind": "transition_shape", "id": name})
            for position in list(entry.get("from") or ()) + list(entry.get("to") or ()):
                if position.get("status") not in self.status_enum:
                    problems.append({"kind": "transition_status", "id": name, "actual": position.get("status")})
                if "phase" in position and position["phase"] not in self.phase_enum:
                    problems.append({"kind": "transition_phase", "id": name, "actual": position.get("phase")})
            for position in entry.get("to") or ():
                terminal = position.get("terminal")
                if terminal is not None and terminal not in (self.terminal.get("enum") or ()):
                    problems.append({"kind": "transition_terminal", "id": name, "actual": terminal})
        if problems:
            raise ProtocolError("protocol/states.json failed its own schema check", {"problems": problems})

    def next_for(self, status=None, phase=None, *, paused=False, suspended=False, approved=None):
        """`wf status` 的 `next` 唯一来源：挂起 > 暂停 > 位置 > 会话。

        `approved` 只对 `phase=plan` 有意义（None = 不求值，保持位置表原文）：
        批准是否覆盖当前 PRD 是位置表之外的事实，但**下一步的合法入口**由它决定——
        未批准（含 replan 后）是 `task-approve`，已批准是 `task-start`。两个文案仍取
        位置表的既有条目，不新增协议键（协议资产冻结不是这里改的理由：语义只借用既有文本）。
        """
        if suspended and "suspended" in self.next_by_mark:
            return self.next_by_mark["suspended"]
        if paused and "paused" in self.next_by_mark:
            return self.next_by_mark["paused"]
        if status == self.terminal.get("status"):
            return self.next_by_position["archived"]
        if status is not None and phase is not None:
            key = f"{status}/{phase}"
            if key in self.next_by_position:
                if phase == "plan" and approved is not None:
                    return self.next_by_position[
                        "in_progress/plan" if approved else "not_started/plan"]
                return self.next_by_position[key]
        return self.next_by_position["session"]


def next_for_task(task, *, approved=None):
    """任务对象的位置下一步（**唯一**的任务级投影）：`status`/恢复/回执共用一行实现。

    `task` 是记录本身（`status`/`phase`/`paused`/`suspended`）；`approved` 由调用方按
    `tasks._is_approved_plan` 给出（protocol 不读项目记录）。此前同一个调用分散在
    `cli.cmd_status`、`tasks.cmd_task_resume`、`gates.evaluate_cli` 等处，每处都要抄
    `status/phase/paused/suspended/approved` 五个实参——漏一个就得到与状态页不同的下一步
    （2026-12-13 收敛：多处「继续当前步骤」类空转文案都出自这种手抄）。
    """
    task = task if isinstance(task, dict) else {}
    return states().next_for(
        task.get("status"), task.get("phase"),
        paused=bool(task.get("paused")), suspended=bool(task.get("suspended")),
        approved=approved)


def run_view(ctx, run):
    """实例状态投影（**唯一实现**）：`status --run` 与 `gate --run` 共用的事实形状。

    此前该投影只写在 `cli.cmd_status` 里，`gate --run` 另判一次实例位置——归档后的游标任务
    会被重算成 `WF_APPROVAL_MISSING`（"归档后计划版本不再等于批准时的版本"是正常事实）。
    这里只做事实投影，不做业务判断：终态/暂停/结案模式/末步是否全部结案/游标。

    游标任务自身的终态事实（`cursor_task`）也在这里投影：`status --run` 与 `gate --run`
    必须对"游标任务已终态、记录组待提交"给出同一结论，并且知道**该用哪个入口续做**
    （正常归档 → `archive`，放弃 → `task-abandon`）。此前只有一个 `pending_record`
    布尔，于是放弃的实例被统一送去 `archive`（0.0.76 复现的 F04）。
    """
    from . import runs as runs_mod

    run = run if isinstance(run, dict) else {}
    from . import eligibility as eligibility_mod

    if not eligibility_mod.run_record(run)["schema_current"]:
        return {
            "id": run.get("id"),
            "schema_current": False,
            "invalid": True,
            "reason": (f"unsupported run schema_version {run.get('schema_version')!r}; "
                       f"current schema is {eligibility_mod.RUN_SCHEMA_VERSION}"),
            "terminal": run.get("terminal"),
            "paused": bool(run.get("paused")),
            "cursor": {"step_id": (run.get("cursor") or {}).get("step_id"),
                       "task_id": (run.get("cursor") or {}).get("task_id")},
            "cursor_task": None,
            "complete": False,
            "all_steps_settled": False,
        }
    cursor = run.get("cursor") or {}
    action = run.get("action") or {}
    _plan_path = ((action.get("inputs") or {}).get("plan")
                  if isinstance(action.get("inputs"), dict) else None)
    _closing_view = run.get("closing") if isinstance(run.get("closing"), dict) else {}
    _plan_recorded = bool(_closing_view.get("plan"))
    cursor_task = _cursor_task_view(ctx, cursor.get("task_id"))
    # 完成事实只有一个投影（`runs.instance_settlement`）：读取入口与执行入口不得对
    # "实例是否已完整持久化"给出相反结论（0.0.78 复现的 H02/H03/H04）。
    settlement = runs_mod.instance_settlement(ctx, run)
    return {
        "id": run.get("id"),
        "rework_mapping_pending": runs_mod.rework_mapping_pending(ctx.root, run),
        "terminal": run.get("terminal"),
        "paused": bool(run.get("paused")),
        "action_state": action.get("state"),
        "closing_mode": (run.get("closing") or {}).get("mode"),
        # 在途结案的续做材料：终止中断时恢复原计划（不需要重新预览/重新决定）。
        "plan_path": _plan_path,
        "plan_present": bool(_plan_path and os.path.isfile(str(_plan_path))),
        "plan_recorded": _plan_recorded,
        # 末步已结案的事实（与 advance 同一判定）：决定了下一步是 `run advance` 还是
        # `run finish`。
        "all_steps_settled": runs_mod.steps_all_recorded(ctx, run),
        "cursor": {"step_id": cursor.get("step_id"), "task_id": cursor.get("task_id")},
        "cursor_task": cursor_task,
        "cursor_task_record_pending": bool((cursor_task or {}).get("record_pending")),
        "cursor_task_record_unverifiable": bool((cursor_task or {}).get("record_unverifiable")),
        # 实例自身记录组与整体完成事实（终态 + 自身记录组 + 全部子对象记录组）。
        "record_pending": bool(settlement.get("record_pending")),
        "record_reason": settlement.get("record_reason"),
        # 自身记录组没闭合的**可执行**原因（缺件 / 身份不可能成立）：读取入口与执行入口
        # 必须给同一条出口，不能一边让去接管、一边让回去补授权（复核缺陷 2）。
        "record_missing": settlement.get("record_missing") or [],
        "record_unprovable": settlement.get("record_unprovable") or [],
        # 记录组已闭合但结案提交改了授权之外的路径（历史已污染、不隐式改写）：只给诊断。
        "record_scope_problem": settlement.get("record_scope_problem"),
        # 结案提交来源的分级证据：verified / violation / insufficient / not_applicable。
        # 证据不足（浅历史边界、合并压缩整合）不否定当前内容完整性，也不得据此宣称越权。
        "record_scope_evidence": settlement.get("record_scope_evidence"),
        "complete": bool(settlement.get("complete")),
        "closing_objects_missing": bool(settlement.get("closing_objects_missing")),
        "in_flight_tasks": [item.get("task") for item in settlement.get("in_flight") or []],
        # 实例下**所有**已归档对象（含被替换的旧任务、受控返工）的记录组状态：游标只指
        # 一个任务，但实例的持久化完成条件覆盖全部子对象（G01/G02/H02）。
        "pending_task_records": settlement.get("pending_task_records") or [],
        "violations": settlement.get("violations") or [],
    }


def _cursor_task_view(ctx, task_id):
    """游标任务的最小终态事实（只读；记录读不出来时如实返回 `unreadable`）。"""
    if not task_id:
        return None
    from . import tasks as tasks_mod

    try:
        task = tasks_mod.load_task(ctx.root, task_id)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        return {"id": task_id, "unreadable": True}
    if not isinstance(task, dict):
        return {"id": task_id, "unreadable": True}
    try:
        settlement = tasks_mod.settlement_facts(ctx.root, task)
    except Exception:      # noqa: BLE001
        settlement = {}
    return {"id": task_id, "status": task.get("status"), "terminal": task.get("terminal"),
            "record_pending": bool(settlement.get("pending_record")),
            "record_unverifiable": bool(settlement.get("unverifiable")),
            "record_state": settlement.get("state"),
            "record_reason": settlement.get("reason"),
            "resume": settlement.get("resume")}


def _cursor_task_pending(ctx, task_id):
    view = _cursor_task_view(ctx, task_id)
    return bool((view or {}).get("record_pending"))


# Finish 中交付内容/规范变化使旧 Check 失效时的下一步（唯一措辞）：位置表的 finish 文案
# 是"收工"（含"有缺项就补齐"），但 C1 已 false 时照它去试归档只会被 WF_CHECK_STALE 拒。
# `status --task` 与 `status --run` 共用这一句（2026-12-13：实例视图此前只给位置表文案，
# 与任务视图的"不要试归档探路"不同）。命令必须带 `--task <id>`（对象感知），
# 不保留"像命令却缺参数"的中间态。
def stale_check_next(task_id=None):
    target = f" --task {task_id}" if task_id else " --task <id>"
    return (f"检查已失效：先重跑 `wf task-check{target}` 修复并重检，"
            "再考虑归档（不要试归档探路）")

# 显式请求的实例记录**不在这份检出里**（未提交的记录、克隆、id 打错）时的下一步。
# 与 `STALE_CHECK_NEXT` 同性质：`status` 的 next 只能来自位置表或这里的单一措辞，
# 不在命令里手写（2026-12-14 K01：干净克隆必须与原目录对同一实例给出同一完成结论，
# 读不到记录只可能"不完整"，因此这条出口指向只读核对，不指向任何"补记录"的写入）。
MISSING_RUN_NEXT = ("核对实例 id 与部署来源；记录确实不在这份检出时由人走 `wf inspect` "
                    "核对历史，不要靠新建对象补")


MISSING_FINAL_RUN_GROUP = "closed run record lacks its fixed record group"
MISSING_FINAL_RUN_GROUP_NEXT = ("结案记录缺固定记录组，无法核实已完成。先用 `wf inspect` 核对历史，"
                                "有可证明的原记录时由人按 repair 恢复。")


def next_for_run(run_facts, task_facts, *, approved=None, check_valid=None):
    """实例对象的位置下一步（**唯一**的实例级投影）：`status --run`/`gate --run` 共用。

    - 游标任务的记录组待提交 → 续做归档（可恢复态，不是异常终止）；
    - 实例暂停 → 先恢复；实例已终态但记录组还在 `persist_pending` → 补授权续做提交；
    - 游标指向任务且该任务还在途 → 推进那个任务（四阶段的下一步仍由任务状态表给，
      `approved` 与任务绑定同一口径传入，避免已批准的任务被提示再批准）；
    - 其余情况（尚未生成任务、人判步骤、可略步骤、任务已归档待结案）→ `run advance`。
    """
    run = run_facts if isinstance(run_facts, dict) else {}
    task_facts = task_facts if isinstance(task_facts, dict) else {}
    if not run:
        return None
    run_id = run.get("id")
    _run_tail = f" --run {run_id}" if run_id else " --run <id>"

    def _run_cmd(name):
        return f"run {name}{_run_tail}"

    if run.get("record_reason") == MISSING_FINAL_RUN_GROUP:
        return MISSING_FINAL_RUN_GROUP_NEXT
    if run.get("violations"):
        return ("实例下有关联任务存在已证明的不合规归档提交（见 facts.run.violations）："
                "按 `wf inspect` 只读核对任务记录与完整提交区间，由人合法处置后重新核实；"
                "不得把该步骤当作已完成，也不要重复 archive")
    _scope_evidence = run.get("record_scope_evidence") or {}
    if _scope_evidence.get("state") == "violation":
        return ("结案提交的内容/范围与授权或预检不一致（见 facts.run.record_scope_evidence）："
                "先由人处置该提交——恢复原字节/回退该提交，或重新确认；处置前不得把实例当作"
                "正常完成，也不要重入原结案命令")
    if run.get("cursor_task_record_pending"):
        resume = (run.get("cursor_task") or {}).get("resume") or {}
        if resume.get("operation") in ("task-abandon", "task-replace"):
            return ("游标任务已异常归档（放弃）、记录组未入库：先重入 "
                    f"`{resume.get('command')}` 续做记录组提交（原决定与逐项处置都在记录里，"
                    f"不需要重新决定），再按实例处置继续（`{_run_cmd('terminate')}`）；"
                    "不要用 archive（它只续做正常归档），也不要用 advance")
        _cursor_task = ((run.get("cursor_task") or {}).get("id")
                        or (run.get("cursor") or {}).get("task_id"))
        _archive_cmd = (f"archive --task {_cursor_task}" if _cursor_task
                        else "archive --task <id>")
        return (f"游标任务终态已落、记录组未入库：先重入 `{_archive_cmd}` 续做记录组提交，"
                f"再按实例推进（不要用 `{_run_cmd('terminate')}`）")
    if run.get("cursor_task_record_unverifiable"):
        reason = ((run.get("cursor_task") or {}).get("record_reason")
                  or "记录不在 HEAD、工作树也没有差异")
        return ("游标任务的归档记录不可核实（" + str(reason) + "）：按 `inspect` 的治理问题"
                "核对归档目录与历史；不要重复归档，也不要把实例当作已完整持久化")
    _pending_children = [item for item in (run.get("pending_task_records") or [])
                         if isinstance(item, dict)]
    if _pending_children:
        _first = _pending_children[0]
        _resume = _first.get("resume") or {}
        _extra = ("" if len(_pending_children) == 1
                  else f"（另有 {len(_pending_children) - 1} 个，见 pending_task_records）")
        if _resume.get("command"):
            if run.get("terminal"):
                _mode = _run_cmd("terminate" if run.get("closing_mode") == "abnormal"
                                 else "finish")
                return ("实例已落终态，但有关联任务的记录组未入库：先重入 `" +
                        str(_resume["command"]) + "` 续做记录组提交" + _extra +
                        "；补齐后重入 `" + _mode + "` 核对（不要把它当作已完整持久化）")
            # 在途实例：子对象记录组未闭合是**可恢复态**，不是"整个实例该终止"。
            # 统一按 terminal=abnormal 推断"必须终止"会把仍有合法继任者的实例送进
            # run terminate（0.0.78 复现的 H06）。
            return ("实例下有关联任务的记录组未入库：先重入 `" + str(_resume["command"]) +
                    "` 续做记录组提交" + _extra +
                    "；补齐后继续当前步骤（不要终止仍可继续的实例）")
        _reason = _first.get("reason") or "记录不在 HEAD、工作树也没有差异"
        return ("实例下有关联任务的归档记录不可核实（" + str(_reason) + "）：按 `inspect` 的治理"
                "问题核对归档目录与历史；不要重复 archive，也不要把实例当作已完整持久化")
    if run.get("terminal"):
        if run.get("record_scope_problem"):
            return ("结案提交里包含授权范围之外的路径（`closing.commit_grants` 之外），"
                    "历史不做隐式改写：按 `wf inspect` 只读核对这笔提交，由人决定 "
                    "`git revert`/重置或另行处置后再判断实例状态")
        if run.get("record_pending") or run.get("action_state") == "persist_pending":
            if run.get("record_unprovable"):
                return ("记录组的成员身份无法用 Git 内容证明（换行/过滤器转换，或记录的摘要不是"
                        "仓库形态）：补授权补不回来。先 `wf inspect` 只读核对，再由人 "
                        f"`{_run_cmd('terminate')}` 接管（异常终止，如实记录为异常收尾）")
            if run.get("record_missing"):
                return ("记录组缺件：按 `wf inspect` 核对缺失文件；缺件不能靠补授权补齐，"
                        f"也不能靠新建对象补；确实补不回来时由人 `{_run_cmd('terminate')}` 接管"
                        "（异常终止，如实记录）")
            if run.get("closing_mode") == "abnormal":
                return ("实例已异常终止但记录组尚未提交：按 "
                        f"`{_run_cmd('terminate')}` 的处置/授权续做提交"
                        f"（不要用 `{_run_cmd('finish')}`）")
            return ("实例已结束但记录组尚未提交：按 "
                    f"`{_run_cmd('finish')} --draft` 的记录组补 commit 授权后"
                    f"重入 `{_run_cmd('finish')}` 续做提交")
        if run.get("complete") is False:
            # 终态已落、实例记录组已入库，但子对象记录组还没闭合：不得说"已结束"。
            # 只在投影**明确**给出 False 时这样说：缺该事实（旧调用面/夹具）不构成未完成。
            _first = (run.get("pending_task_records") or [{}])[0]
            _resume = (_first.get("resume") or {}).get("command") or _run_cmd("terminate")
            _mode = _run_cmd("terminate" if run.get("closing_mode") == "abnormal" else "finish")
            return ("实例已落终态，但子任务记录组未闭合：先按 `" + str(_resume) +
                    "` 续做记录组提交，再重入 `" + _mode + "` 核对（不要把它当作已完整持久化）")
        _scope_evidence = run.get("record_scope_evidence") or {}
        if _scope_evidence.get("resolved_violation"):
            return ("实例已结束，记录组内容身份与完成判据一致；历史上已证明的提交偏离已由人"
                    "合法处置并经当前 HEAD/Index/工作树内容核实（见 facts.run.record_scope_evidence）："
                    f"只读 `{_run_cmd('locate')}` 查看结果；历史事实保留，不自动删除，"
                    "也不要据此重复提交")
        if _scope_evidence.get("state") == "insufficient":
            # 当前内容完整性成立，但结案提交的来源不可证明（浅历史边界/合并压缩整合）：
            # 不再建议 revert，也不要求补提交；要来源证明只能换完整历史核对。
            return ("实例已结束，记录组内容身份与完成判据一致；本检出无法证明结案提交的来源"
                    "（浅历史边界或合并/压缩整合，父提交不可达或混入别的历史）：只读 "
                    f"`{_run_cmd('locate')}` 查看结果；需要来源证明时在完整历史上核对，"
                    "不要据此 revert、重置或改写已完成记录")
        return f"实例已结束：只读 `{_run_cmd('locate')}` 查看结果"
    if run.get("closing_mode"):
        if run.get("closing_mode") == "abnormal":
            import shlex

            _plan = run.get("plan_path")
            if _plan and run.get("plan_present", True):
                _cmd = f"`run terminate --run {run.get('id')} --plan {shlex.quote(str(_plan))}`"
            elif run.get("plan_recorded", True):
                # 临时计划文件丢失但 closing 记录里固定了同一份计划：按记录续做，
                # 不再重复一个不存在的绝对路径。
                _cmd = f"`{_run_cmd('terminate')}`"
            else:
                _cmd = (f"`{_run_cmd('terminate')} --preview`（临时计划文件缺失且"
                        "记录里没有可重建计划：按预览补齐原计划材料）")
            return (f"实例正在结案（异常终止未完成）：用 {_cmd} 续做同一计划"
                    "（原计划即可，不需要重新预览/重新决定）；不用 advance")
        return f"实例正在结案：用 `{_run_cmd('finish')}` 续做结案，不用 advance"
    if run.get("paused"):
        return f"用 `{_run_cmd('resume')}` 恢复实例后继续（已暂停：不要用 advance 绕过）"
    if run.get("all_steps_settled"):
        return (f"所有步骤已记录结果：用 `{_run_cmd('finish')}`（先 `--draft` 取记录组）正常结束，"
                f"或 `{_run_cmd('terminate')}` 异常终止")
    if task_facts.get("status") and task_facts.get("status") != "archived":
        phase = task_facts.get("phase")
        # 暂停/挂起交给位置表（恢复优先）；finish 且 C1 失效时给同一句"先重检"，
        # 与 `status --task` 的投影逐字一致（I02：允许粒度不同，不允许结论冲突）。
        if phase == "finish" and check_valid is False \
                and not task_facts.get("paused") and not task_facts.get("suspended"):
            return stale_check_next(task_facts.get("id")
                                    or (run.get("cursor") or {}).get("task_id"))
        if phase in ("plan", "execute", "check", "finish"):
            return states().next_for(
                task_facts.get("status"), phase, paused=bool(task_facts.get("paused")),
                suspended=bool(task_facts.get("suspended")), approved=approved)
    return f"`{_run_cmd('advance')}`（实例游标的下一步：生成/结案当前步骤）"


# --------------------------------------------------------------------------
# 「收工」的下一步文案（唯一实现）
# --------------------------------------------------------------------------
# 收工入口是**宿主 skill** `wf-finish`（人显式调用），不是 `wf` 子命令；`wf` 侧的归档
# 命令是 `archive`。此前多处 `next_` 只写「finish（wf-finish）」，终验主链实例据此
# `wf help finish` 得到 unknown subcommand（2026-11-28）。需要写"请人收工"的入口共用
# 这一句，避免各写一份再漂。
FINISH_NEXT = "由人调用 wf-finish 收工（宿主 skill；归档命令是 `archive --task <id>`）"


# --------------------------------------------------------------------------
# 原因码、阈值、脱敏
# --------------------------------------------------------------------------


def _codes(payload):
    raw = payload.get("codes") or {}
    if not raw:
        raise ProtocolError("protocol/codes.json has no codes", {"asset": "codes"})
    table = {}
    problems = []
    for name, entry in raw.items():
        tier = (entry or {}).get("tier")
        if tier not in TIER_VALUES:
            problems.append({"code": name, "reason": "tier", "actual": tier})
            continue
        if not (entry.get("exit") or "").strip():
            problems.append({"code": name, "reason": "exit empty"})
        if tier != "pass" and not (entry.get("prohibited_repairs") or "").strip():
            problems.append({"code": name, "reason": "prohibited_repairs empty"})
        table[name] = (tier, entry.get("exit") or "", entry.get("prohibited_repairs"))
    if problems:
        raise ProtocolError("protocol/codes.json failed its own schema check", {"problems": problems})
    return table


def _thresholds(payload):
    raw = payload.get("keys") or {}
    if not raw:
        raise ProtocolError("protocol/thresholds.json has no keys", {"asset": "thresholds"})
    problems = []
    for name, entry in raw.items():
        entry = entry or {}
        kind = entry.get("type")
        if kind not in ("positive_int", "bool", "int_zero_unbounded", "optional_path", "enum"):
            problems.append({"key": name, "reason": "type", "actual": kind})
        if kind in ("positive_int", "int_zero_unbounded", "bool") and "default" not in entry:
            problems.append({"key": name, "reason": "default missing"})
        if kind == "enum":
            values = entry.get("values")
            if not isinstance(values, list) or not values or len(set(values)) != len(values):
                problems.append({"key": name, "reason": "enum values must be a non-empty unique list"})
            elif entry.get("default") not in values:
                problems.append({"key": name, "reason": "enum default must be one of values"})
    if problems:
        raise ProtocolError("protocol/thresholds.json failed its own schema check", {"problems": problems})
    return dict(raw)


def _redaction(payload):
    rules = payload.get("rules") or []
    if payload.get("direction") != "strictly-tighten":
        raise ProtocolError(
            "protocol/redaction.json direction must stay 'strictly-tighten'",
            {"direction": payload.get("direction")},
        )
    if not rules:
        raise ProtocolError("protocol/redaction.json has no rules", {"asset": "redaction"})
    return dict(payload)


_STATES = None
_CODES = None
_THRESHOLDS = None
_REDACTION = None


def states(root=None):
    global _STATES
    if _STATES is None or root is not None:
        value = States(_load("states", root))
        if root is not None:
            return value
        _STATES = value
    return _STATES


def codes(root=None):
    global _CODES
    if _CODES is None or root is not None:
        value = _codes(_load("codes", root))
        if root is not None:
            return value
        _CODES = value
    return _CODES


def thresholds(root=None):
    global _THRESHOLDS
    if _THRESHOLDS is None or root is not None:
        value = _thresholds(_load("thresholds", root))
        if root is not None:
            return value
        _THRESHOLDS = value
    return _THRESHOLDS


def project_data(root=None):
    """项目数据（不是框架自有资产）的路径集合：前缀 + 具体文件。

    集合只在本文件声明一次——此前散在 `scope.vendor_assets` 的前缀元组里，
    已因此漏过 `.wf/spec/`（第二轮审查）。新增一类项目数据只改 protocol，不改代码。
    """
    payload = _load("project_data", root) or {}
    return {
        "prefixes": tuple(payload.get("prefixes") or ()),
        "files": tuple(payload.get("files") or ()),
    }


def redaction(root=None):
    global _REDACTION
    if _REDACTION is None or root is not None:
        value = _redaction(_load("redaction", root))
        if root is not None:
            return value
        _REDACTION = value
    return _REDACTION
