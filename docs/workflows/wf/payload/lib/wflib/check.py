"""check.py — Check 固定五步与检查锚点（机制稿 §3.2、§3.5）。"""

from __future__ import annotations

import datetime
import hashlib
import os
import re
import shutil
import subprocess
import uuid

from . import config as config_mod, decisions as decisions_mod, fingerprint, paths as paths_mod, records, scope
from .paths import join


class CheckError(Exception):
    def __init__(self, code, facts=None):
        super().__init__(code)
        self.code = code
        self.facts = facts or {}


# --------------------------------------------------------------------------
# 检查对象与锚点
# --------------------------------------------------------------------------




def object_paths(ctx, task, classified=None):
    """本次 Check 对象的内容域：`scope.delivery_set()` 的路径集合（唯一口径）。"""
    return list(scope.delivery_set(ctx.root, task, classified=classified)["paths"])


def content_paths(ctx, task, classified=None):
    """内容指纹/锚点的路径域：交付集合 + 实例步骤产物 + 复用成果 + 外部内容路径。

    这些路径都是本次 Check 实际检验过的内容；不纳入内容指纹与锚点，之后同路径变化，
    归档仍会消费旧 Check。
    """
    from . import tasks as tasks_mod

    paths = set(object_paths(ctx, task, classified=classified))
    # 实例步骤产物：它们落在实例目录（控制记录），不进交付集合与提交面，但**它就是这一步
    # 验收过的内容**——所以必须纳入内容指纹：产物在 Check 之后被替换时，旧 Check 随之失效
    # （r3 后续审查 b.1）。
    from . import runs as runs_mod

    paths.update(runs_mod.task_step_artifact_paths(ctx, task))
    # 复用成果也是本次验收实际检验过的内容：必须纳入内容指纹/锚点，否则复用文件在
    # Check 之后变化时旧结论仍会被消费。
    reuse = (task.get("execution") or {}).get("reuse")
    if isinstance(reuse, dict):
        paths.update(str(item) for item in reuse.get("paths") or [] if str(item).strip())
    # 其他受控任务或未归属外部提交到本批准触碰面的路径：不进本任务提交面，但它是
    # 本次验收实际可观察的内容——必须进内容指纹/锚点，否则之后同路径再变，旧 Check
    # 仍会被消费（2026-12-11 复核）。
    paths.update(tasks_mod.external_content_paths(ctx, task))
    return sorted(paths)


def spec_versions(ctx, task, classified=None):
    """当前命中或策展的 spec（机制稿 §3.5）：新增的命中规则必须进入锚点输入。"""
    from . import spec as spec_mod
    from . import tasks as tasks_mod

    paths = set()
    for entry in task.get("curation") or []:
        if entry.get("released") or not entry.get("path"):
            continue
        paths.add(entry["path"])
    if classified is None:
        # 三轮三审 b6：锚点计算路径统一由 anchor_parts 一次分类后透传；
        # 独立调用面缺省自行分类（口径不变，只是不再在锚点内重复扫描）。
        classified = scope.classify_candidates(ctx.root, task, receipts=tasks_mod.task_receipts(ctx.root))
    candidates = sorted(set(classified["buckets"]["e"]) |
                        {item for item in (".wf/baseline.md", ".wf/project-config.json")
                         if os.path.exists(join(ctx.root, item))})
    # 批准触碰面本身也进候选：已提交的交付文件不在 uncommitted 里，但"新增命中规则
    # 必须让旧 Check 失效"是对本次范围的判断，规则与触碰面重叠即算命中。
    matched, _unparsed = spec_mod.match(
        ctx.root, sorted(set(candidates) | set(tasks_mod.approved_touch_paths(task) or [])))
    matched_paths = {entry["path"] for entry in matched}
    for entry in matched:
        paths.add(entry["path"])
    versions = []
    for path in sorted(paths):
        rule = spec_mod.rule_status(ctx.root, path, matched=(path in matched_paths),
                                    depends=True)
        # 规则实质摘要（机制稿 §8.3：check + active clauses）；纯文档规则没有结构化判据，
        # 其合法值就是 None。有效性状态与适用性一并进入锚点：元数据损坏、停用或不再适用
        # 都会改变锚点，旧 Check 不能被复用；只改标题/排版不改变这些字段。
        versions.append({"path": path, "digest": rule["digest"],
                         "state": rule["state"],
                         "applicable": bool(rule["applicable"])})
    return sorted(versions, key=lambda item: str(item["path"]).encode("utf-8"))


def assertions_digest(ctx, task):
    """断言面摘要（K3b）：验收项实质字段 + 被引用的验证定义 + 参与规则的实质摘要。

    只算实质字段（排版不计）：验收项 `statement`/`severity`/`verification_ids` 与 v42 的
    `verify.*` 字段；被引用的验证定义的 `invocation`/`cwd`/`input_refs`（命令或参数变了，
    标准的含义就变了）；每条参与 spec 规则的 `check` 与 active `clauses`。
    """
    from . import spec as spec_mod

    plan = task.get("plan") or {}
    acceptance = []
    for item in plan.get("acceptance") or []:
        if not isinstance(item, dict):
            continue
        verify = {key: item[key] for key in ("kind", "refs", "covers", "judged_by", "env") if key in item}
        entry = {"id": item.get("id"), "statement": item.get("statement"),
                 "severity": item.get("severity"),
                 "verification_ids": list(item.get("verification_ids") or [])}
        if verify:
            entry["verify"] = verify
        acceptance.append(entry)
    wanted = {vid for item in acceptance for vid in item["verification_ids"]}
    verifications = []
    for verification in plan.get("verifications") or []:
        if not isinstance(verification, dict) or verification.get("id") not in wanted:
            continue
        verifications.append({"id": verification.get("id"),
                              "invocation": verification.get("invocation"),
                              "cwd": verification.get("cwd"),
                              "input_refs": verification.get("input_refs")})
    rules = []
    for entry in spec_versions(ctx, task):
        rules.append({"path": entry["path"], "rule_digest": entry["digest"],
                      "state": entry.get("state"),
                      "applicable": entry.get("applicable")})
    return records.H("wf-assertions-v1",
                     {"acceptance": acceptance, "verifications": verifications, "rules": rules})


def object_content_digest(ctx, task):
    return fingerprint.content_digest(fingerprint.items(ctx.root, content_paths(ctx, task)))


def workflow_snapshot_digest(ctx, task):
    """属于实例的任务：定义快照是**本任务的规则输入**（设计稿 §4.2 内容指纹末句）。

    没有 `run_id` 的任务返回 None（该键对普通任务不适用，`current_anchor` 也不把它算缺项）。
    实例任务缺快照/记录不可读 → `WF_RECORD_INVALID`：仅有哈希而无可读快照不满足恢复
    （设计稿 §5.7），不能把它静默折成 None 让旧锚点继续有效。
    """
    run_id = task.get("run_id")
    if not run_id:
        # 受控返工 R 不写 run_id，但同属在途实例：锚点必须含该实例的快照（2026-11-28 人裁 §48）。
        try:
            from . import runs as runs_mod0
            from . import tasks as tasks_mod0

            for run, path in runs_mod0.iter_runs(ctx.root):
                if not isinstance(run, dict) or run.get("terminal") is not None:
                    continue
                candidate = str(run.get("id") or os.path.basename(path)[:-5])
                if tasks_mod0._task_in_run(task, task.get("id"), candidate, run, ctx.root):
                    run_id = candidate
                    break
        except Exception:
            run_id = None
    if not run_id:
        return None
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, run_id)
    definition = (run or {}).get("definition") or {}
    definition_digest = definition.get("digest")
    snapshot_rel = (definition.get("snapshot_path")
                    or f".wf/workflow-runs/{run_id}/definition.md")
    snapshot_path = join(ctx.root, snapshot_rel)
    snapshot_digest, cause, reason = records.file_digest_state(snapshot_path)
    if not cause:
        # 锚点用**仓库形态**的内容身份（与 `definition.digest` 同一语义）：换行转换会让
        # 同一份快照在不同检出里读到不同字节，锚点若按工作树字节算就会随检出变化
        # （复核：eol 克隆里同一份快照的 Check 锚点与原目录不同）。
        snapshot_digest = runs_mod._content_identity_digest(ctx.root, snapshot_rel,
                                                           definition_digest) or snapshot_digest
    if not isinstance(run, dict) or not definition_digest or cause:
        raise CheckError("WF_RECORD_INVALID",
                         {"reason": "run-bound task requires a readable definition snapshot",
                          "run": run_id, "definition_digest": definition_digest,
                          "snapshot": snapshot_rel,
                          "cause": cause, "detail": reason,
                          "exits": ["由 repair 核对实例记录与快照后恢复",
                                    "确认实例已终止：按设计稿 §5.9 处置该任务的归属后再重跑 Check"]})
    return records.H("wf-workflow-snapshot-v1", {"run": run_id,
                                                 "definition_digest": definition_digest,
                                                 "snapshot_digest": snapshot_digest})


def _instance_input_context(ctx, task):
    """实例输入上下文（唯一实现）：`from: input` 消费的 `run.inputs` 与定义声明类型。

    返回 `(run_inputs, input_types)`；`input_types` 为 `None` 表示"定义快照读不出来、
    无法判断声明面"（由实例记录/快照的诊断入口报出，这里不猜）。非实例任务返回空表。
    """
    run_id = (task or {}).get("run_id") if isinstance(task, dict) else None
    if not run_id:
        return {}, None
    from . import runs as runs_mod

    try:
        run = runs_mod.load_run(ctx.root, run_id) or {}
    except Exception:      # noqa: BLE001 — 只读投影失败不在这里判缺陷
        return {}, None
    run_inputs = run.get("inputs") or {}
    # `from: input` 的值可能是普通文本；只有定义声明为 path/artifact_ref 的才按
    # 路径读取，避免把“看起来像路径的文本”误纳入锚点。
    definition = run.get("definition") or {}
    snapshot_rel = (definition.get("snapshot_path")
                    or f".wf/workflow-runs/{run_id}/definition.md")
    try:
        with open(join(ctx.root, snapshot_rel), "r", encoding="utf-8") as handle:
            doc, _problems = runs_mod.parse_definition(handle.read())
    except (OSError, UnicodeError):
        doc = None
    if not isinstance(doc, dict):
        return run_inputs, None
    return run_inputs, {name: (spec or {}).get("type")
                        for name, spec in (doc.get("inputs") or {}).items()
                        if isinstance(spec, dict)}


def _ref_source_context(ctx, task):
    """`from: step` / `from: action` 的解析上下文（唯一实现）。

    两类引用都要落到**真实产物**上：定义侧核声明（对象存在、顺序、产物 id），实例侧核
    实际结果（步骤/动作结果 + 真实文件）。此前这两类引用被整体当作"由步骤契约负责"，
    于是不存在的步骤、自引用、不存在的产物都能通过批准并在 Check 之后照常归档
    （0.0.76 复现的 F02），真实文件的变化也不会让旧 Check 失效（F01）。

    读不出来（实例记录/快照不可用）时返回 `None`，由调用方按"无法核实"处理，不猜。
    """
    run_id = (task or {}).get("run_id") if isinstance(task, dict) else None
    if not run_id:
        return None
    from . import runs as runs_mod

    try:
        run = runs_mod.load_run(ctx.root, run_id) or {}
    except Exception:      # noqa: BLE001 — 只读投影失败按"无法核实"处理
        return None
    if not isinstance(run, dict):
        return None
    try:
        doc, _bytes = runs_mod.fixed_snapshot(ctx, run)
    except Exception:      # noqa: BLE001 — 快照不可读同样按"无法核实"
        doc = None
    task_id = task.get("id")
    current_step = next((sid for sid, mapping in (run.get("task_map") or {}).items()
                         if isinstance(mapping, dict) and mapping.get("task_id") == task_id), None)
    execution = (task or {}).get("execution") or {}
    return {"ctx": ctx, "task": task, "run": run, "doc": doc,
            "current_step": current_step,
            "step_results": run.get("step_results") or {},
            "instance_inputs": run.get("inputs") or {},
            "actions": [item for item in execution.get("actions") or []
                        if isinstance(item, dict) and isinstance(item.get("id"), str)]}


def _source_output_problem(code, reason, fix):
    return {"code": code, "reason": reason, "fix": fix}


def _resolve_step_ref(ref, entry, sources, *, phase):
    """`from: step`：声明面（对象/顺序/产物 id）与真实结果（产物路径）一起核。"""
    from . import runs as runs_mod

    step_id = ref.get("step")
    output_id = ref.get("output")
    if not isinstance(step_id, str) or not step_id.strip():
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID", "input_refs from=step needs a non-empty `step` id",
            '写成 {"from": "step", "step": "<前序步骤 id>", "output": "<产物 id>"}')
        return entry
    if not isinstance(output_id, str) or not output_id.strip():
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID", "input_refs from=step needs a non-empty `output` id",
            '写成 {"from": "step", "step": "<前序步骤 id>", "output": "<产物 id>"}')
        return entry
    doc = sources.get("doc")
    if not isinstance(doc, dict):
        entry["problem"] = _source_output_problem(
            "WF_RECORD_INVALID",
            "instance definition snapshot is not readable; the referenced step cannot be checked",
            "先由 repair/`inspect` 核对实例快照与记录，再重跑")
        return entry
    steps = [item for item in doc.get("steps") or [] if isinstance(item, dict)]
    order = {item.get("id"): index for index, item in enumerate(steps)}
    source = next((item for item in steps if item.get("id") == step_id), None)
    if source is None:
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID",
            f"input_refs references a step the workflow definition does not declare: {step_id!r}",
            "改成定义里真实存在的前序步骤 id（现有：" +
            ", ".join(str(item.get("id")) for item in steps) + "）")
        return entry
    current = sources.get("current_step")
    if current and step_id == current:
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID",
            f"input_refs references its own step's output (self-reference): {step_id!r}",
            "只引用**严格早于**当前步骤的产物；本步骤自己的产物不能当作本步骤的输入")
        return entry
    if current and order.get(step_id, -1) > order.get(current, -1):
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID",
            f"input_refs references a later step: {step_id!r} (current step is {current!r})",
            "只引用严格早于当前步骤的产物；后续步骤的产物在消费时点还不存在")
        return entry
    outputs = [item for item in source.get("outputs") or [] if isinstance(item, dict)]
    if not any(item.get("id") == output_id for item in outputs):
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID",
            f"step {step_id!r} does not declare output {output_id!r}",
            "改成该步骤声明的产物 id（现有：" +
            (", ".join(str(item.get("id")) for item in outputs) or "无产物声明") + "）")
        return entry
    result = (sources.get("step_results") or {}).get(step_id) or {}
    kind = result.get("kind")
    if kind == "satisfied":
        found = next((item for item in result.get("outputs") or []
                      if isinstance(item, dict) and item.get("id") == output_id), None)
        path = (found or {}).get("path")
        if not (found or {}).get("resolved") or not isinstance(path, str) or not path:
            entry["problem"] = _source_output_problem(
                "WF_RECORD_INVALID",
                f"step {step_id!r} output {output_id!r} has no resolvable path in its recorded result",
                "按 `status --run` 核对上游产物记录；产物声明写错时改定义并按实例迁移/新建路径处理")
            return entry
        return _local_entry(entry, path)
    if kind == "skipped":
        # 合法略过的两条分支必须都放行：`unused`（本消费方**不使用**该产物 → 不是本地输入，
        # 也不是缺陷）与 `replacement`（核替代来源的真实产物）。只查替代路径会把
        # `unused` 判成"没有确认替代"——那是把合法声明误判成阻断。
        consumers = [item for item in (sources.get("consumer_ids") or []) if item]
        if current and current not in consumers:
            consumers.append(current)
        alternative = runs_mod._declared_alternative(doc, source, consumers or [step_id],
                                                     output_id)
        if alternative and alternative.get("mode") == "unused":
            return entry
        stored = {"kind": "step_output", "step_id": step_id, "output_id": output_id,
                  "verification_id": (sources.get("consumer_ids") or [None])[0]}
        path = runs_mod.step_output_source_path(sources.get("ctx"), sources.get("task"), stored,
                                                tuple(item for item in
                                                      (sources.get("consumer_ids") or [])
                                                      if item))
        if not path:
            entry["problem"] = _source_output_problem(
                "WF_DEPENDENCY_UNMET",
                f"upstream step {step_id!r} was skipped and no confirmed replacement resolves "
                f"for this consumer's output {output_id!r}",
                "为这个消费方在该步骤的 skip.downstream 里声明 replacement/unused，"
                "或改用真实存在的产物来源")
            return entry
        return _local_entry(entry, path)
    entry["problem"] = _source_output_problem(
        "WF_DEPENDENCY_UNMET",
        f"upstream step {step_id!r} has no satisfied result ({kind or 'no result'})",
        "先让该步骤正常归档并推进实例；被合法略过时按 skip.downstream 的替代声明消费")
    return entry


def _resolve_action_ref(ref, entry, sources, *, phase):
    """`from: action`：同一任务内前序动作的已声明产物。"""
    from . import runs as runs_mod

    action_id = ref.get("action")
    output_id = ref.get("output")
    if not isinstance(action_id, str) or not action_id.strip():
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID", "input_refs from=action needs a non-empty `action` id",
            '写成 {"from": "action", "action": "<动作 id>", "output": "<产物 id>"}')
        return entry
    if not isinstance(output_id, str) or not output_id.strip():
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID", "input_refs from=action needs a non-empty `output` id",
            '写成 {"from": "action", "action": "<动作 id>", "output": "<产物 id>"}')
        return entry
    actions = sources.get("actions") or []
    source = next((item for item in actions if item.get("id") == action_id), None)
    if source is None:
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID",
            f"input_refs references an action this task does not declare: {action_id!r}",
            "改成当前步骤声明的动作 id（现有：" +
            (", ".join(str(item.get("id")) for item in actions) or "本步骤没有动作") + "）")
        return entry
    outputs = [item for item in source.get("outputs") or [] if isinstance(item, dict)]
    if not any(item.get("id") == output_id for item in outputs):
        entry["problem"] = _source_output_problem(
            "WF_USAGE_INVALID",
            f"action {action_id!r} does not declare output {output_id!r}",
            "改成该动作声明的产物 id（现有：" +
            (", ".join(str(item.get("id")) for item in outputs) or "该动作没有产物声明") + "）")
        return entry
    result = source.get("result")
    if result == "done":
        path = runs_mod._action_output_path(sources.get("doc"), action_id, output_id,
                                           sources.get("instance_inputs"),
                                           step_id=sources.get("current_step"))
        if not path:
            entry["problem"] = _source_output_problem(
                "WF_RECORD_INVALID",
                f"action {action_id!r} output {output_id!r} has no resolvable path",
                "改定义里的产物 path（或 `{input: name}`），并按实例迁移/新建路径处理")
            return entry
        return _local_entry(entry, path)
    if result == "waived":
        alternative = runs_mod._declared_alternative(sources.get("doc"), source,
                                                     [item for item in
                                                      (sources.get("consumer_ids") or [])
                                                      if item] or [action_id],
                                                     output_id)
        if alternative and alternative.get("mode") == "unused":
            return entry
        if alternative:
            path, _detail = runs_mod._replacement_path(
                sources.get("ctx"), sources.get("doc"), alternative.get("replacement"),
                sources.get("step_results") or {}, sources.get("instance_inputs"),
                step_id=sources.get("current_step"))
            if path:
                return _local_entry(entry, path)
        entry["problem"] = _source_output_problem(
            "WF_DEPENDENCY_UNMET",
            f"action {action_id!r} was waived and no confirmed replacement resolves for "
            f"output {output_id!r}",
            "为该消费方在该动作的 skip.downstream 里声明 replacement/unused，"
            "或改成会实际产出该文件的动作")
        return entry
    if phase == "plan":
        # 动作结果在开工后才确定：规划期只核声明面，结果留到实际消费时核。
        return entry
    entry["problem"] = _source_output_problem(
        "WF_DEPENDENCY_UNMET",
        f"action {action_id!r} has no done result yet ({result or 'pending'}); "
        f"its output {output_id!r} cannot be consumed",
        "先完成该动作（或按 skip 声明合法略过并给出替代）再重跑 Check")
    return entry


def _local_entry(entry, path):
    """把解析出的真实文件登记成"可读取的本地输入"（锚点身份的唯一入口）。"""
    try:
        normalized = paths_mod.normalize(path)
    except Exception as exc:      # noqa: BLE001 — 记录里的路径不成立要报出原因
        entry["problem"] = _source_output_problem(
            "WF_PATH_INVALID", f"resolved artifact is not a project-relative path: {exc}",
            "改定义里的产物 path（不能是绝对路径/项目外路径）后按实例迁移处理")
        return entry
    entry.update(local=True, path=normalized)
    return entry


def resolve_input_ref(ref, *, instance, run_inputs=None, input_types=None, sources=None,
                      phase="consume"):
    """单条 `input_refs` 引用的解析（**唯一实现**）。

    三个消费面共用这一个函数，避免"批准期按 A 语义通过、锚点按 B 语义丢掉"：

    - **批准期适用性校验**（`input_ref_problems`）：形状、上下文适用性、声明对象/顺序/产物；
    - **Check 锚点身份**（`verification_input_paths`）：取 `local=True` 的 `path`；
    - **执行期就绪核对**（`declared_input_problems`）：`problem` 即阻断原因。

    返回 `{"from", "declared", "local", "path", "problem"}`：

    - `local=True` 表示"按项目相对路径读取的本地文件"，`path` 已规范化；
    - `secret_ref` 永不读取、永不记录、永不进入摘要（秘密边界，不是缺陷）；
    - `step`/`action` 解析成前序步骤/本任务前序动作的**真实产物文件**：它既进锚点身份，
      也在消费时核结果（0.0.76 的 F01/F02：此前被整体当作"由步骤契约负责"，既不核声明
      也不进输入身份，改上游文件后旧 Check 仍然成立、不存在的步骤也能归档）；
    - 绝对路径、`..` 逃逸、`~`、反斜杠、空值、未知 `from`、缺实例上下文的
      `input`/`step`/`action` 都是 **problem**——不许静默丢弃。

    `sources` 是 `_ref_source_context` 的结果：没有它（或实例记录读不出来）时只核形状，
    声明对象与真实结果留给带上下文的调用方，不在这里猜。
    """
    ref = ref if isinstance(ref, dict) else {}
    kind = ref.get("from")
    entry = {"from": kind, "declared": None, "local": False, "path": None, "problem": None}

    def _problem(code, reason, fix, declared=None):
        entry["problem"] = {"code": code, "reason": reason, "fix": fix}
        if declared is not None:
            entry["declared"] = declared
        return entry

    if kind == "project":
        raw = ref.get("path")
        entry["declared"] = raw
        if not isinstance(raw, str) or not raw.strip():
            return _problem("WF_USAGE_INVALID",
                            "input_refs entry needs a non-empty project-relative `path`",
                            '写成 {"from": "project", "path": "tests/test_x.py"}')
        try:
            normalized = paths_mod.normalize(raw)
        except Exception as exc:      # noqa: BLE001 — 非法形态一律报出原因，不静默跳过
            return _problem("WF_PATH_INVALID",
                            f"declared input is not a project-relative path: {exc}",
                            "把该条目改成项目内相对路径（如 `tests/test_x.py`）；"
                            "项目外文件/秘密值不进入声明输入")
        entry.update(local=True, path=normalized)
        return entry
    if kind == "secret_ref":
        entry["declared"] = ref.get("name")
        return entry
    if kind == "input":
        entry["declared"] = ref.get("name")
        if not instance:
            return _problem("WF_USAGE_INVALID",
                            "input_refs from=input is only meaningful inside an instance step task",
                            "普通任务写项目内文件：{\"from\": \"project\", \"path\": \"...\"}；"
                            "从实例输入取值只在 run 生成的步骤任务里有上下文")
        name = ref.get("name")
        if input_types is None:
            # 定义快照读不出来：不猜"有没有声明"，按未知处理（实例记录问题另有诊断入口）。
            return entry
        if not isinstance(name, str) or name not in input_types:
            # 名字不在定义声明面：批准它等于声明一个永远不会被消费的输入（与 P01 同类）。
            return _problem("WF_USAGE_INVALID",
                            f"input_refs names an instance input the definition does not declare: {name!r}",
                            "改成定义已声明的输入名，或改用 {\"from\": \"project\", \"path\": \"...\"}")
        declared_type = input_types.get(name)
        if declared_type not in ("path", "artifact_ref"):
            # 定义没把该输入声明成路径：它不是本地文件输入，不读取也不冒充锚点。
            return entry
        value = (run_inputs or {}).get(name) if isinstance(name, str) else None
        entry["declared"] = value
        if declared_type == "artifact_ref":
            # `artifact_ref` 的值本身就是一条**引用对象**（机制稿 §7.1：可解析的
            # project/step 引用），不是字符串路径。此前与 `path` 共用"必须是字符串"
            # 的假设：创建入口按引用对象收下，Check 却按字符串读，于是合法声明进入
            # "run create 要求对象 / Check 要求字符串"的死循环（0.0.76 复现的 F03）。
            if not isinstance(value, dict):
                return _problem("WF_RECORD_INVALID",
                                f"instance input `{name}` is declared as artifact_ref but its value "
                                "is not a reference object",
                                '在 run create 的 inputs 里写成引用对象，例如 '
                                '{"from": "project", "path": "tests/test_x.py"}')
            nested = resolve_input_ref(value, instance=instance, run_inputs=run_inputs,
                                       input_types=input_types, sources=sources, phase=phase)
            if nested["problem"]:
                return _problem(nested["problem"]["code"],
                                f"instance input `{name}` → {nested['problem']['reason']}",
                                nested["problem"]["fix"], declared=nested["declared"])
            entry.update(local=nested["local"], path=nested["path"],
                         declared=nested["declared"], via=value.get("from"))
            return entry
        if not isinstance(value, str) or not value.strip():
            return _problem("WF_RECORD_INVALID",
                            f"instance input `{name}` is declared as a path but has no value",
                            f"在 run create 的 inputs 里给出 `{name}` 的项目相对路径")
        try:
            normalized = paths_mod.normalize(value)
        except Exception as exc:      # noqa: BLE001
            return _problem("WF_PATH_INVALID",
                            f"instance input `{name}` is not a project-relative path: {exc}",
                            "把该实例输入改成项目内相对路径后重建实例输入（不猜测路径）")
        entry.update(local=True, path=normalized)
        return entry
    if kind in ("step", "action"):
        entry["declared"] = ref.get("step") or ref.get("action")
        if not instance:
            return _problem("WF_USAGE_INVALID",
                            f"input_refs from={kind} is only meaningful inside an instance step task",
                            "普通任务写项目内文件：{\"from\": \"project\", \"path\": \"...\"}")
        if sources is None:
            # 没有实例上下文（记录/快照读不出来，或调用方只做形状核对）：不猜，
            # 由带上下文的调用方给出声明面与真实结果的事实。
            return entry
        if kind == "step":
            return _resolve_step_ref(ref, entry, sources, phase=phase)
        return _resolve_action_ref(ref, entry, sources, phase=phase)
    return _problem("WF_USAGE_INVALID",
                    f"unsupported input_refs from={kind!r}",
                    "取值域：project / secret_ref / input / step / action")


def input_ref_entries(ctx, task, verification, *, phase="consume"):
    """一条验证声明的输入引用解析结果（唯一实现；上层三个视图共用）。

    `phase="plan"` 是批准期：动作结果要开工后才有，规划期只核声明面（存在/顺序/产物 id），
    真实结果与文件留到实际消费时核（F02 的"只有运行时才能确定的问题"）。
    """
    instance = bool((task or {}).get("run_id")) if isinstance(task, dict) else False
    run_inputs, input_types = _instance_input_context(ctx, task) if instance else ({}, None)
    sources = None
    if instance:
        sources = _ref_source_context(ctx, task)
        if sources is not None:
            verification = verification if isinstance(verification, dict) else {}
            sources = dict(sources, consumer_ids=[
                verification.get("id"),
                (verification.get("stored_in") or {}).get("verification_id")])
    return [resolve_input_ref(ref, instance=instance, run_inputs=run_inputs,
                              input_types=input_types, sources=sources, phase=phase)
            for ref in (verification or {}).get("input_refs") or []]


