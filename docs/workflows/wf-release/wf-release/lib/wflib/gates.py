"""gates.py — required 步骤投影、回执与最终门禁（机制稿 §11.2、§11.3、§9.3）。

所有判定只读已有记录与工作树事实；不新增状态值或原因码。
"""

from __future__ import annotations

import os

from . import actions, codes, decisions, eligibility, fingerprint, records, scope
from .paths import join

TASK_KINDS = ("ordinary", "initialize", "bootstrap")

# (id, mode, condition, due) — 机制稿 §11.2 首版固定行
TASK_STEP_SPECS = (
    ("task.plan-approved", "once", "all", "before_execute"),
    ("task.spec-loaded", "repeatable", "all", "before_execute"),
    ("task.work-satisfied", "once", "all", "before_check"),
    ("task.check-passed", "repeatable", "all", "before_archive"),
    ("task.tdd-verified", "repeatable", "tdd", "before_archive"),
    ("task.review-passed", "repeatable", "complex", "before_archive"),
    ("task.knowledge-disposed", "once", "all", "before_archive"),
    # 2026-12-05：抽样机制已删除（sampling 命令与提示不再产生），本步骤表只保留归档义务。
    ("task.archived", "once", "all", "after_archive"),
)

RULE_CLASS_STEPS = (
    "task.check-passed",
    "task.tdd-verified",
    "task.review-passed",
)

# 机制稿 §11.3 状态动作的固定名称（scope=control）
CONTROL_OPERATIONS = (
    "task.create",
    "task.transition",
    "task.attribute",
    "baseline.apply",
    "spec.update",
    "task.curate",
    "task.knowledge-dispose",
    "task.retrospect",
    "task.check",
    "review.launch",
    "review.import",
    "review.decide",
    "task.reassess",
    "task.pause",
    "session.stop",
    "run.create",
    "run.pause",
    "run.resume",
    "run.finish",
    "run.advance",
    "run.terminate",
    "task.archive",
    "dependency.change",
    "task.rework",
    "task.replace",
    "task.abandon",
    "asset.apply",
    "repair.apply",
    "uninstall.apply",
)

DUE_ORDER = {"before_execute": 0, "before_check": 1, "before_archive": 2, "after_archive": 3, "operation_end": 4}

# control 步骤 → 承接它的公开子命令；repair/uninstall 由引导层转交（见 BOOTSTRAP_ENTRIES）
CONTROL_STEP_COMMANDS = {
    "task.create": "task-new",
    "task.transition": "task-start",
    "task.attribute": "task-attribute",
    "baseline.apply": "baseline-apply",
    "spec.update": "spec-update",
    "task.curate": "task-curate",
    "task.knowledge-dispose": "task-knowledge",
    "task.retrospect": "task-retrospect",
    "task.check": "task-check",
    "review.launch": "review-launch",
    "review.import": "review-import",
    "review.decide": "review-decide",
    "task.reassess": "task-reassess",
    "task.pause": "task-pause",
    "session.stop": "stop",
    "run.create": "run",
    "run.pause": "run",
    "run.resume": "run",
    "run.finish": "run",
    "run.advance": "run",
    "run.terminate": "run",
    "task.archive": "archive",
    "dependency.change": "dep",
    "task.rework": "task-rework",
    "task.replace": "task-replace",
    "task.abandon": "task-abandon",
    "asset.apply": "upgrade",
    "repair.apply": "repair",
    "uninstall.apply": "uninstall",
}

# 由引导层转交、不在语义层 COMMANDS 表中的独立入口
BOOTSTRAP_ENTRIES = ("repair", "uninstall")
# 由系统级 wf 命令承接、不在项目运行时 COMMANDS 表中的入口（安装/升级应用）
EXTERNAL_HANDLERS = ("upgrade",)

# 固定分派表：required step id → 处理器（task 走 verify_step；control 走对应子命令）
HANDLERS = {step_id: "verify_step" for step_id, _mode, _condition, _due in TASK_STEP_SPECS}
for _operation, _command in CONTROL_STEP_COMMANDS.items():
    HANDLERS[f"control.{_operation}"] = _command




# --------------------------------------------------------------------------
# 重复调试计数（机制稿 §1.3 三源合并、§8.1 阈值；只服务诊断提醒）
# --------------------------------------------------------------------------


def supported_keys():
    return set(HANDLERS)


# --------------------------------------------------------------------------
# 适用集合与投影 P
# --------------------------------------------------------------------------


def retrospective_triggers(root, task):
    """从既有判定记录重建触发事实集合（不落第二持久清单）。

    **2026-12-10 收敛**：只保留 `rework`。审查轮次的 fail 已由 finding、disposition、
    修复提交与新 Check 完整记录，同一事实再要求一份复盘不改变任何下游动作
    （设计稿 §4.4 的复盘判据；护栏②：只要求"登记/说明"的指引会制造停点）。
    复盘本身仍是可选动作（`task-retrospect`），由 AI 判断是否值得。

    不含阈值输入：复盘触发只看"是否裁过同一问题"，阈值配置坏了不该让每个门禁先失败
    （计数口径只在诊断提醒里体现，见 `debug_pending_tolerant`）。
    """
    from . import tasks as tasks_mod

    triggers = []
    task_id = task.get("id")
    for path, other in tasks_mod.iter_tasks(root):
        if other.get("rework_of") == task_id and other.get("terminal") != "abnormal":
            triggers.append({"kind": "rework", "ref": other.get("id")})
    unique = {}
    for trigger in triggers:
        unique[(trigger["kind"], trigger["ref"])] = trigger
    return sorted(unique.values(), key=lambda item: (item["kind"], str(item["ref"])))


def declared_step_specs(ctx):
    """从已校验发行清单取「有哪些义务」；缺失/不支持/矛盾一律拒绝，不退回代码常量。

    处理器表（HANDLERS）只说明「谁来算」，义务集合以清单为唯一机读来源（机制稿 §11.2）。
    """
    from . import assets as assets_mod
    from . import cli as cli_mod

    def _reject(reason, **facts):
        raise cli_mod.CliError("WF_ASSET_DECISION", dict(facts, reason=reason),
                               next_="核对发行清单与运行时处理器后重试；不按旧集合放行")

    try:
        manifest = assets_mod.load_installed_manifest(ctx.root)
    except assets_mod.AssetError as exc:
        _reject("installed manifest unusable", detail=str(exc))
    declared = assets_mod.required_steps(manifest)
    by_id = {}
    for entry in declared:
        # 声明本身先完整校验：结构不全、未知步骤、重复 id 都不能靠跳过或覆盖被接受
        if not isinstance(entry, dict):
            _reject("release declares a non-object required step", entry=entry)
        step_id = entry.get("id")
        if not step_id:
            _reject("release declares a required step without id", entry=entry)
        if step_id not in HANDLERS:
            _reject("release declares unknown required step", step_id=step_id)
        if step_id in by_id:
            _reject("release declares the same required step twice", step_id=step_id)
        if not entry.get("mode"):
            _reject("required step declaration lacks mode", step_id=step_id)
        if not entry.get("due"):
            _reject("required step declaration lacks due", step_id=step_id)
        by_id[step_id] = entry
    missing = sorted(set(HANDLERS) - set(by_id))
    if missing:
        _reject("release does not declare steps that handlers implement", missing=missing)
    ordered = []
    for step_id, mode, condition, due in TASK_STEP_SPECS:
        entry = by_id[step_id]
        scope = entry.get("scope", "task")
        if scope != "task":
            # 任务步骤被声明成别的 scope 等于把门禁移出义务集合，必须判矛盾而不是跳过
            _reject("release contradicts handler", step_id=step_id,
                    declared_scope=scope, handler_scope="task")
        applies = entry.get("applies") or {}
        declared_condition = applies.get("condition", condition)
        if declared_condition != condition:
            _reject("release contradicts handler", step_id=step_id,
                    declared_condition=declared_condition, handler_condition=condition)
        if entry.get("mode", mode) != mode or entry.get("due", due) != due:
            _reject("release contradicts handler", step_id=step_id,
                    declared_mode=entry.get("mode"), declared_due=entry.get("due"),
                    handler_mode=mode, handler_due=due)
        ordered.append({"id": step_id, "mode": mode, "due": due, "condition": condition})
    return ordered


def applicable(ctx, task, rule_version=None):
    plan = task.get("plan") or {}
    complexity = plan.get("complexity")
    tdd = plan.get("tdd")
    from . import check as check_mod

    tdd_required, _applicability = check_mod.tdd_scope(plan)
    selected = []
    for step in declared_step_specs(ctx):
        condition = step["condition"]
        if condition == "complex" and complexity != "complex":
            continue
        if condition == "tdd" and not (tdd or tdd_required):
            continue
        selected.append(step)
    return selected


def _normalized_plan_version(task):
    from . import tasks as tasks_mod

    return tasks_mod.normalized_plan_version(task)


def compute_P(ctx, task, step_id, *, check=None, rule_version=None):
    """按 §11.2 的唯一公式给出 P（内容键）；缺失值不补。"""
    from . import check as check_mod

    plan = task.get("plan") or {}
    plan_version = _normalized_plan_version(task)
    if step_id == "task.plan-approved":
        return {"plan_version": plan_version}
    if step_id == "task.spec-loaded":
        specs = sorted(
            [{"path": entry.get("path"), "digest": entry.get("digest")} for entry in (task.get("curation") or [])
             if not entry.get("released")],
            key=lambda item: str(item["path"]).encode("utf-8"),
        )
        return {"session_key": ctx.key(required=False), "specs": specs}
    if step_id == "task.work-satisfied":
        return {"plan_version": plan_version, "content_digest": check_mod.object_content_digest(ctx, task)}
    if step_id in ("task.check-passed", "task.tdd-verified", "task.review-passed"):
        current = check or task.get("check") or {}
        anchor = (current.get("anchor") or {}).get("check_anchor")
        return {"check_id": current.get("id"), "check_anchor": anchor}
    if step_id == "task.knowledge-disposed":
        specs = sorted(
            [{"path": entry.get("path"), "digest": entry.get("digest")} for entry in (task.get("curation") or [])
             if not entry.get("released")],
            key=lambda item: str(item["path"]).encode("utf-8"),
        )
        knowledge = task.get("knowledge")
        return {
            "plan_version": plan_version,
            "knowledge_digest": records.plain_digest(knowledge) if knowledge is not None else None,
            "specs": specs,
        }
    if step_id == "task.retrospective-done":
        trig = retrospective_triggers(ctx.root, task)
        return {"triggers": sorted(trig, key=lambda item: (item["kind"], str(item["ref"])))}
    if step_id == "task.archived":
        return {"archive_action_id": (task.get("action") or {}).get("id")}
    raise KeyError(step_id)


