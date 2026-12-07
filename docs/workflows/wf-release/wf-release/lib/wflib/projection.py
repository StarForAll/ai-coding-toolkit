"""projection.py — 可重建投影（K8）与审计线索（K9）。

K8 的原则：**投影是记录的函数**，删掉能重建，`--check` 断言等值。这里提供的三个投影都不落盘
（`open-items` / `attribution` / 判断骨架），因此"删掉重建"恒成立；`--check` 做两件能真出错的事：
① 同一记录连算两次必须等值（纯函数性）；② 若运行态里存在缓存副本，必须与重算值等值。

K9 的承诺只到"局部损坏/提交后改写可检出"：写链按 `task.actions` 的 id 顺序与 `write_mark`
锚定核对；提交按 trailer 分三态——有 `wf-task:` 标记（attributed）/ 人裁决归属（adjudicated）/
无标记且无裁决（external）。不承诺防伪造。
"""

from __future__ import annotations

import os
import subprocess

from . import records


def open_items(ctx, task):
    """未结事项（S8/S5b 的可重建投影）：未核实项、未处置 finding、被驳回未处置判断。"""
    from . import review as review_mod

    # 只从任务记录直接派生，**不调用 skeleton**：open_items ← skeleton 是环的一部分
    rejected = [{"at": item.get("at"), "kind": item.get("kind"), "decision": item.get("decision")}
                for item in (task.get("judgments") or [])
                if isinstance(item, dict)
                and (item.get("challenged") or {}).get("conclusion") == "rejected"
                and not item.get("resolved_by") and not item.get("waived_by")]
    unverified = []
    for entry in ((task.get("check") or {}).get("acceptance_results") or []):
        if not isinstance(entry, dict):
            continue
        if entry.get("conclusion") == "passed":
            continue
        acceptance_id = entry.get("acceptance_id")
        resolution = (task.get("unverified_resolutions") or {}).get(str(acceptance_id))
        unverified.append({"acceptance_id": acceptance_id,
                           "conclusion": entry.get("conclusion"),
                           "required": is_required(task, acceptance_id),
                           "resolved": bool(resolution),
                           "resolution": resolution})
    findings = review_mod.open_findings(ctx, task)
    return {
        "unverified": unverified,
        "unaddressed_findings": findings["unaddressed"],
        "unaddressed_blocking": findings["blocking"],
        "rejected_unresolved": rejected,
        "count": len(unverified) + len(findings["unaddressed"]) + len(rejected),
    }


def attribution(ctx, task):
    """归属投影：提交三态 + 未归属的未提交路径（K9 的 trailer 三态）。"""
    base = task.get("baseline_head")
    task_id = task.get("id")
    attributed, adjudicated, external = [], [], []
    output = _git(ctx.root, ["log", "--format=%H%x1f%B%x1e", f"{base}..HEAD"]) if base else None
    if output:
        attributed, adjudicated, external = classify_commits(output, task_id, task)
    return {"base": base, "attributed": attributed, "adjudicated": adjudicated,
            "external": external, "available": output is not None,
            "unattributed_paths": [] if output else []}


def classify_commits(raw, task_id, task=None):  # noqa: D401 — 说明见 docstring
    """把 `git log` 输出（`%H%x1f%B%x1e`）分成 attributed / adjudicated / external 三态。

    用 `\x1f`（字段）与 `\x1e`（记录）作分隔，不用 `\x00\x00`——后者与 git 的输出不齐，
    会把多提交压成一条（实测：5 条本任务提交被判成 1 条 external）。
    """
    attributed, adjudicated, external = [], [], []
    known = sorted({record.strip("\n\x00 ").partition("\x1f")[0].strip()
                    for record in (raw or "").split("\x1e")} - {""})
    for record in (raw or "").split("\x1e"):
        record = record.strip("\n\x00 ")
        if not record:
            continue
        sha, _sep, body = record.partition("\x1f")
        sha = sha.strip()
        if not sha:
            continue
        markers = [line.split("wf-task:", 1)[1].strip()
                   for line in body.splitlines() if "wf-task:" in line]
        if task_id and task_id in markers:
            attributed.append(sha)
        elif task_id and task and _adjudicated(task, sha, known):
            adjudicated.append(sha)
        else:
            external.append(sha)
    return attributed, adjudicated, external