def input_ref_problems(verifications, *, instance, ctx=None, task=None):
    """批准期适用性校验（唯一实现）：返回不能消费的 `input_refs` 条目。

    `instance=False` 时 `from=input/step/action` 一律是缺陷——普通任务没有实例上下文，
    批准这类声明等于让人签一份机制永远读不到的东西（2026-12-13 复现的 P01）。
    实例任务另核声明面：步骤/动作是否存在、是否严格早于消费方、是否声明了该产物
    （0.0.76 复现的 F02：不存在的步骤与动作能一路批准并正常归档）。
    """
    sources = _ref_source_context(ctx, task) if (instance and ctx is not None) else None
    run_inputs, input_types = (_instance_input_context(ctx, task)
                               if (instance and ctx is not None) else ({}, None))
    problems = []
    for verification in verifications or []:
        if not isinstance(verification, dict):
            continue
        vid = verification.get("id")
        per_verification = None
        if sources is not None:
            per_verification = dict(sources, consumer_ids=[
                vid, (verification.get("stored_in") or {}).get("verification_id")])
        for ref in verification.get("input_refs") or []:
            entry = resolve_input_ref(ref, instance=instance, run_inputs=run_inputs,
                                      input_types=input_types, sources=per_verification,
                                      phase="plan")
            if entry["problem"]:
                problems.append(dict(entry["problem"], verification=vid,
                                     **{"from": entry["from"], "declared": entry["declared"]}))
    return problems


def verification_input_paths(ctx, task):
    """验证声明里可安全读取的本地输入路径（锚点输入身份，R3）。

    只收解析成立的项目相对路径（`from: project`；实例 `from: input` 且定义声明为
    path/artifact_ref；实例 `from: step`/`from: action` 解析到的真实产物文件）。解析不成立
    的条目不是"没有输入"：`declared_input_problems` 会把同一个判据报成就绪问题，Check 因此
    不能带着"已声明却没核"的输入报绿。同一份真实文件不论用哪种合法引用描述，都得到同一条
    输入身份——`from: project` 与 `from: step` 指向同一文件时，文件变化同样让旧 Check 失效
    （0.0.76 的 F01：`from: step` 既不进锚点也不核文件）。
    路径本身不进入交付集合，只作为规则输入进入 `verification_inputs_digest`——避免污染
    提交面、审查材料与 `content_paths` 的人工验收语义。
    """
    plan = task.get("plan") or {}
    paths = set()
    referenced = _referenced_verification_ids(plan)
    for verification in plan.get("verifications") or []:
        if not isinstance(verification, dict):
            continue
        # 可选且未被验收引用的验证不参与 Check，其输入变化不应让旧 Check 失效。
        if not _must_run_verification(verification, referenced):
            continue
        for entry in input_ref_entries(ctx, task, verification):
            if entry["local"] and entry["path"]:
                paths.add(entry["path"])
    # AI 观察证据不进入锚点：它在定稿阶段才随决定出现，纳入锚点会让 --prepare 后的
    # 定稿永远 stale。证据由决定自身的 observation.digests 核验，不冒充交付输入。
    return sorted(paths)


def verification_input_identity(ctx, task, verification):
    """该验证**声明**的本地输入的内容身份（人工决定绑定的输入面，唯一实现）。

    与锚点、就绪判定、执行期缺项共用同一个解析函数 `input_ref_entries`：
    同一份声明只有一种解析语义。只收解析成立的项目相对文件。
    """
    identity = {}
    for entry in input_ref_entries(ctx, task, verification):
        if entry["problem"] or not entry["local"] or not entry["path"]:
            continue
        digest, cause, _reason = records.file_digest_state(join(ctx.root, entry["path"]))
        identity[entry["path"]] = {"digest": digest, "cause": cause}
    return identity


def verification_input_digest(ctx, task, verification):
    """人工决定必须绑定的输入摘要。

    没有声明本地输入时返回 None——没有可绑定的输入面，旧决定不因"无关输入"失效。
    声明了输入时，决定必须带同一个摘要：输入变了，旧决定不能再证明新事实通过
    （0.0.77 复现的 G03：README 变了/删了，重放原决定仍能 WF_OK/passed）。
    """
    identity = verification_input_identity(ctx, task, verification)
    if not identity:
        return None
    return records.H("wf-manual-verification-inputs-v1", identity)


def verification_inputs_digest(ctx, task):
    """验证输入的内容身份：逐路径三态归因，不折 None（R3）。

    无声明输入时为空集合的常量哈希；该键恒非 None，不进 `current_anchor` 的缺项例外。
    """
    return records.H("wf-verification-inputs-v1",
                     _verification_input_entries(ctx, verification_input_paths(ctx, task)))


def _verification_input_entries(ctx, paths):
    """路径集合 → 输入内容身份（三态归因）；Check 锚点与开工验证共用同一摘要口径。"""
    entries = {}
    for path in paths:
        digest, cause, reason = records.file_digest_state(join(ctx.root, path))
        entries[path] = {"digest": digest, "cause": cause, "reason": reason}
    return entries


def start_verification_input_state(ctx, task, verification):
    """开工验证的输入解析结果与内容身份（唯一实现；锁外运行、锁内重核共用）。

    `refs` 保留 input_refs 的解析结果（含声明的引用、解析出的本地路径与 problem）；
    `inputs`/`digest` 与 Check 的 `verification_inputs_digest` 同一路径口径与哈希域：
    同一份真实文件无论来自 project/input/step/action，都得到同一个内容身份。
    """
    resolved = input_ref_entries(ctx, task, verification)
    refs = []
    paths = []
    for entry in resolved:
        refs.append({
            "from": entry.get("from"),
            "declared": entry.get("declared"),
            "local": bool(entry.get("local")),
            "path": entry.get("path"),
            "problem": entry.get("problem"),
        })
        if entry.get("problem") or not entry.get("local") or not entry.get("path"):
            continue
        paths.append(entry["path"])
    entries = _verification_input_entries(ctx, sorted(set(paths)))
    return {"refs": refs, "inputs": entries,
            "digest": records.H("wf-verification-inputs-v1", entries)}


def verification_inputs_commit_state(ctx, task):
    """验证输入里**尚未随交付提交**的路径（事实，不阻断）。

    锚点只回答"输入有没有变"；这里回答另一个问题：本次绿过的验证，它读的本地字节
    是否随交付一起进提交。两者缺一都会让"Check 绿"与"交付提交可复现"脱钩：
    验证在共享工作树执行，未提交的输入仍会被读到。

    排除两类不作为提交面的事实：本任务记录目录（随记录组提交或按日志口径忽略）
    与框架自有资产（不由任务提交）。`not_committed` 按本任务提交授权覆盖计算——
    Check 时通常尚无授权，因此等于 `uncommitted`；归档预览按授权给出真实缺口。
    """
    from . import scope as scope_mod
    from . import tasks as tasks_mod

    inputs = verification_input_paths(ctx, task)
    uncommitted = set(scope_mod.uncommitted_paths(ctx.root))
    directory = tasks_mod.task_dir(ctx.root, task.get("id"))
    rel_dir = None
    if directory:
        rel_dir = os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/").rstrip("/")
    picked = []
    for path in inputs:
        if path not in uncommitted:
            # 不在 git status 里不等于已提交：被 .gitignore 忽略的本地 fixture、未跟踪但
            # 已声明的输入同样不随提交走。已声明路径按"是否在 HEAD"判断（2026-12-07 复核）；
            # 工作树与 HEAD 都没有的按输入缺失归因（由 `verification_inputs_digest` 记录），
            # 不算提交缺口。
            code, _out = scope_mod.git(ctx.root, "cat-file", "-e", f"HEAD:{path}")
            if code == 0:
                continue
            if not os.path.exists(join(ctx.root, path)):
                continue
        if rel_dir and (path == rel_dir or path.startswith(rel_dir + "/")):
            continue
        try:
            if scope_mod.is_vendor_asset(path, ctx.root):
                continue
        except Exception:      # noqa: BLE001 — 判不了就当普通输入，宁可见不静默
            pass
        picked.append(path)
    granted = tasks_mod.commit_grant_paths(task)
    # 已声明输入不在工作树：摘要计算内部知道"缺失"，这里把它作为事实给 AI/人——
    # 验证可能回退默认样本或跳过用例而仍绿，是否还支撑相关验收由 AI 判断。
    missing = [path for path in inputs if not os.path.exists(join(ctx.root, path))]
    return {
        "inputs": inputs,
        "uncommitted": picked,
        "not_committed": tasks_mod.uncovered_commit_paths(picked, granted, root=ctx.root),
        "missing": missing,
    }


def _verification_input_facts(ctx, task):
    """Check facts 面的窄投影：只给两条路径集合；算不出时如实报 unavailable（不静默成空）。"""
    try:
        state = verification_inputs_commit_state(ctx, task)
    except Exception as exc:      # noqa: BLE001 — 读取失败是事实，不能伪装成"没有缺口"
        return {"uncommitted": [], "not_committed": [], "missing": [],
                "unavailable": f"{type(exc).__name__}: {exc}"}
    return {"uncommitted": state["uncommitted"], "not_committed": state["not_committed"],
            "missing": state["missing"]}


def anchor_parts(ctx, task, *, check=None, classified=None):
    """锚点输入快照（check.parts 与 check_anchor 覆盖面同源）。

    W2-2（三轮裁决③）：新增常开键 control_plane_digest——vendor 脏路径集合的内容
    指纹（v 桶取 classify_candidates 单一来源）。Check 流程把已算分类传入
    （`classified`，与 delivery_set 同型）；只读调用面（judgments show /
    archive --draft / stop --preview 等锚点计算）缺省自行分类——只读面每次
    多一轮分类扫描的成本如实可见，不静默省略。
    """
    from . import tasks as tasks_mod

    plan = task.get("plan") or {}
    entry = task.get("entry_snapshot") or {}
    # 三轮三审 b6：锚点计算只做**一次**分类——classify 在此统一计算（缺省时），
    # object_paths/spec_versions 都透传复用；此前只读面一次锚点要扫 2–3 轮。
    if classified is None:
        from . import scope as scope_mod
        from . import tasks as _tasks_mod

        try:
            classified = scope_mod.classify_candidates(ctx.root, task,
                                                        receipts=_tasks_mod.task_receipts(ctx.root))
        except (CheckError, _tasks_mod.TaskError, records.RecordInvalid):
            # 契约错误原样传播：classify_candidates 对入口快照问题本就抛
            # WF_RECORD_INVALID（scope.py 既有口径）——不改写、不折 None，
            # 否则 current_anchor 折成 missing_anchor_inputs → WF_APPROVAL_MISSING 误归因。
            raise
        except Exception as exc:
            raise CheckError("WF_SCOPE_UNRESOLVED",
                             {"reason": "control-plane classification failed",
                              "detail": str(exc),
                              "exits": ["按 §5.4/repair 核对任务记录与入口快照后重试",
                                        "核对基线/记录归属后重跑 Check"]}) from exc
    try:
        paths = content_paths(ctx, task, classified=classified)
    except (CheckError, tasks_mod.TaskError, records.RecordInvalid):
        raise                    # 契约错误（WF_RECORD_INVALID 等）原样传播
    except Exception as exc:
        # delivery_set 消费同一份 classified，理论不再触发分类；保留同口径包装
        # 防御透传面之外的路径（不漏裸异常）。
        raise CheckError("WF_SCOPE_UNRESOLVED",
                         {"reason": "control-plane classification failed",
                          "detail": str(exc),
                          "exits": ["按 §5.4/repair 核对任务记录与入口快照后重试",
                                    "核对基线/记录归属后重跑 Check"]}) from exc
    return {
        "plan_version": tasks_mod.normalized_plan_version(task),
        "entry_snapshot_digest": fingerprint.snapshot_digest(entry) if entry else None,
        "touch_paths_digest": fingerprint.paths_digest(entry.get("touch_paths") or []),
        "paths_digest": fingerprint.paths_digest(paths),
        "content_digest": fingerprint.content_digest(fingerprint.items(ctx.root, paths)),
        "acceptance_digest": plan.get("acceptance_digest"),
        "spec_versions": spec_versions(ctx, task, classified=classified),
        "assertions_digest": assertions_digest(ctx, task),
        # R3：验证声明的本地输入内容身份。交付集外的 fixture 变化也会使旧 Check 失效；
        # 该键不并入 content_paths（不污染交付/材料/人工验收域）。
        "verification_inputs_digest": verification_inputs_digest(ctx, task),
        "baseline_digest": records.file_digest(join(ctx.root, ".wf/baseline.md")),
        "config_digest": config_anchor_digest(ctx.root),
        "workflow_snapshot_digest": workflow_snapshot_digest(ctx, task),
        "control_plane_digest": fingerprint.control_plane_digest(
            (classified.get("buckets") or {}).get("v") or [], ctx.root),
        # 五轮审查 b2：呈现伴随键（不进 check_anchor 白名单、不参与哈希）——
        # control_plane_digest 失配时 drift 输出只有两串哈希，无法归因"改了哪个框架文件"；
        # v 桶路径集合并排保存，"变了什么"与"变了"同屏可见。空桶为 []（不进缺项判定）。
        "control_plane_paths": sorted((classified.get("buckets") or {}).get("v") or []),
    }


# 不参与任何 Check 判定的配置键：提醒口径（阈值/到期）与 spec 读取预算。
# 它们只影响提示与一次输出多少正文，不改变任何门禁结论；放进锚点会让"别人调大
# 输出预算"把无关任务的 Check 判失效（2026-12-10 复核）。其余键仍整份参与。
# 只影响提示、节奏与回收观察的配置键：它们不改变任何门禁结论，因此不进检查锚点
# （2026-12-11，R3）。`verification_timeout_seconds` **不在**此列——它改变单条命令的
# 通过/失败（超时即 failed），必须参与。新增键默认参与：排除是例外，不是默认。
CONFIG_ANCHOR_NON_JUDGMENT = tuple(sorted(config_mod.PROMPT_ONLY_KEYS)) + ("tdd_default",)


def config_anchor_digest(root):
    """检查锚点里的配置身份：整份配置**去掉不参与判定的键**后的规范化摘要。

    读不出/不是对象时退回文件字节摘要（fail-closed：任何变化都使旧 Check 失效）。
    这是**内容身份**：刻意对当前活文件求摘要以检测变化，不是普通任务的决策输入；
    普通任务是否允许使用该配置由 `current_anchor` 先按有效批准快照判定。
    """
    path = join(root, ".wf/project-config.json")
    if not os.path.exists(path):
        return None
    try:
        payload = records.load_json(path)
    except (OSError, UnicodeError, records.RecordInvalid):
        payload = None
    if not isinstance(payload, dict):
        return records.H("wf-config-anchor-v1",
                         {"raw": records.file_digest(path)})
    kept = {key: value for key, value in payload.items()
            if key not in CONFIG_ANCHOR_NON_JUDGMENT}
    return records.H("wf-config-anchor-v1", kept)


def current_anchor(ctx, task, *, classified=None):
    _, problems = config_mod.load_project_config(ctx.root, allow_missing=True)
    structural = [problem for problem in problems if problem.get("level") == "structure"]
    if structural:
        raise CheckError("WF_RECORD_INVALID", {
            "reason": "project config is not usable for Check",
            "problems": structural, "exits": [config_mod.RESTORE_HINT]})
    if isinstance(task, dict) and task.get("kind") == "ordinary":
        from . import tasks as tasks_mod

        state = tasks_mod.effective_baseline_config(ctx.root)
        if not state.get("effective"):
            facts = tasks_mod.effective_config_problem_facts(state, entry="task-check")
            raise CheckError("WF_CAPABILITY_UNAVAILABLE", facts)
    parts = anchor_parts(ctx, task, classified=classified)
    missing = [key for key, value in parts.items() if value is None and key not in ("entry_snapshot_digest",
                                                                                   "workflow_snapshot_digest")]
    if missing:
        # 基线/配置缺失是**项目初始化事实**，不是"人没批准规划"：把它报成批准缺失会让
        # AI 去重批（不会生成文件），下一轮 Check 同样失败（2026-11-29 实测）。
        anchor_files = {"baseline_digest": ".wf/baseline.md",
                        "config_digest": ".wf/project-config.json"}
        absent = [anchor_files[key] for key in missing if key in anchor_files
                  and not os.path.exists(join(ctx.root, anchor_files[key]))]
        if absent:
            raise CheckError("WF_CAPABILITY_UNAVAILABLE", {
                "reason": "project anchor input missing",
                "missing": absent,
                "exits": [f"新项目/接入任务：先 `baseline-apply --task {task.get('id')} "
                          "--files .wf/baseline.md,.wf/project-config.json --preview --out <草稿>` "
                          "生成基线、项目配置与 spec 骨架（人批后同 `--files` 带 `--decision <批准文件>` 应用），"
                          "再重跑 Check",
                          "已有项目：从 Git 恢复这些文件，或按批准的基线提案重建；不要靠重新批准绕过"],
            })
        raise CheckError("WF_APPROVAL_MISSING", {"missing_anchor_inputs": missing})
    return fingerprint.check_anchor(parts), parts


# --------------------------------------------------------------------------
# 步骤 ②：verification.resolve(check)
# --------------------------------------------------------------------------


def _argv_ready(root, invocation, cwd="."):
    """就绪检查与执行使用**同一工作目录**解析程序路径（2026-12-01 盲审 #5）。

    此前相对程序路径一律按项目根解析，执行却按批准的 `cwd` 启动：
    `cwd=services/api` + `./gradlew` 在就绪阶段被判 `WF_VERIFICATION_UNREADY`，
    而同一命令在批准目录里本来可运行。两处核的是同一客观事实，必须同源。
    """
    argv = invocation.get("argv") or []
    if not argv:
        return False, "empty argv"
    base = root if not cwd or cwd == "." else join(root, cwd)
    program = argv[0]
    if os.sep in program:
        target = program if os.path.isabs(program) else os.path.join(base, program)
        if not os.path.exists(target):
            return False, f"program missing: {program}"
        return True, None
    if shutil.which(program) is None and not os.path.exists(os.path.join(base, program)):
        return False, f"program not found on PATH: {program}"
    return True, None


def _referenced_verification_ids(plan):
    referenced = set()
    for item in (plan or {}).get("acceptance") or []:
        if isinstance(item, dict):
            referenced.update(item.get("verification_ids") or [])
    return referenced


def verification_identity_problems(*, declared_consume_at, planned, declared_invocation=None,
                                   declared_cwd=None, declared_input_refs=None):
    """定义声明与已批准 plan 的验证身份差异（批准与 Check 的唯一判据，r3 R4/R4b）。

    只核可计算事实：消费时点、定义声明项不得被 plan 改成可选、`existing_project`
    的项目文件调用与**工作目录**必须与 plan 一致。文件存在/声明块/同名 id 等文件面事实
    仍由调用方核。

    `cwd` 与 `argv` 一起构成「同一条检查」：同一条 `./verify` 在 `service-a` 与
    `service-b` 里跑的是两个包的检查，只比 `argv` 会让另一个包的绿灯替代目标包
    （r3 后续审查 a.4）。
    """
    problems = []
    if planned.get("consume_at") != declared_consume_at:
        problems.append({"reason": "consume_at differs from the approved plan entry",
                         "declared": declared_consume_at,
                         "approved": planned.get("consume_at")})
    if planned.get("required") is False:
        problems.append({"reason": "definition-declared verification cannot be optional in the plan",
                         "approved": planned.get("required")})
    if (isinstance(declared_invocation, dict) and declared_invocation
            and declared_invocation != planned.get("invocation")):
        problems.append({"reason": "plan invocation differs from the project-declared verification",
                         "declared": declared_invocation,
                         "plan": planned.get("invocation")})
    if declared_cwd is not None:
        # plan 侧缺 `cwd` 时按执行侧同一缺省（`.`）比较，不把"没写"读成"不同"。
        planned_cwd = planned.get("cwd") or "."
        if str(declared_cwd) != str(planned_cwd):
            problems.append({"reason": "plan cwd differs from the project-declared verification",
                             "declared": declared_cwd, "plan": planned.get("cwd")})
    if declared_input_refs is not None:
        # 来源声明的 input_refs 也是这条检查的一部分：只比 argv/cwd 会让项目文件新增/更换
        # fixture 后旧 Check 仍有效（内容摘要只覆盖 plan 已列出的输入）。
        planned_refs = planned.get("input_refs")
        if planned_refs is None:
            planned_refs = []
        if planned_refs != declared_input_refs:
            problems.append({"reason": "plan input_refs differ from the project-declared verification",
                             "declared": declared_input_refs, "plan": planned_refs})
    return problems


def _must_run_verification(verification, referenced):
    """必须执行的验证项：required（缺省 True）或已被验收项引用。

    就绪/执行/结果复核三处共用这一个判据（2026-11-30 盲审 ②-1）：可选且未被引用的
    补充验证既不必执行，也不能让 Check 在“验证就绪”阶段先被它阻断。
    """
    if not isinstance(verification, dict):
        return False
    return verification.get("required") is not False or verification.get("id") in referenced


VERIFICATION_UNREADY_EXITS = (
    "补真实来源/设施后重跑（开工 / Check / 归档）",
    "回 Plan 收窄验收口径并重新批准（人签：`task-replan` + `task-approve`）",
    "暂停等待环境，或按异常归档收口",
)


def verification_unready_facts(facts=None):
    """`WF_VERIFICATION_UNREADY` 的统一事实：三处产生点（开工 / Check / 归档）共用一份出口。

    三个出口**并列**出现：只写"补设施"会让"设施确实不再该是验收前提"的任务没有合法动作
    （2026-12-11 复核）。收窄出口是重新批准，不是改已批准的计划正文。
    """
    merged = dict(facts or {})
    merged["exits"] = list(VERIFICATION_UNREADY_EXITS)
    merged["next"] = "；".join(VERIFICATION_UNREADY_EXITS)
    return merged


def resolve_verifications(ctx, task, point):
    """返回 [{id, ready, facts}]；只读，不执行。"""
    problems = []
    plan = task.get("plan") or {}
    declared = plan.get("verifications") or []
    referenced = _referenced_verification_ids(plan)
    for verification in declared:
        if not _must_run_verification(verification, referenced):
            continue
        if verification.get("consume_at") != point:
            continue
        invocation = verification.get("invocation") or {}
        if invocation.get("kind") == "manual":
            continue
        cwd = verification.get("cwd") or "."
        if cwd != ".":
            try:
                target = join(ctx.root, cwd)
            except Exception:
                target = None
            if not os.path.isdir(target):
                problems.append({"verification_id": verification.get("id"),
                                 "reason": f"cwd missing: {cwd}"})
                continue
        ready, reason = _argv_ready(ctx.root, invocation, cwd)
        if not ready:
            problems.append({"verification_id": verification.get("id"), "reason": reason})
            continue
        # 声明的本地输入在本验证**消费时点**才核：缺失/目录/不可读都只影响依赖它的这一项，
        # 不再笼统"等 Check 才发现"或只出提示（设计稿 §0.1：机制算事实，AI 判断影响）。
        for item in declared_input_problems(ctx, verification, task):
            problems.append(dict(item, verification_id=verification.get("id")))
    return problems


# --------------------------------------------------------------------------
# 步骤 ③：执行验证并写 commands/acceptance_results
# --------------------------------------------------------------------------


# 键名的扫描长度必须**有界**：无界的 `[a-z0-9_.-]*` 会在每一位置尝试扩张，对长行退化成
# O(n²)（400KB 日志实测挂死）。这个界只限制"找键名"的扫描，不限制被遮罩的值长度。
_KEY = r"[a-z0-9_.-]{0,64}"
_KEYWORD = (r"(?:api[_-]?key|access[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key"
            r"|client[_-]?secret|secret|token|password|passwd|passphrase|credential)")
# 值的三种形态：
# - 单行引号值（允许内部空格与转义引号，`"FIRST SECOND THIRD"`、`"abc\\"def"`）；
# - 不透明凭据串（JWT / opaque token / hex / base64，≥8 字符且不含分隔符）；
# - 一般值（**不得以 `=`/`:` 起始**：那是分隔符，不是值——否则 `token = value` 会把 `=`
#   当成值掩掉、留下真值，2026-11-23 十轮复审 a-P0 的回归就是这样来的）。
# 注意必须整体分组：`head + _QUOTED` 拼接时，未分组的 `|` 会让右半支**脱离 head**，
# 变成"任意位置的裸引号串都被遮"（十轮复审的矩阵用例当场抓到）。
_QUOTED = r"(?:\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*')"
_OPAQUE = r"[A-Za-z0-9_\-.+/=]{8,}"
# 材料级的字面量值域：引号值，或"看起来是凭据"的不透明串——**排除调用/取值形态**
# （后面紧跟 `(`、`.`、`[` 的是表达式，如 `read_from_store()`、`os.environ[...]`）。
# 早前把非引号值整条标成 code_safe=False，结果 `.env` 里的 `API_KEY=abcdefgh123456`
# 在材料里明文外发（2026-11-23 十一轮复审 a-P0/b-3）。
# 判据是"这串东西本身像不像字面凭据"：不带 `.`/括号/下标的裸串按字面量处理
# （`hunter2`、`abcdefgh123456`、`.env` 里的值），带 `.` 或调用/下标语法的按表达式留给
# reviewer 看（`read_from_store()`、`os.environ['X']`、`self.secret`）。
# 裸值判据（字面量）：不含调用/下标语法 `(`/`[`、**含至少一个数字**、长度 ≥4。
# 含数字这一条把"常量引用/版本号"排除在材料遮罩外（`DEFAULT_PASSWORD`、`api_key_version = 2`），
# 让 reviewer 仍能看出取值变化；真凭据几乎总含数字（`hunter2`、`sk-…`、`.env` 里的值）。
_LITERAL = (r"(?:" + _QUOTED + r"|(?![^\s\"',;]*[(\[])(?=[^\s\"',;]*\d)"
            r"[^\s\"',;]{4,})")
_VALUE = r"(?:" + _QUOTED + r"|(?![=:])[^\s\"',;]+)"
_CRED_VALUE = r"(?:" + _QUOTED + r"|" + _OPAQUE + r")"


NON_SECRET_KEYS = frozenset({
    "tokenizer", "tokenizers", "token_type", "token_types", "tokens",
    "token_count", "token_limit", "token_budget", "token_size",
    "token_type_ids", "token_type_id", "token_ids", "input_ids",
    "max_tokens", "min_tokens", "max_token", "min_token",
})

KEY_PREFIX = re.compile(r"""(?i)^[\s{\[,"'`]*([A-Za-z0-9_.\-]+)["']?\s*[:=]\s*""")


def _non_secret_key(raw):
    """键名含 token/secret 子串但确实是计数/分词器的，不遮（避免 tokenizer → ***）。"""
    match = KEY_PREFIX.match(raw)
    if not match:
        return False
    key = match.group(1).lower()
    if key in NON_SECRET_KEYS:
        return True
    return key.endswith(("_count", "_limit", "_budget", "_size", "_type"))


def _mask_head(match):
    """保留键/前缀，遮掉值。计数类键名原样返回。"""
    raw = match.group(0)
    if _non_secret_key(raw):
        return raw
    return (match.group("head") or "") + "***"


def _mask_whole(_match):
    return "***"


def _mask_url_password(match):
    """URL userinfo 只遮 password 段，保留 user 与 host。"""
    return match.group(1) + "***" + match.group(3)


# 关键词字面预筛：命中才跑对应正则（无关键词的大文本因此只付一次 `lower()` 的代价）。
_NEEDLES = ("token", "secret", "password", "passwd", "passphrase", "api_key", "api-key",
            "apikey", "access_key", "access_token", "auth_token", "client_secret",
            "private_key", "credential")