def step_occurrence(task_id, step_id, projection):
    return records.H("wf-step-occurrence-v1", {"task_id": task_id, "step_id": step_id, "P": projection})


def check_result_problems(task):
    """门禁端的 Check 结构复核：与生成端共用 `check.validate_check_result()`，不另写判据。"""
    from . import check as check_mod

    return check_mod.validate_check_result(task, task.get("check") or {})


def _receipts(task, step_id):
    return [entry for entry in (task.get("execution") or {}).get("required_steps") or [] if entry.get("id") == step_id]


def receipt_state(task, step_id, projection, rule_version):
    rule_class = step_id in RULE_CLASS_STEPS
    occurrence = step_occurrence(task.get("id"), step_id, projection)
    candidates = []
    for entry in _receipts(task, step_id):
        if entry.get("occurrence") != occurrence:
            continue
        if entry.get("result") != "completed":
            continue
        if rule_class and entry.get("rule_version") != rule_version:
            continue
        candidates.append(entry)
    if candidates:
        return "completed", candidates[0]
    return None, None


def _has_stale_rule_receipt(task, step_id, projection, rule_version):
    occurrence = step_occurrence(task.get("id"), step_id, projection)
    for entry in _receipts(task, step_id):
        if entry.get("occurrence") != occurrence:
            continue
        if entry.get("result") == "completed" and entry.get("rule_version") != rule_version:
            return True
    return False


def write_receipt(task, step_id, *, mode, projection, rule_version, evidence_refs=None):
    execution = task.setdefault("execution", {})
    steps = execution.setdefault("required_steps", [])
    rule_class = step_id in RULE_CLASS_STEPS
    now = records.now_str()
    occurrence = step_occurrence(task.get("id"), step_id, projection)
    entry = {
        "id": step_id,
        "rule_version": rule_version if rule_class else None,
        "mode": mode,
        "occurrence": occurrence,
        "result": "completed",
        "completed_at": now,
        "checked_at": now,
        "evidence_refs": evidence_refs or [],
    }
    steps.append(entry)
    return entry


# --------------------------------------------------------------------------
# 共享子判定（⑥）：步骤面与 repair_scope 共用，判据只在这里实现一次
# --------------------------------------------------------------------------


def _judgment(valid, code, facts, blocker, **extra):
    return dict({"valid": valid, "code": code, "facts": facts,
                 "blockers": [blocker] if blocker else []}, **extra)


def _record_only_archive_resume(ctx, task):
    """业务段已落地、只剩记录组的归档续做（不重跑业务/Check 判定）。"""
    if not isinstance(task, dict):
        return False
    from . import tasks as tasks_mod

    pending = tasks_mod._pending_operation(task)
    if not isinstance(pending, dict) or pending.get("operation") != "task.archive":
        return False
    plan = pending.get("plan") if isinstance(pending.get("plan"), dict) else {}
    detail = tasks_mod._plan_segment_landing_detail(
        ctx.root, plan, "business", task.get("id"), task=task)
    return detail.get("state") == "landed"


def scope_recheck_problem(ctx, task):
    """Check 之后人又接受了额外路径归属：旧 Check 未覆盖当前交付面，必须重跑。"""
    if not isinstance(task, dict):
        return None
    check = task.get("check") or {}
    ended = str(check.get("ended_at") or "")
    newer = []
    for entry in (task.get("attribution") or {}).get("decisions") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("decision") != "attributed":
            continue
        if not str(entry.get("source") or "").startswith("human"):
            continue
        at = str(entry.get("at") or "")
        if not ended or at > ended:
            newer.append({"commit": entry.get("commit"), "at": at})
    if not newer:
        return None
    return _judgment(False, "WF_CHECK_STALE", {
        "reason": "human-accepted attribution changed the delivery scope after the current Check",
        "attribution": newer,
        "exits": [f"重跑 `task-check --task {task.get('id')}` 绑定当前交付面后再归档；"
                  "旧 Check 不再作为完成依据"],
    }, "scope_recheck")


def scope_delivery_problem(ctx, task):
    """归属本任务但未获批准触碰面/expand 覆盖的交付路径（Check 与归档同判）。"""
    if not isinstance(task, dict) or not task.get("id") or not task.get("entry_snapshot"):
        return None
    from . import scope as scope_mod
    from . import tasks as tasks_mod

    if not tasks_mod.task_dir(ctx.root, task.get("id")):
        return None
    try:
        classified = scope_mod.classify_candidates(ctx.root, task)
        delivery = scope_mod.delivery_set(ctx.root, task, classified=classified)
    except tasks_mod.TaskError as exc:
        return _judgment(False, exc.code or "WF_SCOPE_UNRESOLVED",
                         dict(exc.facts or {}, reason=exc.facts.get("reason") or str(exc)),
                         "scope_unresolved")
    uncovered = list((delivery.get("buckets") or {}).get("uncovered_f") or [])
    if not uncovered:
        return None
    return _judgment(False, "WF_SCOPE_VIOLATION", {
        "reason": "owned changes are outside the approved touch_paths",
        "out_of_scope": uncovered,
        "exits": [
            "单点扩面：`authorize record --task "
            f"{task.get('id')}` 写 choice=expand（绑定这些路径与理由）后重跑 "
            f"`task-check --task {task.get('id')}`",
            "批量扩面或改验收口径：回 Plan 重新批准后再 "
            f"`task-check --task {task.get('id')}`",
            "不属于本任务：按归属/排除规则处置；不要靠已落地业务提交跳过 Check",
        ],
    }, "scope_violation")


def check_validity(ctx, task, *, rule_version=None):
    """Check 是否仍然有效（自 check-passed 原样提取，逐分支对齐 `gates.py:631-660`）。

    返回 `{valid, code, facts, blockers}`：`blockers` 是短原因 token，供
    `repair_scope.conclusion.check_blockers` 直接呈现——不另设第二套判据。
    """
    from . import tasks as tasks_mod

    current_check = task.get("check") or {}
    if _record_only_archive_resume(ctx, task):
        recheck = scope_recheck_problem(ctx, task)
        if recheck is not None:
            return recheck
        if current_check.get("result") != "pass":
            return _judgment(False, "WF_CHECK_FAILED",
                             {"check": current_check.get("id"),
                              "result": current_check.get("result")}, "result_not_pass")
        return _judgment(True, None, {}, None)
    saved_rule = (current_check.get("anchor") or {}).get("rule_version")
    current_rule = rule_version or ctx.rule_version()
    if saved_rule and saved_rule != current_rule:
        return _judgment(False, "WF_CHECK_STALE", {
            "reason": "check was produced under different framework rules",
            "saved_rule_version": saved_rule,
            "current_rule_version": current_rule}, "rule_version")
    anchor = (current_check.get("anchor") or {}).get("check_anchor")
    now_anchor = tasks_mod.current_check_anchor(ctx, task)
    if now_anchor.get("error"):
        code, facts = now_anchor["error"]
        return _judgment(False, code, facts, "anchor_unavailable")
    if (current_check.get("invalidated") or {}).get("at"):
        # 受控回 check 时登记的失效事实：旧 pass 不再有效，必须重新 Check
        return _judgment(False, "WF_CHECK_STALE", {
            "reason": "check was invalidated by a later change",
            "invalidated": current_check.get("invalidated")}, "invalidated")
    if current_check.get("result") != "pass" or not anchor:
        return _judgment(False, "WF_CHECK_FAILED",
                         {"check": current_check.get("id"), "result": current_check.get("result")},
                         "result_not_pass" if current_check.get("result") != "pass" else "anchor_missing")
    if anchor != now_anchor.get("anchor"):
        # 锚点不一致要能点名"哪条规则变了"，否则 AI 只能看到两个哈希（终审 P2-4）。
        # parts 记在 `check.anchor.parts`，不在 check 顶层；缺字段按当前记录不完整处理
        # （不静默回退到不存在的顶层字段）。
        _saved_parts = (current_check.get("anchor") or {}).get("parts") or {}
        saved_specs = {item.get("path"): (item.get("digest"), item.get("state"),
                                          item.get("applicable"))
                       for item in (_saved_parts.get("spec_versions") or [])
                       if isinstance(item, dict)}
        now_specs = {item.get("path"): (item.get("digest"), item.get("state"),
                                        item.get("applicable"))
                     for item in ((now_anchor.get("parts") or {}).get("spec_versions") or [])
                     if isinstance(item, dict)}
        changed_specs = sorted(path for path in set(saved_specs) | set(now_specs)
                               if saved_specs.get(path) != now_specs.get(path))
        return _judgment(False, "WF_CHECK_STALE",
                         {"saved": anchor, "current": now_anchor.get("anchor"),
                          "changed_specs": changed_specs}, "anchor_drift")
    # AI 观察证据不在锚点里（两段式定稿才出现），但收工沿用旧结论前必须重核摘要：
    # 证据文件被改后旧 pass 不能继续当作已核事实。
    observation_paths = []
    for key in ("acceptance_results", "commands"):
        for item in current_check.get(key) or []:
            decision = item.get("decision") if isinstance(item, dict) else None
            observation = decision.get("observation") if isinstance(decision, dict) else None
            digests = observation.get("digests") if isinstance(observation, dict) else None
            for path, digest in (digests or {}).items():
                current_digest = (fingerprint.item(ctx.root, path) or {}).get("digest")
                if current_digest != digest:
                    observation_paths.append({"path": path, "recorded": digest,
                                              "current": current_digest})
    if observation_paths:
        return _judgment(False, "WF_CHECK_STALE", {
            "reason": "AI observation evidence changed after the Check",
            "paths": observation_paths}, "observation_changed")
    # C1 表示“历史 Check 在当前条件下仍可完整复用”，不只表示内容摘要碰巧相同：
    # 例如 Check 之后新增一条命中本任务、元数据损坏的规则，旧 Check 不能再被用于归档。
    spec_ok, spec_code, spec_facts = tasks_mod.spec_loaded_fact(ctx, task)
    if not spec_ok:
        return _judgment(False, spec_code or "WF_SPEC_INCOMPLETE", spec_facts,
                         "spec_incomplete")
    # 通配触碰面把规则命中推迟到实际交付路径；Check 有效性也必须按同一路径面重核
    # 当前规则覆盖，否则 Check 后新增的损坏命中规则仍可能被旧 pass 忽略。
    from . import check as check_mod

    coverage = check_mod._spec_coverage(ctx, task, [], include_hints=False)
    coverage_problems = list(coverage.get("path_problems") or [])
    if coverage_problems:
        return _judgment(
            False, "WF_SPEC_INCOMPLETE",
            {"reason": "current rule coverage is not reusable",
             "path_problems": coverage_problems},
            "spec_incomplete")
    # 归属本任务但未获批准触碰面/expand 覆盖的路径：旧 Check pass 不得继续用于归档，
    # 也不得因业务段已经落地就跳过范围闸门（Check/gate/archive 同判）。
    scope_problem = scope_delivery_problem(ctx, task)
    if scope_problem is not None:
        return scope_problem
    # 结构复核：pass + 锚点一致不等于"检查真的做过"（机制稿 §3.5、§11.2 证据列）
    problems = check_result_problems(task)
    if problems:
        return _judgment(False, "WF_CHECK_FAILED", {"reason": "check result lacks required evidence",
                                                    "problems": problems}, "structure_problems")
    return _judgment(True, None, {}, None)