def _adjudicated(task, sha, known=()):
    """归属决定按**完整提交号**精确匹配；旧短号前缀匹配并要求**全局唯一**。

    此前用 `recorded.startswith(sha[:7])`：短前缀在长串上永不匹配（记录短、查询长时失效），
    而 7 位前缀又可能命中另一个提交（六轮复核 b.7）。记录侧已在 `task-attribute` 归一为全长，
    因此新记录走精确相等；旧短号只在"本段历史里只有这一个提交以它为前缀"时放行，
    `known` 是本次解析看到的全部提交号（同一短号命中两个提交时分不清是哪条，都不归属）。
    """
    decisions = [entry for entry in (task.get("attribution") or {}).get("decisions") or []
                 if isinstance(entry, dict) and entry.get("commit")]
    for entry in decisions:
        if str(entry.get("commit")) == sha:
            return True
    candidates = {str(item) for item in known or ()}
    for entry in decisions:
        recorded = str(entry.get("commit"))
        if len(recorded) < len(sha) and sha.startswith(recorded):
            matches = [item for item in candidates if item.startswith(recorded)]
            return len(matches) == 1
    return False


def audit_chain(task):
    """写链核对（K9）：动作按 id 序列、`write_mark` 锚定最后一个动作、时间单调。"""
    actions = [item for item in task.get("actions") or [] if isinstance(item, dict)]
    problems = []
    seen = set()
    last_at = None
    for index, action in enumerate(actions):
        identifier = action.get("id")
        if not identifier:
            problems.append({"index": index, "reason": "action lacks id"})
            continue
        if identifier in seen:
            problems.append({"index": index, "reason": "duplicate action id", "id": identifier})
        seen.add(identifier)
        at = action.get("at")
        if last_at and at and str(at) < str(last_at):
            problems.append({"index": index, "reason": "action time goes backwards", "at": at, "prev": last_at})
        if at:
            last_at = at
    mark = task.get("write_mark") or {}
    head = mark.get("action_id")
    if head and head not in seen:
        problems.append({"reason": "write_mark 指向不存在的动作", "action_id": head})
    return {"actions": len(actions), "head": head, "problems": problems,
            "guarantee": "只承诺局部损坏/提交后改写可检出，不承诺防伪造"}


def _git(root, args):
    try:
        proc = subprocess.run(["git"] + args, cwd=str(root), capture_output=True, text=True)
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


def build(ctx, task, kind):
    if kind == "open-items":
        return open_items(ctx, task)
    if kind == "attribution":
        return attribution(ctx, task)
    if kind == "audit":
        return audit_chain(task)
    if kind == "skeleton":
        from . import judgments as judgments_mod

        return judgments_mod.skeleton(ctx, task)
    raise ValueError(f"unknown projection: {kind}")


def cache_path(root, task_id, kind):
    return os.path.join(str(root), ".wf/.runtime/projections", str(task_id), f"{kind}.json")


def check(ctx, task, kind):
    """K8 的 `--check`：① 连算两次等值；② 若存在缓存副本，与之等值。"""
    first = build(ctx, task, kind)
    second = build(ctx, task, kind)
    problems = []
    if first != second:
        problems.append({"reason": "同一记录两算不等值（投影不是纯函数）", "kind": kind})
    cached = records.load_json(cache_path(ctx.root, task.get("id"), kind))
    if cached is not None and cached != first:
        problems.append({"reason": "缓存副本与重算不等值（缓存已漂移）", "kind": kind})
    return {"kind": kind, "equal": not problems, "problems": problems,
            "cached": cached is not None, "projection": first}


def is_required(task, acceptance_id):
    """该验收项是否 required：验收项自带 `required`，或其引用的验证里有一条 required。"""
    plan = task.get("plan") or {}
    required_verifications = {item.get("id") for item in plan.get("verifications") or []
                              if isinstance(item, dict) and item.get("required")}
    for item in plan.get("acceptance") or []:
        if not isinstance(item, dict) or item.get("id") != acceptance_id:
            continue
        if item.get("required") is True:
            return True
        return any(vid in required_verifications for vid in item.get("verification_ids") or [])
    return False


def required_unverified(ctx, task):
    """required 且未结案的验收项（S5b/4.9）：`required` 不得以"接受风险"结案，只能收窄或异常归档。"""
    items = open_items(ctx, task)["unverified"]
    return [item for item in items if item.get("required") and not item.get("resolved")]