# **形态清单按协议承诺一次性规格化**（`redaction.json` 的 `secret-mask`：密钥/令牌/私钥/
# URL 内凭据/环境变量值）。每条规则：`(pattern, masker, needles, code_safe)`。
# - `needles` 是廉价字面预筛，命中才跑该正则；**只用关键词本身**，不掺空白形态
#   （此前 `"token "` 带一个空格，tab 形态靠巧合才被遮住）。
# - `code_safe` 标出"遮住它不会毁掉代码可读性"的规则：材料（diff/PRD）是给人/异种 reviewer
#   审代码的，`password = read_from_store()` 这种**调用**不是凭据，不该被掩成
#   `password = ***`（十轮复审 b-3）；日志与错误回显走全量规则。
# **顺序即语义**：具体形态（PEM/厂商令牌/URL/头/Bearer）先，键值与 flag 形态随后——
# 裸前缀规则若排在键值规则之前，`token = value` 会先被它吃掉分隔符（十轮复审 a-P0）。
RULES = (
    (re.compile(r"-----BEGIN[^-\n]{0,64}PRIVATE KEY-----(?s:.*?)-----END[^-\n]{0,64}PRIVATE KEY-----"),
     _mask_whole, ("private key",), True),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), _mask_whole, ("sk-",), True),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"), _mask_whole,
     ("ghp_", "gho_", "ghu_", "ghs_", "ghr_"), True),
    (re.compile(r"\bAKIA[0-9A-Z]{12,}\b"), _mask_whole, ("akia",), True),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), _mask_whole, ("xox",), True),
    (re.compile(r"(://[^/\s:@]+:)([^/\s]+)(@)"), _mask_url_password, ("://",), True),
    (re.compile(r"(?i)(?P<head>\bauthorization\s*[:=]\s*(?:[A-Za-z]+\s+)?)" + _CRED_VALUE),
     _mask_head, ("authorization",), True),
    # `Bearer = <值>`/`token: <值>` 与键值规则同一语义类：材料级遮**字面量**值（调用/常量引用保留）。
    (re.compile(r"(?i)(?P<head>\b(?:bearer|basic|digest|token)\s*[:=]\s*)" + _LITERAL),
     _mask_head, ("bearer", "basic", "digest", "token"), True),
    (re.compile(r"(?i)(?P<head>\b(?:bearer|basic|digest|token)\s*[:=]\s*)" + _VALUE),
     _mask_head, ("bearer", "basic", "digest", "token"), False),
    (re.compile(r"(?i)(?P<head>\b(?:bearer|basic|digest|token)\s+)" + _CRED_VALUE),
     _mask_head, ("bearer", "basic", "digest", "token"), True),
    # 值**带引号**时是字面量（配置文件/JSON/env 里的真实凭据）⇒ 材料级也遮；
    # 值不带引号时可能是标识符或调用（`password = read_from_store()`）⇒ 只有全量级遮。
    (re.compile(r"(?i)(?P<head>--?[a-z0-9_.-]{0,64}" + _KEYWORD
                + r"[a-z0-9_.-]{0,64}(?:\s*[=:]\s*|\s+))" + _LITERAL), _mask_head, _NEEDLES, True),
    (re.compile(r"(?i)(?P<head>[\"']?[a-z0-9_.-]{0,64}" + _KEYWORD
                + r"[a-z0-9_.-]{0,64}[\"']?\s*[:=]\s*)" + _LITERAL), _mask_head, _NEEDLES, True),
    (re.compile(r"(?i)(?P<head>--?[a-z0-9_.-]{0,64}" + _KEYWORD
                + r"[a-z0-9_.-]{0,64}(?:\s*[=:]\s*|\s+))" + _VALUE), _mask_head, _NEEDLES, False),
    (re.compile(r"(?i)(?P<head>[\"']?[a-z0-9_.-]{0,64}" + _KEYWORD
                + r"[a-z0-9_.-]{0,64}[\"']?\s*[:=]\s*)" + _VALUE), _mask_head, _NEEDLES, False),
    # 中文键名出现在配置/文档里，从不构成"代码逻辑"——材料级同样遮字面量值。
    (re.compile(r"(?P<head>(?:密码|口令|密钥|令牌|私钥|凭据)\s*(?:[:：=]\s*|\s+))" + _LITERAL),
     _mask_head, ("密码", "口令", "密钥", "令牌", "私钥", "凭据"), True),
    (re.compile(r"(?P<head>(?:密码|口令|密钥|令牌|私钥|凭据)\s*(?:[:：=]\s*|\s+))" + _VALUE),
     _mask_head, ("密码", "口令", "密钥", "令牌", "私钥", "凭据"), False),
)



def redact_text(text):
    """文本级遮罩（全量）：日志、facts 摘要、命令回显。

    规则按协议承诺的形态一次性列出（`RULES`），对全文逐条应用；每条带廉价字面预筛，
    因此没有关键词的大文本只付一次 `lower()`。**没有窗口**：窗口曾经兼作"值的可见范围"，
    于是超过窗口的值只遮前半段、窗口内的触发词又被误当成"已覆盖"。
    """
    return _apply_rules(text, code_safe_only=False)


def redact_material(text):
    """材料级遮罩（code_safe 规则）：审查材料是**给人审代码的**，只遮明显的字面凭据。

    `password = read_from_store()` 这类调用不是凭据，不该被掩成 `password = ***`——那会让
    reviewer 无法判断被遮的是字面值还是调用逻辑（十轮复审 b-3）。日志/错误回显仍走
    `redact_text` 全量规则：那里宁过勿漏，且不是给人读逻辑的。
    """
    return _apply_rules(text, code_safe_only=True)


def _structured_secret_key(key):
    """结构化数据里的**字段名本身**就是信号：`{"password": "…"}` 的值不必自带引号/数字。"""
    text = str(key).lower()
    if text in NON_SECRET_KEYS:
        return False
    if text.endswith(("_count", "_limit", "_budget", "_size", "_type", "_version", "_name")):
        return False
    return any(word in text for word in ("token", "secret", "password", "passwd", "passphrase",
                                         "api_key", "apikey", "api-key", "access_key",
                                         "access_token", "auth_token", "client_secret",
                                         "private_key", "credential", "密码", "口令", "密钥",
                                         "令牌", "私钥", "凭据"))


# 配置文件类型：这些文件里"裸值"就是凭据本体的写法（`.env`/yaml/ini/tfvars…），
# 材料档对它们用**全量**规则；代码文件才用"只遮字面量"的判据保可读性
# （2026-11-23 十四轮复审 a-1：`config.yaml` 里纯字母 API key 曾随材料外发）。
CONFIG_SUFFIXES = (".env", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".properties", ".toml",
                   ".tfvars", ".json", ".jsonc", ".pem", ".key", ".crt", ".cer", ".p12", ".pfx")


def is_config_path(path):
    name = str(path or "").lower()
    if name.endswith(tuple(suffix for suffix in CONFIG_SUFFIXES if suffix != ".env")):
        return True
    base = name.rsplit("/", 1)[-1]
    return base == ".env" or base.startswith(".env.") or "/.env." in name


def verification_timeout(root, *, task=None):
    """项目配置里的验证超时（秒）；未配置或非法配置都返回 None（无界），非法值抛错。

    **两个执行点（Check 与开工验证）必须共用这一处**：开工验证在项目锁外跑，
    没有超时界时一条挂起的命令会卡住所有依赖同一把锁的操作（十四轮 a-3）。
    普通任务的超时属于决策输入：只从有效批准的配置快照读取；配置未生效时阻断。
    """
    cfg, problems = config_mod.load_project_config(root, allow_missing=True)
    try:
        value, problem = config_mod.value_of(cfg, problems, "verification_timeout_seconds")
    except config_mod.ConfigError as exc:
        raise CheckError("WF_RECORD_INVALID",
                         {"reason": "invalid verification timeout config", "detail": str(exc)})
    # `value_of` 对非法值返回 (None, problem)：**必须消费 problem**，否则非法配置会静默退成无界
    # （第二十五轮复审 N25-2）。
    if problem:
        diagnostic = config_mod.diagnostic(problems) or {}
        raise CheckError("WF_RECORD_INVALID", {"reason": "invalid verification timeout config",
                                               "detail": problem,
                                               **({"exits": [diagnostic["recovery"]]}
                                                  if diagnostic.get("recovery") else {})})
    if isinstance(task, dict) and task.get("kind") == "ordinary":
        from . import tasks as tasks_mod

        state = tasks_mod.effective_baseline_config(root)
        if not state.get("effective"):
            facts = tasks_mod.effective_config_problem_facts(state, entry="verification_timeout")
            raise CheckError("WF_CAPABILITY_UNAVAILABLE", facts)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def redact_for_path(path, text):
    """材料里的**按文件类型**遮罩：配置类全量、代码类只遮字面量。

    `path` 为 None（路径解析不出，例如 Git 转义形态没认出来）时 **fail-closed**：按配置类
    全量遮——宁可用全量档让代码少可读，也不让凭据出去（十六轮 b-1）。
    """
    if not isinstance(text, str) or not text:
        return text or ""
    if path is None or is_config_path(path):
        return redact_text(text)
    return redact_material(text)


ARGV_KEYS = ("argv",)


def redact_commands(commands):
    """材料里的命令记录：**argv 用位置语义遮罩**（`--password <值>` 分离写法），其余字符串走全量档。

    命令记录是"真实执行过的 argv"——与配置类同性质：裸值就是凭据本体，而材料的"保代码可读"
    判据在这里只会漏（十五轮 b-P0：同一凭据在 Check 记录里被 `redact_argv` 遮成 `***`，
    在随材料外发的 tests.json 里却是明文，材料比入库记录暴露更宽）。
    """
    def walk(value, key=None):
        if isinstance(value, str):
            return redact_text(value)
        if isinstance(value, (list, tuple)):
            if key in ARGV_KEYS:
                return redact_argv([str(item) for item in value])
            return [walk(item, key) for item in value]
        if isinstance(value, dict):
            redacted = {}
            for name, item in value.items():
                # 字段名本身是指标：`decision.password` 的值不必自带引号/数字（十六轮 b-2）
                if _structured_secret_key(name) and isinstance(item, str):
                    redacted[name] = "***"
                elif _structured_secret_key(name) and isinstance(item, (int, float)) \
                        and not isinstance(item, bool):
                    redacted[name] = "***"
                else:
                    redacted[name] = walk(item, name)
            return redacted
        return value

    return walk(commands)


def redact_object(value, *, code_safe=True):
    """结构化脱敏：递归处理 dict/list 里的字符串，**只走一次**、不经过 JSON 往返。

    两个要点：① 材料入口不能"先写原文、最后读回 JSON 覆写"（脱敏一旦破坏结构就抛
    JSONDecodeError，而原文已经落盘）；② 逐值脱敏会丢掉**字段名**提供的语义——
    `{"password": "purelettershere"}` 的值本身不含引号/数字，纯文本规则认不出它，
    所以这里按字段名直接判定（`_structured_secret_key`），值整体遮掉。
    """
    mask = redact_material if code_safe else redact_text
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if _structured_secret_key(key) and isinstance(item, str):
                redacted[key] = "***"
            elif _structured_secret_key(key) and isinstance(item, (int, float)) \
                    and not isinstance(item, bool):
                redacted[key] = "***"      # 数字型的口令同样不留在材料里
            else:
                redacted[key] = redact_object(item, code_safe=code_safe)
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact_object(item, code_safe=code_safe) for item in value]
    return value


def _apply_rules(text, *, code_safe_only):
    if not isinstance(text, str) or not text:
        return text or ""
    lowered = text.lower()
    for pattern, masker, needles, code_safe in RULES:
        if code_safe_only and not code_safe:
            continue
        if needles and not any(needle in lowered for needle in needles):
            continue
        text = pattern.sub(masker, text)
    return text



SEPARATED_FLAGS = ("--token", "--secret", "--password", "--api-key", "--apikey",
                   "--access-token", "--client-secret", "--auth-token")


def redact_argv(argv):
    """命令参数脱敏：分离写法按位置判定，其余交给同一份文本规则。"""
    masked = []
    skip_next = False
    for index, item in enumerate(argv):
        text = str(item)
        if skip_next:
            masked.append("***")
            skip_next = False
            continue
        if text in SEPARATED_FLAGS and index + 1 < len(argv):
            masked.append(text)
            skip_next = True
            continue
        masked.append(redact_text(text))
    return masked


# --------------------------------------------------------------------------
# Check 结果的结构复核：生成端与门禁端共用同一实现（机制稿 §3.5、§11.2）
# --------------------------------------------------------------------------

REVIEW_AXIS_CONCLUSIONS = ("pass", "fail", "undecided")


def review_basis_problem(value):
    """自审依据必须是非占位的实际依据：空或骨架 `TODO` 占位都不算。"""
    text = str(value or "").strip()
    if not text:
        return "missing"
    if text.upper().startswith("TODO"):
        return "placeholder"
    return None


def validate_check_result(task, check):
    """核 Check 记录是否构成「真正做过的检查」。返回问题列表（空 = 通过）。

    只核结构事实：必要集合、唯一性、调用匹配、结束状态、验收覆盖、内部自审形制。
    自审结论（pass/fail/undecided）只作记录事实，不参与 Check 通过判据。
    """
    plan = task.get("plan") or {}
    declared = {}
    for entry in plan.get("verifications") or []:
        if isinstance(entry, dict) and entry.get("id"):
            declared[entry["id"]] = entry
    referenced_ids = _referenced_verification_ids(plan)

    problems = []
    if check.get("result") != "pass":
        problems.append({"field": "result", "reason": "not pass", "value": check.get("result")})
    if not (check.get("anchor") or {}).get("rule_version"):
        problems.append({"field": "anchor.rule_version", "reason": "missing"})

    commands = check.get("commands")
    # "必须有命令"的判据与执行段同源：**required 或被验收项引用**的验证项才算必须执行。
    # 只有可选、且未被引用的补充验证时，命令列表为空是合法形态（十二轮 b-4）；
    # 判据用 `declared`（上面按 id 建的表）本身，不要新起同名列表变量——那样
    # `vid not in declared` 会恒真，把每条命令判成 unknown（十一轮踩过）。
    try:
        must_run = [vid for vid, entry in declared.items()
                    if _must_run_verification(entry, referenced_ids)]
    except Exception:      # noqa: BLE001 — 结构异常由后面的字段校验报告
        must_run = list(declared)
    if not isinstance(commands, list) or (not commands and must_run):
        problems.append({"field": "commands", "reason": "missing or empty"})
        commands = []
    elif not commands:
        commands = []

    seen = {}
    for entry in commands:
        if not isinstance(entry, dict):
            problems.append({"field": "commands", "reason": "entry is not an object"})
            continue
        vid = entry.get("verification_id")
        if vid not in declared:
            problems.append({"field": "commands", "reason": "unknown verification_id", "verification_id": vid})
            continue
        if vid in seen:
            problems.append({"field": "commands", "reason": "duplicate verification_id", "verification_id": vid})
        seen[vid] = entry

        definition = declared[vid]
        invocation = definition.get("invocation") or {}
        recorded = entry.get("invocation") or {}
        if invocation.get("kind") != recorded.get("kind"):
            problems.append({"field": f"commands[{vid}].invocation",
                             "reason": "invocation kind does not match the approved verification",
                             "approved": invocation.get("kind"), "recorded": recorded.get("kind")})
        elif invocation.get("kind") == "argv":
            approved_argv = redact_argv(list(invocation.get("argv") or []))
            recorded_argv = redact_argv(list(recorded.get("argv") or []))
            if approved_argv != recorded_argv:
                # 调用被替换即证明本次没有按批准的验证执行
                problems.append({"field": f"commands[{vid}].invocation",
                                 "reason": "recorded argv differs from the approved invocation",
                                 "approved": approved_argv, "recorded": recorded_argv})
        if entry.get("status") != "passed":
            problems.append({"field": f"commands[{vid}].status", "reason": "not passed",
                             "status": entry.get("status")})
        if invocation.get("kind") == "argv":
            if entry.get("exit_code") != 0:
                problems.append({"field": f"commands[{vid}].exit_code", "reason": "non-zero or missing",
                                 "exit_code": entry.get("exit_code")})
            if not entry.get("ended_at"):
                problems.append({"field": f"commands[{vid}].ended_at", "reason": "missing"})
        elif invocation.get("kind") == "manual":
            # manual 项没有执行痕迹，唯一的证据是人判 Decision：必须存在、覆盖本项、结论为 passed
            decision = entry.get("decision")
            if not isinstance(decision, dict) or not decision:
                problems.append({"field": f"commands[{vid}].decision",
                                 "reason": "manual verification without a decision"})
            else:
                if decisions_mod.canonical("acceptance_conclusion", decision.get("choice")) != "passed":
                    problems.append({"field": f"commands[{vid}].decision",
                                     "reason": "manual decision is not 'passed'",
                                     "choice": decision.get("choice")})
                from . import tasks as _tasks_mod
                if not _decision_covers(decision, str(vid), plan,
                                        _tasks_mod.normalized_plan_version(task)):
                    problems.append({"field": f"commands[{vid}].decision",
                                     "reason": "manual decision does not cover this verification",
                                     "subject": decision.get("subject"),
                                     "plan_version": decision.get("plan_version")})
                # 发布端同口径：主观验收只接受人；声明 observation_allowed 的项
                # 才接受 AI 观察证据（形状由执行段核过，记录里必须有 observation）。
                source = str(decision.get("source") or "").strip().lower()
                if source.startswith("ai:"):
                    if definition.get("observation_allowed") is not True:
                        problems.append({"field": f"commands[{vid}].decision",
                                         "reason": "AI observation not allowed for this verification",
                                         "source": decision.get("source")})
                    elif not isinstance(decision.get("observation"), dict):
                        problems.append({"field": f"commands[{vid}].decision",
                                         "reason": "AI observation decision lacks observation paths/digests",
                                         "source": decision.get("source")})
                elif source and not source.startswith("human"):
                    problems.append({"field": f"commands[{vid}].decision",
                                     "reason": "manual decision source is not human:<来源>",
                                     "source": decision.get("source")})

    missing_required = sorted(set(must_run) - set(seen))
    if missing_required:
        problems.append({"field": "commands", "reason": "required verification not executed",
                         "missing": missing_required})

    acceptance = plan.get("acceptance") or []
    results = check.get("acceptance_results")
    if not isinstance(results, list) or not results:
        problems.append({"field": "acceptance_results", "reason": "missing or empty"})
        results = []
    by_id = {}
    for item in results:
        if not isinstance(item, dict):
            problems.append({"field": "acceptance_results", "reason": "entry is not an object"})
            continue
        acceptance_id = item.get("acceptance_id")
        if not isinstance(acceptance_id, str) or not acceptance_id.strip():
            problems.append({"field": "acceptance_results",
                             "reason": "entry lacks acceptance_id"})
            continue
        if acceptance_id in by_id:
            problems.append({"field": "acceptance_results", "reason": "duplicate acceptance result",
                             "acceptance_id": acceptance_id})
        by_id[acceptance_id] = item
    for item in acceptance:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        result = by_id.get(item["id"])
        if result is None:
            problems.append({"field": "acceptance_results", "reason": "acceptance item has no result",
                             "acceptance_id": item["id"]})
        elif result.get("conclusion") != "passed":
            problems.append({"field": f"acceptance_results[{item['id']}]", "reason": "not passed",
                             "conclusion": result.get("conclusion")})
    known_acceptance = {item.get("id") for item in acceptance if isinstance(item, dict)}
    unknown = sorted(str(key) for key in by_id if key not in known_acceptance)
    if unknown:
        problems.append({"field": "acceptance_results", "reason": "unknown acceptance_id", "ids": unknown})

    review = check.get("internal_review") or {}
    mode = review.get("mode") if isinstance(review, dict) else None
    # 自审 notes 是可选记录事实（设计稿 §6.5）：省略或轻量缺轴都接受；写了只核形制
    # （两轴对象 + 结论枚举 + 实际依据）。结论取 pass/fail/undecided 都不读作
    # Check 通过条件——Check 通过只看必要验证、验收与锚点。
    if mode != "not_required":
        for axis in ("standard", "requirement"):
            entry = review.get(axis) if isinstance(review, dict) else None
            if (not isinstance(entry, dict)
                    or entry.get("conclusion") not in REVIEW_AXIS_CONCLUSIONS):
                problems.append({"field": f"internal_review.{axis}",
                                 "reason": "missing or invalid conclusion"})
                continue
            basis_problem = review_basis_problem(entry.get("basis"))
            if basis_problem:
                problems.append({"field": f"internal_review.{axis}",
                                 "reason": "lacks basis" if basis_problem == "missing"
                                 else "basis is a placeholder"})
    return problems


LOG_HEAD_BYTES = 64 * 1024
LOG_TAIL_BYTES = 192 * 1024


def _log_payload(argv, cwd, exit_code, output):
    """把一次验证的执行事实写成可复核的日志文本（完整输出 + 可见截断）。

    此前只落最后一行 summary，复核只能靠人保留终端（dogfood 第 3 轮 reviewer 的
    "原始日志仅摘要"）。截断上限是**机制常量**而不是项目配置：日志是可丢弃证据，
    重复输出同一结论不引入新的预算键。
    """
    import hashlib

    raw = str(output or "").encode("utf-8", "replace")
    truncated = False
    dropped = 0
    if len(raw) > LOG_HEAD_BYTES + LOG_TAIL_BYTES:
        truncated = True
        dropped = len(raw) - LOG_HEAD_BYTES - LOG_TAIL_BYTES
        body = (raw[:LOG_HEAD_BYTES]
                + f"\n[wf-log-truncated kept={LOG_HEAD_BYTES + LOG_TAIL_BYTES} "
                  f"dropped={dropped} total={len(raw)}]\n".encode("utf-8")
                + raw[-LOG_TAIL_BYTES:])
    else:
        body = raw
    head = (f"argv: {records.canonical(argv)}\ncwd: {cwd}\nexit_code: {exit_code}\n"
            f"output_bytes: {len(raw)}\ntruncated: {truncated}\n\n").encode("utf-8")
    payload = head + body
    return {"text": payload, "bytes": len(raw), "truncated": truncated,
            "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}


def _safe_log_name(verification_id):
    """验证 id → 安全日志文件名（唯一映射，2026-12-02 盲审 #4）。

    只替换非法字符会让 `backend/unit` 与 `backend-unit` 落到同一个 `backend-unit.log`
    （后一次覆盖前一次）；清洗结果与原 id 不同时追加原 id 的短哈希，映射保持唯一。
    """
    raw = str(verification_id or "verification")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-") or "verification"
    if safe != raw:
        safe = f"{safe}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:8]}"
    return safe


def declared_input_problems(ctx, verification, task=None):
    """该验证**声明**的本地输入在当前时刻是否可用（唯一实现）。

    与批准期适用性校验（`input_ref_problems`）、锚点身份（`verification_input_paths`）
    共用同一个解析函数 `resolve_input_ref`：**一条声明只有一种解析语义**。此前三处各写一份
    （锚点用 `paths.normalize` 静默跳过绝对路径、执行期用 `os.path.join` 接受它、开工门禁
    再写第三份），于是"绝对路径被批准并执行、却不进锚点"——真实测试全红，C1 仍为 true
    （2026-12-13 在 0.0.74 发行树上复现的 P01）。

    缺失输入只影响依赖它的这一项验证：脚本退回默认样本或跳过用例仍可能 exit 0，不能据此报绿。
    """
    problems = []
    for entry in input_ref_entries(ctx, task, verification):
        if entry["problem"]:
            problems.append({"reason": entry["problem"]["reason"],
                             "path": entry["declared"],
                             "code": entry["problem"]["code"],
                             "fix": entry["problem"]["fix"],
                             "from": entry["from"]})
            continue
        if not entry["local"] or not entry["path"]:
            continue
        rel = entry["path"]
        absolute = join(ctx.root, rel)
        if os.path.isdir(absolute):
            problems.append({"reason": f"declared input is a directory: {rel}", "path": rel,
                             "fix": "把 input_refs 改成实际文件路径；目录请展开为文件清单"})
        elif not os.path.exists(absolute):
            problems.append({"reason": f"declared input missing: {rel}", "path": rel,
                             "fix": "生成/恢复该输入后重试；确实不再依赖它时回 Plan 去掉这条声明"})
        elif not os.access(absolute, os.R_OK):
            problems.append({"reason": f"declared input not readable: {rel}", "path": rel,
                             "fix": "修正文件权限或换一个可读路径后重试"})
    return problems


# `bin/wf.py` 为了自身转交写入的实现变量（本轮实际注入面）。验证/开工/Git hook 子进程
# 只移除这几个名字：此前按 `WF_` 前缀整族清空，会把项目自己的 `WF_*`
# （例如测试夹具的 `WF_TEST_MODE`）一并删掉——删除面大于注入面（2026-12-11 复核）。
# 调用者的 `PYTHONPATH` 不在清理面内：wf 自身不再覆盖它，业务环境原样继承（A1）。
VERIFICATION_INJECTED_ENV = ("WF_PROJECT_ROOT", "WF_BOOTSTRAP", "WF_EXECUTOR_WARNING")


def clean_verification_env(environ=None):
    """验证/开工/Git hook 子进程的环境（唯一实现）：只去 wf 注入的变量，项目环境保留。"""
    source = os.environ if environ is None else environ
    return {key: value for key, value in source.items() if key not in VERIFICATION_INJECTED_ENV}


def _run_argv(ctx, task, verification, log_dir):
    invocation = verification.get("invocation") or {}
    _input_gaps = []
    _inputs = declared_input_problems(ctx, verification, task)
    if _inputs:
        # 降级可见而不是换错数据：验证结果仍落盘（脚本退回默认样本/跳过用例时的 exit 0 是
        # 事实），但输入缺口写进 `inputs`，Check 发布端据此不给 pass 结论。
        _input_gaps = _inputs
    argv = list(invocation.get("argv") or [])
    cwd = verification.get("cwd") or "."
    workdir = ctx.root if cwd == "." else join(ctx.root, cwd)
    started = records.now_str()
    # Check 的验证在**锁外**执行（`cmd_task_check` 的三段式：锁内准备 → 锁外执行 → 锁内定稿，
    # 实现稿 §2.3.11）；项目配置 `verification_timeout_seconds` 只给单条命令加上界，
    # 未配置（0）即无界——这一档是项目选择，不是机制默认兜底。
    # 开工验证（`tasks._run_start_verifications`）在锁外、共用同一个超时键：顺序上它必须
    # 在所有开工前置之后执行。挂起的开工命令需终止该进程后重入/repair，`status`/`gate`/
    # `inspect` 不取项目锁，仍可读。
    raw_timeout = verification.get("timeout_seconds", None)
    if raw_timeout is None:
        timeout = verification_timeout(ctx.root, task=task)
    elif isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int) or raw_timeout < 0:
        raise CheckError("WF_RECORD_INVALID",
                         {"reason": "verification.timeout_seconds must be an integer >= 0",
                          "verification": verification.get("id"), "got": raw_timeout})
    else:
        timeout = raw_timeout or None
    output = ""
    timed_out = False
    # 验证命令跑在**清理过的环境**里：wf 入口为了自身转交会写入几个 `WF_` 前缀的实现变量，
    # 这些是实现细节，不该出现在被验证程序的环境里
    # （2026-12-08 盲走：一个按 `WF_` 前缀列举环境变量的工具被 wf 自己的变量污染，
    #  连错两轮才定位）。清理面**只覆盖注入面**：项目自己的 `WF_*` 由它自己 set，原样保留
    # （2026-12-11 复核，`clean_verification_env` 是唯一实现）。
    _clean_env = clean_verification_env()
    try:
        result = subprocess.run(argv, cwd=workdir, capture_output=True, text=True, check=False,
                                timeout=timeout, env=_clean_env)
        exit_code = result.returncode
        output = (result.stdout or "") + (result.stderr or "")
        summary = output.strip().splitlines()[-1] if output.strip() else ""
    except subprocess.TimeoutExpired as exc:
        exit_code = None
        timed_out = True
        partial = exc.stdout or exc.stderr or ""
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", "replace")
        output = partial
        summary = f"timed out after {timeout}s"
    except OSError as exc:
        exit_code = None
        summary = f"spawn failed: {exc}"
    ended = records.now_str()
    os.makedirs(log_dir, exist_ok=True)
    # 验证 id 是标识符，不保证是安全文件名：带 `/` 的 id（如 `backend/unit`）会让日志
    # 落到不存在的子目录，测试跑完才在落证据时中断（2026-12-01 盲审 #7）。落点按 id
    # 派生安全文件名，id 本身仍原样记在日志头与记录里。
    log_path = os.path.join(log_dir, f"{_safe_log_name(verification.get('id'))}.log")
    # 日志与 facts 都按秘密边界遮罩；命令参数一并过一遍（argv 可能带内联值）
    masked_argv = redact_argv(argv)
    summary = redact_text(summary)
    log = _log_payload(masked_argv, cwd, exit_code, redact_text(output))
    with open(log_path, "wb") as handle:
        handle.write(log["text"])
    # 超时是"已运行被杀"的失败事实（2026-12-01 第七轮盲审 P2）：与 spawn 失败（确实没跑，
    # not_run）分开——超时计入 failed 后重复超时能触发 debug_repeat 复盘，归档侧事实也不再
    # 误报"未跑"。
    if timed_out:
        status = "failed"
    else:
        status = "passed" if exit_code == 0 else ("not_run" if exit_code is None else "failed")
    return {
        "verification_id": verification.get("id"),
        # 验证定义身份：同 id 但改了 argv/cwd/required 就不是"同一个验证"，红绿不能跨定义配对
        "verification_digest": fingerprint.verification_digest(verification),
        "invocation": dict(invocation, argv=masked_argv) if invocation.get("argv") else invocation,
        "cwd": cwd,
        "input_refs": verification.get("input_refs") or [],
        "required": bool(verification.get("required", True)),
        "started_at": started,
        "ended_at": ended,
        "exit_code": exit_code,
        "status": status,
        "summary": summary,
        "evidence_ref": os.path.relpath(log_path, str(ctx.root)).replace(os.sep, "/"),
        "log_digest": log["digest"],
        "log_bytes": log["bytes"],
        "log_truncated": log["truncated"],
        # 声明输入缺口：脚本退回默认样本/跳过用例时的 exit 0 是事实，但这次验证的结论
        # 建立在不完整输入上——发布端据此不给 pass。
        **({"input_problems": _input_gaps} if _input_gaps else {}),
    }