def _post_pass_adoption(reviews, result, check):
    """该结论是否被一条 post-pass adoption 覆盖到当前 Check（R9）。

    匹配按 `round` 相同、`passed_anchor` 等于该轮结论锚点、`anchor` 等于当前 Check 锚点、
    `at` 晚于判定时刻；**不要求 `check_id` 相同**（同内容重跑 Check 换 id 不使采纳失效）。
    """
    round_no = int(result.get("round") or 0)
    # 判定时刻来自**轮次台账**（`rounds[].decided_at` 是唯一写入点）；`result` 上从来没有该键。
    # 此前读 `result.decided_at` 恒为 None，于是本函数对任何采纳都跳过——`--post-pass-adoption`
    # 记了记录也不生效，归档门禁永远看不到"已采纳"（2026-12-13 案例 A 的根因）。
    decided_at = ""
    for item in reviews.get("rounds") or []:
        if isinstance(item, dict) and int(item.get("round") or 0) == round_no:
            decided_at = str(item.get("decided_at") or "")
    if not decided_at:
        decided_at = str(result.get("decided_at") or "")
    passed_anchor = ((result.get("anchor") or {}).get("check_anchor")
                     or result.get("check_anchor"))
    current_anchor = ((check.get("anchor") or {}).get("check_anchor")
                      or check.get("check_anchor"))
    for entry in reviews.get("post_pass_adoptions") or []:
        if not isinstance(entry, dict):
            continue
        if int(entry.get("round") or 0) != round_no:
            continue
        if entry.get("passed_anchor") != passed_anchor:
            continue
        if entry.get("anchor") != current_anchor:
            continue
        if not decided_at or str(entry.get("at") or "") <= decided_at:
            continue
        return entry
    return None


def adopted_finding_ids(reviews, result, check):
    """当前 Check 上**已采纳**的 (round, finding_ids)（R9 的唯一判定复用）。

    归档草稿的 `deferred_suggestions` 是"主会话没核实的建议"投影；采纳之后它们已被处置，
    不能再列为未核实。这里不另写匹配条件，直接复用 `_post_pass_adoption` 的有效性判定
    （round + passed_anchor + 当前 anchor + 晚于判定时刻）。
    """
    entry = _post_pass_adoption(reviews, result, check)
    if not isinstance(entry, dict):
        return set(), 0
    return {str(item) for item in entry.get("finding_ids") or []}, int(entry.get("round") or 0)


def _round_has_recorded_evidence(reviews, round_no):
    """该轮是否已有记录证据：报告、主会话复核、判定或处置任一存在即算。

    A2（2026-12-21 产品裁决）：`review-launch` 发起空新轮本身不使旧 pass 失效；
    但新轮只要已产生任何记录证据，就仍按“旧 pass 属于被取代轮”拒绝，避免新轮
    已发现 blocking/fail 却拿旧 pass 绕过。暂存目录里尚未 import 的报告不在记录内，
    证据边界以 `reviews.*` 记录为准。
    """
    for key in ("imported", "main_reviews", "rounds", "dispositions"):
        for entry in reviews.get(key) or []:
            if not isinstance(entry, dict):
                continue
            if int(entry.get("round") or 0) == int(round_no):
                return True
    return False


def _newer_round_evidence(reviews, conclusion_round, latest_round):
    """结论轮之后到最新轮之间，已有记录证据的轮次列表（A2 的空新轮例外判据）。"""
    return [round_no for round_no in range(int(conclusion_round) + 1, int(latest_round) + 1)
            if _round_has_recorded_evidence(reviews, round_no)]


def review_binding(ctx, task, *, result=None):
    """审查结论是否仍绑定当前 Check（自 review-passed 原样提取 + ⑥ 新增 CLI 校验）。

    `binding` = （`result.check_id == check.id` ∨ `result.anchor.check_anchor == check.check_anchor`）
                 ∧ 结论至少引用一份已导入报告
                 ∧ 引用报告 `result_digest == 记录里的导入摘要`（记录级身份；文件现状只作事实）
                 ∧ 结论属于**当前有效轮**：等于最新已发起轮，或之后的空新轮没有任何记录证据

    实施 CLI 只作 advisory：换 CLI 不再单独使旧结论失效（2026-12-11）。
    不含 `verdict == "pass"`：verdict 是独立事实（判 fail 的结论也可能仍绑定当前 Check）。
    """
    reviews = task.get("reviews") or {}
    result = result if result is not None else (reviews.get("result") or {})
    check = task.get("check") or {}
    _round = int(result.get("round") or 0)
    if _round and not any(isinstance(item, dict)
                          and int(item.get("round") or 0) == _round
                          and item.get("verdict")
                          for item in reviews.get("rounds") or []):
        return _judgment(False, "WF_RECORD_INVALID",
                         {"reason": "review result has no matching round record", "round": _round},
                         "missing_round_record", binding=False)
    adoption = None
    if result.get("check_id") != check.get("id"):
        # 重跑 Check 只是**同内容重验**时不强制重审（2026-11-23 十轮复审 b-5）：每次 Check 都会
        # 生成新 id，但锚点（内容/规划/断言/控制面）一致就说明被审的还是同一份东西。
        # 锚点不同才是真变化——那时仍按 check_id_changed 拒绝。
        bound_anchor = (result.get("anchor") or {}).get("check_anchor")
        # Check 记录把锚点写在 `check.anchor.check_anchor`（顶层没有该键）；只读顶层会让这条
        # 复用分支永远不生效（十一轮 b-4 用真实记录形状复现）。
        current_anchor = ((check.get("anchor") or {}).get("check_anchor")
                          or check.get("check_anchor"))
        same_content = bool(bound_anchor) and bound_anchor == current_anchor
        if not same_content:
            # R9（2026-12-12）：采纳只是"继续成立"的一个条件——命中后仍继续核报告摘要与
            # 最新已发起轮，不 early return。
            adoption = _post_pass_adoption(reviews, result, check)
        if not same_content and adoption is None:
            return _judgment(False, "WF_REVIEW_INVALID",
                             {"reason": "review result is not bound to current check",
                              "bound_check_id": result.get("check_id"),
                              "current_check_id": check.get("id"),
                              "bound_check_anchor": bound_anchor,
                              "current_check_anchor": current_anchor},
                             "check_id_changed", binding=False)
    # 结论引用的报告必须仍是该轮/该槽位的有效导入：换了报告，旧 pass 不再有效（机制稿 §9.2）
    imported = {(int(entry.get("round") or 0), entry.get("slot")): entry.get("report_digest")
                for entry in reviews.get("imported") or []}
    cited = result.get("imported") or []
    if not cited:
        # 门禁对空引用是独立拒绝；漏掉它会让空引用的结论算出 binding == true
        return _judgment(False, "WF_REVIEW_INVALID",
                         {"reason": "review result cites no imported reports"}, "no_cited_reports",
                         binding=False)
    # 记录级核对：结论引用的摘要 == 记录里的导入摘要（"判的就是这份报告"）。
    # **不核报告文件当前字节**（2026-12-11 R4）：判定后文件丢失/损坏/被改是**保管事实**，
    # 由 `review.split_unverifiable` 统一投影成 `evidence_unavailable`；这里用文件现状判
    # binding 会让"判定已完成"的结论因为一份文件消失而失效，与 R4 相矛盾。判定时刻的可读
    # 要求由 `review-decide` 自己核（`report_input_problems` / `material_state`）。
    stale = []
    for entry in cited:
        key = (int(result.get("round") or 0), entry.get("slot"))
        recorded = imported.get(key)
        if recorded != entry.get("report_digest"):
            stale.append({"slot": entry.get("slot"), "round": key[0],
                          "result_digest": entry.get("report_digest"),
                          "recorded_digest": recorded})
    if stale:
        return _judgment(False, "WF_REVIEW_INVALID", {
            "reason": "review result cites reports that are no longer the imported ones",
            "stale": stale}, "digest_mismatch", binding=False, stale=stale)
    # ⑥ A2（2026-12-21）：结论必须属于最新已发起轮；空新轮（无任何记录证据）不使旧 pass
    # 失效，但新轮一旦有报告/主会话复核/判定/处置，旧 pass 仍按被取代轮拒绝。
    # 实施 CLI 变化不再单独使结论失效（2026-12-11）：它只进 `review_independence_advisory`。
    launches = [item for item in reviews.get("launches") or [] if isinstance(item, dict)]
    conclusion_round = int(result.get("round") or 0)
    # R12（2026-12-12）：轮次台账必须存在——`last_round` 缺失时"最新轮"无从解析，
    # 按记录不可解析处理（fail-closed），不再退回"用 launches 最大值猜"。
    if not reviews.get("last_round"):
        return _judgment(False, "WF_RECORD_INVALID", {
            "reason": "reviews record lacks last_round (cannot resolve the latest round)",
            "conclusion_round": conclusion_round,
            "launches": [int(item.get("round") or 0) for item in launches],
            "exits": ["按当前记录重新 review-launch 建立轮次台账",
                      "记录损坏时按 `wf repair` 预览处置"]},
            "missing_round_ledger", binding=False)
    latest_round = int(reviews.get("last_round"))
    if conclusion_round <= 0 or conclusion_round > latest_round:
        return _judgment(False, "WF_REVIEW_INVALID", {
            "reason": "review result belongs to a superseded round",
            "round": conclusion_round, "latest_round": latest_round}, "stale_round", binding=False)
    if conclusion_round != latest_round:
        evidence_rounds = _newer_round_evidence(reviews, conclusion_round, latest_round)
        if evidence_rounds:
            return _judgment(False, "WF_REVIEW_INVALID", {
                "reason": "review result belongs to a superseded round",
                "round": conclusion_round, "latest_round": latest_round,
                "latest_evidence_rounds": evidence_rounds}, "stale_round", binding=False)
        facts = {"basis": "evidence_free_relaunch",
                 "conclusion_round": conclusion_round, "latest_round": latest_round}
        if adoption is not None:
            facts.update({"basis": "post_pass_adoption", "adoption": adoption,
                          "evidence_free_relaunch": True})
        return _judgment(True, None, facts, None, binding=True)
    return _judgment(True, None,
                     ({"basis": "post_pass_adoption", "adoption": adoption}
                      if adoption is not None else {}), None, binding=True)