def apply_resolutions(task, entries):
    """按顺序落档多条未核实项处置（`verify resolve` 与同批 replan/approve 决定的共用实现）。

    每条先核人的确认（`by=human:<来源>` + `quote`），再交给 `resolve` 做对象/状态判据。
    返回 `(records, problems)`：任一问题都不写；调用方决定错误码与出口。
    """
    if not isinstance(entries, list):
        return [], [{"reason": "resolutions must be an array", "actual": type(entries).__name__}]
    applied, problems = [], []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            problems.append({"reason": "resolution must be an object", "index": index})
            continue
        by = entry.get("by")
        quote = entry.get("quote")
        if not isinstance(by, str) or not by.startswith("human:") or not str(quote or "").strip():
            problems.append({"reason": "resolution needs a human attestation",
                             "index": index,
                             "required": {"by": "human:<来源>", "quote": "人的原话"},
                             "exits": ["由人给出 by/quote 后重跑", "不要让模型自填 human 署名"]})
            continue
        record, item_problems = resolve(
            task, entry.get("id"), kind=entry.get("kind"), evidence=entry.get("evidence"),
            reason=entry.get("reason"), impact=entry.get("impact"),
            compensation=entry.get("compensation"), by=by, quote=quote,
            source=entry.get("source") or "user-declared", at=entry.get("at"))
        if item_problems:
            problems.extend(dict(item, index=index) for item in item_problems)
            continue
        applied.append(record)
    return applied, problems


def resolve(task, acceptance_id, *, kind, evidence, reason=None, impact=None, compensation=None,
            by="human", quote=None, source=None, at=None):
    """记录一次未核实项的处置（S8 的 `verify resolve`）。

    `kind=narrow`（收窄口径）必须给齐 4.9 的四项：被收窄项 id（本参数）、不可验证的客观原因、
    影响面与被放弃的保障、补偿措施；`kind=inspection` 是人工核验，必须有 evidence。

    本入口只**落档**，不改变当前 Check（`check.acceptance_results` 与 `result` 不动）：
    实质收窄是规划变化，须走 `task-replan` + 重新批准 + 重检；失败是已核实缺陷，不能收窄。
    这两句由 `verify resolve` 的 next 与 Finish 门禁的 exits 共同消费（2026-11-28 A1-2）。
    """
    problems = []
    if kind not in ("narrow", "inspection"):
        problems.append({"reason": "kind 取 narrow|inspection", "kind": kind})
    if not str(evidence or "").strip():
        problems.append({"reason": "必须给核验/收窄的证据"})
    if kind == "narrow":
        for name, value in (("reason", reason), ("impact", impact), ("compensation", compensation)):
            if not str(value or "").strip():
                problems.append({"reason": f"收窄必须给 {name}（4.9 四项缺一不接受）"})
    plan = task.get("plan") or {}
    plan_ids = {str(item.get("id")) for item in plan.get("acceptance") or []
                if isinstance(item, dict) and item.get("id")}
    results = {str(item.get("acceptance_id") or item.get("id")): item
               for item in ((task.get("check") or {}).get("acceptance_results") or [])
               if isinstance(item, dict) and (item.get("acceptance_id") or item.get("id"))}
    key = str(acceptance_id)
    if key not in plan_ids and key not in results:
        problems.append({
            "reason": "验收项不在当前批准 plan.acceptance 或本次 Check 结果中",
            "acceptance": acceptance_id,
            "known": sorted(plan_ids | set(results)),
            "exits": ["核对 --id；不存在的 id 不产生处置",
                      "若验收项换过 id：回 Plan 对齐后再处置"]})
        return None, problems
    result = results.get(key) or {}
    conclusion = result.get("conclusion")
    if kind == "narrow":
        if conclusion == "passed":
            problems.append({"reason": "验收项已 passed，无需处置", "acceptance": acceptance_id})
            return None, problems
        if key not in results:
            problems.append({
                "reason": "当前 Check 没有该验收项结果；先跑 task-check 再决定是否收窄",
                "acceptance": acceptance_id,
                "exits": ["先重跑 task-check；只有 pending（未核实）项才可收窄"]})
            return None, problems
        if conclusion == "failed":
            problems.append({
                "reason": "failed 是已核实的缺陷，不是不可验证；不能以收窄结案",
                "acceptance": acceptance_id,
                "exits": ["修复对应缺陷后重跑 task-check",
                          "范围/目标确实要放弃时按设计稿 §5.6 异常归档"]})
            return None, problems
    if problems:
        return None, problems
    resolutions = dict(task.get("unverified_resolutions") or {})
    record = {"kind": kind, "evidence": evidence, "by": by,
              "at": at or records.now_str()}
    if quote is not None:
        record["quote"] = quote
    if source is not None:
        record["source"] = source
    if kind == "narrow":
        record.update({"reason": reason, "impact": impact, "compensation": compensation})
    resolutions[key] = record
    task["unverified_resolutions"] = resolutions
    return record, []
