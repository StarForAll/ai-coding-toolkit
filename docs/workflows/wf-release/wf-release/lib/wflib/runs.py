"""runs.py — 用户工作流定义与实例（机制稿 §7）。

已交付：**定义静态校验**（§7.2，`definition validate`，无准备记录）与**实例创建/推进/暂停/恢复/结束/异常终止**
（`run *`）。准备记录已退役（2026-12-11）：`.wf/preparations/` 不再是项目数据，残留目录按外来路径报告（不写、不进门禁）。实现边界（异步验证、
定义内动作的承载等）见实现稿「已知边界」节，不在本模块伪装成能力不可用。

静态校验只做**可机械判定**的部分：格式与 schema、局部 id 与保留前缀、引用来源与顺序、
路径边界、required/skip 与替代映射、完成/验证/人判声明。定义写得够不够清楚、某个 skip
条件该不该被认可，是人的判断，不在这里。
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import uuid

from . import actions as actions_mod, assets, codes, decisions as decisions_mod, eligibility, records
from . import protocol as protocol_mod
from .paths import join

RUN_SCHEMA_VERSION = eligibility.RUN_SCHEMA_VERSION

DEFINITION_MARKER = "<!-- wf-definition:v1 -->"
USER_WORKFLOWS_REL = ".wf/user-workflows"
RUNS_REL = ".wf/workflow-runs"


def artifact_root(run_id, step_id):
    """实例/步骤专属产物根的仓库相对路径（机制稿 §7.1、实现稿 §2 的布局唯一定义）。

    `step_artifact` 一律解析到 `<实例产物根>/<step-id>/`：同名产物在不同实例、不同步骤之间
    不共用一个路径，因此上一轮/其他实例留下的文件不会冒充本次产物（r3 后续审查 a.3）。
    """
    return f"{RUNS_REL}/{run_id}/artifacts/{step_id}"


ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
# 这两个前缀由机制稿 §1.3 保留给人判点来源识别（定义里的人判点不得占用）
RESERVED_HUMAN_POINT_PREFIXES = ("plan-q-",)
INPUT_TYPES = ("text", "path", "artifact_ref", "secret_ref")
STEP_TYPES = ("task", "human")
TASK_KINDS = ("ordinary", "initialize", "bootstrap")
OUTPUT_KINDS = ("delivery", "step_artifact")
REFERENCE_SOURCES = ("existing_project", "current_plan", "prior_step")
CONSUME_POINTS = ("start", "check", "finish")
# 输入/产物的 `from` 取值域（机制稿 §7.1 的表；消费者只接受这五个）
FROM_KINDS = ("input", "project", "secret_ref", "step", "action")


class DefinitionError(Exception):
    def __init__(self, code, facts=None, next_=None):
        super().__init__(code)
        self.code = code
        self.facts = facts or {}
        self.next = next_


def _write_draft_file(ctx, args, skeleton, default_name):
    """把 draft 骨架写到 `--out`（相对路径按项目根），返回 (path, error)。

    这三个 draft 入口没有任务目录（维护面），落点按项目根解析并限制在项目内；
    默认不覆盖已有文件（与其它 draft 同口径），覆盖须显式 `--force`。
    """
    out = args.value("--out")
    if not out:
        return None, None
    candidate = out if os.path.isabs(out) else os.path.join(ctx.root, out)
    root_real = os.path.realpath(ctx.root)
    cand_real = os.path.realpath(candidate)
    if not (cand_real == root_real or cand_real.startswith(root_real + os.sep)):
        return None, {"reason": "draft --out must stay inside the project", "path": out}
    if os.path.isdir(candidate):
        return None, {"reason": "draft --out must name a file, not a directory", "path": out}
    # 2026-12-04 盲审（r42 P3）：草稿落点只允许运行态目录——否则 `--force` 能覆盖框架资产
    # 或业务文件（实测可把 `.wf/protocol/codes.json` 写成草稿）。
    _rel = os.path.relpath(cand_real, root_real).replace(os.sep, "/")
    if not _rel.startswith(".wf/.runtime/"):
        return None, {"reason": "draft --out must stay under .wf/.runtime/",
                      "path": out,
                      "exits": ["把 --out 改到 .wf/.runtime/<name>.json（运行态、已被 gitignore）"]}
    if os.path.exists(candidate) and os.path.getsize(candidate) > 0 and not args.flag("--force"):
        return None, {"reason": "draft target exists; remove it or pass --force", "path": out}
    os.makedirs(os.path.dirname(candidate) or ctx.root, exist_ok=True)
    records.write_json(candidate, skeleton)
    return candidate, None


def _problem(stage, reason, location="definition", **extra):
    return dict({"stage": stage, "location": location, "reason": reason}, **extra)


def _run_id_or_binding(ctx, args):
    """`--run` 缺省时只回落到显式对象键（不读持久绑定/默认指针）。

    2026-12-04 盲审（r45 P1）：文档曾误写“可省略 --run”，实现此前强制显式 id，
    而入口自己的 next 又写成省略形态——等于让唯一判定源给出必然被拒的命令。

    S1b：身份复用歧义已退役；对象由显式 `--run` 给出，绑定文件已不再读取。
    """
    run_id = args.value("--run")
    if run_id:
        return run_id
    # 2026-12-05 盲审（r53 F2）：模块级从未 import `session_mod`，这里抛 NameError 又被
    # `except Exception` 吞掉 → 回退永远返回 None，文档写的裸 `run advance` 必然被拒。
    from . import session as session_mod
    try:
        obj = session_mod.object_ref(ctx.key()) or {}
    except Exception:      # noqa: BLE001 — 无对象就按未提供处理
        obj = {}
    if obj.get("kind") == "run" and obj.get("id"):
        return obj.get("id")
    return None


def run_path(root, run_id):
    return join(root, f".wf/workflow-runs/{run_id}.json")


def load_run(root, run_id):
    if not run_id:
        return None
    return records.load_json(run_path(root, run_id))


def _require_current_run_schema(run, run_id):
    if not isinstance(run, dict):
        return
    if run.get("schema_version") != RUN_SCHEMA_VERSION:
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": "unsupported run schema_version",
            "run": run_id, "record_schema": run.get("schema_version"),
            "current_schema": RUN_SCHEMA_VERSION,
            "exits": ["旧 schema 实例不提供兼容或迁移；由人核对后重建当前 schema 实例"]})
    problem = actions_mod.record_action_problem(run)
    if problem:
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": problem, "run": run_id,
            "exits": ["动作步骤在当前 schema 只接受 `{id,state}` 对象列表（pending/done）；"
                      "字符串步骤旧写法不再接受",
                      "由人用 `wf inspect` 核对实例记录后按当前入口重建，不要手工改写步骤形状"]})


def _require_current_task_schema(task, task_id):
    if not isinstance(task, dict):
        return
    if task.get("schema_version") != eligibility.TASK_SCHEMA_VERSION:
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": "unsupported task schema_version",
            "task": task_id, "record_schema": task.get("schema_version"),
            "current_schema": eligibility.TASK_SCHEMA_VERSION,
            "exits": ["旧 schema 任务不提供兼容或迁移；由人核对后重建当前 schema 任务"]})
    problem = actions_mod.record_action_problem(task)
    if problem:
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": problem, "task": task_id,
            "exits": ["动作步骤在当前 schema 只接受 `{id,state}` 对象列表（pending/done）；"
                      "字符串步骤旧写法不再接受",
                      "由人用 `wf inspect` 核对任务记录后按当前入口重建，不要手工改写步骤形状"]})


def save_run(root, run):
    """写回实例记录（调用方负责锁与对象键核对）。"""
    records.write_json(run_path(root, run.get("id")), run)
    return run


def iter_runs(root):
    """枚举实例记录（只读）。

    读不出的记录**不当作不存在**：调用方拿到 `(None, path)` 时必须报 unknown，
    否则「悬空 run_id」会被当成「不是实例任务」而错误放行（机制稿 §6.1 独立接续资格）。
    """
    import os

    directory = join(root, RUNS_REL)
    if not os.path.isdir(directory):
        return []
    found = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        try:
            record = records.load_json(path)
        except records.RecordInvalid:
            # 无关实例记录损坏只影响它自己；调用方拿到 (None, path) 后按“未知”
            # 跳过，不得让普通任务的归属反查被一个坏文件全局阻断（§1.1）。
            record = None
        found.append((record, path))
    return found


# 独立接续资格（机制稿 §6.1）的对象面判定结果。**唯一实现**：
# `cli._eligible_task_bind` 用它决定放行/拒绝，`cli.cmd_ready` 用它归组与给阻断项。
BINDING_NONE = "no_run"
BINDING_IN_FLIGHT = "in_flight"
BINDING_NORMAL = "run_ended_normal"
BINDING_ABNORMAL_LICENSED = "run_abnormal_licensed"
BINDING_ABNORMAL_UNLICENSED = "run_abnormal_unlicensed"
BINDING_MISSING = "run_record_missing"


def binding_state(root, task):
    """任务在实例轴上的可接续状态：`{state, run_id, run, permission}`。"""
    run_id = (task or {}).get("run_id")
    if not run_id:
        return {"state": BINDING_NONE, "run_id": None, "run": None, "permission": None}
    run = load_run(root, run_id)
    if run is None:
        return {"state": BINDING_MISSING, "run_id": run_id, "run": None, "permission": None}
    terminal = run.get("terminal")
    if terminal == "normal":
        return {"state": BINDING_NORMAL, "run_id": run_id, "run": run, "permission": None}
    if terminal == "abnormal":
        permission = task.get("independent_resume") or {}
        licensed = bool(permission.get("decision") and permission.get("termination_action"))
        return {"state": BINDING_ABNORMAL_LICENSED if licensed else BINDING_ABNORMAL_UNLICENSED,
                "run_id": run_id, "run": run, "permission": permission or None}
    return {"state": BINDING_IN_FLIGHT, "run_id": run_id, "run": run, "permission": None}


def definition_path(root, workflow_id):
    return join(root, f"{USER_WORKFLOWS_REL}/{workflow_id}.md")


def definition_drift(root, run):
    """在途实例的源定义字节与固定快照是否已不同（只读事实，不改实例）。"""
    definition = (run or {}).get("definition") or {}
    workflow_id = definition.get("workflow_id")
    pinned = definition.get("digest")
    if not workflow_id or not pinned:
        return None
    absolute = definition_path(root, workflow_id)
    if not os.path.isfile(absolute):
        return None
    relative = os.path.relpath(absolute, str(root)).replace(os.sep, "/")
    current = _content_identity_digest(root, relative, pinned)
    if current == pinned:
        return None
    return {"workflow_id": workflow_id, "pinned": pinned, "current": current}


def _definition_text(root, workflow_id):
    path = definition_path(root, workflow_id)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read(), path
    except OSError:
        return None, path


def parse_definition(text):
    """解析 `<!-- wf-definition:v1 -->` 与其**紧邻**的 `json` 围栏（机制稿 §7.1）。

    只解析那一个机读块，不对 Markdown 求值；标记重复、围栏不紧邻、JSON 不可解析都是结构问题。
    """
    problems = []
    if not isinstance(text, str) or not text.strip():
        return None, [_problem(1, "definition file is empty")]
    count = text.count(DEFINITION_MARKER)
    if count == 0:
        return None, [_problem(1, "definition marker missing", marker=DEFINITION_MARKER)]
    if count > 1:
        return None, [_problem(1, "definition marker must be unique", count=count)]
    after = text.split(DEFINITION_MARKER, 1)[1]
    lines = after.splitlines()
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines) or not lines[index].strip().startswith("```"):
        return None, [_problem(1, "machine-readable block must directly follow the marker")]
    fence = lines[index].strip()
    if fence not in ("```json", "```"):
        return None, [_problem(1, "block right after the marker must be a json fence", fence=fence)]
    body = []
    closed = False
    for line in lines[index + 1:]:
        if line.strip().startswith("```"):
            closed = True
            break
        body.append(line)
    if not closed:
        return None, [_problem(1, "json fence is not closed")]
    try:
        doc = json.loads("\n".join(body))
    except ValueError as exc:
        return None, [_problem(1, f"machine-readable block is not valid JSON: {exc}")]
    if not isinstance(doc, dict):
        return None, [_problem(1, "definition root must be an object")]
    problems.extend(_schema_problems(doc))
    return doc, problems


def _schema_problems(doc):
    """第 1 阶段：格式与 schema（含局部 id 的字符集）。"""
    problems = []
    if doc.get("format_version") != 1:
        problems.append(_problem(1, "format_version must be 1", "format_version",
                                 got=doc.get("format_version")))
    workflow_id = doc.get("workflow_id")
    if not isinstance(workflow_id, str) or not ID_RE.match(workflow_id):
        problems.append(_problem(1, "workflow_id must match [a-z][a-z0-9-]{0,63}", "workflow_id",
                                 got=workflow_id))
    version = doc.get("content_version")
    if not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        problems.append(_problem(1, "content_version must be a positive integer", "content_version",
                                 got=version))
    for field in ("purpose", "applicability"):
        value = doc.get(field)
        if not isinstance(value, str) or not value.strip():
            problems.append(_problem(1, f"{field} must be non-empty text", field))
    inputs = doc.get("inputs", {})
    if not isinstance(inputs, dict):
        problems.append(_problem(1, "inputs must be an object", "inputs"))
        inputs = {}
    for name, spec in inputs.items():
        where = f"inputs.{name}"
        if not isinstance(spec, dict):
            problems.append(_problem(1, "input declaration must be an object", where))
            continue
        if spec.get("type") not in INPUT_TYPES:
            problems.append(_problem(1, f"input type must be one of {list(INPUT_TYPES)}", where,
                                     got=spec.get("type")))
        if not isinstance(spec.get("required"), bool):
            problems.append(_problem(1, "input required must be a boolean", where))
        if not isinstance(spec.get("description"), str) or not spec.get("description").strip():
            problems.append(_problem(1, "input description must be non-empty text", where))
    steps = doc.get("steps")
    if not isinstance(steps, list) or not steps:
        problems.append(_problem(1, "steps must be a non-empty ordered array", "steps"))
        steps = []
    completion = doc.get("completion")
    if not isinstance(completion, list) or not completion or any(
            not isinstance(item, str) or not item.strip() for item in completion):
        problems.append(_problem(1, "completion must be a non-empty array of non-empty text",
                                 "completion"))
    return problems


def _local_id_problems(doc):
    """第 2 阶段：id 唯一（步骤、动作、人判点、产物、验证）。"""
    problems = []
    seen_steps = set()
    for index, step in enumerate(doc.get("steps") or []):
        where = f"steps[{index}]"
        if not isinstance(step, dict):
            problems.append(_problem(2, "step must be an object", where))
            continue
        step_id = step.get("id")
        if not isinstance(step_id, str) or not ID_RE.match(step_id):
            problems.append(_problem(2, "step id must match [a-z][a-z0-9-]{0,63}", where,
                                     got=step_id))
        elif step_id in seen_steps:
            problems.append(_problem(2, "step id must be unique", where, id=step_id))
        else:
            seen_steps.add(step_id)
        if step.get("type") not in STEP_TYPES:
            problems.append(_problem(2, f"step type must be one of {list(STEP_TYPES)}", where,
                                     got=step.get("type")))
        if not isinstance(step.get("title"), str) or not step.get("title", "").strip():
            problems.append(_problem(2, "step title must be non-empty text", where))
        if not isinstance(step.get("required", True), bool):
            problems.append(_problem(2, "step required must be a boolean", where))
        seen_points = set()
        for point in step.get("human_points") or []:
            point_where = f"{where}.human_points"
            if not isinstance(point, dict):
                problems.append(_problem(2, "human point must be an object", point_where))
                continue
            point_id = point.get("id")
            if not isinstance(point_id, str) or not ID_RE.match(point_id):
                problems.append(_problem(2, "human point id must match [a-z][a-z0-9-]{0,63}",
                                         point_where, got=point_id))
                continue
            if point_id.startswith(RESERVED_HUMAN_POINT_PREFIXES):
                problems.append(_problem(2, "human point id uses a reserved prefix", point_where,
                                         id=point_id, reserved=list(RESERVED_HUMAN_POINT_PREFIXES)))
            if point_id in seen_points:
                problems.append(_problem(2, "human point id must be unique within the step",
                                         point_where, id=point_id))
            seen_points.add(point_id)
            if not isinstance(point.get("question"), str) or not point.get("question", "").strip():
                problems.append(_problem(2, "human point question must be non-empty text",
                                         point_where, id=point_id))
            # 人判点可带选项（`skip.decision_point` 要靠它判定"答复是否允许略过"）；
            # 之前闭集只允许 id/question，补上选项反而被拒（r3 后续审查 b.5）。
            if "choices" in point:
                choices = point.get("choices")
                if (not isinstance(choices, list) or len(choices) < 2
                        or not all(isinstance(item, str) and item.strip() for item in choices)):
                    problems.append(_problem(2, "human point choices must be >=2 non-empty strings",
                                             point_where, id=point_id, got=choices))
        seen_outputs = set()
        for output in step.get("outputs") or []:
            output_where = f"{where}.outputs"
            if not isinstance(output, dict):
                problems.append(_problem(2, "output must be an object", output_where))
                continue
            output_id = output.get("id")
            if not isinstance(output_id, str) or not ID_RE.match(output_id):
                problems.append(_problem(2, "output id must match [a-z][a-z0-9-]{0,63}",
                                         output_where, got=output_id))
            elif output_id in seen_outputs:
                problems.append(_problem(2, "output id must be unique within the step",
                                         output_where, id=output_id))
            else:
                seen_outputs.add(output_id)
            if output.get("kind") not in OUTPUT_KINDS:
                problems.append(_problem(2, f"output kind must be one of {list(OUTPUT_KINDS)}",
                                         output_where, got=output.get("kind")))
            if "required" in output and not isinstance(output.get("required"), bool):
                problems.append(_problem(2, "output required must be a boolean", output_where,
                                         got=output.get("required")))
        seen_actions = set()
        for action in step.get("actions") or []:
            action_where = f"{where}.actions"
            if not isinstance(action, dict):
                problems.append(_problem(2, "action must be an object", action_where))
                continue
            action_id = action.get("id")
            if not isinstance(action_id, str) or not ID_RE.match(action_id):
                problems.append(_problem(2, "action id must match [a-z][a-z0-9-]{0,63}",
                                         action_where, got=action_id))
            elif action_id in seen_actions:
                problems.append(_problem(2, "action id must be unique within the step",
                                         action_where, id=action_id))
            else:
                seen_actions.add(action_id)
            if not isinstance(action.get("text"), str) or not action.get("text", "").strip():
                problems.append(_problem(2, "action text must be non-empty text", action_where,
                                         id=action_id))
        seen_verifications = set()
        for verification in step.get("verifications") or []:
            verification_where = f"{where}.verifications"
            if not isinstance(verification, dict):
                problems.append(_problem(2, "verification must be an object", verification_where))
                continue
            verification_id = verification.get("id")
            if not isinstance(verification_id, str) or not ID_RE.match(verification_id):
                problems.append(_problem(2, "verification id must match [a-z][a-z0-9-]{0,63}",
                                         verification_where, got=verification_id))
            elif verification_id in seen_verifications:
                problems.append(_problem(2, "verification id must be unique within the step",
                                         verification_where, id=verification_id))
            else:
                seen_verifications.add(verification_id)
    return problems


def _step_index(doc):
    """`{step_id: 序号}`：顺序边界（`from: step` 只能引用更早的步骤）靠它判。"""
    return {step.get("id"): index for index, step in enumerate(doc.get("steps") or [])
            if isinstance(step, dict) and isinstance(step.get("id"), str)}


def _reference_problems(doc):
    """第 3 阶段：引用来源与顺序（机制稿 §7.1 的 `from`/验证声明两张表）。"""
    problems = []
    inputs = doc.get("inputs") or {}
    order = _step_index(doc)
    for index, step in enumerate(doc.get("steps") or []):
        if not isinstance(step, dict):
            continue
        step_id = step.get("id")
        where = f"steps[{index}]"
        action_order = {action.get("id"): position
                        for position, action in enumerate(step.get("actions") or [])
                        if isinstance(action, dict)}
        for entry in step.get("inputs") or []:
            problems.extend(_from_problems(entry, where, inputs, step_id, order, action_order,
                                           doc=doc))
        for position, action in enumerate(step.get("actions") or []):
            if not isinstance(action, dict):
                continue
            for entry in action.get("inputs") or []:
                problems.extend(_from_problems(entry, f"{where}.actions[{position}]", inputs,
                                               step_id, order, action_order, doc=doc,
                                               consumer_position=position))
        for position, verification in enumerate(step.get("verifications") or []):
            if not isinstance(verification, dict):
                continue
            problems.extend(_verification_problems(verification,
                                                   f"{where}.verifications[{position}]",
                                                   step_id, order, action_order))
        # 机制稿 §7.1：`skip` 在必需项为 null，**可略项为 {condition, decision_point, downstream}**。
        # 步骤与动作的 required/skip 声明统一由第 5 阶段 `_skip_problems` 核，避免两处各判一次。
        if step.get("type") == "task" and step.get("task_kind") not in TASK_KINDS:
            problems.append(_problem(3, f"task step requires task_kind in {list(TASK_KINDS)}",
                                     where, got=step.get("task_kind")))
        if step.get("type") == "task":
            goal = step.get("goal")
            if not isinstance(goal, str) or not goal.strip():
                problems.append(_problem(3, "task step requires non-empty goal", where))
            acceptance = step.get("acceptance")
            if not isinstance(acceptance, list) or not acceptance:
                problems.append(_problem(3, "task step requires non-empty acceptance", where))
            else:
                declared_verifications = {item.get("id") for item in step.get("verifications") or []
                                          if isinstance(item, dict)}
                for entry in acceptance:
                    # 条目可以是给人看的文本，也可以是任务侧同形的 {id, statement, verification_ids}；
                    # 后者一旦出现就必须指回本步骤声明的验证（机制稿 §7.2「引用来源与顺序」）。
                    if not isinstance(entry, dict):
                        continue
                    refs = entry.get("verification_ids")
                    if refs is None:
                        continue
                    if not isinstance(refs, list):
                        problems.append(_problem(3, "acceptance verification_ids must be an array",
                                                 where, got=type(refs).__name__))
                        continue
                    unknown = [ref for ref in refs if ref not in declared_verifications]
                    if unknown:
                        problems.append(_problem(
                            3, "acceptance references undeclared verification",
                            where, got=unknown, declared=sorted(declared_verifications)))
        if step.get("type") == "human":
            if not isinstance(step.get("question"), str) or not step.get("question", "").strip():
                problems.append(_problem(3, "human step requires non-empty question", where))
            choices = step.get("choices")
            if not isinstance(choices, list) or not choices:
                problems.append(_problem(3, "human step requires non-empty choices", where))
    return problems


DEFINITION_KEYS = {
    "root": {"format_version", "workflow_id", "content_version", "purpose", "applicability",
             "inputs", "steps", "completion"},
    "step": {"id", "type", "title", "inputs", "outputs", "required", "skip", "human_points",
             "task_kind", "goal", "acceptance", "actions", "verifications", "question", "choices"},
    "action": {"id", "text", "inputs", "outputs", "required", "skip", "human_points"},
    "output": {"id", "kind", "path", "description", "required"},
    "verification": {"id", "source", "established_by", "stored_in", "consume_at"},
    "human_point": {"id", "question", "choices"},
    "input": {"type", "required", "description"},
}


def _unknown_key_problems(doc):
    """未登记键一律拒绝（机制稿 §7.1 的字段表是闭集；设计稿 §0.1 要求每个键有消费者与失败出口）。

    静默忽略的后果是**行为静默变化**：`required` 拼错 → 该步骤变成必需；`skip` 拼错 → 可略声明整块丢失。
    说明文本写进 Markdown 正文，机读块只放机读字段。
    """
    problems = []

    def check(where, mapping, kind, path):
        if not isinstance(mapping, dict):
            return
        extra = sorted(set(mapping) - DEFINITION_KEYS[kind])
        if extra:
            problems.append(_problem(1, f"unknown {kind} key(s) not defined by the format",
                                     path, got=extra, defined=sorted(DEFINITION_KEYS[kind])))

    check("root", doc, "root", "")
    for step in doc.get("steps") or []:
        if not isinstance(step, dict):
            continue
        where = f"steps[{step.get('id')}]"
        check(where, step, "step", where)
        for action in step.get("actions") or []:
            if isinstance(action, dict):
                check(f"{where}.actions[{action.get('id')}]", action, "action",
                      f"{where}.actions[{action.get('id')}]")
        for output in step.get("outputs") or []:
            if isinstance(output, dict):
                check(f"{where}.outputs[{output.get('id')}]", output, "output",
                      f"{where}.outputs[{output.get('id')}]")
        for verification in step.get("verifications") or []:
            if isinstance(verification, dict):
                check(f"{where}.verifications[{verification.get('id')}]", verification,
                      "verification", f"{where}.verifications[{verification.get('id')}]")
        for point in step.get("human_points") or []:
            if isinstance(point, dict):
                check(f"{where}.human_points[{point.get('id')}]", point, "human_point",
                      f"{where}.human_points[{point.get('id')}]")
    for name, declaration in (doc.get("inputs") or {}).items():
        if isinstance(declaration, dict):
            check(f"inputs[{name}]", declaration, "input", f"inputs[{name}]")
    return problems


def _declared_outputs_of(doc, step_id):
    for step in doc.get("steps") or []:
        if isinstance(step, dict) and step.get("id") == step_id:
            return {item.get("id") for item in step.get("outputs") or []
                    if isinstance(item, dict) and isinstance(item.get("id"), str)}
    return set()


def _declared_actions_of(doc, step_id):
    for step in doc.get("steps") or []:
        if isinstance(step, dict) and step.get("id") == step_id:
            return [item for item in step.get("actions") or [] if isinstance(item, dict)]
    return []


def _from_problems(entry, where, inputs, step_id, order, action_order,
                   doc=None, consumer_position=None):
    """一张表判一个引用（机制稿 §7.1 的 `from` 取值域）。

    三类来源都要落在**已声明**的对象上：`input` 指本实例输入、`step` 指更早步骤的已声明产物、
    `action` 指同一步骤内更早动作的已声明产物。存在性与顺序都是纯事实，不涉及判断。
    """
    problems = []
    if not isinstance(entry, dict):
        return [_problem(3, "reference must be an object", where)]
    kind = entry.get("from")
    if kind not in FROM_KINDS:
        return [_problem(3, f"from must be one of {list(FROM_KINDS)}", where, got=kind)]
    if kind == "input":
        name = entry.get("name")
        if not isinstance(name, str) or name not in inputs:
            problems.append(_problem(3, "from: input must reference a declared input", where,
                                     name=name, declared=sorted(inputs)))
    elif kind == "project":
        if not isinstance(entry.get("path"), str) or not entry["path"]:
            problems.append(_problem(3, "from: project requires a path", where))
    elif kind == "secret_ref":
        if entry.get("provider") not in ("env", "host_store"):
            problems.append(_problem(3, "secret_ref provider must be env or host_store", where,
                                     got=entry.get("provider")))
        if not isinstance(entry.get("name"), str) or not entry.get("name"):
            problems.append(_problem(3, "secret_ref requires a name", where))
    elif kind == "step":
        source = entry.get("step")
        if not isinstance(source, str) or source not in order:
            problems.append(_problem(3, "from: step must reference a declared step", where,
                                     step=source))
        elif source == step_id or order[source] >= order.get(step_id, 0):
            problems.append(_problem(3, "from: step must reference an earlier step", where,
                                     step=source))
        elif doc is not None:
            outputs = _declared_outputs_of(doc, source)
            if entry.get("output") not in outputs:
                problems.append(_problem(3, "from: step must reference a declared output", where,
                                         step=source, output=entry.get("output"),
                                         declared=sorted(outputs)))
    else:      # action
        source = entry.get("action")
        if not isinstance(source, str) or source not in action_order:
            problems.append(_problem(3, "from: action must reference a declared action of this step",
                                     where, action=source))
        elif consumer_position is not None and action_order[source] >= consumer_position:
            problems.append(_problem(3, "from: action must reference an earlier action", where,
                                     action=source))
        elif doc is not None:
            declared = set()
            for action in _declared_actions_of(doc, step_id):
                if action.get("id") == source:
                    for output in action.get("outputs") or []:
                        if isinstance(output, dict) and isinstance(output.get("id"), str):
                            declared.add(output["id"])
            if entry.get("output") not in declared:
                problems.append(_problem(3, "from: action must reference a declared output", where,
                                         action=source, output=entry.get("output"),
                                         declared=sorted(declared)))
    return problems


def _verification_problems(verification, where, step_id, order, action_order):
    problems = []
    source = verification.get("source")
    if source not in REFERENCE_SOURCES:
        return [_problem(3, f"verification source must be one of {list(REFERENCE_SOURCES)}", where,
                         got=source)]
    if verification.get("consume_at") not in CONSUME_POINTS:
        problems.append(_problem(3, f"consume_at must be one of {list(CONSUME_POINTS)}", where,
                                 got=verification.get("consume_at")))
    established = verification.get("established_by") or {}
    stored = verification.get("stored_in") or {}
    if not isinstance(established, dict) or not isinstance(stored, dict):
        return problems + [_problem(3, "established_by/stored_in must be objects", where)]
    if source == "existing_project":
        if established.get("kind") != "project":
            problems.append(_problem(3, "existing_project requires established_by.kind=project",
                                     where, got=established.get("kind")))
        if stored.get("kind") != "project_file" or not isinstance(stored.get("path"), str):
            problems.append(_problem(3, "existing_project requires stored_in {kind: project_file, path: <RepoPath>}",
                                     where))
    elif source == "current_plan":
        if established.get("kind") != "current_task":
            problems.append(_problem(3, "current_plan requires established_by.kind=current_task",
                                     where, got=established.get("kind")))
        if stored.get("kind") != "task_plan" or not isinstance(stored.get("verification_id"), str):
            problems.append(_problem(3, "current_plan requires stored_in {kind: task_plan, verification_id: <plan 内验证 id>}",
                                     where))
    else:      # prior_step
        if established.get("kind") != "step":
            problems.append(_problem(3, "prior_step requires established_by.kind=step", where,
                                     got=established.get("kind")))
        source_step = established.get("step_id")
        if not isinstance(source_step, str) or source_step not in order:
            problems.append(_problem(3, "prior_step requires a declared earlier step", where,
                                     step=source_step))
        elif order[source_step] >= order.get(step_id, 0):
            problems.append(_problem(3, "prior_step must be an earlier step", where,
                                     step=source_step))
        action_id = established.get("action_id")
        if action_id is not None and action_order is not None and action_id not in action_order:
            problems.append(_problem(3, "prior_step action_id must hit a declared action", where,
                                     action=action_id))
        if stored.get("kind") != "step_output" or stored.get("step_id") != source_step:
            problems.append(_problem(3, "prior_step requires stored_in {kind: step_output, step_id: <earlier step>}",
                                     where, stored=stored))
    # 落点 id 是 plan 侧唯一引用，必须是字符串；数值等坏形状在定义入口拒绝，
    # 否则定义/批准/Check 三处各自解释（r10 审查 #34）。
    landing = stored.get("verification_id")
    if landing is not None and (not isinstance(landing, str) or not landing.strip()):
        problems.append(_problem(3, "stored_in.verification_id must be a non-empty string",
                                 where, got=landing))
    return problems


def _path_problems(doc, root):
    """第 4 阶段：产物路径（机制稿 §7.1）。delivery 相对项目根，step_artifact 相对实例产物根。"""
    from . import paths as paths_mod

    problems = []
    inputs = doc.get("inputs") or {}
    for index, step in enumerate(doc.get("steps") or []):
        if not isinstance(step, dict):
            continue
        where = f"steps[{index}]"
        for output in step.get("outputs") or []:
            if not isinstance(output, dict):
                continue
            kind = output.get("kind")
            declared = output.get("path")
            if isinstance(declared, dict):
                # `{input: name}` 只能指向 path 类型输入，不拼接任意模板表达式
                name = declared.get("input")
                spec = inputs.get(name) if isinstance(name, str) else None
                if not isinstance(spec, dict) or spec.get("type") != "path":
                    problems.append(_problem(4, "output path {input: ...} must point to a path input",
                                             where, input=name, output=output.get("id")))
                continue
            if not isinstance(declared, str) or not declared.strip():
                problems.append(_problem(4, "output requires a path or an input reference", where,
                                         output=output.get("id")))
                continue
            try:
                normalized = paths_mod.normalize(declared)
            except paths_mod.InvalidPath as exc:
                problems.append(_problem(4, f"output path invalid: {exc}", where,
                                         path=declared))
                continue
            if normalized.startswith("../") or os.path.isabs(normalized):
                problems.append(_problem(4, "output path must stay inside the project", where,
                                         path=declared))
                continue
            if kind == "delivery" and root is not None:
                violation = paths_mod.boundary_violation(root, normalized)
                if violation:
                    problems.append(_problem(4, violation, where, path=normalized))
            if kind == "step_artifact":
                # `step_artifact` 的基准根是 `<实例>/artifacts/<step>/`（`artifact_root`）：
                # 定义里的 path 只能是**相对该根的片段**。写成 `.wf/**` 等共享位置会让两个
                # 实例解析到同一路径，上一轮留下的同名文件因此能冒充下一轮的必需产物
                # （r3 后续审查 a.3）。
                segment = _artifact_segment(normalized)
                if segment is None:
                    problems.append(_problem(
                        4, "step_artifact path must be relative to the instance artifact root "
                           "(no '.wf/' prefix, no shared project-data directory)",
                        where, path=declared, root=artifact_root("<run-id>", "<step-id>")))
                else:
                    problems.extend(_artifact_segment_problems(segment, where, output.get("id")))
    return problems


def _artifact_segment(normalized):
    """`step_artifact` 声明的路径片段；落到共享位置时返回 None。

    允许的形态是相对片段（`report.md`、`reports/summary.md`）。带 `.wf/` 前缀或指向
    `protocol.project_data()` 声明的项目数据目录，都会让不同实例解析到同一路径。
    """
    from . import protocol as protocol_mod

    if normalized.startswith(".wf/"):
        return None
    data = protocol_mod.project_data()
    if normalized.startswith(tuple(data["prefixes"])) or normalized in tuple(data["files"]):
        return None
    return normalized


def _artifact_segment_problems(segment, where, output_id):
    """产物片段自身的形状问题（占位符只能取 `{run}` / `{step}`，且必须指向文件）。"""
    problems = []
    placeholders = set(re.findall(r"\{([^}]*)\}", segment or ""))
    unknown = sorted(placeholders - {"run", "step"})
    if unknown:
        problems.append(_problem(4, "step_artifact path may only use {run} / {step} placeholders",
                                 where, output=output_id, unknown=unknown))
    if not segment or not segment.strip("/"):
        problems.append(_problem(4, "step_artifact path must name a file", where,
                                 output=output_id))
    return problems


def _skip_declaration_problems(owner, where, doc, step_id, order, action_order,
                               consumer_position=None, extra_points=()):
    """一个步骤或动作的 required/skip 声明（步骤与动作同一判据）。

    `owner` 可以是步骤，也可以是步骤内的动作；动作的人判点取动作自身的 `human_points`。
    """
    problems = []
    required = owner.get("required", True)
    skip = owner.get("skip")
    kind = "action" if consumer_position is not None else "step"
    if required and skip not in (None, {}):
        problems.append(_problem(5, f"required {kind} must declare skip=null", where))
    if required is False and not isinstance(skip, dict):
        problems.append(_problem(5, f"skippable {kind} must declare skip "
                                    "{condition, decision_point, downstream}", where,
                                 got=skip))
    if skip not in (None, {}) and not isinstance(skip, dict):
        problems.append(_problem(5, "skip must be null or an object", where))
        return problems
    if not isinstance(skip, dict):
        return problems
    point = skip.get("decision_point")
    declared_points = {item.get("id") for item in owner.get("human_points") or []
                       if isinstance(item, dict)}
    declared_points.update(str(item) for item in extra_points)
    if not isinstance(point, str) or point not in declared_points:
        problems.append(_problem(5, "skip.decision_point must reference a declared human point",
                                 where, decision_point=point, declared=sorted(declared_points)))
    else:
        # 判点必须能表达“允许略过 / 执行”两个结论：首项约定为允许略过。没有选项时
        # 运行期无法判断人是否允许略过，必须在定义入口就拒绝（步骤级与动作级同判据）。
        candidates = list(owner.get("human_points") or [])
        if consumer_position is not None:
            parent = _step_by_id(doc, step_id)
            candidates.extend((parent or {}).get("human_points") or [])
        point_obj = next((item for item in candidates
                          if isinstance(item, dict) and item.get("id") == point), None)
        choices = point_obj.get("choices") if isinstance(point_obj, dict) else None
        if not isinstance(choices, list) or len(choices) < 2:
            problems.append(_problem(
                5, "skip.decision_point must declare at least two choices (first = allow skip)",
                where, decision_point=point, choices=choices))
    if not isinstance(skip.get("condition"), str) or not skip.get("condition", "").strip():
        problems.append(_problem(5, "skip.condition must be non-empty text (a human judgement)",
                                 where))
    downstream = skip.get("downstream")
    if downstream is None:
        return problems
    if not isinstance(downstream, list):
        problems.append(_problem(5, "skip.downstream must be an array", where))
        return problems
    consumers = _consumer_index(doc)
    for position, item in enumerate(downstream):
        item_where = f"{where}.skip.downstream[{position}]"
        if not isinstance(item, dict):
            problems.append(_problem(5, "downstream entry must be an object", item_where))
            continue
        consumer = item.get("consumer")
        if consumer not in consumers:
            problems.append(_problem(5, "downstream.consumer must exist in the definition",
                                     item_where, consumer=consumer))
        mode = item.get("mode")
        if mode not in ("unused", "replacement"):
            problems.append(_problem(5, "downstream.mode must be unused or replacement",
                                     item_where, got=mode))
        if mode == "replacement":
            source = item.get("replacement")
            problems.extend(_from_problems(source, item_where, doc.get("inputs") or {},
                                           step_id, order, action_order, doc=doc,
                                           consumer_position=consumer_position))
    return problems


def _skip_problems(doc):
    """第 5 阶段：required/skip 与替代映射（机制稿 §7.1、§7.2 下游一致性）。

    步骤与任务内部动作共用同一套声明判据：`required=false ⇔ skip 声明存在`。
    动作缺 `skip` 时不能靠 `required=false` 静默变成"可略"，否则 Check 会把
    `waived` 当作合法结案并移除其动作级人判点（r3 R3）。
    """
    problems = []
    order = _step_index(doc)
    for index, step in enumerate(doc.get("steps") or []):
        if not isinstance(step, dict):
            continue
        where = f"steps[{index}]"
        step_id = step.get("id")
        action_order = {action.get("id"): position
                       for position, action in enumerate(step.get("actions") or [])
                       if isinstance(action, dict)}
        problems.extend(_skip_declaration_problems(step, where, doc, step_id, order, action_order))
        for position, action in enumerate(step.get("actions") or []):
            if isinstance(action, dict):
                problems.extend(_skip_declaration_problems(
                    action, f"{where}.actions[{position}]", doc, step_id, order, action_order,
                    consumer_position=position,
                    extra_points={item.get("id") for item in step.get("human_points") or []
                                  if isinstance(item, dict)}))
    return problems


def _consumer_index(doc):
    """所有可能的消费方 id：步骤 id、动作 id、验证声明的 id（机制稿 §7.2 的 consumer 定义）。"""
    found = set()
    for step in doc.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if isinstance(step.get("id"), str):
            found.add(step["id"])
        for action in step.get("actions") or []:
            if isinstance(action, dict) and isinstance(action.get("id"), str):
                found.add(action["id"])
        for verification in step.get("verifications") or []:
            if isinstance(verification, dict) and isinstance(verification.get("id"), str):
                found.add(verification["id"])
    return found


def _completion_problems(doc):
    """第 6 阶段：完成/验证/人判声明（机制稿 §7.2 末段）。"""
    problems = []
    completion = doc.get("completion") or []
    if not any(isinstance(item, str) and item.strip() for item in completion):
        problems.append(_problem(6, "completion must state the finish condition", "completion"))
    # 定义级「必要验证」由**任务步骤**的 verifications 共同承载，因此只在存在任务步骤时要求；
    # 纯 human 步骤的流程没有交付物，硬要一条验证只会逼人写个假任务步骤（下面对每条任务步骤逐条核）。
    for index, step in enumerate(doc.get("steps") or []):
        if not isinstance(step, dict) or step.get("type") != "task":
            continue
        if not step.get("verifications"):
            problems.append(_problem(6, "task step declares no verification",
                                     f"steps[{index}]", id=step.get("id")))
    return problems


def _human_id_conflict_problems(doc):
    """步骤内人签对象 id 不得互相覆盖（与任务侧 `tasks.ambiguous_human_ids` 同一判据）。

    步骤人判点、动作 id 与动作级人判点都会进任务的 `execution`，由 Check 按
    `decisions.subject_mentions` 消费决定；同名（或按分隔符边界互相包含）时一份决定会
    同时覆盖两个对象。定义通过校验、实例固定之后才在任务批准处被拒，改 PRD 也修不掉
    ——冲突必须在定义的最早可知入口拦下（2026-12-01 r5 审查 #26）。
    """
    from . import decisions as decisions_mod

    problems = []
    for index, step in enumerate(doc.get("steps") or []):
        if not isinstance(step, dict):
            continue
        where = f"steps[{index}]"
        # 步骤 id 也是人判答复的对象（human 步骤按步骤 id 取答复）；把它并入冲突集合，
        # 防止步骤 id 与 skip.decision_point/动作 id 互相包含时一份决定串用两个对象。
        ids = [step["id"]] if isinstance(step.get("id"), str) else []
        step_points = step.get("human_points")
        if step_points is not None and not isinstance(step_points, list):
            problems.append(_problem(2, "human_points must be an array", where + ".human_points"))
        else:
            for point in step_points or []:
                if isinstance(point, dict) and isinstance(point.get("id"), str):
                    ids.append(point["id"])
        actions = step.get("actions")
        if actions is not None and not isinstance(actions, list):
            problems.append(_problem(2, "actions must be an array", where + ".actions"))
            actions = []
        for action in actions or []:
            if not isinstance(action, dict):
                continue
            if isinstance(action.get("id"), str):
                ids.append(action["id"])
            action_points = action.get("human_points")
            if action_points is not None and not isinstance(action_points, list):
                problems.append(_problem(2, "human_points must be an array",
                                         where + ".actions.human_points", id=action.get("id")))
                continue
            for point in action_points or []:
                if isinstance(point, dict) and isinstance(point.get("id"), str):
                    ids.append(point["id"])
                    if "choices" in point:
                        choices = point.get("choices")
                        if (not isinstance(choices, list) or len(choices) < 2
                                or not all(isinstance(item, str) and item.strip()
                                           for item in choices)):
                            problems.append(_problem(
                                2, "human point choices must be >=2 non-empty strings",
                                where + ".actions.human_points", id=point["id"], got=choices))
        # 步骤的直接验收（空 verification_ids）会成为 plan 的直接人签项，与动作/人判点同属
        # 一个决定对象集合（r6 审查 #26 证据 A：定义只核动作与人判点会漏掉验收 id）。
        for item in step.get("acceptance") or []:
            if (isinstance(item, dict) and isinstance(item.get("id"), str)
                    and not item.get("verification_ids")):
                ids.append(item["id"])
        conflicting = set()
        for first_index, first in enumerate(ids):
            for second in ids[first_index + 1:]:
                if (decisions_mod.subject_mentions(first, second)
                        or decisions_mod.subject_mentions(second, first)):
                    conflicting.update((first, second))
        if conflicting:
            problems.append(_problem(2, "human-signed ids must not overlap within a step",
                                     where, ids=sorted(conflicting)))
    return problems


def _shape_problems(doc):
    """数组形状预检：必须先于任何消费者（r6 #28 / r7 #28 重开）。

    静态校验的多个阶段会迭代 `steps`、`actions`、`human_points`、`acceptance`、
    `verifications`；坏形状（如 `acceptance: 7`）在第一个迭代点就会抛 TypeError，
    CLI 退化成内部错误 70。这里先给字段级问题并短路，保证后续消费的都是可迭代值。
    """
    problems = []
    steps = doc.get("steps")
    if steps is not None and not isinstance(steps, list):
        problems.append(_problem(1, "steps must be an array", "steps"))
        return problems
    for index, step in enumerate(steps or []):
        if not isinstance(step, dict):
            problems.append(_problem(1, "step must be an object", f"steps[{index}]"))
            continue
        for field in ("actions", "human_points", "acceptance", "verifications", "outputs"):
            value = step.get(field)
            if value is not None and not isinstance(value, list):
                problems.append(_problem(1, f"{field} must be an array",
                                         f"steps[{index}].{field}"))
    return problems


def validate_definition(doc, root=None, workflow_id=None):
    """静态校验（机制稿 §7.2 的固定顺序）：返回按阶段排序的问题清单。"""
    shape = _shape_problems(doc)
    if shape:
        return sorted(shape, key=lambda item: item.get("stage", 0))
    problems = list(_schema_problems(doc))
    problems.extend(_unknown_key_problems(doc))   # 未登记键：字段表是闭集（机制稿 §7.1）
    problems.extend(_local_id_problems(doc))
    problems.extend(_human_id_conflict_problems(doc))
    problems.extend(_reference_problems(doc))
    problems.extend(_path_problems(doc, root))
    problems.extend(_bootstrap_first_step_problems(doc, root))
    problems.extend(_skip_problems(doc))
    problems.extend(_completion_problems(doc))
    if workflow_id and doc.get("workflow_id") and doc["workflow_id"] != workflow_id:
        problems.append(_problem(1, "workflow_id must equal the definition file name",
                                 "workflow_id", expected=workflow_id, got=doc["workflow_id"]))
    return sorted(problems, key=lambda item: item.get("stage", 0))


def _bootstrap_first_step_problems(doc, root):
    """全新项目（无活基线/配置）的首个 task 步骤必须是 initialize/bootstrap（设计稿 §3.3）。

    只核可机械判定的部分：首个 task 步骤的 `task_kind`；`human` 步骤可先存在。
    已有基线的项目不受此限。此前不核，实例会建出普通任务，随后 `task-start` 的
    自举前置拒绝且出口在显式指定该实例的调用里不可执行。
    """
    if root is None:
        return []
    from . import config as config_mod

    # 定义校验只看"是否已有基线/配置文件"来决定首步类型；普通任务实际创建仍由
    # `tasks.task_creation_prerequisite` 按有效批准快照判定，不在这里另算生效配置。
    config_record, _problems = config_mod.load_project_config(root, allow_missing=True)
    if config_record is not None and os.path.exists(join(root, ".wf/baseline.md")):
        return []
    first_task = next((step for step in doc.get("steps") or []
                       if isinstance(step, dict) and step.get("type") == "task"), None)
    if first_task is None:
        return []
    if first_task.get("task_kind") in ("initialize", "bootstrap"):
        return []
    return [_problem(3, "new project's first task step must be initialize or bootstrap",
                     f"steps[{first_task.get('id')}].task_kind",
                     got=first_task.get("task_kind"), expected=["initialize", "bootstrap"])]


def _require_workflow_id(args):
    workflow_id = args.value("--id")
    if not workflow_id or not ID_RE.match(workflow_id):
        raise DefinitionError("WF_PATH_INVALID",
                              {"reason": "definition requires --id <workflow-id> matching "
                                         "[a-z][a-z0-9-]{0,63}", "got": workflow_id})
    return workflow_id


def validate(ctx, args):
    """`definition validate --id <workflow-id>`：只读静态校验（机制稿 §7.2 的固定顺序）。

    只读：不写任何记录；问题清单按阶段排序返回，`ok=false` 时给 `WF_DEFINITION_INVALID`。
    """
    from . import codes

    workflow_id = _require_workflow_id(args)
    doc, problems, text, path = load_definition(ctx.root, workflow_id)
    if text is None:
        raise DefinitionError("WF_PATH_INVALID",
                              {"reason": "definition file missing", "path": _rel(ctx.root, path),
                               "expected": f"{USER_WORKFLOWS_REL}/{workflow_id}.md"})
    if doc is not None:
        problems = validate_definition(doc, ctx.root, workflow_id=workflow_id)
    stages = sorted({item.get("stage") for item in problems})
    facts = {"workflow_id": workflow_id, "path": _rel(ctx.root, path),
             "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
             "problems": problems, "stages_with_problems": stages}
    if problems:
        raise DefinitionError("WF_DEFINITION_INVALID",
                              dict(facts, reason="static validation failed"),
                              next_="按 problems 逐条修正定义；不猜承载步骤，不用自由文本占位")
    return codes.result("WF_OK", object={"id": workflow_id},
                        position_=codes.position(scope="maintenance"),
                        next_=("静态校验通过：下一步 `run create --creation-draft --id <id> "
                               "--out <创建输入文件>` 取创建输入骨架；填完按回显走 "
                               "`run create --authorization-draft`，再由人确认后正式 `run create`"
                               "（人签确认版本/输入/适用性；无准备记录）"),
                        facts=dict(facts, ok=True))


def _rel(root, path):
    return os.path.relpath(path, str(root)).replace(os.sep, "/")


CREATION_FIELDS = ("definition_id", "definition_digest", "inputs")
APPLICABILITY = ("applicable", "skipped")


def creation_problems(creation, doc=None):
    """创建输入的结构校验（只做机械判定：缺字段、未知键、取值域）。

    「这个展开规则合不合理」「这步该不该略过」是人的判断，命令只要求它们**被明确声明**。
    """
    problems = []
    if not isinstance(creation, dict):
        return [{"reason": "creation file must be a JSON object"}]
    for field in CREATION_FIELDS:
        if field not in creation:
            problems.append({"reason": f"creation requires `{field}`", "field": field})
    workflow_id = creation.get("definition_id")
    if not isinstance(workflow_id, str) or not ID_RE.match(workflow_id):
        problems.append({"reason": "definition_id must match [a-z][a-z0-9-]{0,63}",
                         "field": "definition_id", "got": workflow_id})
    digest = creation.get("definition_digest")
    if not isinstance(digest, str) or not digest.startswith("sha256:"):
        problems.append({"reason": "definition_digest must be a sha256 Digest",
                         "field": "definition_digest", "got": digest})
    inputs = creation.get("inputs")
    if not isinstance(inputs, dict):
        problems.append({"reason": "inputs must be an object", "field": "inputs"})
    steps = creation.get("steps")
    # `steps` 只承载人**已明确表态**的步骤（机制稿 §7.2）：必需步骤默认适用，可略步骤
    # 可以声明 applicable/skipped，也可以省略——省略即 deferred，由首次推进时的
    # skip.decision_point 决定。这样创建时信息不足不必被迫提前定案，同时不把
    # 「人没看它」推断成「人确认它适用」。
    if steps is None:
        steps = {}
    if not isinstance(steps, dict):
        problems.append({"reason": "steps must be an object of step id -> applicability",
                         "field": "steps"})
    elif doc is not None:
        declared = {step.get("id") for step in doc.get("steps") or []
                    if isinstance(step, dict) and step.get("id")}
        for step_id, value in steps.items():
            if step_id not in declared:
                problems.append({"reason": "steps names an undeclared step", "step": step_id,
                                 "declared": sorted(declared)})
            if value not in APPLICABILITY:
                problems.append({"reason": f"steps value must be one of {list(APPLICABILITY)}",
                                 "step": step_id, "got": value})
        # 略过资格由定义给：必需步骤（skip=null）不能在这一层被声明成 skipped，
        # 否则 advance/finish 都会把创建输入当成"人已批准略过"（必需步骤被绕过）。
        by_id = {step.get("id"): step for step in doc.get("steps") or []
                 if isinstance(step, dict) and step.get("id")}
        for step_id, value in steps.items():
            if value == "skipped" and step_id in by_id and not step_skippable(by_id[step_id]):
                problems.append({"reason": "required step cannot be declared skipped"
                                           "（定义里该步骤 skip=null）",
                                 "step": step_id})
    expansion = creation.get("expansion")
    if expansion is not None and not isinstance(expansion, dict):
        problems.append({"reason": "expansion must be an object when present", "field": "expansion"})
    return problems


def input_value_problems(doc, values):
    """按定义的 `inputs` 声明核实际取值（机制稿 §7.2 的「引用解析后的实际输入」）。"""
    problems = []
    declared = doc.get("inputs") or {}
    for name, spec in declared.items():
        required = isinstance(spec, dict) and spec.get("required")
        if name not in values:
            if required:
                problems.append({"reason": "required input missing", "input": name})
            continue
        value = values[name]
        kind = spec.get("type") if isinstance(spec, dict) else None
        if kind == "text":
            if not isinstance(value, str):
                problems.append({"reason": "text input must be a string", "input": name})
        elif kind == "path":
            if not isinstance(value, str) or not value.strip():
                problems.append({"reason": "path input must be a non-empty string", "input": name})
            else:
                from . import paths as paths_mod

                try:
                    paths_mod.normalize(value)
                except paths_mod.InvalidPath as exc:
                    problems.append({"reason": f"path input invalid: {exc}", "input": name})
        elif kind in ("artifact_ref",):
            if not isinstance(value, dict) or value.get("from") not in ("project", "step"):
                problems.append({"reason": "artifact_ref must be a project/step reference",
                                 "input": name, "got": value})
        elif kind == "secret_ref":
            if not isinstance(value, dict) or value.get("from") != "secret_ref":
                problems.append({"reason": "secret_ref input must be a secret reference object "
                                            "(never a plaintext value)", "input": name,
                                 "got": type(value).__name__})
            elif value.get("provider") not in ("env", "host_store"):
                problems.append({"reason": "secret_ref provider must be env or host_store",
                                 "input": name, "got": value.get("provider")})
    unknown = sorted(set(values) - set(declared))
    if unknown:
        problems.append({"reason": "inputs not declared by the definition", "inputs": unknown,
                         "declared": sorted(declared)})
    return problems


CREATION_FIELDS_FOR_DIGEST = ("definition_id", "definition_digest", "inputs", "steps", "expansion")


def creation_digest(creation):
    """创建输入的规范身份（唯一定义）：人签授权里的 `object_digest` 就是它。

    覆盖 `definition_id`/`definition_digest`/`inputs`/`steps`/`expansion` 五域——授权之后
    任何一域被改（换定义版本、改输入、改某步适用性）都不再匹配。
    """
    payload = {key: (creation or {}).get(key) for key in CREATION_FIELDS_FOR_DIGEST}
    return records.H("wf-creation-v1", payload)


def creation_request_digest(creation, request_id):
    """显式 `--request-id` 的请求身份：绑定同一创建内容与同一个人的请求 id。"""
    return records.plain_digest({"creation_digest": creation_digest(creation),
                                 "request_id": request_id})


def _creation_decision(authorization, creation):
    """实例记录里的 `creation_decision`：只记**可核的授权事实**，不自报 `source=human`。"""
    if not isinstance(authorization, dict) or authorization.get("source") != "decision":
        # 不该发生：`create` 已在入口拒绝无授权的创建；这里兜住"续做意图里丢了授权"的旧记录
        raise DefinitionError("WF_SEMANTIC_DECISION",
                              {"reason": "run.create intent has no human authorization",
                               "creation": (creation or {}).get("definition_id"),
                               "exits": ["由人重新出具 choice=创建实例 的决定后重跑 run create"]})
    return {"source": "decision",
            "by": authorization.get("by"),
            "at": authorization.get("at"),
            "subject": authorization.get("subject"),
            "creation_digest": authorization.get("creation_digest"),
            "steps": (creation or {}).get("steps") or {},
            "expansion": (creation or {}).get("expansion")}


def _creation_authorization(ctx, args, creation):
    """`run create --authorization <决定>` 的核验（设计稿 §5.7「实例创建授权」）。

    此前创建记录的 `creation_decision.source` 一律写 `human`——那是自报值，机制没有消费任何
    人的输入（六轮复核 A3 / 外部报告 b-P1）。现在必须交一份人给出的决定：取值在
    `create_instance` 域内，且 `object_digest` 等于**按创建文件当前内容**重算的摘要。
    """
    from . import cli, decisions as decisions_mod

    from . import cli as _cli_mod
    path = _cli_mod.resolve_input_path(args.value("--authorization"))
    if not path:
        return None
    entries = cli._load_decision(path)
    entry = next((item for item in entries
                  if isinstance(item, dict)
                  and decisions_mod.accepts("create_instance", item.get("choice"))), None)
    if entry is None:
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": "authorization file has no choice=创建实例",
            "choices": [item.get("choice") for item in entries if isinstance(item, dict)],
            "accepted": list(decisions_mod.domain("create_instance")),
        })
    expected = creation_digest(creation)
    if entry.get("object_digest") != expected:
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": "authorization does not bind the current creation input",
            "recorded": entry.get("object_digest"), "expected": expected,
            "exits": ["按当前 creation 文件重出决定（run create --authorization-draft --creation <文件> 预填摘要）",
                      "把 creation 改回已确认的内容"]})
    return {"source": "decision", "by": entry.get("source"), "at": entry.get("at"),
            "subject": entry.get("subject"), "creation_digest": expected}


def _creation_file(args):
    from . import records as records_mod

    from . import cli as _cli_mod
    path = _cli_mod.resolve_input_path(args.value("--creation"))
    if not path:
        raise DefinitionError("WF_USAGE_INVALID", {"reason": "run create requires --creation <path>"})
    loaded = records_mod.load_json(path)
    if loaded is None:
        raise DefinitionError("WF_PATH_INVALID", {"reason": "creation file missing", "path": path})
    return loaded


RUN_STEPS = ("write_snapshot", "write_run")


def _run_step_done(ctx, targets, step):
    """各步的真实后置（不看步骤字段）：文件/记录存在且内容对得上。"""
    run_id = targets.get("run")
    if not run_id:
        return False
    if step == "write_snapshot":
        digest = targets.get("definition-digest")
        return _content_matches_record(ctx.root, f"{RUNS_REL}/{run_id}/definition.md", digest)
    if step == "write_run":
        record = load_run(ctx.root, run_id)
        return isinstance(record, dict) and record.get("terminal", "missing") is None
    return False


def _write_run_snapshot(ctx, run_id, text):
    """完整快照：原字节落 `definition.md`（机制稿 §1.5 的 `snapshot_path`）。"""
    directory = join(ctx.root, f"{RUNS_REL}/{run_id}")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "definition.md")
    records.atomic_write(path, text)
    return path


def fixed_snapshot(ctx, run):
    """实例的**固定快照**（唯一定义）：存在性 + 摘要复核 + 解析一次，返回 `(doc, bytes)`。

    固定快照在实例生命周期内不可变（摘要随记录保存），所以"单读"与"重读"语义等价；
    但**读取时点**不是等价的：`run terminate` 曾在逐任务处置之后才读快照，快照缺失就留下
    半写状态。所有消费方（advance/finish/terminate/preview）都在业务写入之前调这里。
    """
    run_id = (run or {}).get("id")
    definition = (run or {}).get("definition") or {}
    snapshot_rel = definition.get("snapshot_path")
    snapshot_abs = join(ctx.root, snapshot_rel or "")
    if not snapshot_rel or not os.path.isfile(snapshot_abs):
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "definition snapshot missing", "path": snapshot_rel,
                               "run": run_id})
    with open(snapshot_abs, "rb") as handle:
        snapshot_bytes = handle.read()
    digest = "sha256:" + records.sha256_hex(snapshot_bytes)
    if not _content_matches_record(ctx.root, snapshot_rel, definition.get("digest")):
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "snapshot digest mismatch",
                               "recorded": definition.get("digest"), "current": digest,
                               "run": run_id})
    doc, problems = parse_definition(snapshot_bytes.decode("utf-8"))
    if doc is None or problems:
        raise DefinitionError("WF_DEFINITION_INVALID",
                              {"reason": "fixed snapshot is not statically valid",
                               "problems": problems, "run": run_id})
    return doc, snapshot_bytes


def create(ctx, args):
    """`run create --creation <path>`：建立实例、固定定义快照并返回实例 id（机制稿 §7.2）。

    writer 上的**单一 `run.create` 父动作**承载：意图与写权授予同一次写入，中断按原意图续做
    （目标一次固定，不从当前请求重建）。实例创建只取得「规划权限」——不代批准业务、不建任务。
    """
    from . import actions as actions_mod, cli, codes as codes_mod, lock, session as session_mod

    if args.flag("--creation-draft"):
        # 创建输入的只读骨架（与 `definition validate` 同一事实源）：摘要与步骤清单由机制预填，
        # 人只确认输入值与步骤适用性（设计稿 §5.7「人明确选择确切版本/哈希、输入与展开规则」）。
        workflow_id = args.value("--id")
        if not workflow_id or not ID_RE.match(workflow_id):
            raise DefinitionError("WF_PATH_INVALID",
                                  {"reason": "--creation-draft requires --id <workflow-id>"})
        doc, problems, text, path = load_definition(ctx.root, workflow_id)
        if text is None:
            raise DefinitionError("WF_PATH_INVALID",
                                  {"reason": "definition file missing",
                                   "expected": f"{USER_WORKFLOWS_REL}/{workflow_id}.md"})
        if doc is not None:
            problems = validate_definition(doc, ctx.root, workflow_id=workflow_id)
        digest = "sha256:" + records.sha256_hex(text.encode("utf-8"))
        # 校验不通过时不再枚举坏定义（steps/inputs 可能是错误形状）——已算出的字段问题
        # 就是草稿的结论（r8 #28：创建入口曾绕过预检继续迭代，退出 70）。
        steps = {}
        inputs = {}
        if doc is not None and not problems:
            # 只预填必需步骤；可略步骤留空即 deferred，由首次推进时的判点决定。
            # 人已明确要本次略过/执行的，再按需补 applicable/skipped。
            steps = {step.get("id"): "applicable" for step in doc.get("steps") or []
                     if isinstance(step, dict) and step.get("id") and not step_skippable(step)}
            inputs = {name: "TODO" for name in (doc.get("inputs") or {})}
        skeleton = {"definition_id": workflow_id, "definition_digest": digest,
                    "inputs": inputs,
                    "steps": steps}
        written, problem = _write_draft_file(ctx, args, skeleton, "creation.json")
        if problem:
            raise DefinitionError("WF_PATH_INVALID", dict(
                problem, exits=["换一个项目内 `.wf/.runtime/` 路径，或去掉 --out 只看回显"]))
        return codes_mod.result(
            "WF_OK", object={"id": workflow_id},
            position_=codes_mod.position(scope="maintenance"),
            next_=(("草稿已写到 " + written + "；确认输入值后用 `run create --authorization-draft "
                    "--creation " + shlex.quote(written) + " --out <授权文件>` 取授权草稿"
                    "（人签确认版本/输入/适用性）"
                    if written else
                    "确认输入值；必需步骤已预填 applicable，可略步骤留空即 deferred（首次推进时"
                    "由 skip.decision_point 决定），要提前表态再补 applicable/skipped。"
                    "人确认后：把草稿存成 <创建输入文件>，用 `run create --authorization-draft "
                    "--creation <创建输入文件> --out <授权文件>` 取授权草稿"
                    "（也可重跑本命令加 --out <路径> 直接落盘）")
                   if not problems else "先按 validation.problems 修定义，再取创建骨架"),
            facts={"draft": skeleton, "definition": _rel(ctx.root, path), "digest": digest,
                   "validation": {"ok": not problems, "problems": problems},
                   **({"path": written, "written": written} if written else {}),
                   "note": "草稿只读；摘要随定义内容变化，改定义后须重出草稿"})

    if args.flag("--authorization-draft"):
        # 创建授权骨架：`object_digest` 按**当前 creation 文件**预填，人只确认/写 quote 与理由。
        creation = _creation_file(args)
        creation_arg = args.value("--creation") or "<创建输入文件>"
        if not isinstance(creation, dict):
            # 形状不成立要给码与出口：此前这里直接 `(creation or {}).get(...)`，创建文件写成
            # 数组时抛 AttributeError，退出 70、无 code/next/facts（2026-12-13 验收实测）。
            raise DefinitionError("WF_RECORD_INVALID", {
                "reason": "creation file must be a JSON object",
                "problems": creation_problems(creation),
                "exits": ["按 `run create --creation-draft --id <workflow-id> --out <文件>` 重新生成骨架",
                          "创建输入是一个对象：{definition_id, definition_digest, inputs, steps}，"
                          "不是数组（数组是决定文件的形状）"],
            }, next_="按创建骨架重写 creation 文件后再取授权草稿")
        skeleton = {"source": "TODO human:<来源>（例如 human terminal）",
                    "at": records.now_str(),
                    "subject": f"创建实例 {(creation or {}).get('definition_id')}",
                    "object_digest": creation_digest(creation),
                    "choice": "创建实例",
                    "reason": "TODO（人填写：为什么按这些输入与步骤适用性创建实例）"}
        written, problem = _write_draft_file(ctx, args, skeleton, "creation-authorization.json")
        if problem:
            raise DefinitionError("WF_PATH_INVALID", dict(
                problem, exits=["换一个项目内 `.wf/.runtime/` 路径，或去掉 --out 只看回显"]))
        return codes_mod.result(
            "WF_OK", object={"id": (creation or {}).get("definition_id")},
            position_=codes_mod.position(scope="maintenance"),
            next_=("草稿已写到 " + written + "；把 TODO 换成人的答复后，用 `run create --creation "
                   + shlex.quote(creation_arg) + " --authorization " + shlex.quote(written)
                   + "` 重跑"
                   if written else
                   "把 TODO 换成人的答复后，用 `run create --creation "
                   + shlex.quote(creation_arg) + " --authorization <授权文件>` 重跑"
                   "（或加 --out <路径> 直接落盘）"),
            facts={"draft": skeleton,
                   **({"path": written, "written": written} if written else {}),
                   "note": "草稿只读；creation 的版本/输入/步骤任一变动都会让摘要失配，须重出草稿"})

    creation = _creation_file(args)
    if not isinstance(creation, dict):
        raise DefinitionError("WF_RECORD_INVALID",
                              {"problems": creation_problems(creation)})
    # 创建意图按**创建输入身份**隔离：同一 creation_digest 的请求共享续做状态，
    # 不同请求互不可见（不再用固定的 project 键）。
    request_id = (args.value("--request-id") or "").strip() or None
    request_digest = (creation_request_digest(creation, request_id)
                      if request_id else None)
    key = (f"run-create:{request_digest}" if request_id
           else f"run-create:{creation_digest(creation)}")
    workflow_id = creation.get("definition_id")
    doc, problems, text, definition_abs = load_definition(ctx.root, workflow_id or "")
    if text is None:
        raise DefinitionError("WF_PATH_INVALID",
                              {"reason": "definition file missing",
                               "expected": f"{USER_WORKFLOWS_REL}/{workflow_id}.md"})
    if doc is not None:
        problems = validate_definition(doc, ctx.root, workflow_id=workflow_id)
    # 定义自身不合法时不再消费它（creation_problems 会枚举 steps/inputs）；字段问题已经
    # 足够让人修定义，后续创建检查留到定义合法之后（r8 #28）。
    if not problems:
        problems = problems + creation_problems(creation, doc)
    if problems:
        raise DefinitionError("WF_DEFINITION_INVALID",
                              {"problems": problems, "reason": "creation or definition invalid"})
    digest = "sha256:" + records.sha256_hex(text.encode("utf-8"))
    if creation.get("definition_digest") != digest:
        raise DefinitionError("WF_RECORD_INVALID",
                              {"reason": "definition content changed since it was confirmed",
                               "confirmed": creation.get("definition_digest"), "current": digest,
                               "exits": ["按当前内容重新确认后重试", "把定义改回已确认的版本"]})
    value_problems = input_value_problems(doc, creation.get("inputs") or {})
    if value_problems:
        raise DefinitionError("WF_RECORD_INVALID",
                              {"reason": "bound inputs do not satisfy the definition",
                               "problems": value_problems})
    definition_rel = f"{USER_WORKFLOWS_REL}/{workflow_id}.md"
    authorization = _creation_authorization(ctx, args, creation)
    if authorization is None:
        raise DefinitionError("WF_SEMANTIC_DECISION", {
            "reason": "实例创建需要人确认确切定义版本、输入与步骤适用性（--authorization <决定>）",
            "definition": definition_rel, "creation_digest": creation_digest(creation),
            "exits": ["由人出具 choice=创建实例 的决定（object_digest 取创建输入摘要）后重跑",
                      "拿不准结构先跑 `run create --authorization-draft --creation <文件>` 取骨架"]})
    with lock.acquire(ctx.root, holder_hint="run create",
                      scopes=[f"run-create:{key}"]):
        _input_digest = records.plain_digest(creation.get("inputs") or {})
        # 中断续做先于判重（R1）：写记录与清意图之间中断时，重试必须按原意图续做，
        # 不能被下面的"在途实例判重"先挡成 WF_TARGET_COLLISION。
        # key 已按 creation_digest 隔离，不同创建输入不会命中同一侧车。
        _pending_run = session_mod.load_pending_action(ctx.root, key) or {}
        if _pending_run.get("kind") == "run.create":
            _steps_problem = actions_mod.step_shape_problem(_pending_run)
            if _steps_problem:
                raise DefinitionError(
                    "WF_RECORD_INVALID",
                    {"reason": _steps_problem, "intent": _pending_run.get("inputs"),
                     "exits": ["用 `wf inspect` 只读核对未结案的实例创建意图",
                               "不要手工改写动作步骤形状；按当前入口重新推进"]},
                    next_="未结案的创建意图步骤形状不符合当前 schema：先只读核对，不要手工改写")
            if not _run_creation_matches(_pending_run, digest, _input_digest):
                raise DefinitionError(
                    "WF_RECORD_INVALID",
                    {"reason": "pending run.create intent does not match the current creation input",
                     "intent": _pending_run.get("inputs")},
                    next_="按同一创建输入重入，或清掉损坏的意图后重试")
            _intent_targets = {item.get("kind"): item.get("id")
                               for item in _pending_run.get("targets") or []
                               if isinstance(item, dict)}
            _intent_run_id = str(_intent_targets.get("run") or "")
            _intent_record = load_run(ctx.root, _intent_run_id) if _intent_run_id else None
            if _intent_record is None:
                # 记录未落盘：按原意图从快照与记录开始续做。
                return _resume_run_create(ctx, key, _pending_run, text)
            _require_current_run_schema(_intent_record, _intent_run_id)
            if _intent_record.get("terminal") is None:
                # 记录已落盘、意图未清：上次停在"落盘后、清意图前"。只核后置，
                # **不重写记录**（游标可能已被推进，重写会覆盖已发生的推进）。
                _stale = [step for step in RUN_STEPS
                          if not _run_step_done(ctx, _intent_targets, step)]
                if _stale:
                    raise DefinitionError(
                        "WF_PERSISTENCE_FAILED",
                        {"reason": "run.create step postcondition missing", "steps": _stale},
                        next_="重入 run create 续做缺失后置（不按当前参数重建）")
                session_mod.save_pending_action(ctx.root, key, None)
                return _run_create_result(
                    ctx, _intent_run_id,
                    _intent_targets.get("definition") or workflow_id,
                    _intent_targets.get("definition-digest") or digest, _pending_run)
            # 目标实例已终态：陈旧意图不得继续阻塞新创建（清掉后按新创建处理）。
            session_mod.save_pending_action(ctx.root, key, None)
            _pending_run = {}
        # 只有显式 --request-id 才是"同一请求"：同一请求重试返回原在途实例；
        # 裸创建是人的新请求，即使内容相同也产生独立 run_id（与 task-new 同一边界）。
        if request_id:
            for _other_run, _other_path in iter_runs(ctx.root):
                if not isinstance(_other_run, dict) or _other_run.get("terminal") is not None:
                    continue
                recorded = _other_run.get("creation_request") or {}
                if recorded.get("request_digest") != request_digest:
                    continue
                session_mod.save_pending_action(ctx.root, key, None)
                _other_action = _other_run.get("action") or {}
                return _run_create_result(
                    ctx, _other_run.get("id"), workflow_id, digest,
                    {"id": _other_action.get("id"),
                     "state": _other_action.get("state")})
        run_id = uuid.uuid4().hex
        record_rel = f"{RUNS_REL}/{run_id}.json"
        for candidate in (join(ctx.root, record_rel), join(ctx.root, f"{RUNS_REL}/{run_id}")):
            if os.path.exists(candidate):
                raise cli.CliError("WF_TARGET_COLLISION", {"path": _rel(ctx.root, candidate)})
        inputs = {"run": run_id, "definition": definition_rel, "digest": digest,
                  "inputs_digest": records.plain_digest(creation.get("inputs") or {}),
                  "request_id": request_id, "request_digest": request_digest,
                  # 意图里固定完整创建输入与**人给出的创建授权**：续做时不必再读文件
                  "creation": creation, "authorization": authorization}
        action = actions_mod.new_action("run.create", actions_mod.owner_ref(
            "session", key, {"object": {"kind": "run", "id": run_id},
                             "preparation": {"id": workflow_id,
                                             "scope_paths": [definition_rel]}}), 0, inputs,
            steps=list(RUN_STEPS), head_before=actions_mod.head_of(ctx.root),
            targets=[{"kind": "run", "id": run_id},
                     {"kind": "definition", "id": workflow_id},
                     {"kind": "definition-digest", "id": digest}])
        session_mod.save_pending_action(ctx.root, key, action)
        return _advance_run_create(ctx, key, action, text, creation,
                                   workflow_id, digest, authorization,
                                   request_id=request_id, request_digest=request_digest)


def _advance_run_create(ctx, key, action, text, creation,
                        workflow_id, digest, authorization=None,
                        request_id=None, request_digest=None):
    from . import actions as actions_mod, session as session_mod

    targets = {item.get("kind"): item.get("id") for item in action.get("targets") or []
               if isinstance(item, dict)}
    run_id = targets.get("run")
    # ① 快照与记录：内容来自**本次确认的定义字节**（digest 已在锁外核过，这里再核一次防漂移）
    current = "sha256:" + records.sha256_hex(text.encode("utf-8"))
    if current != digest:
        raise DefinitionError("WF_RECORD_INVALID",
                              {"reason": "definition changed between confirmation and creation",
                               "confirmed": digest, "current": current})
    _write_run_snapshot(ctx, run_id, text)
    run_record = {
        "schema_version": RUN_SCHEMA_VERSION,
        "id": run_id,
        "workflow_id": workflow_id,
        "creation_request": {"request_id": request_id,
                             "request_digest": request_digest},
        "definition": {"workflow_id": workflow_id,
                       "content_version": (parse_definition(text)[0] or {}).get("content_version"),
                       "format_version": 1,
                       "snapshot_path": f"{RUNS_REL}/{run_id}/definition.md",
                       "digest": digest},
        "inputs": creation.get("inputs") or {},
        "creation_decision": _creation_decision(authorization, creation),
        "cursor": None,
        "step_results": {},
        "task_map": {},
        "sequence_changes": [],
        "pending": None,
        "paused": False,
        "closing": None,
        "terminal": None,
        "ended_at": None,
    }
    records.write_json(run_path(ctx.root, run_id), run_record)
    # ② 步骤后置逐个核（手工标 done 不能代替产物）。创建不写共享绑定；
    # 对象由后续命令的显式 `--run` 给出。
    action = dict(action, state="applying", next_step=None)
    stale = [step for step in RUN_STEPS if not _run_step_done(ctx, targets, step)]
    if stale:
        raise DefinitionError("WF_PERSISTENCE_FAILED",
                              {"reason": "run.create step postcondition missing", "steps": stale},
                              next_="重入 run create 续做缺失后置（不按当前参数重建）")
    action = actions_mod.complete(action, summary="run.create")
    # 2026-12-05（写权降级批 1）：父动作写回**本对象/请求键侧车**。此前写共享 writer.json 且
    # 收尾无守卫——会被其他调用覆盖（task-new 早用 `_skip_writer_write` 规避，run create 漏了）。
    # 意图按定义属该对象/请求键；放侧车后写入按 key 合并，不再依赖会话身份。
    session_mod.save_pending_action(ctx.root, key, None)
    return _run_create_result(ctx, run_id, workflow_id, digest, action)


def _run_create_result(ctx, run_id, workflow_id, digest, action):
    """`run create` 的成功结果（唯一实现）。

    两个调用点：本次创建完成（`_advance_run_create`）与"记录已落盘、只差清意图"的重入
    （`create` 的续做分支，不重写记录）。两者出口形状必须一致，否则重试与首次调用
    给出的下一步会不同。
    """
    # 定义是 Git 跟踪的用户数据，准备通道不授权提交（设计稿 §5.7）；创建不强制先入库。
    # 2026-12-02 起未提交的无关路径默认忽略（不再挡开工），所以这里只报告事实与人的处置选择，
    # 不再宣称"首任务开工前必须提交或移走"。
    from . import scope as _scope_mod

    definition_rel = f"{USER_WORKFLOWS_REL}/{workflow_id}.md"
    definition_uncommitted = definition_rel in _scope_mod.uncommitted_paths(ctx.root)
    next_text = f"下一步 `run advance --run {run_id}` 推进首个适用步骤"
    if definition_uncommitted:
        next_text += ("；定义尚未入库：由人按准备处置决定提交或保留（准备通道不授权提交）；"
                      "保留时它只记为该准备范围的保留 WIP（不占写入范围前置、不阻断新对象创建），去向由人判断")
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", step_id=None, action_id=action.get("id"),
                                 action_state=action.get("state")),
        next_=next_text,
        facts={"run": {"id": run_id, "workflow_id": workflow_id, "digest": digest,
                       "snapshot": f"{RUNS_REL}/{run_id}/definition.md"},
               "definition_uncommitted": definition_uncommitted,
               "steps": [step for step in RUN_STEPS],
               },
    )


def _run_creation_matches(action, definition_digest, inputs_digest):
    """A pending run.create intent belongs to this request only if both the
    definition and the approved inputs match. Comparing inputs alone would
    collapse two different workflows with empty/equal inputs into a duplicate.
    """
    targets = {item.get("kind"): item.get("id") for item in action.get("targets") or []
               if isinstance(item, dict)}
    return (targets.get("definition-digest") == definition_digest
            and (action.get("inputs") or {}).get("inputs_digest") == inputs_digest)


def _resume_run_create(ctx, key, action, text):
    """按**原意图**续做：目标取自 action.targets，定义字节若已变则拒（快照不可重建）。"""
    targets = {item.get("kind"): item.get("id") for item in action.get("targets") or []
               if isinstance(item, dict)}
    digest = targets.get("definition-digest")
    current = "sha256:" + records.sha256_hex(text.encode("utf-8"))
    if current != digest:
        raise DefinitionError("WF_RECORD_INVALID",
                              {"reason": "definition changed after the interrupted creation",
                               "intent": digest, "current": current,
                               "exits": ["把定义改回原版本后重入", "放弃该意图后重新 create"]})
    workflow_id = targets.get("definition")
    inputs = action.get("inputs") or {}
    creation = inputs.get("creation")
    if not isinstance(creation, dict):
        from . import session as session_mod

        raise DefinitionError(
            "WF_RECORD_INVALID",
            {"reason": "pending run.create intent lacks its fixed creation input",
             "run": targets.get("run"),
             "path": _rel(ctx.root, session_mod.runtime_path(ctx.root, key))},
            next_="先按 `wf inspect` 核对原意图与快照；仅在确认实例记录尚未落盘后，由人备份并移走该旧意图再重新创建")
    return _advance_run_create(ctx, key, action, text, creation,
                               workflow_id, digest, inputs.get("authorization"),
                               request_id=inputs.get("request_id"),
                               request_digest=inputs.get("request_digest"))


ADVANCE_STEPS = ("resolve_step", "create_or_reuse_task", "record_cursor")


def _step_outputs(doc, step_id, instance_inputs, root=None, run_id=None):
    """步骤产物的引用（机制稿 §7.3：`step_results` 保存本次消费摘要）。

    字面路径直接用；`{input: name}` 按实例输入解析；解不出的保留声明并标 `resolved: false`
    ——**不猜路径**（猜出来的路径会让后续"复用"判断建立在假事实上）。

    `kind=step_artifact` 的记录路径是**相对实例产物根**的片段，这里展开成仓库相对路径
    （`artifact_root(run_id, step_id)`）；没有 `run_id` 时无法确定实例，按未解析记录，
    不退回项目根（那会让共享位置冒充实例产物，r3 后续审查 a.3）。
    """
    for step in _ordered_steps(doc):
        if step.get("id") != step_id:
            continue
        found = []
        for output in step.get("outputs") or []:
            if not isinstance(output, dict):
                continue
            kind = output.get("kind")
            declared = output.get("path")
            entry = {"id": output.get("id"), "kind": kind}
            if isinstance(declared, str):
                entry.update({"path": declared, "resolved": True})
            elif isinstance(declared, dict) and declared.get("input"):
                value = instance_inputs.get(declared["input"])
                if isinstance(value, str):
                    entry.update({"path": value, "resolved": True,
                                  "from_input": declared["input"]})
                else:
                    entry.update({"path": declared, "resolved": False,
                                  "from_input": declared["input"]})
            else:
                entry.update({"path": None, "resolved": False})
            if entry.get("resolved") and kind == "step_artifact":
                segment = _artifact_segment(entry["path"])
                if segment is None or not run_id:
                    entry.update({"resolved": False, "artifact_root": artifact_root(
                        str(run_id), step_id)})
                else:
                    entry["path"] = (f"{artifact_root(str(run_id), step_id)}/{segment}"
                                     .replace("{run}", str(run_id)).replace("{step}", step_id))
            # `resolved` 只表示"路径能解出来"，不等于产物存在：两者分开记，
            # 下游据此判断"声明的产物是否真的落地"（六轮审查 b-2）。
            path = entry.get("path") if entry.get("resolved") and isinstance(entry.get("path"), str) else None
            absolute = join(str(root), path) if (path and root) else None
            exists = bool(absolute) and os.path.isfile(absolute)
            found.append(dict(entry, exists=exists,
                              # 记录当时的字节摘要：归档后产物被替换时，实例收尾要能发现
                              # "提交的字节不是上游 Check 验过的那份"（r3 后续审查 a.2）。
                              digest=records.file_digest(absolute) if exists else None,
                              required=output.get("required") is not False))
        return found
    return []


def _missing_required_outputs(step, outputs):
    """步骤声明的必需产物是否真实落盘（R1，2026-12-02 r3）。

    只核可计算事实：声明里有 required（缺省 true）的 output，其路径能解析且当前文件存在。
    业务用途是否满足仍由 AI 判断；本函数不替代产物验收，只阻止"声明了必需产物却从未落地"
    的步骤被记为 satisfied。
    """
    found = {str(item.get("id")): item for item in outputs or [] if isinstance(item, dict)}
    missing = []
    for output in (step or {}).get("outputs") or []:
        if not isinstance(output, dict) or output.get("required") is False:
            continue
        output_id = str(output.get("id"))
        item = found.get(output_id)
        if item is None:
            missing.append({"output": output_id, "reason": "output was not recorded"})
            continue
        if not item.get("resolved") or not item.get("path"):
            missing.append({"output": output_id, "path": item.get("path"),
                            "reason": "path is not resolvable"})
            continue
        if not item.get("exists"):
            missing.append({"output": output_id, "path": item.get("path"),
                            "reason": "required artifact is not on disk"})
    return missing


def task_step_artifact_paths(ctx, task):
    """本任务所属实例步骤声明的 `step_artifact` 路径（仓库相对，未落盘也返回）。

    供 Check 的内容指纹使用：产物在实例目录里，不是任务交付集合的成员，但它就是这一步
    验收过的内容。纳入指纹后，产物在 Check 之后被替换会让旧 Check 失效
    （r3 后续审查 b.1）。快照/记录不可读时返回空——该事实由锚点计算自己报。
    """
    run_id = (task or {}).get("run_id")
    if not run_id:
        return []
    run = load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        return []
    try:
        doc, _bytes = fixed_snapshot(ctx, run)
    except DefinitionError:
        return []
    task_id = task.get("id")
    step_id = next((sid for sid, mapping in (run.get("task_map") or {}).items()
                    if isinstance(mapping, dict) and mapping.get("task_id") == task_id), None)
    if step_id is None:
        return []
    outputs = _step_outputs(doc, step_id, run.get("inputs") or {}, root=ctx.root, run_id=run_id)
    return sorted(item["path"] for item in outputs
                  if item.get("kind") == "step_artifact" and item.get("resolved") and item.get("path"))


def step_output_source_path(ctx, task, stored, consumer_ids=()):
    """`stored_in {kind: step_output}` 当前解析到的产物路径；解不出返回 None。

    批准与 Check 共用同一来源判定：上游产物被删、被改或换实例后，下游这条验证声明的
    来源就不成立，不能只凭计划里的同名 id 继续执行（r3 后续审查 b.1）。
    """
    run_id = (task or {}).get("run_id")
    if not run_id or not isinstance(stored, dict):
        return None
    run = load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        return None
    step_results = run.get("step_results") or {}
    result = step_results.get(stored.get("step_id")) or {}
    found = next((item for item in result.get("outputs") or []
                  if isinstance(item, dict) and item.get("id") == stored.get("output_id")), None)
    if found and found.get("resolved") and found.get("path"):
        return found["path"]
    # 上游合法略过时，验证来源可以是定义声明的替代文件：推进与批准都接受这条分支，
    # Check 必须用同一解析，否则合法流程会在 Check 卡死（r3 后续审查 a.3）。
    try:
        doc, _bytes = fixed_snapshot(ctx, run)
    except DefinitionError:
        return None
    current_step = next((sid for sid, mapping in (run.get("task_map") or {}).items()
                         if isinstance(mapping, dict) and mapping.get("task_id") == task.get("id")),
                        None)
    candidates = [current_step, stored.get("verification_id"), *consumer_ids]
    alternative = _declared_alternative(doc, _step_by_id(doc, stored.get("step_id")),
                                        [item for item in candidates if item],
                                        stored.get("output_id"))
    if not alternative or alternative.get("mode") == "unused":
        return None
    path, _detail = _replacement_path(ctx, doc, alternative.get("replacement"), step_results,
                                      run.get("inputs") or {}, step_id=current_step)
    return path


def required_output_problems_for_task(ctx, task):
    """任务**归档前**就核必需产物：该任务所属实例步骤声明的 `required` 产物是否落盘。

    返回 `(step_id, missing)`；无实例归属、无该步骤或全部落盘时返回 `(None, [])`。

    为什么放在归档前（r3 后续审查 a.1）：`run advance` 的同一核对发生在生产任务正常归档
    **之后**，此时任务已进终态，出口只能是"补产物/终止实例"——一次漏产物因此升级成流程事故。
    落盘是确定性事实，归档前就能判；这里只读，不写任何记录。
    """
    from . import tasks as tasks_mod

    run_id = (task or {}).get("run_id")
    if not run_id:
        return None, []
    run = load_run(ctx.root, run_id)
    if not isinstance(run, dict) or run.get("terminal") is not None:
        return None, []
    doc, _bytes = fixed_snapshot(ctx, run)
    task_id = task.get("id")
    step_id = next((sid for sid, mapping in (run.get("task_map") or {}).items()
                    if isinstance(mapping, dict) and mapping.get("task_id") == task_id), None)
    if step_id is None:
        return None, []
    step = _step_by_id(doc, step_id)
    if step is None:
        return None, []
    outputs = _step_outputs(doc, step_id, run.get("inputs") or {}, root=ctx.root, run_id=run_id)
    return step_id, _missing_required_outputs(step, outputs)


def step_skippable(step):
    """该步骤**是否允许**略过（唯一判据）：静态校验保证 `required=false ⇔ skip 声明存在`，
    所以 `skip` 是对象即可略；必需步骤的 `skip` 必然是 null。

    创建校验、推进与收尾都消费这一个函数——把"可略"当纪律判断，会让 `creation.steps` 里
    一句 `skipped` 变成绕过必需步骤的许可。
    """
    return isinstance((step or {}).get("skip"), dict)


def _applicability(creation, doc):
    """步骤适用性：已声明值优先；未声明时必需步骤适用、可略步骤 deferred。

    `deferred` 不是"适用"也不是"略过"：它在首次推进时由 `skip.decision_point` 的
    人判答复决定（机制稿 §7.3）。创建时已表态的 `applicable`/`skipped` 是人的决定，
    直接复用，不再重复索取。
    """
    declared = (creation or {}).get("steps") or {}
    result = {}
    for step in doc.get("steps") or []:
        if not isinstance(step, dict) or not step.get("id"):
            continue
        step_id = step["id"]
        if step_id in declared:
            result[step_id] = declared[step_id]
        elif step_skippable(step):
            result[step_id] = "deferred"
        else:
            result[step_id] = "applicable"
    return result


def _skipped_result_allowed(step, result):
    """收尾重算适用性时，承认 advance 已合法落盘的 skipped（唯一判据）。

    - `creation`：创建时已表态，advance 直接复用；
    - `decision`：deferred 的 `skip.decision_point` 答复，首项=允许略过；advance 已核过
      判点/选项/实例绑定，finish 只复核记录形制，不重新找人判。
    缺 `decision_source` 不接受：无法证明这次略过合法，出口是重下决定/repair。
    """
    if not step_skippable(step):
        return False
    if not isinstance(result, dict) or result.get("kind") != "skipped":
        return False
    source = result.get("decision_source")
    if source == "creation":
        return True
    if source != "decision":
        return False
    point = _step_skip_point(step)
    choices = (point or {}).get("choices") or []
    if not choices:
        return False
    # advance 把实际选项写为 decision 字符串，完整答复单独保存在 decision_detail。
    return result.get("decision") == choices[0]


def _allowed_result_kinds(step, declared, result):
    """该步骤在收尾时允许的落盘结果类型（唯一判据）。

    `declared` 取创建输入的适用性；`result` 取已落盘的步骤结果。两者都只是输入，
    结论只在这里产生，advance/finish 不各自维护一套。
    """
    if declared == "skipped" and step_skippable(step):
        return ("skipped", "satisfied")
    if _skipped_result_allowed(step, result):
        return ("skipped", "satisfied")
    return ("satisfied",)


def _ordered_steps(doc):
    return [step for step in doc.get("steps") or [] if isinstance(step, dict) and step.get("id")]


def _step_by_id(doc, step_id):
    """按 id 取步骤（唯一定义：只有 `_ordered_steps` 里的条目才是可执行步骤）。"""
    for step in _ordered_steps(doc):
        if step.get("id") == step_id:
            return step
    return None


def steps_all_recorded(ctx, run):
    """每个步骤都已有落盘结果（`run finish` 的前提之一，供状态页判"该收工还是该推进"）。

    问的是"步骤面还有没有没记结果的"，不是"下一步是哪个"——后者由 `_next_step` 回答。
    状态页此前只按游标给 `run advance`，末步已结案后照它执行一次没有任何事实变化
    （2026-12-13 案例：`status --run` 与 `run advance` 的下一跳互相矛盾）。
    """
    try:
        doc, _bytes = fixed_snapshot(ctx, run)
    except DefinitionError:
        return False
    results = run.get("step_results") or {}
    ids = [step.get("id") for step in _ordered_steps(doc) if step.get("id")]
    return bool(ids) and all(step_id in results for step_id in ids)


def _next_step(doc, step_id, step_results=None):
    """下一个**尚无结果**的步骤；到头返回 None。

    跳过 `step_results` 里已记结果的步骤（含人判答复与 `skipped`），这样「返工返回定位后
    重入」与「重入同一条命令」都不会把已经结案的步骤再走一遍。游标不在定义里时报
    `WF_HISTORY_UNRESOLVED`——那是记录损坏，不按"从头开始"放行。
    """
    ordered = _ordered_steps(doc)
    ids = [step["id"] for step in ordered]
    if step_id and step_id not in ids:
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "cursor step is not declared by the snapshot",
                               "step": step_id})
    start = 0 if not step_id else ids.index(step_id) + 1
    for step in ordered[start:]:
        if (step_results or {}).get(step["id"]):
            continue
        return step
    return None



def _replacement_path(ctx, doc, source, step_results, instance_inputs=None, step_id=None):
    """`skip.downstream[].replacement` 解析出的真实文件路径（只核事实）。

    `from: input` 也在这里解析：静态校验允许它（实例输入可以是路径），运行期就必须给出
    同一结论——否则人写下的合法声明会到"上游真的被略过"那一刻才硬失败（八轮审查 a-3）。
    推进、批准与 Check 共用这一处解析，避免"推进接受替代、Check 只认原产物"的分叉
    （r3 后续审查 a.3）。
    """
    if not isinstance(source, dict):
        return None, "replacement reference missing"
    kind = source.get("from")
    if kind == "project":
        path = source.get("path")
        ok = bool(path) and os.path.isfile(join(ctx.root, str(path)))
        return (str(path) if ok else None), ("" if ok else f"project path not found: {path}")
    if kind == "input":
        name = source.get("name")
        value = (instance_inputs or {}).get(name) if isinstance(instance_inputs, dict) else None
        if not isinstance(value, str) or not value:
            return None, f"instance input {name!r} is not a path value"
        ok = os.path.isfile(join(ctx.root, value))
        return (value if ok else None), ("" if ok else
                                          f"replacement path from input {name!r} not found: {value}")
    if kind == "action":
        # 同一任务内更早动作的既有产物也可作替代：定义校验允许 `from: action`，
        # 运行期就必须用同一判据解析（r3 后续审查 a.4）。
        path = _action_output_path(doc, source.get("action"), source.get("output"),
                                   instance_inputs, step_id=step_id)
        ok = bool(path) and os.path.isfile(join(ctx.root, str(path)))
        return (str(path) if ok else None), ("" if ok else
                                             f"action output missing: {source.get('action')}/{source.get('output')}")
    if kind == "step":
        upstream = step_results.get(source.get("step")) or {}
        output = next((item for item in upstream.get("outputs") or []
                       if isinstance(item, dict) and item.get("id") == source.get("output")), None)
        if output is None:
            return None, f"replacement output not produced: {source.get('step')}/{source.get('output')}"
        path = output.get("path")
        ok = bool(path) and os.path.isfile(join(ctx.root, str(path)))
        return (str(path) if ok else None), ("" if ok else f"replacement artifact missing: {path}")
    return None, f"replacement from must be project|input|step, got {kind}"


def _action_output_path(doc, action_id, output_id, instance_inputs=None, step_id=None):
    """动作声明产物的路径（字面或 `{input: name}`）；找不到返回 None。

    `step_id` 指定所属步骤：不同步骤可以复用同一动作 id/产物 id，不限定步骤会
    取到前一步的文件，把错误文件当成本动作的完成证据（r3 后续审查 a.3）。
    """
    for step in (doc or {}).get("steps") or []:
        if not isinstance(step, dict):
            continue
        if step_id is not None and step.get("id") != step_id:
            continue
        for action in step.get("actions") or []:
            if not isinstance(action, dict) or action.get("id") != action_id:
                continue
            for output in action.get("outputs") or []:
                if not isinstance(output, dict) or output.get("id") != output_id:
                    continue
                declared = output.get("path")
                if isinstance(declared, str):
                    return declared
                if isinstance(declared, dict) and declared.get("input"):
                    value = (instance_inputs or {}).get(declared["input"])
                    return value if isinstance(value, str) else None
    return None


def _replacement_ready(ctx, doc, source, step_results, instance_inputs=None, step_id=None):
    """替代来源是否落实（`_replacement_path` 的布尔投影，唯一实现）。"""
    path, detail = _replacement_path(ctx, doc, source, step_results, instance_inputs,
                                     step_id=step_id)
    return bool(path), detail


def _declared_alternative(doc, source_step, consumer_id, output_id=None):
    """上游略过时，定义里为该消费方声明的替代（`unused` 或 `replacement`）。

    `consumer_id` 可以是单个 id，也可以是候选 id 列表：定义校验允许把 consumer 声明到
    步骤、动作或验证的 id（`_consumer_index`），推进时同一条引用要按这三种身份都能命中
    （2026-12-02 盲审 #8——此前只按步骤 id 查，合法的动作/验证级声明会在推进时被判缺依赖）。
    """
    candidates = [consumer_id] if isinstance(consumer_id, str) else list(consumer_id or [])
    skip = (source_step or {}).get("skip") or {}
    for item in skip.get("downstream") or []:
        if not isinstance(item, dict) or item.get("consumer") not in candidates:
            continue
        # 同一下游消费多份产物时，替代必须对应**这一份**：只匹配 consumer 会让
        # 第一份的替代给第二份抵账（r3 后续审查 b.4）。
        if output_id is not None and item.get("output") not in (None, output_id):
            continue
        return item
    return None


def step_contract(doc, step, *, run_id, run, workflow_id):
    """把定义的步骤声明转成任务记录里的契约（机制只搬运声明，不解释业务语义）。

    - `actions`：必做动作，`result` 初始 `pending`（既有 `tasks.work_satisfied_fact` 已按此判待办）；
    - `human_points`：步骤内人判点（Check 要求有对应决定）；
    - `verifications`：声明摘要（Check 要求同 id 出现在**已批准 plan** 里）；
    - `verification_runs`：单次验证运行的记录位（空列表，追加写）。
    """
    actions = []
    for action in step.get("actions") or []:
        if not isinstance(action, dict) or not isinstance(action.get("id"), str):
            continue
        actions.append({"id": action["id"],
                        "text": action.get("text"),
                        "required": action.get("required") is not False,
                        # 动作级引用也要随契约落盘：后续动作/验证声明 `from: action` 时，
                        # AI 在任务记录里就能看到该动作应产出什么（r3 后续审查 b.3）。
                        "inputs": [dict(item) if isinstance(item, dict) else item
                                   for item in action.get("inputs") or []],
                        "outputs": [dict(item) if isinstance(item, dict) else item
                                    for item in action.get("outputs") or []],
                        "skip": action.get("skip"),
                        "human_points": [dict(item) for item in action.get("human_points") or []
                                         if isinstance(item, dict)],
                        "result": "pending",
                        "result_plan_version": None})
    # 步骤级 `skip.decision_point` 是实例级“做不做”的控制点，已在推进时消费；
    # 不再作为任务内人判点重复索取（R1b）。动作级判点保持原样，由 Check 的
    # waived 逻辑按同一判点选项核。
    skip_point = _step_skip_point(step)
    skip_point_id = skip_point.get("id") if isinstance(skip_point, dict) else None
    human_points = [{"id": item.get("id"), "question": item.get("question"),
                     "choices": list(item.get("choices")) if isinstance(item.get("choices"), list)
                     else item.get("choices")}
                    for item in step.get("human_points") or []
                    if isinstance(item, dict) and isinstance(item.get("id"), str)
                    and item.get("id") != skip_point_id]
    verifications = []
    for item in step.get("verifications") or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        entry = {"id": item.get("id"), "source": item.get("source"),
                 "consume_at": item.get("consume_at")}
        # 定义已通过校验。外部来源可省略落点 id，在落盘前把定义缺省解析为显式 id。
        if isinstance(item.get("established_by"), dict):
            entry["established_by"] = dict(item["established_by"])
        if isinstance(item.get("stored_in"), dict):
            stored = dict(item["stored_in"])
            if stored.get("kind") in ("project_file", "step_output") and stored.get("verification_id") is None:
                stored["verification_id"] = item["id"]
            entry["stored_in"] = stored
        verifications.append(entry)
    acceptance = [dict(item) if isinstance(item, dict) else item
                  for item in step.get("acceptance") or []]
    # 产物契约随任务落盘：产物是这一步的交付事实，AI 应在开工时就看见"必须产出哪个路径"，
    # 而不是等归档预检才发现漏了（r3 后续审查 b.2）。step_artifact 在这里就展开成实例
    # 专属的仓库相对路径，见 `artifact_root`。
    outputs = []
    for item in step.get("outputs") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        declared = item.get("path")
        entry = {"id": item.get("id"), "kind": kind,
                 "required": item.get("required") is not False}
        if isinstance(declared, str):
            if kind == "step_artifact":
                segment = _artifact_segment(declared) or declared
                entry["path"] = (f"{artifact_root(run_id, step.get('id'))}/{segment}"
                                 .replace("{run}", str(run_id)).replace("{step}", str(step.get("id"))))
            else:
                entry["path"] = declared
        elif isinstance(declared, dict) and declared.get("input"):
            # `{input: name}` 按实例输入解析成真实落点：AI 在 status 里看到的就是要写的路径，
            # 不必回读定义与输入记录（r3 后续审查 b.5）。解不出时保留声明并标未解析。
            value = (run.get("inputs") or {}).get(declared["input"])
            if isinstance(value, str):
                if kind == "step_artifact":
                    segment = _artifact_segment(value) or value
                    entry["path"] = (f"{artifact_root(run_id, step.get('id'))}/{segment}"
                                     .replace("{run}", str(run_id)).replace("{step}", str(step.get("id"))))
                else:
                    entry["path"] = value
                entry["from_input"] = declared["input"]
            else:
                entry.update({"path": declared, "resolved": False,
                              "from_input": declared["input"]})
        elif isinstance(declared, dict):
            entry["path"] = declared
        outputs.append(entry)
    return {"step": {"workflow_id": workflow_id, "step_id": step.get("id"),
                     "definition_digest": (run.get("definition") or {}).get("digest"),
                     # 定义步骤的目标与验收随契约落进任务记录：起草 PRD 时可见；
                     # 结构化条目（带 id）由 `task-approve` 核对是否镜像进 plan。
                     "goal": step.get("goal"),
                     "acceptance": acceptance,
                     "outputs": outputs},
            "actions": actions,
            "human_points": human_points,
            "verifications": verifications,
            "verification_runs": []}


def _require_upstream_outputs(ctx, doc, step, step_results, instance_inputs=None):
    """`from: step` 的引用必须落在**当下真实存在**的产物上（机制稿 §7.2/§7.3）。

    三条机械事实各管一段，缺一项就不建下游任务（七轮审查 b-2）：
    ① 上游结果：`satisfied`，或**被合法略过且为该消费方声明了 unused/replacement**；
    ② 产物声明：本次结果里确实列出该 output；
    ③ 文件现状：**此刻**按磁盘核存在与内容——记录里的 `exists` 只是当时的事实，
       文件被删/被移走后再拿旧标记放行，等于用陈旧事实当证据。
    """
    by_id = {item.get("id"): item for item in doc.get("steps") or []
             if isinstance(item, dict) and item.get("id")}
    missing = []
    # 步骤顶层与步骤内动作的声明都是"本步骤要消费的引用"，同一套核验（机制稿 §7.1）
    declared_refs = list(step.get("inputs") or [])
    for action in step.get("actions") or []:
        # 可略动作的输入不是建任务前置：它本次可能不做，缺件应由 Check 在真的
        # 标记 done 时核，而不是让整个下游任务建不出来（r3 后续审查 b.4）。
        if isinstance(action, dict) and action.get("required") is not False:
            declared_refs.extend(action.get("inputs") or [])
    # 验证声明里的 `source: prior_step` + `stored_in: {kind: step_output, step_id, output_id}`
    # 与 `from: step` 是**同一条消费语义**（机制稿 §2.4「统一消费规则」）：下游步骤到达时，
    # 上游产物必须真实存在，不能只在记录里留一个"已满足"标记（2026-12-01 盲审 #2）。
    for item in step.get("verifications") or []:
        if not isinstance(item, dict) or item.get("source") != "prior_step":
            continue
        stored = item.get("stored_in")
        if isinstance(stored, dict) and stored.get("kind") == "step_output":
            declared_refs.append({"from": "step", "step": stored.get("step_id"),
                                  "output": stored.get("output_id"),
                                  "id": f"verification:{item.get('id')}",
                                  "verification_id": str(stored.get("verification_id")
                                                         or item.get("id"))})
    for entry in declared_refs:
        if not isinstance(entry, dict) or entry.get("from") != "step":
            continue
        source, output_id = entry.get("step"), entry.get("output")
        upstream = step_results.get(source) or {}
        kind = upstream.get("kind")
        if kind == "skipped":
            ref_id = str(entry.get("id") or "")
            candidates = [str(step.get("id"))]
            if ref_id:
                candidates.append(ref_id)
                if ref_id.startswith("verification:"):
                    candidates.append(ref_id[len("verification:"):])
            alternative = _declared_alternative(doc, by_id.get(source), candidates, output_id)
            if alternative is None:
                missing.append({"input": entry.get("id"), "step": source, "output": output_id,
                                "reason": "upstream step was skipped and no alternative is declared "
                                          "for this consumer"})
                continue
            if alternative.get("mode") == "unused":
                continue
            ready, detail = _replacement_ready(ctx, doc, alternative.get("replacement"),
                                               step_results, instance_inputs)
            if not ready:
                missing.append({"input": entry.get("id"), "step": source, "output": output_id,
                                "reason": "declared replacement is not available", "detail": detail,
                                "replacement": alternative.get("replacement")})
            continue
        if kind != "satisfied":
            missing.append({"input": entry.get("id"), "step": source, "output": output_id,
                            "reason": "upstream step has no satisfied result", "kind": kind})
            continue
        outputs = upstream.get("outputs") or []
        found = next((item for item in outputs
                      if isinstance(item, dict) and item.get("id") == output_id), None)
        if found is None:
            missing.append({"input": entry.get("id"), "step": source, "output": output_id,
                            "reason": "upstream result does not list this output",
                            "declared": [item.get("id") for item in outputs
                                         if isinstance(item, dict)]})
            continue
        path = found.get("path")
        if not found.get("resolved") or not path or not os.path.isfile(join(ctx.root, str(path))):
            missing.append({"input": entry.get("id"), "step": source, "output": output_id,
                            "path": path, "resolved": found.get("resolved"),
                            "exists": found.get("exists"),
                            "reason": "declared artifact is not on disk now"})
            continue
        if entry.get("verification_id"):
            # `prior_step` 的验证协议在**产物文件里**（机制稿 §2.4）：下游到达时，产物必须带
            # `wf-verifications:v1` 块并声明这条验证。只核文件存在会让任意同名文件冒充
            # 上游验证来源（r3 后续审查 b.2）。
            from . import check as check_mod

            entries, block_problems = check_mod.project_file_verifications(ctx, str(path))
            declared = [item for item in entries
                        if str(item.get("id")) == str(entry["verification_id"])]
            if block_problems or len(declared) != 1:
                missing.append({"input": entry.get("id"), "step": source, "output": output_id,
                                "path": path,
                                "reason": "upstream artifact does not declare this verification "
                                          "(wf-verifications:v1 block)",
                                "expected": entry["verification_id"],
                                "problems": block_problems})
    if missing:
        raise DefinitionError("WF_DEPENDENCY_UNMET",
                              {"reason": "upstream artifacts required by this step are missing",
                               "step": step.get("id"), "missing": missing,
                               "exits": ["回到上游步骤产出该产物（或改定义里的引用）",
                                         "上游确实要略过：在定义的 skip.downstream 里为该消费方声明 "
                                         "mode=unused 或 mode=replacement"]},
                              next_="下游需要上游产物：先让上游真正产出（或按声明的替代），再推进本步骤")


def _previous_task_step(doc, step_id, applicability=None, step_results=None):
    """上一个**未略过**的 task 步骤（机制稿 §7.3：顺序前置只直接引用它；human 步骤不生成任务边）。

    「未略过」有两个来源：创建时声明 `skipped`、以及实例里已记 `skipped` 的结果。
    漏掉这层过滤会让"前一任务步骤被略过"变成致命错误（`WF_DEPENDENCY_UNMET` 找不到任务），
    而机制要求的是**跳过它、直接引用更前面那个未略过的任务步骤**。
    """
    ordered = _ordered_steps(doc)
    previous = None
    for step in ordered:
        if step.get("id") == step_id:
            return previous
        if step.get("type") != "task":
            continue
        declared = (applicability or {}).get(step["id"], "applicable")
        recorded = ((step_results or {}).get(step["id"]) or {}).get("kind")
        if declared == "skipped" or recorded == "skipped":
            continue
        previous = step
    return previous


def _return_from_rework(ctx, run, sequence, cursor, task_map):
    """游标停在受控返工 R 上时的处置（机制稿 §6.2、§7.3）。

    规则：R 未归档 → 报告等待（推进不动）；R 已归档但 T 仍挂起 → 报告等待复评；
    R 已归档且 T 已复评（挂起已清）→ 把游标按 `resume_task` 返回 T 并报告，之后正常推进。
    返回 None 表示游标不在 R 上，调用方继续常规推进。
    """
    from . import actions as actions_mod, cli, lock, tasks as tasks_mod

    task_id = (cursor or {}).get("task_id")
    if not task_id:
        return None
    entry = next((item for item in sequence or []
                  if isinstance(item, dict) and item.get("task_id") == task_id), None)
    if entry is None:
        return None                      # 不是受控返工作务，按平常任务处理
    run_id = run.get("id")
    step_id = entry.get("step_id") or (cursor or {}).get("step_id")
    resume_task = entry.get("resume_task")
    rework = tasks_mod.load_task(ctx.root, task_id)
    if not isinstance(rework, dict):
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "controlled rework record missing", "task": task_id})
    if rework.get("status") != "archived":
        return codes.result(
            "WF_OK", object={"id": run_id},
            position_=codes.position(scope="run", step_id=step_id),
            next_="游标在受控返工 R 上：先完成 R（独立批准/开工/检查/归档）并 task-reassess，再回来推进",
            facts={"run": run_id, "controlled_rework": task_id, "resume_task": resume_task,
                   "step": step_id, "rework_status": rework.get("status"),
                   "note": "R 的归档不算原定义步骤完成（机制稿 §7.3）"})
    target = tasks_mod.load_task(ctx.root, resume_task) if resume_task else None
    if not isinstance(target, dict):
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "resume target missing", "task": resume_task})
    if target.get("suspended"):
        return codes.result(
            "WF_OK", object={"id": run_id},
            position_=codes.position(scope="run", step_id=step_id),
            next_="R 已归档但 T 仍挂起：先 task-reassess 清挂起，游标随后按登记返回 T",
            facts={"run": run_id, "controlled_rework": task_id, "resume_task": resume_task,
                   "rework_status": "archived", "resume_suspended": True, "step": step_id})
    # 返回定位：写回 run.advance 动作（游标是状态，须在动作里留痕）
    key = ctx.key()
    holder = ctx.require_held(run=run_id)[1]
    action = actions_mod.new_action(
        "run.advance", actions_mod.owner_ref("session", key, holder.get("scope")),
        int(run.get("revision", 0)),
        {"run": run_id, "restore_cursor": {"from": task_id, "to": resume_task}},
        steps=["restore_cursor"], head_before=actions_mod.head_of(ctx.root),
        targets=[{"kind": "run", "id": run_id}, {"kind": "task", "id": resume_task}])
    restored = dict(run, cursor={"step_id": step_id, "task_id": resume_task},
                    action=actions_mod.complete(
                        action, summary="run.advance restore cursor after rework"))
    records.write_json(run_path(ctx.root, run_id), restored)
    return codes.result(
        "WF_OK", object={"id": run_id},
        position_=codes.position(scope="run", step_id=step_id,
                                 action_id=restored["action"]["id"],
                                 action_state=restored["action"]["state"]),
        next_="已按登记的 resume_task 返回 T；继续推进该步骤（游标不再停在 R 上）",
        facts={"run": run_id, "controlled_rework": task_id, "resume_task": resume_task,
               "step": step_id, "cursor": restored["cursor"],
               "sequence_change": entry})


def _decision_bound_to_run(decision, run_id):
    """人判答复是否属于本次实例：subject 含实例 id，或对象摘要写成 `run:<id>`。

    定义摘要**不足以**绑定实例：同一份定义可以跑多个实例，输入与交付物不同，
    上一实例的答复会因此放行本次人判（r3 后续审查 a.2）。
    """
    from . import decisions as decisions_mod

    digest = decision.get("object_digest")
    if isinstance(digest, str) and digest.startswith("run:"):
        # 显式实例对象优先：写成另一实例时，subject 里提到本实例也不能把决定抢过来。
        return digest == f"run:{run_id}"
    return decisions_mod.subject_mentions(decision.get("subject"), str(run_id))


def _human_answer(decisions, step, exclude_ids=()):
    """人判答复：`subject` 里**整词**出现该步骤 id；`skip` 表示按 skip 处置（仅可略步骤）。

    整词匹配（与 `plan-q` 同一口径）：定义同时有 `api` 与 `api-docs` 时，子串匹配会让
    给 `api-docs` 的答复被 `api` 抢走（六轮复核 b.4）。`exclude_ids` 用于排除
    “同一份决定同时命中步骤 id 与其 skip 判点”的串用——一份决定只服务一个对象。
    """
    for decision in decisions or []:
        if not isinstance(decision, dict):
            continue
        if any(decisions_mod.subject_mentions(decision.get("subject"), str(item))
               for item in exclude_ids):
            continue
        # 整词覆盖：唯一实现在 `decisions.subject_mentions`（同一判据不在两处维护）
        if decisions_mod.subject_mentions(decision.get("subject"), str(step["id"])):
            return decision
    return None


def _step_skip_point(step):
    """步骤级 `skip.decision_point` 指向的人判点（唯一解析）。

    判点是**实例级控制点**：它决定“这一步本次做不做”，不是任务内的验收人判点；
    因此任务契约不再重复索取它（见 `step_contract`）。
    """
    skip = (step or {}).get("skip")
    if not isinstance(skip, dict):
        return None
    point_id = skip.get("decision_point")
    if not isinstance(point_id, str) or not point_id:
        return None
    for point in (step or {}).get("human_points") or []:
        if isinstance(point, dict) and point.get("id") == point_id:
            return point
    return None


def _step_skip_decision(decisions, step, run_id):
    """按判点 id 找绑定本实例的略过答复（不是按步骤 id）。

    返回 `(point, decision)`；判点不存在时 `(None, None)`。答复仍必须绑定本实例：
    同一份定义可跑多个实例，上一实例的旧答复不能替本次做决定（r3 后续审查 a.2）。
    """
    point = _step_skip_point(step)
    if point is None:
        return None, None
    for decision in decisions or []:
        if not isinstance(decision, dict):
            continue
        if not _decision_bound_to_run(decision, run_id):
            continue
        if decisions_mod.subject_mentions(decision.get("subject"), str(point.get("id"))):
            return point, decision
    return point, None


def next_task_requires_effective_config(ctx, run):
    """只读：无当前任务时，下一个未完成 task 步骤是否普通任务（ready 复用配置前置）。"""
    try:
        doc, _snapshot = fixed_snapshot(ctx, run)
    except Exception:
        return False
    if not isinstance(doc, dict):
        return False
    if (run.get("cursor") or {}).get("task_id"):
        return False
    results = run.get("step_results") if isinstance(run.get("step_results"), dict) else {}
    task_map = run.get("task_map") if isinstance(run.get("task_map"), dict) else {}
    for step in doc.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "task":
            continue
        step_id = step.get("id")
        if step_id in results:
            continue
        if (task_map.get(step_id) or {}).get("task_id"):
            return False
        return (step.get("task_kind") or "ordinary") == "ordinary"
    return False


def _run_advance_lock_scopes(ctx, run_id):
    """常规推进只锁当前实例；定义含自举子任务时再串行 task-init（与 task-new 共用）。"""
    scopes = [f"run:{run_id}"]
    try:
        run = load_run(ctx.root, run_id)
        if not isinstance(run, dict):
            return sorted(scopes)
        doc, _snapshot = fixed_snapshot(ctx, run)
        steps = doc.get("steps") if isinstance(doc, dict) else None
        if any(isinstance(step, dict) and step.get("type") == "task"
               and (step.get("task_kind") or "ordinary") in ("initialize", "bootstrap")
               for step in (steps if isinstance(steps, list) else [])):
            scopes.append("task-init")
    except Exception:   # 读取/快照问题在锁内按原入口报错；锁集合只作预判
        pass
    return sorted(scopes)


def advance(ctx, args):
    """`run advance --run <id> [--decision <path>]`：推进实例游标（机制稿 §7.3）。

    本批覆盖**最小闭环**：首达任务步骤建任务并写顺序边（重入不建第二份）、
    human 步骤记答复、可略步骤按 skip 记结果、前一任务归档持久化可核后记 satisfied 并推进。
    实例记录上的 `run.advance` 动作固定目标（新任务/顺序边/游标），中断按原意图续做。
    """
    from . import actions as actions_mod, cli, lock, session as session_mod, tasks as tasks_mod

    run_id = _run_id_or_binding(ctx, args)
    decision_path = args.value("--decision")
    if not run_id:
        raise DefinitionError("WF_USAGE_INVALID",
                              {"reason": "run advance requires --run <id>",
                               "exits": ["补 `--run <id>`（对象由显式 --run 给出，不读持久绑定）",
                                         "或先 `wf status --short --run <id>` 核对实例游标"]})
    decisions = cli._load_decision(decision_path) if decision_path else []
    key = ctx.key()
    with lock.acquire(ctx.root, holder_hint="run advance",
                      scopes=_run_advance_lock_scopes(ctx, run_id)):
        # 写路径只核对象键：会话当前对象必须就是该 run；没有代次/写权门禁。
        object_ref = session_mod.object_ref(key) or {}
        if (object_ref.get("kind") != "run"
                or object_ref.get("id") != run_id):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "explicit object does not match this run",
                                   "binding": object_ref})
        run = load_run(ctx.root, run_id)
        _require_current_run_schema(run, run_id)
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing",
                                                           "run": run_id})
        if run.get("terminal"):
            # 终态实例对 advance 一律不可推进；但"是否已完整持久化"要和结案入口同一结论：
            # 记录组（自身或子对象）未闭合时给出续做入口，不让人把它当作已完成（H03/H04）。
            _settlement = instance_settlement(ctx, run)
            if _settlement["complete"]:
                raise DefinitionError("WF_BINDING_MISMATCH",
                                      {"reason": "run already ended",
                                       "terminal": run.get("terminal"), "persisted": True})
            _resume = _settlement_resume_command(_settlement)
            _diagnose = _resume == "wf inspect"
            raise DefinitionError(
                "WF_BINDING_MISMATCH",
                {"reason": "run already ended but its record groups are not closed",
                 "terminal": run.get("terminal"), "persisted": False,
                 "record_pending": _settlement["record_pending"],
                 "pending_task_records": _settlement["pending_task_records"],
                 "missing": _settlement.get("missing") or [],
                 "unverifiable": _settlement.get("unverifiable") or [],
                 "resume": _resume,
                 "exits": ([f"`{_resume}` 只读核对缺失/不可核实的子记录与历史；"
                            "缺失记录不得靠新建空对象或重执行业务补齐"]
                           if _diagnose else
                           [f"先重入 `{_resume}` 续做固定提交步骤（原授权在记录里）",
                            "补齐后再选择下一对象"])},
                next_=(f"实例已结束但子记录缺失/不可核实：先 `{_resume}` 只读诊断"
                       if _diagnose else
                       f"实例已结束但记录组未闭合：先重入 `{_resume}` 续做提交"))
        if run.get("paused"):
            raise DefinitionError("WF_ACTION_INCOMPLETE",
                                  {"reason": "run is paused", "exit": "先 run resume 或终止实例"})
        # 结案意图一旦写入，实例只能续做结案：终止处置中断时推进仍会移动游标，
        # 等于绕过人的停止决定（r3 后续审查 b.1）。
        _closing_mode = (run.get("closing") or {}).get("mode")
        if _closing_mode:
            _resume = "run terminate" if _closing_mode == "abnormal" else "run finish"
            raise DefinitionError("WF_ACTION_INCOMPLETE", {
                "reason": "run is being closed; advance is not allowed",
                "closing_mode": _closing_mode, "resume": _resume,
                "exits": [f"续做这次结案：`{_resume}`（按原有记录组/处置计划补完）",
                          "不要用 advance 移动游标：结案意图已生效"]},
                next_=f"实例正在结案：用 `{_resume}` 续做，不用 advance")
        # 固定快照：记录里的摘要必须仍等于快照文件本身（源定义改了不影响已固定实例）
        doc, _snapshot_bytes = fixed_snapshot(ctx, run)
        creation = run.get("creation_decision") or {}
        cursor = run.get("cursor") or {}
        step_results = dict(run.get("step_results") or {})
        task_map = dict(run.get("task_map") or {})
        sequence = list(run.get("sequence_changes") or [])

        # ⓪ 受控返工 R：游标临时定位在 R 时只执行 R 与既定返回定位，
        #    **不把 R 归档当作原定义步骤完成**（机制稿 §7.3、§6.2「按已登记返回目标恢复 T」）。
        returned = _return_from_rework(ctx, run, sequence, cursor, task_map)
        if returned is not None:
            return returned
        run = load_run(ctx.root, run_id) or run
        cursor = run.get("cursor") or {}
        step_results = dict(run.get("step_results") or {})

        # ① 先把「已完成的步骤」结掉。**按步骤类型与已落盘结果判**，不把「游标上有 step_id」
        #    当成「必然有任务」：人判步骤与可略步骤合法地没有任务映射（`task_id: null`），
        #    它们的结果就在 `step_results` 里，重入时直接结案推进下一步。
        current = cursor.get("step_id")
        settled = None
        if current:
            mapping = task_map.get(current) or {}
            task_id = mapping.get("task_id")
            recorded = step_results.get(current) or {}
            if task_id:
                task = tasks_mod.load_task(ctx.root, task_id)
                if task is None:
                    raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                          {"reason": "mapped task missing", "step": current,
                                           "task": task_id})
                # 完成判定只有一个权威（`tasks.settlement_facts`，I08 四态）：
                # 此前这里是 `terminal == "normal" and persisted` 的布尔合取，正常终态但
                # 记录组待提交会掉进下面的"异常归档"分支（0.0.74 复现的 P02）。
                settlement = tasks_mod.settlement_facts(ctx.root, task)
                if settlement.get("violation"):
                    _violation = settlement.get("violation") or {}
                    raise DefinitionError(
                        "WF_PERSISTENCE_FAILED" if _violation.get("changed")
                        else "WF_COMMIT_NOT_AUTHORIZED",
                        {"reason": "task has an unresolved commit content/scope violation",
                         "step": current, "task": task_id,
                         "violation": True, "commit_violation": _violation,
                         "exits": ["先由人处置该提交：恢复原字节/回退该提交，或重新确认；"
                                   "处置前不得把步骤记为 satisfied"],
                         },
                        next_="当前步骤存在未处置的越权/改写提交：先按出口由人处置，不要推进实例")
                if settlement["settled"] and not settlement["abnormal"]:
                    outputs = _step_outputs(doc, current, run.get("inputs") or {},
                                            root=ctx.root, run_id=run_id)
                    missing = _missing_required_outputs(_step_by_id(doc, current), outputs)
                    if missing:
                        raise DefinitionError(
                            "WF_OUTPUT_MISSING",
                            {"reason": "required step output is missing",
                             "step": current, "task": task_id, "missing": missing,
                             "exits": ["任务已归档而产物缺失（例如归档后被删）：优先从 Git 恢复被核过的字节",
                                       "原字节确实不可恢复：由人确认后用 "
                                       f"`run terminate --run {run_id}` 接管"
                                       "（终态记为异常终止；已归档任务不接受返工）",
                                       "若产物声明写错：改定义中的 output.path/required，"
                                       "并按 §5.7 的实例迁移/新建路径处理"]},
                            next_="该步骤的必需产物尚未真实落盘：先补齐产物或调整定义，"
                                  "不要把步骤记成 satisfied")
                    # 被核字节以任务 Check 时记录的快照为准：归档后、推进前被替换的
                    # 产物不能当新基准（r3 后续审查 b.3）。
                    checked_digests = (task.get("check") or {}).get("step_artifact_digests") or {}
                    changed = []
                    for item in outputs:
                        expected = checked_digests.get(item.get("path"))
                        if expected is None:
                            continue
                        if item.get("digest") != expected:
                            changed.append({"output": item.get("id"), "path": item.get("path"),
                                            "checked_digest": expected,
                                            "current_digest": item.get("digest")})
                        item["digest"] = expected
                    # 记录**仓库形态**的 git 内容身份（`mode:blob`）：`.gitattributes`/
                    # `core.autocrlf` 会让工作树字节与 blob 不同，结案要能用 Git 内容自证，
                    # 所以把 Check 核过的那份内容的仓库形态一并落盘（复核缺陷 2）。
                    for item in outputs:
                        path = item.get("path")
                        if (item.get("kind") != "step_artifact"
                                or not isinstance(path, str) or not path
                                or item.get("git_blob")
                                or not (item.get("digest"))):
                            continue
                        blob = tasks_mod.delivery_blob_ids(ctx.root, [path]).get(path)
                        if isinstance(blob, str) and blob != "unreadable":
                            item["git_blob"] = blob
                    if changed:
                        raise DefinitionError(
                            "WF_OUTPUT_MISSING",
                            {"reason": "step artifact content changed after Check",
                             "step": current, "task": task_id, "changed": changed,
                             "exits": ["从 Git 恢复被 Check 核过的那份产物字节后重入 "
                                       f"`run advance --run {run_id}`",
                                       "原字节不可恢复、又需要重新验收：由人裁定后 "
                                       f"`run terminate --run {run_id}` 接管"
                                       "（异常终止），或按 §5.7 迁移/重建实例",
                                       "若任务仍可返工：在**当前内容**上重跑 Check 后再推进"]},
                            next_="产物字节与该任务 Check 时记录的不一致：恢复或重跑 Check 后再推进")
                    settled = current
                    step_results[current] = {"kind": "satisfied", "task_id": task_id,
                                             "at": records.now_str(),
                                             "terminal": task.get("terminal"),
                                             "outputs": outputs}
                elif settlement["pending_record"] and settlement["abnormal"]:
                    # 异常归档（放弃）已落、记录组未入库：同样是**可恢复**态，但续做入口是
                    # 原操作 `task-abandon`——`archive` 按 finish 决定工作，对放弃必然被拒
                    # （0.0.76 复现的 F04）。此时也不能按"任务已异常归档"引导 terminate：
                    # 记录未闭合，实例处置必须等续做提交完成。
                    resume = settlement.get("resume") or {
                        "operation": "task-abandon",
                        "command": f"task-abandon --task {task_id}"}
                    raise DefinitionError(
                        "WF_ACTION_INCOMPLETE",
                        {"reason": "task abandoned but its record group is not committed yet",
                         "step": current, "task": task_id,
                         "terminal": settlement["terminal"],
                         "record_pending": True,
                         "record": settlement["record"],
                         "resume": resume,
                         "detail": settlement["reason"],
                         "exits": [f"重入原操作 `{resume.get('command')}` 续做记录组提交"
                                   "（放弃决定与逐项处置都在记录里，不需要重新决定）",
                                   "用 `status --task` 核对记录已入库后，再按实例处置继续"
                                   f"（`run terminate --run {run_id}`；已归档对象不接受新的业务决定）",
                                   "不要用 archive（它只续做正常归档），也不要用 advance"]},
                        next_="该步骤任务已异常归档但记录组未入库：先重入 "
                              f"`{resume.get('command')}` 续做提交，再按实例处置继续"
                              "（不要用 archive 或 run advance）")
                elif settlement["pending_record"]:
                    # 正常终态已落、记录组未入库：**可恢复**，不是异常终止。恢复动作就是重入
                    # 原 `archive` 补记录组提交（业务提交已在），然后重入 advance 即可推进。
                    raise DefinitionError(
                        "WF_ACTION_INCOMPLETE",
                        {"reason": "task archived but its record group is not committed yet",
                         "step": current, "task": task_id,
                         "terminal": settlement["terminal"],
                         "record_pending": True,
                         "record": settlement["record"],
                         "detail": settlement["reason"],
                         "exits": [f"重入 `archive --task {task_id}` 续做记录组提交"
                                   "（业务提交已落地，不会重复提交）",
                                   "用 `status --task` 核对 `archive_persisted` 为 true 后重入 "
                                   f"`run advance --run {run_id}`",
                                   f"不要用 `run terminate --run {run_id}`：这不是异常终止"]},
                        next_="该步骤任务已正常归档但记录组未入库：先重入 `archive --task "
                              f"{task_id}` 续做提交，再重入 "
                              f"`run advance --run {run_id}`（不要终止实例）")
                elif task.get("terminal"):
                    # 任务已异常归档：本步骤不会再被满足，实例层只剩「终止」这一条真实出口。
                    # 已归档对象不再接受新的业务决定：不能把预览会放行、正式执行必被拒的
                    # 入口推荐成恢复方式。
                    raise DefinitionError(
                        "WF_SEMANTIC_DECISION",
                        {"reason": "task ended abnormally; step is not satisfied",
                         "step": current, "task": task_id,
                         "terminal": task.get("terminal"),
                         "exits": [f"`run terminate --run {run_id}`：按逐任务处置计划（放弃/保留）"
                                   "异常终止实例",
                                   "若目标是继续做这件事：**新建任务承载**（新任务有自己的 Plan/批准），"
                                   "不在已归档的旧步骤上推进（已归档对象不再接受替换）"]},
                        next_="该步骤任务已异常归档：实例不再推进本步骤；用 "
                              f"`run terminate --run {run_id}` 逐任务处置")
            elif recorded.get("kind") in ("satisfied", "skipped"):
                # 人判答复、或按 creation 声明略过的步骤：结果已在盘上，重入即结案
                settled = current
            else:
                raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                      {"reason": "cursor step has neither a task nor a result",
                                       "step": current,
                                       "step_type": (_step_by_id(doc, current) or {}).get("type"),
                                       "recorded": recorded or None},
                                      next_="只读核对实例记录与快照；不按猜测补建任务")

        # ①' 当前步骤已有任务但还没正常归档：**停在原地等它**，不跳到下一步
        #    （机制稿 §7.3：任务四阶段完成且归档持久化可核后才记 satisfied 并推进 cursor）
        if current and settled is None:
            mapping = task_map.get(current) or {}
            if mapping.get("task_id"):
                return codes.result(
                    "WF_OK", object={"id": run_id},
                    position_=codes.position(scope="run", step_id=current,
                                             task_id=mapping["task_id"]),
                    next_="当前步骤的任务尚未正常归档：在该任务上完成四阶段后重入 advance",
                    facts={"run": run_id, "step": current, "task": mapping["task_id"],
                           "waiting": True, "cursor": cursor,
                           "step_results": step_results})

        # ② 找下一个要处理的步骤
        step = _next_step(doc, settled or current, step_results)
        if step is None:
            # 末步结案必须落盘：此前只回显 facts，`run finish` 重读磁盘仍看到该步骤未完成
            # （六轮审查 b-1：末步 advance 返回 WF_OK、写盘 0 次）。
            if settled:
                # 只补结果，**不动 cursor**：游标上的 task_id 还被写权释放前置与 current-task
                # 投影消费，置空会顺手改掉那两处的行为（自查：状态字段不做"顺手归一"）。
                run = dict(run, step_results=step_results)
                records.write_json(run_path(ctx.root, run_id), run)
            return codes.result("WF_OK", object={"id": run_id},
                                position_=codes.position(scope="run", step_id=settled),
                                next_=f"所有步骤已记录结果：`run finish --run {run_id}` 正常结束，"
                                      f"或 `run terminate --run {run_id}` 异常终止",
                                facts={"run": run_id, "cursor": cursor,
                                       "step_results": step_results, "settled": settled})
        step_id = step["id"]
        applicability = _applicability(creation, doc)
        # 人判答复必须绑定**本实例**：只按 subject 里的步骤 id 匹配，会把上一实例
        # 同一流程的旧答复当成本次确认（r3 后续审查 b.2）。
        _bound_decisions = [item for item in decisions or []
                            if isinstance(item, dict)
                            and _decision_bound_to_run(item, run_id)]
        _skip_point = _step_skip_point(step)
        decided = _human_answer(_bound_decisions, step,
                                exclude_ids=[_skip_point["id"]] if _skip_point else [])

        applicability_value = applicability.get(step_id)
        if applicability_value in ("skipped", "deferred"):
            # 可略步骤的判据是 `skip.decision_point`，不是步骤 id（R1）：动作级 waived
            # 已按同一判点选项判定，这里复用同一语义，避免两套口径。
            if not step_skippable(step):
                raise DefinitionError(
                    "WF_DEFINITION_INVALID",
                    {"reason": "step is required (skip=null); it cannot be skipped",
                     "step": step_id, "creation_steps": applicability,
                     "exits": ["按定义执行该步骤（建任务或回答人判点）",
                               "确要略过：改定义声明 skip 后由人重新确认创建输入（新实例）"]},
                    next_="必需步骤不能略过：回到该步骤执行，不要用创建输入绕过")
            point, skip_decision = _step_skip_decision(_bound_decisions, step, run_id)
            if point is None:
                raise DefinitionError(
                    "WF_DEFINITION_INVALID",
                    {"reason": "skip.decision_point does not resolve to a declared human point",
                     "step": step_id,
                     "decision_point": ((step.get("skip") or {}).get("decision_point"))},
                    next_="修定义后重新准备/创建；在途实例按固定快照继续，不改写历史")
            choices = point.get("choices") if isinstance(point.get("choices"), list) else []
            if len(choices) < 2:
                raise DefinitionError(
                    "WF_DEFINITION_INVALID",
                    {"reason": "skip decision point must declare at least two choices",
                     "step": step_id, "decision_point": point.get("id"),
                     "choices": point.get("choices")},
                    next_="在定义里为该判点补 choices（首项=允许略过，其他项=执行）")
            if applicability_value == "skipped" and skip_decision is None:
                # 创建时已明确表态略过：那是人的决定，直接复用，不再重复索取。
                step_results[step_id] = {"kind": "skipped", "at": records.now_str(),
                                         "decision": None, "decision_detail": None,
                                         "decision_point": point.get("id"),
                                         "decision_source": "creation",
                                         # 机制稿 §7.1：答复保存实际决定**及适用快照哈希**
                                         "definition_digest": (run.get("definition") or {}).get("digest")}
                run = dict(run, step_results=step_results,
                           cursor={"step_id": step_id, "task_id": None})
                records.write_json(run_path(ctx.root, run_id), run)
                return codes.result("WF_OK", object={"id": run_id},
                                    position_=codes.position(scope="run", step_id=step_id),
                                    next_="该步骤已按创建决定记 skipped；继续 advance 推进下一步",
                                    facts={"run": run_id, "step": step_id, "skipped": True,
                                           "decision_source": "creation",
                                           "cursor": run["cursor"], "step_results": step_results})
            if skip_decision is None:
                # deferred：创建时没有表态，现在到了判点。没有答复就停在原地，
                # 不把“人没看它”推断成“适用”，也不强建任务。
                unbound_skip = [item for item in decisions or []
                                if isinstance(item, dict)
                                and decisions_mod.subject_mentions(item.get("subject"),
                                                                   str(point.get("id")))
                                and not _decision_bound_to_run(item, run_id)]
                facts = {"reason": "optional step is deferred; answer its skip decision point first",
                         "step": step_id, "decision_point": point.get("id"),
                         "question": point.get("question"), "choices": choices,
                         "exits": [f"用 --decision 回答判点 {point.get('id')}："
                                   f"choice={choices[0]!r} 表示本次略过，其他声明选项表示执行",
                                   "要改变创建时的表态：按新的创建输入另开实例"]}
                if unbound_skip:
                    facts["reason"] = "skip decision answer is not bound to this run"
                    facts["unbound_answers"] = len(unbound_skip)
                    facts["exits"].insert(
                        0, f"答复须绑定本实例：subject 含 run id（{run_id}）"
                           f"或 object_digest=run:{run_id}")
                raise DefinitionError(
                    "WF_RECORD_INVALID" if unbound_skip else "WF_SEMANTIC_DECISION", facts,
                    next_=("答复存在但未绑定本实例：按上面第 1 条改好后重入"
                           if unbound_skip else
                           "该步骤是 deferred：先回答 skip.decision_point，再推进"))
            choice = str(skip_decision.get("choice") or "")
            if choice not in choices:
                raise DefinitionError(
                    "WF_RECORD_INVALID",
                    {"reason": "skip decision answer is not one of the declared choices",
                     "step": step_id, "decision_point": point.get("id"),
                     "got": choice, "choices": choices},
                    next_="按判点声明的选项重写答复后重入")
            allowed = choice == choices[0]
            if applicability_value == "skipped" and not allowed:
                # 创建输入说“本次略过”，同批判点答复却说“执行”：两条人的事实冲突，
                # 谁也不能覆盖谁，必须由人统一后重入。
                raise DefinitionError(
                    "WF_SEMANTIC_DECISION",
                    {"reason": "decision does not agree with the declared skip",
                     "step": step_id, "decision": choice, "decision_point": point.get("id"),
                     "creation_steps": applicability, "choices": choices,
                     "exits": ["用判点首项确认略过（subject 含该判点 id）",
                               "要执行该步骤：按新的创建输入另开实例"]},
                    next_="人判答复与创建输入冲突：按出口统一后再推进")
            if applicability_value == "deferred" and not allowed:
                # 判点回答“执行”：落到下面的 human/task 分支，按正常步骤推进。
                pass
            else:
                step_results[step_id] = {"kind": "skipped", "at": records.now_str(),
                                         "decision": choice,
                                         "decision_detail": skip_decision,
                                         "decision_point": point.get("id"),
                                         "decision_source": "decision",
                                         "definition_digest": (run.get("definition") or {}).get("digest")}
                run = dict(run, step_results=step_results,
                           cursor={"step_id": step_id, "task_id": None})
                records.write_json(run_path(ctx.root, run_id), run)
                return codes.result("WF_OK", object={"id": run_id},
                                    position_=codes.position(scope="run", step_id=step_id),
                                    next_="该步骤已记 skipped；继续 advance 推进下一步",
                                    facts={"run": run_id, "step": step_id, "skipped": True,
                                           "decision_source": "decision",
                                           "cursor": run["cursor"], "step_results": step_results})

        if step.get("type") == "human":
            # 人判步骤同样消费 `from: step` 输入：文件是否齐备是机械事实，预览是否合格
            # 才是人的判断（R2）。不能先落 satisfied 再让下游发现缺件。
            _require_upstream_outputs(ctx, doc, step, step_results, run.get("inputs") or {})
            if decided is None:
                # 答复存在但没绑定本实例时，不能报成“还没答复”——那会让 AI 按原样再交一次，
                # 原地打转（r5 盲审 #2 的同族：机制知道的事实必须写进下一步）。
                unbound = [item for item in decisions or []
                           if isinstance(item, dict)
                           and _human_answer([item], step,
                                             exclude_ids=[_skip_point["id"]] if _skip_point else [])
                           is not None
                           and not _decision_bound_to_run(item, run_id)]
                if unbound:
                    raise DefinitionError(
                        "WF_RECORD_INVALID",
                        {"reason": "answer is not bound to this run", "step": step_id,
                         "question": step.get("question"), "choices": step.get("choices"),
                         "unbound_answers": len(unbound)},
                        next_=(f"答复须绑定本实例：subject 含 run id（{run_id}）"
                               f"或 object_digest=run:{run_id}；按此改好后重入"))
                raise DefinitionError("WF_SEMANTIC_DECISION",
                                      {"reason": "human step needs an answer", "step": step_id,
                                       "question": step.get("question"),
                                       "choices": step.get("choices")},
                                      next_="用 --decision 记录答复（subject 含该步骤 id 与 run id）")
            if decided.get("choice") not in (step.get("choices") or []):
                raise DefinitionError("WF_RECORD_INVALID",
                                      {"reason": "answer is not one of the declared choices",
                                       "step": step_id, "got": decided.get("choice"),
                                       "choices": step.get("choices")})
            step_results[step_id] = {"kind": "satisfied", "at": records.now_str(),
                                     "decision": decided.get("choice"),
                                     "definition_digest": (run.get("definition") or {}).get("digest")}
            run = dict(run, step_results=step_results,
                       cursor={"step_id": step_id, "task_id": None})
            records.write_json(run_path(ctx.root, run_id), run)
            return codes.result("WF_OK", object={"id": run_id},
                                position_=codes.position(scope="run", step_id=step_id),
                                next_="人判步骤已记录；继续 advance 推进下一步",
                                facts={"run": run_id, "step": step_id, "answer": decided.get("choice"),
                                       "cursor": run["cursor"]})

        # ③ task 步骤：已映射就复用（重入不建第二份），否则按**预生成 id + 意图固定**创建
        mapping = task_map.get(step_id) or {}
        if mapping.get("task_id"):
            task_id = mapping["task_id"]
            task = tasks_mod.load_task(ctx.root, task_id)
            if task is None:
                raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                      {"reason": "mapped task missing", "task": task_id})
            return codes.result("WF_OK", object={"id": run_id},
                                position_=codes.position(scope="run", step_id=step_id,
                                                         task_id=task_id),
                                next_="该步骤的任务已生成：在其上完成四阶段后重入 advance 记 satisfied",
                                facts={"run": run_id, "step": step_id, "task": task_id,
                                       "reused": True, "cursor": cursor})
        _require_upstream_outputs(ctx, doc, step, step_results, run.get("inputs") or {})
        previous = _previous_task_step(doc, step_id, applicability, step_results)
        predecessors = []
        if previous is not None:
            prior_task = (task_map.get(previous["id"]) or {}).get("task_id")
            if not prior_task:
                raise DefinitionError("WF_DEPENDENCY_UNMET",
                                      {"reason": "previous task step has no task yet",
                                       "step": previous["id"]})
            prior_record = tasks_mod.load_task(ctx.root, prior_task)
            if not isinstance(prior_record, dict):
                raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                      {"reason": "previous step's task record missing or unreadable",
                                       "step": previous["id"], "task": prior_task,
                                       "exits": ["按 `inspect` 核对任务目录与历史",
                                                 "记录确实丢失时由人确认后处置；不要伪造记录"]})
            if prior_record.get("terminal") != "normal":
                raise DefinitionError("WF_DEPENDENCY_UNMET",
                                      {"reason": "previous step's task is not normally archived",
                                       "step": previous["id"], "task": prior_task,
                                       "terminal": prior_record.get("terminal")},
                                      next_="先完成并正常归档上一个任务，再推进")
            predecessors = [prior_task]
        # 续做而不是重建：锁内中断（例如"任务目录已发布、映射还没写"）后重入时，
        # 已登记的 `run.advance` 动作里固定着这次的 task id——沿用它，绝不再生成第二个。
        pending = run.get("action") or {}
        resume_task = None
        if (pending.get("kind") == "run.advance" and pending.get("state") != "done"
                and (pending.get("inputs") or {}).get("step") == step_id
                and (pending.get("inputs") or {}).get("run") == run_id):
            resume_task = (pending.get("inputs") or {}).get("task")
        task_kind = step.get("task_kind") or "ordinary"
        # 实例生成子任务与 `task-new` 共用同一自举前置（2026-12-22 复核）：
        # 首次接入的草稿基线不能生成普通子任务；已有在途自举任务时不能再生成第二个。
        tasks_mod.task_creation_prerequisite(ctx.root, task_kind,
                                             ignore_task_id=resume_task)
        task = tasks_mod.new_task_record(task_kind, step.get("title") or step_id)
        if resume_task:
            task["id"] = resume_task
        task["run_id"] = run_id
        task["prerequisites"] = list(predecessors)
        # 步骤契约随任务落盘（唯一写入点）：定义里声明的必做动作/步骤内人判点/验证来源
        # 从此有消费者（Check 准备段），不再只靠 AI 从定义重建（九/十轮审查的共同结论）。
        task["execution"] = dict(task.get("execution") or {},
                                 **step_contract(doc, step, run_id=run_id, run=run,
                                                 workflow_id=run.get("workflow_id")))
        inputs = {"run": run_id, "step": step_id, "task": task["id"],
                  "predecessors": sorted(predecessors)}
        action = (pending if resume_task else
                  actions_mod.new_action("run.advance",
                                         actions_mod.owner_ref(
                                             "session", key,
                                             {"object": {"kind": "run", "id": run_id}}),
                                         int(run.get("revision", 0)), inputs,
                                         steps=list(ADVANCE_STEPS),
                                         head_before=actions_mod.head_of(ctx.root),
                                         targets=[{"kind": "run", "id": run_id},
                                                  {"kind": "task", "id": task["id"]},
                                                  {"kind": "step", "id": step_id}]))
        run = dict(run, action=action)
        records.write_json(run_path(ctx.root, run_id), run)
        template = join(ctx.root, ".wf/templates/task")
        directory = join(ctx.root, f"{tasks_mod.TASKS_REL}/{tasks_mod.dir_name(task['id'], task['title'])}")
        staging = join(ctx.root, f"{tasks_mod.TASKS_REL}/.staging-{task['id']}")
        if os.path.exists(staging):
            raise cli.CliError("WF_TARGET_COLLISION", {"path": _rel(ctx.root, staging)})
        prefilled_plan = None
        if not os.path.exists(directory):
            tasks_mod._publish_task_tree(ctx, directory, staging, template, task)
            # 步骤声明的结构化验收与验证 id/consume_at：机制能算的字段由机制填，
            # AI 只补语义、执行细节与需要判断的映射（设计稿 §5.8、判据句）。
            prefilled_plan = tasks_mod.apply_step_plan_prefill(ctx, directory, task)
        elif not resume_task:
            # 不是本次中断留下的目录：真冲突（别把别人的任务认成自己的）
            raise cli.CliError("WF_TARGET_COLLISION", {"path": _rel(ctx.root, directory)})
        task_map[step_id] = {"task_id": task["id"], "predecessors": sorted(predecessors),
                             "superseded_ids": []}
        run = dict(run, task_map=task_map, step_results=step_results,
                   cursor={"step_id": step_id, "task_id": task["id"]},
                   action=actions_mod.complete(
                       action, summary="run.advance"))
        records.write_json(run_path(ctx.root, run_id), run)
        # 侧车只承载**有读取方**的会话本地意图（`pending_action`/`stop_request`）。
        # 2026-12-11：`binding_digest`/`instance_id`/`object`/`current_task`/`cursor`
        # 在这条写入后没有任何读取方（实例/游标事实都在 run 记录里），不再写。
    stale = [step for step in ADVANCE_STEPS if not _advance_step_done(ctx, run_id, run, step)]
    if stale:
        raise DefinitionError("WF_PERSISTENCE_FAILED",
                              {"reason": "run.advance step postcondition missing", "steps": stale},
                              next_=f"重入 `run advance --run {run_id}` 续做"
                                    "（按已固定的任务 id，不新建第二份）")
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", step_id=step_id, task_id=task["id"],
                                 action_id=run["action"]["id"],
                                 action_state=run["action"]["state"]),
        next_="在该任务上完成四阶段（Plan/Execute/Check/Finish）后重入 advance 记 satisfied",
        facts={"run": run_id, "step": step_id, "task": task["id"],
               "directory": _rel(ctx.root, directory),
               "predecessors": predecessors, "cursor": run["cursor"],
               # 预填了什么（空列表=定义没有结构化声明；problem 非空=PRD 块没法写，需人工修）
               "prefilled_plan": prefilled_plan,
               "terminated": sequence},
    )



def _advance_step_done(ctx, run_id, run, step):
    """`run.advance` 各步的真实后置（不看步骤字段）。"""
    from . import tasks as tasks_mod

    cursor = run.get("cursor") or {}
    step_id = cursor.get("step_id")
    mapping = (run.get("task_map") or {}).get(step_id) or {}
    task_id = mapping.get("task_id")
    if step == "resolve_step":
        return bool(step_id)
    if step == "create_or_reuse_task":
        if not task_id:
            return False
        record = tasks_mod.load_task(ctx.root, task_id)
        return isinstance(record, dict) and record.get("run_id") == run_id
    if step == "record_cursor":
        return cursor.get("task_id") == task_id and bool(task_id)
    return False


PAUSE_STEPS = ("record_reason", "pause_task", "write_run")


def _task_closed(task):
    """任务记录是否已经终态归档：已归档对象不接受实例暂停/恢复的附带修改。"""
    return bool(isinstance(task, dict) and eligibility.task_record(task)["frozen"])


def _reassert_current_task_pause(ctx, run, reason):
    """实例处于暂停态时，确保当前任务也暂停（幂等修复，不改 phase/status/游标）。"""
    from . import tasks as tasks_mod

    task_id = (run.get("cursor") or {}).get("task_id")
    if not task_id:
        return False
    task = tasks_mod.load_task(ctx.root, task_id)
    _require_current_task_schema(task, task_id)
    if (not isinstance(task, dict) or task.get("paused")
            or _task_closed(task)):
        return False
    directory = tasks_mod.task_dir(ctx.root, task_id)
    task = dict(task, paused=True,
                pause_reason={"reason": reason or "instance paused",
                              "at": records.now_str(), "by": "run.pause", "run": run.get("id")})
    tasks_mod.save_task(ctx.root, directory, task)
    return True


def record_run_keep(ctx, run, task_id, decision):
    """把当前任务的在范围内 WIP 记进 `handoff.wip`（§5.4 保留后释放，与 stop --keep 同形）。

    2026-12-01 盲审 #3：实例暂停后没有"保留改动"的正常出口——`stop` 拒绝实例，而保留记录
    缺失时实例推进的 WIP 事实不可见。这里补上保留记录：只收批准触碰面内的路径
    （§5.4 的同对象例外只覆盖当前任务批准范围内且归属明确的 WIP）；面外路径不登记。
    已有保留记录时不覆盖（幂等）。会话写权已退役（2026-12-05），本函数不涉及释放动作。
    """
    from . import fingerprint, paths as paths_mod, records as _records
    from . import scope as scope_mod, tasks as tasks_mod

    directory = tasks_mod.task_dir(ctx.root, task_id)
    task = tasks_mod.load_task(ctx.root, task_id) if directory else None
    if not directory or task is None:
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "current task missing", "task": task_id})
    _require_current_task_schema(task, task_id)
    _require_current_run_schema(run, run.get("id"))
    _existing_wip = (task.get("handoff") or {}).get("wip")
    if eligibility.task_record(task)["frozen"]:
        raise DefinitionError("WF_BINDING_MISMATCH", {
            "reason": "task is archived or terminal; run keep cannot write it",
            "task": task_id, "run": run.get("id"),
            "status": task.get("status"), "terminal": task.get("terminal")})
    receipts = tasks_mod.task_receipts(ctx.root)
    classified = scope_mod.classify_candidates(ctx.root, task, receipts=receipts)
    dirty = set(scope_mod.uncommitted_paths(ctx.root))
    owned = set(classified["buckets"].get("e") or []) | set(classified["buckets"].get("a") or [])
    touch = tasks_mod.approved_touch_paths(task)
    pending = sorted(owned & dirty)
    in_scope = [path for path in pending
                if any(paths_mod.match_path(pattern, path) for pattern in touch)]
    items = []
    for relative in in_scope:
        try:
            items.append(fingerprint.item(ctx.root, relative))
        except _records.RecordInvalid as exc:
            raise DefinitionError("WF_PATH_INVALID", {"reason": str(exc), "path": relative})
    if not items and isinstance(_existing_wip, dict) and _existing_wip:
        # 本次没有新的范围内 WIP：保留已有保留记录，不把它改写成空清单。
        return task
    task.setdefault("handoff", {})["wip"] = {
        "decision": decision,
        "object": {"kind": "run", "id": run.get("id")},
        "task_id": task_id,
        "step_id": (run.get("cursor") or {}).get("step_id"),
        "paths": items,
        "risks": [decision.get("reason")],
        "pending": [],
        "resolved": None,
    }
    tasks_mod.save_task(ctx.root, directory, task)
    return task


def _run_task_ids(ctx, run):
    """实例记录里出现的全部任务对象（含步骤、被替换旧任务、返工、结案快照）。"""
    from . import tasks as tasks_mod

    ids = set()
    if not isinstance(run, dict):
        return ids
    cursor = run.get("cursor") or {}
    if isinstance(cursor, dict) and cursor.get("task_id"):
        ids.add(str(cursor["task_id"]))
    for mapping in (run.get("task_map") or {}).values():
        if not isinstance(mapping, dict):
            continue
        if mapping.get("task_id"):
            ids.add(str(mapping["task_id"]))
        for old in mapping.get("superseded_ids") or []:
            if old:
                ids.add(str(old))
    for entry in run.get("sequence_changes") or []:
        if not isinstance(entry, dict):
            continue
        for key in ("task_id", "source_task", "resume_task"):
            if entry.get(key):
                ids.add(str(entry[key]))
        for old in entry.get("superseded_ids") or []:
            if old:
                ids.add(str(old))
    for item in ((run.get("closing") or {}).get("objects") or []):
        if isinstance(item, dict) and item.get("task"):
            ids.add(str(item["task"]))
    return ids


@contextlib.contextmanager
def _run_scoped_lock(ctx, run_id, holder_hint):
    """实例结案锁：run 与它引用的任务，按排序一次取齐；不同 run/任务互不阻塞。"""
    from . import lock

    scopes = {f"run:{run_id}"}
    for _attempt in range(8):
        run = load_run(ctx.root, run_id)
        if isinstance(run, dict):
            scopes |= {f"task:{task_id}" for task_id in _run_task_ids(ctx, run)}
        with lock.acquire(ctx.root, holder_hint=holder_hint, scopes=sorted(scopes)) as handle:
            fresh = load_run(ctx.root, run_id)
            fresh_scopes = {f"run:{run_id}"}
            if isinstance(fresh, dict):
                fresh_scopes |= {f"task:{task_id}" for task_id in _run_task_ids(ctx, fresh)}
            if fresh_scopes <= scopes:
                yield handle
                return
            scopes |= fresh_scopes
    raise DefinitionError("WF_WRITER_BUSY", {
        "reason": "run object set kept changing while acquiring scoped locks",
        "run": run_id,
        "exits": [f"run locate --run {run_id}", f"status --run {run_id}"],
    }, next_=f"run locate --run {run_id}")


@contextlib.contextmanager
def _run_pause_resume_lock(ctx, run_id, holder_hint):
    """run pause/resume 锁最新 cursor 指向的 run 与当前任务（不阻塞无关对象）。"""
    from . import lock

    for _attempt in range(8):
        run = load_run(ctx.root, run_id)
        task_id = ((run or {}).get("cursor") or {}).get("task_id") if isinstance(run, dict) else None
        scopes = [f"run:{run_id}"]
        if task_id:
            scopes.append(f"task:{task_id}")
        with lock.acquire(ctx.root, holder_hint=holder_hint, scopes=scopes) as handle:
            fresh = load_run(ctx.root, run_id)
            fresh_task = ((fresh or {}).get("cursor") or {}).get("task_id") if isinstance(fresh, dict) else None
            if fresh_task == task_id:
                yield handle
                return
    # cursor 连续变化：不退回项目排他，明确报忙并给重试/定位出口。
    raise DefinitionError("WF_WRITER_BUSY", {
        "reason": "run cursor changed repeatedly while acquiring pause/resume locks",
        "run": run_id,
        "exits": [f"先用 `status --run {run_id}` 定位当前游标与对象后重试",
                  "等待并发会话完成当前写入后重入同一命令"]},
        next_=f"游标连续变化导致锁未稳定：先 `status --run {run_id}` 定位当前对象后重试")


def pause(ctx, args):
    """`run pause --run <id> --reason <text>`：受控暂停（机制稿 §7.3、§1.5 的 `paused`）。

    保存**暂停原因与当前步骤**，并把当前步骤的任务一并暂停（清掉它的执行候选）——
    机制稿 §7.3 明确「实例暂停须保存当前任务的暂停或等待原因及当前步骤，
    不能只移动游标绕过任务门禁」，所以这里不动 `cursor`。

    **解除路径是 `run resume`**：它清实例 `paused`、记录谁/何时/依据，并**默认连同一并恢复**
    由本次 `run pause` 暂停的任务（R7，2026-12-12；判据是 `pause_reason.by=run.pause` 且指向本实例），
    不动游标；`--keep-task-paused` 要求保留任务暂停时才另跑 `task-resume`。异常收场走 `run terminate`。
    """
    from . import actions as actions_mod, cli, lock, session as session_mod, tasks as tasks_mod

    run_id = _run_id_or_binding(ctx, args)
    reason = args.value("--reason")
    if not run_id or not isinstance(reason, str) or not reason.strip():
        raise DefinitionError("WF_PATH_INVALID",
                              {"reason": "run pause requires --run <id> --reason <text>"})
    keep_decision = None
    decision_path = args.value("--decision")
    if decision_path:
        # 人选择"保留当前任务的 WIP"：决定必须带人来源，choice 只接受 keep
        # （2026-12-01 盲审 #3 的实例保留出口）。
        from . import cli as _cli, decisions as _decisions
        _loaded = _cli._load_decision(decision_path)
        if len(_loaded) != 1:
            raise DefinitionError("WF_USAGE_INVALID",
                                  {"reason": "run pause --decision takes exactly one decision"})
        if _decisions.canonical("stop_choice", _loaded[0].get("choice")) != "keep":
            raise DefinitionError("WF_USAGE_INVALID",
                                  {"reason": "run pause --decision only accepts choice=keep",
                                   "choice": _loaded[0].get("choice")})
        if not _decision_bound_to_run(_loaded[0], run_id):
            raise DefinitionError("WF_RECORD_INVALID", {
                "reason": "run pause decision is not bound to this run",
                "run": run_id, "subject": _loaded[0].get("subject"),
                "object_digest": _loaded[0].get("object_digest"),
                "exits": [f"在决定 subject 写明实例 id（{run_id}）或写 object_digest=run:{run_id} 后重试"]},
                next_="人签保留决定必须绑定本次实例；另签指向本实例的 keep 决定后重入")
        keep_decision = _loaded[0]
    key = ctx.key()
    with _run_pause_resume_lock(ctx, run_id, "run pause"):
        object_ref = session_mod.object_ref(key) or {}
        if (object_ref.get("kind") != "run"
                or object_ref.get("id") != run_id):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "explicit object does not match this run",
                                   "binding": object_ref})
        run = load_run(ctx.root, run_id)
        _require_current_run_schema(run, run_id)
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing",
                                                           "run": run_id})
        if run.get("terminal"):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "run already ended", "terminal": run.get("terminal")})
        if run.get("paused"):
            # 幂等之外还要**修复不变量**：实例暂停 ⇒ 当前任务也暂停。此前这里直接返回，
            # 于是"实例暂停、任务被 task-resume 解冻"的矛盾状态没人收拾（六轮审查 b-6）。
            repaired = _reassert_current_task_pause(ctx, run, reason)
            _keep_facts = {}
            if keep_decision is not None:
                task_id = (run.get("cursor") or {}).get("task_id")
                current = tasks_mod.load_task(ctx.root, task_id) if task_id else None
                if task_id and not _task_closed(current):
                    _kept_task = record_run_keep(ctx, run, task_id, keep_decision)
                    _keep_facts = {"wip": ((_kept_task or {}).get("handoff") or {}).get("wip")}
            return codes.result("WF_OK", object={"id": run_id},
                                position_=codes.position(scope="run"),
                                next_=("实例已在暂停态（幂等）；已补上当前任务的暂停"
                                       if repaired else "实例已在暂停态（幂等，不重复写入）"),
                                facts=dict({"run": run_id, "paused": True,
                                            "paused_reason": run.get("paused_reason"),
                                            "task_pause_repaired": repaired}, **_keep_facts))
        cursor = run.get("cursor") or {}
        task_id = cursor.get("task_id")
        action = actions_mod.new_action("run.pause",
                                        actions_mod.owner_ref(
                                            "session", key,
                                            {"object": {"kind": "run", "id": run_id}}),
                                        int(run.get("revision", 0)),
                                        {"run": run_id, "reason": reason,
                                         "step": cursor.get("step_id"), "task": task_id},
                                        steps=list(PAUSE_STEPS),
                                        head_before=actions_mod.head_of(ctx.root),
                                        targets=[{"kind": "run", "id": run_id},
                                                 {"kind": "step", "id": cursor.get("step_id")},
                                                 {"kind": "task", "id": task_id}])
        # 整批预检：当前任务在写实例记录之前先核（旧 schema/缺失不得留下半写状态）
        paused_task = None
        task = None
        directory = None
        if task_id:
            directory = tasks_mod.task_dir(ctx.root, task_id)
            task = tasks_mod.load_task(ctx.root, task_id) if directory else None
            if task is None:
                raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                      {"reason": "current task missing", "task": task_id})
            _require_current_task_schema(task, task_id)
        run = dict(run, action=action)
        records.write_json(run_path(ctx.root, run_id), run)
        # 当前任务一并暂停（只清执行候选，不改 phase/status、不动游标）
        _keep_facts = {}
        if task_id and task is not None and not _task_closed(task):
            if not task.get("paused"):
                task = dict(task, paused=True,
                            pause_reason={"reason": reason, "at": records.now_str(),
                                          "by": "run.pause", "run": run_id})
                tasks_mod.save_task(ctx.root, directory, task)
            if keep_decision is not None:
                _kept_task = record_run_keep(ctx, run, task_id, keep_decision)
                _keep_facts = {"wip": ((_kept_task or {}).get("handoff") or {}).get("wip")}
            paused_task = task_id
        run = dict(run, paused=True,
                   paused_reason={"reason": reason, "at": records.now_str(),
                                  "session_key": key, "step": cursor.get("step_id")},
                   action=actions_mod.complete(
                       action, summary="run.pause"))
        records.write_json(run_path(ctx.root, run_id), run)
    stale = []
    if not run.get("paused"):
        stale.append("write_run")
    if paused_task and not (tasks_mod.load_task(ctx.root, paused_task) or {}).get("paused"):
        stale.append("pause_task")
    if not stale and not run.get("paused_reason", {}).get("reason"):
        stale.append("record_reason")
    if stale:
        raise DefinitionError("WF_PERSISTENCE_FAILED",
                              {"reason": "run.pause step postcondition missing", "steps": stale},
                              next_=f"重入 `run pause --run {run_id} --reason <原因>`（幂等）")
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", step_id=cursor.get("step_id"), task_id=paused_task,
                                 action_id=run["action"]["id"],
                                 action_state=run["action"]["state"]),
        next_=(f"人确认后用 `run resume --run {run_id}` 解除实例暂停（默认一并恢复本次暂停的"
               "当前任务；加 --keep-task-paused 才只清实例、另跑 task-resume；不动游标）；"
               f"要异常收场用 `run terminate --run {run_id}`"),
        facts=dict({"run": run_id, "paused": True, "paused_reason": run["paused_reason"],
                    "paused_task": paused_task, "cursor": cursor}, **_keep_facts),
    )


RESUME_STEPS = ("clear_paused", "record_resume")


TERMINATE_DISPOSITIONS = {"放弃": "abandon", "abandon": "abandon",
                          "保留": "keep", "keep": "keep"}


FINISH_STEPS = ("check_steps", "write_normal", "persist_record")


def _shallow_boundaries(root):
    """本检出的浅历史边界提交（从 `.git/shallow` 读；不是浅克隆返回空集合）。

    浅克隆里边界提交被当成"没有父提交的根"，`git show <边界>` 会把整棵树列成新增——
    直接用它做授权范围核对就会把每一个文件都算成越权。边界本身是"父提交不在本检出"的
    事实来源，所以由这里集中读取，调用方据此把来源判定降级为"证据不足"。
    """
    import subprocess

    located = subprocess.run(["git", "rev-parse", "--git-path", "shallow"], cwd=str(root),
                             capture_output=True, text=True, check=False)
    if located.returncode != 0:
        return set()
    path = (located.stdout or "").strip()
    if not path:
        return set()
    if not os.path.isabs(path):
        path = join(str(root), path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return {line.strip() for line in handle if line.strip()}
    except OSError:
        return set()


def _commit_trailer_value(git, sha, key):
    proc = git("log", "-1", "--format=%B", sha)
    for line in (proc.stdout or "").splitlines():
        stripped = line.strip()
        if stripped.lower().startswith(key.lower() + ":"):
            return stripped.split(":", 1)[1].strip()
    return None


def _run_record_expected_digest(record):
    """实例主记录的规范内容身份（排除 closing 内的自引用摘要字段）。"""
    closing = dict(record.get("closing") or {})
    closing.pop("expected_record_digest", None)
    projected = dict(record, closing=closing)
    return "sha256:" + hashlib.sha256(records.dumps(projected).encode("utf-8")).hexdigest()


def _run_record_blob_matches(root, commit, path):
    proc = subprocess.run(["git", "cat-file", "blob", f"{commit}:{path}"],
                          cwd=str(root), capture_output=True, check=False)
    raw = proc.stdout if proc.returncode == 0 else None
    if raw is None:
        return False
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False
    if not isinstance(parsed, dict):
        return False
    if raw != records.dumps(parsed).encode("utf-8"):
        return False
    stored = (parsed.get("closing") or {}).get("expected_record_digest")
    return isinstance(stored, str) and stored == _run_record_expected_digest(parsed)


def _record_scope_evidence(ctx, run, run_id, git):
    """结案提交来源的**分级证据**（唯一判据）：`verified` / `violation` / `insufficient`。

    结案提交由机制生成，内容必须落在 `closing.commit_grants`（人授权的路径）与
    `closing.record_group`（首次结案固定下来的组）之内。正常情况下提交前/提交后两道核对
    已经保证这一点；但当**分支策略拒绝回退**时（只允许快进的 reference-transaction
    hook），不合规的提交只能留在历史里（不做隐式改写）。

    不再持久化 `commit_failure`；只按当前历史证据分级（**不把"不能证明"折成"已证明越权"**）。
    当前记录在 `closing.commit_parent` 固定原结案提交的父提交：只有父提交与记录一致时，
    才把该提交的额外/改写路径判为 `violation`；父提交不一致（历史整合）仍为 `insufficient`：

    - `verified`：找到带匹配 `wf-close-token` 的原始结案候选提交，父提交可达，且该提交
      改动全部落在授权集合内；
    - `insufficient`：原始结案提交不在本检出（浅历史边界、squash/merge/rebase 历史整合）、
      没有父提交，或当前证据无法区分"原始结案提交越权"与"合法历史整合引入后续业务改动"
      （新格式提交不再改写用户 committer 身份，单靠消息 token + 父提交无法证明来源）。
      此时**当前内容完整性**仍可核（记录组身份与 HEAD 一致），但**提交来源**不可证明：
      不得宣称存在越权提交，也不得据此修改已完成记录。

    原始结案提交识别：读取侧按 `closing.commit_parent` + run 记录路径 + 提交内
    `action.state=done` 定位直接子提交；提交消息 trailer `wf-close-token` 只作辅助线索，
    不再作为唯一身份。结案提交另带 `wf-run-record: <mode:blob>` 记录提交前 run 主记录的
    完整内容身份，提交树里的 run JSON 与该身份不符即判 `changed`（不依赖 close_token 是否
    还在 JSON/消息里）；缺失时回退规范 JSON + `closing.expected_record_digest` 核对。
    新提交保留用户正常的作者/提交者身份。合法 squash/autosquash 由父提交不一致或同 token
    仍在其它 ref 的证据判 `insufficient`，不能误判成越权。无令牌时若 run 主记录内容与预期
    身份不符仍判 `changed`/violation；主记录匹配而仅有额外路径或纯历史来源时判 `insufficient`。

    缺少授权和清单时即使可读，也无法核实原始提交来源。
    提交路径一律**禁用重命名检测**：`show --name-only` 会把同 blob 的删除+新增折叠成
    `R100`，只列目标路径，越权删除会因此看不见。
    """
    closing = run.get("closing") or {}
    allowed = {str(item) for item in (closing.get("record_group") or []) if item}
    allowed |= {str(item) for item in (closing.get("commit_grants") or []) if item}
    _definition = run.get("definition") or {}
    if _definition.get("snapshot_path"):
        allowed.add(str(_definition["snapshot_path"]))
    _source_rel = definition_source_rel(ctx, run)
    if _source_rel:
        allowed.add(_source_rel)
    for _result in (run.get("step_results") or {}).values():
        if not isinstance(_result, dict):
            continue
        for _output in _result.get("outputs") or []:
            if isinstance(_output, dict) and _output.get("kind") == "step_artifact" and _output.get("path"):
                allowed.add(str(_output["path"]))
    record_rel = f"{RUNS_REL}/{run_id}.json"
    if (not isinstance(closing.get("record_group"), list)
            or not isinstance(closing.get("commit_grants"), list)):
        return {"state": "insufficient", "reason": "closing commit scope is not recorded",
                "record": record_rel}
    if not allowed:
        return {"state": "insufficient", "reason": "closing commit scope is not recorded"}
    token = str(closing.get("close_token") or "").strip()
    # 按记录里固定的原结案父提交 + 记录路径定位直接子提交：不依赖提交消息 trailer
    # 或标题（commit-msg 删除令牌/加前缀不改变记录文件内容里的 close_token 与身份）。
    expected_parent = closing.get("commit_parent")
    if not expected_parent:
        return {"state": "insufficient", "reason": "closing commit parent anchor missing",
                "record": record_rel}
    listed = git("rev-list", "--full-history", "HEAD", "--", record_rel)
    if listed.returncode != 0:
        return {"state": "insufficient", "reason": "git history is unavailable",
                "record": record_rel}
    boundaries = _shallow_boundaries(ctx.root)
    candidate = None
    for sha in (listed.stdout or "").split():
        if not sha or sha in boundaries:
            continue
        parent_line = (git("rev-list", "--parents", "-n", "1", sha).stdout or "").split()
        if len(parent_line) < 2 or parent_line[1] != expected_parent:
            continue
        blob = git("show", f"{sha}:{record_rel}")
        if blob.returncode != 0:
            continue
        try:
            committed = json.loads(blob.stdout)
        except ValueError:
            continue
        if not (isinstance(committed, dict)
                and (committed.get("action") or {}).get("state") == "done"):
            continue
        candidate = sha
        break
    if candidate is None:
        return {"state": "insufficient",
                "reason": "the closing commit with its recorded parent is not in this checkout (history was squashed, rewritten or shallow)",
                "record": record_rel}
    parents = git("rev-list", "--parents", "-n", "1", candidate).stdout.split()[1:]
    if not parents:
        return {"state": "insufficient", "commit": candidate, "record": record_rel,
                "reason": ("the commit that first records the closing is a shallow-history "
                           "boundary: its parent is not in this checkout"
                           if candidate in boundaries or
                           git("rev-parse", "--is-shallow-repository").stdout.strip() == "true"
                           else "the commit that first records the closing has no parent "
                                "in this checkout")}
    if candidate in boundaries:
        return {"state": "insufficient", "commit": candidate, "record": record_rel,
                "reason": "the closing commit is a shallow-history boundary: its parent "
                          "is not in this checkout"}
    shown = git("show", "--no-renames", "--name-only", "-z", "--format=", candidate)
    paths = [item for item in (shown.stdout or "").split("\0") if item.strip()]
    extra = sorted(path for path in paths if path not in allowed)
    # 记录组已登记的内容身份：提交树里的 blob/字节摘要必须仍是那一份（changed）。
    def _raw_git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(ctx.root), capture_output=True, check=False)

    changed = []
    from . import paths as paths_mod
    from . import tasks as tasks_mod
    # 内容身份只对**本次固定记录组**的成员核：`allowed` 里的其它授权路径（如异常终止时
    # 不随组提交的用户定义源）树里可以仍是旧版本，不能把"没被这次提交碰过"的路径判成改写。
    identities = _recorded_content_identities(
        ctx, run, run_id, sorted(set(str(item) for item in
                                     (closing.get("record_group") or []) if item)))
    for relative, identity in identities.items():
        recorded_blob = identity.get("blob")
        recorded_digest = identity.get("digest")
        if recorded_blob:
            listed = git("ls-tree", candidate, "--", paths_mod.git_literal(relative))
            actual = None
            line = (listed.stdout or "").strip().splitlines()[0] if (listed.stdout or "").strip() else ""
            parts = line.split()
            if len(parts) >= 3:
                actual = f"{parts[0]}:{parts[2]}"
            if actual != recorded_blob:
                changed.append(relative)
        elif recorded_digest:
            blob = _raw_git("show", f"{candidate}:{relative}")
            if blob.returncode == 0:
                actual = "sha256:" + records.sha256_hex(blob.stdout)
                if actual != recorded_digest:
                    changed.append(relative)
    for item in (closing.get("objects") or []):
        if not isinstance(item, dict):
            continue
        relative = item.get("record")
        digest = item.get("record_digest")
        if not isinstance(relative, str) or not relative or not isinstance(digest, str):
            continue
        blob = _raw_git("show", f"{candidate}:{relative}")
        if blob.returncode == 0:
            actual = "sha256:" + records.sha256_hex(blob.stdout)
            if actual != digest:
                changed.append(relative)
    expected_run_blob = _commit_trailer_value(git, candidate, "wf-run-record")
    if expected_run_blob:
        entry = tasks_mod._tree_entries(str(ctx.root), candidate).get(record_rel)
        actual_run_blob = f"{entry[0]}:{entry[1]}" if entry else None
        if actual_run_blob != expected_run_blob:
            changed.append(record_rel)
    elif not _run_record_blob_matches(str(ctx.root), candidate, record_rel):
        changed.append(record_rel)
    changed = sorted(set(changed))
    if not token and not changed:
        # 无令牌且主记录内容本身未偏离预期：只有额外路径时无法证明它们属于原始结案
        # （历史/整合或旧记录），按来源证据不足处理；主记录内容偏离（changed）时仍判违规。
        return {"state": "insufficient",
                "reason": "record has no closing provenance marker",
                "record": record_rel}
    if not extra and not changed:
        return {"state": "verified", "commit": candidate, "record": record_rel}
    if expected_parent and parents and parents[0] == expected_parent:
        # 人已通过后续提交把越权/改写内容恢复到原授权/父状态：视为已恢复，允许续做收口，
        # 续做产生的新记录提交会更新 `closing.commit_parent` 锚点，不被后续独立修改翻旧账。
        head_sha = (git("rev-parse", "--verify", "HEAD^{commit}").stdout or "").strip()
        head_tree = tasks_mod._tree_entries(str(ctx.root), head_sha) if head_sha else {}
        parent_tree = tasks_mod._tree_entries(str(ctx.root), expected_parent)
        pending_extra = []
        for path in extra:
            h = head_tree.get(path)
            b = parent_tree.get(path)
            if ((f"{h[0]}:{h[1]}" if h else None) != (f"{b[0]}:{b[1]}" if b else None)):
                pending_extra.append(path)
        pending_changed = []
        for path in changed:
            if path == record_rel:
                if expected_run_blob:
                    entry = head_tree.get(path)
                    actual = f"{entry[0]}:{entry[1]}" if entry else None
                    if actual != expected_run_blob:
                        pending_changed.append(path)
                elif not _run_record_blob_matches(str(ctx.root), head_sha, path):
                    pending_changed.append(path)
                continue
            ident = identities.get(path) or {}
            want = ident.get("blob") or None
            if want is not None:
                entry = head_tree.get(path)
                actual = f"{entry[0]}:{entry[1]}" if entry else None
                if actual != want:
                    pending_changed.append(path)
            elif ident.get("digest"):
                blob = _raw_git("show", f"{head_sha}:{path}")
                actual_digest = ("sha256:" + records.sha256_hex(blob.stdout)
                                 if blob.returncode == 0 else None)
                if actual_digest != ident.get("digest"):
                    pending_changed.append(path)
            else:
                pending_changed.append(path)
        extra, changed = pending_extra, pending_changed
        if not extra and not changed:
            return {"state": "restored", "commit": candidate, "record": record_rel}
        # 同一 close_token 还出现在其它 ref/ORIG_HEAD 的提交里：说明原历史仍在而本提交是
        # 分支替换/重写（squash/rebase），不能把其它历史里的路径算成原始结案越权。
        _others = set()
        if token:
            for _ref_args in (["--all"], ["ORIG_HEAD"]):
                _listed_other = git("log", *_ref_args, "--format=%H",
                                    f"--grep={token}", "--fixed-strings")
                for _sha in (_listed_other.stdout or "").split():
                    if _sha and _sha != candidate:
                        _others.add(_sha)
        if _others:
            return {"state": "insufficient", "commit": candidate, "record": record_rel,
                    "extra": extra, "changed": changed,
                    "reason": "close token also appears on another ref/history; candidate is rewritten/integrated history"}
        return {"state": "violation", "commit": candidate, "record": record_rel,
                "changed": changed, "extra": extra,
                "authorized": sorted(allowed),
                "reason": ("commit content does not match the precheck content"
                           if changed else
                           "commit contains paths outside the authorized set")}
    # Git 历史整合可能保留消息令牌，并混入后续业务改动；没有记录的原提交父提交时不能证明来源。
    result = {"state": "insufficient", "commit": candidate, "record": record_rel,
              "extra": extra, "changed": changed,
              "reason": ("extra paths cannot be attributed to the original closing commit: "
                         "message token is preserved by history integration (squash/"
                         "autosquash) and the original commit identity cannot be proven")}
    return result


def _missing_final_record_group(run):
    """当前结案可在 persist_pending 时尚未固定组，写 done 前必须已固定。"""
    group = (run.get("closing") or {}).get("record_group")
    return (bool(run.get("terminal"))
            and (run.get("action") or {}).get("state") == "done"
            and not (isinstance(group, list) and group
                     and all(isinstance(item, str) and item for item in group)))


def _run_record_pending(ctx, run, run_id):
    """实例**自身记录组**是否还没闭合（唯一判据）：返回 `(pending, reason)`。

    三种状态都算未闭合：动作停在 persist_pending/prepared/applying、实例记录不在 HEAD
    （或不是 done）、引用的定义快照不在同一提交里。判据只看事实，不看上一次入口的回显
    （八轮审查 b-3）。

    固定组的必需成员须已入库且在当前检出没有未提交变化；逐项历史身份由 inspect 核对。
    原始写入和提交失败重试仍由提交器复核本次内容。
    """
    import subprocess

    def _git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(ctx.root), capture_output=True, text=True, check=False)

    action_state = (run.get("action") or {}).get("state")
    if action_state in ("persist_pending", "prepared", "applying"):
        return True, f"action.state={action_state}"
    # 结案提交已落地但真实索引同步待办还没收口（含该提交的真实 post-commit 尚未执行）：
    # 用户自行把索引暂存成与 HEAD 一致也不等于收口——重入必须走原续做路径修索引、
    # 补跑/交代该 hook，不能由 `terminal_complete_result` 直接报完成把待办绕过去。
    from . import tasks as tasks_mod

    if tasks_mod.index_sync_pending_for(ctx.root, run_id):
        return True, "closing record index sync is pending"
    if _missing_final_record_group(run):
        return True, protocol_mod.MISSING_FINAL_RUN_GROUP
    record_rel = f"{RUNS_REL}/{run_id}.json"
    committed = subprocess.run(["git", "show", f"HEAD:{record_rel}"], cwd=str(ctx.root),
                               capture_output=True, text=True, check=False)
    if committed.returncode != 0:
        return True, "run record is not committed"
    try:
        from_git = json.loads(committed.stdout)
    except ValueError:
        return True, "committed run record is unreadable"
    if (from_git.get("action") or {}).get("state") != "done":
        return True, "committed run record is not closed"
    # 工作树里的实例记录与 HEAD 不同 = 记录组还没提交（可能是结案改写、也可能是接管）。
    # 只看 HEAD 里"有一条 done"会把两份不同的结案事实混在一起：HEAD 可能是上一次的
    # normal/done（0.0.79 的），工作树却是待提交的 abnormal 接管记录（复核缺陷 6）。
    from . import paths as paths_mod

    dirty = _git("status", "--porcelain", "--",
                 paths_mod.git_literal(record_rel)).stdout.strip()
    if dirty:
        return True, "run record has uncommitted changes"
    snapshot_rel = ((run.get("definition") or {}).get("snapshot_path"))
    if snapshot_rel and subprocess.run(["git", "cat-file", "-e", f"HEAD:{snapshot_rel}"],
                                       cwd=str(ctx.root), capture_output=True, text=True,
                                       check=False).returncode != 0:
        # 与实例记录同一提交核对：暂存区有、HEAD 里没有不算持久化（2026-12-01 复核 16）。
        return True, "definition snapshot is not committed"
    # 日常结案只核本检出中的持久化事实。逐项历史身份可到 inspect 复核。
    members = _closing_record_members(ctx, run, run_id)
    for relative in members:
        if _git("cat-file", "-e", f"HEAD:{relative}").returncode:
            return True, f"record group member is not committed: {relative}"
        if _git("status", "--porcelain", "--", paths_mod.git_literal(relative)).stdout.strip():
            return True, f"record group member has uncommitted changes: {relative}"
    return False, None


def _closing_record_members(ctx, run, run_id):
    """核对固定的必需成员；可另行修订的用户定义源不进入结案后判定。"""
    closing = run.get("closing") or {}
    recorded = closing.get("record_group") or []
    if not isinstance(recorded, list):
        return []
    if closing.get("mode") == "abnormal":
        snapshot = (run.get("definition") or {}).get("snapshot_path")
        return [snapshot] if snapshot and snapshot in recorded else []
    excluded = {f"{RUNS_REL}/{run_id}.json", definition_source_rel(ctx, run)}
    return sorted({item for item in recorded
                   if isinstance(item, str) and item and item not in excluded})


def inspect_closing(ctx, run, run_id):
    """只读核对结案组的历史内容和提交来源，用于跨检出诊断。"""
    from . import paths as paths_mod

    def git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(ctx.root), capture_output=True, text=True, check=False)

    members = _closing_record_members(ctx, run, run_id)
    identities = _recorded_content_identities(ctx, run, run_id, members)
    problems = []
    for path in members:
        identity = identities.get(path)
        if not identity or not _content_in_head(ctx, path, identity, git, paths_mod.git_literal):
            problems.append(path)
    if _missing_final_record_group(run):
        problems.append(f"{RUNS_REL}/{run_id}.json")
    return {"record_content_mismatches": problems,
            "record_scope_evidence": _record_scope_evidence(ctx, run, run_id, git)}


def _missing_record_group(root, required, paths):
    """记录组里"存在但未被本次提交覆盖"或"已经不在磁盘"的路径（唯一判据）。

    `required` 是首次结束时固定的记录组（记录 + 定义快照 + 实例产物）；准备记录不在此列。
    """
    missing = []
    for relative in required or []:
        if not os.path.exists(join(str(root), relative)):
            missing.append(relative)
        elif relative not in paths:
            missing.append(relative)
    return missing


def _artifact_digest_changes(root, run):
    """`step_results` 记录的实例产物与**当前内容身份**不一致的条目。

    收尾提交只认 Check/推进时核过的那份内容；persist_pending 续做也不能把中途替换的版本
    提交进正常终态（r3 后续审查 b.3）。

    内容身份按**仓库形态**比较（`step_artifact` 必须记录 `git_blob` 并比 `mode:blob`；
    缺 `git_blob` 的记录按不完整处理，不按 `digest` 回退）：
    `.gitattributes`/`core.autocrlf` 的换行转换会让工作树字节与 blob 天然不同，
    逐字节比较会把"同一份内容的不同检出"报成变化（复核缺陷 2）。
    """
    changes = []
    for step_id, result in (run.get("step_results") or {}).items():
        if not isinstance(result, dict):
            continue
        for item in result.get("outputs") or []:
            if not isinstance(item, dict) or item.get("kind") != "step_artifact":
                continue
            expected = item.get("digest")
            recorded_blob = item.get("git_blob")
            path = item.get("path")
            if not path or not (expected or recorded_blob):
                continue
            if recorded_blob:
                current_id = _worktree_content_id(root, path)
                if current_id == recorded_blob:
                    continue
                changes.append({"step": step_id, "output": item.get("id"), "path": path,
                                "recorded_blob": recorded_blob, "current_id": current_id})
                continue
            changes.append({"step": step_id, "output": item.get("id"), "path": path,
                            "recorded_digest": expected,
                            "reason": "step_artifact record is missing git_blob"})
    return changes


def _run_artifact_files(root, run_id, doc, instance_inputs):
    """实例**声明过的**步骤产物中已落盘的那些（仓库相对路径，排序稳定）。

    只收定义声明的 `step_artifact` 落点，不递归收整棵产物目录：AI/工具额外写进去的
    调试文件、临时文件不应随记录组一起被提交（r3 后续审查 b.4）。
    """
    found = []
    for step_id in sorted({str(item.get("id")) for item in (doc or {}).get("steps") or []
                           if isinstance(item, dict) and item.get("id")}):
        outputs = _step_outputs(doc, step_id, instance_inputs, root=root, run_id=run_id)
        for item in outputs:
            if (item.get("kind") == "step_artifact" and item.get("resolved")
                    and item.get("path")
                    and os.path.isfile(join(str(root), item["path"]))):
                found.append(item["path"])
    return sorted(set(found))


def definition_source_rel(ctx, run):
    """用户定义源的项目相对路径（唯一实现）。

    `run.definition` 登记的是 `workflow_id`（不是 `id`）——0.0.78 复现的 H05：记录组
    构造读 `definition.id`，于是永远拼出 `<run_id>.md`，定义源因此永远进不了记录组。
    定义源是 Git 跟踪的用户数据（设计稿 §5.7），实例收尾的记录组必须覆盖它。
    """
    definition = run.get("definition") or {}
    workflow_id = definition.get("workflow_id")
    if not isinstance(workflow_id, str) or not workflow_id:
        return None
    return f"{USER_WORKFLOWS_REL}/{workflow_id}.md"


def _definition_source_drift(ctx, run, relative):
    """定义源当前内容是否仍等于本实例**固定的**快照摘要（唯一判据，与检出无关）。

    实例创建后用户可能继续编辑定义源：那只改变"下一次选择"（机制稿 §7.4），不属于本实例
    的记录组。这种内容不静默提交，只作为事实报告（`definition_source_drifted`）。

    **比较的是仓库形态**（见 `_content_matches_record`），不是工作树原始字节：创建时
    `_definition_text` 以文本模式读定义源（换行归一到 LF），快照摘要因此是**规范化后**的
    摘要。若用原始字节比较，`text eol=crlf`/`core.autocrlf` 下同一份内容会被判成漂移，
    定义源被排除出记录组，结案后别的检出也就拿不到这份定义（复核缺陷 7）。
    """
    absolute = join(str(ctx.root), relative)
    if not relative or not os.path.isfile(absolute):
        return None
    expected = (run.get("definition") or {}).get("digest")
    if not expected:
        return "definition digest missing"
    if _content_matches_record(ctx.root, relative, expected):
        return None
    current = "sha256:" + records.sha256_hex(open(absolute, "rb").read())
    return f"definition source changed since creation ({current})"


def record_group(ctx, run, run_id, op="finish"):
    """实例收尾的**业务记录组**（唯一实现）：草稿、首次提交、重入与完成核对共用。

    组成 = 实例记录 + 定义快照 + 已落盘的实例声明产物 + 用户定义源（仅正常结束，
    **且仅当它的当前字节仍是本实例固定的那一版**）。首次结束把当时的组固定进
    `closing.record_group`，之后的草稿/提交/重入/完成核对都按**同一份**组走。

    首次固定之后用户又改了定义源：那是"下一次选择"的用户内容，不属于本实例。
    它从**有效组**里排除（`dropped`），旧授权因此不会扩大覆盖后续内容；用户恢复原字节
    后它重新成为有效组成员（0.0.79 会拿旧授权提交新字节——复现的 J01）。

    返回 `{required, wanted, completeness, artifacts, source, source_drifted,
    dropped, recorded}`：
    - `required`/`wanted`：本次要提交与核对授权的组（只有被授权覆盖的路径才真正提交）；
    - `completeness`：**写 done 之前**必须可闭合的子集。正常结束要求整个组（产物缺失
      会让重新检出丢字节）；异常终止只要求记录 + 定义快照——终止是把现场留下，不声称
      完整，实例产物按授权随组提交但不阻断终止；
    - 首次结束时 required 与 wanted 相同；重入时都取已固定的组。
    """
    definition = run.get("definition")
    if (not isinstance(definition, dict)
            or not isinstance(definition.get("workflow_id"), str)
            or not definition.get("workflow_id").strip()):
        raise DefinitionError("WF_RECORD_INVALID", {
            "reason": "run definition identity (definition.workflow_id) is missing or invalid",
            "run": run_id,
            "exits": ["当前 schema 实例记录必须带定义身份；缺字段按记录不完整处理",
                      "不要按 run.workflow_id 回退或省略定义源"]})
    record_rel = f"{RUNS_REL}/{run_id}.json"
    snapshot_rel = (run.get("definition") or {}).get("snapshot_path")
    snapshot_error = None
    try:
        doc, _bytes = fixed_snapshot(ctx, run)
    except DefinitionError as exc:
        # 快照读不出/摘要不符：**不能**当成"没有声明产物"就静默缩小记录组。这里保留错误
        # 事实（`snapshot_error`），组里少了哪些产物由调用方按完整性子集挡住（原则 F）。
        doc = {}
        snapshot_error = {"code": getattr(exc, "code", None), "facts": getattr(exc, "facts", None)}
    artifacts = _run_artifact_files(ctx.root, run_id, doc, run.get("inputs") or {})
    source_rel = definition_source_rel(ctx, run)
    source_present = bool(source_rel) and os.path.isfile(join(ctx.root, source_rel))
    drift = _definition_source_drift(ctx, run, source_rel) if source_present else None
    base = [item for item in (record_rel, snapshot_rel) if item] + artifacts
    # 定义源只在**正常结束**的记录组里：异常终止是把现场留下、不声称完整（设计稿 §5.9），
    # 用户的定义源由人按普通 Git 处置（或随下一次正常结束入库）。
    include_source = bool(op == "finish" and source_present and not drift)
    recorded = [str(item) for item in
                ((run.get("closing") or {}).get("record_group") or []) if item]
    dropped = []
    if recorded and source_rel and drift and source_rel in recorded:
        dropped.append({"path": source_rel,
                        "reason": "definition source changed after the record group was fixed",
                        "drift": drift})
        recorded = [item for item in recorded if item != source_rel]
    elif recorded and source_rel and not source_present and source_rel in recorded:
        # 定义源在固定之后被删除/改名（退役）：它不是完成判据的一部分（§18），也不能留在
        # **本次提交**的必需集合里——否则恢复必需产物时会被要求补回已退役的定义源，而草稿
        # 只列磁盘上存在的路径，授权范围与实际阻断条件因此不一致（2026-12-15 复核缺陷 9）。
        dropped.append({"path": source_rel,
                        "reason": "definition source is no longer present (retired)",
                        "drift": None})
        recorded = [item for item in recorded if item != source_rel]
    fresh = base + ([source_rel] if include_source else [])
    required = recorded if recorded else fresh
    completeness = (required if op == "finish"
                    else [item for item in required if item in (record_rel, snapshot_rel)])
    return {"required": sorted(set(required)), "wanted": sorted(set(required)),
            "completeness": sorted(set(completeness)),
            "artifacts": artifacts,
            "source": ({"path": source_rel, "drift": drift,
                        "included": include_source,
                        "excluded": bool(dropped)} if source_present else None),
            "source_drifted": drift,
            "dropped": dropped,
            "snapshot_error": snapshot_error,
            "recorded": bool(recorded), "record": record_rel,
            "snapshot": snapshot_rel}


def _persist_run_records(ctx, run, run_id, decisions, op):
    """固定提交步骤的写盘段（唯一实现）：**先把"完成态"写盘，再提交，然后从 Git 读回核对**。

    记录组只有**一份**定义（`record_group`）：草稿、首次提交、重入与完成核对都读它。
    提交清单只含**该授权覆盖且确实有差异**的路径：已在 HEAD 满足的路径既不暂存也不提交，
    用户对它们的索引原样保留（0.0.79 复现的 J02）。

    **先核完整、再写 done**：记录组里有缺件或未授权的路径时直接返回 `persisted=false`，
    不提交半份记录组（0.0.79 会先把 `action.state=done` 写进 HEAD，再报 persisted=false，
    干净克隆里因此既不可发现又不可信——复现的 J07）。缺件（`missing_files`）与缺授权
    （`uncovered`）分开报告。

    **授权随结案入库**：首次结案把本次提交授权写进 `closing.commit_grants`（在提交之前），
    提交失败后的重入是原授权的固定步骤，不需要人再交一次决定文件（0.0.79 后补授权在第二次
    失败时丢失——复现的 J05）。保留的授权是**路径级**的：内容在失败之后发生变化时，
    漂移的用户定义源从有效记录组里排除（`record_group` 的 `dropped`），不会被旧授权提交。
    """
    from . import actions as actions_mod, paths as paths_mod, tasks as tasks_mod

    record_rel = f"{RUNS_REL}/{run_id}.json"
    snapshot_rel = ((run.get("definition") or {}).get("snapshot_path"))
    new_grants = _grant_subjects(decisions)
    recorded_grants = [str(item) for item in
                       ((run.get("closing") or {}).get("commit_grants") or []) if item]
    # 记录组确定后按**作用域**收窄（见下）：子任务的业务文件授权不属于父记录组。
    grants = []

    def _covered(relative):
        """该路径是否被**某条授权**覆盖（逐路径核，不因为记录在清单里就顺带提交）。"""
        # 2026-12-21 产品裁决：逐次提交授权已退役；没有独立 commit 条目时，
        # 结案/终止决定本身授权其固定记录组（内容身份仍逐路径核对）。
        # 有过显式条目时按条目覆盖范围核（即使过滤后为空也不放宽）。
        if not restricted:
            return True
        return any(path == relative or paths_mod.match_path(path, relative)
                   for path in grants)

    def _git(*args):
        import subprocess

        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(ctx.root), capture_output=True, text=True,
                              check=False)

    # 上次结案提交已落地但真实索引同步失败时，先把框架自己的记录路径同步回 HEAD，
    # 再做索引冲突预检；否则 `index_conflicts` 会把框架待办误判成用户独立暂存。
    _repair = tasks_mod.repair_pending_index_sync(ctx.root, task=run_id)
    _repair_hooks = [item for item in (_repair.get("post_commit_hooks") or [])
                     if isinstance(item, dict)]
    if _repair.get("error"):
        _actual_head = _git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip() or None
        _failure = {"reason": "commit succeeded but the real index could not be synchronized",
                    "index_error": _repair.get("error"),
                    "index_sync_pending": True,
                    "paths": _repair.get("paths") or []}
        return {"persisted": False, "commit": None, "record": record_rel,
                "records": [], "committed": [], "uncovered": [], "missing_files": [],
                "missing_records": [], "content_problems": [], "index_conflicts": [],
                "post_commit_hooks": _repair_hooks,
                "error": f"TaskError: WF_PERSISTENCE_FAILED: {_failure['reason']}",
                "commit_failure": _failure,
                "commit_failures": [dict(_failure, stage="closing_record", operation=op)],
                "head": _actual_head,
                "index_state": tasks_mod._index_state(ctx.root, _git)}

    _existing_evidence = _record_scope_evidence(ctx, run, run_id, _git)
    if _existing_evidence.get("state") == "violation":
        _allowed = sorted(set((run.get("closing") or {}).get("record_group") or [])
                          | set((run.get("closing") or {}).get("commit_grants") or []))
        return {"persisted": False, "commit": None, "record": record_rel,
                "records": list((run.get("closing") or {}).get("record_group") or []),
                "committed": [], "uncovered": [], "missing_files": [],
                "missing_records": _allowed,
                "reason": "unresolved commit content/scope violation",
                "record_scope_evidence": _existing_evidence,
                "commit_failure": dict(_existing_evidence, violation=True,
                                       head_moved=True, rolled_back=False,
                                       changed=list(_existing_evidence.get("changed") or []),
                                       extra=list(_existing_evidence.get("extra") or [])),
                "commit_failures": [dict(_existing_evidence, violation=True)],
                "head": _git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip() or None,
                "index_state": {}}

    # 记录组只有**一份**定义（`record_group`）：组里含用户定义源——但只有当前字节仍是
    # 本实例固定快照的那一版时才纳入；首次固定之后才发生的独立修改从有效组里排除。
    group = record_group(ctx, run, run_id, op)
    artifacts = group["artifacts"]
    wanted = group["wanted"]
    completeness = group["completeness"]
    # 授权只在其**作用域**内成立：不属于本实例记录组的路径授权（例如子任务的业务文件
    # 提交条目）既不覆盖记录组、也不让记录组被"逐路径核对"挡住；父通道未给记录组授权时，
    # 结案决定本身授权其固定记录组（2026-12-21 产品裁决，内容身份仍逐路径核对）。
    record_group_paths = set(wanted) | set(completeness)
    # 显式范围限制一旦给出就持续生效：即使被授权的路径后来退出记录组（定义源漂移/退役），
    # 也不能把过滤后的空集合解释成"没有限制"——那会把其余未授权路径一起提交
    # （2026-12-22 复核：只授权定义源、源漂移后重试，曾把未授权记录组全部入库）。
    explicit_grants = sorted(set(recorded_grants) | set(new_grants))
    restricted = bool(explicit_grants)
    grants = sorted({
        grant for grant in explicit_grants
        if any(grant == path or paths_mod.match_path(grant, path)
               for path in record_group_paths)
    })
    missing_files = [item for item in wanted
                     if not os.path.exists(join(ctx.root, item))]
    # 内容身份（原则 C）：记录组里每一项都必须仍是**记录下来的那份内容**。这一步先于
    # 任何 Git 副作用——0.0.80 把产物/快照的摘要核对放在写 done 与提交之后，于是
    # "已经声明完成的半份记录组"进了 HEAD，干净克隆再把它当成完成（K01/K02）。
    identities = _recorded_content_identities(ctx, run, run_id, wanted)
    content_problems = _content_identity_problems(ctx, run, run_id, wanted, _git)
    failed_content = {item["path"] for item in content_problems}
    # 只有**完整性子集**里的内容问题才阻断写 done：异常终止不声称实例产物完整，
    # 可选产物变化只作事实（不因此拒绝终止的记录组，与 `missing_completeness` 同口径）。
    content_blocking = [item for item in content_problems
                        if item["path"] in completeness]
    # 实例记录本身由本模块生成：它的**最终字节在写 done 之后才确定**，所以不能在这之前
    # 判"已在 HEAD 满足"——接管/结案改写会让 HEAD 与工作树不同，而此前的判定会把它当作
    # 已满足而跳过提交，提交后核对又发现它没进 HEAD（复核缺陷 2 的接管死出口）。
    # 真正的幂等由 `_commit_paths` 自己按**提交时刻**的 HEAD 与工作树比较（同字节则不提交）。
    satisfied = [item for item in wanted
                 if item != record_rel
                 and item not in missing_files and item not in failed_content
                 and _content_in_head(ctx, item, identities.get(item),
                                      _git, paths_mod.git_literal)]
    uncovered = [item for item in completeness
                 if item not in satisfied and item not in missing_files
                 and item not in failed_content and not _covered(item)]
    # 只有**完整性子集**里的缺件才阻断写 done：异常终止不声称实例产物完整，
    # 可选产物缺失只作事实（不因此拒绝终止的记录组）。
    missing_completeness = [item for item in missing_files if item in completeness]
    artifact_changes = _artifact_digest_changes(ctx.root, run) if op == "finish" else []
    changed_paths = {item["path"] for item in artifact_changes}
    # 本次真正要提交的路径（纯计算，不动 Git）：缺件/内容不符/已满足/未授权/变更产物都不在内。
    to_commit = [item for item in wanted
                 if item not in missing_files and item not in satisfied
                 and item not in failed_content and item not in changed_paths
                 and _covered(item) and os.path.exists(join(ctx.root, item))]
    # 原则 D：这些路径的索引里可能有用户独立暂存的内容。`git add` 会把它换成工作树内容，
    # 所以先按操作前的 HEAD/Index/工作树三份身份核对；冲突时不动索引，也不提交。
    conflicts = tasks_mod.index_conflicts(ctx.root, to_commit, _git, paths_mod.git_literal)
    index_blocking = [item for item in conflicts if item["path"] in completeness]
    index_other = [item for item in conflicts if item not in index_blocking]
    conflicted_paths = {entry["path"] for entry in conflicts}
    to_commit = [item for item in to_commit if item not in conflicted_paths]
    blocking = sorted(set(missing_completeness) | set(uncovered)
                      | {item["path"] for item in content_blocking}
                      | {item["path"] for item in index_blocking})
    result = {"persisted": False, "commit": None, "record": record_rel,
              "records": wanted, "committed": [], "uncovered": uncovered,
              "missing_files": missing_files, "satisfied_in_head": satisfied,
              "artifact_changes": [], "definition_source": group.get("source"),
              "definition_source_drifted": group.get("source_drifted"),
              "content_problems": content_problems,
              "index_conflicts": list(index_blocking) + list(index_other),
              "post_commit_hooks": _repair_hooks,
              "snapshot_error": group.get("snapshot_error"),
              "dropped": group.get("dropped") or []}
    # 首次结案就把记录组固定下来，并把本次授权写进 `closing.commit_grants`——
    # 两者都在**提交之前**落盘：提交失败后的重入是原授权的固定步骤（H04/J05）。
    closing = dict(run.get("closing") or {})
    changed = False
    if not closing.get("close_token") and to_commit:
        # 结案提交的唯一来源标记：读取侧只在提交 trailer 里看到这枚令牌时才把该提交
        # 认作原始结案提交。合法 squash 会生成新的提交（不复制这枚 trailer），因此不会
        # 被按"直接子提交改了授权外路径"误判。
        closing["close_token"] = "wfclose-" + uuid.uuid4().hex
        changed = True
    if not group["recorded"]:
        closing["record_group"] = sorted(set(completeness))
        changed = True
    if new_grants:
        # 存**用户给出的原始范围**（未按当前记录组过滤）：续做重试时仍能知道存在显式限制。
        closing["commit_grants"] = explicit_grants
        changed = True
    if changed:
        run = dict(run, closing=closing)
        records.write_json(run_path(ctx.root, run_id), run)
    if blocking:
        # 接管路径磁盘动作可能已是 done：缺件/内容不符/未授权同样不能留假完成态。
        if (run.get("action") or {}).get("state") == "done":
            blocked_run = dict(run, action=dict(run.get("action") or {},
                                                state="persist_pending",
                                                next_step="persist_record"))
            records.write_json(run_path(ctx.root, run_id), blocked_run)
        result["reason"] = ("record group is not complete: missing files, content that no "
                            "longer matches its recorded identity, paths outside the commit "
                            "authorization, or index content the commit must not overwrite")
        # `missing_records` 是"记录组里尚未闭合的路径"（缺件/内容不符/未授权/索引冲突都算）：
        # 调用方与历史用例按它判断"写 done 之前就被挡住"。
        result["missing_records"] = sorted(set(missing_completeness) | set(uncovered)
                                           | {item["path"] for item in content_blocking}
                                           | {item["path"] for item in index_blocking})
        return result
    result["artifact_changes"] = artifact_changes
    _before_head = (_git("rev-parse", "--verify", "HEAD^{commit}").stdout or "").strip()
    closing = dict(run.get("closing") or {})
    # 结案提交已经落地（verified）时保留首次记录的父锚点：若把当前 HEAD（结案提交自身）
    # 写回 commit_parent，重入会把记录内容改掉并产生第二笔结案提交。
    if not closing.get("commit_parent") or _existing_evidence.get("state") != "verified":
        closing["commit_parent"] = _before_head or None
    run = dict(run, closing=closing)
    pending_run = run
    action = dict(run["action"])
    done_run = dict(run, action=actions_mod.complete(action, summary=f"run.{op}"))
    if op == "finish":
        done_run["closing"] = dict(done_run.get("closing") or {},
                                   record_group=sorted(set(completeness)))
    _record_digest = _run_record_expected_digest(done_run)
    done_run["closing"]["expected_record_digest"] = _record_digest
    pending_run = dict(pending_run,
                       closing=dict(pending_run.get("closing") or {},
                                    expected_record_digest=_record_digest))
    records.write_json(run_path(ctx.root, run_id), done_run)
    # 提交前的**git 内容身份**（`mode:blob`，过滤器已应用）：提交后的树必须仍是这一份。
    # 逐字节摘要会被 `.gitattributes` 的换行转换误伤，git 内容身份不会（与归档预检同口径）。
    expected_ids = tasks_mod.delivery_blob_ids(ctx.root, to_commit)
    for relative in to_commit:
        # 记录过 git 内容身份的成员：提交树必须等于**记录身份**，不是"当前工作树形态的
        # 副本"。这样已提交成员也留在提交前/提交后的核对范围里（复核缺陷 2 的
        # "已提交成员被排除在 post_satisfied 核对之外"）。
        recorded_blob = (identities.get(relative) or {}).get("blob")
        if recorded_blob:
            expected_ids[relative] = recorded_blob
    try:
        if to_commit:
            token = (done_run.get("closing") or {}).get("close_token")
            token_trailer = f"\nwf-close-token: {token}" if token else ""
            # 作者与提交者保持用户 Git 配置的真实身份；工作流令牌只作为提交消息 trailer
            # 与记录里的 provenance 事实，不写进 committer 名字。
            _record_blob = expected_ids.get(record_rel)
            _record_trailer = (f"\nwf-run-record: {_record_blob}"
                               if isinstance(_record_blob, str) and _record_blob else "")
            result["commit"] = tasks_mod._commit_paths(
                ctx.root, to_commit,
                f"wf: run {op} {run_id}\n\nwf-task: {run_id}{token_trailer}{_record_trailer}",
                expected_ids=expected_ids, task=run_id)
            result["committed"] = list(result["commit"].get("committed_now") or [])
            result["post_commit_hooks"] = (
                list(result.get("post_commit_hooks") or [])
                + [item for item in (result["commit"].get("post_commit_hooks") or [])
                   if isinstance(item, dict)])
            satisfied = sorted(set(satisfied) | set(result["commit"].get("satisfied") or []))
        else:
            result["committed"] = []
    except Exception as exc:      # noqa: BLE001 — 提交失败不改变"记录组尚未提交"的事实
        # 回滚必须保留已固定的记录组与已获得的授权：否则重试时按现存文件重算，
        # 重试前丢掉的产物会从组里消失，done 仍可能被写进 Git（r3 后续审查 a.1）。
        # 回写**必须**把动作放回"目标已成立、提交未完成"：接管路径的 `pending_run` 里
        # action 还停在上一次的 `done`（0.0.79 的结案记录），原样回退会在磁盘上留下
        # "done + 异常结案模式"的假完成态，重入时完成判定只读 HEAD 的 done 就宣称已持久化
        # （复核缺陷 6）。
        result["error"] = f"{type(exc).__name__}: {exc}"
        # 底层失败携带的事实（提交树不符时的提交号、索引冲突的路径、pre-commit 漂移的
        # 路径…）必须透出：只写 `TaskError: WF_PERSISTENCE_FAILED` 会把"提交已经产生、
        # 内容不符"与"根本没提交"混成同一句话（复核缺陷 11 的回执证据缺口）。
        failure = dict(getattr(exc, "facts", None) or {})
        if failure:
            result["commit_failure"] = failure
        first_failure_entry = None
        if failure:
            first_failure_entry = dict(failure, stage="closing_record", operation=op)
        commit_failures = [first_failure_entry] if first_failure_entry else []
        result["commit_failures"] = [item for item in commit_failures if item]
        # 缺口清单按**实际未闭合**的必需成员给：提交被拒/未落地时，记录组里还没进 HEAD 的
        # 成员就是缺口（此前在异常分支提前返回，`missing_records` 被下游折成空清单）。
        _head_satisfied = [item for item in completeness
                           if _content_in_head(ctx, item, identities.get(item), _git,
                                               paths_mod.git_literal)]
        result["satisfied_in_head"] = sorted(set(satisfied) | set(_head_satisfied))
        result["missing_records"] = sorted(
            {item for item in completeness if item not in _head_satisfied}
            | set(result.get("committed") or []))
        actual_head = _git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
        index_git = lambda *args: _git(*args)  # noqa: E731
        result["head"] = actual_head or None
        result["index_state"] = tasks_mod._index_state(ctx.root, index_git)
        # 提交已落地、仅真实索引同步失败时，保留工作树里的 done 记录，不写回
        # persist_pending——否则会把 HEAD(done) 与工作树(pending) 人为分叉，重入
        # 既无法只靠索引修复收口，也会把框架自己的记录误报成用户独立暂存。
        _keep_done = (failure.get("index_error") is not None
                      or failure.get("index_sync_pending"))
        if not _keep_done:
            reverted = dict(pending_run,
                            closing=dict(pending_run.get("closing") or {},
                                         record_group=sorted(set(completeness)),
                                         commit_grants=grants),
                            action=dict(pending_run.get("action") or {},
                                        state="persist_pending",
                                        next_step="persist_record"))
            try:
                records.write_json(run_path(ctx.root, run_id), reverted)
            except OSError as write_exc:
                result["state_write_error"] = f"{type(write_exc).__name__}: {write_exc}"
        return result
    tracked = _git("ls-files", "--error-unmatch", record_rel)
    dirty = _git("status", "--porcelain", "--",
                 paths_mod.git_literal(record_rel)).stdout.strip()
    committed = _git("show", f"HEAD:{record_rel}")
    from_git = None
    if committed.returncode == 0:
        try:
            from_git = json.loads(committed.stdout)
        except ValueError:
            from_git = None
    untracked = []
    for relative in result["committed"]:
        probe = _git("ls-files", "--error-unmatch", relative)
        if probe.returncode != 0:
            untracked.append(relative)
    # 记录组完整性：实例记录引用的定义快照也必须在 Git 里；缺件（文件不存在）、
    # 内容身份不符（提交树/HEAD 不是记录摘要那一份）与未授权（存在但没被覆盖）都不得
    # 声称 persisted。已满足按**记录摘要**核，不按"路径存在"或"工作区干净"核。
    post_satisfied = [item for item in completeness
                      if item not in result["committed"]
                      and _content_in_head(ctx, item, identities.get(item),
                                           _git, paths_mod.git_literal)]
    post_content = _content_identity_problems(ctx, run, run_id, completeness, _git)
    blocked_paths = {item["path"] for item in content_blocking}
    result["content_problems"] = sorted(
        content_problems + [item for item in post_content if item["path"] not in blocked_paths],
        key=lambda item: str(item.get("path")))
    missing_records = [item for item in completeness
                       if item not in result["committed"] and item not in post_satisfied]
    result["satisfied_in_head"] = sorted(set(satisfied) | set(post_satisfied))
    result["missing_records"] = sorted(set(missing_records) | set(untracked))
    result["persisted"] = (tracked.returncode == 0 and dirty == ""
                           and isinstance(from_git, dict)
                           and (from_git.get("action") or {}).get("state") == "done"
                           and not result["missing_records"])
    if result["persisted"]:
        # 记录组已入库，但**承载它的提交**改了授权之外的路径（分支策略拒绝回退时那笔
        # 不合规提交只能留在历史里）：历史不可隐式改写，只能如实报为不可核实，绝不借此
        # 宣称完整完成（2026-12-15 复核缺陷 14 的组合形态）。
        # 浅历史边界 / 合并压缩整合拿不到可归因的父提交时，结论是**证据不足**：当前内容
        # 完整性仍然成立，不宣称越权、不改写已完成记录（L02）。
        evidence = _record_scope_evidence(ctx, run, run_id, _git)
        result["record_scope_evidence"] = evidence
        if evidence.get("state") == "violation":
            result["persisted"] = False
            result["scope_problem"] = evidence.get("problem")
            result["reason"] = "the closing commit contains paths outside the recorded authorization"
    if not result["persisted"]:
        # 提交没落地或记录组不齐：把动作退回"目标已成立、提交未完成"，别让磁盘上留下假的完成态。
        # 终态（terminal/ended_at）保留——那是业务事实；只回退动作状态。
        reverted = dict(pending_run,
                        closing=dict(pending_run.get("closing") or {},
                                     record_group=sorted(set(completeness)),
                                     commit_grants=grants),
                        action=dict(pending_run["action"], state="persist_pending",
                                    next_step="persist_record"))
        records.write_json(run_path(ctx.root, run_id), reverted)
        result["head_state"] = ((from_git or {}).get("action") or {}).get("state")
    return result


def _record_group_blocked_next(run_id, op, outcome):
    """记录组**没能提交或没能闭合**时的下一步（唯一措辞）。

    顺序按"人实际能做什么"排：缺件/内容不符不是授权问题（补授权也补不回来），
    索引冲突是人自己的暂存（工具不得覆盖），只有"存在、内容对、但没被授权"才是
    补 `--decision` 能解决的。0.0.80 把后三种混成一句"待授权：无"（复现的 K05C）。
    """
    scope = outcome.get("scope_problem")
    if scope:
        return ("实例记录已入库，但承载它的提交改了授权范围之外的路径（历史不做隐式改写）："
                "按 `wf inspect` 只读核对这笔提交，由人决定 `git revert`/重置后再判断实例状态")
    missing = [str(item) for item in (outcome.get("missing_files") or [])]
    content = [str(item.get("path")) for item in (outcome.get("content_problems") or [])
               if isinstance(item, dict) and item.get("path")]
    unidentified = [str(item.get("path")) for item in (outcome.get("content_problems") or [])
                    if isinstance(item, dict) and item.get("path")
                    and not item.get("recorded_digest") and not item.get("recorded_blob")]
    normalized = [str(item.get("path")) for item in (outcome.get("content_problems") or [])
                  if isinstance(item, dict) and item.get("path")
                  and str(item.get("reason") or "").startswith("recorded digest is not the Git")]
    content = [path for path in content
               if path not in unidentified and path not in normalized]
    conflicts = [str(item.get("path")) for item in (outcome.get("index_conflicts") or [])
                 if isinstance(item, dict) and item.get("path")]
    uncovered = [str(item) for item in (outcome.get("uncovered") or [])]
    if missing:
        return (f"实例已结束，但记录组缺件（{', '.join(missing)}）：按 `wf inspect` 核对缺失文件；"
                "缺件不能靠补授权或新建对象补齐")
    if unidentified:
        return (f"记录组里有成员没有记录过内容身份（{', '.join(unidentified)}）：无法证明它就是"
                "被验收过的那一份，不得随本次记录组提交；按 `wf inspect` 只读核对后由人裁定"
                "（补齐记录或 `run terminate` 接管）")
    if normalized:
        return (f"记录里的产物身份是工作树字节、不是 Git 内容身份（{', '.join(normalized)}）："
                "换行/过滤器转换让仓库形态不同，恢复工作树字节也补不回来。按 `wf inspect` 只读核对后"
                "由人 `run terminate` 接管（异常终止），或按新身份重新验收后重建实例")
    if content:
        return (f"实例已结束，但记录组的内容与记录下来的身份不符（{', '.join(content)}）："
                f"恢复被记录的那份字节后重入 `run {op} --run {run_id}` 续做；"
                "不属于本次记录组的内容不得用旧授权提交，"
                "内容不符也不能靠补授权补齐（只读核对用 `wf inspect`）")
    if conflicts:
        return (f"这些记录组路径上有你自己的独立暂存（{', '.join(conflicts)}）：索引内容既不是 HEAD "
                "也不是工作树，本次提交不会覆盖它。先自行处置（提交它，或 `git restore --staged <path>` "
                f"后再重入 `run {op} --run {run_id}` 续做）")
    return (f"实例已结束，但**记录组尚未提交**（待授权：{', '.join(uncovered) or '无'}）："
            f"给出覆盖这些路径的 commit 授权（`--decision`）后重入 "
            f"`run {op} --run {run_id}` 续做")


def _children_post_commit_hooks(children):
    """本轮子记录恢复里未补跑的真实 post-commit 事实（记在 `children` 各项上）。"""
    hooks = []
    for item in children or []:
        if not isinstance(item, dict):
            continue
        for entry in item.get("post_commit_hooks") or []:
            if isinstance(entry, dict):
                hooks.append(dict(entry, task=item.get("task")))
    return hooks


def _record_group_incomplete_error(run_id, op, outcome, *, children=None, settlement=None,
                                   resumed=False):
    """记录组/子记录未闭合：**不得返回 WF_OK**（唯一实现）。

    终态已落盘不代表实例完成：`persisted=false` 时按既有缺口码拒绝——
    - 已落地提交的内容/范围与授权或预检不一致 → `WF_COMMIT_NOT_AUTHORIZED`（只夹带
      额外路径时）或 `WF_PERSISTENCE_FAILED`；
    - 子任务记录组未闭合、记录组缺件/内容不符/未授权/索引冲突 → `WF_PERSISTENCE_FAILED`；
    facts 保留 `persisted=false`、`missing_records`、`children` 与全部缺口事实，
    `next`/`exits` 给出可执行的续做入口（不重复提交、不覆盖用户索引）。
    """
    children = [item for item in (children or []) if isinstance(item, dict)]
    settlement = settlement or {}
    evidence = outcome.get("record_scope_evidence") or {}
    failure = outcome.get("commit_failure") or {}
    changed = list(failure.get("changed") or evidence.get("changed") or [])
    extra = list(failure.get("extra") or evidence.get("extra") or [])
    _violation = bool(evidence.get("state") == "violation" or changed or extra)
    code = ("WF_COMMIT_NOT_AUTHORIZED" if (_violation and extra and not changed)
            else "WF_PERSISTENCE_FAILED")
    _child_commands = [str((item.get("resume") or {}).get("command") or "")
                       for item in children]
    _child_commands = [item for item in _child_commands if item]
    _parent_persisted = bool(outcome.get("persisted"))
    _parent_gap_text = (None if _parent_persisted
                        else _record_group_blocked_next(run_id, op, outcome))
    if _violation:
        next_text = ("结案提交的内容/范围与授权或预检不一致（见 facts.record_scope_evidence / "
                     "facts.commit_failure）：由人核对处置——恢复被改写的原字节、修好 hook 或回退"
                     "该提交，处置前不得把实例当作完成")
        exits = [next_text,
                 "不接受：由人处置该提交（框架不自动 reset/clean/stash，也不改写历史）",
                 "接受改写内容：重跑 task-check 并按当前内容重新确认后再续做结案"]
    elif children:
        _first = _child_commands[0] if _child_commands else None
        _resume = _settlement_resume_command(settlement) if settlement else None
        _child_text = ("子任务记录缺失/不可核实：先 `wf inspect` 只读诊断"
                       "（见 facts.children / missing / unverifiable），不要靠新建对象或"
                       "重执行业务补齐"
                       if _resume == "wf inspect" else
                       "子任务记录组未闭合：先按 children 的 resume 续做"
                       + (f"（如 `{_first}`）" if _first else ""))
        if _parent_persisted:
            next_text = (f"实例记录已入库，但{_child_text}，"
                         f"再重入 `run {op} --run {run_id}` 核对")
            exits = ["按每个子对象的 `resume.command` 续做记录组提交"
                     "（授权与逐项处置都在记录里，不需要重新决定）",
                     f"补齐后重入 `run {op} --run {run_id}` 核对（不要把它当作已完整持久化）"]
        else:
            # 父记录组也没入库：回执必须同时点出两组缺口，按父记录缺口提示补完子记录仍会受阻。
            next_text = (f"实例记录组与{_child_text}都还没有闭合：先按父记录缺口修复"
                         f"（{_parent_gap_text}），再续做子任务记录组"
                         + (f"（如 `{_first}`）" if _first else "")
                         + f"，最后重入 `run {op} --run {run_id}` 核对")
            exits = [_parent_gap_text,
                     "按每个子对象的 `resume.command` 续做记录组提交"
                     "（授权与逐项处置都在记录里，不需要重新决定）",
                     f"两组都补齐后重入 `run {op} --run {run_id}` 核对"
                     "（不要把它当作已完整持久化）"]
    else:
        next_text = (_record_group_blocked_next(run_id, op, outcome)
                     + f"；修复后重入 `run {op} --run {run_id}` 续做固定提交步骤")
        exits = [next_text,
                 f"重入 `run {op} --run {run_id}` 只补固定提交步骤"
                 "（记录组保持 persist_pending，不重做结束/终止判定，不重复提交）"]
    facts = {
        "reason": ("run record committed but child task record groups are not"
                   if (children and _parent_persisted) else
                   "run record and child task record groups are not persisted" if children
                   else "record group is not complete"),
        "run": run_id, "persisted": False, "complete": False,
        "resumed": bool(resumed),
        "parent_record_persisted": _parent_persisted,
        "record": outcome.get("record"), "commit": outcome.get("commit"),
        "records": outcome.get("records"), "committed": outcome.get("committed"),
        "missing_records": outcome.get("missing_records"),
        "missing_files": outcome.get("missing_files"),
        "uncovered": outcome.get("uncovered"),
        "content_problems": outcome.get("content_problems"),
        "index_conflicts": outcome.get("index_conflicts"),
        "satisfied_in_head": outcome.get("satisfied_in_head"),
        "children": children,
        "pending_task_records": settlement.get("pending_task_records") or children,
        "missing": settlement.get("missing") or [],
        "unverifiable": settlement.get("unverifiable") or [],
        "resume": (_settlement_resume_command(settlement) if children and settlement else None),
        "violations": settlement.get("violations") or [],
        "record_scope_evidence": evidence or None,
        "commit_failure": outcome.get("commit_failure"),
        "commit_failures": outcome.get("commit_failures") or [],
        "post_commit_hooks": outcome.get("post_commit_hooks") or [],
        "head": outcome.get("head"),
        "index_state": outcome.get("index_state"),
        "exits": exits,
    }
    if children:
        # 子记录未闭合沿用既有阶段事实（finish 续做与 terminate 首次/续做各按原措辞）
        facts["stage"] = "run.child_record" if op == "finish" else f"{op}.child_record"
    return DefinitionError(code, facts, next_=next_text)


def _persist_failure(run_id, op, outcome):
    """记录组提交失败：不得以 pass 收口，也不得把错误吞成"待授权路径：无"。

    终态已落盘、动作回到 persist_pending（可重入）；续做按显式对象键进行，不依赖会话写权。
    提交已产生但内容/范围不合规时如实报告 HEAD 已前移、不回滚；不再持久化第二笔失败事实。
    """
    failure = dict(outcome.get("commit_failure") or {})
    commit_failures = list(outcome.get("commit_failures") or [])
    actual_head = outcome.get("head")
    index_state = outcome.get("index_state") or {}
    _index_pending = (failure.get("index_error") is not None
                      or failure.get("index_sync_pending"))
    # 只有**真实发布**的提交才算落地证据：`head_untouched=true` 时提交器给的号是候选号
    # （候选被拒/未发布，真实 HEAD 没动），不能拿它当"提交仍在分支上"去引导人处置。
    landed_commit = None if failure.get("head_untouched") else failure.get("commit")
    wrong_commit = landed_commit if failure.get("reason") and (
        failure.get("changed") or failure.get("extra")
        or (landed_commit and not _index_pending)) else None
    rejected_candidate = bool(failure.get("changed") or failure.get("extra")) and not wrong_commit
    unpublished_candidate = (not wrong_commit and not rejected_candidate
                             and bool(failure.get("head_untouched"))
                             and bool(failure.get("candidate_commit")))
    head_moved = bool(failure.get("head_moved"))
    extra = list(failure.get("extra") or [])
    exits = [f"修复 Git（仓库/身份/hook）后重入 `run {op} --run {run_id}` 续做固定提交步骤"
             "（记录组保持 persist_pending，不重做结束/终止的业务判定）",
             "不要在这时新建/切换对象（`task-new` 或显式 `--run` 指向别的实例）：persist_pending 期间记录组还没入库，"
             "换身份会看不到未提交记录"]
    if _index_pending and not wrong_commit:
        exits = ["本次结案提交已落地，仅真实索引同步未完成：等待索引锁释放/核对 paths 后重入 "
                 f"`run {op} --run {run_id}`",
                 "不要重复提交；用户独立暂存保持原样，框架只修复自己的记录路径"]
    if wrong_commit:
        exits.insert(0, f"提交 `{wrong_commit}` 的内容/范围与授权或预检不一致：提交仍在分支上、"
                        "HEAD 已前移，不自动回滚；由人核对这笔提交的改动（`git revert`/重置或恢复被核过的字节）"
                        "后另行处置，处理完之前不要重入同一结案命令")
        if extra:
            exits.insert(0, f"该提交包含授权范围外的路径（{', '.join(extra[:5])}）")
        exit_text = "提交内容/范围与预检不一致：提交仍在分支上，由人核对处置"
        next_text = (f"提交 {str(wrong_commit)[:12]} 与授权/预检不一致："
                     "按 facts.commit 核对并由人处置该提交，处理完再重入")
    elif rejected_candidate:
        exits.insert(0, "候选提交与预检/授权不一致（hook 改写内容或夹带路径）：真实 HEAD 未前移、"
                        "未产生提交；工作树保留 hook 的改写，你的索引未被改写")
        exit_text = "候选提交被拒：hook 改写内容或夹带路径，未产生提交，HEAD 未前移"
        next_text = (f"恢复被改写的原字节或修好该 hook 后重入 `run {op} --run {run_id}` "
                     "续做固定提交步骤（记录组保持 persist_pending，不重做结束判定）")
    elif unpublished_candidate:
        exits.insert(0, "候选提交未发布（真实 HEAD 未前移、候选未被任何引用引用）："
                        f"{failure.get('reason') or '发布条件不成立'}；工作树与索引未被改写，"
                        "不要把候选当已发布提交去 revert 或重置")
        exit_text = "候选提交未发布：真实 HEAD 未前移，不产生提交"
        next_text = (f"按 facts.commit_failure 的原因修正（如窗口内切换分支/引用更新失败）后重入 "
                     f"`run {op} --run {run_id}` 续做固定提交步骤（不重做结束判定）")
    elif failure.get("stage") == "precommit":
        exit_text = "提交前 hook 改写了待提交内容：没有产生提交，用户索引未被改写"
        next_text = (f"先修复提交失败（{outcome.get('error')}），再重入 "
                     f"`run {op} --run {run_id}` 续做提交")
    elif _index_pending:
        exit_text = "提交已落地，但真实索引同步未完成：等待索引锁释放/核对列出的路径后重入"
        next_text = (f"本次结案提交已落地，但真实索引同步待办未收口：等待索引锁释放并核对 "
                     f"paths 后重入 `run {op} --run {run_id}` 续做；不要覆盖用户独立暂存")
    else:
        exit_text = "修复提交失败后重入同一结案命令续做提交"
        next_text = (f"先修复提交失败（{outcome.get('error')}），再重入 "
                     f"`run {op} --run {run_id}` 续做提交")
    return DefinitionError(
        "WF_PERSISTENCE_FAILED",
        {"reason": "record group commit failed", "stage": "run.record", "run": run_id,
         "record": outcome.get("record"), "records": outcome.get("records"),
         "error": outcome.get("error"), "persisted": False,
         "missing_records": list(outcome.get("missing_records") or []),
         "uncovered": list(outcome.get("uncovered") or []),
         "commit_failure": failure or None,
         "commit_failures": commit_failures,
         "head": actual_head,
         "index_state": index_state,
         "proven_violation": bool(wrong_commit),
         "evidence": "proven_commit_failure" if wrong_commit else None,
         "conflicting_paths": failure.get("paths"),
         "head_moved": head_moved if wrong_commit else None,
         "exit": exit_text,
         "exits": exits},
        next_=next_text,
    )


def _commit_run_records(ctx, run, run_id, decisions, op):
    """固定提交步骤的**锁外段**（唯一实现）：提交记录组 → 收尾事实 → 按盘上记录刷新。

    三个入口（`run finish`、`run terminate` 主路径与 `persist_pending` 重入）共用同一实现：
    提交是 git 子进程（可能含 hook/签名），机制稿 §4.1 要求它在项目锁外执行，锁只保护
    控制记录的读改写（`task archive` 的记录组提交同为 release → commit）。
    **调用方必须已经离开项目锁**；本函数不取锁、不改判定字段。
    返回 `(outcome, run)`。R12（2026-12-12）：不再产 `write_release` 事实——写权记录已退役，
    "释放"没有可执行的动作，留在 facts 里只会让 AI 去找不存在的步骤。
    """
    from . import lock
    try:
        with lock.acquire_objects(ctx.root, [f"run-close:{run_id}"],
                                  holder_hint=f"run {op}"):
            outcome = _persist_run_records(ctx, run, run_id, decisions, op)
    except lock.LockBusy as exc:
        raise DefinitionError("WF_WRITER_BUSY", {
            "reason": "same run is already committing its closing record group",
            "run": run_id, "holder": f"run-close:{run_id}"},
            next_=f"等待同一 run 的结案提交结束后用 `status --run {run_id}` 查看结果",
        ) from exc
    if not outcome["persisted"] and outcome.get("error"):
        raise _persist_failure(run_id, op, outcome)
    if outcome["persisted"]:
        run = records.load_json(run_path(ctx.root, run_id)) or run
    return outcome, run


def _unprovable_content_problem(item):
    """这条内容身份问题是否**不可能**再补齐（区别于"内容被改、可恢复原字节"）。"""
    reason = str((item or {}).get("reason") or "")
    return bool(reason) and reason != "content does not match the recorded digest"


def _record_group_gap(ctx, run, run_id, op="finish"):
    """记录组在 Git 里是否还能补齐：`(missing, unprovable)`。

    `missing`：完整性子集里有文件不在磁盘；`unprovable`：内容身份问题**不可能**再补齐
    （记录身份无法用 Git 内容表示，或成员根本没有记录过身份）。"内容被改、可恢复原字节"
    不在此列——那种缺口仍由 `run finish` 续做。
    """
    import subprocess

    def _git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(ctx.root), capture_output=True, text=True, check=False)

    recorded = [str(item) for item in
                ((run.get("closing") or {}).get("record_group") or []) if item]
    if not recorded:
        # 记录组还没固定过：没有"不可能补齐"可证明，正常路径是重入原命令把它固定下来。
        # 接管只对**已固定**的记录组开放（否则任何没走到固定步骤的中断都能被换成异常终止）。
        return [], []
    group = record_group(ctx, run, run_id, op)
    completeness = group["completeness"]
    # 定义源的退役/更新不是"记录组不可能补齐"（2026-12-15 复核缺陷 8）：它不参与完成判据，
    # 也不能据此放行异常终止接管——否则一次正常的退役会把已验证的正常结案改写成异常终止。
    source_rel = definition_source_rel(ctx, run)
    completeness = [item for item in completeness if item != source_rel]
    missing = [item for item in completeness if not os.path.exists(join(ctx.root, item))]
    problems = _content_identity_problems(ctx, run, run_id, completeness, _git)
    unprovable = [item for item in problems if _unprovable_content_problem(item)]
    return missing, unprovable


def _normal_closing_incomplete(ctx, run, run_id):
    """正常结束的记录组是否已**不可能**补齐（缺件，或记录身份在 Git 里无法成立）。

    判据与结案提交**同一来源**（`record_group` + `_content_identity_problems`）：提交器拒绝
    的事实必须也是接管放行的事实。此前这里按 `_artifact_digest_changes`（工作树字节）判，
    旧记录把工作树字节当身份时它报"未变化"，于是提交器拒绝、接管也拒绝，回执推荐的
    "`inspect` 后用 `run terminate` 接管"成为死出口（复核缺陷 2）。

    只放行**不可能再补齐**的形态：内容只是被改动（恢复原字节即可）仍由 `run finish` 续做，
    不给"用终止绕过内容核对"留通道。
    """
    missing, unprovable = _record_group_gap(ctx, run, run_id, "finish")
    return bool(missing) or bool(unprovable)


def _closing_mode_mismatch_error(run_id, op, recorded_mode, expected_op):
    """结案方式由首次结案决定：换命令续做被拒，出口指向原命令（带对象参数）。"""
    return DefinitionError("WF_ACTION_INCOMPLETE", {
        "reason": "run was closed by a different command",
        "closing_mode": recorded_mode, "invoked": op, "expected": expected_op,
        "persisted": False, "run": run_id,
        "exits": [f"用 `run {expected_op} --run {run_id}` 续做这次结案的记录组提交",
                  "不要换命令绕过原结案方式的完整性与持久化判定"],
    }, next_=f"这次结案由 `run {expected_op} --run {run_id}` 发起：用同一条命令续做提交")


def _pending_persist(ctx, run, run_id, decisions, op, run_lock):
    """`persist_pending` 的重入：只重做固定提交步骤，不重做业务。

    终态已落盘、只差分提交时，两个入口原来一律报 "run already ended"——入口自己给的
    "补授权后重入"于是变成死出口（六轮审查 b-2）。这里按**事实**续做：有覆盖该路径的
    commit 授权就提交并只读复核，然后把动作收尾；没有就仍停着并给同一个出口。

    调用方持项目锁进入；**提交前由本函数释放它**：记录组提交是 git 子进程（可能含
    hook/签名），机制稿 §4.1 要求它在锁外执行——与 `task archive` 的记录组提交同一处置
    （release → commit）。释放后不再回锁：余下只有结果投影，盘上写入已由
    `_commit_run_records` 完成；「done 但 Git 里不是 done」仍由 `_run_record_pending`
    当作未完成，重入照旧可续做。
    """
    if _missing_final_record_group(run):
        raise DefinitionError(
            "WF_HISTORY_UNRESOLVED",
            {"reason": protocol_mod.MISSING_FINAL_RUN_GROUP, "run": run_id, "persisted": False},
            next_=protocol_mod.MISSING_FINAL_RUN_GROUP_NEXT)
    # 结案方式由**首次结案**决定：正常结束（closing.mode=normal）只能由 `run finish`
    # 续做，异常终止（abnormal）只能由 `run terminate`。否则同一个缺产物实例换一条命令
    # 就能按更宽松的规则提交并报 persisted=true（r3 后续审查 a.1）。
    recorded_mode = (run.get("closing") or {}).get("mode")
    expected_op = {"normal": "finish", "abnormal": "terminate"}.get(recorded_mode)
    if expected_op and expected_op != op:
        # 唯一例外：正常结束的记录组已经**不可能补齐**（产物丢失/字节不符且 Git 没有原字节），
        # 由人显式调用 `run terminate` 接管，把终态如实改为异常终止——否则实例永远占着
        # 写权，续做提示还一直说"补提交授权"（r3 后续审查 a.3）。
        if (op == "terminate" and expected_op == "finish"
                and _normal_closing_incomplete(ctx, run, run_id)):
            run = dict(run, terminal="abnormal",
                       closing=dict(run.get("closing") or {}, mode="abnormal",
                                    takeover={"from": "normal",
                                              "reason": "normal closing record group cannot be completed",
                                              "at": records.now_str()}))
        else:
            raise _closing_mode_mismatch_error(run_id, op, recorded_mode, expected_op)
    # 父操作的完成条件包含每个子对象的记录组（机制稿 §5.3「父子完成条件」）：
    # 先续做它们**原操作**的固定步骤，再提交父记录组。续做只补提交，不重做业务判定。
    children, run_lock = _resume_child_records(ctx, run, run_lock)
    _raise_child_clearance_pending(
        run_id, _clearance_pending_children(children), "run.child_record")
    # 判定到此为止：提交在锁外交给唯一实现（机制稿 §4.1）。
    run_lock.release()
    outcome, run = _commit_run_records(ctx, run, run_id, decisions, op)
    persisted, commit_result = outcome["persisted"], outcome["commit"]
    record_rel = outcome["record"]
    settlement = instance_settlement(ctx, run)
    # 父记录组是否闭合由 `outcome["persisted"]` 回答（它已核过 Git）；这里只补**子对象**。
    _left = settlement["pending_task_records"]
    complete = bool(persisted) and not _left and not settlement.get("violations")
    if not complete:
        # 记录组仍未闭合/存在未处置违规：不得以 WF_OK 收口（persisted=false 必须带缺口码）。
        raise _record_group_incomplete_error(run_id, op, outcome, children=_left,
                                             settlement=settlement, resumed=True)
    # 本轮的子记录恢复（含它跳过的真实 post-commit）同样留在回执里。
    _hooks = (list(outcome.get("post_commit_hooks") or [])
              + _children_post_commit_hooks(children))
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", action_id=run["action"]["id"],
                                 action_state=run["action"]["state"]),
        next_=("实例已结束并持久化；直接 `task-new --title <标题>` 建下一对象，或直接带 `--task <id>` "
               "指向已有对象" + _post_commit_skipped_note(_hooks)),
        facts={"run": run_id, "terminal": run.get("terminal"), "ended_at": run.get("ended_at"),
               "closing": run.get("closing"), "persisted": complete,
               "record": record_rel, "commit": commit_result, "resumed": True,
               "post_commit_hooks": _hooks,
               "children_recovery": children,
               "records": outcome.get("records"), "committed": outcome.get("committed"),
               "missing_records": outcome.get("missing_records"),
               "missing_files": outcome.get("missing_files"),
               "uncovered": outcome.get("uncovered"),
               "content_problems": outcome.get("content_problems"),
               "index_conflicts": outcome.get("index_conflicts"),
               "satisfied_in_head": outcome.get("satisfied_in_head"),
               "dropped": outcome.get("dropped"),
               "children": children,
               "pending_task_records": settlement["pending_task_records"],
               "definition_source": outcome.get("definition_source"),
               "definition_source_drifted": outcome.get("definition_source_drifted"),
               "record_scope_evidence": outcome.get("record_scope_evidence"),
               "commit_failure": outcome.get("commit_failure"),
               "commit_failures": outcome.get("commit_failures") or [],
               "head": outcome.get("head"),
               "index_state": outcome.get("index_state"),
               "note": "重入只补做固定提交步骤，不重做结束/终止的业务判定"})


def _terminal_scope_block_result(run, run_id, settlement, ctx=None):
    """终态但已证明存在未处置的不合规结案提交：诊断出口（不自动改写历史）。

    失败事实已随记录持久化，原目录/干净克隆/新会话得到同一结论：`persisted=false`，
    不宣称完成，不给"补授权重入续做"的死路，而是交人按 `inspect` 核对后处置。
    """
    evidence = (settlement or {}).get("record_scope_evidence") or {}
    problem = (settlement or {}).get("record_scope_problem")
    actual_head = None
    index_state = None
    if ctx is not None:
        import subprocess

        def _git(*args):
            return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                                  cwd=str(ctx.root), capture_output=True, text=True,
                                  check=False)
        actual_head = _git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip() or None
        from . import tasks as _tasks_mod
        index_state = _tasks_mod._index_state(ctx.root, _git)
    _evidence_code = ("WF_COMMIT_NOT_AUTHORIZED"
                      if evidence.get("extra") and not evidence.get("changed")
                      else "WF_PERSISTENCE_FAILED")
    return codes.result(
        _evidence_code if evidence else "WF_OK",
        object={"id": run_id},
        position_=codes.position(
            scope="run",
            action_id=(run.get("action") or {}).get("id"),
            action_state=(run.get("action") or {}).get("state")),
        next_=("结案提交里包含授权范围之外的路径或与核过的内容不符（已直接证明且尚未处置），"
               "历史不做隐式改写：按 `wf inspect` 只读核对这笔提交，由人决定 "
               "`git revert`/重置或另行处置后再判断实例状态"),
        facts={"run": run_id, "terminal": run.get("terminal"), "persisted": False,
               "resumed": True, "complete": False,
               "record_scope_problem": problem,
               "record_scope_evidence": evidence,
               "head": actual_head,
               "index_state": index_state,
               "record_pending": bool((settlement or {}).get("record_pending")),
               "pending_task_records": (settlement or {}).get("pending_task_records") or [],
               "closing_mode": (settlement or {}).get("closing_mode"),
               "note": "已保存的提交失败事实优先于重新解析历史；不因重开会话或消息追加而消失"})


def _terminal_resume_result(run, run_id, settlement=None):
    """终态续做结果（finish/terminate 共用）：**实例完整性**成立才返回已完成。

    完成条件只有一个投影（`instance_settlement`）：终态 + 实例记录组 + 每个子对象记录组。
    写权记录已退役（2026-12-12，R2）：这里不再读旧 holder，也不再补写释放事实——
    "写权已补释放"是没有写者的假事实。终态重入只核终态与持久化结果。
    """
    settlement = settlement or {}
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(
            scope="run",
            action_id=(run.get("action") or {}).get("id"),
            action_state=(run.get("action") or {}).get("state")),
        next_="实例已完成并持久化；动作来源记录只作诊断（已退役），直接处理下一个对象",
        facts={"run": run_id, "terminal": run.get("terminal"), "resumed": True,
               "persisted": True,
               "closing_mode": settlement.get("closing_mode"),
               "record_scope_evidence": settlement.get("record_scope_evidence"),
               "pending_task_records": [],
               "note": "重入只核终态与持久化结果，不重做结束判定"})


def terminal_complete_result(ctx, run_id):
    """已完成实例的只读确认：终止/结案重入前先走它，避免与无关对象争用项目排他锁。"""
    run = load_run(ctx.root, run_id)
    if not isinstance(run, dict) or not run.get("terminal"):
        return None
    _require_current_run_schema(run, run_id)
    settlement = instance_settlement(ctx, run)
    if settlement.get("complete"):
        return _terminal_resume_result(run, run_id, settlement)
    return None


def finish(ctx, args):
    """`run finish --run <id> [--decision <path>]`：实例正常结束（机制稿 §7.4）。

    前置全是**事实核对**，不替人判断：所有**必需**步骤已 `satisfied`、可略步骤的 `skipped` 成立、
    `task_map` 里每个任务都正常归档且持久化可核、human 步骤有人判答复、工作区没有未处置的保留 WIP。
    任一不成立即 `WF_SEMANTIC_DECISION`/`WF_WORKSPACE_UNRESOLVED` 并列出缺什么——**不代调**
    任务的 `finish`（机制稿 §7.4：任务 finish 由人调用）。

    持久化：`--decision`（可选）是**实例记录组**通道——只接受覆盖记录组路径的 `choice=commit`
    或绑定本实例的结案决定；不给时结案动作本身授权固定记录组（2026-12-21 裁决）。记录组 =
    实例记录 + 定义快照 + 已落盘的声明产物 + 用户定义源（**仅当其当前字节仍等于本实例固定
    快照**；被独立修改则只作 `definition_source_drifted` 事实、不进有效组，不会被静默提交）。
    按精确路径提交并只读复核；缺件/未授权/提交失败停在 `persist_pending`，如实报告缺口分类。
    """
    from . import actions as actions_mod, cli, lock, session as session_mod, tasks as tasks_mod

    if args.flag("--preview"):
        _preview_run = (args.value("--run") or "").strip() or "<id>"
        raise cli.CliError("WF_USAGE_INVALID",
                           {"reason": "run finish has no preview",
                            "exits": [f"只读预览用 `run terminate --run {_preview_run} --preview`"
                                      "（结束前查看处置面），"
                                      "或 `run locate --run <id>` 读当前状态；记录组预览用 "
                                      f"`run finish --run {_preview_run} --draft`（只读）；"
                                      "finish 不写任何记录"]})
    run_id = _run_id_or_binding(ctx, args)
    decision_path = args.value("--decision")
    if not run_id:
        raise DefinitionError("WF_USAGE_INVALID",
                              {"reason": "run finish requires --run <id>",
                               "exits": ["补 `--run <id>`（对象由显式 --run 给出，不读持久绑定）",
                                         "或先 `wf status --short --run <id>` 核对实例游标"]})
    if args.flag("--draft"):
        # 只读草稿：把本次要授权的**记录组**逐路径列出（记录 + 定义快照 + 已落盘的声明产物），
        # 人据此一次性给出覆盖全部路径的 commit 授权；不落盘、不取锁、不写记录
        # （r3 后续审查 b.3）。
        run = load_run(ctx.root, run_id)
        _require_current_run_schema(run, run_id)
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                  {"reason": "run record missing", "run": run_id})
        # 草稿必须与 `run finish` 实际要提交的记录组**同一份**（`record_group`）：人按草稿
        # 授权后它们必须真的进得了库，否则 `finish` 会报 persisted=true 而定义源仍是未跟踪
        # 文件（0.0.78 复现的 H05）。定义源只在字节仍等于固定快照时才列出。
        group = record_group(ctx, run, run_id, "finish")
        record_paths = [item for item in group["wanted"]
                        if item and os.path.exists(join(ctx.root, item))]
        artifacts = group["artifacts"]
        # 结案主决定（可选）：记录组随主决定授权；`decision_draft` 是唯一公开草稿骨架。
        # 骨架不带任务 `task` 字段（实例对象由 `subject`/`object_digest=run:<id>` 绑定；
        # 记录组通道拒绝带 `task` 的条目），人只补 source/reason。
        decision_draft = {
            "source": "TODO human:<来源>（人复核草稿后填）",
            "at": records.now_str(),
            "subject": f"finish {run_id}",
            "object_digest": f"run:{run_id}",
            "choice": "finish",
            "reason": "TODO（人填写：为什么结束本实例）",
        }
        return codes.result("WF_OK", facts={
            "run": run_id, "records": record_paths, "artifacts": artifacts,
            "definition_source": group.get("source"),
            "definition_source_drifted": group.get("source_drifted"),
            # 六字段齐全，人只补 source/reason；两处都是 TODO 占位，照抄会被入口逐项拒。
            "decision_draft": decision_draft,
        }, next_=("结案主决定本身即授权固定记录组（逐次提交授权已退役）：`--decision` 可省；"
                  "要给主决定就用 facts.decision_draft（人只补 source/reason）"))
    decisions = cli._load_decision(decision_path) if decision_path else []
    key = ctx.key()
    _completed = terminal_complete_result(ctx, run_id)
    if _completed is not None:
        return _completed
    with _run_scoped_lock(ctx, run_id, "run finish") as run_lock:
        # 「已结束」是只读诊断（机制稿 §5.2 重入：整体后置成立即返回已完成），先于写权核对——
        # 写权记录已退役，同会话重入不得被旧诊断状态挡在诊断之外；
        # 写权核对只拦真正的写路径（persist_pending 续做）。
        run = load_run(ctx.root, run_id)
        _require_current_run_schema(run, run_id)
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                  {"reason": "run record missing", "run": run_id})
        if run.get("terminal"):
            # 「已完成」由**一个**投影回答（实例终态 + 自身记录组 + 子对象记录组）。
            # 0.0.78 只核实例自身 JSON：父记录已入库、子记录还在索引里时，`run finish`
            # 仍返回 WF_OK"已完成并持久化"（复现的 H03）。未闭合就继续走写路径，
            # 由 `_pending_persist` 按**首次结案方式**续做或拒绝换命令续做。
            _settlement = instance_settlement(ctx, run)
            if _settlement["complete"]:
                return _terminal_resume_result(run, run_id, _settlement)
            if _settlement.get("violations"):
                raise DefinitionError(
                    "WF_PERSISTENCE_FAILED",
                    {"reason": "instance has a child task with a proven non-conforming record commit",
                     "run": run_id, "violations": _settlement.get("violations"),
                     "record_scope_problem": "child task record commit proven non-conforming",
                     "exits": ["按 `wf inspect` 只读核对关联任务记录与已证明的不合规提交",
                               "由人合法处置后重新核实；不得宣称实例完整完成，也不自动改写历史"]},
                    next_="关联任务有已证明不合规提交：按 `wf inspect` 核对并交人处置，实例未完整完成")
            if _settlement.get("record_scope_problem"):
                return _terminal_scope_block_result(run, run_id, _settlement, ctx)
        # 真实写路径只核对象键（终态诊断不要求，避免掩盖"已结束"事实）。
        object_ref = session_mod.object_ref(key) or {}
        if (object_ref.get("kind") != "run"
                or object_ref.get("id") != run_id):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "explicit object does not match this run",
                                   "binding": object_ref})
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing",
                                                           "run": run_id})
        if decisions:
            # 显式决定必须能对**本次结案**解释清楚：错对象/错操作/错摘要一律在写 closing
            # 之前拒绝，不能静默存为有效结案决定。
            decisions = _record_group_decisions(ctx, run, run_id, decisions, "finish")
        if run.get("terminal"):
            # 重入只补固定提交步骤：判定留在锁内，提交由 `_pending_persist` 释放锁后执行。
            return _pending_persist(ctx, run, run_id, decisions, "finish", run_lock)
        abnormal = _abnormal_closing_block(run)
        if abnormal:
            raise DefinitionError("WF_ACTION_INCOMPLETE", dict(abnormal, run=run_id),
                                  next_=("实例正在异常终止：用 "
                                        f"`run terminate --run {run_id}` 续做，不用 finish 覆盖"))
        if run.get("paused"):
            raise DefinitionError("WF_ACTION_INCOMPLETE",
                                  {"reason": "run is paused",
                                   "exit": f"先 `run resume --run {run_id}` 再结束"})
        doc, _snapshot_bytes = fixed_snapshot(ctx, run)
        step_results = run.get("step_results") or {}
        task_map = run.get("task_map") or {}
        creation = run.get("creation_decision") or {}
        applicability = _applicability(creation, doc)

        # ① 步骤面：每个步骤都要有**本次适用性允许**的落盘结果。
        #    可略资格只看定义的 skip 声明（`step_skippable`），创建输入只能决定"本次是否要略"，
        #    不能把必需步骤变成可略；反过来，可略但本次标 applicable 的步骤也必须真做完。
        unsatisfied, illegal_skips, missing_outputs = [], [], []
        for step in _ordered_steps(doc):
            step_id = step["id"]
            result = step_results.get(step_id) or {}
            kind = result.get("kind")
            declared = applicability.get(step_id)
            allowed_kinds = _allowed_result_kinds(step, declared, result)
            if kind is None:
                unsatisfied.append({"step": step_id, "kind": None})
            elif kind not in allowed_kinds:
                illegal_skips.append({"step": step_id, "kind": kind,
                                      "declared": declared,
                                      "decision_source": result.get("decision_source"),
                                      "skippable": step_skippable(step)})
            elif kind == "satisfied":
                # R1：收尾重核必需产物。记录里的 exists/digest 只是当时事实；产物后来被删、
                # 移走或被替换时都不能拿旧标记正常结束——最终提交必须是上游核过的那份字节
                # （r3 后续审查 a.2）。
                outputs = _step_outputs(doc, step_id, run.get("inputs") or {},
                                        root=ctx.root, run_id=run_id)
                missing = _missing_required_outputs(step, outputs)
                if missing:
                    missing_outputs.append({"step": step_id, "missing": missing})
                recorded_outputs = (step_results.get(step_id) or {}).get("outputs") or []
                changed = []
                for recorded_item in recorded_outputs:
                    if (not isinstance(recorded_item, dict)
                            or not recorded_item.get("digest")
                            # 共享的 delivery 路径允许后续步骤合法改写（设计稿 §5.7）：
                            # 只有实例专属的 step_artifact 才要求保持被核过的字节
                            # （r3 后续审查 b.2）。
                            or recorded_item.get("kind") != "step_artifact"):
                        continue
                    current_item = next((item for item in outputs
                                         if item.get("id") == recorded_item.get("id")), None)
                    current_digest = (current_item or {}).get("digest")
                    recorded_blob = recorded_item.get("git_blob")
                    if recorded_blob:
                        # 记录过仓库形态：按 git 内容身份比较（CRLF 检出不等于内容变化）
                        path = recorded_item.get("path")
                        current_id = _worktree_content_id(ctx.root, path) if path else None
                        changed_now = current_id != recorded_blob
                        detail = {"recorded_blob": recorded_blob, "current_id": current_id}
                    else:
                        changed_now = True
                        detail = {"recorded_digest": recorded_item.get("digest"),
                                  "current_digest": current_digest,
                                  "reason": "step_artifact record is missing git_blob"}
                    if changed_now:
                        changed.append(dict({"output": recorded_item.get("id"),
                                             "path": recorded_item.get("path")},
                                            reason="content changed after the step was satisfied",
                                            **detail))
                if changed:
                    missing_outputs.append({"step": step_id, "changed": changed})
        # ② 任务面：实例负责的**每个**对象（步骤任务、被替换旧任务、受控返工）都要有终态。
        #    只有当前步骤任务必须正常归档；被替换/返工的旧对象允许合法异常终态。
        #    缺失或不可读的必需对象不得静默跳过（此前只枚举 task_map，被替换的旧任务
        #    因此完全不在完成条件里——0.0.78 复现的 H02）。
        settlement = instance_settlement(ctx, run)
        if settlement.get("violations"):
            raise DefinitionError(
                "WF_PERSISTENCE_FAILED",
                {"reason": "instance has a child task with a proven non-conforming record commit",
                 "run": run_id, "violations": settlement.get("violations"),
                 "exits": ["按 `wf inspect` 只读核对关联任务记录与已证明的不合规提交",
                           "由人合法处置后重新核实；不得把该任务当成正常完成"]},
                next_="关联任务有已证明不合规提交：按 `wf inspect` 核对并交人处置")
        bad_tasks = []
        for entry in settlement["objects"]:
            if entry.get("state") == "left_open":
                # 结案时仍在途的任务是历史引用，不是本实例的当前责任。
                continue
            if entry.get("state") == "missing":
                bad_tasks.append({"step": entry.get("step_id"), "task": entry.get("task"),
                                  "source": entry.get("source"), "reason": "missing"})
                continue
            if entry.get("state") == "in_flight":
                if entry.get("required_normal"):
                    bad_tasks.append({"step": entry.get("step_id"), "task": entry.get("task"),
                                      "source": entry.get("source"),
                                      "status": entry.get("status"),
                                      "reason": "step task is still in flight"})
                continue
            if entry.get("required_normal") and entry.get("terminal") != "normal":
                bad_tasks.append({"step": entry.get("step_id"), "task": entry.get("task"),
                                  "source": entry.get("source"),
                                  "terminal": entry.get("terminal")})
        if unsatisfied or illegal_skips or bad_tasks or missing_outputs:
            # 未完成步骤/缺产物是 AI 能补做的动作（next 也这么写），不是"由人裁定"；
            # 只有任务 finish 本身由人调用（2026-12-03 盲审 F4）。
            _code = ("WF_OUTPUT_MISSING" if missing_outputs
                     and not (unsatisfied or illegal_skips or bad_tasks)
                     else "WF_ACTION_INCOMPLETE")
            next_step = ("按 `wf inspect` 核对非法略过的步骤；有可核对的原记录时由人按 repair 恢复，"
                         "没有可核对来源时可用 "
                         f"`run terminate --run {run_id}` 异常终止"
                         if illegal_skips else
                         "把缺口对应的步骤/任务做完，补齐必需产物后再结束，或改用 "
                         f"`run terminate --run {run_id}`")
            raise DefinitionError(_code,
                                  {"reason": "instance is not ready to finish normally",
                                   "unsatisfied_steps": unsatisfied,
                                   "illegal_skips": illegal_skips,
                                   "tasks_not_normal": bad_tasks,
                                   "missing_required_outputs": missing_outputs},
                                  next_=next_step)
        # ②b 记录组：实例负责的每个已归档对象都必须入库。未闭合时先按**原操作**续做
        #     （那是原授权的固定步骤，不是重新获得业务写入资格），再核对整体。
        children = []
        if settlement["pending"]:
            children, run_lock = _resume_child_records(ctx, run, run_lock)
            settlement = instance_settlement(ctx, run)
        if settlement["pending_task_records"]:
            _resume = _settlement_resume_command(settlement)
            _diagnose = _resume == "wf inspect"
            raise DefinitionError(
                "WF_ACTION_INCOMPLETE",
                {"reason": "instance objects still have unclosed record groups",
                 "children": settlement["pending_task_records"],
                 "missing": settlement.get("missing") or [],
                 "unverifiable": settlement.get("unverifiable") or [],
                 "resume": _resume,
                 "exits": ([f"`{_resume}` 只读核对缺失/不可核实的子记录与历史；"
                            "缺失记录不得靠新建空对象或重执行业务补齐"]
                           if _diagnose else
                           ["按每个子对象的 `resume.command` 续做记录组提交"
                            "（授权与逐项处置都在记录里，不需要重新决定）",
                            f"补齐后重入 `{_resume}`"])},
                next_=("实例下有子记录缺失/不可核实：先 `wf inspect` 只读诊断"
                       if _diagnose else
                       "实例下仍有子对象记录组未入库：先按 children 的 resume 续做，再重入同一入口"))
        # ③ 真实工作区：本实例任务不得留下未处置的保留 WIP
        from . import scope as scope_mod

        dirty = set(scope_mod.uncommitted_paths(ctx.root))
        sticky = []
        for task_id in sorted({(m or {}).get("task_id") for m in task_map.values() if (m or {}).get("task_id")}):
            task = tasks_mod.load_task(ctx.root, task_id) or {}
            retained = [path for path in tasks_mod.wip_paths(task) if path in dirty]
            if retained:
                sticky.append({"task": task_id, "paths": retained})
        if sticky:
            raise DefinitionError("WF_WORKSPACE_UNRESOLVED",
                                  {"reason": "run tasks keep undisposed WIP", "blocked": sticky},
                                  next_="先处置这些路径（提交/反向修正/承接）后重入")

        record_rel = f"{RUNS_REL}/{run_id}.json"
        action = actions_mod.new_action("run.finish",
                                        actions_mod.owner_ref(
                                            "session", key,
                                            {"object": {"kind": "run", "id": run_id}}),
                                        int(run.get("revision", 0)),
                                        {"run": run_id, "mode": "normal"},
                                        steps=list(FINISH_STEPS),
                                        head_before=actions_mod.head_of(ctx.root),
                                        targets=[{"kind": "run", "id": run_id}])
        run = dict(run, action=action,
                   closing={"mode": "normal", "at": records.now_str(),
                            "close_token": "wfclose-" + uuid.uuid4().hex,
                            "decision": decisions,
                            "commit_grants": _grant_subjects(decisions),
                            "objects": _closing_object_snapshot(ctx, run),
                            "task_dispositions": {}, "next_step": None})
        records.write_json(run_path(ctx.root, run_id), run)
        run = dict(run, terminal="normal", ended_at=records.now_str(),
                   action=dict(action, state="persist_pending", next_step=None))
        records.write_json(run_path(ctx.root, run_id), run)

    # ④ 固定提交步骤（锁外）：run 已完成终态写，后续只为提交记录组。
    outcome, run = _commit_run_records(ctx, run, run_id, decisions, "finish")
    commit_result = outcome["commit"]
    # `persisted` 只由**实例完整性**回答：自身记录组（`outcome` 已核 Git）+ 每个子对象记录组。
    settlement = instance_settlement(ctx, run)
    _pending_children = settlement["pending_task_records"]
    persisted = (bool(outcome["persisted"]) and not _pending_children
                 and not settlement.get("violations"))
    if not persisted:
        # 记录组未闭合/子记录未入库/存在未处置的越权提交：不得报 WF_OK（tier=pass、退出码 0）。
        raise _record_group_incomplete_error(run_id, "finish", outcome,
                                             children=_pending_children,
                                             settlement=settlement)
    # 本轮的子记录恢复（含它跳过的真实 post-commit）不能因为"子记录已闭合"就从回执消失。
    _hooks = (list(outcome.get("post_commit_hooks") or [])
              + _children_post_commit_hooks(children))
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run",
                                 action_id=run["action"]["id"],
                                 action_state=run["action"]["state"]),
        next_=("实例已正常结束并持久化；直接 `task-new --title <标题>` 建下一对象，或直接带 "
               "`--task <id>` 指向已有对象" + _post_commit_skipped_note(_hooks)),
        facts={"run": run_id, "terminal": "normal", "ended_at": run["ended_at"],
               "closing": run["closing"], "persisted": persisted,
               "record": record_rel, "commit": commit_result,
               "post_commit_hooks": _hooks,
               "children_recovery": children,
               "records": outcome.get("records"), "committed": outcome.get("committed"),
               "missing_records": outcome.get("missing_records"),
               "missing_files": outcome.get("missing_files"),
               "uncovered": outcome.get("uncovered"),
               "content_problems": outcome.get("content_problems"),
               "index_conflicts": outcome.get("index_conflicts"),
               "satisfied_in_head": outcome.get("satisfied_in_head"),
               "dropped": outcome.get("dropped"),
               "pending_task_records": _pending_children,
               "definition_source": outcome.get("definition_source"),
               "definition_source_drifted": outcome.get("definition_source_drifted"),
               "record_scope_evidence": outcome.get("record_scope_evidence"),
               "note": "任务 finish 由人实际调用；实例结束入口不代调"})


def _grant_subjects(decisions):
    """本次提交授权覆盖的路径清单（按 subject 逐条展开，去重排序）。

    写进 `closing.commit_grants`：提交失败后的重入是**原授权的固定步骤**，不需要人再
    交一次决定文件（与任务归档把授权写在记录里同口径，机制稿 §5.3）。
    """
    subjects = []
    for item in decisions or []:
        if not isinstance(item, dict):
            continue
        if not decisions_mod.accepts("commit_grant", item.get("choice")):
            continue
        for path in _grant_paths(item.get("subject")):
            if path and path not in subjects:
                subjects.append(path)
    return sorted(subjects)


def record_group_commit_digest(paths):
    """`run finish --draft` 的 commit 条目摘要（记录组路径集合的规范摘要）。"""
    ordered = sorted({str(item) for item in paths or [] if item})
    return "sha256:" + records.sha256_hex(
        json.dumps(ordered, ensure_ascii=False).encode("utf-8"))


def _record_group_decisions(ctx, run, run_id, decisions, op):
    """`--decision` 是**实例记录组**通道：每条显式决定都必须对本次结案有明确解释。

    合法的两类条目：

    - `choice=commit`：只覆盖本次实例记录组的路径（记录 + 定义快照 + 已落盘产物），
      摘要必须是 `run:<本实例>` 或该路径集合的规范摘要；
    - `choice=finish|完成|pass`：结案主决定，必须绑定本实例（`subject` 点名实例 id，
      或 `object_digest=run:<本实例 id>`）。

    其他条目（另一个任务的放弃决定、指向其他实例的摘要、子任务业务文件授权、带 `task`
    字段的任务决定）一律拒绝：它们不是本次结案的授权依据，也不能被当成有效
    `closing.decision` 保存。子任务业务文件的提交授权只走 `plan[].decision_ref`。
    """
    if not decisions:
        return []
    group = record_group(ctx, run, run_id, op)
    allowed = set(group["wanted"]) | set(group["completeness"])
    run_ref = f"run:{run_id}"
    command = f"run {op} --run {run_id}"
    problems = []
    for index, item in enumerate(decisions):
        where = f"decision[{index}]"
        if not isinstance(item, dict):
            problems.append({"entry": where, "reason": "decision must be an object"})
            continue
        choice = str(item.get("choice") or "")
        if item.get("task") is not None:
            problems.append({
                "entry": where, "reason": "task decision is not applicable to the instance record group",
                "decision_task": item.get("task"), "choice": choice,
                "exits": ["实例记录组的 `--decision` 只能写 choice=commit/finish",
                          "子任务的放弃/保留决定写在计划条目的 decision_ref 里"],
            })
            continue
        if decisions_mod.accepts("commit_grant", choice):
            paths = _grant_paths(item.get("subject"))
            if not paths:
                problems.append({"entry": where,
                                 "reason": "commit decision has no subject paths"})
                continue
            applicable = [path for path in paths if path in allowed]
            if not applicable:
                problems.append({
                    "entry": where, "reason": "commit decision covers paths outside this run's record group",
                    "paths": sorted(paths), "record_group": sorted(allowed),
                    "exits": ["`--decision` 只授权实例记录组（记录/定义快照/产物）",
                              "子任务的业务文件提交授权写在 plan[].decision_ref 的 commit 条目里"],
                })
                continue
            digest = item.get("object_digest") or ""
            draft_paths = [path for path in allowed
                           if os.path.exists(join(ctx.root, path))]
            accepted = {run_ref, record_group_commit_digest(paths),
                        record_group_commit_digest(draft_paths)}
            if digest and digest not in accepted:
                problems.append({
                    "entry": where,
                    "reason": "commit decision digest does not match this run's record group",
                    "got": digest, "accepted": sorted(accepted),
                })
                continue
            # 记录组之外的路径（例如 `run finish --draft` 列出的定义源在 terminate 下不纳入）
            # 不是本次结案的授权面：它们不参与 `closing.commit_grants` 的逐路径核对。
            continue
        if decisions_mod.accepts("archive_finish", choice):
            digest = item.get("object_digest") or ""
            binds_run = decisions_mod.subject_binds(item.get("subject"), run_id)
            if digest and digest != run_ref:
                problems.append({
                    "entry": where,
                    "reason": "closing decision digest points at another object",
                    "got": digest, "expected": run_ref,
                })
                continue
            if not binds_run and digest != run_ref:
                problems.append({
                    "entry": where,
                    "reason": "closing decision does not bind this run",
                    "subject": item.get("subject"),
                    "exits": [f"用 `{command} --draft` 的 decision_draft（subject/object_digest 已预填）",
                              "不要用其他任务或其他实例的决定"],
                })
                continue
            continue
        problems.append({
            "entry": where,
            "reason": "decision is not applicable to this run's closing record group",
            "choice": choice,
            "accepted_choices": ["commit", "finish"],
            "exits": [f"`--decision` 只承载实例记录组授权：用 `{command} --draft` 取骨架",
                      "其他对象的放弃/保留决定不能当作本实例的结案决定"],
        })
    if problems:
        raise DefinitionError("WF_RECORD_INVALID",
                              {"reason": "instance record-group decision is not applicable",
                               "run": run_id, "op": op, "problems": problems,
                               "record_group": sorted(allowed)},
                              next_=("`--decision` 里有不属于本次结案的条目：按 problems 修正后重入；"
                                     "本次未写入任何记录"))
    return list(decisions)


def _grant_paths(subject):
    """commit 授权的 subject 路径：与任务归档共用 `tasks.subject_paths`。

    此前后者按 `[,;\\n\\s]+` 切词、这里只认数组/整串：一条 subject 写两条路径时
    实例结束会"看似授权、实际零覆盖"（2026-11-29 实测）。同一口径只留一处。
    """
    from . import tasks as tasks_mod

    return tasks_mod.subject_paths(subject)


def _terminate_decisions(entries, extra=None):
    """批量计划里的全部内联决定（含每条任务附带的提交授权）。

    `--decision` 的授权（`extra`）与它们同列：空计划时它是记录组提交授权的唯一来源。
    """
    found = []
    for entry in entries.values():
        found.extend(item for item in entry.get("decisions") or [] if isinstance(item, dict))
    found.extend(item for item in (extra or []) if isinstance(item, dict))
    return found


def _closing_conflict(run, entries):
    """在途结案只允许沿用**已记录的计划**（机制稿 §5.1、§7.4）。

    返回 None（无在途结案，或本次 task→处置映射与已记录的一致）或冲突 facts。
    不同计划必须停：两次 terminate 各自持锁时，一份写 keep、一份写 abandon 会得到
    "实例记录写 keep、任务已异常归档"的矛盾终态（2026-12-09 复核 P1）。同计划重入
    （中断续做）照常放行——计划身份相同即同一意图，不因 closing.at 不同而拒绝。
    异常终止的 `closing.plan` 是唯一计划身份；缺该字段的旧记录不按
    `task_dispositions`/`decision` 猜计划，交人核对后重新发起或修复。
    """
    if run.get("terminal"):
        return None
    closing = run.get("closing")
    if not isinstance(closing, dict) or not closing.get("mode"):
        return None
    if closing.get("mode") != "abnormal":
        return {"reason": "run is being closed by another entry",
                "closing_mode": closing.get("mode"), "closing_at": closing.get("at")}
    recorded_plan = closing.get("plan")
    if not isinstance(recorded_plan, dict):
        return {"reason": "abnormal closing record has no fixed plan identity",
                "closing_at": closing.get("at"),
                "run": run.get("id"),
                "exits": ["按 `wf inspect` 只读核对该实例记录与原始计划；"
                          "不按旧 `task_dispositions`/`decision` 猜计划",
                          "确需续做时由人确认原始计划并核对记录后重新发起/修复"],
                "next": ("异常终止记录缺少固定计划身份：按 `wf inspect` 核对后由人确认，"
                         "不按旧字段猜计划")}
    submitted_plan = _terminate_plan_identity(entries)
    if recorded_plan != submitted_plan:
        changed = sorted(
            task_id for task_id in set(recorded_plan) | set(submitted_plan)
            if recorded_plan.get(task_id) != submitted_plan.get(task_id))
        return {"reason": "run termination already in progress with a different plan",
                "closing_at": closing.get("at"),
                "recorded": recorded_plan, "submitted": submitted_plan,
                "changed_tasks": changed,
                "exits": ["带原计划重入续做同一计划（已落地任务的处置与决定不得改写）",
                          "临时计划文件丢失时按记录里固定的计划续做："
                          "`run terminate --run <id>`（不新建/替换计划）"]}
    return None


def _terminate_entry_identity(entry):
    """终止计划条目的稳定身份：处置、决定、理由与逐路径去向（含内容身份）。"""
    entry = entry if isinstance(entry, dict) else {}
    decision = entry.get("decision") if isinstance(entry.get("decision"), dict) else None
    wip = entry.get("wip")
    return {
        "disposition": entry.get("disposition"),
        "reason": entry.get("reason"),
        "decision": decision,
        "wip": wip,
        "decision_digest": (records.plain_digest(decision) if decision is not None else None),
        "wip_digest": (records.plain_digest(wip) if wip is not None else None),
    }


def _terminate_plan_identity(entries):
    return {task_id: _terminate_entry_identity(entry)
            for task_id, entry in sorted((entries or {}).items())}


def _terminate_plan_from_closing(closing):
    """从已固定的 `closing.plan` 重建终止计划条目（临时计划文件丢失时的真实出口）。

    当前 schema 的首次结案固定整份计划身份；缺 `closing.plan` 的记录不是可重建
    材料，不按旧 `decision`/`task_dispositions` 猜计划，由调用方给预览/原计划出口。
    """
    if not isinstance(closing, dict) or closing.get("mode") != "abnormal":
        return None
    plan = closing.get("plan")
    if not isinstance(plan, dict) or not plan:
        return None
    entries = []
    for task_id, identity in sorted(plan.items()):
        if not isinstance(identity, dict):
            continue
        decision = identity.get("decision")
        if not isinstance(decision, dict):
            # plan 只保存摘要时，从 closing.decision 按任务重建会失去对象绑定；
            # 这种情况下不给猜测，由调用方报缺材料。
            return None
        entry = {"object": task_id, "decision_ref": decision,
                 "reason": identity.get("reason") or "resume"}
        if identity.get("wip") is not None:
            entry["disposition"] = identity.get("wip")
        entries.append(entry)
    return entries or None


def _terminate_task_unlanded(ctx, task_id):
    """该任务是否尚未产生不可逆业务副作用（允许在未落地部分显式新决定）。"""
    from . import tasks as tasks_mod

    try:
        task = tasks_mod.load_task(ctx.root, task_id)
    except Exception:      # noqa: BLE001 — 读不出时不放行新决定
        return False
    if not isinstance(task, dict):
        return False
    if task.get("status") == "archived" or task.get("terminal"):
        return False
    if isinstance(task.get("independent_resume"), dict):
        # 首次终止已应用“保留”处置（任务轴独立接续）：不得再被新计划改判为放弃。
        return False
    pending = tasks_mod._pending_operation(task)
    if pending is not None and pending.get("operation") == "task.abandon":
        plan = tasks_mod._task_commit_plan(task) or {}
        detail = tasks_mod._plan_landed_since_head_detail(
            ctx.root, plan, "changes", task_id, task=task)
        if detail.get("state") != "not_landed":
            return False
    return True


def _abnormal_closing_block(run):
    """`run finish` 不得覆盖在途异常终止（结案方式由首次结案决定，机制稿 §7.4）。

    返回 None 或冲突 facts。异常终止在锁外提交任务时，`run finish` 可能进入并想写正常终态；
    那会把"部分任务已异常归档"的实例标成正常完成。续做方向由已记录的 closing.mode 决定。
    """
    if run.get("terminal"):
        return None
    closing = run.get("closing")
    if not isinstance(closing, dict) or closing.get("mode") != "abnormal":
        return None
    return {"reason": "run is being closed by run terminate",
            "closing_mode": "abnormal", "closing_at": closing.get("at"),
            "exits": ["用 run terminate 续做这次结案（同一计划）",
                      "不要用 run finish 覆盖在途异常终止"]}


def _reload_terminate_run(ctx, run_id, closing_at, action_id):
    """回锁后按落盘事实继续（机制稿 §4.1、§5.2）：这次结案被改写/接管时停下。

    `_apply_abandon` 会在锁外提交；期间另一调用可能已写掉 `closing`/`action`。
    回锁后只认自己写下的 (closing.at, action.id)，不拿锁外旧内存写实例终态。
    """
    fresh = load_run(ctx.root, run_id)
    if not isinstance(fresh, dict):
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "run record missing", "run": run_id})
    closing = fresh.get("closing") if isinstance(fresh.get("closing"), dict) else {}
    action = fresh.get("action") if isinstance(fresh.get("action"), dict) else {}
    if closing.get("at") != closing_at or action.get("id") != action_id:
        raise DefinitionError(
            "WF_ACTION_INCOMPLETE",
            {"reason": "run termination was taken over or rewritten by another invocation",
             "run": run_id,
             "expected": {"closing_at": closing_at, "action_id": action_id},
             "current": {"closing_at": closing.get("at"), "action_id": action.get("id")},
             "exits": ["按当前 closing/action 事实重入 run terminate（同一计划）",
                       "不要用锁外旧内存写实例终态"]},
            next_="另一调用已改写这次结案：按 facts.current 续做，不覆盖它的终态")
    return fresh


def _record_stop_request(ctx, run_id, plan_path, holder):
    """把停止请求记进**本对象侧车**（机制稿 §7.4 的只读接收 + §4.4 的侧车窄例外）。

    侧车按会话隔离、可丢弃、不参与任何门禁；因此这里记的是"某人请求过停止"，
    **不是**终止事实。写失败只降级为可见提示（侧车不是判定字段）。
    """
    from . import session as session_mod

    key = ctx.key()
    request = {"run": run_id, "run_id": run_id, "at": records.now_str(), "plan": plan_path,
               "session_key": key, "blocked_by": holder,
               "note": "只读接收：未执行任何项目写入；恢复写入范围后重入 run terminate 执行"}
    merged = session_mod.update_runtime(ctx.root, key, stop_request=request)
    return dict(request, sidecar_written=bool(merged),
                sidecar=os.path.relpath(session_mod.runtime_path(ctx.root, key),
                                        str(ctx.root)).replace(os.sep, "/"))


def rework_mapping_pending(root, run):
    """同一实例返工已写 T 侧但实例 sequence/cursor 映射尚未落盘的事实列表。"""
    from . import tasks as tasks_mod

    if not isinstance(run, dict) or run.get("terminal"):
        return []
    recorded = {str(entry.get("task_id"))
                for entry in (run.get("sequence_changes") or [])
                if isinstance(entry, dict) and entry.get("task_id")}
    pending = []
    seen = set()
    for mapping in (run.get("task_map") or {}).values():
        task_id = (mapping or {}).get("task_id") if isinstance(mapping, dict) else None
        if not task_id or task_id in seen:
            continue
        seen.add(task_id)
        task = tasks_mod.load_task(root, task_id)
        if not isinstance(task, dict) or not task.get("suspended"):
            continue
    return pending


def _run_disposable_tasks(ctx, run):
    """实例终止要处置的任务集合（唯一判据）：步骤任务 ∪ 未归档的受控返工 R。

    R 登记在 `sequence_changes` 而不是 `task_map`：只枚举 task_map 会让"返工进行中"的实例
    既漏列 R、又把 R 的计划条目判成"实例外任务"，等于没有合法终止路径（八轮审查 b-1）。
    返回 `[{task, step_id, source, archived}]`，`source` 取 `step|rework`。
    """
    from . import tasks as tasks_mod

    found = []
    for step_id, mapping in sorted((run.get("task_map") or {}).items()):
        task_id = (mapping or {}).get("task_id")
        if not task_id:
            continue
        # 读不出的记录保持 None：`or {}` 会把"记录不存在"折成"在途任务"，
        # 干净克隆里因此出现幽灵 in_flight 并错误宣称完成（0.0.79 复现的 J03）。
        record = tasks_mod.load_task(ctx.root, task_id)
        found.append({"task": task_id, "step_id": step_id, "source": "step",
                      "archived": (isinstance(record, dict)
                                   and record.get("status") == "archived"),
                      "record": record})
    known = {item["task"] for item in found}
    # 被替换的旧任务：`task_map` 已改指继任者，旧 id 只留在 `superseded_ids`。
    # 不枚举它，游标移走后的旧任务记录组对实例视图完全不可见（G02 的发现面）。
    for step_id, mapping in sorted((run.get("task_map") or {}).items()):
        for old_id in (mapping or {}).get("superseded_ids") or []:
            if not isinstance(old_id, str) or not old_id or old_id in known:
                continue
            record = tasks_mod.load_task(ctx.root, old_id)
            found.append({"task": old_id, "step_id": step_id, "source": "superseded",
                          "archived": (isinstance(record, dict)
                                       and record.get("status") == "archived"),
                          "record": record})
            known.add(old_id)
    for entry in (run.get("sequence_changes") or []):
        if not isinstance(entry, dict):
            continue
        task_id = entry.get("task_id")
        if not isinstance(task_id, str) or not task_id or task_id in known:
            continue
        record = tasks_mod.load_task(ctx.root, task_id)
        found.append({"task": task_id, "step_id": entry.get("step_id"), "source": "rework",
                      "archived": (isinstance(record, dict)
                                  and record.get("status") == "archived"),
                      "record": record, "resume_task": entry.get("resume_task")})
        known.add(task_id)
    # 被替换的返工旧任务（sequence_changes[].superseded_ids）：同样属于实例责任清单。
    for entry in (run.get("sequence_changes") or []):
        if not isinstance(entry, dict):
            continue
        for old_id in entry.get("superseded_ids") or []:
            if not isinstance(old_id, str) or not old_id or old_id in known:
                continue
            record = tasks_mod.load_task(ctx.root, old_id)
            found.append({"task": old_id, "step_id": entry.get("step_id"),
                          "source": "superseded",
                          "archived": (isinstance(record, dict)
                                       and record.get("status") == "archived"),
                          "record": record})
            known.add(old_id)
    return found


def pending_task_records(ctx, run):
    """实例下记录组未闭合的对象（只读投影；`status --run`/`gate --run`/`ready` 共用）。

    与完成判定读**同一个** `instance_settlement`：读取入口与执行入口不能就"实例是否已
    完整持久化"给出相反结论（0.0.78 复现的 H02/H03）。
    """
    return instance_settlement(ctx, run).get("pending_task_records") or []


def _record_file_digest(root, relative):
    """项目内文件的字节摘要（与 `records.file_digest` 同一口径）。"""
    path = join(str(root), relative) if relative else None
    if not path or not os.path.isfile(path):
        return None
    return records.file_digest(path)


def _head_file_digest(root, relative):
    """HEAD 里该路径的字节摘要（不存在/不可读返回 None）。"""
    import subprocess

    if not relative:
        return None
    done = subprocess.run(["git", "show", f"HEAD:{relative}"], cwd=str(root),
                          capture_output=True, check=False)
    if done.returncode != 0:
        return None
    return "sha256:" + records.sha256_hex(done.stdout)


def _head_content_id(root, relative, git):
    """HEAD 条目的 **git 内容身份**（`mode:blob`；不存在返回 None）。

    与 `tasks.delivery_blob_ids` 同一形态：mode 一起进身份，`chmod +x` 这类只改模式的变化
    也算不同内容。只读 HEAD 树，不看工作树与索引——结案要能在任何检出处复算。
    """
    from . import tasks as tasks_mod

    if not relative:
        return None
    head = git("rev-parse", "--verify", "HEAD^{commit}")
    if head.returncode != 0:
        return None
    entry = tasks_mod._tree_entries(str(root), (head.stdout or "").strip()).get(relative)
    if not entry:
        return None
    return f"{entry[0]}:{entry[1]}"


def _worktree_content_id(root, relative):
    """工作树当前内容的 **git 内容身份**（`mode:blob`；不存在 None；读不出 `unreadable`）。

    过滤器已应用，所以 `.gitattributes` 的 `text eol`/clean 规则不会造成假阳性：
    CRLF 检出与 LF blob 在"仓库内容"这一层是同一份内容。
    """
    from . import tasks as tasks_mod

    if not isinstance(relative, str) or not relative:
        return None
    if not os.path.lexists(join(str(root), relative)):
        return None
    return tasks_mod.delivery_blob_ids(root, [relative]).get(relative)


def _repo_form_digest(root, relative, git):
    """工作树内容在 Git 里的**仓库形态**字节摘要（过滤器已应用）。

    当前定义源和固定快照均用仓库形态摘要。记录组也通过此函数核对只有字节摘要的成员。
    """
    import subprocess

    content_id = _worktree_content_id(root, relative)
    if not isinstance(content_id, str) or content_id == "unreadable" or ":" not in content_id:
        return None
    blob = content_id.split(":", 1)[1]
    # 读操作（status / gate / run locate / finish --draft）不得把用户工作树内容写进
    # **项目** Git 对象库：暂存区之外的草稿不该因为一次查询变成仓库对象。旧实现用
    # `hash-object -w` 写项目对象库；现在只在对象已存在时直接读，否则把过滤后的对象
    # 写进**进程私有**的临时对象目录，读完即删。过滤语义仍由 git 自己算（CRLF/clean
    # filter 与随后 `git add` 的对象一致），所以内容身份结论不变。
    if subprocess.run(["git", "cat-file", "-e", blob], cwd=str(root),
                      capture_output=True, check=False).returncode == 0:
        done = subprocess.run(["git", "cat-file", "blob", blob], cwd=str(root),
                              capture_output=True, check=False)
        if done.returncode != 0:
            return None
        return "sha256:" + records.sha256_hex(done.stdout)
    import shutil
    import tempfile

    scratch = tempfile.mkdtemp(prefix="wf-readonly-objects-")
    try:
        env = dict(os.environ, GIT_OBJECT_DIRECTORY=scratch)
        # 项目自己的 alternate 对象库不参与这次写入；对象只落在临时目录。
        env.pop("GIT_ALTERNATE_OBJECT_DIRECTORIES", None)
        if subprocess.run(["git", "hash-object", "-w", "--", relative], cwd=str(root),
                          capture_output=True, check=False, env=env).returncode != 0:
            return None
        done = subprocess.run(["git", "cat-file", "blob", blob], cwd=str(root),
                              capture_output=True, check=False, env=env)
        if done.returncode != 0:
            return None
        return "sha256:" + records.sha256_hex(done.stdout)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _content_identity_digest(root, relative, expected=None, git=None):
    """该路径当前内容的**身份摘要**（读取侧唯一入口，与检出无关；读不出返回 None）。

    快路径：工作树原始字节就是 `expected`（LF 项目与未转换的检出，绝大多数情况），
    直接返回它，不为此起 git 子进程；否则返回**仓库形态**摘要（`hash-object` 后 blob 的
    字节摘要，过滤器已应用）。`expected` 为 None 时（Check 锚点等只需要一个稳定摘要的
    读者）也按仓库形态取，保证同一份内容在不同检出处摘要相同。

    **快照/定义内容的身份是仓库内容**（`definition.digest` 记的就是规范化后的字节），
    工作树字节只是它在某个检出处的表示——`.gitattributes` 的 `text eol=crlf` 与
    `core.autocrlf` 会让同一份内容在不同检出里读到不同字节；读取侧若拿工作树字节直接
    比较，同一个 HEAD 就会在不同检出处给出相反结论（复核：eol 克隆里 `complete=true`
    而 `all_steps_settled=false`，`run locate` 误报 `definition_drift`）。仓库形态算不出时
    退回原始字节（不是"折成满足"：调用方仍拿它与期望值比较）。
    """
    import subprocess

    if not relative:
        return None
    absolute = join(str(root), relative)
    if not os.path.isfile(absolute):
        return None
    raw = records.file_digest(absolute)
    if expected is not None and raw == expected:
        return raw
    runner = git or (lambda *args: subprocess.run(
        ["git", "-c", "core.quotePath=false", *args], cwd=str(root),
        capture_output=True, text=True, check=False))
    repo = _repo_form_digest(root, relative, runner)
    return repo if repo is not None else raw


def _content_matches_record(root, relative, expected, git=None):
    """该路径当前内容是否就是记录摘要那一份（读取侧唯一判据，与检出无关）。"""
    return _content_identity_digest(root, relative, expected, git) == expected


def _recorded_content_identities(ctx, run, run_id, paths):
    """记录组里每项内容的**记录身份**：`{path: {kind, digest, blob, step, output}}`。

    两种身份：
    - `digest`：原始字节摘要。固定定义快照与用户定义源按 `definition.digest`；实例产物按
      步骤记录里落下的 `digest`（Check/推进核过的那份字节）。
    - `blob`：实例产物的 **git 内容身份**（`mode:blob`，推进时落盘）。换行/clean 过滤器
      让它与工作树字节不同，而结案必须能用 Git 内容自证；`step_artifact` 缺 `blob`
      按记录不完整处理，不按 `digest` 回退。

    实例记录本身由本模块生成，不在此列。摘要缺失时保留 `None`：那是"读不出的事实"，
    由调用方决定阻断还是不受理，不在这里折成"没有要求"（原则 F）。
    """
    record_rel = f"{RUNS_REL}/{run_id}.json"
    definition = run.get("definition") or {}
    definition_digest = definition.get("digest")
    snapshot_rel = definition.get("snapshot_path")
    source_rel = definition_source_rel(ctx, run)
    wanted = {str(item) for item in paths or [] if item}
    found = {}
    if snapshot_rel and snapshot_rel in wanted:
        found[snapshot_rel] = {"kind": "definition_snapshot", "digest": definition_digest,
                               "blob": None}
    if source_rel and source_rel in wanted:
        found[source_rel] = {"kind": "definition_source", "digest": definition_digest,
                             "blob": None}
    for step_id, result in (run.get("step_results") or {}).items():
        if not isinstance(result, dict):
            continue
        for item in result.get("outputs") or []:
            if not isinstance(item, dict) or item.get("kind") != "step_artifact":
                continue
            path = item.get("path")
            if not isinstance(path, str) or path not in wanted or path in found:
                continue
            found[path] = {"kind": "step_artifact", "digest": item.get("digest"),
                           "blob": item.get("git_blob"),
                           "step": step_id, "output": item.get("id")}
    found.pop(record_rel, None)
    return found


def _content_identity_problems(ctx, run, run_id, paths, git):
    """记录组里**内容身份不成立**的条目（先于任何 Git 副作用计算，唯一判据）。

    记录身份只有两种成立方式：
    1. Git 仓库内容（HEAD 条目）就是记录身份那一份——已满足，不必再提交；
    2. 工作树当前内容的**仓库形态**就是记录身份那一份——本次可以按它提交。
    两者都不成立即阻断：既不把改过的字节当成记录组成员提交，也不因为"HEAD 里已经有这个
    路径"就当成已满足。C 判定只看 HEAD（Git 内容），**不看工作树字节**——否则同一 HEAD
    会随检出的换行转换给出不同结论（复核缺陷 2）。

    `reason` 分三类，出口不同：缺内容；内容与记录摘要不符；**记录身份无法用 Git 内容表示**
    （`step_artifact` 缺 `git_blob`，或记录摘要无法对应 Git 内容——这类记录只能 `inspect`
    核对后由人 `run terminate` 接管，恢复工作树字节也补不回来）。
    """
    identities = _recorded_content_identities(ctx, run, run_id, paths)
    problems = []
    for relative in sorted(identities):
        identity = identities[relative]
        recorded_digest = identity.get("digest")
        recorded_blob = identity.get("blob")
        kind = identity.get("kind")
        head_id = _head_content_id(ctx.root, relative, git)
        worktree_id = _worktree_content_id(ctx.root, relative)
        head_digest = None
        current = None
        if recorded_blob:
            if head_id == recorded_blob or worktree_id == recorded_blob:
                continue
        elif kind != "step_artifact":
            head_digest = _head_file_digest(ctx.root, relative)
            current = _record_file_digest(ctx.root, relative)
            if recorded_digest and head_digest == recorded_digest:
                continue
            if recorded_digest and _repo_form_digest(ctx.root, relative, git) == recorded_digest:
                continue
        if head_digest is None:
            head_digest = _head_file_digest(ctx.root, relative)
        if current is None:
            current = _record_file_digest(ctx.root, relative)
        entry = {"path": relative, "kind": identity.get("kind"),
                 "recorded_digest": recorded_digest, "recorded_blob": recorded_blob,
                 "head_digest": head_digest, "head_id": head_id,
                 "current_digest": current, "worktree_id": worktree_id,
                 "step": identity.get("step"), "output": identity.get("output")}
        if kind == "step_artifact" and not recorded_blob:
            entry["reason"] = "step_artifact record is missing git_blob content identity"
        elif not recorded_digest and not recorded_blob:
            entry["reason"] = "no recorded content identity for this record group member"
        elif current is None and head_id is None:
            entry["reason"] = "content is neither in HEAD nor on disk"
        elif (not recorded_blob and head_id is not None and worktree_id == head_id):
            # 本检出对该路径**没有独立改动**（工作树的仓库形态 == HEAD 条目），而记录摘要仍
            # 不等于 HEAD 内容：这份摘要一定不是仓库形态，任何检出都无法由 Git 内容产出它。
            # 判据只看 HEAD 与工作树内容身份，所以在 LF 克隆与原 CRLF 检出里结论相同
            # （复核缺陷 5：此前只有"工作树字节 == 记录摘要"才归为不可证明，LF 克隆被误判成
            # 普通内容变化，接管因此被拒）。
            entry["reason"] = ("recorded digest is not the Git content identity: this checkout "
                               "has no independent change for the path, so the recorded digest "
                               "cannot be produced from Git content")
        elif recorded_digest and current == recorded_digest:
            entry["reason"] = ("recorded digest is not the Git content identity: the worktree "
                               "bytes match but the repository form differs (line-ending or "
                               "clean filter conversion)")
        else:
            entry["reason"] = "content does not match the recorded digest"
        problems.append(entry)
    return problems


def _content_in_head(ctx, relative, identity, git, spec):
    """该路径在 HEAD 里是否已经是**记录身份**那一份内容（唯一判据；只看 Git 内容）。

    没有记录身份时（实例记录本身、以及历史记录里没有摘要的成员）退回 `_head_satisfied`
    的"HEAD 与工作树同字节"。

    有记录身份时按 Git 内容身份判定，**不看工作树字节**：同一 HEAD 在任何检出处（LF/CRLF、
    干净克隆、另一台机器）都必须给出同一结论。`.gitattributes`/`core.autocrlf` 造成的
    工作树差异由"仓库形态"这一层吸收，不靠"工作树字节看起来对"来放行。
    """
    from . import tasks as tasks_mod

    if not relative:
        return False
    if not identity:
        return tasks_mod._head_satisfied(ctx.root, relative, git, spec)
    if identity.get("kind") == "step_artifact" and not identity.get("blob"):
        return False
    recorded_blob = identity.get("blob")
    if recorded_blob:
        return _head_content_id(ctx.root, relative, git) == recorded_blob
    recorded_digest = identity.get("digest")
    if not recorded_digest:
        return False
    return _head_file_digest(ctx.root, relative) == recorded_digest


def _closing_object_snapshot(ctx, run):
    """实例结案时负责的对象集合（唯一快照，机制稿 §5.3「父子完成条件」）。

    记录的是**结案当时**的事实：对象、来源、是否已归档、归档记录的**项目相对路径**与
    字节摘要。实例的完成条件只覆盖这份快照里**已归档**的对象——结案之后任务轴上的独立业务
    （例如保留任务被 `task-resume` 后重新归档）不属于首次结案的责任（0.0.79 复现的 J06）。

    **路径语义**（原则 E）：`tasks.task_dir` 返回本机绝对目录，快照里必须换成项目相对路径。
    0.0.80 直接把绝对目录拼进 `record`，同一份记录在干净克隆里再也定位不到（复现的 K04）。
    摘要优先取 **HEAD blob 字节**（仓库内容身份）：已归档记录的 HEAD 就是它的持久化形态，
    用工作树字节会随之后的检出转换漂移；HEAD 里还没有时退回工作树字节，并在核对时区分。
    """
    from . import tasks as tasks_mod

    items = []
    for item in _run_disposable_tasks(ctx, run):
        task_id = item["task"]
        record = item.get("record")
        archived = bool(isinstance(record, dict) and record.get("status") == "archived")
        entry = {"task": task_id, "step_id": item.get("step_id"),
                 "source": item.get("source"),
                 "required_normal": item.get("source") == "step",
                 "archived": archived}
        if archived:
            directory = tasks_mod.task_dir(ctx.root, task_id)
            if directory:
                absolute = os.path.join(str(directory), "task.json")
                entry["record"] = _rel(ctx.root, absolute)
                entry["record_digest"] = (_head_file_digest(ctx.root, entry["record"])
                                          or _record_file_digest(ctx.root, entry["record"]))
        items.append(entry)
    return items


def _instance_objects(ctx, run):
    """实例负责的对象集合（结案快照优先；结案前按当前事实，终态缺快照不推断责任）。"""
    snapshot = (run.get("closing") or {}).get("objects")
    if isinstance(snapshot, list):
        return [dict(item) for item in snapshot
                if isinstance(item, dict) and item.get("task")]
    if run.get("terminal"):
        return []
    objects = []
    for item in _run_disposable_tasks(ctx, run):
        record = item.get("record")
        objects.append({"task": item["task"], "step_id": item.get("step_id"),
                        "source": item.get("source"),
                        "required_normal": item.get("source") == "step",
                        "archived": bool(item.get("archived")),
                        "archived_at": (record.get("archived_at")
                                        if isinstance(record, dict) else None),
                        "snapshot": False})
    return objects


def _closing_ref_problem(ctx, item):
    """结案快照里该对象的记录引用能否**独立核对**（唯一判据；无问题返回 None）。

    引用必须是项目相对路径、在 Git HEAD 里、且记录摘要等于 **HEAD 字节**摘要——只有这样
    换一个检出（干净克隆、另一台机器）也能按同一份快照核对。0.0.80 的 `closing.objects`
    写的是 `tasks.task_dir` 返回的本机绝对路径、摘要为 `null`，那份"完成"在别处不可证
    （复现的 K04/K05D）。当前 schema 的终态记录缺 `closing.objects` 时按记录缺口报告，
    结案入口按当前 schema 核对记录，不从残缺引用推断责任。
    """
    relative = item.get("record")
    digest = item.get("record_digest")
    hint = "run `wf inspect` to check the record by task identity"
    if not isinstance(relative, str) or not relative:
        return f"closing record reference missing ({hint})"
    if os.path.isabs(relative) or relative.startswith(".."):
        return (f"closing record reference is not project-relative: {relative} ({hint})")
    head_digest = _head_file_digest(ctx.root, relative)
    if head_digest is None:
        return f"closing record {relative} is not in Git HEAD ({hint})"
    if not isinstance(digest, str) or not digest.startswith("sha256:"):
        return f"closing record digest missing for {relative} ({hint})"
    if head_digest != digest:
        return (f"closing record {relative} does not match its recorded digest "
                f"({hint})")
    return None


def instance_settlement(ctx, run):
    """实例完整性的**唯一投影**（机制稿 §5.3「父子完成条件」、§7.4）。

    实例的完成条件不是"实例自己的 JSON 进了 HEAD"，而是三件事同时成立：

    1. 实例终态已落（`terminal` 非空）；
    2. 实例**自身记录组**已闭合（记录 + 定义快照在同一提交、动作已 done）；
    3. 每个**由它负责的已归档对象**的记录组已闭合——步骤任务、被替换的旧任务
       （`task_map.superseded_ids`）、受控返工（`sequence_changes`）。

    必须**正常**完成的只有当前步骤任务（`required_normal`）；被替换/返工的旧对象允许
    合法异常终态（放弃），但它们的记录同样必须入库。未归档对象列成 `in_flight` 事实：
    它们由任务轴（或终止计划）负责，不构成"记录未闭合"。

    `closing.objects` 快照存在时，责任边界取**结案当时**的事实：结案时仍在途的任务
    进入 `left_open`（历史引用，不是当前责任），结案时已归档的对象按记录摘要核对。
    读不出/缺失的记录是 `missing`（阻断完成，不得折成在途——0.0.79 复现的 J03）；
    结案后被独立改写的对象是 `unverifiable`（只给诊断入口）。
    """
    from . import tasks as tasks_mod

    run = run if isinstance(run, dict) else {}
    run_id = run.get("id")
    record_pending, record_reason = (True, "run record missing") if not run_id else \
        _run_record_pending(ctx, run, run_id)
    # 空列表是合法的“无对象”快照；只有缺 `closing.objects` 才是没有结案快照。
    snapshot_mode = isinstance((run.get("closing") or {}).get("objects"), list)
    objects, pending, unverifiable, missing, in_flight, left_open, violations = [], [], [], [], [], [], []
    for item in _instance_objects(ctx, run):
        task_id = item["task"]
        entry = {"task": task_id, "step_id": item.get("step_id"),
                 "source": item.get("source"),
                 "required_normal": bool(item.get("required_normal"))}
        if snapshot_mode and not item.get("archived"):
            record = tasks_mod.load_task(ctx.root, task_id)
            entry.update({"status": None, "terminal": None, "state": "left_open",
                          "settled": True, "pending_record": False,
                          "unverifiable": False, "resume": None,
                          "reason": "task was left in flight when the instance closed"})
            left_open.append(entry)
            objects.append(entry)
            continue
        record = tasks_mod.load_task(ctx.root, task_id)
        if not isinstance(record, dict):
            # 映射/快照里点名、却读不出记录：不能静默跳过，也不能当成在途任务。
            entry.update({"status": None, "terminal": None, "state": "missing",
                          "settled": False, "pending_record": False,
                          "unverifiable": False, "reason": "task record missing or unreadable",
                          "resume": None})
            missing.append(entry)
            objects.append(entry)
            continue
        entry.update({"status": record.get("status"), "terminal": record.get("terminal"),
                      "title": record.get("title")})
        if record.get("status") != "archived":
            if snapshot_mode:
                entry.update({"state": "unverifiable", "settled": False,
                              "pending_record": False, "unverifiable": True,
                              "reason": "task was re-opened after the instance closed",
                              "resume": None})
                unverifiable.append(entry)
                objects.append(entry)
                continue
            entry.update({"state": "in_flight", "settled": False, "pending_record": False,
                          "unverifiable": False, "resume": None})
            in_flight.append(entry)
            objects.append(entry)
            continue
        expected_digest = item.get("record_digest")
        if snapshot_mode and expected_digest:
            current_digest = _record_file_digest(ctx.root, item.get("record") or "")
            if current_digest != expected_digest:
                if _head_file_digest(ctx.root, item.get("record") or "") == expected_digest:
                    entry.update({"state": "settled", "settled": True,
                                  "pending_record": False, "unverifiable": False,
                                  "record": item.get("record"),
                                  "reason": "task changed after closing; closing bytes are in HEAD",
                                  "resume": None})
                    objects.append(entry)
                    continue
                entry.update({"state": "unverifiable", "settled": False,
                              "pending_record": False, "unverifiable": True,
                              "record": item.get("record"),
                              "reason": "task record changed after closing and the closing "
                                        "bytes are not in HEAD",
                              "resume": None})
                unverifiable.append(entry)
                objects.append(entry)
                continue
        try:
            settlement = tasks_mod.settlement_facts(ctx.root, record)
        except Exception as exc:      # noqa: BLE001 — 读不出的事实照实上报，不折成已完成
            settlement = {"settled": False, "pending_record": False, "unverifiable": True,
                          "state": "unverifiable", "reason": f"unreadable: {exc}"}
        entry.update({"state": settlement.get("state"),
                      "settled": bool(settlement.get("settled")),
                      "pending_record": bool(settlement.get("pending_record")),
                      "unverifiable": bool(settlement.get("unverifiable")),
                      "violation": settlement.get("violation"),
                      "problem": settlement.get("problem"),
                      "extra": list(settlement.get("extra") or []),
                      "record_scope_evidence": settlement.get("record_scope_evidence"),
                      "record": settlement.get("record"),
                      "reason": settlement.get("problem") or settlement.get("reason"),
                      "resume": settlement.get("resume")})
        objects.append(entry)
        if entry.get("violation"):
            violations.append(entry)
            continue
        if entry["settled"]:
            # 结案快照里的**引用**也要能独立核对：任务记录本身入库不等于"这份快照可证"。
            # 0.0.80 的绝对 record / 空摘要让"已完成"在别的检出里无法复算（复现的 K05D）。
            ref_problem = _closing_ref_problem(ctx, item) if snapshot_mode else None
            if ref_problem:
                entry.update({"state": "unverifiable", "settled": False,
                              "pending_record": False, "unverifiable": True,
                              "reason": ref_problem, "resume": None})
                unverifiable.append(entry)
            continue
        if entry["unverifiable"]:
            unverifiable.append(entry)
        else:
            pending.append(entry)
    # 自身记录组为什么没闭合：缺件与"身份不可能成立"分开。读取入口（`status --run`/`ready`/
    # `gate --run`）与执行入口必须给**同一条**出口，否则回执让去 `run terminate` 接管、
    # 读取入口又让回去补授权（复核缺陷 2 的循环）。
    record_missing, record_unprovable = ([], [])
    record_scope_problem = None
    record_scope_evidence = None
    if run.get("terminal") and record_reason != protocol_mod.MISSING_FINAL_RUN_GROUP:
        def _evidence_git(*args):
            return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                                  cwd=str(ctx.root), capture_output=True, text=True, check=False)
        _evidence = _record_scope_evidence(ctx, run, run_id, _evidence_git)
        if _evidence.get("state") == "violation":
            record_scope_evidence = _evidence
            record_scope_problem = "closing commit changed paths outside its authorized set"
        if record_pending:
            _op = "terminate" if (run.get("closing") or {}).get("mode") == "abnormal" else "finish"
            record_missing, record_unprovable = _record_group_gap(ctx, run, run_id, _op)
    closing_objects_missing = bool(run.get("terminal") and not snapshot_mode)
    complete = bool(run.get("terminal")) and not record_pending \
        and not record_scope_problem \
        and not pending and not unverifiable and not missing and not violations \
        and not closing_objects_missing
    return {
        "run": run_id,
        "record_missing": [item for item in record_missing if isinstance(item, str)],
        "record_unprovable": [str(item.get("path")) for item in record_unprovable
                              if isinstance(item, dict) and item.get("path")],
        "record_scope_problem": record_scope_problem,
        "record_scope_evidence": record_scope_evidence,
        "terminal": run.get("terminal"),
        "closing_mode": (run.get("closing") or {}).get("mode"),
        "action_state": (run.get("action") or {}).get("state"),
        "record_pending": bool(record_pending),
        "record_reason": record_reason,
        "objects": objects,
        "pending": pending,
        "unverifiable": unverifiable,
        "missing": missing,
        "in_flight": in_flight,
        "left_open": left_open,
        "violations": violations,
        "closing_objects_missing": closing_objects_missing,
        "pending_task_records": pending + unverifiable + missing + violations,
        "complete": complete,
    }


def _settlement_resume_command(settlement):
    """实例未闭合时的**可执行**续做入口（唯一措辞）。

    - 子对象记录组未闭合 → 该对象的原操作（`archive` / `task-abandon`）；
    - 只有缺失/不可核实的子记录 → 只读诊断 `wf inspect`（不得给伪造的续做命令）；
    - 实例自身记录组未闭合 → 同一条结案命令（`run finish` / `run terminate`）。
    """
    settlement = settlement or {}
    mode = settlement.get("closing_mode")
    op = {"normal": "finish", "abnormal": "terminate"}.get(mode)
    if settlement.get("record_reason") == protocol_mod.MISSING_FINAL_RUN_GROUP:
        return "wf inspect"
    if settlement.get("violations"):
        return "wf inspect"
    children = [item for item in (settlement.get("pending_task_records") or [])
                if isinstance(item, dict)]
    for child in children:
        child_resume = (child.get("resume") or {}).get("command")
        if child_resume:
            return child_resume
    if children:
        return "wf inspect"
    if (settlement.get("record_unprovable") or settlement.get("record_missing")) \
            and mode == "normal":
        # 记录身份不可能在 Git 里成立 / 记录组缺件：没有任何授权能补齐。正常结案的唯一
        # 真实出口是异常终止接管（接管由人发起，如实记为异常收尾）。
        return f"run terminate --run {settlement.get('run')}"
    if settlement.get("record_scope_problem"):
        return "wf inspect"
    if settlement.get("record_unprovable") or settlement.get("record_missing"):
        return "wf inspect"
    if op:
        return f"run {op} --run {settlement.get('run')}"
    return f"run finish --run {settlement.get('run')}"


def pending_record_runs(ctx):
    """记录组未闭合的**实例**（公开发现面，唯一实现）。

    与 `tasks.pending_record_tasks` 同一筛法：只看一个 git 事实（`.wf/workflow-runs/`
    下仍有未提交路径），再对候选算 `instance_settlement`。实例记录、定义快照或任一
    子任务记录未入库时，新会话都能从这里发现对象与续做入口（0.0.78 复现的 H04：
    终态实例的记录组此前对 `status`/`ready` 完全不可见）。
    """
    from . import scope as scope_mod

    import subprocess

    candidates = []
    try:
        dirty = scope_mod.uncommitted_paths(ctx.root)
    except Exception:      # noqa: BLE001 — 没有 git 或读不出工作区：不新增失败面
        dirty = []
    for path in dirty:
        parts = str(path).split("/")
        if len(parts) < 3 or parts[0] != ".wf" or parts[1] != "workflow-runs":
            continue
        name = parts[2]
        if name.endswith(".json"):
            candidates.append(name[:-5])
    # 已提交但**记录组不完整**的实例在干净工作区里没有未提交差异（0.0.79 产生的
    # "HEAD 已 done、快照缺失"就是这样：克隆里既不可发现、显式查询又说未持久化）。
    # 发现面因此同时扫描 HEAD 里的实例记录，再按同一 `instance_settlement` 判定。
    tree = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD", "--",
                           RUNS_REL], cwd=str(ctx.root), capture_output=True,
                          text=True, check=False)
    if tree.returncode == 0:
        for relative in (tree.stdout or "").splitlines():
            parts = relative.split("/")
            if len(parts) == 3 and parts[2].endswith(".json"):
                candidates.append(parts[2][:-5])
    dirty_ids = {str(path).split("/")[2][:-5] for path in dirty
                 if str(path).startswith(".wf/workflow-runs/")
                 and len(str(path).split("/")) >= 3
                 and str(path).split("/")[2].endswith(".json")}
    seen, found = set(), []
    for run_id in candidates:
        if not run_id or run_id in seen:
            continue
        seen.add(run_id)
        run = load_run(ctx.root, run_id)
        if not isinstance(run, dict):
            found.append({"run": run_id, "state": "unreadable",
                          "record": f"{RUNS_REL}/{run_id}.json",
                          "reason": "run record missing or unreadable"})
            continue
        if not run.get("terminal") and str(run_id) not in dirty_ids:
            # 在途且记录面干净：没有"记录待处理"可发现（待提交的子记录必然让工作区变脏；
            # 记录缺失的完整性诊断由显式 `status --run`/`inspect` 承担）。这避免了每个
            # 在途实例都做一次完整投影。
            continue
        try:
            settlement = instance_settlement(ctx, run)
        except Exception as exc:      # noqa: BLE001 — 读不出的事实照实上报
            found.append({"run": run_id, "state": "unreadable",
                          "record": f"{RUNS_REL}/{run_id}.json",
                          "reason": f"unreadable: {exc}"})
            continue
        if settlement["complete"]:
            continue
        terminal = settlement.get("terminal")
        children = settlement["pending_task_records"]
        if not terminal and not children:
            # 业务在途：实例记录本来就还没到提交点（正常在途对象，不是"记录待处理"）。
            # 把它列成待补交会让每个在途实例都变成恢复对象（H04 的"正常业务在途"面）。
            continue
        entry = {"run": run_id, "terminal": terminal,
                 "closing_mode": settlement.get("closing_mode"),
                 "in_flight": not terminal,
                 # 实例**自身**记录组未入库只对已落终态的实例成立：在途实例的记录尚未提交
                 # 是正常事实。
                 "record_pending": bool(terminal and settlement.get("record_pending")),
                 "pending_children": [item.get("task") for item in children],
                 "reason": settlement.get("record_reason") if terminal else None}
        if settlement.get("violations"):
            entry["state"] = "violation"
            entry["reason"] = ("a child task has a proven non-conforming record commit")
            entry["violations"] = [
                {"task": item.get("task"), "state": item.get("state"),
                 "commit_failure": item.get("commit_failure"),
                 "extra": item.get("extra") or []}
                for item in settlement.get("violations") or []]
            entry["resume"] = None
            found.append(entry)
            continue
        if (settlement.get("record_scope_problem")
                or settlement.get("record_reason") == protocol_mod.MISSING_FINAL_RUN_GROUP):
            entry["state"] = "unverifiable"
            entry["reason"] = settlement.get("record_scope_problem") or settlement.get("record_reason")
            entry["resume"] = None
            found.append(entry)
            continue
        if settlement["unverifiable"] or settlement["missing"]:
            entry["state"] = "unverifiable"
            entry["reason"] = (settlement.get("record_reason")
                               or "child task record cannot be verified")
            found.append(entry)
            continue
        entry["state"] = "pending"
        _op = {"normal": "finish", "abnormal": "terminate"}.get(
            settlement.get("closing_mode"), "finish")
        entry["resume"] = {"operation": f"run {_op}", "run": run_id,
                           "command": _settlement_resume_command(settlement)}
        found.append(entry)
    return found


def _resume_child_records(ctx, run, run_lock):
    """续做实例下**结案快照里已归档**任务的记录组（原操作的固定步骤，不重新决定）。

    返回 `(children, run_lock)`；每项 `{task, state, record, resume, error?, stage?}`。
    单项失败不阻断其余任务：父操作随后按"是否还有未闭合子记录"决定 persisted。
    结案时仍在途的任务（`left_open`）不在这里续做——那是任务轴自己的业务。
    记录缺失/不可核实只如实上报，不伪造续做命令（0.0.79 复现的 J03）。
    """
    from . import tasks as tasks_mod

    outcome = []
    for item in _instance_objects(ctx, run):
        task_id = item["task"]
        if not item.get("archived"):
            continue
        task = tasks_mod.load_task(ctx.root, task_id)
        if not isinstance(task, dict):
            outcome.append({"task": task_id, "state": "missing",
                            "record": item.get("record"),
                            "reason": "task record missing or unreadable",
                            "resume": None})
            continue
        if task.get("status") != "archived":
            outcome.append({"task": task_id, "state": "unverifiable",
                            "record": item.get("record"),
                            "reason": "task was re-opened after the instance closed",
                            "resume": None})
            continue
        try:
            settlement = tasks_mod.settlement_facts(ctx.root, task)
        except Exception as exc:      # noqa: BLE001
            outcome.append({"task": task_id, "state": "unverifiable",
                            "reason": f"unreadable: {exc}"})
            continue
        _clearance_pending = bool(settlement.get("clearance_pending"))
        if settlement.get("settled") or settlement.get("unverifiable"):
            outcome.append({"task": task_id, "state": settlement.get("state"),
                            "record": settlement.get("record"),
                            "reason": settlement.get("reason")})
            continue
        try:
            resumed, run_lock = tasks_mod.resume_archived_record_group(
                ctx, task_id, run_lock)
        except Exception as exc:      # noqa: BLE001 — 记录真实失败事实，继续处理其余任务
            _item = {"task": task_id, "state": "pending",
                     "record": settlement.get("record"),
                     "resume": settlement.get("resume"),
                     "error": f"{type(exc).__name__}: {exc}",
                     "stage": (getattr(exc, "facts", {}) or {}).get("stage")}
            if _clearance_pending:
                _item["clearance_pending"] = True
                _item["blocked"] = getattr(exc, "code", "WF_PERSISTENCE_FAILED")
                _item["blocked_facts"] = dict(getattr(exc, "facts", {}) or {})
            outcome.append(_item)
            continue
        _item = {"task": task_id,
                 "state": "settled" if resumed.get("persisted") else
                          ("unverifiable" if resumed.get("unverifiable") else "pending"),
                 "record": resumed.get("record"),
                 "resume": settlement.get("resume"),
                 "reason": resumed.get("reason")}
        if resumed.get("post_commit_hooks"):
            # 子记录续做里未补跑的真实 post-commit（HEAD 已前移）随该项透出，不静默丢掉。
            _item["post_commit_hooks"] = list(resumed.get("post_commit_hooks"))
        if resumed.get("blocked"):
            _item["blocked"] = resumed.get("blocked")
            _item["blocked_facts"] = resumed.get("blocked_facts")
            _item["reason"] = ((resumed.get("blocked_facts") or {}).get("reason")
                               or resumed.get("reason"))
        if _clearance_pending and not resumed.get("persisted"):
            _item["clearance_pending"] = True
        outcome.append(_item)
    return outcome, run_lock


def _post_commit_skipped_note(hooks):
    """本轮未补跑的真实 post-commit（HEAD 已前移）的出口文本；没有则空串。"""
    for entry in hooks or []:
        if isinstance(entry, dict) and entry.get("skipped"):
            text = str(entry.get("exit") or "")
            if text:
                return "；" + text
    return ""


def _clearance_pending_children(children):
    return [item for item in (children or [])
            if item.get("clearance_pending") and item.get("state") != "settled"]


def _raise_child_clearance_pending(run_id, children, stage):
    """子任务旧违规事实的关闭提交未完成：父结案不得先冻结旧子记录快照。"""
    if not children:
        return
    raise DefinitionError("WF_PERSISTENCE_FAILED", {
        "reason": "child task record violation clearance is not committed",
        "stage": stage, "run": run_id, "record_persisted": False, "persisted": False,
        "children": children,
        "exits": ["按 children 的 resume.command 修正项目提交条件后关闭旧违规事实",
                  "补齐后重入原结案命令核对；不需要重新决定"],
    }, next_="子任务违规关闭提交未完成：先按 children 的 resume 续做，再重入原结案命令")


def _terminate_preview(ctx, run_id):
    """异常终止的只读预览（机制稿 §7.4：逐个列出已生成任务、返工/继任者、未生成步骤、已有改动、外部依赖）。

    只读：不写任何记录。人据此填 `--plan`（每个已生成任务一条 `{object, decision_ref, reason}`）。
    """
    from . import codes, scope as scope_mod, tasks as tasks_mod

    run = load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise DefinitionError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    if run.get("terminal"):
        raise DefinitionError("WF_BINDING_MISMATCH",
                              {"reason": "run already ended", "terminal": run.get("terminal")})
    doc, _snapshot_bytes = fixed_snapshot(ctx, run)
    task_map = run.get("task_map") or {}
    tasks = []
    for item in _run_disposable_tasks(ctx, run):
        task_id = item["task"]
        task = tasks_mod.load_task(ctx.root, task_id)
        if not isinstance(task, dict):
            tasks.append({"step_id": item["step_id"], "task_id": task_id, "unknown": True,
                          "source": item["source"]})
            continue
        preview = tasks_mod._abandon_preview(ctx, task)
        uncommitted = preview.get("uncommitted") or []
        commit_contents = (tasks_mod.delivery_blob_ids(ctx.root, uncommitted)
                           if uncommitted else {})
        disposition_draft = tasks_mod.preview_delivery_draft(
            "task.abandon", task_id, commit_contents)
        tasks.append({"step_id": item["step_id"], "task_id": task_id, "source": item["source"],
                      "resume_task": item.get("resume_task"),
                      "status": task.get("status"), "terminal": task.get("terminal"),
                      "paused": bool(task.get("paused")), "suspended": bool(task.get("suspended")),
                      "uncommitted": uncommitted,
                      "commit_contents": commit_contents,
                      "disposition_draft": disposition_draft,
                      # 内联决定骨架：结构化 `task` 已预填，人只补 reason；subject 允许
                      # 自然语言，但不再作为唯一操作对象判据。
                      "decision_draft": {
                          "source": "TODO human:<来源>",
                          "at": records.now_str(),
                          "subject": f"放弃 {task_id}",
                          "task": task_id,
                          "object_digest": "",
                          "choice": "放弃",
                          "reason": "TODO（人填写：为什么放弃这一步）",
                      },
                      "shared_missing_references":
                          preview.get("shared_missing_references") or [],
                      "existing_commits": (preview.get("existing_commits") or [])[:5],
                      "downstream": preview.get("downstream") or [],
                      "unfinished_rework": preview.get("unfinished_rework") or []})
    generated = set(task_map)
    not_executed = [step["id"] for step in _ordered_steps(doc or {}) if step["id"] not in generated]
    from . import session as session_mod

    runtime = session_mod.load_runtime(ctx.root, ctx.key()) or {}
    mapping_pending = rework_mapping_pending(ctx.root, run)
    preview_next = (
        mapping_pending[0]["command"] if mapping_pending else
        "按本预览为每个已生成任务填一条 {object, decision_ref, reason} 后带 --plan 重入；"
        "decision_ref 用 facts.tasks[].decision_draft（结构化 task 已预填）；"
        "有未提交改动的任务需在决定里给 disposition（原样用 disposition_draft，"
        "内部的 contents/preview_digest 是预览内容身份，不要手改），否则会被拒且零写入")
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", step_id=(run.get("cursor") or {}).get("step_id")),
        next_=preview_next,
        facts={"run": run_id, "mode": "abnormal", "preview": True,
               "tasks": tasks, "not_executed_steps": not_executed,
               "rework_mapping_pending": mapping_pending,
               "rework_termination_rule": (
                   "返工父子同批处置：父任务放弃时其活动返工子任务也必须放弃；"
                   "父任务保留而放弃返工子任务允许，但父任务保持挂起，"
                   "后续需显式 `dep rm <父> --prereq <子>`、`task-reassess <父>`、"
                   "`task-resume <父>`，不自动删边"),
               "sequence_changes": run.get("sequence_changes") or [],
               "cursor": run.get("cursor"), "task_map": task_map,
               "external_dependencies": [{"step": step, "task": (mapping or {}).get("task_id")}
                                         for step, mapping in sorted(task_map.items())],
               # 上次写权不可核时记在本对象侧车的停止请求（机制稿 §7.4）；不是终止事实。
               # 只带本实例的请求：侧车不按实例分区，旧实例/已完成实例的请求会误导预览（R28 F4）。
               "pending_stop_request": ((runtime.get("stop_request") or {})
                                        if (runtime.get("stop_request") or {}).get("run_id") == run_id
                                        else None)})


def terminate(ctx, args):
    """`run terminate --run <id> --plan <path>`：实例异常终止 + 逐任务处置（机制稿 §7.4）。

    人的批量计划一次确认：每个已生成任务给一条 `{object, decision_ref, reason}`，
    `decision_ref` 是内联 `Decision`，其 `choice` 声明处置（`放弃/abandon` 或 `保留/keep`）。
    **先整批预检、再逐个应用**——任何一项不成立就零写入（含"放弃的任务还有未处置 WIP"）。
    放弃复用 `tasks._apply_abandon()`（与 `task-abandon` 同一实现）；保留写 `independent_resume`，
    执行中的先 `paused`；未生成的步骤记 `not_executed`，不建空壳任务。
    """
    from . import actions as actions_mod, cli, lock, session as session_mod, tasks as tasks_mod

    # 只读预览不写对象：身份歧义下仍可看（与 `run locate` 同口径）。
    run_id = _run_id_or_binding(ctx, args)
    from . import cli as cli_mod

    plan_path = args.value("--plan")
    # 记住首次读取的文件位置（绝对路径）：换会话/换工作目录续做时仍能找到原计划。
    if plan_path:
        plan_path = os.path.abspath(plan_path)
    preview_only = args.flag("--preview")
    if not run_id:
        raise DefinitionError("WF_USAGE_INVALID",
                              {"reason": "run terminate requires --run <id>",
                               "exits": ["补 `--run <id>`（对象由显式 --run 给出，不读持久绑定）",
                                         "或先 `wf status --short --run <id>` 核对实例游标"]})
    if preview_only:
        return _terminate_preview(ctx, run_id)
    # 计划只覆盖**已生成的任务**：实例刚建好、一步还没展开时，合法计划就是空数组
    # （此前空数组与"没有任务条目"同时被拒 → 新实例无路可终止，六轮审查 b-4）。
    plan = []
    plan_path_missing = False
    if plan_path:
        loaded = records.load_json(plan_path)
        if loaded is None:
            plan_path_missing = True
        else:
            plan = [loaded] if isinstance(loaded, dict) else loaded
            if not isinstance(plan, list):
                raise DefinitionError("WF_RECORD_INVALID",
                                      {"reason": "plan must be an array of {object, decision_ref, reason}"})
    # 机制稿 §7.4「…授权持久化、释放」：实例记录组的提交授权与 `run finish` 同形（`--decision`）。
    # 空计划的合法形态（实例一步未展开）没有任务条目可承载内联 `decision_ref`；缺该通道时
    # 记录组会永久停在 persist_pending，重入出口不可执行（2026-11-27 独立审查）。
    decision_path = args.value("--decision")
    extra_decisions = cli._load_decision(decision_path) if decision_path else []
    key = ctx.key()
    _completed = terminal_complete_result(ctx, run_id)
    if _completed is not None:
        return _completed
    with _run_scoped_lock(ctx, run_id, "run terminate") as run_lock:
        # 「已结束」是只读诊断（机制稿 §5.2 重入：整体后置成立即返回已完成），先于写权核对——
        # 写权记录已退役，同会话重入不得被旧诊断状态挡在诊断之外。
        _run_probe = load_run(ctx.root, run_id)
        if isinstance(_run_probe, dict) and _run_probe.get("terminal"):
            # 「已完成」只由**一个**投影回答：实例终态 + 自身记录组 + 每个子对象记录组。
            # 0.0.77 只看父记录，把子任务的未闭合记录留在工作区却报"已完成"（G01）。
            _settlement = instance_settlement(ctx, _run_probe)
            if _settlement["complete"]:
                return _terminal_resume_result(_run_probe, run_id, _settlement)
            if _settlement.get("violations"):
                raise DefinitionError(
                    "WF_PERSISTENCE_FAILED",
                    {"reason": "instance has a child task with a proven non-conforming record commit",
                     "run": run_id, "violations": _settlement.get("violations"),
                     "record_scope_problem": "child task record commit proven non-conforming",
                     "exits": ["按 `wf inspect` 只读核对关联任务记录与已证明的不合规提交",
                               "由人合法处置后重新核实；不得宣称实例完整完成，也不自动改写历史"]},
                    next_="关联任务有已证明不合规提交：按 `wf inspect` 核对并交人处置，实例未完整完成")
            if _settlement.get("record_scope_problem"):
                return _terminal_scope_block_result(_run_probe, run_id, _settlement, ctx)
            # 未闭合：继续走写路径（核对象后只续做原操作的固定步骤，不重做终止判定）。
        # 对象由显式 `--run` 给出；不是本实例时只读接收“停止请求”（机制稿 §7.4）。
        holder = {"kind": "session", "id": key,
                  "scope": {"object": {"kind": "run", "id": run_id}}}
        _object_ref = session_mod.object_ref(key) or {}
        if (_object_ref.get("kind") != "run"
                or _object_ref.get("id") != run_id):
            receipt = _record_stop_request(ctx, run_id, plan_path, holder)
            raise cli.CliError(
                "WF_STOP_REQUESTED",
                {"holder": holder, "stop_request": receipt,
                 "reason": "stop request received; no project write was performed"},
                next_=("停止请求已记在对象侧车（**未执行任何项目写入**）："
                       "由处理该实例的会话执行 run terminate；预览会把该请求带出来"))
        if not preview_only:
            object_ref = session_mod.object_ref(key) or {}
        if (object_ref.get("kind") != "run"
                or object_ref.get("id") != run_id):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "explicit object does not match this run",
                                   "binding": object_ref})
        run = load_run(ctx.root, run_id)
        _require_current_run_schema(run, run_id)
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing",
                                                           "run": run_id})
        _closing_stored = run.get("closing") if isinstance(run.get("closing"), dict) else None
        if plan_path_missing or (not plan_path and not run.get("terminal")
                                 and (_closing_stored or {}).get("mode") == "abnormal"
                                 and _run_disposable_tasks(ctx, run)):
            # 临时计划文件丢失/未给：已固定 closing 记录里有同一份计划，按记录续做，
            # 不再把不存在的绝对路径当成唯一材料。
            recovered = _terminate_plan_from_closing(_closing_stored)
            if recovered is None:
                raise DefinitionError("WF_PATH_INVALID", {
                    "reason": ("termination plan file is missing and the recorded closing "
                               "does not carry a reconstructable plan"),
                    "path": plan_path, "run": run_id,
                    "exits": ["按 `run terminate --run <id> --preview` 核对当前任务与已记录处置",
                              "由人补齐原计划文件后重入；记录里没有可重建的计划时不猜新计划"],
                }, next_="终止计划文件缺失且记录里没有可重建计划：按 preview 核对后补原计划材料")
            plan = recovered
            plan_path = None
        elif plan_path_missing:
            raise DefinitionError("WF_PATH_INVALID", {
                "reason": "plan file missing", "path": plan_path, "run": run_id,
                "exits": ["按 `run terminate --run <id> --preview` 重新生成计划材料后带 --plan 重入",
                          "已开始结案的实例：用 `run terminate --run <id>` 从记录续做同一计划"],
            }, next_="计划文件缺失：按 preview 重新生成计划，或对已开始结案的实例直接重入 run terminate")
        # `--decision` 只承载**父实例记录组**：错对象/错操作在写任何记录前拒绝。
        # 子任务的放弃处置与业务提交授权只走 `plan[].decision_ref`，两者作用域不合并。
        if extra_decisions:
            extra_decisions = _record_group_decisions(
                ctx, run, run_id, extra_decisions, "terminate")
        generated_now = [item["task"] for item in _run_disposable_tasks(ctx, run)]
        if not plan_path and generated_now and not run.get("terminal") and not plan:
            _closing_now = run.get("closing") if isinstance(run.get("closing"), dict) else None
            if _closing_now and _closing_now.get("mode") == "abnormal":
                _plan = ((run.get("action") or {}).get("inputs") or {}).get("plan")
                raise DefinitionError("WF_PATH_INVALID", {
                    "reason": "run terminate requires --plan when tasks were generated",
                    "generated": generated_now,
                    "closing_mode": "abnormal",
                    "plan": _plan,
                    "exits": [("带原 `--plan` 重入续做同一计划（不需要重新预览/重新决定）"
                               + (f"：`run terminate --run {run_id} --plan {shlex.quote(_plan)}`"
                                  if _plan else ""))],
                })
            raise DefinitionError("WF_PATH_INVALID",
                                  {"reason": "run terminate requires --plan when tasks were generated",
                                   "generated": generated_now,
                                   "exits": ["按 run terminate --preview 的清单逐任务给处置后带 --plan 重入"]})
        if run.get("terminal"):
            # `decision_ref` 与主路径同形：单个 Decision 或 Decision 数组（后者才带提交授权）。
            entries = {}
            for item in plan:
                if not isinstance(item, dict) or not isinstance(item.get("object"), str):
                    continue
                raw = item.get("decision_ref")
                entries[item["object"]] = {"decisions": [entry for entry in raw
                                                         if isinstance(entry, dict)] if isinstance(raw, list)
                                            else ([raw] if isinstance(raw, dict) else [])}
            # 重入只补固定提交步骤（父记录组 + 子对象记录组），判定留在锁内，
            # 提交由 `_pending_persist` 释放锁后执行。
            return _pending_persist(ctx, run, run_id,
                                    extra_decisions,
                                    "terminate", run_lock)
        # 快照在任何业务写入之前读一次：缺失/失配即零写入退出（不再留半写状态）
        doc, _snapshot_bytes = fixed_snapshot(ctx, run)

        # ① 计划归一与覆盖核对（未知任务/漏项/重复一律拒，零写入）
        entries, problems = {}, []
        for position, item in enumerate(plan):
            where = f"plan[{position}]"
            if not isinstance(item, dict):
                problems.append({"entry": where, "reason": "entry must be an object"})
                continue
            task_id = item.get("object")
            if not isinstance(task_id, str) or not task_id:
                problems.append({"entry": where, "reason": "object must be a task id"})
                continue
            if task_id in entries:
                problems.append({"entry": where, "reason": "duplicate task in plan", "task": task_id})
                continue
            # `decision_ref` 可以是单个 Decision，也可以是 Decision 数组：
            # 只接受一条处置决定（放弃/保留）；任务级 commit 授权条目已退役，多余条目在分流前拒绝。
            # 载体不同不降低人签契约：每条内联决定都走 cli._validate_decisions 的同一
            # 六字段 / source / at / reason / TODO / object_digest 形态校验。
            raw = item.get("decision_ref")
            if raw is None:
                problems.append({"entry": where,
                                 "reason": "decision_ref is required",
                                 "task": task_id})
                continue
            candidates = raw if isinstance(raw, list) else [raw]
            try:
                validated = cli._validate_decisions(candidates)
            except cli.CliError as exc:
                problems.append({"entry": where, "task": task_id,
                                 "reason": (exc.facts or {}).get("reason")
                                           or "decision_ref contains an invalid Decision",
                                 "errors": exc.facts or {}})
                continue
            primaries = [entry for entry in validated
                         if TERMINATE_DISPOSITIONS.get(str(entry.get("choice")))]
            if len(primaries) != 1:
                problems.append({"entry": where, "task": task_id,
                                 "reason": "decision_ref must contain exactly one disposition Decision "
                                           "whose choice is 放弃/abandon or 保留/keep",
                                 "choices": [entry.get("choice") for entry in validated]})
                continue
            decision = primaries[0]
            disposition = TERMINATE_DISPOSITIONS.get(str(decision.get("choice")))
            extra = [candidate for candidate in validated if candidate is not decision]
            if extra:
                # 子任务计划只承载放弃/保留决定；任务级 commit 授权条目已退役（2026-12-22），
                # 无论放弃还是保留分支都必须在分流前拒绝，不能静默忽略（复核：保留决定后
                # 附旧 commit 条目仍返回 WF_OK，掩盖了指令没有生效）。
                problems.append({
                    "entry": where, "task": task_id,
                    "reason": "only the disposition Decision is accepted; commit grant entries are retired",
                    "choices": [candidate.get("choice") for candidate in extra],
                    "exits": ["删除后续 commit 条目：子任务业务提交身份由 disposition 承载",
                              f"用 `run terminate --run {run_id} --preview` 的 "
                              "disposition_draft 原样填去向"],
                })
                continue
            # 内联决定必须带结构化 `task`（`--preview` 的 decision_draft 已预填）：计划条目的
            # `object` 与决定对象都必须等于当前任务；`subject` 只是人读线索，不参与对象判定。
            if not decisions_mod.decision_binds_task(decision, task_id):
                problems.append({
                    "entry": where, "task": task_id,
                    "reason": "inline decision does not bind this task through its structured `task`",
                    "decision_task": decision.get("task"),
                    "subject": decision.get("subject"),
                    "exits": [f"用 `run terminate --run {run_id} --preview` 的 decision_draft"
                              "（task 已预填）",
                              "`subject` 可自由表述；对象只由 `task` 判定"],
                })
                continue
            bound_problem = None
            for candidate in validated:
                declared = candidate.get("task")
                if declared is not None and str(declared) != str(task_id):
                    bound_problem = {
                        "entry": where, "task": task_id,
                        "reason": "inline decision is explicitly bound to another task",
                        "decision_task": declared,
                    }
                    break
            if bound_problem:
                problems.append(bound_problem)
                continue
            if not isinstance(item.get("reason"), str) or not item["reason"].strip():
                problems.append({"entry": where, "reason": "reason must be non-empty", "task": task_id})
                continue
            if disposition == "keep" and item.get("disposition") is not None:
                # 保留 = 任务脱离实例继续开发；文件去向属于后续任务操作（stop/归档），
                # 入口不能静默忽略（2026-12-22 复核）。
                problems.append({
                    "entry": where, "task": task_id,
                    "reason": "a kept task does not accept a file disposition",
                    "exits": ["保留任务：删除该条目的 disposition 后重入（文件去向由后续任务操作处理）",
                              "要处置当前文件：用 `stop --task <id>`，或改为放弃该任务（disposition 只适用于放弃）"],
                })
                continue
            entries[task_id] = {"decision": decision, "disposition": disposition,
                                "reason": item["reason"],
                                "wip": item.get("disposition"),
                                "decisions": validated}
        disposable = _run_disposable_tasks(ctx, run)
        mapping_pending = rework_mapping_pending(ctx.root, run)
        if mapping_pending:
            _mapping_cmd = mapping_pending[0]["command"]
            raise DefinitionError("WF_ACTION_INCOMPLETE", {
                "reason": "rework relation is registered but the instance mapping is not landed; "
                          "complete the original rework decision before run terminate",
                "run": run_id, "rework_mapping_pending": mapping_pending,
                "exits": [_mapping_cmd, mapping_pending[0].get("repreview"),
                          f"status --run {run_id}", f"status --task {mapping_pending[0]['task']}",
                          "inspect"]}, next_=_mapping_cmd)
        generated = sorted(item["task"] for item in disposable)
        missing = [item["task"] for item in disposable
                   if not item["archived"] and item["task"] not in entries]
        unknown = sorted(set(entries) - set(generated))
        if missing:
            problems.append({"reason": "every generated task needs a disposition", "missing": missing})
        if unknown:
            problems.append({"reason": "plan names tasks that are not part of this run",
                             "unknown": unknown, "generated": generated})
        if problems:
            raise DefinitionError("WF_RECORD_INVALID",
                                  {"reason": "termination plan is incomplete or invalid",
                                   "problems": problems},
                                  next_="按 problems 补齐计划后重入；本次未写入任何记录")

        # ①b 在途结案不得被另一份计划覆盖（机制稿 §5.1：未完成动作占有目标字段）
        conflict = _closing_conflict(run, entries)
        _redecision = None
        if conflict:
            _changed = list(conflict.get("changed_tasks") or [])
            if (_changed and conflict.get("recorded") is not None
                    and conflict.get("submitted") is not None
                    and all(_terminate_task_unlanded(ctx, task_id) for task_id in _changed)):
                # 未落地部分才允许显式新决定：记录原事实并单列本次新处置，不覆盖已落地部分。
                _redecision = conflict
            else:
                raise DefinitionError("WF_ACTION_INCOMPLETE", dict(conflict, run=run_id),
                                      next_=(conflict.get("next")
                                             or "按当前 closing 事实续做同一计划；不换处置覆盖在途结案"))

        # ② 整批预检：逐任务复用人签契约、去向/授权/内容身份与共享发现预检，全部在写
        #    `closing` 之前完成；任何一项不成立零写入（机制稿 §7.4「先校改动处置」）。
        preflight = []
        for task_id, entry in entries.items():
            task = tasks_mod.load_task(ctx.root, task_id)
            if not isinstance(task, dict):
                raise DefinitionError("WF_HISTORY_UNRESOLVED",
                                      {"reason": "task record missing", "task": task_id})
            _require_current_task_schema(task, task_id)
            if task.get("status") == "archived":
                # 中断后已归档的任务不再次放弃（机制稿 §7.4）
                preflight.append({"task": task_id, "status": "already_archived",
                                  "terminal": task.get("terminal")})
                continue
            if eligibility.task_record(task)["frozen"]:
                raise DefinitionError("WF_BINDING_MISMATCH", {
                    "reason": "task is archived or terminal; run terminate cannot write it",
                    "task": task_id, "run": run_id, "status": task.get("status"),
                    "terminal": task.get("terminal")})
            if entry["disposition"] == "abandon":
                try:
                    resolved = tasks_mod.abandon_operation_preflight(
                        ctx, task_id, task, entry["decisions"], entry["wip"],
                        preview_command=f"run terminate --run {run_id} --preview")
                except tasks_mod.TaskError as exc:
                    raise DefinitionError(
                        exc.code, dict(exc.facts or {}, task=task_id),
                        next_=exc.next or "按 facts 修正终止计划后重入；本次未写入任何记录")
                to_commit = list(resolved.get("commit_paths") or [])
                if resolved.get("changes_landed"):
                    to_commit = []
                missing_shared = tasks_mod.shared_structure_missing_references(
                    ctx, to_commit, task_id)
                if missing_shared:
                    raise DefinitionError("WF_RECORD_INVALID", {
                        "reason": "abandoned task commit would leave dangling shared knowledge structure references",
                        "task": task_id,
                        "missing_shared_references": missing_shared,
                        "shared_knowledge_index": tasks_mod.shared_knowledge_index(
                            ctx, task_id, to_commit),
                        "stage": "terminate.preflight",
                        "exits": [
                            "各自交付：由 AI 按实际 diff 拆分共享索引、移除对方在途规则的新增指针后重试",
                            "把该子任务的共享结构文件改为 retain 保留现场，或只提交引用完整的部分成果",
                            "或让所属任务先提交/归档该规则后重试",
                        ],
                    }, next_="实例终止前子任务共享索引引用未入库：按出口拆分索引或改为保留现场后重入")
                preflight.append({"task": task_id, "disposition": "abandon",
                                  "same_operation": bool(resolved.get("same_operation")),
                                  "changes_landed": bool(resolved.get("changes_landed"))})
        # ③ 固定关闭意图（closing.mode=abnormal）与动作
        action = actions_mod.new_action("run.terminate",
                                        actions_mod.owner_ref(
                                            "session", key,
                                            {"object": {"kind": "run", "id": run_id}}),
                                        int(run.get("revision", 0)),
                                        {"run": run_id, "mode": "abnormal",
                                         "tasks": sorted(entries),
                                         **({"plan": plan_path} if plan_path else {})},
                                        steps=["save_closing", "apply_tasks", "write_terminal",
                                               "persist_record"],
                                        head_before=actions_mod.head_of(ctx.root),
                                        targets=[{"kind": "run", "id": run_id}]
                                                + [{"kind": "task", "id": task_id}
                                                   for task_id in sorted(entries)])
        existing_closing = run.get("closing") if isinstance(run.get("closing"), dict) else None
        if existing_closing and existing_closing.get("mode") == "abnormal":
            # 同一计划续做（例如子任务提交失败后重试）：**保留首次固定的结案意图**——
            # close_token、commit_grants 范围限制、record_group 等不能被本次参数重建覆盖，
            # 否则显式限制会丢失、未授权路径被一并提交（2026-12-22 复核）。只有本次父通道
            # 明确追加的授权才扩大范围（union）。
            closing = dict(existing_closing)
            if extra_decisions:
                closing["commit_grants"] = sorted(
                    set(closing.get("commit_grants") or [])
                    | set(_grant_subjects(extra_decisions)))
                recorded = list(closing.get("record_group_decisions") or [])
                for item in extra_decisions:
                    if item not in recorded:
                        recorded.append(item)
                closing["record_group_decisions"] = recorded
            # 首次结案的决定、处置与计划固定不改写：同计划续做只补固定后置；
            # 计划不同已在 `_closing_conflict` 拒绝（已落地部分不得被新理由/新处置覆盖）。
            if _redecision is not None:
                # 仅未落地部分的新决定：原计划/原决定保留在 initial_* 与 redecisions，
                # 当前计划指向本次显式决定（单列处置，不篡改首次事实）。
                closing.setdefault("initial_plan", closing.get("plan"))
                closing.setdefault("initial_decision", closing.get("decision"))
                _history = list(closing.get("redecisions") or [])
                _history.append({
                    "at": records.now_str(),
                    "changed_tasks": list(_redecision.get("changed_tasks") or []),
                    "previous": _redecision.get("recorded"),
                    "new": _redecision.get("submitted"),
                })
                closing["redecisions"] = _history
                closing["decision"] = [entry["decision"] for entry in entries.values()]
                closing["task_dispositions"] = {task_id: entry["disposition"]
                                                for task_id, entry in entries.items()}
                closing["plan"] = _terminate_plan_identity(entries)
            else:
                closing.setdefault("decision", [entry["decision"] for entry in entries.values()])
                closing.setdefault("task_dispositions",
                                   {task_id: entry["disposition"]
                                    for task_id, entry in entries.items()})
                closing.setdefault("plan", _terminate_plan_identity(entries))
            run = dict(run, action=action, closing=closing)
        else:
            run = dict(run, action=action,
                       closing={"mode": "abnormal", "at": records.now_str(),
                                "close_token": "wfclose-" + uuid.uuid4().hex,
                                "decision": [entry["decision"] for entry in entries.values()],
                                # 父实例记录组只由**父通道**（`--decision`）或结案决定本身授权：
                                # 子任务的业务提交条目属于另一作用域，不能并入这里的完成条件。
                                "commit_grants": _grant_subjects(extra_decisions),
                                "record_group_decisions": list(extra_decisions),
                                "task_dispositions": {task_id: entry["disposition"]
                                                       for task_id, entry in entries.items()},
                                "plan": _terminate_plan_identity(entries),
                                "next_step": None})
        records.write_json(run_path(ctx.root, run_id), run)

        # ④ 逐 task 应用（放弃复用 `_apply_abandon`；保留写 independent_resume）
        applied = {}
        for task_id in sorted(entries):
            entry = entries[task_id]
            task = tasks_mod.load_task(ctx.root, task_id)
            _require_current_task_schema(task, task_id)
            if task.get("status") == "archived":
                applied[task_id] = {"disposition": entry["disposition"],
                                    "status": "already_archived", "terminal": task.get("terminal")}
                continue
            if entry["disposition"] == "abandon":
                path = tasks_mod.task_dir(ctx.root, task_id)
                pass_through = [entry["decision"]] + [item for item in entry["decisions"]
                                                       if item is not entry["decision"]]
                # `_apply_abandon` 的两处提交（WIP 去向、放弃记录组）经 `lock.outside` 在锁外执行：
                # 它释放本入口已取得的锁、提交、再把锁装回同一句柄（机制稿 §4.1）。
                closing_at = (run.get("closing") or {}).get("at")
                action_id = (run.get("action") or {}).get("id")
                payload, run_lock = tasks_mod._apply_abandon(
                    ctx, task_id, task, path, pass_through, entry["wip"], holder,
                    run_lock, preview_command=f"run terminate --run {run_id} --preview")
                # 锁外窗口里另一调用可能已改写这次结案：回锁后只认自己写下的 (closing.at, action.id)
                run = _reload_terminate_run(ctx, run_id, closing_at, action_id)
                if isinstance(payload, dict) and payload.get("code") not in (None, "WF_OK"):
                    # `_apply_abandon` 的软停（缺去向/缺授权）原样上抛；实例保持 closing 待决
                    run = dict(run, closing=dict(run["closing"],
                                                 pending={"task": task_id,
                                                          "code": payload.get("code"),
                                                          "facts": payload.get("facts")}))
                    records.write_json(run_path(ctx.root, run_id), run)
                    return payload
                applied[task_id] = {"disposition": "abandon", "terminal": "abnormal"}
            else:
                directory = tasks_mod.task_dir(ctx.root, task_id)
                task = dict(task,
                            independent_resume={"decision": entry["decision"],
                                                "termination_action": action["id"],
                                                "reason": entry["reason"]})
                if task.get("status") == "in_progress" and not task.get("paused"):
                    task["paused"] = True
                    task["pause_reason"] = {"reason": "instance terminated; task kept",
                                            "at": records.now_str(),
                                            "by": "run.terminate", "run": run_id}
                tasks_mod.save_task(ctx.root, directory, task)
                applied[task_id] = {"disposition": "keep", "paused": bool(task.get("paused"))}

        # ④b 子任务记录组：终止的完成条件包含每个已归档任务的记录真实后置条件。
        # 已归档任务在这里只续做原操作（放弃 → task-abandon；正常归档 → archive），
        # 不重复处置业务状态；失败项进入 children，由持久化声明如实反映。
        children, run_lock = _resume_child_records(ctx, run, run_lock)
        _raise_child_clearance_pending(
            run_id, _clearance_pending_children(children), "terminate.child_record")

        # ④c 结案责任快照：此刻的归档状态与记录摘要就是本实例负责的历史边界；
        # 结案之后任务轴上的独立业务（保留任务被恢复/重新归档）不再回写本实例。
        run = dict(run, closing=dict(run.get("closing") or {},
                                     objects=_closing_object_snapshot(ctx, run)))
        records.write_json(run_path(ctx.root, run_id), run)

        # ⑤ 未生成的步骤记 not_executed（不建空壳任务）；`doc` 来自 ③ 之前的单次读取
        step_results = dict(run.get("step_results") or {})
        for step in _ordered_steps(doc or {}):
            if step["id"] in (run.get("task_map") or {}):
                continue
            if step["id"] in step_results:
                continue
            step_results[step["id"]] = {"kind": "not_executed", "at": records.now_str()}
        # 终态先落盘：`persist_pending` 表达"目标已成立、固定提交步骤未完成"（机制稿 §5.1）
        run = dict(run, step_results=step_results, terminal="abnormal",
                   ended_at=records.now_str(),
                   action=dict(action, state="persist_pending", next_step="persist_record"))
        records.write_json(run_path(ctx.root, run_id), run)

    # ⑥ 固定提交步骤（锁外）：与 finish 共用同一实现——判定与终态写留在锁内，
    # 记录组提交（git 子进程，可能含 hook/签名）在锁外（机制稿 §4.1）。
    # 父记录组的授权只来自父通道：子任务业务提交条目不得改变父记录组的完成条件。
    outcome, run = _commit_run_records(
        ctx, run, run_id, extra_decisions, "terminate")
    settlement = instance_settlement(ctx, run)
    # 子记录是否闭合由**提交后**的事实回答：提交前收集的 `children` 只是"续做前"的快照，
    # 父记录提交期间真实 post-commit hook 可以改写子任务记录（V08 同类），用旧快照判
    # "子记录已闭合"就会把有缺口的实例报成 WF_OK。
    _left = settlement["pending_task_records"]
    if settlement.get("violations"):
        raise DefinitionError(
            "WF_PERSISTENCE_FAILED",
            {"reason": "instance termination has a child task with a proven non-conforming commit",
             "run": run_id, "violations": settlement.get("violations"),
             "exits": ["按 `wf inspect` 只读核对关联任务记录与已证明的不合规提交",
                       "由人合法处置后重新核实；不得把实例报告为完整结束"]},
            next_="关联任务有已证明不合规提交：按 `wf inspect` 核对并交人处置")
    commit_result = outcome["commit"]
    record_rel = outcome["record"]
    stale = [step for step in ("save_closing", "apply_tasks", "write_terminal")
             if not _terminate_step_done(ctx, run_id, step, entries)]
    persisted = bool(outcome["persisted"]) and not _left and not stale
    if not persisted:
        # 首次终止与 finish/续做共用同一完成判据：记录组未闭合（含提交前阻断）、子记录
        # 未入库或步骤后置缺失都不得报 WF_OK。
        _error = _record_group_incomplete_error(run_id, "terminate", outcome,
                                                children=_left, settlement=settlement)
        if stale:
            _error.facts["steps"] = stale
        raise _error
    # 完成判据用提交后的子记录事实；本轮实际执行的子记录恢复（含它跳过的 post-commit）
    # 同样要留在回执里，不能因为"子记录已闭合"就消失。
    _hooks = (list(outcome.get("post_commit_hooks") or [])
              + _children_post_commit_hooks(children))
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", action_id=run["action"]["id"],
                                 action_state=run["action"]["state"]),
        next_=("实例已异常终止并持久化：保留任务按 independent_resume 独立接续；"
               "**只报告退出完成与保留风险，不报告业务验收通过**"
               + _post_commit_skipped_note(_hooks)),
        facts={"run": run_id, "terminal": "abnormal", "ended_at": run["ended_at"],
               "closing": run["closing"], "applied": applied,
               "step_results": run["step_results"], "persisted": persisted,
               "record": record_rel, "commit": commit_result,
               "post_commit_hooks": _hooks,
               "children_recovery": children,
               "records": outcome.get("records"),
               "committed": outcome.get("committed"),
               "uncovered": outcome.get("uncovered"),
               "missing_files": outcome.get("missing_files"),
               "missing_records": outcome.get("missing_records"),
               "content_problems": outcome.get("content_problems"),
               "index_conflicts": outcome.get("index_conflicts"),
               "satisfied_in_head": outcome.get("satisfied_in_head"),
               "dropped": outcome.get("dropped"),
               "children": _left,
               },
    )


def _terminate_step_done(ctx, run_id, step, entries):
    from . import tasks as tasks_mod

    run = load_run(ctx.root, run_id) or {}
    if step == "save_closing":
        return (run.get("closing") or {}).get("mode") == "abnormal"
    if step == "apply_tasks":
        for task_id, entry in entries.items():
            task = tasks_mod.load_task(ctx.root, task_id)
            if not isinstance(task, dict):
                return False
            if entry["disposition"] == "abandon" and task.get("status") != "archived":
                return False
            if entry["disposition"] == "keep":
                if task.get("status") == "archived":
                    continue
                if not task.get("independent_resume"):
                    return False
        return True
    if step == "write_terminal":
        return run.get("terminal") == "abnormal" and bool(run.get("ended_at"))
    return False


def resume(ctx, args):
    """`run resume --run <id> [--decision <path>]`：解除**实例**暂停（机制稿 §2.2、§7.3）。

    做机制该做的事：核事实（显式对象键/确实处于暂停）、**清 `paused`**、**记录依据**
    （谁、何时、可选的决定引用）。

    2026-12-12（R7）：`run pause` 连带暂停的当前任务**默认随实例一并恢复**——同一次暂停不该
    逼人再下第二个决定。人单独 `task-pause` 的任务不受影响（判据是暂停来源 `pause_reason`）；
    `--keep-task-paused` 保留原两步语义。**不动 `cursor`**、**不推进**、不判断"是否该恢复"。

    `--decision` 是可选的：单纯解除不必写决定文件（恢复不属机制稿 §2 授权边界里的不可逆动作）；
    给了就存进 `resumed.decision`，并核 `subject` 含本实例 id 与**当前暂停时点**
    （拿上一次的决定来清这一次的暂停会被拒）。
    """
    from . import actions as actions_mod, cli, lock, session as session_mod

    run_id = _run_id_or_binding(ctx, args)
    decision_path = args.value("--decision")
    if not run_id:
        raise DefinitionError("WF_USAGE_INVALID",
                              {"reason": "run resume requires --run <id>",
                               "exits": ["补 `--run <id>`（对象由显式 --run 给出，不读持久绑定）",
                                         "或先 `wf status --short --run <id>` 核对实例游标"]})
    decisions = cli._load_decision(decision_path) if decision_path else []
    key = ctx.key()
    with _run_pause_resume_lock(ctx, run_id, "run resume"):
        object_ref = session_mod.object_ref(key) or {}
        if (object_ref.get("kind") != "run"
                or object_ref.get("id") != run_id):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "explicit object does not match this run",
                                   "binding": object_ref})
        run = load_run(ctx.root, run_id)
        _require_current_run_schema(run, run_id)
        if not isinstance(run, dict):
            raise DefinitionError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing",
                                                           "run": run_id})
        if run.get("terminal"):
            raise DefinitionError("WF_BINDING_MISMATCH",
                                  {"reason": "run already ended", "terminal": run.get("terminal")})
        paused_reason = run.get("paused_reason") or {}
        if not run.get("paused"):
            # 幂等分支同样执行连带恢复：`--keep-task-paused` 之后的一次普通 resume 仍能收尾。
            restored = (None if args.flag("--keep-task-paused")
                        else _resume_current_task(ctx, run, run_id))
            return codes.result("WF_OK", object={"id": run_id},
                                position_=codes.position(scope="run"),
                                next_="实例本不在暂停态（幂等，不写实例记录）",
                                facts={"run": run_id, "paused": False,
                                       "resumed": run.get("resumed"),
                                       "task_resumed": restored,
                                       "current_task_paused": _current_task_paused(ctx, run)})
        # 可选决定：给了就核「这份决定是不是针对**当前这次**暂停」
        decision = None
        if decisions:
            decision = decisions[0]
            subject = decision.get("subject")
            text = " ".join(str(item) for item in subject) if isinstance(subject, list) else str(subject or "")
            problems = []
            if run_id not in text:
                problems.append({"reason": "decision subject must name this run", "run": run_id})
            if paused_reason.get("at") and paused_reason["at"] not in text:
                problems.append({"reason": "decision must bind the pause it lifts (subject must "
                                           "contain paused_reason.at)", "paused_at": paused_reason.get("at")})
            if not str(decision.get("choice") or "").strip():
                problems.append({"reason": "decision requires a non-empty choice"})
            if problems:
                raise DefinitionError("WF_RECORD_INVALID",
                                      {"reason": "resume decision does not match the current pause",
                                       "problems": problems},
                                      next_="用针对本次暂停（含 paused_reason.at）的新决定重试，或不传 --decision")
        scope = {"object": {"kind": "run", "id": run_id}}
        action = actions_mod.new_action("run.resume",
                                        actions_mod.owner_ref("session", key, scope),
                                        int(run.get("revision", 0)),
                                        {"run": run_id, "paused_at": paused_reason.get("at"),
                                         "decision": bool(decision)},
                                        steps=list(RESUME_STEPS),
                                        head_before=actions_mod.head_of(ctx.root),
                                        targets=[{"kind": "run", "id": run_id},
                                                 {"kind": "step", "id": (run.get("cursor") or {}).get("step_id")}])
        run = dict(run, action=action)
        records.write_json(run_path(ctx.root, run_id), run)
        resumed = {"at": records.now_str(), "session_key": key,
                   "lifted_paused_at": paused_reason.get("at")}
        if decision is not None:
            resumed["decision"] = {"choice": decision.get("choice"),
                                   "subject": decision.get("subject"),
                                   "reason": decision.get("reason"),
                                   "source": decision.get("source"),
                                   "at": decision.get("at")}
        # `paused_reason` 留作历史（历史事实不抹）；`paused=false` 是权威
        task_resumed = (None if args.flag("--keep-task-paused")
                        else _resume_current_task(ctx, run, run_id))
        if task_resumed:
            resumed["task_resumed"] = task_resumed
        run = dict(run, paused=False, resumed=resumed,
                   action=actions_mod.complete(
                       action, summary="run.resume"))
        records.write_json(run_path(ctx.root, run_id), run)
    stale = [step for step in RESUME_STEPS if not _resume_step_done(ctx, run_id, step)]
    if stale:
        raise DefinitionError("WF_PERSISTENCE_FAILED",
                              {"reason": "run.resume step postcondition missing", "steps": stale},
                              next_=f"重入 `run resume --run {run_id}`（幂等）")
    if run["resumed"].get("task_resumed"):
        next_text = ("实例与当前任务都已解除暂停（暂停来源是本实例）；"
                     f"继续推进用 `run advance --run {run_id}`，从 cursor 走")
    else:
        next_text = ("实例已解除暂停。**当前任务仍是暂停态**：要不要恢复它另跑 "
                     f"`task-resume --task {(run.get('cursor') or {}).get('task_id')}`"
                     "（那是另一个决定；`run pause` 暂停的任务默认会随实例恢复，"
                     "这里保留暂停说明它是单独暂停的或用了 --keep-task-paused）；"
                     f"继续推进用 `run advance --run {run_id}`，从 cursor 走")
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=codes.position(scope="run", step_id=(run.get("cursor") or {}).get("step_id"),
                                 action_id=run["action"]["id"],
                                 action_state=run["action"]["state"]),
        next_=next_text,
        facts={"run": run_id, "paused": False, "resumed": run["resumed"],
               "cursor": run.get("cursor"),
               "task_resumed": run["resumed"].get("task_resumed"),
               "current_task_paused": _current_task_paused(ctx, run),
               },
    )


def _resume_current_task(ctx, run, run_id):
    """`run pause` 连带暂停的当前任务随实例一并恢复（R7，唯一实现）。

    判据是**暂停来源**：`pause_reason.by == "run.pause"` 且 `run == 本实例`。人单独
    `task-pause` 的任务（或其他来源）不动——那不是这次暂停的一部分。
    返回被恢复的任务 id，或 None（没有当前任务 / 未暂停 / 不是本实例暂停的）。
    """
    from . import tasks as tasks_mod

    task_id = (run.get("cursor") or {}).get("task_id")
    if not task_id:
        return None
    task = tasks_mod.load_task(ctx.root, task_id)
    _require_current_task_schema(task, task_id)
    if not isinstance(task, dict) or not task.get("paused") or _task_closed(task):
        return None
    reason = task.get("pause_reason") or {}
    if reason.get("by") != "run.pause" or reason.get("run") != run_id:
        return None
    directory = tasks_mod.task_dir(ctx.root, task_id)
    if not directory:
        return None
    updated = dict(task, paused=False,
                   resumed={"at": records.now_str(), "by": "run.resume", "run": run_id})
    tasks_mod.save_task(ctx.root, directory, updated)
    return task_id


def _resume_step_done(ctx, run_id, step):
    run = load_run(ctx.root, run_id) or {}
    if step == "clear_paused":
        return run.get("paused") is False
    if step == "record_resume":
        return bool((run.get("resumed") or {}).get("at"))
    return False


def _current_task_paused(ctx, run):
    """当前步骤的任务是否仍暂停（解除实例暂停**不会**动它）。"""
    from . import tasks as tasks_mod

    task_id = (run.get("cursor") or {}).get("task_id")
    if not task_id:
        return None
    record = tasks_mod.load_task(ctx.root, task_id)
    return None if record is None else bool(record.get("paused"))


def locate(ctx, args):
    """`run locate --run <id>`：只读定位（机制稿 §2.1 的显式对象定位）。"""
    from . import codes, tasks as tasks_mod

    run_id = _run_id_or_binding(ctx, args)
    if not run_id:
        raise DefinitionError("WF_USAGE_INVALID",
                              {"reason": "run locate requires --run <id>",
                               "exits": ["补 `--run <id>`（对象由显式 --run 给出，不读持久绑定）",
                                         "或先 `wf status --short --run <id>` 核对实例游标"]})
    run = load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise DefinitionError("WF_HISTORY_UNRESOLVED",
                              {"reason": "run record missing or unreadable", "run": run_id,
                               "exits": ["先核对 id：`wf ready` 列可推进对象、`status --run <id>` 核对实例游标；"
                                         "id 拼错按输入错误重跑",
                                         "记录确实存在过但不可读：保留原文，交人核对或走 repair"]})
    tasks = []
    for step_id, mapping in sorted((run.get("task_map") or {}).items()):
        task_id = (mapping or {}).get("task_id")
        record = tasks_mod.load_task(ctx.root, task_id) if task_id else None
        tasks.append({"step_id": step_id, "task_id": task_id,
                      "status": (record or {}).get("status"),
                      "phase": (record or {}).get("phase"),
                      "unknown": record is None})
    return codes.result("WF_OK", object={"id": run_id},
                        position_=codes.position(scope="run"),
                        next_="用 `status --run <id>` 看位置与下一步（本命令只作只读回读）",
                        facts={"run": {key: run.get(key) for key in
                                       ("id", "workflow_id", "terminal", "paused", "ended_at")},
                               "definition": run.get("definition"),
                               "definition_drift": definition_drift(ctx.root, run),
                               "cursor": run.get("cursor"),
                               "step_results": run.get("step_results") or {},
                               "task_map": run.get("task_map") or {},
                               "sequence_changes": run.get("sequence_changes") or [],
                               "tasks": tasks})


def load_definition(root, workflow_id):
    """定位并解析定义：返回 `(doc, problems, text, path)`（机制稿 §7.2 的唯一定义加载入口）。

    `doc` 为 None 表示**不可解析**（文件缺失/无标记/非 JSON），`problems` 给出结构问题；
    两者都为 None/空表示可解析且结构成立。只读：不写任何记录。
    """
    text, path = _definition_text(root, workflow_id or "")
    if text is None:
        return None, [_problem(0, "definition file missing",
                               expected=f"{USER_WORKFLOWS_REL}/{workflow_id}.md")], None, path
    doc, problems = parse_definition(text)
    return doc, problems, text, path