def review_waiver_binding(ctx, task, *, result=None):
    """不可用审查的人签豁免是否仍绑定当前任务、轮次与 Check。

    豁免不伪造 pass：`verdict` 保持 `unavailable`，只证明人明确接受本轮无可用
    reviewer，并让复杂任务的正常收尾门禁按“已豁免”放行。
    """
    reviews = task.get("reviews") or {}
    result = result if result is not None else (reviews.get("result") or {})
    check = task.get("check") or {}
    if result.get("verdict") != "unavailable":
        return _judgment(False, "WF_REVIEW_INVALID",
                         {"reason": "review waiver only applies to unavailable review",
                          "verdict": result.get("verdict")}, "not_unavailable", binding=False)
    waiver = result.get("waiver")
    if not isinstance(waiver, dict):
        return _judgment(False, "WF_REVIEW_UNAVAILABLE",
                         {"reason": "review is unavailable and has no human waiver",
                          "result": result}, "unavailable", binding=False)
    problems = []
    for field in ("by", "at", "quote", "source", "attestation_digest"):
        if not str(waiver.get(field) or "").strip():
            problems.append({"field": field, "reason": "human waiver field missing"})
    if str(waiver.get("by") or "") and not str(waiver.get("by")).startswith("human:"):
        problems.append({"field": "by", "reason": "waiver must be signed by human:<source>"})
    if int(waiver.get("round") or 0) != int(result.get("round") or 0):
        problems.append({"field": "round", "reason": "waiver round does not match review result"})
    if str(waiver.get("task") or "") and str(waiver.get("task")) != str(task.get("id")):
        problems.append({"field": "task", "reason": "waiver task does not match this task"})
    if waiver.get("check_id") != result.get("check_id"):
        problems.append({"field": "check_id", "reason": "waiver check id does not match result"})
    bound_anchor = (result.get("anchor") or {}).get("check_anchor")
    if waiver.get("check_anchor") != bound_anchor:
        problems.append({"field": "check_anchor", "reason": "waiver anchor does not match result"})
    current_anchor = ((check.get("anchor") or {}).get("check_anchor")
                      or check.get("check_anchor"))
    same_check = (result.get("check_id") == check.get("id")
                  or (bool(bound_anchor) and bound_anchor == current_anchor))
    if not same_check:
        problems.append({"reason": "waived review result is not bound to current check",
                         "bound_check_id": result.get("check_id"),
                         "current_check_id": check.get("id"),
                         "bound_check_anchor": bound_anchor,
                         "current_check_anchor": current_anchor})
    if reviews.get("last_round"):
        conclusion_round = int(result.get("round") or 0)
        latest_round = int(reviews.get("last_round"))
        if (conclusion_round <= 0 or conclusion_round > latest_round
                or _newer_round_evidence(reviews, conclusion_round, latest_round)):
            problems.append({"reason": "waived review result belongs to a superseded round",
                             "round": result.get("round"),
                             "latest_round": latest_round})
    if problems:
        return _judgment(False, "WF_REVIEW_INVALID",
                         {"reason": "human review waiver is not bound to the current review/check",
                          "problems": problems, "waiver": waiver},
                         "waiver_unbound", binding=False)
    return _judgment(True, None, {"waived": True, "waiver": waiver}, None, binding=True)


# --------------------------------------------------------------------------
# 逐步骤核验
# --------------------------------------------------------------------------