def _ai_observation_problem(ctx, decision, content_digest):
    """AI 观察证据：路径在项目内、存在、摘要与声明一致；只核事实，不判语义。"""
    observation = decision.get("observation") if isinstance(decision.get("observation"), dict) else {}
    paths = [str(item) for item in (observation.get("paths") or []) if str(item).strip()]
    if not paths:
        return "AI observation requires observation.paths (project-relative files)"
    if content_digest is not None and decision.get("content_digest") != content_digest:
        return "AI observation decision does not bind the current content"
    digests = observation.get("digests") if isinstance(observation.get("digests"), dict) else {}
    root_real = os.path.realpath(ctx.root)
    for item in paths:
        absolute = os.path.realpath(os.path.join(ctx.root, item))
        if not absolute.startswith(root_real + os.sep):
            return f"observation path must stay inside the project: {item}"
        if not os.path.isfile(absolute):
            return f"observation path is missing: {item}"
        current = fingerprint.item(ctx.root, item).get("digest")
        if digests.get(item) != current:
            return f"observation digest does not match current content: {item}"
    return None


def _manual_command(ctx, verification, decisions, anchor, plan, plan_version, content_digest=None,
                    object_ids=None, task=None):
    """manual 验证：只接受明确 choice=passed 的人判 Decision，并把本次锚点核绑到记录。

    决定还必须绑定**人当时看到的交付内容**（`content_digest` = `status` 的
    `delivery.content_digest`；不用 `object_digest`——那是"已批准的规划对象摘要"，两者不能混用）：
    只绑规划版本的话，代码改了、规划没变时旧的 `passed` 会被沿用到未确认的内容上，并被记进
    新 Check 的锚点（2026-11-23 十轮复审 b-1）。
    """
    verification_id = verification.get("id")
    # 声明的本地输入：缺/不可读时，人工决定不能证明"基于该输入"的结论；
    # 有输入时，决定必须绑定**当前**输入身份（不是只看交付内容）。
    input_gaps = declared_input_problems(ctx, verification, task) if task is not None else []
    expected_inputs = (verification_input_digest(ctx, task, verification)
                       if task is not None else None)
    matches = [decision for decision in decisions or []
               if _decision_covers(decision, verification_id, plan, plan_version)
               and _decision_binds(decision, str(verification_id), object_ids)
               and (content_digest is None
                    or decision.get("content_digest") == content_digest)
               and (expected_inputs is None
                    or decision.get("inputs_digest") == expected_inputs)]
    entry = {
        "verification_id": verification_id,
        "verification_digest": fingerprint.verification_digest(verification),
        "invocation": verification.get("invocation"),
        "cwd": verification.get("cwd") or ".",
        "input_refs": verification.get("input_refs") or [],
        "required": bool(verification.get("required", True)),
        "started_at": records.now_str(),
        "ended_at": records.now_str(),
        "exit_code": None,
        "status": "not_run",
        "summary": "manual verification without a passed human decision",
        "evidence_ref": None,
        "inputs_digest": expected_inputs,
        "anchor": {"check_anchor": anchor, "plan_version": plan_version},
    }
    if input_gaps:
        entry["input_problems"] = input_gaps
        entry["summary"] = "manual verification declared input is not usable"
        return entry
    if not matches:
        ambiguous = [decision for decision in decisions or []
                     if _decision_covers(decision, verification_id, plan, plan_version)
                     and not _decision_binds(decision, str(verification_id), object_ids)]
        if ambiguous:
            entry["ambiguous_decision"] = {
                "id": verification_id,
                "targets": _decision_targets(ambiguous[-1], object_ids),
                "reason": "one decision matches multiple human-signed objects",
                "exit": "把该决定拆成每个对象一条（subject 只命中一个 id）后重跑 task-check",
            }
            entry["summary"] = "manual decision matches multiple objects"
            return entry
        stale_inputs = [decision for decision in decisions or []
                        if _decision_covers(decision, verification_id, plan, plan_version)
                        and _decision_binds(decision, str(verification_id), object_ids)
                        and expected_inputs is not None
                        and decision.get("inputs_digest") != expected_inputs]
        if stale_inputs:
            entry["summary"] = ("manual decision was made on different declared inputs "
                                "(inputs_digest mismatch)")
            entry["stale_inputs"] = {
                "decision_inputs_digest": stale_inputs[-1].get("inputs_digest"),
                "current_inputs_digest": expected_inputs,
                "current_inputs": (verification_input_identity(ctx, task, verification)
                                   if task is not None else {}),
            }
            return entry
        stale = [decision for decision in decisions or []
                 if _decision_covers(decision, verification_id, plan, plan_version)]
        if stale:
            entry["summary"] = ("manual decision exists but is not bound to current content "
                                "(content_digest mismatch)")
            entry["stale_decision"] = {
                "content_digest": (stale[-1] or {}).get("content_digest"),
                "current_content_digest": str(content_digest),
            }
            if isinstance(content_digest, _ContentDigestFallback):
                entry["stale_decision"]["content_digest_fallback"] = {
                    "reason": "declared content_paths not all in delivery set",
                    "item": content_digest.fallback_item,
                    "declared": content_digest.fallback_declared,
                    "missing": content_digest.fallback_missing,
                }
        return entry
    decision = matches[-1]
    choice = decision.get("choice")
    entry["decision"] = decision
    entry["evidence_ref"] = decision.get("source")
    entry["summary"] = f"manual decision: {choice}"
    source = str(decision.get("source") or "").strip().lower()
    # AI 可观察证据：路径/摘要可核时接受；语义覆盖仍由 Check 的验收/双轴判断。
    if source.startswith("ai:"):
        if verification.get("observation_allowed") is not True:
            entry["status"] = "not_run"
            entry["summary"] = ("AI observation is not allowed for this verification; "
                                "declare observation_allowed: true in the approved plan")
            return entry
        problem = _ai_observation_problem(ctx, decision, content_digest)
        if problem:
            entry["status"] = "not_run"
            entry["summary"] = f"AI observation rejected: {problem}"
            return entry
        if choice == "passed":
            entry["status"] = "passed"
            entry["summary"] = "AI observation: evidence paths and digests verified"
            return entry
        if choice == "failed":
            entry["status"] = "failed"
            entry["summary"] = "AI observation: evidence paths and digests verified; observed failure"
            return entry
        entry["status"] = "not_run"
        entry["summary"] = f"AI observation choice is {choice!r}; only passed|failed is usable"
        return entry
    # 主观验收结论仍只接受人的 decision（设计稿 §4.6 人签封闭清单）。
    if choice in ("passed", "failed") and source and not source.startswith("human"):
        entry["status"] = "not_run"
        entry["summary"] = (f"manual decision choice is {choice!r} but source is not human:<来源> "
                            "（主观验收只接受人的决定；AI 可观察证据请用 source=ai:observation + observation.paths/digests）")
        return entry
    if choice == "passed":
        entry["status"] = "passed"
    elif choice == "failed":
        entry["status"] = "failed"
    else:
        entry["status"] = "not_run"
        entry["summary"] = f"manual decision choice is {choice!r}; only 'passed' can satisfy a manual verification"
    return entry


# 取值域只在 `wflib/decisions.py` 登记（实现稿 §2.3.11 ①）
EXTERNAL_CHECKED_CHOICES = decisions_mod.domain("external_checked")


def _external_touches_task(root, item, task):
    """该外部提交是否触及本任务批准触碰面（未触及的不构成待决项）。"""
    from . import paths as paths_mod

    from . import tasks as tasks_module

    touch = tasks_module.approved_touch_paths(task)
    changed = list((item or {}).get("paths") or [])
    for path in changed:
        for pattern in touch:
            if paths_mod.match_repo(root, pattern, path, known=changed):
                return True
    return False


def commit_time(root, commit):
    """提交的提交者时间（带时区）；读不到或不可解析返回 None。"""
    proc = subprocess.run(["git", "-C", str(root), "show", "-s", "--format=%cI", str(commit)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        return None
    text = (proc.stdout or "").strip()
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def commit_diff_digest(root, commit):
    """提交补丁的摘要；唯一实现在 `scope.commit_diff_digest`（外部提交 facts 也用它）。"""
    return scope.commit_diff_digest(root, commit)


def _head_contains(root, commit, head):
    """`commit` 是否已在 `head` 里（祖先或相等）：证明运行当时确实包含该提交。"""
    proc = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor",
                           str(commit), str(head)], capture_output=True)
    return proc.returncode == 0


def post_commit_runs(ctx, task, commit):
    """提交之后、当前内容/定义/锚点上**最新一次**通过的运行（草稿候选）。

    草稿与正式判定（`_ai_external_problem`）共用 `_matching_external_runs`：同一验证项在同一
    内容、定义与锚点下的最新可比较运行说了算——最新是失败时，旧通过不再作为候选，草稿不能
    推荐一个正式入口必然拒绝的条目（r3 后续审查 a.5）。

    运行与提交的**相关性**（是否针对该提交影响的行为）仍是 AI 的语义判断，不在候选过滤里。
    """
    floor = commit_time(ctx.root, commit)
    if floor is None:
        return []
    approved = {str(item.get("id")): item for item in ((task.get("plan") or {}).get("verifications") or [])
                if isinstance(item, dict) and item.get("id")}
    content = object_content_digest(ctx, task)
    anchor = _current_anchor_value(ctx, task)
    runs = [item for item in (task.get("execution") or {}).get("verification_runs") or []
            if isinstance(item, dict)]
    found = []
    for vid, item in approved.items():
        matched, _problems = _matching_external_runs(
            runs, vid, fingerprint.verification_digest(item), content, floor, ctx.root, commit,
            check_anchor=anchor)
        if not matched:
            continue
        latest = matched[-1]
        if latest.get("status") != "passed":
            continue
        found.append(latest)
    return sorted(found, key=lambda run: str(run.get("at") or ""))


def _current_anchor_value(ctx, task):
    """当前检查锚点（不可算时返回 None）。

    外部证据核对与草稿候选共用：锚点算不出（基线/配置缺失等）时不额外收紧，
    只按既有四项事实判；真正的锚点缺失由 Check 主流程自己报。
    """
    try:
        anchor, _parts = current_anchor(ctx, task)
    except CheckError:
        return None
    return anchor


def _matching_external_runs(runs, vid, expected_definition, content_digest, floor, root, commit,
                            check_anchor=None):
    """同一验证项中可比较的运行：定义、当前内容、锚点、提交时间与运行前 HEAD 都成立。

    返回 `(matched, problems)`：`matched` 保持记录顺序；`problems` 是该 vid 每条运行
    不成立的原因（只在没有任何匹配运行时用作诊断）。

    `check_anchor` 是**运行当时**的检查锚点：它为旧值时，说明项目配置/spec/规划等规则输入
    已经变了，那条运行证明的是另一套规则下的通过——不能拿来支撑"外部提交无影响"
    （r3 后续审查 a.5）。草稿候选与实际判定共用本函数，两边给出同一份证据资格。
    """
    matched, problems = [], []
    for run in runs:
        if str(run.get("verification_id")) != vid:
            continue
        current = []
        if str(run.get("verification_digest") or "") != expected_definition:
            current.append(f"v:{vid} run definition does not match the approved plan")
        if str(run.get("content_digest") or "") != str(content_digest):
            current.append(f"v:{vid} run content differs from the current delivery")
        if check_anchor is not None and str(run.get("check_anchor") or "") != str(check_anchor):
            current.append(f"v:{vid} run was recorded under a different check anchor; re-run it")
        try:
            at = datetime.datetime.fromisoformat(str(run.get("at") or "").replace("Z", "+00:00"))
        except ValueError:
            current.append(f"v:{vid} run time is unreadable")
        else:
            if at < floor:
                current.append(f"v:{vid} run predates the commit")
        head = str(run.get("head") or "")
        if not head:
            current.append(f"v:{vid} run lacks head (recorded before the head field existed); re-run it")
        elif not _head_contains(root, commit, head):
            current.append(f"v:{vid} run head does not contain the commit")
        if current:
            problems.extend(current)
        else:
            matched.append(run)
    return matched, problems


def _ai_external_problem(decision, item, task, ctx, content_digest):
    """AI 自记「已核对无影响」的机械证据核对；返回 None 表示证据成立。"""
    commit = str((item or {}).get("commit") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return "commit is not a full 40-hex id"
    if str(decision.get("commit") or "") != commit:
        return "decision.commit must equal the challenge commit"
    declared = str(decision.get("diff_digest") or "")
    if not declared:
        return "diff_digest is required for an AI decision"
    actual = commit_diff_digest(ctx.root, commit)
    if not actual or declared != actual:
        return "diff_digest does not match the commit patch"
    floor = commit_time(ctx.root, commit)
    if floor is None:
        return "commit time is unreadable; cannot prove the verification ran after it"
    if content_digest is None:
        content_digest = object_content_digest(ctx, task)
    refs = [str(ref) for ref in decision.get("evidence_refs") or []]
    vids = [ref[2:] for ref in refs if ref.startswith("v:")]
    if not vids:
        return "evidence_refs must name a verification run (v:<id>)"
    approved = {str(item.get("id")): item
                for item in ((task.get("plan") or {}).get("verifications") or [])
                if isinstance(item, dict) and item.get("id")}
    runs = [item for item in (task.get("execution") or {}).get("verification_runs") or []
            if isinstance(item, dict)]
    reasons = []
    for vid in vids:
        approved_item = approved.get(vid)
        if approved_item is None:
            reasons.append(f"v:{vid} is not in the current approved plan")
            continue
        expected_definition = fingerprint.verification_digest(approved_item)
        matched, problems = _matching_external_runs(
            runs, vid, expected_definition, content_digest, floor, ctx.root, commit,
            check_anchor=_current_anchor_value(ctx, task))
        if not matched:
            reasons.extend(problems or [
                f"v:{vid} has no run after the commit on the current content and definition"])
            continue
        # 同一验证在同一内容/定义上的最新可比较运行说了算：较新的失败不能被更早的通过覆盖。
        latest = matched[-1]
        if latest.get("status") != "passed":
            reasons.append(f"v:{vid} latest matching run is {latest.get('status')}; "
                           "re-run after resolving the failure")
            continue
        if latest.get("input_problems"):
            # 声明输入缺失时脚本可能退回默认样本仍 exit 0：这次运行不构成对本次内容的证据。
            reasons.append(f"v:{vid} latest matching run ran with missing declared inputs: "
                           + "; ".join(str(item.get("reason")) for item in latest["input_problems"]))
            continue
        return None
    if reasons:
        return "; ".join(dict.fromkeys(reasons))
    return ("no passed verification run (v:<id>) after the commit, on the current content, "
            "with the approved verification definition")


def _external_checked(item, decisions, task, ctx=None, content_digest=None):
    """是否已有"已核对无影响"的结论：人签，或 AI 附 diff/验证证据。

    2026-12-01 修正（#2/#3，机制代码审查）：
    - 归属决定按**完整提交号**精确匹配——与 projection._adjudicated 同口径（六轮复核 b.7
      已把短前缀匹配认定为缺陷：7 位前缀可能命中另一个提交，外部提交核对被误判"已核对"）。
      当前 schema 的 task-attribute 归一为全长；旧短号不再参与 Check 判定（D1）。
    - "已核对无影响"可由人签（`source=human:*` 直接生效）或 AI 附证据
      （2026-12-02 人裁：全长提交号 + `diff_digest` + 提交之后、当前内容上通过的
      针对性验证 `v:<id>`；任一不满足即本条不生效，facts 记 `ai_evidence_problems`）。
    """
    from . import attestation as _attestation_mod

    problems = []
    commit = (item or {}).get("commit")
    # `task-attribute` 登记过的归属也算"已核对"：否则检查侧给出的出口 2 走不到终点
    # （审查实测：登记进 attribution 后 external_findings 原样重现，因为只看了 trailer）
    for entry in (task or {}).get("attribution", {}).get("decisions") or []:
        if not isinstance(entry, dict):
            continue
        if not commit:
            continue
        recorded = str(entry.get("commit", ""))
        if not recorded:
            continue
        if recorded == commit:
            return True, []
    from . import tasks as _tasks_mod

    plan = (task or {}).get("plan") or {}
    version = _tasks_mod.normalized_plan_version(task or {})
    approval = plan.get("approval") or {}
    approved_digest = approval.get("object_digest")
    for decision in decisions or []:
        if decision.get("choice") not in EXTERNAL_CHECKED_CHOICES:
            continue
        source_value = str(decision.get("source") or "").strip().lower()
        # 签认还必须绑定**它看过的规划**：replan 换了验收口径后，旧规划的"无影响"不能
        # 继续当本轮结论（2026-12-02 盲审 #5）。无版本绑定的签认不消费。
        declared = decision.get("plan_version")
        if declared is not None:
            if str(declared) != str(version):
                problems.append(f"{commit}: plan_version {declared} != current {version}")
                continue
        elif decision.get("object_digest") and approved_digest:
            if decision.get("object_digest") != approved_digest:
                continue
        else:
            problems.append(f"{commit}: plan_version/object_digest binding missing")
            continue
        subject = str(decision.get("subject") or "")
        # 只认**具名提交**的核对：不再接受 "external-changes" 这类整体别名——它没有绑定
        # 任何提交集合，签名之后才出现的提交会沿用旧确认（2026-12-01 盲审 #1）。逐条核对
        # 也是出口本来的说法（"逐条核对影响并给出决定"）。
        mentioned = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])", subject.lower()))
        if not (commit and commit in mentioned):
            continue
        # 一份决定只核一个提交：subject 同时列多个提交号时不能让每个提交各取一遍
        # （2026-12-02 五轮审查 b3；人签清单的"逐条"对 AI 证据同样成立）。
        if len(mentioned) > 1:
            problems.append(f"{commit}: subject names {len(mentioned)} commits; one decision per commit")
            continue
        if source_value.startswith("human"):
            return True, []
        if source_value.startswith("ai"):
            # 2026-12-02 人裁：AI 可在附 diff 摘要与"提交之后、当前内容上通过的验证"时
            # 自记「已核对无影响」；证据不足/不符时本条不生效，人只兜底冲突。
            if ctx is None:
                problems.append("AI evidence cannot be verified without a project root")
                continue
            problem = _ai_external_problem(decision, item, task, ctx, content_digest)
            if problem is None:
                return True, []
            problems.append(f"{commit}: {problem}")
            continue
        # 其他来源（model/local 等）不构成结论
        problems.append(f"{commit}: source must be human:* or ai:*")
    return False, problems


def _acceptance_results(ctx, task, commands, decisions, anchor, content_digest=None):
    from . import tasks as tasks_mod

    plan = task.get("plan") or {}
    object_ids = tasks_mod.human_object_ids(plan, task.get("execution"))
    # 与锚点/回执同源：机械修订沿等价链归一到既有批准版本，不拿 raw plan.version 比。
    plan_version = tasks_mod.normalized_plan_version(task)
    acceptance = plan.get("acceptance") or []
    results = []
    for item in acceptance:
        verification_ids = item.get("verification_ids") or []
        if verification_ids:
            relevant = [command for command in commands if command["verification_id"] in verification_ids]
            statuses = [command["status"] for command in relevant]
            if not relevant:
                conclusion = "pending"
            elif any(command.get("input_problems") for command in relevant):
                # 声明输入缺失：即使命令 exit 0 也不支撑该验收项。
                conclusion = "failed"
            elif any(status in ("failed", "not_run") for status in statuses):
                conclusion = "failed" if "failed" in statuses else "pending"
            else:
                conclusion = "passed"
            results.append(
                {
                    "acceptance_id": item.get("id"),
                    "verification_ids": verification_ids,
                    "decision": None,
                    "conclusion": conclusion,
                    "evidence_refs": [command.get("evidence_ref") for command in relevant if command.get("evidence_ref")],
                }
            )
            continue
        # 直接人判（无 verification_ids 的验收项）同样要绑定交付内容：只比验收项 id + 规划版本
        # 时，代码变了、规划没变也会沿用旧结论（2026-11-23 十一轮复审 b-1）。
        # P3：声明 content_paths 的项按其路径集合算摘要（他项修复不使本项结论失效）。
        item_digest = _verification_content_digest(ctx, task, item, content_digest)
        # 同名 manual 验证项的 id 与直接验收项相同时，一条决定无法区分两处：不消费（防御性
        # 同判据，主守卫在 `run_check_execute` 的执行段之前）。
        ambiguous = str(item.get("id")) in tasks_mod.ambiguous_human_ids(plan, task.get("execution"))
        matches = [] if ambiguous else [
            decision
            for decision in decisions or []
            if _decision_covers(decision, str(item.get("id")), plan, plan_version)
            and _decision_binds(decision, str(item.get("id")), object_ids)
            and decisions_mod.accepts("acceptance_conclusion", decision.get("choice"))
            and (item_digest is None or decision.get("content_digest") == item_digest)
            # 2026-12-01（第三轮盲审 P2）：直接验收默认由人签（空 verification_ids 的验收
            # 只接受人的决定）；下方 `ai_matches` 是 2026-12-11 已有的窄例外——
            # 仅当该验收项显式声明 `observation_allowed: true` 且 AI 给出可核观察时采纳。
            and str(decision.get("source") or "").strip().lower().startswith("human")
        ]
        ai_matches = [] if (ambiguous or matches) else [
            decision
            for decision in decisions or []
            if _decision_covers(decision, str(item.get("id")), plan, plan_version)
            and _decision_binds(decision, str(item.get("id")), object_ids)
            and decisions_mod.accepts("acceptance_conclusion", decision.get("choice"))
            and (item_digest is None or decision.get("content_digest") == item_digest)
            and item.get("observation_allowed") is True
            and str(decision.get("source") or "").strip().lower().startswith("ai:")
            and _ai_observation_problem(ctx, decision, item_digest) is None
        ]
        if matches:
            decision = matches[-1]
            results.append(
                {
                    "acceptance_id": item.get("id"),
                    "verification_ids": [],
                    "decision": decision,
                    "conclusion": decision.get("choice"),
                    "evidence_refs": [decision.get("source")],
                    "anchor": {"check_anchor": anchor, "plan_version": plan_version},
                }
            )
        elif ai_matches:
            decision = ai_matches[-1]
            results.append(
                {
                    "acceptance_id": item.get("id"),
                    "verification_ids": [],
                    "decision": decision,
                    "conclusion": decision.get("choice"),
                    "evidence_refs": ((decision.get("observation") or {}).get("paths") or []),
                    "anchor": {"check_anchor": anchor, "plan_version": plan_version},
                }
            )
        else:
            entry = {
                "acceptance_id": item.get("id"),
                "verification_ids": [],
                "decision": None,
                "conclusion": "pending",
                "evidence_refs": [],
            }
            if ambiguous:
                entry["ambiguous_decision"] = {
                    "reason": "human-signed ids overlap: one decision would cover both",
                    "id": str(item.get("id")),
                    "exit": "task-replan 把重叠的人签项 id 改成互不包含后重新批准",
                }
            else:
                _multi = [decision for decision in decisions or []
                          if _decision_covers(decision, str(item.get("id")), plan, plan_version)
                          and not _decision_binds(decision, str(item.get("id")), object_ids)]
                if _multi:
                    entry["ambiguous_decision"] = {
                        "id": str(item.get("id")),
                        "targets": _decision_targets(_multi[-1], object_ids),
                        "reason": "one decision matches multiple human-signed objects",
                        "exit": "把该决定拆成每个对象一条（subject 只命中一个 id）后重跑 task-check",
                    }
            # 与 manual 同型：已绑定规划但内容摘要不符时给出字段级事实，不把"决定写错"
            # 报成"人没给决定"。
            stale = [decision for decision in decisions or []
                     if _decision_covers(decision, str(item.get("id")), plan, plan_version)]
            if stale:
                entry["stale_decision"] = {
                    "content_digest": (stale[-1] or {}).get("content_digest"),
                    "current_content_digest": str(item_digest),
                }
                if isinstance(item_digest, _ContentDigestFallback):
                    entry["stale_decision"]["content_digest_fallback"] = {
                        "reason": "declared content_paths not all in delivery set",
                        "item": item_digest.fallback_item,
                        "declared": item_digest.fallback_declared,
                        "missing": item_digest.fallback_missing,
                    }
            results.append(entry)
    return results


def _parse_review_notes(path):
    """解析 review notes：共同绑定字段、可选双轴与 TDD 证据分开判定。

    返回 `(parsed, problem)`：
    - 文件不可读/不是对象/缺锚点或内容摘要形状：`(None, problem)`，整份不采用；
    - 共同绑定有效但双轴缺省或为骨架 TODO：`(parsed, None)`，缺轴按未要求；
    - 共同绑定有效但显式双轴字段非法：`(parsed, problem)`，保留绑定有效的
      `tdd_evidence`，双轴不采用并附 `notes_problem`，轴问题只作事实。
    """
    if not path:
        return None, {"reason": "internal review notes missing"}
    # 缺失与"内容不是对象"分开归因（2026-11-27 独立审查）：`load_json` 对不存在的文件返回
    # None，若只报"must be a JSON object"，AI 会去改文件内容而不是改路径——真实原因（相对
    # 进程 CWD 解析不到、文件根本没被读到）被掩盖成格式问题，白跑一轮。
    if not os.path.exists(path):
        return None, {"reason": f"review notes file not found: {path}",
                      "hint": "裸文件名先按任务目录、再按 cwd；带目录的相对路径按 cwd；都没有这份文件——"
                              "按 `task-check --review-notes-draft --out` 回显的落点改名，或改传绝对路径"}
    try:
        data = records.load_json(path)
    except records.RecordInvalid as exc:
        return None, {"reason": f"review notes invalid: {exc}"}
    if not isinstance(data, dict):
        return None, {"reason": "review notes must be a JSON object"}
    # 双轴结论与 TDD 证据都必须绑定**本次交付内容**（2026-12-02 盲审 #4）：这里只核
    # 字段形状；与当前锚点/内容摘要的比对在 `run_check_scope`（`_review_notes_binding_problem`），
    # 失配即整份丢弃（TDD 证据也不能背书旧/别的对象）。
    content_digest = data.get("content_digest")
    if not isinstance(content_digest, str) or not content_digest.startswith("sha256:") or len(content_digest) != 71:
        return None, {"reason": "review notes must bind the delivery content (content_digest)",
                      "content_digest": content_digest,
                      "hint": "用 `task-check --review-notes-draft` 取骨架（已预填 content_digest），"
                              "按当前交付填写结论后重跑"}
    check_anchor = data.get("check_anchor")
    if not isinstance(check_anchor, str) or not check_anchor.startswith("sha256:") or len(check_anchor) != 71:
        return None, {"reason": "review notes must bind the check anchor (check_anchor)",
                      "check_anchor": check_anchor,
                      "hint": "用 `task-check --review-notes-draft` 取骨架（check_anchor 已预填），"
                              "按当前交付与规划填写结论后重跑"}
    parsed = {
        "tdd_evidence": data.get("tdd_evidence"),
        "content_digest": content_digest,
        "check_anchor": check_anchor,
    }
    allowed = REVIEW_AXIS_CONCLUSIONS

    def _axis_placeholder(entry):
        # 草稿里的 `TODO（pass|fail|undecided）` 是“未填”而不是非法结论：按缺轴处理
        # （否则按草稿只补 TDD 证据仍会被拒，2026-12-10 复核）。
        # 非对象**不是**“没填”而是畸形输入：走问题路径，不能被当作省略吞掉。
        if entry is None:
            return True
        if not isinstance(entry, dict):
            return False
        conclusion = entry.get("conclusion")
        return conclusion is None or str(conclusion).startswith("TODO")

    axes = {}
    missing_axes = False
    problem = None
    for axis, entry in (("standard", data.get("standard")),
                        ("requirement", data.get("requirement"))):
        if _axis_placeholder(entry):
            missing_axes = True
            continue
        # 任意 JSON 类型（数组/字符串/布尔）都必须变成可读的输入问题：旧写法对真值非字典
        # 取 `.get()` 会抛 AttributeError，把公开入口打成 internal error（exit 70）。
        if not isinstance(entry, dict) or entry.get("conclusion") not in allowed:
            if problem is None:
                problem = {"reason": f"{axis} axis conclusion missing or invalid",
                           "conclusion": entry.get("conclusion") if isinstance(entry, dict) else None,
                           "type": type(entry).__name__}
            continue
        # 依据必须是实际依据：空或骨架 TODO 占位都不算——占位不得随 pass 入档；
        # 结论取 pass/fail/undecided 都合法（自审结论不阻断 Check，由 Check 按验证/验收判定）。
        basis_problem = review_basis_problem(entry.get("basis"))
        if basis_problem == "missing":
            if problem is None:
                problem = {"reason": f"{axis} axis lacks basis",
                           "field": f"internal_review.{axis}",
                           "hint": "在 review notes 的该轴补 basis（规范/契约/PRD 依据与核对结果）后重跑"}
            continue
        if basis_problem == "placeholder":
            if problem is None:
                problem = {"reason": f"{axis} axis basis is still the skeleton placeholder",
                           "field": f"internal_review.{axis}",
                           "hint": "把骨架 TODO 换成实际依据；不写自审就省略 notes（缺轴按未要求）"}
            continue
        axes[axis] = entry
    if problem is not None:
        # 轴字段问题只否决双轴结论；共同绑定有效的 TDD 证据仍进 Check 定稿。
        parsed["mode"] = "not_required"
        parsed["notes_problem"] = problem
        return parsed, problem
    parsed.update(axes)
    if missing_axes:
        # 没写双轴就不按双轴判失败；缺轴按未要求，TDD 证据仍随 notes 进入定稿。
        parsed["mode"] = "not_required"
    return parsed, None


def _review_notes_binding_problem(review, anchor, parts):
    """notes 必须绑定**本次** Check 的锚点与交付内容。

    只核文件在调用期间没变不够：交付改动后沿用上一轮 notes，旧 pass 会随新锚点写进新
    Check（过期证据背书新内容）。失配按可选输入的输入问题处理（报告并丢弃），不阻断 Check。
    """
    current_content = (parts or {}).get("content_digest")
    declared_content = (review or {}).get("content_digest")
    if current_content and declared_content != current_content:
        return {"reason": "review notes do not bind the current delivery content",
                "field": "content_digest", "declared": declared_content,
                "current": current_content,
                "hint": "交付内容已变：按当前交付重新取 `task-check --review-notes-draft` 骨架填写；"
                        "不写自审就省略 notes"}
    declared_anchor = (review or {}).get("check_anchor")
    if anchor and declared_anchor != anchor:
        return {"reason": "review notes do not bind the current check anchor",
                "field": "check_anchor", "declared": declared_anchor, "current": anchor,
                "hint": "规划/交付/spec/配置变化后旧 notes 不能复用：重新取骨架填写"}
    return None


def inline_self_review(text, anchor, content_digest):
    """轻量任务的内联双轴自评（设计稿 §1.3：结论存在是机制，自审质量是指引）。

    把一句自评同时作为两轴 `pass` 的依据：机制能核的是"结论存在且绑定本次交付"，
    自评内容是否成立由 AI/人判断。任一轴实际不成立时不应跑 Check（写进 findings 先修）。
    """
    normalized = " ".join(str(text or "").split())
    if not normalized:
        return None
    return {
        "mode": "inline",
        "standard": {"conclusion": "pass", "basis": normalized},
        "requirement": {"conclusion": "pass", "basis": normalized},
        "content_digest": content_digest,
        "check_anchor": anchor,
        "text": normalized,
    }


def adopted_internal_review(check, *, current_anchor=None, require_current=False):
    """已采用且绑定当前 Check 的双轴自审结论（只作可见事实，不参与判定）。

    未采用/过期/形状错误/缺依据的 notes 只留在 `internal_review.notes_problem` 与
    `review_notes_problem` 输入问题里，不从这里冒充有效结论；轻量任务缺轴也不补造轴。
    `require_current` 时还要求当前锚点仍等于该 Check 的锚点（交付/规划/spec/配置变化后
    未重检的旧结论不再作为当前事实展示）。
    """
    if not isinstance(check, dict):
        return None
    review = check.get("internal_review")
    if not isinstance(review, dict) or review.get("notes_problem"):
        return None
    anchor = (check.get("anchor") or {}).get("check_anchor")
    content = check.get("content_digest")
    if not anchor or not content:
        return None
    if review.get("check_anchor") != anchor or review.get("content_digest") != content:
        return None
    if require_current and current_anchor != anchor:
        return None
    axes = {}
    for axis in ("standard", "requirement"):
        entry = review.get(axis)
        if entry is None and review.get("mode") == "not_required":
            continue
        if not isinstance(entry, dict):
            return None
        conclusion = entry.get("conclusion")
        if conclusion not in REVIEW_AXIS_CONCLUSIONS:
            return None
        if review_basis_problem(entry.get("basis")):
            return None
        axes[axis] = {"conclusion": conclusion,
                      "basis": " ".join(str(entry.get("basis")).split())}
    if not axes:
        return None
    result = {"check_id": check.get("id"),
              "source": "inline" if review.get("mode") == "inline" else "notes",
              **axes}
    attention = [f"{axis}.{axes[axis]['conclusion']}"
                 for axis in ("standard", "requirement")
                 if axis in axes and axes[axis]["conclusion"] in ("fail", "undecided")]
    if attention:
        result["attention"] = attention
    return result


def _review_notes_digest(path):
    """notes 文件的字节摘要：锁外执行期间被改即让本次结论失效（与锚点同型）。"""
    with open(path, "rb") as handle:
        return "sha256:" + hashlib.sha256(handle.read()).hexdigest()


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------


def _verification_content_digest(ctx, task, item, default_digest=None):
    """该项结论绑定的内容摘要：声明 `content_paths` 时只算这些路径，否则回退全任务交付摘要。

    P3（2026-11-30 修订）：全任务摘要会把无关修复也算进「人没看过的内容」，使未受影响
    验收项的人工结论一并失效（修复循环中人工验收量按轮数×项数放大）。验收项声明
    `content_paths` 后，结论只绑定它自己关心的路径——该项内容未变时结论不因他项修复失效。
    无声明保持旧口径（防旧结论沿用到未确认内容的动机不变）；摘要域限制在交付集合内。
    """
    declared = item.get("content_paths") if isinstance(item, dict) else None
    if not declared:
        return default_digest
    declared = declared if isinstance(declared, list) else []
    # 成员判定用内容域（交付集合 + 实例产物/复用/外部内容）：声明路径必须落在该域内，
    # 否则不能按“剩下的子集”静默缩小绑定域（r10 审查 #32）。
    delivery = set(content_paths(ctx, task))
    # 声明的路径只要有一项不在内容域（typo/已删除/尚未进入交付），就不能按
    # “剩下的子集”静默缩小绑定域——人签的是整组声明路径（2026-11-30 盲审 ②-3）。
    # 回退全任务摘要并带可见标记，由 status 的 item_content_digest_scopes 呈现。
    missing = [p for p in declared if p not in delivery]
    if not declared or missing:
        return _ContentDigestFallback(default_digest, item, missing=missing)
    return fingerprint.content_digest(fingerprint.items(ctx.root, sorted(declared)))


class _ContentDigestFallback(str):
    """回退全任务摘要的可标记子类：判定记录用 facts 呈现回退原因，不静默。"""

    def __new__(cls, value, item, missing=None):
        obj = super().__new__(cls, value or "")
        obj.fallback_item = item.get("id") if isinstance(item, dict) else None
        obj.fallback_declared = list(item.get("content_paths") or []) if isinstance(item, dict) else []
        obj.fallback_missing = list(missing or [])
        return obj


def _decision_covers(decision, subject_id, plan, plan_version):
    """决定必须以「整词」覆盖目标 id，并绑定当前规划（显式版本或批准对象摘要）。"""
    from . import decisions as decisions_mod

    if not decisions_mod.subject_mentions(decision.get("subject"), subject_id):
        return False
    declared = decision.get("plan_version")
    if declared is not None:
        return str(declared) == str(plan_version)
    approval = (plan.get("approval") or {})
    digest = approval.get("object_digest")
    return bool(digest) and decision.get("object_digest") == digest


def _decision_targets(decision, object_ids):
    """该决定在 `object_ids` 里命中的对象（`subject` 按分隔符边界匹配，可能多个）。"""
    if not isinstance(decision, dict) or not object_ids:
        return []
    return [item for item in object_ids if _subject_mentions(decision.get("subject"), item)]


def _step_decision_current(decision, task):
    """新决定和已落盘答复共用当前规划绑定。至少有一个可比的绑定，已有绑定均须匹配。"""
    from . import tasks as _tasks_mod

    version = _tasks_mod.normalized_plan_version(task or {})
    approved = ((task or {}).get("plan") or {}).get("approval") or {}
    approved_digest = approved.get("object_digest")
    declared = decision.get("plan_version")
    digest = decision.get("object_digest")
    if declared is None and not digest:
        return False
    if declared is not None and (not version or declared != version):
        return False
    return not digest or digest == approved_digest


def _decision_binds(decision, target_id, object_ids):
    """一份决定只绑定一个对象：命中集合必须恰好是 `{target_id}`。

    subject 是自由文本，可以同时提到两个互不包含的 id（如 `regional csv totals sign-off`
    同时含 `regional csv totals` 与 `totals sign-off`）；命中多个时该决定不能给任何一方
    作证据（r4 审查 #25）。
    """
    if not object_ids:
        return True
    return _decision_targets(decision, object_ids) == [target_id]


def baseline_approval_problems(ctx, task, delivered):
    """已批 `baseline-apply` 提案的摘要与**当前内容**逐路径比对（2026-12-01 盲审 #1）。

    只核本任务实际交付的路径（`delivered` 取 Check 分类的交付桶）：别的任务改的基线
    不在本任务交付面内，不能因此把本任务判红；本任务交付了却与批准摘要不一致，
    说明人批的是另一版内容。返回 `[{path, approved, current}]`，空列表即一致。
    这是“本任务自己的 baseline-apply 提案 vs 本任务交付路径”的核验；普通任务能否使用
    当前项目配置，由 `tasks.effective_baseline_config()` 统一判定，不在这里另算生效配置。
    """
    applied = task.get("baseline_apply") or {}
    delivered = {str(item) for item in delivered or []}
    changed = []
    for path, digest in (applied.get("digests") or {}).items():
        if str(path) not in delivered:
            continue
        current = (fingerprint.item(ctx.root, path) or {}).get("digest")
        if current != digest:
            changed.append({"path": path, "approved": digest, "current": current})
    return changed


def _spec_coverage(ctx, task, decisions, *, include_hints=True):
    """按「命中 ∪ 策展」逐条核实（设计稿 §6.2、§6.4）。

    两类事实分开处置（2026-12-01 盲审 #4）：
    - **命中但本会话未读全** → `missing_curation`（补读；`--none` 不覆盖命中）；
    - **命中且已读全** → `auto_curated`：机制按当前交付路径登记策展，不再要求单独 `task-curate`；
    - **已读（策展）但过期/extracted/日期不可用** → `stale_curated`，是**事实面**：
      设计稿 §6.4 要求"核实或明确记录依赖但未核实，交 finish 人判"，因此不阻断 Check，
      随 facts 进 finish 预览；人已给 `passed` 决定覆盖该路径时不再列（`unresolved` 为空）。
      此前把这一类与"未策展"同列阻断，而出口指向 `verify resolve`（只接受验收项 id，
      不接受 spec 路径），实际只剩"把不适用/未核实写成 passed"一条路——门禁逼出假签名。
    """
    from . import spec as spec_mod

    paths = object_paths(ctx, task)
    matched, unparsed = spec_mod.match(ctx.root, paths)
    matched_paths = [entry["path"] for entry in matched]
    curated = [entry.get("path") for entry in task.get("curation") or []
               if not entry.get("released") and entry.get("path")
               and not spec_mod.is_structure_file(entry.get("path"))]
    missing, auto_curated = [], []
    declared_none = isinstance(task.get("curation_declared_none"), dict)
    auto_none = bool(declared_none and task.get("curation_declared_none", {}).get("auto"))
    for path in matched_paths:
        if path in curated:
            continue
        if declared_none and not auto_none:
            # 显式 --none 与机制算出的命中冲突：仍阻断，逐条列出规则名。
            missing.append(path)
        else:
            # 机制按当前实际交付路径登记的策展事实；读取由 AI 判断，机制不再证明。
            auto_curated.append(path)

    # 非法 glob 按条失效（设计稿 §6.1）：它只作 warning，不阻断合法条目/其他任务。
    path_warnings = [item for item in unparsed if item.get("kind") == "path"]
    # 元数据坏才可能让规则无法参与策展/读取；命中本任务或已策展的才阻断。
    curated_set = set(curated)
    path_problems = [item for item in unparsed
                     if item.get("kind") == "metadata"
                     and (item.get("matches") or item.get("path") in curated_set)]
    rule_states = []
    seen_problem_paths = {item.get("path") for item in path_problems}
    for path in sorted(set(matched_paths) | curated_set):
        rule = spec_mod.rule_status(ctx.root, path,
                                    matched=(path in set(matched_paths)), depends=True)
        rule_states.append(rule)
        if rule["state"] in ("missing", "unreadable", "frontmatter_invalid",
                             "metadata_invalid", "unroutable"):
            if path not in seen_problem_paths:
                path_problems.append({"path": path, "kind": "metadata",
                                      "matches": path in set(matched_paths),
                                      "state": rule["state"],
                                      "problems": rule["problems"]})
                seen_problem_paths.add(path)
    coverage = {"matched": matched_paths, "curated": sorted(curated_set),
                "auto_curated": auto_curated, "missing_curation": missing,
                "unparsed": [item for item in unparsed if item.get("kind") != "path"],
                "path_warnings": path_warnings, "path_problems": path_problems,
                "rules": rule_states}
    if include_hints:
        coverage.update(spec_verification_hints(ctx, task, matched, curated_set, decisions))
    return coverage


def spec_verification_hints(ctx, task, matched, curated, decisions=()):
    """只读显示规则核实状态，供 status、Check 回显和人在归档前查看。"""
    from . import spec as spec_mod

    matched_paths = [entry["path"] for entry in matched]
    metadata = {}
    for entry in matched:
        metadata[entry["path"]] = entry["metadata"]
    for path in curated:
        if path in metadata:
            continue
        loaded = spec_mod.load_spec(ctx.root, path)
        metadata[path] = (loaded or {}).get("metadata") or {}

    # 提示口径：spec_verify_days 只影响到期提醒，读取活配置，不参与门禁或任务默认值。
    config_data, config_problems = config_mod.load_project_config(ctx.root, allow_missing=True)
    days, period_problem = config_mod.value_of(config_data, config_problems, "spec_verify_days")
    period_problems = [period_problem] if period_problem else []
    config_problems = [item.get("message") if isinstance(item, dict) else item for item in config_problems]
    if days is None:
        # 周期不可用时仍要能列出未核实/到期候选：按发行缺省计算，但结果标记为待核
        days = config_mod.DEFAULTS["spec_verify_days"]
    today = records.utc_now().date()
    needs = []
    for path in sorted(set(matched_paths) | set(curated)):
        verified = (metadata.get(path) or {}).get("verified_at")
        if verified in (None, "extracted"):
            needs.append({"path": path, "reason": "unverified" if verified is None else "extracted"})
            continue
        try:
            stamp = datetime.date.fromisoformat(str(verified))
        except ValueError:
            needs.append({"path": path, "reason": "unparsable-date", "verified_at": verified})
            continue
        if (stamp - today).days > 0:
            needs.append({"path": path, "reason": "future-date", "verified_at": str(verified)})
            continue
        if (today - stamp).days > days:
            needs.append({"path": path, "reason": "expired", "verified_at": str(verified), "days": days})

    from . import tasks as _tasks_mod

    plan = task.get("plan") or {}
    version = _tasks_mod.normalized_plan_version(task)
    # 只有"已读"的条目属于事实面；命中未策展的条目由 missing_curation 单独阻断，
    # 不在这里再算一遍（避免同一缺口两条清单各说一次）。
    stale_curated = [item for item in needs if item["path"] in curated]
    unresolved = [item for item in stale_curated
                  if not any(_decision_covers(decision, item["path"], plan, version)
                             and decisions_mod.canonical("acceptance_conclusion", decision.get("choice")) == "passed"
                             for decision in decisions or [])]
    decisions_used = [decision for decision in decisions or []
                      if any(_decision_covers(decision, item["path"], plan, version)
                             and decisions_mod.canonical("acceptance_conclusion", decision.get("choice")) == "passed"
                             for item in needs)]
    return {"period_days": days, "period_problems": period_problems,
            "needs": needs, "stale_curated": stale_curated, "unresolved": unresolved,
            "config_problems": config_problems,
            "evidence": [{"subject": decision.get("subject"), "at": decision.get("at"),
                          "choice": decision.get("choice")} for decision in decisions_used]}


TDD_EVIDENCE_FIELDS = ("assertion", "red_command_ref", "red_reason", "green_command_ref", "properties")
TDD_PROPERTY_KEYS = ("可红", "确定性", "快速", "可无人执行")


def _command_index(commands):
    index = {}
    for command in commands or []:
        for key in (command.get("verification_id"), command.get("evidence_ref")):
            if key:
                index.setdefault(str(key), []).append(command)
    return index


def verification_run_commands(task):
    """把 `execution.verification_runs` 归一成 command 形状（供红证据消费）。"""
    execution = (task or {}).get("execution") or {}
    found = []
    for entry in execution.get("verification_runs") or []:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        item.setdefault("evidence_ref", entry.get("verification_id"))
        found.append(item)
    return found


def tdd_required_verification_groups(plan):
    """逐条列出显式把 TDD 证据纳入必要验收的验收项验证 id 集合（唯一来源）。

    只有验收项显式声明 `requires_tdd_evidence: true` 才算必要验收；TDD 策略开关
    （`plan.tdd`）只作规划/指引，不单独构成硬要求。每一项都要求可采信红绿证据覆盖
    其引用的至少一个验证 id，不能把多条验收压成一个并集后任选其一。
    """
    groups = []
    for item in (plan or {}).get("acceptance") or []:
        if not isinstance(item, dict) or item.get("requires_tdd_evidence") is not True:
            continue
        ids = sorted({str(ref) for ref in item.get("verification_ids") or [] if str(ref)})
        if ids:
            groups.append(ids)
    return groups


def tdd_required_verification_ids(plan):
    """所有必要验收共享的验证 id（草稿红候选/展示用；无共享则为空）。"""
    groups = tdd_required_verification_groups(plan)
    if not groups:
        return []
    common = set(groups[0])
    for group in groups[1:]:
        common &= set(group)
    return sorted(common)


def tdd_skeleton_verification_ids(plan, task=None):
    """草稿骨架最少需要为哪些验证 id 生成 tdd_evidence 条目（贪心覆盖所有必要验收）。"""
    remaining = [set(group) for group in tdd_required_verification_groups(plan)]
    targets = []
    while remaining:
        first = remaining[0]
        failed = _tdd_failed_candidates(task, plan, sorted(first)) if task else []
        if failed:
            chosen = failed[-1][1]
        else:
            counts = {vid: sum(1 for group in remaining if vid in group) for vid in first}
            chosen = sorted(counts, key=lambda vid: (-counts[vid], vid))[0]
        targets.append(chosen)
        remaining = [group for group in remaining if chosen not in group]
    return targets


def tdd_scope(plan):
    """TDD 红绿是否本次硬要求（唯一谓词）：返回 `(required, applicability)`。

    `required` 只来自批准规划的显式必要验收声明（`acceptance[].requires_tdd_evidence`），
    不由策略开关 `plan.tdd` 推导；适用性仍用于指引与事实投影。Check 定稿、归档门禁、
    draft 骨架共用本函数。
    """
    applicability = (plan or {}).get("tdd_applicability") or "code"
    return bool(tdd_required_verification_groups(plan)), applicability


def _tdd_failed_candidates(task, plan=None, verification_ids=None):
    from . import fingerprint

    plan = plan or ((task or {}).get("plan") or {})
    allowed_ids = ({str(item) for item in verification_ids if str(item)}
                   if verification_ids is not None else None)
    referenced = _referenced_verification_ids(plan)
    current = {}
    for item in plan.get("verifications") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        # 只在 Check 实际会执行的验证项里选：与 `run_check_execute` 同判据——它执行全部
        # 必须运行的验证，`consume_at` 只决定声明/就绪的核对时点，不豁免执行
        # （2026-12-10 复核：可选未引用项跳过；start 时点的必需项**仍会产生本次绿运行**）。
        if not _must_run_verification(item, referenced):
            continue
        if allowed_ids is not None and str(item["id"]) not in allowed_ids:
            continue
        current[str(item["id"])] = fingerprint.verification_digest(item)
    history = [entry for entry in (task or {}).get("check_history") or [] if isinstance(entry, dict)]
    if (task or {}).get("check"):
        history.append(task["check"])
    runs = [command for entry in history for command in entry.get("commands") or []
            if isinstance(command, dict)]
    runs.extend(verification_run_commands(task))
    failed = []
    for command in runs:
        if command.get("status") != "failed" or command.get("exit_code") is None:
            continue
        vid = str(command.get("verification_id") or "")
        if vid not in current:
            continue
        digest = str(command.get("verification_digest") or "")
        # 缺摘要或与当前定义不符：不能证明它属于当前定义，不作为候选（R12 起没有"旧记录"例外）。
        if not digest or digest != current[vid]:
            continue
        stamp = str(command.get("ended_at") or command.get("started_at") or command.get("at") or "")
        failed.append((stamp, vid))
    if not failed:
        return []
    failed.sort()
    return failed


def tdd_red_candidate(task, plan=None, verification_ids=None):
    """机制已知道的红证据候选：返回"当前验证定义下"最近一条历史失败运行的 id。

    红/绿引用的取值本来就是 `verification_id`，所以骨架不需要 AI 手填。但只按 id +
    `failed` 选会踩一个坑：重规划可以保留 id 换命令，旧定义下的失败运行与本次新定义
    的通过运行配不成对（`tdd_evidence_problem` 按 `verification_digest` 核这一点），
    预填它等于让 AI 白跑一轮 Check。这里按**当前 plan 的验证定义摘要**筛候选；
    哪条失败真正复现了目标行为，仍由 AI 判断。

    找不到候选时返回 None，由骨架留 TODO 并给"先跑红"的出口。
    """
    failed = _tdd_failed_candidates(task, plan, verification_ids)
    return failed[-1][1] if failed else None


def _tdd_entry_problem(entry, commands, history_commands=None):
    """TDD 证据结构核对（机制稿 §3.5）：五段齐全；红引用历史失败项、绿引用本次通过项，
    且两者覆盖**同一个验证项**（六轮复核 a.5：只核"一次失败 + 一次通过"能被两条无关命令拼凑）。"""
    if not isinstance(entry, dict):
        return {"reason": "each tdd_evidence entry must be an object"}
    missing = [field for field in TDD_EVIDENCE_FIELDS if not str(entry.get(field) or "").strip()]
    if missing:
        return {"missing": missing}
    # properties 的四个性质是 TDD 自检，不是"填个非空值"：骨架里的 TODO 原样提交必须被拒，
    # 并逐项核对键（2026-12-02 五轮审查 b-A1/C3）。
    properties = entry.get("properties")
    if isinstance(properties, dict):
        for key in TDD_PROPERTY_KEYS:
            value = str(properties.get(key) or "").strip()
            if not value or value.upper().startswith("TODO"):
                return {"reason": "tdd_evidence.properties incomplete or placeholder",
                        "missing": key, "expected": list(TDD_PROPERTY_KEYS)}
    else:
        return {"reason": "tdd_evidence.properties must be a non-placeholder object",
                "expected": list(TDD_PROPERTY_KEYS)}
    for field in ("assertion", "red_reason"):
        if str(entry.get(field) or "").strip().upper().startswith("TODO"):
            return {"reason": f"tdd_evidence.{field} is still the skeleton placeholder",
                    "exits": ["按骨架提示写实际的断言/失败原因"]}
    red_ref = str(entry.get("red_command_ref"))
    green_ref = str(entry.get("green_command_ref"))
    # 「不同运行」不是「引用串不同」：引用可以是 verification_id（同一验证项的两段运行
    # 本来就同名），红取自历史、绿取自本次，两个集合不相交即已保证是两段运行。
    current = _command_index(commands)
    history = _command_index(history_commands)
    # 红绿必须是**真实命令运行**（argv）：人工验收决定的 entry 没有 exit_code，只记人给
    # 的结论；两条人工结果不能充当红绿运行（2026-12-01 盲审 #2——TDD 门禁此前按状态+
    # 验证 id+摘要配对，两次人工验收就能拼出"先红后绿"）。
    green = [item for item in current.get(green_ref) or []
             if item.get("status") == "passed" and item.get("exit_code") is not None]
    if not green:
        return {"reason": "green run not found among current passed command runs (argv with exit_code)",
                "green": green_ref}
    red = [item for item in history.get(red_ref) or []
           if item.get("status") == "failed" and item.get("exit_code") is not None]
    if not red:
        return {"reason": "red run not found among historical failed command runs (argv with exit_code)",
                "red": red_ref, "known_history_refs": sorted(history),
                "exits": ["用同一条 argv 验证先跑出失败（exit_code 非零）并留档，再在本次 Check 里跑出通过"]}
    # 红绿必须覆盖**同一个验证项**：只核"一次失败 + 一次通过"会被互不相关的两条命令拼凑成功
    # （六轮复核 a.5：R22 正例曾以文件内容检查为红、`print(2)` 为绿）。
    green_ids = {str(item.get("verification_id")) for item in green if item.get("verification_id")}
    red_ids = {str(item.get("verification_id")) for item in red if item.get("verification_id")}
    if not green_ids or not red_ids or not (green_ids & red_ids):
        return {"reason": "red and green must cover the same verification (同一验证项先红后绿)",
                "green": green_ref, "red": red_ref,
                "green_verification": sorted(green_ids), "red_verification": sorted(red_ids),
                "exits": ["用同一个 verification_id 先跑出失败、再跑出通过，并分别引用两次运行"]}
    # 同 id 还不够：验证定义（argv/cwd/required/consume_at）改过后，旧的红运行不能证明当前行为
    # （外部报告 b-P1：重规划可保留 id 换命令，旧失败记录会与新的通过记录配成一对）。
    green_digests = {str(item.get("verification_digest")) for item in green
                     if item.get("verification_digest")}
    red_digests = {str(item.get("verification_digest")) for item in red
                   if item.get("verification_digest")}
    if green_digests and not red_digests:
        # 升级前写入的历史运行没有验证定义摘要：**不能证明**它属于当前定义 ⇒ fail-closed。
        # 放行等于让"保留 id、换命令"的旧红测继续给新绿测背书（三轮审查 a-P1）。
        return {"reason": "red run predates verification identity (no verification_digest)"
                          "（无法证明旧失败运行属于当前验证定义，须按当前定义重跑红）",
                "green": green_ref, "red": red_ref,
                "green_digest": sorted(green_digests),
                "exits": ["按当前批准的验证定义重新制造一次失败运行，再用它和本次通过运行配对"]}
    if red_digests and not green_digests:
        return {"reason": "green run lacks verification identity（当前运行的验证定义摘要缺失，记录不完整）",
                "green": green_ref, "red": red_ref,
                "exits": ["重跑 task-check：当前运行必须带 verification_digest"]}
    if green_digests and red_digests and not (green_digests & red_digests):
        return {"reason": "red and green ran under different verification definitions"
                          "（同 id 但命令/工作目录/必需性已变，须按当前定义重新跑红）",
                "green": green_ref, "red": red_ref,
                "green_digest": sorted(green_digests), "red_digest": sorted(red_digests),
                "exits": ["按当前批准的验证定义重新制造一次失败运行，再用它和本次通过运行配对"]}
    # 红必须在绿**之前**：先绿后红（时间倒序）不能证明"失败之后做过验证"（2026-12-02 盲审 #7）。
    red_end = max((str(item.get("ended_at") or "") for item in red), default="")
    green_start = min((str(item.get("started_at") or "") for item in green), default="")
    if red_end and green_start and red_end > green_start:
        return {"reason": "red run must precede the green run (TDD order)",
                "red_ended_at": red_end, "green_started_at": green_start,
                "exits": ["同一验证先跑出失败（exit_code 非零）再跑出通过，保证红的结束早于绿的开始"]}
    return None