def verify_step(ctx, task, step_id, *, rule_version=None):
    """返回 (satisfied, code, facts)。"""
    from . import tasks as tasks_mod

    plan = task.get("plan") or {}
    if step_id == "task.plan-approved":
        approval = plan.get("approval")
        if not approval:
            return False, "WF_APPROVAL_MISSING", {"reason": "plan not approved"}
        if approval.get("choice") not in tasks_mod.APPROVE_CHOICES:
            return False, "WF_APPROVAL_MISSING", {"reason": "approval decision is not an approval",
                                                  "choice": approval.get("choice"),
                                                  "accepted": list(tasks_mod.APPROVE_CHOICES)}
        current = tasks_mod.current_plan_version(ctx.root, task)
        if current.get("error"):
            return False, current["error"][0], current["error"][1]
        if current.get("version") != plan.get("version"):
            return False, "WF_APPROVAL_MISSING", {
                "reason": "approved version does not match current planning inputs",
                "approved": plan.get("version"),
                "current": current.get("version"),
            }
        approved = plan.get("approved_version")
        normalized = tasks_mod.normalized_plan_version(task)
        if normalized != approved:
            return False, "WF_APPROVAL_MISSING", {
                "reason": "equivalence chain is broken or missing a Decision",
                "normalized": normalized,
                "approved": approved,
            }
        if plan.get("version") != approved:
            from . import fingerprint as fp

            block = current.get("block") or {}
            # 等价核验必须覆盖**plan_version 绑定的全部语义域**，否则通道比宣称的宽：
            # 此前只比触碰面与验收摘要，改验证命令（argv/cwd/required）或 TDD 适用性都能"机械修订"通过
            # ——那等于用一格"只是排版/转义"的人签去承载语义变更（六轮复核 A2）。
            same_paths = sorted(block.get("touch_paths") or []) == sorted(plan.get("touch_paths") or [])
            same_acceptance = fp.acceptance_digest(block.get("acceptance") or []) == plan.get("acceptance_digest")
            same_verifications = (fp.verifications_digest(block.get("verifications") or [])
                                  == fp.verifications_digest(plan.get("verifications") or []))
            same_tdd_applicability = ((block.get("tdd_applicability") or "code")
                                       == (plan.get("tdd_applicability") or "code"))
            if not (same_paths and same_acceptance and same_verifications and same_tdd_applicability):
                return False, "WF_APPROVAL_MISSING", {
                    "reason": "mechanical revision endpoints are not equivalent",
                    "same_touch_paths": same_paths,
                    "same_acceptance": same_acceptance,
                    "same_verifications": same_verifications,
                    "same_tdd_applicability": same_tdd_applicability,
                    "exits": ["验算语义变了就不是排版/转义：走 task-replan（实质规划变更）重新批准",
                              "只是块外文字/排版：保持机读块语义不变再走机械修订"],
                }
        questions = tasks_mod.plan_questions(ctx.root, task)
        errors = tasks_mod.question_errors(questions)
        if errors:
            return False, "WF_RECORD_INVALID", {
                "problems": errors,
                "exits": ["删除重复编号（编号唯一即可，允许跳号；这是 PRD 编辑问题，不需要人裁）"]}
        missing = tasks_mod.unanswered_plan_questions(ctx.root, task)
        if missing:
            return True, None, {"unanswered_plan_questions": missing,
                                "note": "plan-q 只作提问记录，不阻断开工/批准"}
        return True, None, {}
    if step_id == "task.spec-loaded":
        return tasks_mod.spec_loaded_fact(ctx, task)
    if step_id == "task.work-satisfied":
        return tasks_mod.work_satisfied_fact(ctx, task)
    if step_id == "task.check-passed":
        # 判据与 repair_scope 共用 `check_validity`（⑥）：这里只做投影，不另写条件
        verdict = check_validity(ctx, task, rule_version=rule_version)
        return verdict["valid"], verdict["code"], verdict["facts"]
    if step_id == "task.tdd-verified":
        check = task.get("check") or {}
        evidence = check.get("tdd_evidence")
        from . import check as check_mod

        tdd_required, applicability = check_mod.tdd_scope(plan)
        tdd_required_ids = check_mod.tdd_required_verification_ids(plan)
        tdd_required_groups = check_mod.tdd_required_verification_groups(plan)
        history_commands = [command for entry in task.get("check_history") or []
                            for command in entry.get("commands") or []]
        # 单次验证运行（`task-check --run-verification`）也是历史红证据：Check 定稿段
        # 已经并入，门禁重核必须用同一份历史（否则 TDD 正常路径通过 Check 后被归档拦死）。
        history_commands.extend(check_mod.verification_run_commands(task))
        evaluation = None
        if tdd_required or evidence is not None:
            evaluation = check_mod.tdd_evidence_evaluation(
                evidence, check.get("commands") or [], history_commands,
                required_verification_groups=tdd_required_groups if tdd_required else None)
        if tdd_required:
            if not evaluation["ok"]:
                return False, "WF_CHECK_FAILED", dict(
                    {"reason": "tdd evidence incomplete"}, **evaluation["problem"])
            facts = {"tdd_applicability": applicability, "tdd_required": True,
                     "tdd_required_verification_ids": tdd_required_ids,
                     "tdd_required_verification_groups": tdd_required_groups}
            # Check 记录只保存已采信条目；附带的未采信事实随 check 落盘，门禁重核沿用
            # 同一份记录，不因已筛掉无效条目而丢失事实。
            recorded = evaluation["problem"] or check.get("tdd_evidence_problem")
            if recorded:
                facts["tdd_evidence_problem"] = recorded
                facts["note"] = ("验收项显式要求 TDD 证据：必需验收已覆盖，"
                                 "未采信的附带条目只作事实")
            else:
                facts["note"] = "验收项显式要求 TDD 证据：红绿证据已采信"
            return True, None, facts
        # 未要求 TDD 时证据只作可选事实：即使不可采信也不阻断归档（与 Check 定稿同口径）。
        facts = {"tdd_applicability": applicability, "tdd_required": False}
        if evaluation and evaluation["problem"]:
            facts["tdd_evidence_problem"] = evaluation["problem"]
            facts["note"] = "未要求 TDD：tdd_evidence 未采信，不阻断归档"
            return True, None, facts
        if check.get("tdd_evidence_problem"):
            facts["tdd_evidence_problem"] = check.get("tdd_evidence_problem")
            facts["note"] = "未要求 TDD：tdd_evidence 未采信，不阻断归档"
            return True, None, facts
        if evaluation and evaluation["adopted"]:
            facts["note"] = "未要求 TDD：tdd_evidence 已核，不阻断归档"
            return True, None, facts
        facts["note"] = "未要求 TDD：红绿只作可选指引，不阻断归档"
        return True, None, facts
    if step_id == "task.review-passed":
        reviews = task.get("reviews") or {}
        result = reviews.get("result") or {}
        if result.get("verdict") == "unavailable":
            waiver = review_waiver_binding(ctx, task, result=result)
            if waiver.get("binding"):
                return True, None, {"waived": True,
                                    "result": result,
                                    "waiver": result.get("waiver")}
            return False, "WF_REVIEW_UNAVAILABLE", {"result": result,
                                                     "waiver_binding": waiver}
        if result.get("verdict") != "pass":
            # P2-4：环境不足（无可用审查者）与审查不合格是两个出口（机制稿 §11.1）
            if result.get("unavailable") or result.get("verdict") == "unavailable":
                return False, "WF_REVIEW_UNAVAILABLE", {"result": result}
            return False, "WF_REVIEW_INVALID", {"result": result}
        # 绑定判据（含引用非空、三重摘要、结论轮 vs 最新 launch 的 CLI 校验）与
        # repair_scope 共用 `review_binding`（⑥）
        binding = review_binding(ctx, task, result=result)
        return binding["binding"], binding["code"], binding["facts"]
    if step_id == "task.knowledge-disposed":
        knowledge = task.get("knowledge")
        if not isinstance(knowledge, dict) or not knowledge.get("decision"):
            # 知识处置是 AI 在授权内的判断（可合法 no-update），不是人裁语义；
            # 用 blocked + 可执行出口，别把 AI 送去"找人裁定"。无提议时 Check 收尾
            # 已自动记 no-update（含复杂任务），这里只剩旧记录/手改记录的兜底。
            return False, "WF_ACTION_INCOMPLETE", {
                "reason": "knowledge disposition missing",
                "exits": ["无知识更新：运行 `wf task-knowledge --task <id> --no-update`；"
                          "有更新：按 `wf help task-knowledge` 的 changes 记录后重跑 archive"],
            }
        from . import tasks as _tasks_mod
        if _tasks_mod._spec_pending_operation(task) is not None:
            return False, "WF_ACTION_INCOMPLETE", {
                "reason": ("unfinished spec-update local recovery plan; no-update contradicts it"
                           if knowledge.get("decision") == "no-update" else
                           "unfinished spec-update local recovery plan must settle before knowledge is closed"),
                "pending_spec_update": _tasks_mod.spec_update_projection(task),
                "exits": [_tasks_mod._spec_update_resume_command(task.get("id")),
                          "完成后再按实际结果登记或更新知识处置"]}
        if knowledge.get("decision") == "no-update":
            activity = _tasks_mod.knowledge_changes_from_activity(task)
            if activity:
                return False, "WF_RECORD_INVALID", {
                    "reason": "knowledge=no-update contradicts recorded spec-update knowledge changes",
                    "knowledge_activity_changes": activity,
                    "exits": ["用 `wf task-knowledge --task <id> --decision updated` 重新处置"
                              "（可省略 --changes，入口从 activity 派生）"]}
        if not isinstance(task.get("curation"), list):
            return False, "WF_RECORD_INVALID", {"reason": "curation field missing"}
        return True, None, {}
    if step_id == "task.retrospective-done":
        # 复盘是 AI 的可选判断：返工轨迹已有记录，是否另写复盘不设机制门禁。
        return True, None, {}
    if step_id == "task.archived":
        if task.get("status") != "archived":
            # 2026-12-04 盲审（r50 P3）：未归档不是“持久化失败”——它只是还没发生。
            # 用 ACTION_INCOMPLETE 表示“该步尚未完成”，别把 AI 推向 repair。
            return False, "WF_ACTION_INCOMPLETE", {"terminal": task.get("terminal"),
                                                   "status": task.get("status")}
        if task.get("terminal") != "normal":
            return False, "WF_PERSISTENCE_FAILED", {"terminal": task.get("terminal")}
        return True, None, {}
    # 未注册步骤一律拒绝（2026-11-21 五轮审查 P2-12）：默认满足会把未知步骤当已满足，
    # 上游迁移遗漏时错误被静默吞掉；调用面只允许 HANDLERS 注册的 step id。
    return False, "WF_RECORD_INVALID", {"reason": f"unknown step id: {step_id}"}


def evaluate(ctx, task, due, *, rule_version=None):
    """按门禁点收集缺项；只读，不写回执。"""
    rule_version = rule_version or ctx.rule_version()
    limit = DUE_ORDER[due]
    findings = []
    unknown = []
    for step in applicable(ctx, task, rule_version):
        if DUE_ORDER[step["due"]] > limit:
            continue
        try:
            projection = compute_P(ctx, task, step["id"], rule_version=rule_version)
        except KeyError:
            # 运行期未知 step id 被略过时留痕，不静默（P3）
            unknown.append(step["id"])
            continue
        state, receipt = receipt_state(task, step["id"], projection, rule_version)
        base = {"id": step["id"], "mode": step["mode"], "due": step["due"]}
        if state is None and step["id"] in RULE_CLASS_STEPS and _has_stale_rule_receipt(
                task, step["id"], projection, rule_version):
            findings.append(dict(base, status="missing", code="WF_CHECK_STALE",
                                 facts={"reason": "receipt produced under different framework rules"}))
            continue
        # 门禁重核完成判据：回执只是证据，不能替代对当前事实的核验（机制稿 §11.2）
        satisfied, code, facts = verify_step(ctx, task, step["id"], rule_version=rule_version)
        if not satisfied:
            findings.append(dict(base, status="missing", code=code, facts=facts))
        elif state == "completed":
            findings.append(dict(base, status="completed"))
        else:
            findings.append(dict(base, status="satisfied", code=None, facts=facts))
    if unknown:
        findings.append({"id": "__unknown_steps__", "mode": "once", "due": "before_execute",
                         "status": "unknown", "code": None, "facts": {"steps": sorted(set(unknown))}})
    return findings