def _tdd_entry_covered_ids(entry, current, history):
    red_ref = str(entry.get("red_command_ref"))
    green_ref = str(entry.get("green_command_ref"))
    green = [item for item in current.get(green_ref) or []
             if item.get("status") == "passed" and item.get("exit_code") is not None]
    red = [item for item in history.get(red_ref) or []
           if item.get("status") == "failed" and item.get("exit_code") is not None]
    green_ids = {str(item.get("verification_id")) for item in green
                 if item.get("verification_id")}
    red_ids = {str(item.get("verification_id")) for item in red
               if item.get("verification_id")}
    return green_ids & red_ids


def tdd_evidence_evaluation(evidence, commands, history_commands=None,
                            required_verification_groups=None):
    """逐条采信 TDD 证据并核对必要验收覆盖（Check 与归档门禁共用这一份判据）。

    可选材料中不可采信的条目只记 rejected 事实、不写成有效证据；`blocking` 只由
    必需验收是否被已采信条目覆盖决定（必需证据齐备时，附带无效/有效可选条目都不否决）。
    """
    groups = []
    for group in required_verification_groups or []:
        ids = sorted({str(item) for item in group if str(item)})
        if ids:
            groups.append(ids)
    if evidence is None:
        if groups:
            problem = {
                "reason": "tdd_evidence must be a non-empty array",
                "required_verification_groups": groups,
                "uncovered_acceptance_groups": groups,
            }
            return {"ok": False, "blocking": True, "adopted": [], "rejected": [],
                    "covered_verification_ids": [], "uncovered_acceptance_groups": groups,
                    "required_verification_groups": groups,
                    "problem": problem, "status": "required_missing"}
        return {"ok": True, "blocking": False, "adopted": [], "rejected": [],
                "covered_verification_ids": [], "uncovered_acceptance_groups": [],
                "required_verification_groups": [], "problem": None, "status": None}
    if not isinstance(evidence, list):
        problem = {"reason": "tdd_evidence must be an array of evidence objects",
                   "type": type(evidence).__name__}
        if groups:
            problem.update(required_verification_groups=groups,
                           uncovered_acceptance_groups=groups)
            return {"ok": False, "blocking": True, "adopted": [], "rejected": [],
                    "covered_verification_ids": [], "uncovered_acceptance_groups": groups,
                    "required_verification_groups": groups,
                    "problem": problem, "status": "untrusted"}
        return {"ok": True, "blocking": False, "adopted": [], "rejected": [],
                "covered_verification_ids": [], "uncovered_acceptance_groups": [],
                "required_verification_groups": [], "problem": problem, "status": "untrusted"}
    if not evidence:
        problem = {"reason": "tdd_evidence must be a non-empty array"}
        if groups:
            problem.update(required_verification_groups=groups,
                           uncovered_acceptance_groups=groups)
            return {"ok": False, "blocking": True, "adopted": [], "rejected": [],
                    "covered_verification_ids": [], "uncovered_acceptance_groups": groups,
                    "required_verification_groups": groups,
                    "problem": problem, "status": "untrusted"}
        return {"ok": True, "blocking": False, "adopted": [], "rejected": [],
                "covered_verification_ids": [], "uncovered_acceptance_groups": [],
                "required_verification_groups": [], "problem": problem, "status": "untrusted"}
    current = _command_index(commands)
    history = _command_index(history_commands)
    adopted = []
    rejected = []
    covered = set()
    for index, entry in enumerate(evidence):
        problem = _tdd_entry_problem(entry, commands, history_commands)
        if problem:
            rejected.append({"index": index, "problem": problem})
            continue
        adopted.append(entry)
        covered |= _tdd_entry_covered_ids(entry, current, history)
    uncovered = [group for group in groups if not (covered & set(group))]
    blocking = bool(uncovered)
    if blocking:
        problem = {"reason": "tdd evidence does not cover every acceptance requiring it",
                   "covered_verification_ids": sorted(covered),
                   "required_verification_groups": groups,
                   "uncovered_acceptance_groups": uncovered,
                   "exits": ["为每条 requires_tdd_evidence 验收项提交覆盖其验证 id 的红绿证据条目"
                             "（每条证据覆盖一个验证项，可提交多条）"]}
        if rejected:
            problem["rejected"] = rejected
    elif rejected:
        if len(rejected) == 1 and not adopted:
            problem = dict(rejected[0]["problem"], index=rejected[0]["index"],
                           rejected=rejected)
        else:
            problem = {"reason": "tdd evidence contains untrusted entries",
                       "rejected": rejected, "adopted_count": len(adopted)}
    else:
        problem = None
    if rejected and not adopted:
        status = "untrusted"
    elif blocking:
        status = "uncovered"
    elif rejected:
        status = "partially_adopted"
    else:
        status = "adopted"
    return {"ok": not blocking, "blocking": blocking, "adopted": adopted,
            "rejected": rejected, "covered_verification_ids": sorted(covered),
            "uncovered_acceptance_groups": uncovered,
            "required_verification_groups": groups,
            "problem": problem, "status": status}


def tdd_evidence_problem(evidence, commands, history_commands=None,
                         required_verification_groups=None):
    """TDD 证据事实问题（未采信/覆盖不足）；是否阻断由调用方按 `blocking`/必需覆盖判定。"""
    return tdd_evidence_evaluation(
        evidence, commands, history_commands,
        required_verification_groups=required_verification_groups)["problem"]

def run_check_scope(ctx, task, decisions, review_notes_path, exclusion_entries=None,
                    self_review_text=None):
    """Check 的**锁内准备段**：范围核对、知识兜底、锚点固定（机制稿 §3.5 ①②）。

    这一段只读文件与记录，**不执行任何外部命令**——长操作留给 `run_check_execute()` 在锁外跑
    （机制稿 §4.1「长操作不长期持 OS 锁」）。返回的 state 是后面两段的唯一输入。
    """
    # ① 范围核对
    receipts = _receipts(ctx)
    exclusion_records = []
    classified = scope.classify_candidates(ctx.root, task, receipts=receipts)
    # 人对外来改动的排除（本次声明给出时消费；记录进任务，摘要变化即失效）
    if exclusion_entries:
        new_records, problems = scope.exclusion_records(ctx.root, classified, exclusion_entries)
        if problems:
            raise CheckError("WF_RECORD_INVALID",
                             {"problems": problems,
                              "exits": ["只排除未归属未提交的路径；属本任务的路径在批准触碰面内直接计入交付，"
                                        "已提交的历史改动才用 task-attribute --commit <sha> 裁决归属"]})
        # 排除声明是**人的决定**：准备段先落到内存态、由 state 带到定稿段重放（六轮修复让定稿段
        # 以盘上记录为准，重放是唯一不漏的接法——只写内存态会在重读时丢掉，且前后分类不一致）。
        scope.persist_exclusions(task, new_records)
        exclusion_records = list(new_records)
        classified = scope.classify_candidates(ctx.root, task, receipts=receipts)
    external, external_findings = scope.external_changes(ctx.root, task)
    buckets = classified["buckets"]
    scope_facts = {
        "candidates": len(classified["candidates"]),
        "buckets": {key: buckets[key] for key in ("a", "b", "c", "d", "e", "f")},
        "excluded": classified.get("exclusions") or {},
        # 人签排除后移出交付面的面内未提交路径（并行会话的同面改动；内容再变即回到 e）
        "excluded_in_scope": classified.get("excluded_in_scope") or [],
        # 排除仍有效、但对方又改过的面内路径（内容变化只作提示，不重新判定归属）
        "excluded_content_changed": classified.get("excluded_content_changed") or [],
        "external_changes": external_findings,
        "external_pending": len(external_findings or []),
        # 其他受控 wf 任务在相交路径上的提交：只作事实，不阻断本任务（并行会话各干各的）。
        "other_task_commits": (external or {}).get("controlled") or [],
    }
    # 任务基线不可达：设计稿 §4.2/§5.4 要求走记录锚点核对并由人裁决，不能静默通过
    if (external or {}).get("unreachable"):
        raise CheckError("WF_HISTORY_UNRESOLVED",
                         dict(scope_facts, baseline=(external or {}).get("baseline"),
                              reason="task baseline head is unreachable",
                              exits=["只读核对记录锚点（wf inspect / status）后由人裁决",
                                     "确认基线被重写后重做本任务的锚点/检查",
                                     "如属历史迁移，先按 inspect 核对记录来源与 Git 锚点"]))
    # Check 兜底已策展 spec 的 frontmatter 可解析；覆盖面的 missing/path_problems
    # 由 `_spec_coverage` 另行给出（同一判据不重复实现）。
    from . import spec as spec_mod

    for entry in task.get("curation") or []:
        _path = entry.get("path")
        if not _path or entry.get("released") or spec_mod.is_structure_file(_path):
            continue
        _metadata, _problems = spec_mod.parse_frontmatter(join(ctx.root, _path))
        if _problems:
            raise CheckError("WF_SPEC_INCOMPLETE",
                             {"reason": "curated spec frontmatter is invalid",
                              "path": _path, "problems": _problems,
                              "exits": ["按 .wf/templates/spec/rule.md 修 frontmatter 后重跑 Check"]})
    delivery = scope.delivery_set(ctx.root, task, receipts=receipts, classified=classified)
    covered_expansion = delivery["buckets"]["covered_f"]
    uncovered_expansion = delivery["buckets"]["uncovered_f"]
    if uncovered_expansion:
        # K6 第 4 类：越出批准面的修改必须**先确认后改**；`expand` 确认只覆盖它登记的路径。
        raise CheckError("WF_SCOPE_VIOLATION",
                         dict(scope_facts, out_of_scope=uncovered_expansion,
                              covered_by_authorization=covered_expansion,
                              exits=["回 Plan 扩范围并重新批准",
                                     "先取得未覆盖路径的扩面确认（K6 第 4 类）后再改"]))
    if covered_expansion:
        # 已批准扩面：仍留事实（供预览与判断清单使用），并并入 e 供展示/指纹使用。
        scope_facts = dict(scope_facts,
                           approved_expansion=covered_expansion,
                           buckets=dict(scope_facts["buckets"],
                                        e=sorted(set(scope_facts["buckets"]["e"]) | set(covered_expansion)),
                                        f=[]))
    # 2026-12-04 盲审（r49 P4）：任务策展并依赖、但不在批准触碰面内的 spec，归档后不会入库；
    # 这是可稳定计算的事实，必须报出来（不阻断，但别让它静默消失）。
    _curated_paths = [item.get("path") for item in (task.get("curation") or [])
                      if isinstance(item, dict) and item.get("path")]
    _deliverable_paths = set(scope_facts.get("buckets", {}).get("e") or [])
    curation_outside_delivery = sorted(
        path for path in _curated_paths
        if path and path not in _deliverable_paths
        and path in (classified.get("buckets", {}) or {}).get("c", []))

    if curation_outside_delivery:
        # 这些规则本任务读过/策展过，但不在交付面内 → 归档不会入库。
        # 2026-12-05 盲审（r53 F5）：光打印不算消费点。这里把它接进 `next`，让 AI 在
        # Check 当步就能决定“补进交付面”还是“接受它不入库”，而不是归档后才发现。
        scope_facts = dict(
            scope_facts, curation_outside_delivery=curation_outside_delivery,
            curation_outside_delivery_note=(
                "本任务策展的规则不在交付面内，归档不会入库；要保留就把它写进批准触碰面"
                "（authorize record choice=expand 或回 Plan 改触碰面），否则它只在本机生效"))
    new_since_start = list(classified.get("new_since_start") or [])
    if new_since_start:
        # 2026-12-05 收敛：开工后新出现、面外的未提交路径只作事实，不阻断 Check。
        # 它们不进交付集合/内容指纹/材料/提交；要交付须先 authorize record choice=expand。
        scope_facts = dict(
            scope_facts, unattributed_new=new_since_start,
            # 准备时刻的内容摘要：定稿段据此区分"检查期间被改过"与"只是仍然存在"。
            unattributed_new_digests={path: scope.working_state(ctx.root, path)
                                      for path in new_since_start},
            unattributed_new_note=(
                "开工后新出现、不在批准触碰面内的未提交路径：默认不进交付/指纹/材料/提交；"
                "要交付先 `authorize record` choice=expand；确属他人可写排除声明或由人处置"))
    if buckets["c"]:
        # 开工前就已存在、且不在批准触碰面内的外来未提交路径：默认忽略（设计稿 §4.2，2026-12-02 人裁）。
        # 只报告事实：不进交付集合/内容指纹/审查材料/提交，也不要求人签排除声明；
        # 人明确要求处置时才走排除声明、提交、移走或具名承接。
        # 执行期间**新出现**的路径由上一条（开工快照差）与定稿段的分前/后扫描差异分别接住。
        scope_facts = dict(scope_facts,
                           ignored_foreign=list(buckets["c"]),
                           ignored_foreign_note="开工前已存在、与当前任务无关，默认忽略；需要处置时由人明确要求")
    external_checked = []
    external_unreviewed = []
    ai_evidence_problems = []
    for item in external_findings or []:
        if not _external_touches_task(ctx.root, item, task):
            continue
        checked, problems = _external_checked(item, decisions, task, ctx=ctx)
        if checked:
            external_checked.append(item)
            continue
        external_unreviewed.append(item)
        ai_evidence_problems.extend(problems)
    if external_unreviewed or external_checked:
        # 外部提交的影响判断是 AI 的语义判断：机制只给提交/路径/主题/补丁摘要事实，
        # 不再要求每个提交单独的人签/AI 证据文件。人签或 AI 证据若给出，仍作为
        # `external_checked` 的留痕消费；归属变更用 task-attribute，影响验收回 Plan，
        # 影响既有检查按内容指纹重检。
        scope_facts = dict(
            scope_facts,
            external_checked=external_checked,
            external_unreviewed=external_unreviewed,
            external_unreviewed_note=(
                "触及批准触碰面的未归属提交：用 facts 里的 paths/subject/diff_digest "
                "在 standard/regression 轴判断影响；无影响即继续。归属变更用 "
                "`task-attribute --commit <sha>`，影响验收回 Plan，影响既有检查重检；"
                "人签/AI 证据只作留痕，不是逐提交前置"))
        if ai_evidence_problems:
            scope_facts["external_decision_problems"] = ai_evidence_problems
    if buckets.get("d"):
        # 归属语义存疑：交人裁决，不当通过（机制稿 §3.5 d 档）。
        # 争抢判定由 `scope.classify_candidates` 单次给出（它自己调 `cross_task_conflicts`），
        # 这里不再重复计算——两处各算一次就会漂移。
        # 出口按对象形态条件化（2026-11-27 人裁：§7 条件式全序列）：
        # d 只报命中批准触碰面的路径（"回 Plan 纳触碰面"是空操作）；`handoff.wip` 只由普通任务的
        # stop 与 rework 普通分支写入，所以持有方必然是普通任务、按 stop 的 choice 处置；
        # 报告方若为实例步骤任务，`stop` 不可用，只能 `run pause`（动作来源记录不需要手工释放）。
        # 形态按"在途实例"判：异常终止实例的保留任务按 task 绑定，出口用普通任务支
        # （run pause/resume 对已终态实例必拒；第十四轮复审 F5）。
        run_record = None
        try:
            from . import runs as runs_mod2

            run_record = runs_mod2.load_run(ctx.root, task.get("run_id")) if task.get("run_id") else None
        except Exception:
            run_record = None
        # 实例记录缺失：与 `cli.wip_blockers` 同口径报 history，而不是给一条必失败的 d 档出口
        # （2026-11-28 人裁 §46）。
        if task.get("run_id") and not isinstance(run_record, dict):
            raise CheckError("WF_HISTORY_UNRESOLVED",
                             {"reason": "run record missing for the task's instance",
                              "run_id": task.get("run_id"),
                              "exits": ["先恢复/补齐实例记录（`wf repair`）后重试",
                                        "或由人确认维护进程已结束后按 §5.5 核对工作区与记录"]})
        # 出口的可执行性由**会话绑定形态**决定（第二十四轮 F24-3）：run 绑定的会话用
        # `run pause`（动作来源记录不需要手工释放）；task 绑定的会话用 `stop`/`task-pause`。任务形态
        # （run_id / sequence_changes）只作关联事实，不能替代绑定事实。
        bound_kind = None
        try:
            key = ctx.key(required=False) if hasattr(ctx, "key") else None
            if key:
                from . import session as session_mod3

                bound = session_mod3.object_ref(key)
                if isinstance(bound, dict):
                    bound_kind = bound.get("kind")
        except Exception:
            bound_kind = None
        is_instance = bound_kind == "run"
        if bound_kind is None:
            is_instance = bool(task.get("run_id")) and (not isinstance(run_record, dict)
                                                        or run_record.get("terminal") is None)
        if bound_kind is None and not is_instance:
            # 受控返工 R 不写 run_id，但经 `sequence_changes` 属于在途实例（第二十三轮 F1）：
            # 形态必须按"是否属于在途实例"判，否则 run 绑定的会话会拿到 stop 出口（必报 BINDING_MISMATCH）。
            try:
                from . import runs as runs_mod3
                from . import tasks as tasks_mod3

                for run, path in runs_mod3.iter_runs(ctx.root):
                    if not isinstance(run, dict) or run.get("terminal") is not None:
                        continue
                    candidate = str(run.get("id") or os.path.basename(path)[:-5])
                    if tasks_mod3._task_in_run(task, task.get("id"), candidate, run, ctx.root):
                        is_instance = True
                        break
            except Exception:
                pass
        report_side = ("本任务先 `run pause`（实例任务不支持 `stop`；写权记录不需要手工释放）；其自身未提交交付"
                       "由人在 Git 层处置（提交/反向修正）后用 `task-attribute` 裁决归属，或另立维护任务处理"
                       "（实例内提交入口登记为后续能力）"
                       if is_instance else
                       "本任务先处置自身未提交交付：`stop` 可用，但 subject 只列本任务 e 档路径、"
                       "choice 取 `commit`（需提交授权）/`reverse`/`transfer`，不得 `keep`、"
                       "不得把争抢路径写进 subject（它一并完成暂停）；无自身交付要处置时用"
                       " `task-pause`")
        # R7（2026-12-12）：`run resume` 默认一并恢复本次 `run pause` 暂停的任务——
        # 出口只写"恢复后重跑 task-check"，不再要求多跑一次 `task-resume`。
        resume_side = ("`run resume`（默认连同一并恢复当前任务）→ 重跑 task-check"
                       if is_instance else
                       "`task-resume` → 重跑 task-check")
        raise CheckError("WF_SCOPE_UNRESOLVED",
                         dict(scope_facts, ambiguous_ownership=buckets["d"],
                              cross_task_claims=classified.get("conflicts") or [],
                              # 2026-12-04 盲审（r51 P1）：d 档不都是“被别的任务登记”。
                              # 安装回执窗口里改过框架资产也会落到这里，此时原话与事实相反。
                              reason=("paths claimed by another active task as un-disposed WIP"
                                      if (classified.get("conflicts") or [])
                                      else "框架资产或规则文件与安装登记不一致：去向需人裁一次"),
                              exits=[("先按人裁决定去向：要保留本地修改就把该路径纳入批准触碰面/expand 授权，"
                                      "并在本次提交授权的 commit 条目里逐条列出（规则文件不再有单独确认）；"
                                      "要回到发行版本就还原文件（`git checkout -- <路径>` 或重跑 install）")
                                     if not (classified.get("conflicts") or []) else report_side,
                                     "持有该登记的任务会话处置该路径：`stop` 的 choice 从 `commit`（需人提交授权）/"
                                     "`transfer`（承接方须已批准且覆盖该路径）/`reverse` 中选——`keep` 会重新登记"
                                     "保留 WIP 并挡住承接方",
                                     resume_side,
                                     "由人裁决归属并留痕（`judgments add` kind=归属，`outcome=applied` 只留痕；"
                                     "`escalated` 会进待决并在归档口阻断）：裁决只决定由谁处置，"
                                     "仍走上一出口把该路径移出登记",
                                     "持有方会话已不在（终端关闭/会话结束）：直接带 `--task <id>` 接着做该任务（不需要接管动作）"
                                     "（历史对象事实）后按上一出口处置该路径；绑定历史不明确时 `wf repair` 核对",
                                     # 最轻的一条（2026-12-08 盲审 P2）：路径不在本任务批准面内时，
                                     # 一条排除声明就够，不必去动另一个会话的对象。
                                     "这些路径本就不该由本任务处置（例如通配触碰面把它带进来的）："
                                     "用 `task-check --workspace-exclusion <文件>` 写一份带 `owner_task` 的排除声明"
                                     "（人签 quote/source）后重跑——这是最轻的出口，不需要对方配合",
                                     "WIP 登记残留仍须按上一出口处置"]))
    # 基线正文的模板占位是空壳：治理块齐全也不等于基线可用（终审 P3-4）。
    try:
        with open(os.path.join(str(ctx.root), ".wf", "baseline.md"), "r", encoding="utf-8") as _handle:
            _baseline_text = _handle.read()
    except OSError:
        _baseline_text = ""
    # 2026-12-05 盲审（r56 P4）：模板两种占位都要核（行级与值级 `__WF_REQUIRED__`）。
    _placeholders = [line.strip() for line in _baseline_text.splitlines()
                     if "{{WF_REQUIRED:" in line or "__WF_REQUIRED__" in line]
    if _placeholders:
        raise CheckError("WF_TEMPLATE_INCOMPLETE",
                         dict(scope_facts,
                              reason="baseline still carries template placeholders",
                              file=".wf/baseline.md",
                              markers=_placeholders[:5],
                              exits=["把人要的基线内容写进 .wf/baseline.md、删掉 {{WF_REQUIRED:...}} 与 \"__WF_REQUIRED__\" 占位，"
                                     "经人批准后 baseline-apply 再重跑 Check"]))
    # 2026-12-05 盲审（r56 P2）：初始化/接入任务的唯一目的就是把基线、配置与 spec 骨架
    # 立起来。此前只核 baseline_apply，不核骨架本身——`.wf/spec/` 完全不存在也能“正常归档”，
    # 后续任务按索引读规则时无索引可读，自举链路实际是断的。
    if str(task.get("kind")) in ("initialize", "bootstrap"):
        _spec_root = join(ctx.root, ".wf/spec")
        # 索引是"首次没有集合先读索引"的落点，缺它自举就是断的；两份清单属配套，
        # 缺失只报事实（不阻断），避免把发行模板的选择变成硬门禁。
        _need = [name for name in ("index.md",)
                 if not os.path.isfile(join(_spec_root, name))]
        _optional = [name for name in ("pre-dev-checklist.md", "quality-checklist.md")
                     if not os.path.isfile(join(_spec_root, name))]
        if _need:
            raise CheckError("WF_ACTION_INCOMPLETE",
                             dict(scope_facts,
                                  reason="initialize/bootstrap task must leave the spec skeleton in place",
                                  missing=[".wf/spec/" + name for name in _need],
                                  optional_missing=[".wf/spec/" + name for name in _optional],
                                  exits=["按发行模板补 .wf/spec/{index,pre-dev-checklist,quality-checklist}.md",
                                         "把这三个路径写进批准触碰面（回 Plan 改触碰面后重新批准）再重跑 Check"]))
    # 固定职责的知识写入（本任务经 spec-update 实际写过的 `.wf/spec/**` 等）不需要在批准
    # 触碰面里预先声明：那条前置会重新卡住知识沉淀（设计稿 §6.1、R8）。它们仍受知识通道
    # 自己的校验与 Check 的规则版本锚点约束。
    governance_violations, governance_state = scope.declaration_violations(
        buckets["e"], classified["touch_paths"], ctx.root,
        fixed_duty=scope._spec_update_paths(task, ctx.root),
    )
    if governance_state.get("unavailable"):
        raise CheckError(
            "WF_RECORD_INVALID",
            dict(scope_facts,
                 reason="baseline governance block missing or invalid",
                     file=".wf/baseline.md",
                     governance_unavailable=governance_state.get("problems"),
                     exits=["按 `.wf/templates/baseline.md` 的 `wf-governance:v1` 块补齐 "
                            "paths/reason/decided_by/decided_at，再重跑 Check",
                            "由人确认后走 `baseline-apply` 重建基线（基线变更会要求重检）"]))
    if governance_violations:
        raise CheckError("WF_SCOPE_UNRESOLVED", dict(scope_facts, governance=governance_violations))
    # 治理面实际命中只作提示（2026-12-21 产品裁决）：范围是否已声明仍由
    # declaration_violations 机检；风险/契约是否变化由 AI 判断，不再强迫轻量任务
    # 仅因路径命中就回 Plan 重批 complex。
    if str(task.get("kind")) not in ("initialize", "bootstrap"):
        governance_actual, _governance_state = scope.governance_witnessed(
            buckets.get("e") or [], ctx.root)
        # `.wf/` 控制/知识面有自己的门禁（baseline-apply、spec-update、Check 锚点），
        # 不在这里重复要求复杂审查；业务治理面（构建配置、对外接口、策略文件等）才升复杂。
        governance_actual = [item for item in governance_actual
                             if not str(item.get("path") or "").startswith(".wf/")]
        # 开工前就已脏、且内容未变的治理面路径不是本任务的改动：只作 preexisting 事实，
        # 不因它把轻量任务误升复杂；内容变了（快照摘要不符）仍按实际治理面改动处理。
        _snapshot = task.get("entry_snapshot") if isinstance(task.get("entry_snapshot"), dict) else {}
        _pre_paths = set(_snapshot.get("preexisting_uncommitted") or [])
        _pre_digests = _snapshot.get("preexisting_digests") or {}
        governance_actual = [
            item for item in governance_actual
            if not (str(item.get("path") or "") in _pre_paths
                    and _pre_digests.get(str(item.get("path") or ""))
                    == scope.working_state(ctx.root, str(item.get("path") or "")))]
        if governance_actual:
            scope_facts["governance_actual"] = governance_actual

    # 基线/配置是项目级承诺：普通任务直接编辑它们会绕过 baseline-apply 的人审提案
    # （2026-11-30 盲审 1）。要求本任务有 baseline_apply 记录，且本任务实际交付了这两条路径。
    _baseline_config = [path for path in (buckets.get("e") or [])
                        if str(path) in (".wf/baseline.md", ".wf/project-config.json")]
    if _baseline_config and not task.get("baseline_apply"):
        raise CheckError("WF_ACTION_INCOMPLETE",
                         dict(scope_facts,
                              reason="baseline/config changes require a human-approved baseline-apply proposal",
                              paths=_baseline_config,
                              exits=["先 `baseline-apply --preview` 取 proposal_digest，请人把摘要写进批准决定后应用；",
                                     "再重跑 task-check；不要用直接编辑绕过提案"]))

    # 已批提案的摘要必须与**当前内容**一致（唯一实现见 `baseline_approval_problems`）：
    # 此前只对 initialize/bootstrap 核摘要，普通任务"有 baseline_apply"就放行
    # （2026-12-01 盲审 #1——先批 D1、再直接改成 D2，Check 仍为当前内容产出有效结论，
    # 而人从未批过这版规则）。
    _changed = baseline_approval_problems(ctx, task, buckets.get("e") or [])
    if _changed:
        raise CheckError("WF_SEMANTIC_DECISION",
                         dict(scope_facts,
                              reason="baseline/config changed after the approved proposal",
                              changed=_changed,
                              exits=["重新 baseline-apply 预览+人批当前内容，再重跑 task-check",
                                     "或把内容恢复到已批准摘要"]))

    # ①' 知识兜底：命中未策展由 Check 自动登记（见下）；只有显式 `--none` 与命中冲突、
    # 或命中本任务/已策展条目的元数据损坏才阻断。已读但过期/extracted 的条目是事实面——
    # 设计稿 §6.4 要求"核实或记录依赖但未核实，交 finish 人判"，因此不在这里阻断，
    # 也不再用 `verify resolve`（它只接受验收项 id，不接受 spec 路径）把人逼成
    # 一条假的 passed 决定（2026-12-01 盲审 #4）。
    coverage = _spec_coverage(ctx, task, decisions)
    curation_records = []
    if coverage.get("auto_curated"):
        # 命中且本会话读全：机制登记策展（可推导事实），不让人再跑一次 task-curate。
        from . import tasks as _tasks_mod
        curation_records = _tasks_mod.curation_entries_for_paths(
            ctx, task, coverage["auto_curated"])
        if curation_records:
            task["curation"] = list(task.get("curation") or []) + curation_records
            scope_facts = dict(scope_facts,
                               curation_auto_registered=[entry["path"]
                                                         for entry in curation_records])
    # 到期天数算不出来（`period_problems`）只降级为事实：它只影响"规则是否到期"这条提醒，
    # 不该在没有命中规则时拦住整个 Check；规则本身读不出来（`path_problems`）仍阻断依赖它的工作。
    # `missing_curation` 只作**事实**（2026-12-08 盲审 F1/F2）：命中未策展由 Check 自动登记，
    # 只有显式 `--none` 与命中冲突才阻断；语义判断（这条规则适不适用、读没读）留给 AI。
    # **命中本任务或已策展的元数据错误仍阻断**：那是可稳定核实的坏事实；非法 glob 按条失效。
    _path_problems = coverage.get("path_problems") or []
    _missing_curation = coverage.get("missing_curation") or []
    if _path_problems or _missing_curation:
        # 出口要可执行，先得说清缺什么：把"缺哪几条"提到 facts 顶层（否则 AI 只看到一句
        # 默认出口，不知道修哪条——这是 K10 的落实，不是措辞偏好）。
        missing_paths = sorted({item.get("path") if isinstance(item, dict) else str(item)
                                for item in _missing_curation}
                               | {item.get("path") if isinstance(item, dict) else str(item)
                                  for item in _path_problems})
        exits = []
        if _path_problems:
            exits.append("元数据损坏：按 facts.path_problems 修正对应 spec 的 frontmatter 后重跑 Check"
                         "（到期天数不可用只作提示，不阻断）")
        if _missing_curation:
            exits.append("显式 `--none` 与命中冲突：用 `task-curate --spec <路径> --purpose <依据>` "
                         "选定命中规则后重跑（`--none` 不覆盖机制算出的命中）")
        exits.append("已策展的过期/extracted 规则不阻断 Check：依赖它就先核实（spec-update），"
                     "或按“依赖但未核实”写进 purpose，Finish 由人判")
        raise CheckError("WF_SPEC_INCOMPLETE",
                         dict(scope_facts, spec=coverage, missing=missing_paths,
                              missing_curation=_missing_curation,
                              stale_curated=coverage.get("stale_curated"),
                              period_problems=coverage.get("period_problems"),
                              path_problems=_path_problems, exits=exits))
    if coverage.get("path_warnings"):
        scope_facts = dict(scope_facts)
        warnings = list(scope_facts.get("spec_warnings") or [])
        warnings.append("以下 spec 规则含非法路径条目（已按条失效，合法路径仍生效）："
                        + "、".join(sorted({str(item.get("path")) for item in coverage["path_warnings"]})))
        scope_facts["spec_warnings"] = warnings
    if coverage.get("unparsed"):
        scope_facts = dict(scope_facts)
        warnings = list(scope_facts.get("spec_warnings") or [])
        warnings.append("有 spec 条目元数据不可解析（不阻断，但它可能本应命中本任务）："
                        + "、".join(sorted({str(item.get("path")) for item in coverage["unparsed"]})))
        scope_facts["spec_warnings"] = warnings

    scan_before = fingerprint.items(ctx.root, object_paths(ctx, task))
    # W2-2：Check 流程把已算分类传给锚点计算（与 delivery_set 同型），
    # 不在 anchor_parts 里再扫一轮；classified 变量沿用本函数 ① 段的结果。
    anchor, parts = current_anchor(ctx, task, classified=classified)
    plan = task.get("plan") or {}
    started = records.now_str()      # 本次 Check 的起点（`check.started_at`），供两段共用

    # ①''  实例步骤契约：定义里声明的必做动作/步骤内人判点/验证来源必须有兑现（十轮收敛项）
    contract = check_step_contract(ctx, task, plan, decisions)
    if contract["problems"]:
        raise CheckError("WF_RECORD_INVALID", dict(contract))

    # ② verification.resolve(check)
    unresolved = resolve_verifications(ctx, task, "check")
    if unresolved:
        raise CheckError("WF_VERIFICATION_UNREADY",
                         verification_unready_facts({"consume_at": "check", "unresolved": unresolved}))

    # ③ 双轴 notes 在**执行验证之前**解析：路径错、结论非法、pass 缺 basis 都不该先跑长测
    # 再拒绝。先取字节摘要、再解析，保证状态里的结论对应同一份输入；定稿段重算摘要，
    # 锁外被执行期间被改即让结论失效。
    review_notes_digest = None
    internal_review, review_problem = None, None
    complexity = (plan or {}).get("complexity")
    if self_review_text and review_notes_path:
        raise CheckError("WF_USAGE_INVALID", {
            "reason": "--self-review and --review-notes are mutually exclusive",
            "exits": ["二选一；都不给也可以（双轴 notes 只作指引）"]})
    if review_notes_path:
        try:
            notes_digest = _review_notes_digest(review_notes_path)
        except OSError as exc:
            review_problem = {"reason": "internal review notes unreadable",
                              "path": str(review_notes_path), "error": str(exc)}
            internal_review = {"mode": "not_required", "notes_problem": review_problem}
        else:
            parsed, parse_problem = _parse_review_notes(review_notes_path)
            if parsed is None:
                review_problem = parse_problem
                internal_review = {"mode": "not_required", "notes_problem": review_problem}
            else:
                # 形状合法还不够：必须绑定本次 Check 的锚点与交付内容，否则上一轮的 pass
                # 会随新锚点写进新 Check（过期证据背书新内容）。共同绑定失配时整份 notes
                # （含 tdd_evidence）都不采用；轴字段问题只作事实，保留绑定有效的 TDD 证据。
                binding_problem = _review_notes_binding_problem(parsed, anchor, parts)
                if binding_problem:
                    review_problem = binding_problem
                    internal_review = {"mode": "not_required", "notes_problem": review_problem}
                else:
                    # 被采用的输入（含仅 TDD 证据的 notes）带运行期字节身份：锁外执行期间
                    # 被改即让本次结论失效。
                    internal_review = parsed
                    review_problem = parse_problem
                    review_notes_digest = notes_digest
    elif self_review_text:
        internal_review = inline_self_review(self_review_text, anchor,
                                              (parts or {}).get("content_digest"))
    else:
        internal_review = {"mode": "not_required", "complexity": complexity}

    return {
        "scope_facts": scope_facts,
        "coverage": coverage,
        "governance_violations": governance_violations,
        "anchor": anchor,
        "parts": parts,
        "plan": plan,
        "scan_before": scan_before,
        "started": started,
        "decisions": decisions,
        "review_notes_path": review_notes_path,
        "internal_review": internal_review,
        "review_notes_problem": review_problem,
        "review_notes_digest": review_notes_digest,
        # 本次 Check 新登记的排除声明：定稿段重读任务记录后按它重放（见 `cmd_task_check` ③段）
        "exclusion_records": exclusion_records,
        # 本次 Check 自动登记的策展条目：与排除声明同型，重读记录后必须重放，
        # 否则 prepare/定稿会用"没有这条策展"再判一次（2026-12-07 复核）。
        "curation_records": curation_records,
        # 动作结果由决定派生：定稿段重读记录后按同一份决定重放（与排除声明同型）
        "step_contract": contract,
    }


ACTION_RESULT_FIELD = "result"


def project_file_verifications(ctx, relative):
    """解析项目文件里的 `<!-- wf-verifications:v1 -->` 声明块（机制稿 §2.4）。

    返回 `(entries, problems)`：块缺失/不唯一、JSON 不可解析、条目形状非法都进 problems。
    每项按 §2.3 的验证项最小形状核（id 唯一、invocation argv|manual、consume_at 取值）。
    """
    import json

    absolute = os.path.join(ctx.root, relative)
    try:
        with open(absolute, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return [], [f"unreadable: {exc}"]
    marker = "<!-- wf-verifications:v1 -->"
    count = text.count(marker)
    if count != 1:
        return [], [f"requires exactly one {marker} marker (found {count})"]
    tail = text.split(marker, 1)[1]
    fence = tail.find("```json")
    if fence < 0:
        return [], ["marker must be followed by a json fence"]
    body = tail[fence + len("```json"):]
    close = body.find("```")
    if close < 0:
        return [], ["json fence is not closed"]
    try:
        payload = json.loads(body[:close])
    except ValueError as exc:
        return [], [f"json block is not parseable: {exc}"]
    if not isinstance(payload, dict) or not isinstance(payload.get("verifications"), list):
        return [], ["json block must be an object with a verifications array"]
    raw = payload["verifications"]
    entries = [entry for entry in raw if isinstance(entry, dict)]
    problems = []
    if len(entries) != len(raw):
        problems.append("every verification entry must be an object")
    seen = set()
    for entry in entries:
        vid = entry.get("id")
        if not isinstance(vid, str) or not vid.strip():
            problems.append("verification id missing")
            continue
        if vid in seen:
            problems.append(f"duplicate verification id: {vid}")
        seen.add(vid)
        invocation = entry.get("invocation")
        if not isinstance(invocation, dict) or invocation.get("kind") not in ("argv", "manual"):
            problems.append(f"verification {vid}: invocation kind must be argv|manual")
        elif invocation.get("kind") == "argv":
            argv = invocation.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(token, str) for token in argv):
                problems.append(f"verification {vid}: argv must be a non-empty string array")
        elif not invocation.get("criterion"):
            problems.append(f"verification {vid}: manual 验证项缺少 criterion —— 它必须在 invocation 内"
                            "（{\"invocation\": {\"kind\": \"manual\", \"criterion\": \"人看什么算通过\"}}），"
                            "不是条目顶层")
        if entry.get("consume_at") not in ("start", "check", "finish"):
            problems.append(f"verification {vid}: consume_at must be start/check/finish")
    return entries, problems


def check_step_contract(ctx, task, plan, decisions):
    """实例步骤契约的兑现核对（唯一实现）：必做动作、步骤内人判点、声明验证。

    只核**声明是否被兑现**，不判业务内容：动作"做没做完"由 AI 给出结论（`--decision` 的
    `action_result` 域），人判点由人按声明选项给结论，验证声明要求落点
    （`stored_in.verification_id`）出现在**已批准 plan** 并对齐 `consume_at`。
    验证落点或消费时点缺失时，拒绝消费该契约。
    非实例任务（无 `execution.step`）直接通过——不给普通任务新增门禁。
    """
    from . import decisions as decisions_mod
    from . import tasks as tasks_mod

    execution = task.get("execution") or {}
    step = execution.get("step") or {}
    if not step:
        return {"problems": [], "exits": [], "action_results": [], "human_points": [],
                "applied": []}
    object_ids = tasks_mod.human_object_ids(plan, execution)
    plan_by_id = {str(item.get("id")): item for item in plan.get("verifications") or []
                  if isinstance(item, dict) and item.get("id")}
    approved_ids = set(plan_by_id)
    current_decisions = [item for item in decisions or []
                         if isinstance(item, dict) and _step_decision_current(item, task)]
    action_results, pending_actions, applied = [], [], []
    waived_actions = set()
    current_version = tasks_mod.normalized_plan_version(task)
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        decision = _action_decision(current_decisions, entry["id"], object_ids)
        historical = entry.get("result")
        historical_problem = None
        if historical == "waived" and not isinstance(entry.get("skip"), dict):
            # waived 只对**定义声明可略**的动作成立：没有 skip 声明时，不论 required 取值
            # 都不能把动作结掉，也不能连带移除它的动作级人判点（r3 R3）。
            historical_problem = "waived_requires_skip_declaration"
        elif historical in ("done", "waived"):
            # 已落盘结果必须属于当前规划面；replan 后旧结果不能静默沿用（r3 R3）。
            # 当前 schema 必须带 result_plan_version；缺失按 D1 明确列为待处理，
            # 不用"无 replan 历史"推断它属于当前批准。
            if entry.get("result_plan_version") is None:
                historical_problem = "result_plan_version_missing"
            elif entry.get("result_plan_version") != current_version:
                historical_problem = "result_plan_version_mismatch"
        if decision is not None:
            normalized = decisions_mod.canonical("action_result", decision.get("choice"))
            if normalized is None:
                pending_actions.append({"id": entry["id"], "reason": "decision choice is not registered",
                                        "choice": decision.get("choice"),
                                        "accepted": list(decisions_mod.domain("action_result"))})
                continue
            # 不论 required 取值，waived 都必须有定义声明的 skip（2026-11-28 外审 A1-1
            # 只拦了 required；r3 R3 收紧到与定义校验同一判据）。
            if normalized == "waived" and not isinstance(entry.get("skip"), dict):
                pending_actions.append({"id": entry["id"], "text": entry.get("text"),
                                        "reason": "waived_requires_skip_declaration",
                                        "choice": decision.get("choice"),
                                        "accepted": list(decisions_mod.domain("action_result"))})
                continue
            result = normalized
            action_results.append({"id": entry["id"], "result": result,
                                   "plan_version": current_version,
                                   "decision": {"choice": decision.get("choice"),
                                                "why": decision.get("reason"),
                                                "by": decision.get("by") or decision.get("source"),
                                                "at": decision.get("at")}})
            applied.append({"id": entry["id"], "result": result})
            if result == "waived":
                waived_actions.add(entry["id"])
            continue
        if historical_problem:
            pending_actions.append({"id": entry["id"], "text": entry.get("text"),
                                    "reason": historical_problem,
                                    "historical_result": historical,
                                    "plan_version": entry.get("result_plan_version"),
                                    "current_plan_version": current_version})
            continue
        if historical == "waived":
            waived_actions.add(entry["id"])
        if entry.get("required") and historical in ("pending", None):
            pending_actions.append({"id": entry["id"], "text": entry.get("text")})

    # 动作依赖必须真的成立：下游动作报 done，却引用一个未完成（pending/waived）的
    # 上游动作产物，等于声明了依赖又不兑现（r3 后续审查 a.4）。只看 required 的待办
    # 会让"人拒绝略过、上游仍 pending"的组合通过。
    final_results = {}
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        decided = next((item.get("result") for item in action_results
                        if item.get("id") == entry["id"]), None)
        value = decided or entry.get("result")
        if value:
            final_results[entry["id"]] = value
    from . import runs as runs_mod

    _run_for_deps = None
    _doc_for_deps = None
    _deps_loaded = False

    def _load_deps():
        nonlocal _run_for_deps, _doc_for_deps, _deps_loaded
        if _deps_loaded:
            return
        _deps_loaded = True
        run_id = (task or {}).get("run_id")
        if not run_id:
            return
        _run_for_deps = runs_mod.load_run(ctx.root, run_id)
        if isinstance(_run_for_deps, dict):
            try:
                _doc_for_deps, _bytes = runs_mod.fixed_snapshot(ctx, _run_for_deps)
            except runs_mod.DefinitionError:
                _doc_for_deps = None

    def _waived_source_allows(source_entry, consumer_id, output_id):
        """源动作 waived 时，只有声明的下游替代成立才允许消费方 done。"""
        _load_deps()
        alternative = runs_mod._declared_alternative(_doc_for_deps, source_entry,
                                                     [consumer_id], output_id)
        if not alternative:
            return False
        if alternative.get("mode") == "unused":
            return True
        step_results = (_run_for_deps or {}).get("step_results") or {}
        path, _detail = runs_mod._replacement_path(
            ctx, _doc_for_deps, alternative.get("replacement"), step_results,
            (_run_for_deps or {}).get("inputs") or {}, step_id=step.get("step_id"))
        return bool(path)

    def _done_source_output_missing(source_id, output_id):
        """源动作 done 时核它声明的产物是否真的存在（a.4）。"""
        _load_deps()
        if _doc_for_deps is None:
            return False
        path = runs_mod._action_output_path(_doc_for_deps, source_id, output_id,
                                            (_run_for_deps or {}).get("inputs") or {},
                                            step_id=step.get("step_id"))
        return bool(path) and not os.path.isfile(os.path.join(ctx.root, str(path)))

    action_dependencies = []
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict) or final_results.get(entry.get("id")) != "done":
            continue
        for declared_input in entry.get("inputs") or []:
            if not isinstance(declared_input, dict) or declared_input.get("from") != "action":
                continue
            source_id = declared_input.get("action")
            source_result = final_results.get(source_id)
            if source_result == "waived":
                source_entry = next((item for item in execution.get("actions") or []
                                     if isinstance(item, dict) and item.get("id") == source_id), None)
                if _waived_source_allows(source_entry, entry["id"],
                                         declared_input.get("output")):
                    continue
            if source_result == "done" and not _done_source_output_missing(
                    source_id, declared_input.get("output")):
                continue
            action_dependencies.append({
                "action": entry["id"], "depends_on": source_id,
                "depends_on_result": source_result,
                "output": declared_input.get("output"),
                "reason": ("declared output is missing"
                           if source_result == "done"
                           else "downstream action is done but the action it consumes is not done")})

    # `from: step` 的动作输入：动作标 done 时也要核上游产物真的存在（可略动作的输入
    # 不再作为建任务前置，缺件只能在这里发现，r3 后续审查 a.3）。
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict) or final_results.get(entry.get("id")) != "done":
            continue
        for declared_input in entry.get("inputs") or []:
            if not isinstance(declared_input, dict) or declared_input.get("from") != "step":
                continue
            _load_deps()
            upstream = (_run_for_deps or {}).get("step_results", {}).get(
                declared_input.get("step")) or {}
            output = next((item for item in upstream.get("outputs") or []
                           if isinstance(item, dict)
                           and item.get("id") == declared_input.get("output")), None)
            if upstream.get("kind") == "satisfied" and output and output.get("resolved") \
                    and output.get("path") \
                    and os.path.isfile(os.path.join(ctx.root, str(output["path"]))):
                continue
            if upstream.get("kind") == "skipped" and _doc_for_deps is not None:
                # 上游合法略过时，定义可以为该消费方声明 unused/替代产物；推进侧
                # `_require_upstream_outputs` 已接受，Check 必须用同一解析，否则合法流程
                # 会在 Check 卡死（r3 后续审查 a.3）。
                # 定义允许把 consumer 声明到下游步骤或动作；推进侧按两者都试，
                # Check 也必须用同一候选集，否则按步骤声明的替代会在 Check 被拒。
                alternative = runs_mod._declared_alternative(
                    _doc_for_deps,
                    runs_mod._step_by_id(_doc_for_deps, declared_input.get("step")),
                    [entry["id"], step.get("step_id")], declared_input.get("output"))
                if alternative:
                    if alternative.get("mode") == "unused":
                        continue
                    path, detail = runs_mod._replacement_path(
                        ctx, _doc_for_deps, alternative.get("replacement"),
                        (_run_for_deps or {}).get("step_results") or {},
                        (_run_for_deps or {}).get("inputs") or {},
                        step_id=step.get("step_id"))
                    if path:
                        continue
                    action_dependencies.append({
                        "action": entry["id"], "depends_on": declared_input.get("step"),
                        "depends_on_result": upstream.get("kind"),
                        "output": declared_input.get("output"),
                        "reason": "declared replacement is not available",
                        "detail": detail,
                        "replacement": alternative.get("replacement")})
                    continue
            action_dependencies.append({
                "action": entry["id"], "depends_on": declared_input.get("step"),
                "depends_on_result": upstream.get("kind"),
                "output": declared_input.get("output"),
                "reason": "declared step output is missing"})

    # 步骤级与动作级人判点都是**声明**：只要求"有一条命中 id 的答复"不够，还要答复
    # 真的落在声明的选项域内。动作级此前完全不消费（2026-11-28 外审 A1-1）。
    # 合法略过的动作没有执行对象，但它**声明用于跳过的人判点仍要有答复**：`skip` 把
    # "本次不做"的判断交给那一位人判点，waived 只是执行侧结论，不能替代人的判断
    # （r3 后续审查 a.2；静态校验已要求 `skip.decision_point` 指向真实人判点）。
    waived_points = {}
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict):
            continue
        skip = entry.get("skip") if isinstance(entry.get("skip"), dict) else {}
        point_id = skip.get("decision_point")
        if entry.get("id") in waived_actions and isinstance(point_id, str) and point_id:
            waived_points.setdefault(entry["id"], set()).add(point_id)
    points = []
    seen_points = set()
    for point in execution.get("human_points") or []:
        if (isinstance(point, dict) and isinstance(point.get("id"), str)
                and point["id"] not in seen_points):
            points.append(point)
            seen_points.add(point["id"])
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict):
            continue
        required_points = entry.get("id") not in waived_actions
        skip_point_ids = waived_points.get(entry["id"]) or set()
        for point in entry.get("human_points") or []:
            if not isinstance(point, dict) or not isinstance(point.get("id"), str):
                continue
            if point["id"] in seen_points:
                continue
            if not required_points and point["id"] not in skip_point_ids:
                continue
            points.append(point)
            seen_points.add(point["id"])
    # 已落盘的人判答复要在重检/恢复会话时继续生效：否则 AI 得从旧记录里找回再转录，
    # 找不到就会重复问人。先核规划绑定，再按 subject 唯一匹配人判点。
    recorded_answers = [entry for entry in execution.get("human_decisions") or []
                        if isinstance(entry, dict) and _step_decision_current(entry, task)]
    answers = list(current_decisions) + recorded_answers
    # 略过判点的答复必须是**允许略过**的那一项：定义把该判点的第一个选项约定为正向
    # （机制稿 §7.1）。人答"no"却记录 waived 是自相矛盾，不能按"有答复"放行
    # （r3 后续审查 b.3）。
    skip_point_ids = {point_id for ids in waived_points.values() for point_id in ids}
    missing_points = []
    for point in points:
        answer = next((decision for decision in answers
                       if isinstance(decision, dict)
                       and _decision_binds(decision, str(point["id"]), object_ids)), None)
        choices = point.get("choices") if isinstance(point.get("choices"), list) else []
        accepted = [str(item) for item in choices]
        if answer is None:
            _multi = [decision for decision in answers
                      if isinstance(decision, dict)
                      and _subject_mentions(decision.get("subject"), point["id"])]
            missing_points.append({"id": point["id"], "question": point.get("question"),
                                   "choices": point.get("choices"),
                                   "reason": ("decision matches multiple objects" if _multi
                                              else "no decision")})
            continue
        # 人判点是设计稿 §4.6 人签封闭清单里的决定：机制不核调用者身份，但决定必须**声明**
        # 人来源（human:<来源>），与 manual/直接验收同一形制（2026-12-01 盲审 #1——
        # 此前混合输入没有统一人源校验，模型来源的合法选项也能结掉人判点）。
        _answer_source = str(answer.get("source") or "").strip().lower()
        if _answer_source and not _answer_source.startswith("human"):
            missing_points.append({"id": point["id"], "question": point.get("question"),
                                   "choices": point.get("choices"),
                                   "reason": "decision source is not human:<来源>",
                                   "source": answer.get("source")})
            continue
        choice = answer.get("choice")
        if not isinstance(choice, str) or not choice.strip():
            missing_points.append({"id": point["id"], "question": point.get("question"),
                                   "choices": point.get("choices"),
                                   "reason": "decision lacks choice", "accepted": accepted})
            continue
        if accepted and choice not in accepted:
            missing_points.append({"id": point["id"], "question": point.get("question"),
                                   "choices": point.get("choices"),
                                   "reason": "choice not in declared choices",
                                   "choice": choice, "accepted": accepted})
            continue
        if point["id"] in skip_point_ids:
            if not accepted:
                # 没有选项就无法判断"人是否允许略过"：有答复不等于允许（r3 后续审查 b.5）。
                missing_points.append({"id": point["id"], "question": point.get("question"),
                                       "reason": "skip decision point must declare choices"})
            elif choice != accepted[0]:
                missing_points.append({"id": point["id"], "question": point.get("question"),
                                       "choices": point.get("choices"),
                                       "reason": "skip decision point answer does not allow skipping",
                                       "choice": choice, "affirmative": accepted[0]})

    # 声明 id 是定义侧身份；plan 侧使用任务契约固定的落点 id 和消费时点。
    missing_verifications = []
    invalid_declarations = False
    for item in execution.get("verifications") or []:
        resolved_id, problem = tasks_mod.step_verification_landing(item)
        if problem:
            missing_verifications.append(problem)
            invalid_declarations = True
            continue
        stored = item["stored_in"]
        declared = []
        # existing_project 的落点是一个真实存在的项目文件；文件不存在时不能拿 plan 里
        # "同名同消费时点"的另一条命令抵账（2026-11-28 外审 A2-3）。文件存在还不够：
        # 它必须带 `wf-verifications:v1` 块并**声明这条验证**（机制稿 §2.4「缺项、重复
        # 验证 id 或引用错位即阻断」）——只核存在会让任意同名文件给计划里的验证抵账
        # （2026-12-01 盲审 #2）。
        if stored.get("kind") == "project_file":
            path = stored.get("path")
            if not isinstance(path, str) or not path.strip():
                missing_verifications.append({
                    "id": item.get("id"), "reason": "stored_in {kind: project_file} is missing path",
                    "stored_in": stored})
                continue
            normalized = os.path.normpath(path)
            if os.path.isabs(normalized) or normalized == ".." or normalized.startswith("../"):
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "stored_in {kind: project_file, path} must stay inside the project",
                    "path": path})
                continue
            if not os.path.isfile(os.path.join(ctx.root, normalized)):
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "stored_in {kind: project_file, path} not found",
                    "path": path})
                continue
            entries, block_problems = project_file_verifications(ctx, normalized)
            if block_problems:
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "stored_in project_file does not carry a usable wf-verifications:v1 block",
                    "path": path, "problems": block_problems})
                continue
            declared = [entry for entry in entries if str(entry.get("id")) == resolved_id]
            if len(declared) != 1:
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "the file must declare exactly one verification with this id",
                    "path": path, "expected": resolved_id,
                    "declared": [entry.get("id") for entry in entries]})
                continue
        elif stored.get("kind") == "step_output":
            # `prior_step` 的验证协议也在上游产物文件里。Check 必须重读同一来源：
            # 只核批准时的计划，上游产物被删/改后仍会执行原命令（r3 后续审查 b.1）。
            from . import runs as runs_mod

            path = runs_mod.step_output_source_path(
                ctx, task, stored, consumer_ids=[str(item.get("id")), resolved_id])
            if not path or not os.path.isfile(os.path.join(ctx.root, str(path))):
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "stored_in {kind: step_output} does not resolve to a produced artifact",
                    "stored_in": stored, "path": path})
                continue
            entries, block_problems = project_file_verifications(ctx, str(path))
            if block_problems:
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "stored_in step_output does not carry a usable wf-verifications:v1 block",
                    "path": path, "problems": block_problems})
                continue
            declared = [entry for entry in entries if str(entry.get("id")) == resolved_id]
            if len(declared) != 1:
                missing_verifications.append({
                    "id": item.get("id"),
                    "reason": "the artifact must declare exactly one verification with this id",
                    "path": path, "expected": resolved_id,
                    "declared": [entry.get("id") for entry in entries]})
                continue
        planned = plan_by_id.get(resolved_id)
        if planned is None:
            missing_verifications.append({
                "id": item.get("id"), "reason": "stored_in {verification_id} is not in the approved plan",
                "stored_in": stored, "approved_plan_verifications": sorted(approved_ids)})
            continue
        declared_invocation = declared[0].get("invocation") if declared else None
        declared_cwd = declared[0].get("cwd") if declared else None
        declared_input_refs = declared[0].get("input_refs") if declared else None
        for problem in verification_identity_problems(
                declared_consume_at=item.get("consume_at"), planned=planned,
                declared_invocation=declared_invocation, declared_cwd=declared_cwd,
                declared_input_refs=declared_input_refs):
            missing_verifications.append(dict(problem, id=item.get("id"), resolved=resolved_id))
    problems = []
    exits = []
    if action_dependencies:
        problems.append({"kind": "action_dependencies", "actions": action_dependencies})
        exits.append("先让被依赖的动作结案（done）或改定义去掉这条依赖：下游 done 不能绕过上游未完成")
    if pending_actions:
        problems.append({"kind": "pending_actions", "actions": pending_actions})
        exits.append("对每个必做动作下一条决定：subject 含动作 id、choice=done（已做）；"
                     "choice=waived 仅限定义声明可略（skip）的动作；带当前 plan_version 或批准对象摘要后重跑 task-check")
    if missing_points:
        problems.append({"kind": "missing_human_points", "points": missing_points})
        exits.append("请人按声明的选项给出步骤/动作内人判结论（subject 含该 id、choice 命中 "
                     "choices），带当前 plan_version 或批准对象摘要后用 --decision 重跑 task-check")
    if missing_verifications:
        problems.append({"kind": "declared_verification_not_in_plan",
                         "verifications": missing_verifications,
                         "approved_plan_verifications": sorted(approved_ids)})
        if invalid_declarations:
            exits.insert(0, tasks_mod.STEP_VERIFICATION_REBUILD)
        else:
            exits.append("回 Plan 把定义声明的验证落点 id 与 consume_at 对齐到已批准项并重新批准后重检")
    return {"problems": problems, "exits": exits, "action_results": action_results,
            "human_points": [item.get("id") for item in points],
            "applied": applied, "step": step}