def evaluate_instance(ctx, run):
    """实例门禁（只读）：当前步骤、各步骤结果，以及 `run advance` 会等什么（机制稿 §7.3、§11.2）。

    只读断言：不写游标、不写 `step_results`、不建任务。判定的每一条都来自记录事实；
    「这一步该不该算完成」仍按任务侧 Check/finish 与人的判断。
    """
    from . import runs as runs_mod

    text = None
    snapshot = (run.get("definition") or {}).get("snapshot_path")
    path = join(ctx.root, snapshot) if snapshot else None
    if path is not None and os.path.exists(path):
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
    doc, problems = runs_mod.parse_definition(text) if text else (None, [])
    cursor = run.get("cursor") or {}
    step_results = run.get("step_results") or {}
    task_map = run.get("task_map") or {}
    applicability = runs_mod._applicability(run.get("creation_decision") or {}, doc or {})
    steps = []
    for step in runs_mod._ordered_steps(doc or {}):
        step_id = step["id"]
        result = step_results.get(step_id) or {}
        mapping = task_map.get(step_id) or {}
        steps.append({"id": step_id, "type": step.get("type"), "required": step.get("required"),
                      "applicability": applicability.get(step_id, "applicable"),
                      "result": result.get("kind"),
                      "task": mapping.get("task_id"),
                      "current": step_id == cursor.get("step_id")})
    blocking = []
    if run.get("terminal"):
        blocking.append({"code": None, "reason": "实例已结束", "terminal": run.get("terminal")})
    elif run.get("paused"):
        blocking.append({"code": None, "reason": "实例已暂停",
                         "exit": "run resume 后继续"})
    action = run.get("action") or {}
    if action.get("state") not in (None, "done"):
        blocking.append({"code": "WF_ACTION_INCOMPLETE",
                         "reason": "实例上有未完成动作",
                         "action": {"id": action.get("id"), "kind": action.get("kind"),
                                    "state": action.get("state"),
                                    "next_step": action.get("next_step")}})
    if problems:
        blocking.append({"code": "WF_HISTORY_UNRESOLVED",
                         "reason": "固定快照不可静态解析", "problems": problems})
    current_id = cursor.get("step_id")
    if current_id:
        current = step_results.get(current_id) or {}
        mapping = task_map.get(current_id) or {}
        if current.get("kind") in ("satisfied", "skipped"):
            blocking.append({"code": None, "reason": "当前步骤已结算，下一步待 advance 推进",
                             "step": current_id, "result": current.get("kind")})
        elif mapping.get("task_id"):
            from . import tasks as tasks_mod

            task = tasks_mod.load_task(ctx.root, mapping["task_id"])
            if not isinstance(task, dict):
                blocking.append({"code": "WF_HISTORY_UNRESOLVED",
                                 "reason": "当前步骤映射的任务记录缺失或不可读",
                                 "step": current_id, "task": mapping["task_id"]})
            else:
                blocking.append({"code": None,
                                 "reason": "等待任务完成（advance 只认正常归档+持久化）",
                                 "step": current_id, "task": mapping["task_id"],
                                 "task_status": task.get("status"),
                                 "task_phase": task.get("phase"),
                                 "task_terminal": task.get("terminal")})
        else:
            step = next((item for item in steps if item["id"] == current_id), None)
            blocking.append({"code": "WF_SEMANTIC_DECISION" if (step or {}).get("type") == "human" else None,
                             "reason": ("人判步骤待答" if (step or {}).get("type") == "human"
                                        else "步骤尚无结果"),
                             "step": current_id})
    return {"run": run.get("id"), "cursor": cursor, "steps": steps,
            "blocking": blocking, "closure": run.get("closing"),
            "terminal": run.get("terminal")}


def evaluate_instance_cli(ctx, run_id, due):
    """`gate` 的实例分支：只读断言 + 三档输出（与任务分支同一套输出形状）。"""
    from . import protocol as protocol_mod, runs as runs_mod

    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise _cli_error("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    from . import eligibility as eligibility_mod

    if not eligibility_mod.run_record(run)["schema_current"]:
        raise _cli_error("WF_RECORD_INVALID", {
            "reason": "unsupported run schema_version",
            "run": run_id, "record_schema": run.get("schema_version"),
            "current_schema": eligibility_mod.RUN_SCHEMA_VERSION})
    report = evaluate_instance(ctx, run)
    # 实例完成事实与执行入口共用同一投影（`runs.instance_settlement`）：终态已落但记录组
    # （自身或子对象）未闭合时，`gate --run` 不得说"无可推进项"（H03/H04）。
    settlement = runs_mod.instance_settlement(ctx, run)
    position = codes.position(scope="run", step_id=(run.get("cursor") or {}).get("step_id"),
                              action_id=(run.get("action") or {}).get("id"),
                              action_state=(run.get("action") or {}).get("state"))
    blocking = [item for item in report["blocking"] if item.get("code")]
    if blocking:
        first = blocking[0]
        return codes.result(
            first["code"],
            object={"id": run_id},
            position_=position,
            next_="按 blocking 的第一条处理后重试（只读断言：本次未写入任何记录）",
            facts={"due": due, "blocking": report["blocking"], "steps": report["steps"],
                   "cursor": report["cursor"], "note": "只读断言，不写游标与 step_results"},
        )
    if report["terminal"] and not settlement["complete"]:
        _resume = runs_mod._settlement_resume_command(settlement)
        _diagnose = _resume == "wf inspect"
        return codes.result(
            "WF_OK",
            object={"id": run_id},
            position_=position,
            next_=(protocol_mod.MISSING_FINAL_RUN_GROUP_NEXT
                   if settlement.get("record_reason") == protocol_mod.MISSING_FINAL_RUN_GROUP else
                   f"实例已落终态，但子记录缺失/不可核实：先 `{_resume}` 只读诊断"
                   "（不要把它当作已完整持久化）"
                   if _diagnose else
                   "实例已落终态，但记录组未闭合：先重入 `" + _resume
                   + "` 续做固定提交步骤，再重入同一条结案命令核对"
                   "（不要把它当作已完整持久化）"),
            facts={"due": due, "blocking": report["blocking"], "steps": report["steps"],
                   "cursor": report["cursor"], "terminal": report["terminal"],
                   "persisted": False, "record_pending": settlement["record_pending"],
                   "pending_task_records": settlement["pending_task_records"],
                   "missing": settlement.get("missing") or [],
                   "unverifiable": settlement.get("unverifiable") or [],
                   "closing_mode": settlement.get("closing_mode"),
                   "note": "只读断言，不写游标与 step_results"},
        )
    return codes.result(
        "WF_OK",
        object={"id": run_id},
        position_=position,
        next_=("实例已结束，无可推进项" if report["terminal"] else "按 advance 推进当前步骤"),
        facts={"due": due, "blocking": report["blocking"], "steps": report["steps"],
               "cursor": report["cursor"], "terminal": report["terminal"],
               "persisted": settlement["complete"] if report["terminal"] else None,
               "pending_task_records": settlement["pending_task_records"],
               "note": "只读断言，不写游标与 step_results"},
    )


def evaluate_cli(ctx, due, target=None):
    """gate 命令：只读断言。S1 起支持显式 `--task`/`--run`；否则取旧绑定。"""
    from . import runs as runs_mod
    from . import session as session_mod
    from . import tasks as tasks_mod

    key = ctx.key(required=False)
    if target:
        object_ref = dict(target)
    else:
        if not key:
            return codes.result(
                "WF_OK",
                facts={"bound": False, "due": due},
                next_="带 `--task <id>`/`--run <id>` 查询，或人显式调用 `wf-start` 选择对象",
            )
        object_ref = session_mod.object_ref(key) or {}
        if not object_ref:
            return codes.result("WF_OK", facts={"bound": False, "due": due}, next_="带 `--task <id>`/`--run <id>` 查询")
    if object_ref.get("kind") == "task":
        task = tasks_mod.load_task(ctx.root, object_ref.get("id"))
        if task and not eligibility.task_record(task)["schema_current"]:
            raise _cli_error("WF_RECORD_INVALID", {
                "reason": "unsupported task schema_version",
                "task": object_ref.get("id"),
                "record_schema": task.get("schema_version"),
                "current_schema": eligibility.TASK_SCHEMA_VERSION})
        if task and task.get("status") == "archived":
            # 归档是终态：门禁已在归档时消费完；再按"到点"求值会把已经批准的旧版本
            # 报成 WF_APPROVAL_MISSING（归档后计划版本不再等于批准时的版本是正常事实）。
            # 但"终态已落、记录组未入库"仍是可续做状态（`tasks.settlement_facts` 的唯一判据）：
            # 这时说"直接 task-new"会把人送离未闭合的记录组（0.0.74 复现的 P02）。
            try:
                settlement = tasks_mod.settlement_facts(ctx.root, task)
            except Exception as exc:      # noqa: BLE001 — 读不出事实时如实报不可核实
                return codes.result(
                    "WF_OK",
                    facts={"archived": True, "due": due, "record_unverifiable": True,
                           "reason": f"unreadable: {exc}"},
                    next_="归档记录无法核实（见 facts.reason）：按 `inspect` 的治理问题核对归档"
                          "目录与历史；不要重复 archive，也不要把对象当作已持久化")
            if settlement.get("violation"):
                _violation = settlement.get("violation") or {}
                _code = ("WF_PERSISTENCE_FAILED" if _violation.get("changed")
                         else "WF_COMMIT_NOT_AUTHORIZED")
                return codes.result(
                    _code,
                    facts={"archived": True, "due": due, "violation": True,
                           "commit_violation": _violation,
                           "terminal": settlement.get("terminal"),
                           "record": settlement.get("record")},
                    next_=("存在未处置的越权/改写提交（见 facts.commit_violation）：先按出口由人处置——"
                           "恢复原字节/回退该提交，或重跑 task-check 后重新确认，或由人显式登记接受额外路径；"
                           "处置前不得正常完成"))
            if settlement.get("unverifiable"):
                return codes.result(
                    "WF_OK",
                    facts={"archived": True, "due": due, "record_unverifiable": True,
                           "terminal": settlement.get("terminal"),
                           "record": settlement.get("record"),
                           "reason": settlement.get("reason")},
                    next_="归档记录无法核实（见 facts.reason）：按 `inspect` 的治理问题核对归档"
                          "目录与历史下界；不要重复 archive，也不要把对象当作已持久化")
            if settlement.get("pending_record"):
                # 续做入口按原操作类型（`tasks.settlement_facts` 的 `resume`）：放弃
                # （异常归档）不能走 `archive`——它按 finish 决定工作，必然被拒（F04）。
                resume = settlement.get("resume") or {}
                if resume.get("operation") in ("task-abandon", "task-replace"):
                    return codes.result(
                        "WF_OK",
                        facts={"archived": True, "due": due, "record_pending": True,
                               "terminal": settlement.get("terminal"),
                               "record": settlement.get("record"), "resume": resume},
                        next_=f"归档记录组尚未入库（异常归档）：先重入 "
                              f"`{resume.get('command')}` 续做记录组提交，"
                              "再用 `status --task` 核对记录是否入库；不要用 archive")
                return codes.result(
                    "WF_OK",
                    facts={"archived": True, "due": due, "record_pending": True,
                           "terminal": settlement.get("terminal"),
                           "record": settlement.get("record"), "resume": resume},
                    next_=(f"归档记录组尚未入库：先重入 `archive --task {task.get('id')}` "
                           "续做记录组提交，再用 `status --task` 核对 `archive_persisted`"))
            _archived_facts = {"archived": True, "due": due}
            _archived_next = "任务已归档；直接 `task-new --title <标题>` 建下一对象，或直接带 `--task <id>` 指向已有对象"
            if settlement.get("provenance") == "insufficient":
                _archived_facts["record_provenance"] = "insufficient"
                _archived_next += ("；记录来源证据不足（浅历史边界或历史整合）：只读 `inspect` "
                                   "核对当前内容与历史边界，不要据此 revert、重置或改写已完成记录")
            return codes.result("WF_OK", facts=_archived_facts, next_=_archived_next)
    if object_ref.get("kind") == "run":
        run = runs_mod.load_run(ctx.root, object_ref.get("id")) or {}
        current_task_id = (run.get("cursor") or {}).get("task_id")
        task = tasks_mod.load_task(ctx.root, current_task_id) if current_task_id else None
        instance = evaluate_instance_cli(ctx, object_ref.get("id"), due)
        if not isinstance(task, dict):
            return instance
        if task.get("status") == "archived":
            # 归档后的游标任务：门禁已在归档时消费完，再按"到点"求值会把正常事实报成
            # `WF_APPROVAL_MISSING`（归档后计划版本不再等于批准时的版本）。任务面只给
            # 终态事实，下一步与 `status --run` 共用 `protocol.next_for_run`——这样
            # "记录组待提交"不会被误报成可 advance/可 terminate（0.0.74 复现的 P02）。
            from . import protocol as protocol_mod

            settlement = tasks_mod.settlement_facts(ctx.root, task)
            run_facts = protocol_mod.run_view(ctx, run)
            run_facts["cursor_task_record_pending"] = bool(settlement.get("pending_record"))
            run_facts["cursor_task_record_unverifiable"] = bool(settlement.get("unverifiable"))
            task_facts = {"status": task.get("status"), "phase": task.get("phase"),
                          "paused": task.get("paused"), "suspended": task.get("suspended")}
            return codes.result(
                "WF_OK",
                object=instance.get("object"),
                position_=instance.get("position"),
                next_=protocol_mod.next_for_run(run_facts, task_facts,
                                                approved=tasks_mod._is_approved_plan(task, ctx.root)),
                facts=dict((instance.get("facts") or {}),
                           instance_gate={"code": instance.get("code"),
                                          "facts": instance.get("facts")},
                           task_settlement={"task": current_task_id,
                                            "terminal": settlement.get("terminal"),
                                            "state": settlement.get("state"),
                                            "persisted": settlement.get("persisted"),
                                            "record_pending": settlement.get("pending_record"),
                                            "record_unverifiable": settlement.get("unverifiable"),
                                            "reason": settlement.get("reason")}))
        if task.get("kind") == "ordinary":
            from . import config as config_mod

            _, problems = config_mod.load_project_config(ctx.root, allow_missing=True)
            diagnostic = config_mod.diagnostic(problems) or {}
            if diagnostic.get("recovery"):
                return codes.result(
                    "WF_RECORD_INVALID",
                    object=instance.get("object"),
                    position_=instance.get("position"),
                    next_=diagnostic["recovery"],
                    facts=dict((instance.get("facts") or {}), due=due,
                               project_config=diagnostic),
                )
            state = tasks_mod.effective_baseline_config(ctx.root)
            if not state.get("effective"):
                facts = tasks_mod.effective_config_problem_facts(state, entry="gate")
                return codes.result(
                    "WF_CAPABILITY_UNAVAILABLE",
                    object=instance.get("object"),
                    position_=instance.get("position"),
                    next_=facts.get("next"),
                    facts=dict((instance.get("facts") or {}), due=due, **facts),
                )
        _adopted_review = tasks_mod.adopted_review_facts(ctx, task)
        _review_fact = {"internal_review": _adopted_review} if _adopted_review else {}
        if due != "before_archive":
            # 其余时点看实例面（步骤/等待原因），把当前任务的门禁作为附带事实并列
            return codes.result(
                instance.get("code") or "WF_OK",
                object=instance.get("object"),
                position_=instance.get("position"),
                next_=instance.get("next"),
                facts=dict((instance.get("facts") or {}),
                           **_review_fact,
                           task_gate={"task": current_task_id,
                                      "findings": evaluate(ctx, task, due),
                                      **_review_fact}))
        # 实例内当前任务的门禁缺口是真要看的（wf-finish 的收尾预检）；实例门禁作为附带事实，
        # 不能拿它替掉任务面的结论（八轮审查 b-4）。
        task_findings = evaluate(ctx, task, due)
        blocking = [item for item in task_findings if item["status"] == "missing"]
        facts = dict((instance.get("facts") or {}), instance_gate={
            "code": instance.get("code"), "facts": instance.get("facts"),
        }, task_gate={
            "task": current_task_id,
            "blocking": blocking,
            "findings": task_findings,
            **_review_fact,
        }, **_review_fact)
        if blocking:
            first = blocking[0]
            _first_exits = (first.get("facts") or {}).get("exits")
            payload = codes.result(
                first["code"] or "WF_CHECK_FAILED",
                object={"id": current_task_id},
                position_=codes.position(scope="run", task_id=current_task_id,
                                         step_id=(run.get("cursor") or {}).get("step_id")),
                next_=first.get("next") or "按缺口补齐后重查",
                facts=dict(facts, due=due, preview=True, **({"exits": _first_exits}
                                                           if isinstance(_first_exits, (list, tuple)) and _first_exits
                                                           else {})),
            )
            return payload
        return codes.result("WF_OK", facts=dict(facts, due=due),
                            position_=codes.position(scope="run", task_id=current_task_id),
                            next_="当前任务的门禁缺口为空：可继续收尾（实例层面见 facts.instance_gate）")
    if object_ref.get("kind") != "task":
        raise _cli_error("WF_BINDING_MISMATCH",
                         {"reason": "bound object is neither task nor run", "object": object_ref})
    task = tasks_mod.load_task(ctx.root, object_ref.get("id"))
    if task is None:
        raise _cli_error("WF_RECORD_INVALID", {"missing_task": object_ref.get("id")})
    if not eligibility.task_record(task)["schema_current"]:
        raise _cli_error("WF_RECORD_INVALID", {
            "reason": "unsupported task schema_version",
            "task": object_ref.get("id"),
            "record_schema": task.get("schema_version"),
            "current_schema": eligibility.TASK_SCHEMA_VERSION})
    _pending_op = tasks_mod.pending_operation_projection(ctx.root, task)
    if _pending_op and _pending_op.get("violation"):
        _violation = _pending_op.get("violation") or {}
        _code = ("WF_PERSISTENCE_FAILED" if _violation.get("changed")
                 else "WF_COMMIT_NOT_AUTHORIZED")
        return codes.result(
            _code,
            object={"id": task.get("id"), "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"),
                                     task_id=task.get("id")),
            next_=tasks_mod.pending_operation_next(task, _pending_op),
            facts={"due": due, "pending_operation": _pending_op,
                   "violation": True, "commit_violation": _violation})
    if _pending_op and (_pending_op.get("operation") == "spec.update"
                        or _pending_op.get("record_problem")):
        return codes.result(
            "WF_RECORD_INVALID" if _pending_op.get("record_problem") else "WF_ACTION_INCOMPLETE",
            object={"id": task.get("id"), "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"),
                                     task_id=task.get("id"),
                                     action_id=(task.get("action") or {}).get("id"),
                                     action_state=(task.get("action") or {}).get("state")),
            next_=tasks_mod.pending_operation_next(task, _pending_op),
            facts={"due": due, "pending_operation": _pending_op})
    if (_pending_op and _pending_op.get("business_landed")
            and _pending_op.get("operation") == "task.archive"):
        recheck = scope_recheck_problem(ctx, task)
        if recheck is not None:
            return codes.result(
                recheck["code"],
                object={"id": task.get("id"), "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"),
                                         task_id=task.get("id")),
                next_=(f"人签归属改变了交付面：先重跑 `task-check --task {task.get('id')}` "
                       "绑定当前内容，再重入 "
                       f"`archive --task {task.get('id')}`"),
                facts=recheck["facts"])
        return codes.result(
            "WF_OK",
            object={"id": task.get("id"), "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
            next_=tasks_mod.pending_operation_next(task, _pending_op),
            facts={"due": due, "pending_operation": _pending_op,
                   "business_landed": True})
    if due != "before_execute" or task.get("kind") == "ordinary":
        from . import config as config_mod

        # 诊断口径：结构损坏先按既有恢复出口报告；普通任务的有效配置判定在其后。
        _, problems = config_mod.load_project_config(ctx.root, allow_missing=True)
        diagnostic = config_mod.diagnostic(problems) or {}
        if diagnostic.get("recovery"):
            return codes.result(
                "WF_RECORD_INVALID",
                object={"id": task.get("id"), "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id")),
                facts={"due": due, "project_config": diagnostic},
                next_=diagnostic["recovery"],
            )
        if task.get("kind") == "ordinary":
            state = tasks_mod.effective_baseline_config(ctx.root)
            if not state.get("effective"):
                facts = tasks_mod.effective_config_problem_facts(state, entry="gate")
                return codes.result(
                    "WF_CAPABILITY_UNAVAILABLE",
                    object={"id": task.get("id"), "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"),
                                             task_id=task.get("id")),
                    next_=facts.get("next"),
                    facts=dict({"due": due}, **facts),
                )
    findings = evaluate(ctx, task, due)
    blocking = [item for item in findings if item["status"] == "missing"]
    _adopted_review = tasks_mod.adopted_review_facts(ctx, task)
    _review_fact = {"internal_review": _adopted_review} if _adopted_review else {}
    position = codes.position(
        scope="task", phase=task.get("phase"), task_id=task.get("id"),
        action_id=(task.get("action") or {}).get("id"),
        action_state=(task.get("action") or {}).get("state"),
    )
    if blocking:
        first = blocking[0]
        _first_exits = (first.get("facts") or {}).get("exits")
        return codes.result(
            first["code"] or "WF_CHECK_FAILED",
            object={"id": task.get("id"), "name": task.get("title")},
            position_=position,
            next_="按 missing 清单补齐对应步骤后重试",
            facts=dict({"due": due, "missing": blocking, "all": findings}, **_review_fact,
                       **({"exits": _first_exits}
                          if isinstance(_first_exits, (list, tuple)) and _first_exits else {})),
        )
    # 门禁缺口为空时的下一步必须是**可执行入口**（位置表，与 `status` 同一张表）：
    # 此前回「继续当前步骤」——那不是命令名（2026-12-13 冷启动实测）。
    from . import protocol as protocol_mod

    next_text = protocol_mod.next_for_task(
        task, approved=tasks_mod._is_approved_plan(task, ctx.root))
    extra_facts = {"due": due, "steps": findings, **_review_fact}
    if due == "before_archive":
        # gate 只承诺“该时点 required 步骤满足”；若步骤之外仍有归档阻断（未关闭 blocking、
        # 暂停/挂起、未完成动作等），必须明说不能据此直接收工。
        ok_nonstep, nonstep_code, nonstep_facts = final_gate_nonstep(ctx, task)
        if not ok_nonstep:
            extra_facts["archive_blockers"] = [{"code": nonstep_code,
                                                "facts": nonstep_facts}]
            next_text = ("required 步骤在该时点已满足，但归档前仍有阻断（"
                         + str(nonstep_code or "WF_ACTION_INCOMPLETE")
                         + "）：按 facts.archive_blockers 处置；这不等于现在可以直接收工归档")
        else:
            extra_facts["archive_ready"] = True
    return codes.result(
        "WF_OK",
        object={"id": task.get("id"), "name": task.get("title")},
        position_=position,
        next_=next_text,
        facts=extra_facts,
    )