def apply_decisions_to_actions(ctx, task, decisions):
    """把 `action_result` 类决定写进任务记录的内存态（**早于门禁求值**，唯一应用点）。

    `task.work-satisfied` 门禁按 `execution.actions[].result` 判待办，而该结果本身由决定派生：
    若等到 Check 准备段才应用，门禁会先一步把"本次已用决定结掉的动作"报成待办（实测踩到）。
    这里返回契约事实（含 problems），供 Check 准备段与回显共用，不重复推导。
    """
    contract = check_step_contract(ctx, task, task.get("plan") or {}, decisions)
    apply_action_results(task, contract)
    return contract


def record_human_point_decisions(task, decisions):
    """把 Check 期的人判点答复落进 `execution.human_decisions`（机制稿 §1.3 的既有承载位）。

    只记**人来源**、且绑定恰好一个 human_points 对象的决定；模型来源的答复由
    `check_step_contract` 拒绝，不落成"人判记录"（2026-12-01 盲审 #1：此前正式
    Check 记录无法还原人判点的选择、依据与来源）。同一 subject+choice+at 不重复追加。
    """
    from . import decisions as decisions_mod

    execution = task.get("execution") or {}
    point_ids = {str(item.get("id")) for item in execution.get("human_points") or []
                 if isinstance(item, dict) and item.get("id")}
    for entry in execution.get("actions") or []:
        if not isinstance(entry, dict):
            continue
        for item in entry.get("human_points") or []:
            if isinstance(item, dict) and item.get("id"):
                point_ids.add(str(item.get("id")))
    if not point_ids:
        return task
    from . import tasks as _tasks_mod

    object_ids = _tasks_mod.human_object_ids(task.get("plan") or {}, execution)
    existing = execution.setdefault("human_decisions", [])
    for decision in decisions or []:
        if not isinstance(decision, dict):
            continue
        if not _step_decision_current(decision, task):
            continue
        _decision_source = str(decision.get("source") or "").strip().lower()
        if _decision_source and not _decision_source.startswith("human"):
            continue
        targets = [pid for pid in point_ids
                   if decisions_mod.subject_mentions(decision.get("subject"), pid)]
        if len(targets) != 1:
            continue
        if not _decision_binds(decision, targets[0], object_ids):
            continue
        record = {key: decision.get(key) for key in
                  ("source", "at", "subject", "object_digest", "plan_version", "choice", "reason")
                  if key in decision}
        # 首次落盘时补客观绑定：否则后续无法证明该答复属于哪个规划面（六轮 b5）。
        if not record.get("plan_version"):
            _version = _tasks_mod.normalized_plan_version(task)
            if _version:
                record["plan_version"] = _version
        if not record.get("object_digest"):
            _approved = ((task.get("plan") or {}).get("approval") or {}).get("object_digest")
            if _approved:
                record["object_digest"] = _approved
        if any(item.get("subject") == record.get("subject")
               and item.get("at") == record.get("at")
               and item.get("choice") == record.get("choice") for item in existing
               if isinstance(item, dict)):
            continue
        existing.append(record)
    task["execution"] = execution
    return task


def apply_action_results(task, contract):
    """把动作结果写回任务记录（定稿段重读后按同一份决定重放；幂等）。"""
    if not contract or not contract.get("action_results"):
        return task
    execution = dict(task.get("execution") or {})
    actions = [dict(item) if isinstance(item, dict) else item
               for item in execution.get("actions") or []]
    by_id = {item["id"]: item for item in contract["action_results"]
             if isinstance(item, dict) and isinstance(item.get("id"), str)}
    for index, entry in enumerate(actions):
        if not isinstance(entry, dict) or entry.get("id") not in by_id:
            continue
        record = by_id[entry["id"]]
        actions[index] = dict(entry, **{ACTION_RESULT_FIELD: record["result"],
                                        "result_plan_version": record.get("plan_version"),
                                        "result_decision": record["decision"]})
    execution["actions"] = actions
    task["execution"] = execution
    return task


def _action_decision(decisions, action_id, object_ids=None):
    """按动作 id 找决定（`subject` 整词匹配，且只绑定该动作这一个对象）。"""
    for decision in decisions or []:
        if (isinstance(decision, dict)
                and _subject_mentions(decision.get("subject"), action_id)
                and _decision_binds(decision, str(action_id), object_ids)):
            return decision
    return None


def _subject_mentions(subject, target):
    """整词覆盖判定（唯一实现在 `decisions.subject_mentions`）。"""
    from . import decisions as decisions_mod

    return decisions_mod.subject_mentions(subject, target)


def run_single_verification(ctx, task, verification_id):
    """单次验证运行（`task-check --run-verification <id>`）：只跑一条、只记一次运行。

    不产生 Check 结论、不动 `check`/锚点：它给的是**一次运行的运行身份**（验证 id + 定义摘要 +
    退出码 + 日志），供 TDD 的红证据消费（此前红证据只能来自整轮 Check，逼 AI 为取证改开发节奏）。
    """
    from . import tasks as tasks_mod

    plan = task.get("plan") or {}
    declared = [item for item in plan.get("verifications") or []
                if isinstance(item, dict) and str(item.get("id")) == str(verification_id)]
    if not declared:
        raise CheckError("WF_RECORD_INVALID",
                         {"reason": "verification id is not in the approved plan",
                          "verification": verification_id,
                          "approved": [item.get("id") for item in plan.get("verifications") or []
                                       if isinstance(item, dict)],
                          "exits": ["用已批准 plan 里的验证 id", "要新增验证：回 Plan 补齐并重新批准"]})
    verification = declared[0]
    invocation = verification.get("invocation") or {}
    # 运行身份绑定**完整检查锚点**：配置/基线/spec/规划等任一变化都会让旧运行不再适用
    # （2026-12-02 盲审 #7——只比交付内容/定义会让配置变化后的旧通过顶替当前必需验证）。
    anchor, _parts = current_anchor(ctx, task)
    task_dir = _task_dir(ctx, task)
    run_at = records.now_str()
    log_dir = os.path.join(task_dir, "run-logs", run_at.replace(":", "").replace(".", ""))
    if invocation.get("kind") == "manual":
        raise CheckError("WF_USAGE_INVALID",
                         {"reason": "manual verification has no command to run",
                          "verification": verification_id,
                          "exits": ["人工验收结论走 task-check --decision（choice=passed/failed）",
                                    "只有命令型验证可以用 --run-verification"]})
    # 内容摘要必须在**运行前**取：命令可能改写交付文件，运行后再取会把"执行时看到的内容"
    # 记成运行后的内容，审计/后续判据因此可能把旧运行挂到新交付上（2026-12-02 盲审 #4）。
    content_digest = object_content_digest(ctx, task)
    # HEAD 必须在**运行前**取：运行期间别处合入的提交不能被记成"这次运行已看到"的
    # 证据（2026-12-02 六轮审查 b3）。
    head_before = scope.head(ctx.root)
    command = _run_argv(ctx, task, verification, log_dir)
    execution = dict(task.get("execution") or {})
    runs = [item for item in execution.get("verification_runs") or [] if isinstance(item, dict)]
    entry = {key: command.get(key) for key in
             ("verification_id", "verification_digest", "invocation", "cwd", "exit_code",
              "status", "started_at", "ended_at", "log", "evidence_ref", "input_problems")}
    entry["at"] = run_at
    # 记录本次运行对应的**内容摘要**：作为运行事实供审计与 check 命令身份核对。
    # 2026-12-02 二次审查 a2：Check **不再**复用该运行作正式证据——锚点只覆盖交付/
    # 定义/规划，命令实际读取的输入不在其中，复用会把"输入已变"判成通过。
    entry["content_digest"] = content_digest
    # 会话标识记录"这条运行发生在哪个会话"，供审计与身份核对；它不构成复用许可。
    entry["session_key"] = ctx.key()
    entry["check_anchor"] = anchor
    # 运行时的 HEAD：外部提交证据用它证明"运行当时已包含该提交"——只比提交者时间
    # 会把别处产生、稍后才进入当前分支的提交错认成已验证（2026-12-02 五轮审查 a3）。
    entry["head"] = head_before
    entry["log_digest"] = command.get("log_digest")
    runs.append(entry)
    execution["verification_runs"] = runs
    task["execution"] = execution
    return task, entry


def run_check_execute(ctx, task, state, *, skip_manual=False, only_manual=False):
    """Check 的**锁外执行段**：逐条跑已批准的验证命令（机制稿 §4.1）。

    只做执行与取证；不判 pass、不写记录。何时回锁、回锁后如何重核由调用方负责。
    """
    anchor = state["anchor"]
    plan = task.get("plan") or {}
    decisions = state["decisions"]
    from . import tasks as tasks_mod_guard

    conflict_ids, conflict_pairs, conflict_exits = tasks_mod_guard.human_id_conflict(
        plan, task.get("execution"))
    if conflict_ids:
        # 遗留计划/固定定义（批准早于该判据）：重叠的人签项无法用一条决定区分，消费任何
        # 一侧都是错误结论。fail-closed 停在执行段之前；出口按冲突对的来源分档
        # （r1 R1-02 / r5 #26 / r6 #26）。
        raise CheckError("WF_RECORD_INVALID", {
            "reason": "plan has human-signed items one decision would cover together",
            "ids": conflict_ids,
            "pairs": conflict_pairs,
            "exits": conflict_exits,
        })
    task_dir = _task_dir(ctx, task)
    log_dir = os.path.join(task_dir, "check-logs",
                           state["started"].replace(":", "").replace(".", ""))
    commands = []
    object_ids = tasks_mod_guard.human_object_ids(plan, task.get("execution"))
    declared = plan.get("verifications") or []
    referenced = _referenced_verification_ids(plan)
    for verification in declared:
        if not _must_run_verification(verification, referenced):
            continue
        # consume_at 只决定「声明与就绪的核对时点」，不豁免必需业务验证在 Check 中执行（机制稿 §3.5）
        invocation = verification.get("invocation") or {}
        if invocation.get("kind") == "manual":
            if skip_manual:
                continue
            from . import tasks as tasks_mod
            commands.append(_manual_command(ctx, verification, decisions, anchor, plan,
                                            tasks_mod.normalized_plan_version(task),
                                            _verification_content_digest(
                                                ctx, task, verification,
                                                (state.get("parts") or {}).get("content_digest")),
                                            object_ids=object_ids, task=task))
        else:
            if only_manual:
                continue
            # Check 一律**现场重跑**必需验证（2026-12-02 二次审查 a2）：`--run-verification`
            # 的记录只覆盖交付内容/定义/锚点，命令实际读取的输入不在锚点里；复用旧通过会把
            # "输入已变、现在会失败"的验证判成通过。单次运行仍是红证据与取证入口，但不作
            # Check 的正式证据。
            commands.append(_run_argv(ctx, task, verification, log_dir))

    return commands


def run_check_finish(ctx, task, state, commands):
    """Check 的**锁内定稿段**：双轴审查、结束前重算范围与锚点、组装检查记录（机制稿 §3.5 ④⑤）。"""
    scope_facts = state["scope_facts"]
    coverage = state["coverage"]
    governance_violations = state["governance_violations"]
    anchor = state["anchor"]
    parts = state["parts"]
    plan = state["plan"]
    scan_before = state["scan_before"]
    started = state["started"]
    decisions = state["decisions"]
    review_notes_path = state["review_notes_path"]
    internal_review = state.get("internal_review")
    review_problem = state.get("review_notes_problem")
    review_notes_digest = state.get("review_notes_digest")
    # 只重核**已被准备段采用**的 notes 快照：锁外执行期间被改即让本次结论失效。
    # 不可读/不合法/与当前锚点或内容不匹配的 notes 已在准备段记 `review_notes_problem`
    # 且不采用，定稿段不再读路径——路径笔误不能把验证定稿打断。
    if review_notes_digest and review_notes_path:
        try:
            current_digest = _review_notes_digest(review_notes_path)
        except OSError as exc:
            raise CheckError("WF_CHECK_STALE",
                             {"reason": "review notes unreadable at finish",
                              "path": review_notes_path, "error": str(exc)}) from exc
        if current_digest != review_notes_digest:
            # 锁外执行期间文件被改：本次的结论不再对应该输入（与锚点/扫描同型）。
            raise CheckError("WF_CHECK_STALE",
                             {"reason": "review notes changed during check",
                              "path": review_notes_path})
    # 结论必须对应**本次交付内容**：notes 的内容摘要与本次 Check 的 content_digest 不一致
    # （修复后沿用旧文件）即拒，不能把旧结论写进新锚点（2026-12-02 盲审 #4）。
    tdd_evidence = (internal_review or {}).get("tdd_evidence")
    # TDD 证据是否必要验收只由批准规划的显式验收声明决定（`requires_tdd_evidence`）；
    # 策略开关 `plan.tdd` 与适用性只作指引/事实。谓词唯一实现：`tdd_scope`。
    tdd_required, tdd_applicability = tdd_scope(plan)
    tdd_required_ids = tdd_required_verification_ids(plan)
    tdd_required_groups = tdd_required_verification_groups(plan)
    history_entries = list(task.get("check_history") or [])
    if task.get("check"):
        history_entries.append(task["check"])  # 本次即将被替换的旧检查同样是历史
    history_commands = [command for entry in history_entries for command in entry.get("commands") or []]
    # 单次验证运行（`task-check --run-verification`）也是历史运行：红证据不必来自整轮 Check
    history_commands.extend(verification_run_commands(task))
    # 红绿证据逐条采信：必需验收只按“已采信条目是否覆盖每条必要验收”判定；可选材料中
    # 不可采信的条目只记 rejected 事实，不否决已满足的必需验收。
    tdd_eval = None
    if tdd_required or tdd_evidence is not None:
        tdd_eval = tdd_evidence_evaluation(
            tdd_evidence, commands, history_commands,
            required_verification_groups=tdd_required_groups if tdd_required else None)
    tdd_problem = tdd_eval["problem"] if tdd_eval else None

    # R21：结束前重算完整范围核对（分类/外部变更/治理面），变化即不判 pass
    reclassified = scope.classify_candidates(ctx.root, task, receipts=_receipts(ctx))
    # 开工后才出现/内容变化的面外路径可能在验证期间才产生：定稿段与准备段同判据，
    # 不能只比路径分桶（桶不变、内容已变时旧比较看不出来；2026-12-02 五轮审查 a2）。
    new_after = list(reclassified.get("new_since_start") or [])
    # 准备段已把面外新路径作为事实放行（不进交付/指纹/材料）。定稿段只拦**检查期间新出现
    # 或内容变化**的那部分：准备时就在、且摘要未变的路径不能因为"仍然存在"被判陈旧——
    # 否则准备段放行、定稿段拒绝，同一批文件得到两个结论（2026-12-05 复核）。
    known_digests = dict(scope_facts.get("unattributed_new_digests") or {})
    appeared_during_check = [
        path for path in new_after
        if path not in known_digests
        or known_digests.get(path) != scope.working_state(ctx.root, path)
    ]
    # 面外新路径不进交付/指纹/材料/提交，对本次结论没有影响：检查期间出现/变化只作事实，
    # 不再判陈旧（2026-12-05 复核：否则别的会话正常推进就会让本次 Check 白跑）。
    if appeared_during_check:
        scope_facts = dict(
            scope_facts, unattributed_new_during_check=appeared_during_check,
            unattributed_new_during_check_note=(
                "检查期间出现或变化的开工后面外路径：不进交付/指纹/材料/提交；"
                "要交付须先 `authorize record` choice=expand"))
    external_after, external_after_findings = scope.external_changes(ctx.root, task)
    if (external_after or {}).get("controlled"):
        scope_facts = dict(scope_facts,
                           other_task_commits=(external_after or {}).get("controlled") or [])
    governance_after, governance_state_after = scope.declaration_violations(
        reclassified["buckets"]["e"], reclassified["touch_paths"], ctx.root
    )
    # 比**影响本任务判定**的桶：c（开工前外来/其他任务的控制记录，默认忽略）与 b（控制
    # 记录）不参与；f 必须参与——准备段核过 uncovered_f，验证期间新增的越界改动同样要拦，
    # 否则"归属本任务但触及未批准路径"的改动会被静默放过（2026-12-05 复核）。
    scope_after = {
        "buckets": {key: reclassified["buckets"][key] for key in ("a", "d", "e", "f")},
        "external_changes": external_after_findings,
        "governance": governance_after,
    }
    if scope_after != {"buckets": {key: scope_facts["buckets"][key] for key in ("a", "d", "e", "f")},
                       "external_changes": scope_facts["external_changes"],
                       "governance": governance_violations}:
        raise CheckError("WF_CHECK_STALE",
                         {"reason": "检查期间范围核对结论发生变化",
                          "before": {"buckets": {key: scope_facts["buckets"][key] for key in ("a", "d", "e", "f")},
                                     "external_changes": scope_facts["external_changes"],
                                     "governance": governance_violations},
                          "after": scope_after})

    scan_after = fingerprint.items(ctx.root, object_paths(ctx, task))
    if scan_after != scan_before:
        before_map = {entry["path"]: entry for entry in scan_before}
        changed = [entry["path"] for entry in scan_after
                   if before_map.get(entry["path"]) != entry]
        raise CheckError("WF_CHECK_STALE",
                         {"reason": "检查期间对象发生变化（扫描前后不一致）", "changed": changed})

    # ⑤ 写结果与指纹（锚点在 ② 之前固定，扫描前后不一致即不判 pass）
    acceptance_results = _acceptance_results(ctx, task, commands, decisions, anchor,
                                             (state.get("parts") or {}).get("content_digest"))
    # 声明输入缺失的验证：脚本退回默认样本/跳过用例仍可能 exit 0，但那不是对**本次交付**
    # 的验证——按未通过处理（事实仍完整落盘，见 command.input_problems）。
    failed_commands = [command for command in commands
                       if command["status"] in ("failed", "not_run")
                       or command.get("input_problems")]
    acceptance_failed = [item for item in acceptance_results if item["conclusion"] != "passed"]
    # 自审 notes 的结论（pass/fail/undecided）只作记录事实，**不进入通过判据**：
    # Check 通过只看必要验证、验收与已批准规划要求的 TDD 证据（设计稿 §6.5）；
    # 未要求 TDD 时，可选的 tdd_evidence 即使不可采信也不阻断。
    passed = (not failed_commands and not acceptance_failed
              and (tdd_eval["ok"] if tdd_required else True))
    check_id = f"{records.utc_now().strftime('%Y%m%d')}-{uuid.uuid4().hex}"
    check = {
        "id": check_id,
        # parts 是"失配时列出差异"的第二端（机制稿 §3.5）：与 check_anchor 同源写入的快照。
        "anchor": {"check_anchor": anchor, "rule_version": ctx.rule_version(), "parts": dict(parts)},
        "paths_digest": parts["paths_digest"],
        "content_digest": parts["content_digest"],
        "started_at": started,
        "ended_at": records.now_str(),
        "result": "pass" if passed else "fail",
        "commands": commands,
        "acceptance_results": acceptance_results,
        "internal_review": internal_review,
        "tdd_evidence": (tdd_eval["adopted"] if tdd_eval and tdd_eval["adopted"] else None),
        "tdd_applicability": tdd_applicability,
        "invalidation": None,
        "scope_check": dict(
            scope_facts,
            buckets={key: ([path for path in values
                            if path not in scope.installed_asset_paths(ctx.root)]
                           if key in ("a", "b") else values)
                     for key, values in (scope_facts.get("buckets") or {}).items()}),
        "spec_review": coverage,
        "governance": {"violations": governance_violations},
    }
    if tdd_problem is not None:
        # 未采信/不可核：原因与状态随记录落盘，不静默当成有效证据。
        check["tdd_evidence_problem"] = tdd_problem
        check["tdd_evidence_status"] = tdd_eval["status"]
    # 实例步骤产物的**被核字节**随 Check 固定：归档后的推进/收尾拿不到 Check 现场，
    # 用这份摘要作比对基准，才不会把"归档后、推进前被替换"的版本当基准
    # （r3 后续审查 b.3）。
    from . import runs as _runs_mod

    _artifact_paths = _runs_mod.task_step_artifact_paths(ctx, task)
    check["step_artifact_digests"] = {
        item["path"]: item["digest"]
        for item in fingerprint.items(ctx.root, _artifact_paths) if item.get("digest")}
    # 发布端与消费端复用同一份结构校验（机制稿 §3.5/§11.2）：不写出一个 Finish 门禁
    # 会按缺证据拒绝的 pass（2026-11-28 外审 A1-3）。
    if check["result"] == "pass":
        problems = validate_check_result(task, check)
        if problems:
            raise CheckError("WF_CHECK_FAILED",
                             {"reason": "check would not survive the finish gate",
                              "problems": problems,
                              "exits": ["按 problems 补齐双轴 basis / 验证记录后重跑 task-check",
                                        "不要用同一份记录继续 archive"]})
    facts = {
        "check": check_id,
        "failed_commands": failed_commands,
        "acceptance": acceptance_failed,
        "internal_review": review_problem,
        "tdd": tdd_problem,
        "tdd_required": tdd_required,
        "tdd_required_verification_ids": tdd_required_ids,
        "tdd_required_verification_groups": tdd_required_groups,
        "tdd_evidence_status": check.get("tdd_evidence_status"),
        "object_paths": object_paths(ctx, task),
        # vendor_dirty 消费点（2026-11-21 批C）：结束前重分类的 v 桶如实上抛——
        # task-check facts 与归档收尾都能看到，人据此确认归属（回源仓库立项），不阻断。
        "vendor_dirty": reclassified["buckets"]["v"],
        # b-1（九轮→十轮 b-1）：开工前已存在的交付路径经 Check facts 正常回传——
        # 否则 check→task-check facts 断链，AI 无法从正常 Check 结果获知需确认归属。
        "preexisting_in_scope": reclassified.get("preexisting_in_scope") or [],
        # 未提交的验证输入：本次绿是在含这些字节的共享工作树上取得的，它们不一定进交付提交。
        # 只报事实与出口；是否接手该输入、或换无它条件重跑，由 AI 判断后交同一份提交授权确认。
        "verification_inputs": _verification_input_facts(ctx, task),
    }
    if facts["verification_inputs"].get("missing"):
        facts["verification_inputs_note_missing"] = (
            "已声明的验证输入不在工作树（见 verification_inputs.missing）：验证可能回退默认样本"
            "或跳过相关用例而仍绿。是否还支撑对应验收由你判断（补回输入、改验证或如实说明）")
    if facts["verification_inputs"]["uncommitted"]:
        facts["verification_inputs_note"] = (
            "已声明的验证输入中，有未提交路径（见 verification_inputs.uncommitted）："
            "它们不随交付提交，从提交检出后相关验证可能失败。确实依赖就把它纳入交付"
            "（批准触碰面 + 提交授权），或在没有它的条件下重跑相关验证；都不做也可以继续，"
            "但别把这次绿当成交付提交可复现。未声明的输入（测试导入的模块、被 .gitignore "
            "忽略的本地 fixture 等）不在本列表的覆盖面里——空列表也不证明交付提交能独立复现")
    # 决定绑定的是旧交付内容（stale_decision）：真正的动作是**重出决定骨架并按新内容重填**，
    # 不是改代码或再跑一遍同一条 Check（2026-12-13 冷启动实测：命令面只给通用出口，
    # AI 只能从 acceptance[].stale_decision 反推这一步）。
    _stale_decisions = [item for item in list(acceptance_failed) + list(failed_commands)
                        if isinstance(item, dict) and item.get("stale_decision")]
    if _stale_decisions:
        facts.setdefault("exits", []).append(
            "已提交的验收决定绑定的是旧交付内容（见 acceptance[].stale_decision）："
            "重出 `task-check --decision-draft --out <文件>`（新 content_digest 已由入口预填），"
            "按本轮结论重填后与 notes 一起重跑 task-check；不要沿用旧决定文件")
    _stale_inputs = [item for item in list(acceptance_failed) + list(failed_commands)
                     if isinstance(item, dict) and item.get("stale_inputs")]
    if _stale_inputs:
        facts.setdefault("exits", []).append(
            "人工决定绑定的是旧的声明输入（见 stale_inputs）：重出 "
            "`task-check --decision-draft --out <文件>`（当前 inputs_digest 已由入口预填），"
            "按当前输入重新给出结论；不要沿用旧决定文件")
    if passed:
        return check, None, facts
    return check, "WF_CHECK_FAILED", facts


def _task_dir(ctx, task):
    from . import tasks as tasks_mod

    return tasks_mod.task_dir(ctx.root, task.get("id"))


def _receipts(ctx):
    from . import tasks as tasks_mod

    return tasks_mod.task_receipts(ctx.root)