def _cli_error(code, facts):
    from . import cli

    return cli.CliError(code, facts)


# --------------------------------------------------------------------------
# 最终门禁（§9.3 八项）
# --------------------------------------------------------------------------




def final_gate(ctx, task, ignore_action_id=None):
    """返回 (ok, code, facts)；第 8 项的人调用与归档提交由 archive 动作核。"""
    rule_version = ctx.rule_version()
    findings = evaluate(ctx, task, "before_archive", rule_version=rule_version)
    blocking = [item for item in findings if item["status"] == "missing"]
    if blocking:
        return False, blocking[0]["code"] or "WF_CHECK_FAILED", {"missing": blocking, "all": findings}
    ok, code, facts = final_gate_nonstep(ctx, task, ignore_action_id=ignore_action_id)
    if not ok:
        return ok, code, facts
    return True, None, {"steps": findings}


def final_gate_nonstep(ctx, task, ignore_action_id=None):
    """最终门禁的 nonstep 段（⑥ 提取：原 `final_gate` 的第 1–10 项原样搬出）。

    步骤面由 `final_gate` 先跑（顺序短路，见 `gates.py:865-871`）；这里是**步骤面之外**
    的全部阻断。归档命令与归档提交前的只读预检（D4）调同一个函数——不是第二套实现。
    """
    check = task.get("check") or {}
    if check.get("result") != "pass":
        # 当前 Check 不是 pass 时也要把 "required 验收项未核实" 的**可执行出口**说出来：
        # 否则 `verify resolve` 落档后仍被同一句「check 不是 pass」送回重试（2026-11-28 A1-2）。
        from . import projection as projection_mod

        pending_required = projection_mod.required_unverified(ctx, task)
        facts = {"reason": "current check is not pass", "check": check.get("id")}
        if pending_required:
            facts["pending_required_unverified"] = pending_required
            facts["exits"] = [
                "failed 是已核实缺陷：先修复，再重跑 task-check；不能以收窄/接受风险结案",
                "pending（未核实）项：用 `verify resolve --kind narrow` 落四项依据，"
                "再按 `task-replan` 收窄 PRD 验收口径、重新批准并重检",
                "目标/范围确实放弃时按设计稿 §5.6 异常归档",
            ]
        return False, "WF_CHECK_FAILED", facts
    if task.get("entry_snapshot") is not None:
        verdict = check_validity(ctx, task)
        if not verdict["valid"]:
            return False, verdict["code"], verdict["facts"]
    # 「判断不了」只挂起最终结论，不冻结中途动作（v42 §5.3）：在归档口拦下即可
    # 只按**当前有效**判断算待决：被人回答/更正过的条目由新条目 supersedes 承接，
    # 历史照留（append-only），但不再算"还没回答"。否则诚实求助会变成流程死路。
    from . import judgments as judgments_mod

    escalated = judgments_mod.pending_escalations(task)
    if escalated:
        return False, "WF_SEMANTIC_DECISION", {
            "escalated": [{"kind": item.get("kind"), "question": item.get("escalated_question")}
                          for item in escalated],
            "reason": "有判断被 escalated 交人：最终结论挂起，等人回答",
            "exits": ["人回答后用 kind 相同的新 judgment 收口（supersedes 指向被挂起那条）",
                      "人直接裁定本轮不继续，按设计稿 §5.6 异常归档"],
        }
    # S5b/4.9：required 验收项未核实 → 阻断收工（只能收窄四项或异常归档，不接受"接受风险"）
    from . import projection as projection_mod

    pending_required = projection_mod.required_unverified(ctx, task)
    if pending_required:
        return False, "WF_SEMANTIC_DECISION", {
            "pending_required_unverified": pending_required,
            "reason": "required 验收项未核实：只能收窄规划或异常归档",
        "exits": ["`verify resolve --kind narrow` 落四项依据（只落档，不改 Check）",
                  f"按 `task-replan --task {task.get('id')} --decision <文件>` 收窄 PRD 验收口径、"
                  "重新批准并重检",
                  "按设计稿 §5.6 异常归档"],
        }
    # S6 的第 3/4 项：blocking 必须已被处置（"不处置"不是关闭，K10/K4b）
    from . import review as review_mod

    open_items = review_mod.open_findings(ctx, task)
    if open_items["blocking"]:
        return False, "WF_UNRESOLVED_BLOCKING", {
            "unaddressed_blocking": open_items["blocking"],
            "unavailable_reports": open_items["unavailable"],
            "exits": ["按 K4b 由非提出者复核后以 dispositions 关闭（决策 + 证据 + recheck_by）",
                      "由人确认重分类（改变 severity/类别的判断）",
                      "按 §5.6 异常归档"],
        }
    # 降级条目的齐全性在归档门禁核（不分轻量/复杂），不受 review-passed 的 complex 条件裁剪
    plan_now = task.get("plan") or {}
    if plan_now.get("complexity") != "complex":
        downgrades = [item for item in plan_now.get("complexity_reasons") or [] if item.get("downgrade")]
        incomplete = [item for item in downgrades if not item.get("reason") or not item.get("evidence")]
        if incomplete:
            return False, "WF_SEMANTIC_DECISION", {
                "incomplete_downgrade": incomplete,
                "reason": "complex 降级为 light 须有理由与证据（降级条目必须带 reason 与 evidence）",
            }
    from . import tasks as tasks_mod

    blockers = tasks_mod.dependency_blockers(ctx.root, task)
    if blockers:
        return False, "WF_DEPENDENCY_UNMET", {"unmet": blockers}
    # 重复调试只作诊断提醒，不再作为归档前置（2026-12-07）：失败次数是事实，根因是否
    # 相同、是否值得复盘由 AI 按证据判断。提醒在 Check facts 与归档草稿的 `debug_repeat`
    # 里可见；AI 判断为同一问题时按需 `task-retrospect`，不再由机制转成复盘义务。
    pending = actions.pending(task)
    if pending and pending.get("id") == ignore_action_id:
        pending = None
    if task.get("suspended") or task.get("paused"):
        if pending:
            return False, "WF_ACTION_INCOMPLETE", {"action": pending.get("id"), "state": pending.get("state")}
        return False, "WF_ACTION_INCOMPLETE", {
            "reason": "task still paused or suspended",
            "paused": task.get("paused"), "suspended": task.get("suspended"),
            "exits": ["`task-resume --task <id>` 恢复暂停任务",
                      "`task-reassess --task <id>` 处置挂起后继续"]}
    if pending:
        return False, "WF_ACTION_INCOMPLETE", {"action": pending.get("id"), "state": pending.get("state")}
    # C3（⑥）分两档（2026-12-11 R4 / 人裁 D5，唯一分档实现 `review.split_unverifiable`）：
    # - 该轮已有 pass 判定：报告后来缺失/损坏/被改只是**保管事实**（`evidence_unavailable`），
    #   不阻断归档——verdict 按记录成立；
    # - 该轮未判定/非 pass：报告不可核就说不清"还有没有未关闭的已知缺陷"，fail-closed 交回
    #   （恢复可核 / 重新判定 / 重新审查）。判定时刻的报告可读要求
    #   （`review-decide` 的 material_state 与报告校验）一行未动。
    decided_evidence, undecided_evidence = review_mod.split_unverifiable(ctx, task)
    if undecided_evidence:
        return False, "WF_REVIEW_INVALID", {
            "reason": "unverifiable_evidence",
            "unverifiable": undecided_evidence,
            "evidence_unavailable": decided_evidence,
            "exits": ["找回原字节（restore_bytes）：报告重新可核实后该条离开 unverifiable",
                      "或重新审查/重新判定；不再提供 accept-unknown 人签放行",
                      "该轮尚未判定：补回报告后 `review-import --task "
                      f"{task.get('id')}` / `review-decide --task {task.get('id')}` 正常判定",
                      "按设计稿 §5.6 异常归档（不把放弃当成满足条件的手段）"],
        }
    return True, None, ({"evidence_unavailable": decided_evidence} if decided_evidence else {})
