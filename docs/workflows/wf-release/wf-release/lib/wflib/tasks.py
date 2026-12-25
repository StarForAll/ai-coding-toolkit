"""tasks.py — 任务记录、状态迁移与人判输入落点（机制稿 §1.3、§2.2、§2.3、§5.3、§6.4）。"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid

from . import actions, codes, config, decisions as decisions_mod, eligibility, fingerprint, protocol as protocol_mod, records, scope, session as session_mod
from .paths import join

TASK_SCHEMA_VERSION = eligibility.TASK_SCHEMA_VERSION

TASKS_REL = ".wf/tasks"
ARCHIVE_REL = ".wf/tasks/archive"
PLAN_MARKER = "<!-- wf-plan:v1 -->"
PLAN_Q_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)?\*{0,2}plan-q-(\d+)\*{0,2}\s*[：:.)]")
TASK_ID_RE = re.compile(r"^(\d{4}-[0-9a-f]{32})(?:-(.+))?$")

TASK_OWNED_FIELDS = (
    "schema_version", "id", "revision", "created_at", "updated_at", "write_mark", "action",
    "title", "kind", "status", "phase", "paused", "suspended", "terminal", "archived_at", "creation",
    "prerequisites", "rework_of", "successor_id", "run_id", "independent_resume", "plan",
    "entry_snapshot", "baseline_head", "attribution", "check", "check_history", "execution",
    "reviews", "curation", "knowledge", "retrospective", "handoff", "disposition",
    "commit_grants", "finish_decision",
)


class TaskError(Exception):
    def __init__(self, code, facts=None, next_=None):
        super().__init__(code)
        self.code = code
        self.facts = facts or {}
        self.next = next_


# --------------------------------------------------------------------------
# 目录与记录
# --------------------------------------------------------------------------


def new_task_id():
    return f"{records.utc_now().strftime('%Y')}-{uuid.uuid4().hex}"


def slugify(title: str) -> str:
    """目录名 slug：**只保留 ASCII**（2026-11-07）。

    真实 dogfood 里出现过 `2026-3ef38…-初始化-wf-基线-项目配置与-spec-骨架` 这种中文目录，
    在转录里已经出现乱码、跨工具链也有风险。标题照旧存记录（`task.title`），只是不进路径。
    """
    ascii_only = title.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_only).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned[:48].strip("-") or "task"


def dir_name(task_id, title):
    return f"{task_id}-{slugify(title)}"


def _task_dirs(root):
    base = join(root, TASKS_REL)
    active = []
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name)
            if os.path.isdir(path) and name != "archive":
                active.append(path)
    archived = []
    archive_root = join(root, ARCHIVE_REL)
    if os.path.isdir(archive_root):
        for month in sorted(os.listdir(archive_root)):
            month_dir = os.path.join(archive_root, month)
            if not os.path.isdir(month_dir):
                continue
            for name in sorted(os.listdir(month_dir)):
                path = os.path.join(month_dir, name)
                if os.path.isdir(path):
                    archived.append(path)
    return active, archived


def broken_task_dirs(root):
    """现扫任务目录层级：非空但缺 task.json 的任务目录（不含容器与任务内部子目录）。"""
    found = []
    active = join(root, ".wf/tasks")
    archive = join(active, "archive")
    candidates = []
    if os.path.isdir(active):
        candidates.extend(os.path.join(active, name) for name in os.listdir(active)
                          if name != "archive" and os.path.isdir(os.path.join(active, name)))
    if os.path.isdir(archive):
        # 归档区固定两层：archive/<YYYY-MM>/<task-dir>
        for month in os.listdir(archive):
            month_path = os.path.join(archive, month)
            if not os.path.isdir(month_path):
                continue
            candidates.extend(os.path.join(month_path, name) for name in os.listdir(month_path)
                              if os.path.isdir(os.path.join(month_path, name)))
    for path in candidates:
        if os.path.isfile(os.path.join(path, "task.json")):
            continue
        try:
            entries = os.listdir(path)
        except OSError:
            entries = []
        if entries:
            found.append({"path": path, "entries": sorted(entries)[:5]})
    return found


def locate_task_dirs(root, task_id):
    """完整 id 的全部匹配位置（活动区 + 归档区），供冲突诊断与定位使用。"""
    active, archived = _task_dirs(root)
    matches = []
    for path in active + archived:
        name = os.path.basename(path)
        record_path = os.path.join(path, "task.json")
        # 缺 task.json：**空壳**可忽略（移动中断留下的目录），非空目录则必须报出，
        # 不能静默当成"没有这份记录"（第十六轮复审 F16-6）。
        if not os.path.isfile(record_path):
            # 缺记录：空壳跳过；非空由 `broken_task_dirs(root)` 现扫报告，不在此处抛错
            continue
        if name == task_id or name.startswith(task_id + "-"):
            matches.append(path)
            continue
        if name.startswith(task_id):
            record = records.load_json(record_path)
            if isinstance(record, dict) and record.get("id") == task_id:
                matches.append(path)
    return matches


def task_dir(root, task_id):
    matches = locate_task_dirs(root, task_id)
    if not matches:
        return None
    if len(matches) > 1:
        # 重复记录不得静默取一个：保留双方位置并给诊断出口（设计稿 §5.4）
        raise records.RecordInvalid(
            f"duplicate task records for {task_id}: {[os.path.basename(item) for item in matches]}"
        )
    return matches[0]


def iter_tasks(root, include_archived=True):
    """遍历任务记录；损坏记录**跳过**（它由对应对象的诊断入口报告，不阻断无关操作）。

    `include_archived=False` 只扫活动区：创建判重、同名提示这类"只要在途事实"的调用
    不应因为一条旧归档的 JSON 损坏而失败。
    """
    active, archived = _task_dirs(root)
    paths = active + (archived if include_archived else [])
    for path in paths:
        try:
            record = records.load_json(os.path.join(path, "task.json"))
        except records.RecordInvalid:
            continue
        if isinstance(record, dict):
            yield path, record


def load_task(root, task_id):
    path = task_dir(root, task_id)
    if not path:
        return None
    task = records.load_json(os.path.join(path, "task.json"))
    if isinstance(task, dict) and task.get("id") not in (None, task_id):
        # carries_id：目录名被当 task id 传入时的结构化出口（2026-11-21）——cli 兜底
        # 分支据此给 "改用记录 id <X>" 提示；task_dir 只给目录 basename，便于调用方
        # 对照而不用二次扫描。其余 RecordInvalid 原因不携带这两个属性。
        error = records.RecordInvalid(
            f"task record {os.path.basename(path)} carries id {task.get('id')!r}, expected {task_id!r}"
        )
        error.carries_id = task.get("id")
        error.task_dir = os.path.basename(path)
        raise error
    return task


def _require_current_task_schema(task, task_id=None):
    """非当前 schema 的任务记录是无效输入，不能作为可写当前记录。"""
    if isinstance(task, dict) and task.get("schema_version") != TASK_SCHEMA_VERSION:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "unsupported task schema_version",
            "task": task_id or task.get("id"),
            "record_schema": task.get("schema_version"),
            "current_schema": TASK_SCHEMA_VERSION,
            "exits": ["旧 schema 任务不提供兼容或迁移；由人核对后重建当前 schema 任务",
                      "不要按当前字段假设改写旧记录"]})


def _initial_migration_block(ctx, task):
    """首次接入任务（initialize/bootstrap）的一次性 Trellis 迁移验收。"""
    if not isinstance(task, dict) or task.get("kind") not in ("initialize", "bootstrap"):
        return
    from . import trellis as trellis_mod

    conflict = trellis_mod.initial_migration_gate(ctx.root)
    if conflict is not None:
        raise TaskError(conflict.get("code") or "WF_FLOW_CONFLICT",
                        conflict.get("facts") or {},
                        next_=conflict.get("next"))


def save_task(root, path, task):
    task = dict(task)
    task["updated_at"] = records.now_str()
    task["revision"] = int(task.get("revision", 0)) + 1
    records.write_json(os.path.join(path, "task.json"), task)
    return task


def new_task_record(kind, title):
    timestamp = records.now_str()
    return {
        "schema_version": TASK_SCHEMA_VERSION,
        "id": new_task_id(),
        "revision": 0,
        "created_at": timestamp,
        "updated_at": timestamp,
        "write_mark": None,
        "action": None,
        "title": title,
        "kind": kind,
        "status": "not_started",
        "phase": "plan",
        "paused": False,
        "suspended": False,
        "terminal": None,
        "archived_at": None,
        "prerequisites": [],
        "rework_of": None,
        "successor_id": None,
        "run_id": None,
        "independent_resume": None,
        "plan": {
            "version": None,
            "artifacts": [],
            "touch_paths": [],
            "acceptance_digest": None,
            "verifications": [],
            "complexity": None,
            "complexity_reasons": [],
            "tdd": None,
            "approval": None,
            "equivalences": [],
        },
        "entry_snapshot": None,
        "baseline_head": None,
        "attribution": {"decisions": [], "inherited": []},
        "check": None,
        "check_history": [],
        "execution": {"required_steps": [], "actions": [], "human_decisions": [],
                      "workspace_exclusions": []},
        "reviews": {"last_round": 0, "launches": [], "imported": [], "dispositions": [], "result": None},
        "curation": [],
        "knowledge": None,
        "retrospective": None,
        # 交接只保留有消费者的字段（2026-12-07）：`wip` 由 stop/run 写、scope/check 读；
        # `pending` 由收工待处置写、status 读。旧记录里的 goal/decisions/progress/next/
        # ruled_out/verification_refs 只作未知字段保留，不再初始化或写入。
        "handoff": {"pending": [], "wip": None},
        "disposition": None,
        "commit_grants": [],
        "finish_decision": None,
    }


# --------------------------------------------------------------------------
# PRD 机读块
# --------------------------------------------------------------------------


def read_prd_bytes(root, task):
    """PRD 一次读取：返回 `(text, digest)`，两者出自同一次读（唯一实现）。

    `text` 保留文本模式的换行归一（`\\r\\n`/`\\r` → `\\n`），解析侧行为不变；`digest` 按
    **磁盘原始字节**计。`task-approve --draft` 预填的 `object_digest`、正式批准、机械修订、
    replan 都取这一个值——此前草稿/机械修订按原始字节、正式批准按文本重编码，CRLF 的 PRD
    会得到两个摘要，人批准完才发现绑定失败（首轮 dogfood 的直接复发路径）。
    单次读还有一层：解析与摘要不再各读一遍，同一份内容不会在两次读之间被拆开。
    """
    path = task_dir(root, task.get("id"))
    if not path:
        return None, None
    try:
        with open(os.path.join(path, "prd.md"), "rb") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return None, None
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    return text, "sha256:" + records.sha256_hex(raw)


def read_prd(root, task):
    return read_prd_bytes(root, task)[0]


def prd_digest(root, task):
    """当前 PRD 的内容摘要（与 `read_prd` 同一读数）。"""
    return read_prd_bytes(root, task)[1]


def parse_plan_block(text):
    if text is None:
        return None, ["PRD missing"]
    occurrences = text.count(PLAN_MARKER)
    if occurrences == 0:
        return None, ["wf-plan block missing"]
    if occurrences > 1:
        return None, ["wf-plan block duplicated"]
    tail = text.split(PLAN_MARKER, 1)[1]
    match = re.search(r"(?m)^(`{3,})json\s*$", tail)
    if not match:
        return None, ["wf-plan block has no json fence"]
    fence = match.group(1)
    start = match.end()
    end = tail.find("\n" + fence, start)
    if end < 0:
        end = tail.find(fence, start)
    if end < 0:
        return None, ["wf-plan json fence not closed"]
    try:
        block = records.loads(tail[start:end])
    except records.RecordInvalid as exc:
        return None, [f"wf-plan block invalid: {exc}",
                      "机读块使用 `json` 围栏；需要写入围栏字面量时用四个反引号包围整个块"]
    if not isinstance(block, dict):
        return None, ["wf-plan block must be a JSON object"]
    errors = validate_plan_block(block)
    return (None, errors) if errors else (block, [])


def validate_plan_block(block):
    errors = []
    if block.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    touch_paths = block.get("touch_paths")
    if not isinstance(touch_paths, list) or any(not isinstance(item, str) for item in touch_paths):
        errors.append("touch_paths must be a string array")
    applicability = block.get("tdd_applicability")
    if applicability is not None and applicability not in TDD_APPLICABILITY:
        errors.append(f"tdd_applicability must be one of {list(TDD_APPLICABILITY)}")
    acceptance = block.get("acceptance")
    verifications = block.get("verifications")
    if not isinstance(acceptance, list) or not acceptance:
        errors.append("acceptance must be a non-empty array")
    if not isinstance(verifications, list):
        errors.append("verifications must be an array")
        return errors
    seen_verifications = set()
    for item in verifications:
        if not isinstance(item, dict):
            errors.append("verification entry must be an object")
            continue
        vid = item.get("id")
        if not isinstance(vid, str) or not vid:
            errors.append("verification id missing")
            continue
        if vid in seen_verifications:
            errors.append(f"duplicate verification id: {vid}")
        seen_verifications.add(vid)
        invocation = item.get("invocation")
        if not isinstance(invocation, dict) or invocation.get("kind") not in ("argv", "manual"):
            errors.append(f"verification {vid}: invocation kind must be argv|manual")
        elif invocation.get("kind") == "argv":
            argv = invocation.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(token, str) for token in argv):
                errors.append(f"verification {vid}: argv must be a non-empty string array")
        else:
            if not invocation.get("criterion"):
                errors.append(f"verification {vid}: manual 验证项缺少 criterion —— 它必须在 invocation 内"
                          "（{\"invocation\": {\"kind\": \"manual\", \"criterion\": \"人看什么算通过\"}}），"
                          "不是条目顶层")
        cwd = item.get("cwd", ".")
        if cwd != ".":
            try:
                from . import paths as paths_mod

                paths_mod.normalize(cwd)
            except Exception:
                errors.append(f"verification {vid}: cwd is not a safe project-relative path")
        if item.get("consume_at") not in ("start", "check", "finish"):
            errors.append(f"verification {vid}: consume_at must be start/check/finish")
        if not isinstance(item.get("required", True), bool):
            errors.append(f"verification {vid}: required must be boolean")
        # input_refs 的唯一取值域是对象引用（机制稿 §7.1）：裸字符串不会被任何消费者读取，
        # 静默忽略会让"已声明输入"实际没有进入锚点/提交事实（2026-12-13 dogfood 0.0.73 实测）。
        refs = item.get("input_refs", [])
        if not isinstance(refs, list):
            errors.append(f"verification {vid}: input_refs must be an array")
        else:
            ref_fields = {"project": ("path",), "secret_ref": ("provider", "name"),
                          "input": ("name",), "step": ("step", "output"),
                          "action": ("action", "output")}
            for ref in refs:
                if not isinstance(ref, dict):
                    errors.append(f"verification {vid}: input_refs entries must be objects with `from`"
                                  '（裸字符串不会被读取；项目文件写 {"from": "project", "path": "..."}）')
                    continue
                kind = ref.get("from")
                if kind not in ref_fields:
                    errors.append(f"verification {vid}: input_refs from must be one of "
                                  f"{sorted(ref_fields)}")
                    continue
                if kind == "secret_ref" and ref.get("provider") not in ("env", "host_store"):
                    errors.append(f"verification {vid}: secret_ref provider must be env|host_store")
                missing = [key for key in ref_fields[kind]
                           if not isinstance(ref.get(key), str) or not ref.get(key).strip()]
                if missing:
                    errors.append(f"verification {vid}: {kind} input_ref missing {missing}")
        _cp = item.get("content_paths")
        if _cp is not None:
            if not isinstance(_cp, list) or not _cp:
                errors.append(f"verification {vid}: content_paths must be a non-empty array")
            else:
                from . import paths as _paths_mod

                for _p in _cp:
                    try:
                        _paths_mod.normalize(_p)
                    except Exception:
                        errors.append(f"verification {vid}: content_paths entry is not a safe path")
    seen_acceptance = set()
    for item in acceptance or []:
        if not isinstance(item, dict):
            errors.append("acceptance entry must be an object")
            continue
        aid = item.get("id")
        if not isinstance(aid, str) or not aid:
            errors.append("acceptance id missing")
            continue
        if aid in seen_acceptance:
            errors.append(f"duplicate acceptance id: {aid}")
        seen_acceptance.add(aid)
        if not item.get("statement"):
            errors.append(f"acceptance {aid}: statement missing")
        refs = item.get("verification_ids")
        if not isinstance(refs, list):
            errors.append(f"acceptance {aid}: verification_ids must be an array")
            continue
        for ref in refs:
            if ref not in seen_verifications:
                errors.append(f"acceptance {aid}: unknown verification id {ref}")
        _cp = item.get("content_paths")
        if _cp is not None:
            if not isinstance(_cp, list) or not _cp:
                errors.append(f"acceptance {aid}: content_paths must be a non-empty array")
            else:
                from . import paths as _paths_mod

                for _p in _cp:
                    try:
                        _paths_mod.normalize(_p)
                    except Exception:
                        errors.append(f"acceptance {aid}: content_paths entry is not a safe path")
    return errors


def step_acceptance_ids(execution):
    """步骤直接验收（空 `verification_ids`）的 id：定义声明、镜像进 plan.acceptance。"""
    ids = []
    step = (execution or {}).get("step") or {}
    for item in step.get("acceptance") or []:
        if (isinstance(item, dict) and item.get("id")
                and not item.get("verification_ids")):
            ids.append(str(item["id"]))
    return ids


def definition_verification_ids(execution):
    """定义声明并镜像进 plan 的验证 id（用于把 plan 的 manual 项归到定义出处）。"""
    ids = []
    for item in (execution or {}).get("verifications") or []:
        if not isinstance(item, dict):
            continue
        stored = item.get("stored_in") if isinstance(item.get("stored_in"), dict) else {}
        resolved = stored.get("verification_id") or item.get("id")
        if isinstance(resolved, str) and resolved:
            ids.append(resolved)
    return ids


def _human_id_entries(plan, execution=None):
    """人签对象的 `(id, 出处)` 列表（保留重复：同名跨来源要能被看见并分档）。

    出处按**每一处声明**判，不从 id 字符串反推：plan 的 manual/直接验收若来自定义声明
    （步骤验证或步骤直接验收），出处记 `definition`；PRD 自增项记 `plan`；执行契约里的
    人判点/动作记 `definition`（r7 审查 #26 证据 A）。
    """
    acceptance_ids = set(step_acceptance_ids(execution))
    verification_ids = set(definition_verification_ids(execution))
    entries = []
    for item in plan.get("verifications") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        invocation = item.get("invocation")
        if isinstance(invocation, dict) and invocation.get("kind") == "manual":
            vid = str(item.get("id"))
            entries.append((vid, "definition" if vid in verification_ids else "plan"))
    for item in plan.get("acceptance") or []:
        if isinstance(item, dict) and item.get("id") and not item.get("verification_ids"):
            aid = str(item.get("id"))
            entries.append((aid, "definition" if aid in acceptance_ids else "plan"))
    for item in (execution or {}).get("human_points") or []:
        if isinstance(item, dict) and item.get("id"):
            entries.append((str(item["id"]), "definition"))
    for entry in (execution or {}).get("actions") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("id"):
            entries.append((str(entry["id"]), "definition"))
        for point in entry.get("human_points") or []:
            if isinstance(point, dict) and point.get("id"):
                entries.append((str(point["id"]), "definition"))
    return entries


def human_object_ids(plan, execution=None):
    """一份 Check 里可被人签决定覆盖的对象 id（唯一集合）。

    决定的对象边界按这个集合判定——消费侧 `check._decision_binds` 要求一份决定恰好
    命中其中一个（r4 审查 #25）。
    """
    return sorted({item for item, _source in _human_id_entries(plan, execution)})


def ambiguity_pairs(plan, execution=None):
    """人签对象 id 的冲突对，并标出来源归属（定义/规划）。

    定义侧（步骤人判点、动作 id、步骤直接验收）与规划侧（manual 验证、直接验收）的 id
    都按 `decisions.subject_mentions` 的分隔符边界消费决定；两两互相包含时同一份 subject
    会同时覆盖两处（同名 r1 R1-02、异名包含 r3 #22、跨 plan/步骤契约 r4 #25）。归属用于
    出口分档：两边都来自定义 → 只能改定义/终止实例；一边规划一边定义 → 可只改 PRD
    （r6 审查 #26 证据 B）。
    """
    from . import decisions as decisions_mod

    entries = _human_id_entries(plan, execution)
    pairs = []
    for index, (first, first_source) in enumerate(entries):
        for second, second_source in entries[index + 1:]:
            if not (decisions_mod.subject_mentions(first, second)
                    or decisions_mod.subject_mentions(second, first)):
                continue
            owned = [first_source == "definition", second_source == "definition"]
            pairs.append({
                "ids": sorted({first, second}),
                "sources": [first_source, second_source],
                "definition_owned": all(owned),
                "plan_owned": not any(owned),
                "mixed": any(owned) and not all(owned),
            })
    return pairs


def ambiguous_human_ids(plan, execution=None):
    """冲突涉及的全部 id（准入拒绝用；单对象绑定的完整判据在 `check._decision_binds`）。"""
    return sorted({item for pair in ambiguity_pairs(plan, execution) for item in pair["ids"]})


def human_id_conflict(plan, execution=None):
    """冲突事实与按来源分档的出口：返回 `(ids, pairs, exits)`；无冲突时 ids 为空。"""
    pairs = ambiguity_pairs(plan, execution)
    if not pairs:
        return [], [], []
    ids = sorted({item for pair in pairs for item in pair["ids"]})
    exits = []
    if any(pair["definition_owned"] for pair in pairs):
        exits.append("冲突双方都来自已固定的定义（步骤人判点/动作/直接验收）：`run terminate` "
                     "处置该实例后按修正定义重建（改 PRD 改不掉这些 id）")
        exits.append("或改定义后重新 prepare/run create")
    if any(pair["mixed"] for pair in pairs):
        exits.append("改 PRD 一侧的人签 id（与定义项不再互相包含）后重新生成草稿并批准，保留实例")
        exits.append("定义侧 id 也可改，但需重新 prepare/run create")
        exits.append("已批准的旧规划：先 `task-replan` 回 Plan 再改 PRD 侧 id 重新批准")
    if any(pair["plan_owned"] for pair in pairs):
        exits.append("改 PRD 的人签 id（互相不再包含）后重新批准")
        exits.append("已批准的旧规划：先 `task-replan` 回 Plan 再改 id 重新批准")
    return ids, pairs, exits


def _plan_q_visible_lines(text):
    """PRD 里**可当 plan-q 使用位点**的可见行（唯一口径，两个提取器共用）。

    排除：代码围栏、引用块、HTML 注释。注释是对格式本身的说明/讨论（模板 `prd.md` 就写着
    `plan-q-<n>：`），不是使用位点——2026-12-03 盲审：只修 near 侧会让同一段注释在提取侧
    被当成真问题并硬阻断批准。
    """
    in_fence = False
    in_comment = False
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        if "<!--" in line:
            head, _, tail = line.partition("<!--")
            if "-->" in tail:
                line = head + tail.split("-->", 1)[1]
            else:
                in_comment = True
                line = head
        if not line.strip():
            continue
        if line.lstrip().startswith(">"):
            continue
        yield line


def near_plan_q_lines(text):
    """含 `plan-q-` 但不匹配规范起始行的行（近似格式，不静默丢弃）。

    2026-11-30 盲审 15-①：加粗/句点/句中引用等形态不被提取时，批准集看起来“无问题”。
    这里收集可见行，供批准 facts 与 warning 投影；不改提取结果（仍只认 PLAN_Q_RE）。
    """
    found = []
    for line in _plan_q_visible_lines(text):
        if "plan-q-" not in line or PLAN_Q_RE.match(line):
            continue
        # 只有"看起来在写问题"的行才算近似格式：`plan-q-<n>` 后面紧跟分隔符（`：`/`:`）。
        # 纯引用（如"（见待决问题 plan-q-1）。"）不是要修的行，别报噪音（2026-12-08 盲走两轮实测）。
        if not re.search(r"plan-q-\d+\s*[：:]", line):
            continue
        found.append(line.strip()[:200])
    return found



def plan_q_markup_problems(text):
    """未闭合的 HTML 注释/代码围栏会让 plan-q 提取静默变空（fail-open）：显式报错。

    2026-12-03 盲审：PRD 漏写 `-->` 时，其后的真问题既不被提取也不进 near 列表，
    批准会按"无待决问题"通过——必须把"格式坏了"当输入不合法拒绝。
    """
    problems = []
    in_fence = False
    fence_line = None
    in_comment = False
    comment_line = None
    for number, line in enumerate((text or "").splitlines(), 1):
        stripped = line.strip()
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        if stripped.startswith("```"):
            if in_fence:
                in_fence = False
                fence_line = None
            else:
                in_fence = True
                fence_line = number
            continue
        if in_fence:
            continue
        if "<!--" in line:
            _head, _sep, _tail = line.partition("<!--")
            if "-->" not in _tail:
                in_comment = True
                comment_line = number
    if in_comment:
        problems.append({"reason": "unterminated HTML comment (missing -->)", "line": comment_line})
    if in_fence:
        problems.append({"reason": "unterminated code fence (missing closing ```)", "line": fence_line})
    return problems




def plan_q_hidden_lines(text):
    """注释/引用块里带真实编号的 plan-q 行：不参与提取，但要提示作者（不是硬阻断）。

    机制稿 §1.3：对格式的讨论/示例不计入提取；注释或引用块里的 plan-q 都属"不可见"，
    与"未闭合格式"不同——它是作者本意，但不该静默消失，也不该拦下已解决/示例。
    """
    hidden = []
    in_comment = False
    for number, line in enumerate((text or "").splitlines(), 1):
        if in_comment:
            if "-->" in line:
                in_comment = False
                if re.search(r"plan-q-\d+\s*[：:]", line.split("-->", 1)[0]):
                    hidden.append(number)
                continue
            if re.search(r"plan-q-\d+\s*[：:]", line):
                hidden.append(number)
            continue
        if "<!--" in line:
            _head, _sep, _tail = line.partition("<!--")
            if "-->" in _tail:
                if re.search(r"plan-q-\d+\s*[：:]", _tail.split("-->", 1)[0]):
                    hidden.append(number)
                continue
            in_comment = True
            if re.search(r"plan-q-\d+\s*[：:]", _tail):
                hidden.append(number)
            continue
        if line.lstrip().startswith(">") and re.search(r"plan-q-\d+\s*[：:]", line):
            hidden.append(number)
    return hidden

def extract_plan_questions(text):
    """PRD 正文的 `plan-q-<n>：` 起始行（允许列表/编号/标题前缀；排除代码围栏、引用块与 HTML 注释）。"""
    found = []
    if not text:
        return found
    for line in _plan_q_visible_lines(text):
        match = PLAN_Q_RE.match(line)
        if match:
            found.append(f"plan-q-{int(match.group(1))}")
    return found


PHASES_STARTED = ("execute", "check", "finish")


def _is_approved_plan(task, root=None):
    """批准是否成立：批准语义 + 规划版本 + **当前 PRD 仍对应批准版本**（含等价链）。

    只查"非空 choice"会把失效批准、断裂等价链都当成已批准（第九轮 N9-2、第十轮 N10-1）。
    给了 root 时按门禁同一判据复核：当前 PRD 重算版本必须命中批准版本或等价链。
    """
    plan = task.get("plan") or {}
    approval = plan.get("approval")
    if not isinstance(approval, dict) or not approval:
        return False
    approved = plan.get("approved_version") or plan.get("version")
    if not approved:
        return False
    choice = approval.get("choice")
    inner = approval.get("decision")
    if choice not in APPROVE_CHOICES and not (isinstance(inner, dict)
                                              and inner.get("choice") in APPROVE_CHOICES):
        return False
    if root is None:
        return True
    # 读不到 PRD 就是无法证明"当前 PRD 仍对应批准版本"：按未批准处理（第十一轮复审 N11-2）。
    # 记录完整性另由 check/inspect 报，不在这里放行。
    directory = task_dir(root, task.get("id")) if task.get("id") else None
    if not directory or not os.path.isfile(os.path.join(directory, "prd.md")):
        return False
    current = current_plan_version(root, task)
    if isinstance(current, dict) and "error" in current:
        return False
    version = (current or {}).get("version")
    if version == approved:
        return True
    # 机械修订等价链：沿 `equivalences`（old_version → new_version）多跳归一到批准版本
    probe = dict(task)
    probe["plan"] = dict(plan, version=version)
    return normalized_plan_version(probe) == approved


def _normalized_paths(items):
    """按批准侧的同一规则规范化（`pkg//**` → `pkg/**`），再做去重。"""
    from . import paths as paths_mod

    normalized = []
    for item in items:
        try:
            normalized.append(paths_mod.validate_glob(item))
        except Exception:  # noqa: BLE001 — 非法写法保留原样，由校验侧报原因码
            normalized.append(item)
    return normalized


def _dedupe_paths(items):
    """按原顺序去重（机制稿 §2.3：快照保存规范化后的触碰面）。"""
    seen = set()
    ordered = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def approved_touch_paths(task):
    """当前批准触碰面（机制稿 §2.3）：以 entry_snapshot 为准，未开工才回退 plan。

    三态判定按**是否已开工**分流，而不是按"快照是否为 dict"：
    - 未开工（phase 仍在 plan 且没有 baseline_head / entry_snapshot 键）：回退 `plan.touch_paths`；
    - 已开工（进入 execute/check/finish，或已固定 baseline_head，或已有 entry_snapshot 键）：
      快照必须是对象且带 `touch_paths`；**空数组合法**，缺失/类型不符一律 `WF_RECORD_INVALID`，
      不回退可变 plan（2026-11-05 第七轮复审 F7-1）。
    """
    snapshot = task.get("entry_snapshot")
    started = task.get("phase") in PHASES_STARTED or bool(task.get("baseline_head"))
    if snapshot is None and not started:
        # 未开工：记录默认就带 `entry_snapshot: null`，此时才允许回退 plan
        return list((task.get("plan") or {}).get("touch_paths") or [])
    if not isinstance(snapshot, dict):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "started task requires an entry_snapshot object",
                         "task": task.get("id"), "entry_snapshot": snapshot})
    if "touch_paths" not in snapshot:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "entry_snapshot lacks touch_paths", "task": task.get("id")})
    paths = snapshot.get("touch_paths")
    if not isinstance(paths, list):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "entry_snapshot.touch_paths must be a list",
                         "task": task.get("id"), "touch_paths": paths})
    return list(paths)


def _pointer_get(value, pointer):
    """按 JSON pointer（`/acceptance/0/statement`）取值；取不到返回 None。"""
    current = value
    for part in [item for item in str(pointer or "").split("/") if item]:
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _draft_repairs(problems, block):
    """把 `task-approve --draft` 的机检问题转成逐项修复项（2026-12-02 F1）。

    形状固定为 `{where, got, expect, fix}`：`where` 是字段/段落定位（plan 块用 JSON pointer），
    `got` 是当前值，`expect` 是期望形状，`fix` 是下一步动作。人批准前先按它一次把 PRD 改干净，
    不再"人签完才发现必拒"。
    """
    repairs = []

    def add(where, got, expect, fix="改 prd.md 后重跑 --draft，全部清掉再请人批准"):
        repairs.append({"where": where, "got": got, "expect": expect, "fix": fix})

    for problem in problems or []:
        if isinstance(problem, str):
            add("PRD 文本/机读块", problem, "按问题说明修正；plan-q 从 1 连续编号")
            continue
        if not isinstance(problem, dict):
            add("PRD", str(problem), "按问题说明修正")
            continue
        if problem.get("unfilled"):
            for marker in problem["unfilled"]:
                kind = marker.get("kind")
                if kind == "required-field":
                    add("PRD 正文", f"{{{{WF_REQUIRED:{marker.get('field')}}}}} 仍在",
                        f"{marker.get('field')} 的真实内容（删掉占位）",
                        "编辑 prd.md 对应段落，删掉占位标记后重跑 --draft")
                elif kind == "required-value":
                    pointer = marker.get("pointer")
                    add(f"plan 块 {pointer}", _pointer_get(block, pointer),
                        "非 __WF_REQUIRED__ 的真实值",
                        "改 prd.md 的 wf-plan json 块后重跑 --draft")
        if problem.get("invalid_touch_paths"):
            for entry in problem["invalid_touch_paths"]:
                add("plan.touch_paths", entry.get("entry"),
                    "仓库相对 glob：不以 / 或 .. 开头、无反斜杠/控制字符",
                    entry.get("reason") or "按路径语法修正后重跑 --draft")
        if problem.get("ambiguous_human_ids"):
            if problem.get("definition_owned"):
                # 冲突 id 由工作流定义持有：改 PRD 不解决，实例的固定快照也不允许就地改
                add("工作流定义（步骤 human_points / actions id）", problem.get("ambiguous_human_ids"),
                    "人签对象 id 互不包含（一份决定只命中一个对象）",
                    "改定义后用 `definition validate` 复核、再 `run create`；已固定的实例先 `run terminate` 再重建")
            else:
                add("plan.acceptance / plan.verifications 的 id", problem.get("ambiguous_human_ids"),
                    "人签对象 id 互不包含（一份决定只命中一个对象）",
                    "只改 PRD 的 id 后重跑 --draft，保留实例（不要重做 prepare/create）")
        if problem.get("instance_step_acceptance"):
            add("plan.acceptance", problem["instance_step_acceptance"],
                "镜像定义步骤的 acceptance（同 id 与 verification_ids）",
                "把定义步骤的 acceptance 抄进 PRD 机读块后重跑 --draft")
        if problem.get("instance_step_verifications"):
            add("plan.verifications", problem["instance_step_verifications"],
                "镜像定义步骤验证的落点 id 与 consume_at",
                "把定义步骤的验证写进 PRD 机读块后重跑 --draft")
        if not any(key in problem for key in ("unfilled", "invalid_touch_paths", "ambiguous_human_ids",
                                              "instance_step_acceptance", "instance_step_verifications")):
            add("PRD", problem, "按问题说明修正")
    # 同一问题可能因多个字段重复出现；按 where+got 去重，保留首次顺序
    seen = set()
    unique = []
    for item in repairs:
        key = (item["where"], str(item["got"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def question_errors(questions):
    """`plan-q` 编号只要求**唯一**（2026-12-12，R5）：允许跳号。

    连续性曾是硬判据，但删掉一个已解决的 `plan-q` 就会让整份 PRD 过不了批准——那是
    编号排版问题，不是语义问题。答复覆盖本来就按编号集合判定（`unanswered_plan_questions`），
    跳号不会漏答。
    """
    errors = []
    seen = set()
    for item in questions:
        if item in seen:
            errors.append(f"duplicate question id: {item}")
        seen.add(item)
    return errors


def plan_questions(root, task):
    """从 PRD 正文提取 `plan-q-<n>` 全集（排除围栏与引用块）。"""
    return extract_plan_questions(_prd_text(root, task))


def unanswered_plan_questions(root, task, decisions=None):
    if decisions is None:
        decisions = (task.get("execution") or {}).get("human_decisions") or []
    # 整词匹配（与 `check._decision_covers` 同款）：`plan-q-1` 不得被 `plan-q-10` 的答复覆盖
    import re as _re

    # 整词匹配：`plan-q-1` 不得被 `plan-q-10` 覆盖，但允许 `plan-q-1：说明` 这种带后缀写法
    answered = set()
    for decision in decisions:
        subject = decision.get("subject", "")
        text = " ".join(str(item) for item in subject) if isinstance(subject, list) else str(subject or "")
        answered.update(f"plan-q-{number}" for number in _re.findall(r"(?<!\d)plan-q-(\d+)(?!\d)", text))
    return [question for question in plan_questions(root, task)
            if question.split("-")[-1] not in {item.split("-")[-1] for item in answered}]




# 取值域只在 `wflib/decisions.py` 登记（实现稿 §2.3.11 ①）；这里只做别名，不另写元组。
MECHANICAL_REVISION = decisions_mod.domain("mechanical_revision")[0]
APPROVE_CHOICES = decisions_mod.domain("plan_approval")
# 设计稿 §4.3 的四个分级条件；机制稿 §2.3 要求逐项保存 true/false/unknown
# 键名与批准入口的 complexity_conditions 一致（设计稿 §4.3 四项）
COMPLEXITY_CONDITIONS = ("governance", "contract", "acceptance", "scope")

# TDD 适用性（设计稿 §4.3、task-flow「task.tdd-verified」）：`code` 要求红绿同验证项，
# 文档/调查类以已批准的适用性 + 独立可观察验证代替。缺省是 `code`（不声明即按代码对待）。
TDD_APPLICABILITY = ("code", "docs", "investigation")

# 决定文件里的「人已确认项」注册表（设计稿 §4.3/§4.4：复杂度与 TDD 由人确认并写入批准记录）。
# 扩展方式：新增一项只需在此登记 {键: 校验函数}，消费点用 plan_decision.get(键) 取值；
# **未登记的键不会被丢弃**——原样记入 plan.human_inputs 并产生 unconfirmed_keys 警告，
# 这样"新的人判项"不会因为代码没跟上而静默消失（可扩展性的关键约束）。
HUMAN_PLAN_KEYS = {
    "complexity": lambda value: value in ("light", "complex"),
    "tdd": lambda value: isinstance(value, bool),
    "downgrade": lambda value: isinstance(value, dict) and bool(value.get("reason")) and bool(value.get("evidence")),
    # help 已把它们列为决定的 plan 输入，且入口真实消费；不登记会让合法输入落进
    # unconfirmed_keys 噪音（2026-11-30 复核 F1）。
    "contract_changes": lambda value: isinstance(value, bool),
    "review_environment": lambda value: isinstance(value, list) and all(
        isinstance(item, str) and bool(item.strip()) for item in value),
}


def check_identity(task):
    """Check 定稿的身份键（唯一实现）：这些字段一变，本次检查结论就不再成立。

    消费点：`task-check` 锁外执行段结束后回锁时，与准备段取值比对——期间同一会话写入的
    暂停/挂起、阶段迁移、重新批准或另一次 Check 都会让"结论仍成立"失效（`WF_CHECK_STALE`）。
    不包含 `revision`（每次写入都变）、也不包含本次要覆盖的 `check/check_history`。
    """
    plan = (task or {}).get("plan") or {}
    entry = (task or {}).get("entry_snapshot") or {}
    return {
        "status": (task or {}).get("status"),
        "phase": (task or {}).get("phase"),
        "paused": bool((task or {}).get("paused")),
        "suspended": bool((task or {}).get("suspended")),
        "plan_version": normalized_plan_version(task or {}),
        "approved_version": plan.get("approved_version"),
        "acceptance_digest": plan.get("acceptance_digest"),
        "entry_snapshot_digest": (fingerprint.snapshot_digest(entry) if entry else None),
        "check_id": ((task or {}).get("check") or {}).get("id"),
    }


def normalized_plan_version(task):
    """沿 equivalences 等价链把当前 plan.version 归一到既有批准版本（机制稿 §1.3）。"""
    plan = task.get("plan") or {}
    version = plan.get("version")
    approved = plan.get("approved_version")
    if not version or not approved or version == approved:
        return version
    links = {}
    for item in plan.get("equivalences") or []:
        if isinstance(item, dict) and item.get("new_version"):
            links[item["new_version"]] = item
    current = version
    seen = set()
    while current != approved:
        if current in seen:
            return version
        seen.add(current)
        link = links.get(current)
        if not link:
            return version
        decision = link.get("decision")
        if not isinstance(decision, dict) or decision.get("choice") != MECHANICAL_REVISION:
            return version
        current = link.get("old_version")
    return approved


COMPLEX_ARTIFACTS = ("design.md", "implement.md")


def complex_artifact_problems(root, task, complexity):
    """复杂任务须有 design/implement 且无未填占位（设计稿 §4.2、§4.3；机制稿 §2.3）。"""
    if complexity != "complex":
        return []
    from . import templates as templates_mod

    directory = task_dir(root, task.get("id"))
    problems = []
    for name in COMPLEX_ARTIFACTS:
        absolute = os.path.join(directory, name)
        if not os.path.isfile(absolute):
            problems.append({"artifact": name, "reason": "missing"})
            continue
        with open(absolute, "r", encoding="utf-8") as handle:
            text = handle.read()
        if not text.strip():
            problems.append({"artifact": name, "reason": "empty"})
            continue
        # 只有标题行的产物同样算未填（标题也是占位项）
        body = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        if not body:
            problems.append({"artifact": name, "reason": "empty body"})
            continue
        markers = templates_mod.find_markers(text)
        if markers:
            problems.append({"artifact": name, "reason": "unfilled placeholders",
                             "fields": sorted({field for field, _offset in markers})})
        values = templates_mod.find_value_markers(text)
        if values:
            problems.append({"artifact": name, "reason": "unfilled values", "count": len(values)})
    return problems


def artifact_drift(root, task, declared, names=None):
    """决定绑定的规划产物与当前是否不同（未携带 `artifacts` 的旧决定返回空）。

    两侧都核：声明过的路径变了/没了算漂移；**当前存在却没被声明**的也算——规划集在草稿与
    批准之间从 {prd} 长成 {prd,design,implement} 时，新产物同样是人没看过的。
    """
    if not isinstance(declared, dict) or not declared:
        return []
    if names is None:
        names = tuple(name for name in ALL_ARTIFACT_NAMES
                      if any(os.path.basename(path) == name for path in declared))
    current = {item["path"]: item["digest"] for item in artifact_digests(root, task, names)}
    _names = set(names or ())
    drift = [{"path": path, "declared": digest, "current": current.get(path)}
             for path, digest in sorted(declared.items())
             if (not _names or os.path.basename(path) in _names) and current.get(path) != digest]
    drift += [{"path": path, "declared": None, "current": digest}
              for path, digest in sorted(current.items()) if path not in declared]
    return drift


ALL_ARTIFACT_NAMES = ("prd.md", "design.md", "implement.md")


def artifact_names_for(task, complexity=None):
    """人签绑定的产物由分级决定；未知分级核对三件。"""
    if complexity is None:
        complexity = ((task or {}).get("plan") or {}).get("complexity")
    return ("prd.md",) if complexity == "light" else ALL_ARTIFACT_NAMES


def artifact_digests(root, task, names=None):
    path = task_dir(root, task.get("id"))
    if not path:
        # 记录尚未落盘（构造中的迁移/夹具）时没有可核工件，返回空集而不是崩在 join(None)
        return []
    entries = []
    for name in (names or ALL_ARTIFACT_NAMES):
        absolute = os.path.join(path, name)
        if os.path.isfile(absolute):
            relative = os.path.relpath(absolute, str(root)).replace(os.sep, "/")
            entries.append({"path": relative,
                            "digest": _plan_artifact_digest(absolute, name)})
    return sorted(entries, key=lambda item: item["path"].encode("utf-8"))


_PROGRESS_MARK = re.compile(r"(?m)^(\s*[-*+]\s+)\[[ xX]\]")


def _plan_artifact_digest(absolute, name):
    """规划产物的批准摘要：`implement.md` 的进度勾选不进入哈希（r3 后续审查 b.7）。

    勾选/取消勾选是执行进度，不改变目标、验收、触碰面或执行授权；把它算进 plan_version
    会让"在授权内推进"变成一次人签。只归一化行首任务列表的 `[ ]/[x]/[X]`，正文文字仍
    全部参与摘要——改计划内容、验收或步骤照旧需要重新批准。
    """
    if name != "implement.md":
        return records.file_digest(absolute)
    with open(absolute, "rb") as handle:
        raw = handle.read()
    text = raw.decode("utf-8", "surrogateescape")
    normalized = _PROGRESS_MARK.sub(r"\1[ ]", text)
    return "sha256:" + records.sha256_hex(
        normalized.encode("utf-8", "surrogateescape"))


def compute_plan_version(root, task, plan_block, complexity, complexity_reasons, tdd,
                         artifact_names=None):
    payload = {
        "artifact_digests": artifact_digests(root, task, artifact_names),
        "plan_block": plan_block,
        "complexity": complexity,
        "complexity_reasons": complexity_reasons,
        "tdd": tdd,
    }
    return records.H("wf-plan-v1", payload)


def current_plan_version(root, task):
    text = read_prd(root, task)
    block, errors = parse_plan_block(text)
    if errors:
        return {"error": ("WF_TEMPLATE_INCOMPLETE", {"problems": errors})}
    # 与批准侧同一规范化：`pkg//**` 之类的合法写法在批准时被规范化，
    # 重算若用原始块就会与 plan.version 永久失配（2026-11-05 第十轮复审 N10-3）。
    from . import paths as paths_mod

    try:
        block = dict(block)
        block["touch_paths"] = [paths_mod.validate_glob(item) for item in block.get("touch_paths") or []]
    except Exception:  # noqa: BLE001 — 规范化失败按原样参与哈希，由校验侧给出原因码
        pass
    plan = task.get("plan") or {}
    # 哈希域只含条件条目：降级条目是批准后追加事实，重算时必须剔除（机制稿 §1.1）
    conditions = [item for item in plan.get("complexity_reasons") or [] if not item.get("downgrade")]
    version = compute_plan_version(root, task, block, plan.get("complexity"), conditions, plan.get("tdd"),
                                   artifact_names=artifact_names_for(task))
    return {"version": version, "block": block}


# --------------------------------------------------------------------------
# 门禁事实（供 gates.py 调用）
# --------------------------------------------------------------------------


# 提交对象不可变：按 (root, sha) 缓存整棵树，按 (root, sha, path) 缓存内容摘要。
# 之前是"每路径 2 次 git"，一次 Check 能起 500+ 子进程；批量化后降到每提交 1–2 次。
_TREE_CACHE = {}
_BLOB_CACHE = {}


def _tree_entries(root, sha):
    key = (str(root), sha)
    if key in _TREE_CACHE:
        return _TREE_CACHE[key]
    proc = subprocess.run(["git", "-c", "core.quotePath=false", "ls-tree", "-r", "-z", "--full-tree", sha],
                          cwd=str(root), capture_output=True, check=False)
    entries = {}
    if proc.returncode == 0:
        for record in proc.stdout.split(b"\0"):
            if not record:
                continue
            meta, _, raw_path = record.partition(b"\t")
            parts = meta.split(b" ")
            if len(parts) < 3:
                continue
            entries[raw_path.decode("utf-8", "surrogateescape")] = (parts[0].decode(), parts[2].decode())
    _TREE_CACHE[key] = entries
    return entries


def _blob_digest(root, sha, blob):
    key = (str(root), sha, blob)
    if key in _BLOB_CACHE:
        return _BLOB_CACHE[key]
    proc = subprocess.run(["git", "-c", "core.quotePath=false", "cat-file", "blob", blob],
                          cwd=str(root), capture_output=True, check=False)
    digest = "sha256:" + hashlib.sha256(proc.stdout).hexdigest() if proc.returncode == 0 else None
    _BLOB_CACHE[key] = digest
    return digest


def _committed_fingerprint(root, sha, path, *, filtered=True):
    """按候选提交树重建该路径的完整指纹：存在/删除、类型、可执行位、内容摘要（机制稿 §1.4）。

    内容摘要按**工作树表示**计算（`git cat-file --filters`）：`.gitattributes` 的
    `text eol=crlf` 等 smudge 转换后，工作树字节与 blob 字节不同；回执记录的是工作树
    摘要，结清时必须用同一表示比较。
    """
    entry = _tree_entries(root, sha).get(path)
    if entry is None:
        return {"path": path, "exists": False, "kind": "deleted", "executable": False, "digest": None}
    mode, blob = entry
    if filtered:
        proc = subprocess.run(
            ["git", "-c", "safe.directory=*", "cat-file", "--filters", f"--path={path}",
             f"{sha}:{path}"], cwd=root, capture_output=True,
            env=dict(os.environ, GIT_ATTR_SOURCE=sha))
        digest = ("sha256:" + records.sha256_hex(proc.stdout)
                  if proc.returncode == 0 else _blob_digest(root, sha, blob))
    else:
        digest = _blob_digest(root, sha, blob)
    if digest is None:
        return {"path": path, "exists": False, "kind": "deleted", "executable": False, "digest": None}
    if mode == "120000":
        kind, executable = "symlink", False
    else:
        kind, executable = "file", bool(int(mode, 8) & 0o111)
    return {"path": path, "exists": True, "kind": kind, "executable": executable, "digest": digest}


def delivery_blob_ids(root, paths):
    """交付路径的 **git 内容身份**：`{path: "<mode>:<blob>" | None | "unreadable"}`。

    `mode` 取 git 的三种文件模式（`100644`/`100755`/`120000`），`blob` 用
    `git hash-object -- <路径>` 取"git 眼里的这份内容"（`.gitattributes` 的换行/clean 过滤器
    已经应用）。**模式必须一起进身份**：`chmod +x` 只改索引/提交树里的 100644↔100755，
    blob 不变——只比 blob 会让"Check 之后被改的权限"随提交落库（实测：Check 时 0644、
    提交记录 100755 仍返回 WF_OK）。三处时点因此可比：预检前的工作树、`git add` 之前的
    工作树、提交树里的条目（`_tree_entries` 的 mode+blob）。

    **不用原始字节摘要**（2026-12-11 实测纠正）：`text eol=crlf` 下工作树字节与 blob 天然
    不同，逐字节比对会把正确提交判成"内容不符"。删除/不存在记 `None`；读不到记 `unreadable`
    （按"不一致"处理，不静默放行）。符号链接按 git 的存法（链接目标字符串）取身份。
    """
    rels = sorted({str(item) for item in paths or []})
    ids = {}
    plain, links = [], []
    for rel in rels:
        absolute = join(root, rel)
        if os.path.islink(absolute):
            links.append(rel)
        elif os.path.lexists(absolute):
            plain.append(rel)
        else:
            ids[rel] = None

    def _mode(rel):
        """工作树文件对应的 git 模式：可执行位决定 100644/100755（git 只有这两档）。"""
        try:
            info = os.stat(join(root, rel))
        except OSError:
            return None
        return "100755" if info.st_mode & 0o111 else "100644"

    # `git hash-object` 接受的是**文件名**（不是 pathspec）：直接给相对路径即可，
    # 文件名里的 `[`/`*` 不会被当通配；`:(literal)` 反而会让它读不到文件。
    if plain:
        proc = subprocess.run(["git", "-c", "core.quotePath=false", "hash-object", "--", *plain],
                              cwd=str(root), capture_output=True, text=True, check=False)
        lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
        if proc.returncode == 0 and len(lines) == len(plain):
            for path, digest in zip(plain, lines):
                mode = _mode(path)
                ids[path] = f"{mode}:{digest}" if mode and digest else "unreadable"
        else:
            for path in plain:
                single = subprocess.run(["git", "-c", "core.quotePath=false", "hash-object", "--", path],
                                        cwd=str(root), capture_output=True, text=True, check=False)
                digest = (single.stdout or "").strip()
                mode = _mode(path)
                ids[path] = f"{mode}:{digest}" if single.returncode == 0 and digest and mode else "unreadable"
    for rel in links:
        # 符号链接在 git 里存的是"链接目标字符串"这个 blob，不是目标文件内容。
        target = os.readlink(join(root, rel))
        proc = subprocess.run(["git", "-c", "core.quotePath=false", "hash-object", "--stdin"],
                              cwd=str(root), input=target, capture_output=True, text=True,
                              check=False)
        digest = (proc.stdout or "").strip()
        ids[rel] = f"120000:{digest}" if proc.returncode == 0 and digest else "unreadable"
    return ids


def post_commit_edits(root, paths, *, commit=None):
    """提交之后**这些路径又出现的差异**（只报事实，不判持久化失败）。

    判据用 git 自己的 `status --porcelain -- <字面路径>`，不做原始字节比对：`.gitattributes`
    的换行/clean 过滤会让工作树字节与提交 blob 天然不同（`text eol=crlf` 实测），逐字节比较
    会把"内容其实一致"误报成提交后编辑。提交刚落地时这些路径应当是干净的——非空即后续变化
    （工作树或索引任一面的差异都算），`status` 原样留给人看。
    """
    from . import paths as paths_mod

    sha = commit or scope.head(root)
    rels = sorted({str(item) for item in paths or []})
    if not rels:
        return []
    out = []
    for rel in rels:
        proc = subprocess.run(["git", "-c", "core.quotePath=false", "status", "--porcelain", "--",
                               paths_mod.git_literal(rel)],
                              cwd=str(root), capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            out.append({"path": rel, "commit": sha, "status": None,
                        "reason": "git status failed", "stderr": (proc.stderr or "")[-200:]})
            continue
        # 只去行尾换行：porcelain 的前两列是"索引面/工作树面"，前导空格有意义。
        line = (proc.stdout or "").rstrip("\n")
        if not line:
            continue
        out.append({"path": rel, "commit": sha, "status": line})
    return out


def _fp_matches(expected, actual):
    """登记项与实际状态比较：完整指纹按字段比；纯摘要只比 digest；空对象一律不成立。"""
    if expected is None:
        return actual.get("exists") is False
    if isinstance(expected, str):
        return bool(expected) and actual.get("digest") == expected
    if not isinstance(expected, dict) or not expected:
        return False  # 空对象没有任何可比对事实，不能无条件匹配
    if not any(field in expected for field in ("exists", "kind", "executable", "digest")):
        return False
    for field in ("exists", "kind", "executable", "digest"):
        if field in expected and expected.get(field) != actual.get(field):
            return False
    return True


def _head_matches_changes(root, wanted):
    """HEAD 树里这些路径的状态是否等于登记值（原始 blob 或工作树表示任一匹配）。"""
    head = scope.head(root)
    if not head:
        return False
    for path, after in wanted:
        if not any(_fp_matches(after, _committed_fingerprint(root, head, path, filtered=mode))
                   for mode in (True, False)):
            return False
    return True

def _worktree_dirty(root, paths):
    """这些路径在工作树/暂存区是否还有差异；读取失败按 dirty（不放行 reverted）。"""
    code, out = scope.git(root, "status", "--porcelain", "--", *[str(p) for p in paths])
    return code != 0 or bool((out or "").strip())


def _changes_by_path(changes, field="after"):
    """按路径稳定排序的 [(path, field)]：字典列表不能直接比较（机制稿 §4.5）。"""
    pairs = []
    for change in changes or []:
        if isinstance(change, dict) and change.get("path"):
            pairs.append((change["path"], change.get(field)))
    return sorted(pairs, key=lambda item: item[0])


def maintenance_persisted_probe(root):
    """可达提交查证：下界之后存在一条提交，其树含该回执且各登记路径的树状态等于登记终态（机制稿 §4.5）。"""
    def probe(entry):
        lower = entry.get("head_before")
        operation = entry.get("operation")
        wanted = _changes_by_path(entry.get("changes"))
        if not wanted or not operation:
            return False
        if not lower:
            # 部署发生在首个提交之前（新仓库）时没有"下界提交"可查：在**触碰账本的提交**
            # 里找一条，其树同时含该 operation 的回执与全部登记终态。只看 HEAD 会让
            # 后续正常修改把旧回执重新判成 pending。
            if entry.get("result") != "applied_pending_commit":
                return False
            from . import maintenance as maintenance_mod

            # 回执与维护文件可能分两次提交；扫描全部可达提交，不只看“触碰账本”的提交。
            code, out = scope.git(root, "rev-list", "HEAD")
            if code != 0:
                return False
            for sha in [line.strip() for line in out.splitlines() if line.strip()]:
                blob = _committed_text(root, sha, maintenance_mod.JOURNAL_REL)
                if blob is None:
                    continue
                entries, _problems = maintenance_mod.parse(blob)
                matched = maintenance_mod.find(entries, operation)
                if matched is None:
                    continue
                if [path for path, _after in _changes_by_path(matched.get("changes"))] != \
                        [path for path, _after in wanted]:
                    continue
                if all(any(_fp_matches(after, _committed_fingerprint(root, sha, path, filtered=mode))
                           for mode in (True, False)) for path, after in wanted):
                    return True
            return False
        if not scope.is_ancestor(root, lower):
            return False
        for sha in scope.commits_since(root, lower) or []:
            # 回执账本在**提交层**（`.wf/install/maintenance.jsonl`，项目数据），
            # 不是运行态的 writer.json——后者被忽略后读不到，探针会永远 pending（实测 r59–r61）。
            from . import maintenance as maintenance_mod

            blob = _committed_text(root, sha, maintenance_mod.JOURNAL_REL)
            if blob is None:
                continue
            entries, _problems = maintenance_mod.parse(blob)
            matched = maintenance_mod.find(entries, operation)
            if matched is None:
                continue
            if [path for path, _after in _changes_by_path(matched.get("changes"))] != \
                    [path for path, _after in wanted]:
                continue
            # 逐项按提交树重建完整状态后比较，不看 diff、不只看摘要
            if all(any(_fp_matches(after, _committed_fingerprint(root, sha, path, filtered=mode))
                       for mode in (True, False)) for path, after in wanted):
                return True
        return False

    return probe


def task_receipts(root):
    """维护回执（只读 journal 派生；不读 writer，不阻断 Check）。

    每项派生 `persisted`（可达提交可核）/`applied_pending_commit`/`pending_check` 三档；
    `expected` 从 `changes[].after` 取，供 `vendor_dirty` 区分"已装未提交"与"装完又被改"。
    """
    try:
        from . import maintenance as maintenance_mod

        entries, _problems = maintenance_mod.load(root)
    except Exception:  # noqa: BLE001 — 账本异常只让回执为空，不阻断业务
        return []
    probe = maintenance_persisted_probe(root)
    results = []
    for entry in entries:
        operation = entry.get("operation")
        if not isinstance(entry, dict) or not operation:
            results.append({"operation": operation, "state": "pending_check",
                            "facts": {"reason": "unparseable receipt"}})
            continue
        facts = {"paths": sorted({change.get("path") for change in entry.get("changes") or []
                                  if isinstance(change, dict) and change.get("path")}),
                 "expected": {}}
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or not change.get("path"):
                continue
            after = change.get("after")
            digest = after.get("digest") if isinstance(after, dict) else after
            if isinstance(digest, str) and digest:
                facts["expected"][str(change["path"])] = digest
        try:
            persisted = bool(probe(entry))
        except Exception as exc:  # noqa: BLE001 — 探测失败按待核对
            results.append({"operation": operation, "state": "pending_check",
                            "facts": {**facts, "reason": f"probe failed: {exc}"}})
            continue
        before = _changes_by_path(entry.get("changes"), "before")
        after = _changes_by_path(entry.get("changes"), "after")
        same = all(_fp_matches(b, a if isinstance(a, dict) else {"exists": False})
                   for (_, b), (_, a) in zip(before, after))
        if (before and not same and _head_matches_changes(root, before)
                and not _worktree_dirty(root, [path for path, _ in before])):
            # 只有“先提交过 after、当前又回到 before”才算反向修正；新文件未提交时
            # before 本来就不在 HEAD，不能据此判 reverted。
            state = "reverted"
            facts["reverted"] = True
        elif persisted:
            state = "persisted"
            facts["head_before"] = entry.get("head_before")
        elif entry.get("result") == "applied_pending_commit":
            state = "applied_pending_commit"
        else:
            state = "pending_check"
            facts["result"] = entry.get("result")
        results.append({"operation": operation, "state": state, "facts": facts})
    return results


def spec_read_state(ctx, task, extra_curated=()):
    """当前任务的 spec 策展/可读性状态（不再有读取回执）。

    机制只核可稳定核实的事实：命中是否已策展、规则是否存在/可读/可解析/元数据合法、
    文件内容是否仍与策展记录一致。读取正文是 AI 的判断指引；`unread` 不再作为事实或门禁。
    规则有效性统一走 `spec.rule_status`（与 Check/审查/门禁同一判据）。
    """
    from . import paths as paths_mod
    from . import spec as spec_mod

    planned = list((task.get("plan") or {}).get("touch_paths") or [])
    matched_entries, _unparsed = spec_mod.match(ctx.root, planned) if planned else ([], [])
    unparsed = list(_unparsed or [])
    matched_paths = [entry["path"] for entry in matched_entries]
    _wildcard = any(any(paths_mod.has_wild(segment) for segment in str(item).split("/"))
                    for item in planned)
    concrete = [item for item in planned
                if not any(paths_mod.has_wild(segment) for segment in str(item).split("/"))]
    concrete_matches = spec_mod.match(ctx.root, concrete)[0] if concrete else []
    required = [entry for entry in (task.get("curation") or [])
                if not entry.get("released") and entry.get("path")
                and not spec_mod.is_structure_file(entry.get("path"))]
    declared_none = isinstance(task.get("curation_declared_none"), dict)
    auto_none = bool(declared_none and task.get("curation_declared_none", {}).get("auto"))
    curated_paths = {entry.get("path") for entry in required}
    for path in extra_curated or ():
        if path and path not in curated_paths and not spec_mod.is_structure_file(path):
            info = spec_mod.load_spec(ctx.root, path) or {}
            required.append({
                "path": path,
                "digest": records.file_digest(join(ctx.root, path)),
                "substantive_digest": spec_mod.rule_digest(info.get("metadata") or {}),
                "released": False,
            })
            curated_paths.add(path)
    for entry in concrete_matches:
        if entry.get("path") and entry["path"] not in curated_paths \
                and not spec_mod.is_structure_file(entry["path"]):
            required.append({"path": entry["path"], "released": False,
                             "uncurated": True})
            curated_paths.add(entry["path"])
    # 元数据损坏但命中本任务或已策展的条目：进入同一有效性判定（不静默当作无规则）。
    invalid_unparsed = [item for item in unparsed
                        if item.get("kind") == "metadata"
                        and (item.get("matches") or item.get("path") in curated_paths)]
    for item in invalid_unparsed:
        path = item.get("path")
        if path and path not in curated_paths and not spec_mod.is_structure_file(path):
            required.append({"path": path, "released": False, "unparsed_rule": True})
            curated_paths.add(path)
    if not required and spec_mod.all_specs(ctx.root) and not task.get("curation_declared_none"):
        if _wildcard and not concrete_matches:
            return {"complete": True, "missing": [], "specs": [],
                    "matched": matched_paths, "deferred": "wildcard"}
        if concrete_matches:
            paths_matched = sorted({entry["path"] for entry in concrete_matches})
            return {"complete": False,
                    "missing": [{"path": path,
                                 "reason": "rule spec matches a concrete approved path"}
                                for path in paths_matched],
                    "specs": [], "matched": matched_paths,
                    "reason": "concrete approved paths match project specs",
                    "exits": ["`task-curate --spec <路径> --purpose <依据>` 选定命中的规则后重跑",
                              "触碰面写错了：回 Plan 修正具体路径后重新批准"]}
        return {"complete": True, "missing": [], "specs": [],
                "matched": matched_paths, "deferred": "no_plan_match"}
    missing = []
    uncurated_facts = []
    rule_states = []
    for entry in required:
        path = entry["path"]
        rule = spec_mod.rule_status(ctx.root, path,
                                    matched=(path in matched_paths), depends=True)
        rule_states.append(rule)
        if entry.get("uncurated") and not any(
                item.get("path") == entry["path"] and not item.get("released")
                for item in (task.get("curation") or [])):
            if declared_none and not auto_none:
                missing.append({"path": entry["path"],
                                "reason": "matched rule is not curated"})
            else:
                uncurated_facts.append(entry["path"])
            continue
        if not rule["exists"] or not rule["readable"]:
            missing.append({"path": path, "reason": "spec file missing or unreadable"})
            continue
        if not rule["parseable"] or not rule["metadata_valid"]:
            missing.append({"path": path, "reason": "rule metadata invalid",
                            "state": rule["state"], "problems": rule["problems"]})
            continue
        if spec_mod.curation_digest_changed(entry, rule["digest"]):
            reason = ("substantive rule changed since curation"
                      if "substantive_digest" in entry
                      else "curation entry lacks substantive_digest; re-curate")
            missing.append({"path": path, "reason": reason})
    state = {"complete": not missing, "missing": missing,
             "specs": sorted({entry["path"] for entry in required}),
             "matched": matched_paths, "unparsed": unparsed,
             "uncurated": sorted(uncurated_facts),
             "rules": rule_states}
    if uncurated_facts:
        state["note"] = ("以下命中规则尚未策展；Check 会按实际交付路径自动登记："
                         + "、".join(sorted(uncurated_facts)))
    return state


def task_rule_states(ctx, task, extra_curated=()):
    """任务相关规则的统一有效性投影（status / 检查入口共用，不另写判据）。"""
    state = spec_read_state(ctx, task, extra_curated=extra_curated)
    return list(state.get("rules") or [])


def matched_curation_entries(ctx, task):
    """具体批准触碰面命中的规则 → 可直接推导的策展条目（开工入口的来路）。

    命中的是**已批准的具体路径**：机制已经判定"这条规则落在本任务范围"，登记策展只是把
    这个事实记下来——规则读后是否真的适用仍由 AI 判断（purpose 可经 `task-curate` 覆写）。
    通配触碰面不预登记：它推迟到 Check 按实际交付路径逐条判定（同一实现
    `curation_entries_for_paths`，那条来路另核读回执）。
    """
    from . import paths as paths_mod
    from . import spec as spec_mod

    plan = task.get("plan") or {}
    concrete = [item for item in (plan.get("touch_paths") or [])
                if not any(paths_mod.has_wild(segment) for segment in str(item).split("/"))]
    if not concrete:
        return []
    matched, _unparsed = spec_mod.match(ctx.root, concrete)
    return curation_entries_for_paths(ctx, task, [item.get("path") for item in matched])


def curation_entries_for_paths(ctx, task, paths):
    """把给定规则路径落成**可推导**的策展条目（不重复登记已有条目）。

    具体触碰面命中与 Check 按实际交付路径命中共用这一处：两条来路都只说明"机制算出了
    这条规则落在本任务范围"，读没读由回执核对，适不适用由 AI 判断（purpose 可覆写）。
    """
    from . import spec as spec_mod

    existing = {entry.get("path") for entry in (task.get("curation") or [])
                if isinstance(entry, dict) and not entry.get("released") and entry.get("path")}
    entries = []
    for path in paths:
        if not path or path in existing or spec_mod.is_structure_file(path):
            continue
        digest = records.file_digest(join(ctx.root, path))
        if digest is None:          # 读不到正文：留给读取核验报"未读/读不到"，不登记假事实
            continue
        info = spec_mod.load_spec(ctx.root, path) or {}
        substantive = spec_mod.rule_digest(info.get("metadata") or {})
        existing.add(path)
        entries.append({"path": path, "digest": digest,
                        "substantive_digest": substantive,
                        "purpose": "auto: 命中本任务范围（读后判断不适用可改写 purpose）",
                        "selected_at": records.now_str(), "released": None, "auto": True})
    return entries


def pruned_curation_entries(ctx, task, touch_paths):
    """重新批准时，按新批准面收回**不再命中**的自动策展条目（只对具体面可证）。

    通配面的实际命中推迟到 Check，按计划 glob 收回会误删仍相关的规则——那时不动。
    人/AI 自己写 purpose 的条目保留（它可能记录"已读，不适用"这类判断）。
    """
    from . import paths as paths_mod
    from . import spec as spec_mod

    planned = [item for item in (touch_paths or []) if isinstance(item, str) and item]
    if not planned or any(paths_mod.has_wild(segment) for item in planned
                          for segment in str(item).split("/")):
        return []
    matched = {entry.get("path") for entry in spec_mod.match(ctx.root, planned)[0]}
    return [entry.get("path") for entry in (task.get("curation") or [])
            if isinstance(entry, dict) and entry.get("auto") and entry.get("path")
            and entry.get("path") not in matched]


def curation_default(ctx, task):
    """任务级无命中规则时的机制默认（2026-11-30 人裁 A：由轻量扩展到全部任务）。

    只在“项目有规则 spec、但批准触碰面没有任何规则命中、且任务尚未策展/声明”时生效：
    由机制按与 Check 相同的 `spec.match` 重算，无命中则记 `curation_declared_none`
    （purpose 标明 auto，facts 可见）。有命中仍要求逐条 `task-curate`——默认不替代
    “看过并选定规则”的判断，只替代“明明无规则可 curation 仍要走一条命令”的仪式。
    """
    plan = task.get("plan") or {}
    from . import paths as paths_mod
    if any(any(paths_mod.has_wild(segment) for segment in str(item).split("/"))
           for item in (plan.get("touch_paths") or [])):
        # 宽 glob 的“计划触碰面”不能证明实际交付不命中规则（Check 用实际路径）；
        # 有通配符就不自动记 none，避免开工假阴性（2026-11-30 盲审 4）。
        return None
    if task.get("curation") or task.get("curation_declared_none"):
        return None
    from . import spec as spec_mod

    if not spec_mod.all_specs(ctx.root):
        return None          # 项目里根本没有规则 spec：spec_read_state 不要求声明
    planned = list(plan.get("touch_paths") or [])
    matched, unparsed = spec_mod.match(ctx.root, planned) if planned else ([], [])
    if matched or unparsed:
        # 具体命中由 `matched_curation_entries` 自动登记；有不可解析的 spec 元数据也不能
        # 自动记 none——那会把"规则读不了"持久化成"无规则命中"的错误事实（盲13 P4）。
        return None
    return {"at": records.now_str(),
            "purpose": "auto: 任务批准触碰面无规则 spec 命中（与 Check 同源重算）",
            "auto": True}


def knowledge_default(task):
    """无知识提议时的机制默认（2026-11-30 人裁 A；2026-12-07 扩到所有任务）。

    尚未写 knowledge、且没有任何 changes 提议、也没有实际知识变更（`knowledge_activity`）
    时生效：Check 收尾自动记 `no-update`（default 标记 + facts 可见）。有提议或实际变更
    时仍走 `task-knowledge`——空处置不值得单独一条命令，真实变更仍要 AI 判断并登记。
    """
    # 有实际知识变更（spec-update 等）时不能用默认掩盖；默认只替代“确实没有提议”的仪式。
    if task.get("knowledge_activity"):
        return None
    pending = _spec_pending_operation(task)
    if pending is not None:
        # 规范操作已开始但未完成：不能把“尚未登记 activity”解释成“没有知识变化”。
        return None
    knowledge = task.get("knowledge")
    if isinstance(knowledge, dict):
        if knowledge.get("decision") or knowledge.get("changes"):
            return None
    return {"decision": "no-update", "changes": [], "evidence": [],
            "default": "no-proposals", "at": records.now_str()}


def spec_loaded_fact(ctx, task):
    state = spec_read_state(ctx, task)
    if state["complete"]:
        # 2026-12-05 盲审（r54 P1）：不可解析的规则条目此前只算在库函数里、被上层丢弃，
        # 于是“规则没被读到”对 Check 完全不可见（元数据写错就等于规则静默退出执法）。
        # 这里把它带进 facts，让 task-start 的告警分支可达。
        return True, None, {"specs": state["specs"], "matched": state.get("matched") or [],
                            "uncurated": state.get("uncurated") or [],
                            "unparsed": state.get("unparsed") or [],
                            "rules": state.get("rules") or [],
                            "deferred": state.get("deferred"),
                            "declared_none": bool(task.get("curation_declared_none")),
                            "curation_default": bool(
                                isinstance(task.get("curation_declared_none"), dict)
                                and task["curation_declared_none"].get("auto"))}
    facts = {"missing": state.get("missing") or [], "reason": state.get("reason"),
             "matched": state.get("matched") or [],
             "unparsed": state.get("unparsed") or [],
             "rules": state.get("rules") or []}
    if state.get("exits"):
        # 出口比码更具体：码保持 spec 覆盖类（既有门禁语义不变），出口写清该做什么。
        facts["exits"] = state["exits"]
    return False, "WF_SPEC_INCOMPLETE", facts


STARTUP_STEPS = (
    ("object", "显式对象/活动任务"),
    ("records", "记录可解释性"),
    ("candidates", "执行候选事实（多候选合法）"),
    ("graph", "对象与依赖"),
    ("lock", "锁标记与维护事实"),
    ("assets", "框架资产可用性"),
    ("workspace", "工作区边界"),
    ("instances", "在途实例的快照/游标/结束中断"),
)

# 机制稿 §5.2 的启动固定顺序里，不进入 startup_check 的项：
# ④ 维护入口与本次预览范围的对应（只有维护入口有预览上下文，由维护入口自核）。
STARTUP_OUT_OF_SCOPE = (
    ("maintenance", "维护入口与预览范围对应：仅维护入口有预览上下文，由该入口自核"),
)


def _instance_startup_probe(ctx):
    """在途实例的三项启动事实（机制稿 §5.2 ⑥，2026-11-28 人裁 §41）：快照/游标/结束中断。

    只报告事实，不替代任何门禁；绑定不是 run 时明确标注不适用（不制造 unknown）。
    """
    try:
        from . import runs as runs_mod6
        from . import session as session_mod6

        key = ctx.key(required=False) if hasattr(ctx, "key") else None
        bound = session_mod6.object_ref(key) if key else None
        object_ref = bound or {}
        if object_ref.get("kind") != "run":
            return {"step": "instances", "status": "ok", "note": "no run object selected"}
        run_id = object_ref.get("id")
        run = runs_mod6.load_run(ctx.root, run_id)
        if not isinstance(run, dict):
            return {"step": "instances", "status": "unknown", "reason": "run record missing",
                    "run_id": run_id}
        detail = {"run_id": run_id, "terminal": run.get("terminal")}
        problems = []
        # 实例终态后保留绑定是设计事实（设计稿 §1.3），不是"待刷新"的问题；
        # 让 status 报 blocked 会把正常历史当成损坏（2026-11-29 实例启动探针实测）。
        if run.get("terminal") is not None:
            detail["terminal_note"] = "instance ended; binding retained as history"
        definition = run.get("definition") or {}
        if not definition.get("digest"):
            problems.append("definition digest missing")
        cursor = run.get("cursor") or {}
        cursor_task = cursor.get("task_id")
        detail["cursor_task"] = cursor_task
        if cursor_task:
            # 任务目录是 `<id>-<slug>`（归档后还在 archive 下），裸拼 `.wf/tasks/<id>` 恒找不到。
            task_record = load_task(ctx.root, str(cursor_task))
            if isinstance(task_record, dict):
                detail["cursor_task_status"] = task_record.get("status")
            else:
                problems.append("cursor task record missing")
        if run.get("persist_pending"):
            problems.append("persist_pending unresolved")
        return {"step": "instances", "status": "blocked" if problems else "ok",
                **({"problems": problems} if problems else {}), "detail": detail}
    except Exception as exc:      # 读不出即未知，不阻断
        return {"step": "instances", "status": "unknown", "reason": f"probe failed: {exc}"}


def _lock_startup_finding(ctx):
    """启动面 ⑧：`.wf-lock` 标记（若存在）+ 维护标记状态；不读已退役的 writer state。"""
    from . import lock as lock_mod, maintenance

    if not lock_mod.mark_readable(ctx.root):
        return {"step": "lock", "status": "blocked", "code": "WF_CAPABILITY_UNAVAILABLE",
                "reason": "lock mark unknown or unreadable", "path": lock_mod.LOCK_NAME,
                "exits": ["运行 .wf/bin/repair.py 预览；确认后备份未知锁并重建标记"]}
    state = maintenance.project(ctx.root)
    if state["blocks_writes"]:
        return {"step": "lock", "status": "blocked", "code": "WF_WRITER_BUSY",
                "reason": "maintenance in progress",
                "maintenance": {"operation": state["operation"], "status": state["status"],
                                "marker": maintenance.MAINTENANCE_REL},
                "exits": state["exits"]}
    return {"step": "lock", "status": "ok"}


def startup_check(ctx, task=None, *, exclude_ids=()):
    """γ 启动校验的固定序列（机制稿 §5.2 ①–⑩ 的可实现子集）：未知优先于判定。

    只读；返回按序的 findings，每项 status 取 ok/unknown/blocked/waiting/skipped
    （skipped 只用于本视图不需要该项的场合，例如没有任何显式对象时的会话绑定项）。
    """
    findings = []
    key = ctx.key(required=False)
    # ① 显式对象：`--task`/`--run` 或本会话指针；没有对象不是缺项（status 会列活动任务）。
    # 旧“持久绑定”概念已退役：这里只报对象事实，不报 writer/绑定状态。
    if not key:
        findings.append({"step": "object", "status": "skipped",
                         "reason": "no explicit object selected; status lists active tasks"})
    else:
        object_ref = session_mod.object_ref(key) or {}
        if not object_ref.get("id"):
            findings.append({"step": "object", "status": "skipped",
                             "reason": "no explicit object selected; status lists active tasks"})
        else:
            findings.append({"step": "object", "status": "ok", "object": object_ref})
    # ② 记录可解释性：核当前显式对象记录可读（不设 writer/绑定记录）；无对象时 skipped。
    _obj = session_mod.object_ref(key) or {}
    if not _obj:
        findings.append({"step": "records", "status": "skipped",
                         "reason": "no explicit object selected"})
    else:
        try:
            if _obj.get("kind") == "task":
                _record = load_task(ctx.root, _obj.get("id"))
            else:
                from . import runs as _runs_mod
                _record = _runs_mod.load_run(ctx.root, _obj.get("id"))
        except Exception as exc:  # noqa: BLE001 — 记录不可解析按 blocked 事实
            findings.append({"step": "records", "status": "blocked",
                             "code": "WF_RECORD_INVALID",
                             "reason": f"object record unreadable: {exc}"})
        else:
            if not isinstance(_record, dict):
                findings.append({"step": "records", "status": "blocked",
                                 "code": "WF_RECORD_INVALID",
                                 "reason": "object record missing", "object": _obj})
            else:
                findings.append({"step": "records", "status": "ok"})
    # ③ 执行候选（2026-12-04 人裁：多会话并行合法）——只作事实投影，不再判成非法组合。
    try:
        active = [item.get("id") for _path, item in iter_tasks(ctx.root)
                  if item.get("status") == "in_progress"
                  and not item.get("paused") and not item.get("suspended")
                  and (task is None or item.get("id") != task.get("id"))]
    except Exception as exc:  # noqa: BLE001
        findings.append({"step": "candidates", "status": "unknown",
                         "code": "WF_HISTORY_UNRESOLVED", "reason": f"active records unreadable: {exc}"})
    else:
        findings.append({"step": "candidates", "status": "ok",
                         **({"active": active} if active else {})})
    if task is not None:
        blockers = dependency_blockers(ctx.root, task)
        findings.append({"step": "graph", "status": "blocked" if blockers else "ok", "unmet": blockers})
        # 机制稿 §5.3：复评在**启动校验固定顺序通过后**触发。这里只算事实，投影在排序之后
        # （见下方 `reassess_finding`），不占用固定顺序的位次，也不改变首报项。
        reassessment = _reassess_empty_set(ctx)

        from . import cli as cli_mod

        foreign = cli_mod.wip_blockers(ctx.root,
                                       exclude_scope={"kind": "task", "id": task.get("id")})
        # 先按当前任务的批准触碰面过滤：只有**登记过**的保留 WIP（`registered=True`，即
        # 对方 stop --keep 留下的）且与当前任务实际范围相交时才是阻断；不相交的保留 WIP
        # 与同伴任务正常的在途交付（未登记）都只作 peer_wip 事实，不得用
        # workspace=blocked 这种会被 AI 当作写入门禁的强语义（2026-12-08 盲审 P4 人裁）。
        # 范围无法确定时 fail-closed（登记保留 WIP 全部按相交处理）。写命令的实际门禁
        # 不在这里改变。
        from . import paths as _paths_mod

        try:
            _mine = [str(pattern) for pattern in (approved_touch_paths(task) or [])]
            _scope_error = None
        except Exception as exc:      # noqa: BLE001 — 范围读不出时保守地按相交处理
            _mine = []
            _scope_error = f"{type(exc).__name__}: {exc}"

        def _in_scope(path):
            if _scope_error is not None:
                return True
            return any(_paths_mod.match_repo(ctx.root, pattern, str(path))
                       for pattern in _mine)

        _blocking = []
        _peer = []
        for item in foreign or []:
            if not isinstance(item, dict):
                continue
            _paths = [str(path) for path in (item.get("paths") or [])]
            _pending = list(item.get("pending") or [])
            if not item.get("registered"):
                # 未登记的同伴在途交付：保持既有语义，只作并行事实，不阻断本任务。
                _peer_entry = dict(item)
                _peer_entry["paths"] = _paths
                if _pending:
                    _peer_entry["pending"] = _pending
                _peer_entry["peer_wip"] = True
                _peer.append(_peer_entry)
                continue
            _hit = [path for path in _paths if _in_scope(path)]
            _miss = [path for path in _paths if path not in _hit]
            if _hit or _pending:
                _entry = dict(item)
                _entry["paths"] = _hit
                if _pending:
                    _entry["pending"] = _pending
                _blocking.append(_entry)
            if _miss:
                _peer_entry = dict(item)
                _peer_entry["paths"] = _miss
                _peer_entry["peer_wip"] = True
                _peer.append(_peer_entry)
        _finding = {"step": "workspace",
                    "status": "blocked" if _blocking else "ok",
                    "blocking": _blocking}
        if _peer:
            _finding["peer_wip"] = _peer
            _finding["other_task_wip"] = _peer
            _finding["note"] = (
                "与当前任务批准触碰面相交的登记保留 WIP 见 blocking；不相交的保留 WIP 与"
                "同伴任务正常在途交付见 peer_wip/other_task_wip：只作事实，不阻断本任务")
        if _scope_error is not None:
            _finding["scope_error"] = _scope_error
            _finding["note"] = ("当前任务批准触碰面无法解析，保留 WIP 保守地按相交处理；"
                                "先修复任务记录/触碰面")
        if _blocking:
            _finding["next"] = (
                "这些保留 WIP 与当前触碰面相交：可先做不相交工作，但在提交/Check 这些路径前"
                "须按归属处置或确认接手；不要用 reset/clean 丢弃对方或自己的改动")
            _finding["note"] = (
                "workspace=blocked 表示这些路径与当前任务触碰面相交（不是 task-start 门禁）："
                "开工可继续，提交/Check 这些路径前须处置或确认归属")
        findings.append(_finding)
    else:
        # 2026-12-04 盲审（r45 P5）：绑定对象是实例时，诊断面不该报“没有绑定对象”——
        # 用实例游标所指的任务做依赖/工作区检查；确实没有当前任务才报事实。
        _cursor_task = None
        _bound = session_mod.object_ref(key) or {}
        _run_id = _bound.get("id") if _bound.get("kind") == "run" else None
        _run_missing = False
        if _run_id:
            from . import runs as _runs_mod
            _run = _runs_mod.load_run(ctx.root, _run_id)
            if not isinstance(_run, dict):
                _run_missing = True
            else:
                _cursor_task = (_run.get("cursor") or {}).get("task_id")
        if _run_missing:
            findings.append({"step": "graph", "status": "blocked",
                             "code": "WF_HISTORY_UNRESOLVED",
                             "reason": "bound run record missing or unreadable",
                             "run": _run_id})
            findings.append({"step": "workspace", "status": "blocked",
                             "code": "WF_HISTORY_UNRESOLVED", "run": _run_id})
        elif _cursor_task:
            _t = load_task(ctx.root, _cursor_task)
            if not isinstance(_t, dict):
                findings.append({"step": "graph", "status": "blocked",
                                 "code": "WF_HISTORY_UNRESOLVED",
                                 "reason": "cursor task record missing or unreadable",
                                 "task": _cursor_task})
                findings.append({"step": "workspace", "status": "blocked",
                                 "code": "WF_HISTORY_UNRESOLVED", "task": _cursor_task})
            else:
                _blockers = dependency_blockers(ctx.root, _t)
                findings.append({"step": "graph", "status": "blocked" if _blockers else "ok",
                                 "unmet": _blockers, "task": _cursor_task})
                findings.append({"step": "workspace", "status": "ok",
                                 "blocking": [], "task": _cursor_task,
                                 "note": "实例绑定的工作区检查按游标任务投影"})
        else:
            # 没有对象可核（新建项目/只读总览）：这两项本步不适用，记 skipped 而不是 unknown——
            # 否则 AI 会把"还没建对象"读成"启动面有缺项"，去找不存在的参数。
            findings.append({"step": "graph", "status": "skipped",
                             "reason": "no object selected; dependency check applies once an object is named"})
            findings.append({"step": "workspace", "status": "skipped",
                             "reason": "no object selected; workspace check applies once an object is named"})
        findings.append(_instance_startup_probe(ctx))
    # ⑧ 锁标记与维护事实：不再读 writer 的 held/recovering（已退役），只看锁文件与维护标记。
    findings.append(_lock_startup_finding(ctx))
    # ⑨ 框架资产可用性（机制稿 §5.2 ⑨）：必需资产缺失即报对应入口不可用
    required = (".wf/bin/wf.py", ".wf/bin/repair.py", ".wf/bin/uninstall.py",
                ".wf/lib/wflib/module_main.py")
    missing = [rel for rel in required if not os.path.isfile(join(ctx.root, rel))]
    if missing:
        findings.append({"step": "assets", "status": "blocked",
                         "code": "WF_CAPABILITY_UNAVAILABLE", "missing": missing})
    else:
        findings.append({"step": "assets", "status": "ok"})
    order = {name: index for index, (name, _label) in enumerate(STARTUP_STEPS)}
    ordered = sorted(findings, key=lambda item: order.get(item["step"], 99))
    reassess_finding = None
    if task is not None and reassessment:
        if reassessment.get("waiting_tasks"):
            reassess_finding = {"step": "reassess", "status": "waiting",
                                "reason": "suspended tasks pending reassessment",
                                "reassessment": reassessment}
        elif reassessment.get("unknown"):
            reassess_finding = {"step": "reassess", "status": "unknown",
                                "code": "WF_RECORD_INVALID",
                                "reason": "suspended records without a rework set or unreadable conditions",
                                "reassessment": reassessment}
    return ordered + ([reassess_finding] if reassess_finding else [])


def _rework_lineage(ctx, task, touch_paths):
    """返工谱系交付判定（2026-12-01 人裁 ①）：R 全部归档且交付路径覆盖 T 的批准触碰面。

    返回 `(fact, detail)`：满足时 fact 记 `{mode: "rework-lineage", covering_reworks, covered_paths}`；
    不满足时 detail 给失败 facts（成员/覆盖/缺口），供 Check 出口说明剩余面。
    交付路径取 R 归档提交里带 R trailer 的路径（`scope.attributed_paths`），覆盖按
    `paths.subsumes(p, g)`（可证包含，与 §3.4 同一算法）。
    """
    from . import paths as paths_mod
    from . import scope as scope_mod

    members = rework_set(ctx.root, task.get("id"))
    if not members:
        return None, None
    ids = sorted(str(item.get("id")) for item in members)
    if any(item.get("status") != "archived" for item in members):
        return None, {"members": ids, "reason": "rework set not all archived"}
    delivered = set()
    for member in members:
        start = (member.get("entry_snapshot") or {}).get("head_at_entry") or member.get("baseline_head")
        if not start:
            return None, {"members": ids, "reason": "rework baseline unknown"}
        delivered.update(scope_mod.attributed_paths(ctx.root, member.get("id"), start))
    uncovered = [pattern for pattern in touch_paths
                 if not any(paths_mod.subsumes(path, pattern) for path in delivered)]
    if uncovered:
        return None, {"members": ids, "uncovered": uncovered,
                      "covered_paths": sorted(delivered)}
    # 受验内容只取 T 批准触碰面内的 R 交付：R 可能合法地同时交付范围外文件，那部分
    # 不是 T 的验收内容，其变更不应让 T 的 Check 失效（r10 审查 #33）。
    covered = sorted(path for path in delivered
                     if any(paths_mod.subsumes(path, pattern) for pattern in touch_paths))
    return {"mode": "rework-lineage", "covering_reworks": ids,
            "covered_paths": covered}, None


def rework_lineage_paths(ctx, task):
    """谱系放行时的受验路径（Check 内容域/锚点消费）；未放行返回空列表。

    这些路径是 R 的提交归属，**不**进入 T 的 `delivery_set`（提交授权边界不变）；
    但它们是 T 的验收实际检验过的内容，必须进入内容指纹与检查锚点，否则交付后文件
    再变，归档仍会消费旧 Check（r9 审查 #30）。
    """
    fact, _detail = _rework_lineage(ctx, task, approved_touch_paths(task))
    return list((fact or {}).get("covered_paths") or [])


def _fill_observation_digests(ctx, decisions):
    """观察证据的摘要可由路径机械算出：AI 只给 paths，入口补 digests（给了就核）。"""
    from . import fingerprint as fingerprint_mod

    for decision in decisions or []:
        observation = decision.get("observation") if isinstance(decision, dict) else None
        if not isinstance(observation, dict):
            continue
        paths = [str(item) for item in observation.get("paths") or [] if str(item).strip()]
        if not paths:
            continue
        digests = observation.get("digests") if isinstance(observation.get("digests"), dict) else {}
        for path in paths:
            if digests.get(path):
                continue
            try:
                item = fingerprint_mod.item(ctx.root, path)
            except Exception:  # noqa: BLE001 — 读不到就不补，交给执行段报 missing/mismatch
                continue
            if item.get("exists"):
                digests[path] = item.get("digest")
        observation["digests"] = digests


def _record_reuse(ctx, path, task, reuse_path):
    """记录“已有成果复用”：路径必须在批准触碰面内、当前存在，摘要绑定当时内容。

    这是 AI 在授权内的复用声明，不是人签；Check 仍按批准验收/验证逐条核，
    复用不成立时 Check 会失败。
    """
    from . import paths as paths_mod
    try:
        data = records.load_json(reuse_path)
    except records.RecordInvalid as exc:
        raise TaskError("WF_RECORD_INVALID", {"reason": f"reuse file invalid: {exc}", "path": reuse_path})
    except OSError as exc:
        raise TaskError("WF_RECORD_INVALID", {"reason": f"reuse file unreadable: {exc}", "path": reuse_path})
    if not isinstance(data, dict):
        raise TaskError("WF_RECORD_INVALID", {"reason": "reuse file must be an object", "path": reuse_path})
    paths = [str(item) for item in (data.get("paths") or []) if str(item).strip()]
    if not paths:
        raise TaskError("WF_RECORD_INVALID", {"reason": "reuse requires at least one path", "path": reuse_path})
    touch = approved_touch_paths(task)
    outside = [item for item in paths
               if not any(paths_mod.match_repo(ctx.root, pattern, item) for pattern in touch)]
    if outside:
        raise TaskError("WF_SEMANTIC_DECISION",
                        {"reason": "reuse paths are outside the approved touch_paths",
                         "outside": outside, "touch_paths": touch},
                        next_="回 Plan 扩范围后重批；复用不能扩大批准面")
    digests = {}
    for item in paths:
        if not os.path.exists(join(ctx.root, item)):
            raise TaskError("WF_CHECK_FAILED", {"reason": "reuse path is missing", "path": item},
                            next_="先让该路径真实存在，或改用已提交归属/返工谱系出口")
        digests[item] = fingerprint.item(ctx.root, item).get("digest")
    execution = task.setdefault("execution", {})
    execution["reuse"] = {"paths": paths, "digests": digests,
                          "reason": str(data.get("reason") or "已有成果复用"),
                          "by": str(data.get("by") or "ai:reuse"),
                          "at": records.now_str()}
    return save_task(ctx.root, path, task)


def controlled_commit_artifacts(ctx, task):
    """其他受控 wf 任务提交到本任务批准触碰面的路径（并行会话的正常推进，只作成果事实）。

    与 Check 的 `other_task_commits` 同一事实源（`scope.external_changes`）：带
    `wf-task: <其他任务>` trailer、且触及本任务批准触碰面的提交才算；无 trailer 的外部提交
    不在此列（仍走 Check 的外部变更核对）。同一文件、双方都在途时，先归档方提交整文件，
    后归档方不因交付集里少了这条路径而停在 work-satisfied——提交本身就是可观察成果，
    验收仍由 Check 按批准验收项/验证逐条判。
    """
    try:
        external, _findings = scope.external_changes(ctx.root, task, include_diff=False)
    except Exception:  # noqa: BLE001 — 读不到历史不把任务卡死，退回原有交付事实
        return [], []
    commits = []
    paths = set()
    for item in (external or {}).get("controlled") or []:
        if not isinstance(item, dict):
            continue
        item_paths = sorted(str(path) for path in item.get("paths") or [])
        commits.append({"commit": item.get("commit"), "paths": item_paths,
                        "task": item.get("task_trailer")})
        paths.update(item_paths)
    return sorted(paths), commits


def external_content_paths(ctx, task):
    """外部/他任务提交到本任务批准触碰面的路径（Check 内容域输入）。

    与 `controlled_commit_artifacts` 共用 `scope.external_changes` 的同一分类；这里**不吞读取
    失败**：内容域漏掉一条路径会让旧 Check 在该路径变化后继续被消费（2026-12-11）。
    未归属的外部提交也纳入——它们不进本任务交付/提交面，但同路径再变必须使旧 Check 失效。
    """
    external, findings = scope.external_changes(ctx.root, task, include_diff=False)
    paths = set()
    for item in list((external or {}).get("controlled") or []) + list(findings or []):
        if not isinstance(item, dict):
            continue
        paths.update(str(path) for path in item.get("paths") or [])
    return sorted(paths)


def work_satisfied_fact(ctx, task):
    # 统一走批准面判定：快照缺失/损坏即 WF_RECORD_INVALID，不把损坏记录折叠成空批准面（第十二轮复审 M-1）
    try:
        touch_paths = approved_touch_paths(task)
    except TaskError as exc:
        return False, exc.code, exc.facts
    actions_declared = (task.get("execution") or {}).get("actions") or []
    pending = [item for item in actions_declared if item.get("result") in ("pending", None) and item.get("required", True)]
    if pending:
        return False, "WF_ACTION_INCOMPLETE", {
            "pending_actions": pending,
            "reason": "required action results are still pending",
            "exits": ["完成必做动作后用 `task-check --decision` 记录动作结果",
                      "动作不适用时按定义的 skip 声明记录 waived"]}
    if not touch_paths:
        # 零触碰面（纯调查）：可观察成果由**已批准的规划验收项**承载，Check 逐条给出结论。
        # 旧实现要求「复盘 / curation / 历史 Check pass」，而 Check 又卡在这条前置上 ⇒
        # 自循环（六轮复核 a.6）。这里只核"人已批准验收项"这一可算事实，语义留给 Check 双轴。
        plan = task.get("plan") or {}
        acceptance = [item for item in plan.get("acceptance") or [] if isinstance(item, dict)]
        if not acceptance:
            return False, "WF_CHECK_FAILED", {
                "reason": "investigation task needs approved acceptance items",
                "note": "零触碰面任务的成果由批准规划里的验收项承载；没有验收项无法 Check",
                "exits": ["回 Plan 补验收项（含判据与验证/人判消费），重新 task-approve 后重试"]}
        return True, None, {"mode": "investigation",
                            "acceptance_ids": [item.get("id") for item in acceptance]}
    if task.get("kind") in ("initialize", "bootstrap"):
        applied = task.get("baseline_apply")
        if isinstance(applied, dict):
            _files = [item for item in applied.get("files") or [] if isinstance(item, str)]
            _digests = applied.get("digests") if isinstance(applied.get("digests"), dict) else {}
            if _files and all(
                    (fingerprint.item(ctx.root, item) or {}).get("digest")
                    == _digests.get(item) for item in _files):
                # 自举任务的工作成果就是批准后的基线/配置内容本身；repair 已由人提交配置后，
                # 补批任务不再有工作树未提交交付物，Check 仍逐条核验收/验证，不要求伪造 reuse 文件。
                return True, None, {
                    "mode": "baseline-apply",
                    "paths": sorted(_files),
                    "note": "当前基线/配置字节等于本任务已批准摘要；自举成果由批准记录与提交承载",
                }
    reuse = (task.get("execution") or {}).get("reuse")
    if isinstance(reuse, dict) and reuse.get("paths"):
        from . import paths as paths_mod
        reuse_paths = [str(item) for item in reuse["paths"]]
        problems = []
        for item in reuse_paths:
            if not any(paths_mod.match_repo(ctx.root, pattern, item) for pattern in touch_paths):
                problems.append({"path": item, "reason": "outside approved touch_paths"})
            elif not os.path.exists(join(ctx.root, item)):
                problems.append({"path": item, "reason": "missing"})
            else:
                current = fingerprint.item(ctx.root, item).get("digest")
                if (reuse.get("digests") or {}).get(item) != current:
                    problems.append({"path": item, "reason": "digest mismatch"})
        if not problems:
            return True, None, {"mode": "reuse", "paths": reuse_paths,
                                "reason": reuse.get("reason")}
    # 只认**归属本任务的实际交付**（e 桶 + 已确认 expand 的 f 桶），不把只读策展的 spec
    # 或锚点输入当成产物：`delivery_set.paths` 含未释放的策展路径（供指纹/材料消费），
    # 用它在零交付时也能让本门通过（2026-12-03 盲审实测）。
    delivery = scope.delivery_set(ctx.root, task, receipts=task_receipts(ctx.root))
    attributed = sorted(set(delivery["buckets"]["e"]) | set(delivery["buckets"]["covered_f"]))
    existing = [path for path in attributed if os.path.exists(join(ctx.root, path))]
    if not existing:
        # P2-2：纯删除/改名的交付同样成立——触碰路径上有归属本任务的删除/改名事实即可
        receipts = task_receipts(ctx.root)
        removed = [path for path in attributed
                   if not os.path.exists(join(ctx.root, path))
                   and _removal_attributed(ctx, path, task, receipts)]
        if removed:
            return True, None, {"mode": "removal", "paths": sorted(removed)}
        lineage_fact, lineage_detail = _rework_lineage(ctx, task, touch_paths)
        if lineage_fact:
            return True, None, lineage_fact
        # 同一文件、双方都在途：先归档方的整文件提交会带走后归档方的改动。后归档方不因此
        # 停在“没有交付物”——其他受控 wf 任务的提交是可观察成果（事实带提交与路径），
        # 是否算本任务交付、验收是否覆盖仍由 Check 与 AI 判断（2026-12-08 人裁：不阻断）。
        # 返工谱系例外：存在未满足的谱系（R 未全部归档/未覆盖）时，谱系规则优先，
        # 不让别的受控提交绕过“T 等 R 归档”的既有契约。
        if lineage_detail:
            controlled_paths, controlled_commits = [], []
        else:
            controlled_paths, controlled_commits = controlled_commit_artifacts(ctx, task)
        if controlled_paths:
            return True, None, {
                "mode": "committed_by_other_task",
                "paths": controlled_paths,
                "commits": controlled_commits,
                "note": ("这些路径已由其他受控 wf 任务提交（带 wf-task trailer）：并行会话的正常推进，"
                         "不阻断本任务；同一文件的整文件提交可能含两边的改动，Check 仍按本任务"
                         "验收/验证逐条核，事实见 other_task_commits"),
                # 这些路径不进本任务提交面，但**进入 Check 内容域**：对方之后改动它们会让旧 Check 失效。
                "in_check_content_domain": True,
            }
        exits = ["本任务仍有未交付的批准触碰面：实施剩余面后重跑 task-check（暂停时先 task-resume）",
                 "内容已在工作区或已由其他任务提交、但确属本任务交付：用 `task-check --reuse <reuse.json>` "
                 "声明复用（路径须在批准触碰面内、内容摘要匹配；不抢占他人提交归属）",
                 "交付已由人手工提交且该提交没有其他任务的 `wf-task` trailer：用 "
                 "`task-attribute --task <id> --commit <sha>` 登记归属后重跑 task-check（已有 trailer 的提交不能抢占，改用 --reuse 或重做）",
                 "查完确认本任务不需要改动任何文件：回 Plan 用 `task-replan` 收窄触碰面（或改成纯调查任务，"
                 "以验收项为成果）后重新批准、重新开工",
                 "若剩余面确由返工交付覆盖：核对 R 的交付路径与 T 的触碰面（谱系放行要求 R 全部归档"
                 "且每个触碰面都有 R 的交付路径）"]
        # 交付为空时先看**是不是被别人占着**（2026-12-08 盲审 P5）：另一任务保留的 WIP
        # 会把这些路径分到 d 档，于是本任务"看起来什么都没交付"，而原出口全是"实施/复用/
        # 归属/收窄"——没有一条对应真实原因。这里把占用方点名，并给可执行的收敛动作。
        from . import cli as _cli_mod

        try:
            # 只保留与本任务批准触碰面相交的占用（2026-12-08 盲审 P3：此前把全项目
            # 别人的保留 WIP 都列出来，AI 会去动与本任务无关的对象）。
            from . import paths as paths_mod

            _scope_paths = approved_touch_paths(task) or []
            _blocked = [item for item in _cli_mod.wip_blockers(
                ctx.root, exclude_id=task.get("id"),
                exclude_scope={"kind": "task", "id": task.get("id")}) or []
                        if any(paths_mod.match_repo(ctx.root, pattern, path)
                               for path in (item.get("paths") or [])
                               for pattern in _scope_paths)]
        except Exception:      # noqa: BLE001 — 只作提示；诊断失败不影响原出口
            _blocked = []
        facts = {"reason": "no delivered artifact found in workspace"}
        if _blocked:
            facts["blocked_by_retained_wip"] = _blocked
            exits = [
                "这些路径正被其他任务保留的 WIP 占着（见 `blocked_by_retained_wip`）："
                "由该任务处置（`task-resume` 续做或 `stop` 重新决定去向）或由人裁定归属后再重跑",
            ] + exits
        if lineage_detail:
            facts["lineage"] = lineage_detail
            exits.insert(0, "返工集合尚未全部归档或交付未覆盖全部触碰面：完成剩余返工/续做后重跑 task-check")
        return False, "WF_CHECK_FAILED", dict(facts, exits=exits)
    return True, None, {"objects": existing}



def _blocking_facts(blocking):
    """聚合阻断的 facts：把首个缺失项的具体 exits 提到顶层。

    文本渲染器的「出口:」优先读 facts.exits；不提上来就会打印码级通用文案，
    与本次可执行的 next 冲突（2026-12-03 盲审）。
    """
    facts = {"missing": blocking}
    first = blocking[0] if blocking else {}
    exits = ((first.get("facts") or {}).get("exits") if isinstance(first, dict) else None)
    if isinstance(exits, (list, tuple)) and exits:
        facts["exits"] = list(exits)
    next_text = (first.get("next") if isinstance(first, dict) else None) or (exits[0] if isinstance(exits, (list, tuple)) and exits else None)
    if next_text:
        facts["next"] = next_text
    return facts


def pending_delivery_paths(ctx, task):
    """本任务交付面里**未提交**的路径（`delivery_set` ∩ 未提交）。

    归档提交与归档预检消费的是同一个集合——只在这里算一次，避免两处各算一套。
    交付集合含已获 `expand` 确认的路径，因此获批的越界改动同样进入待提交面（否则它会被
    归档留在工作区，下一次 Check 变成 c 桶阻断）。
    """
    delivery = scope.delivery_set(ctx.root, task, receipts=task_receipts(ctx.root))
    return sorted(set(delivery["paths"]) & set(scope.uncommitted_paths(ctx.root)))


def preexisting_unchanged_paths(ctx, task, pending=None):
    """待提交集合里"开工前已存在且内容未变"的路径（只作建议，不是门禁）。

    replan 重拍快照后，任务自己早先写的交付也会落进这里；是否提交由提交授权显式覆盖，
    不再从待提交集合里删（删了会让 `--include-preexisting` 的授权无路径可提交）。
    """
    entry = task.get("entry_snapshot") or {}
    preexisting = entry.get("preexisting_digests") or {}
    paths = pending if pending is not None else pending_delivery_paths(ctx, task)
    out = set()
    for path in paths:
        if path in preexisting:
            try:
                if scope.working_state(ctx.root, path) == preexisting[path]:
                    out.add(path)
            except Exception:
                pass
    return out


def commit_grant_paths(task):
    """本任务提交授权（`commit_grants[].subject`）覆盖的路径集合。"""
    granted = []
    for grant in task.get("commit_grants") or []:
        if isinstance(grant, dict):
            granted.extend(_subject_paths(grant.get("subject")))
    return sorted({item for item in granted if item})


def _covered_by_grants(item, granted, root=None, candidates=()):
    from . import paths as paths_mod

    return any(item == grant or item.startswith(grant + "/")
               or paths_mod.match_declared(root, grant, item, candidates=candidates)
               for grant in granted)


def uncovered_commit_paths(pending, granted, root=None):
    """待提交路径里没被授权覆盖的那些（唯一口径：字面优先 / 目录前缀 / glob）。"""
    return [item for item in pending
            if not _covered_by_grants(item, granted, root, candidates=pending)]


def changes_persisted_fact(ctx, task, commit_result=None, expected_paths=None):
    """归档提交后的后置核验：**按实际提交的 blob** 判持久化（唯一实现）。

    `commit_result` 给定时以这次提交的**实际路径**为判据：仍然待交付、却不在这次提交里的
    路径才是失败（`WF_PERSISTENCE_FAILED`）；已提交路径在提交之后又被改动的，只作
    `post_commit_edits` 事实——提交已然落地，后续编辑不是"没持久化"（R1 修掉的误报：
    Git hook/并行会话说过的同一句"提交后工作树变脏"曾被判成持久化失败）。
    不给 `commit_result` 时保持提交前的旧口径（授权覆盖判据）。
    """
    pending = (list(expected_paths) if expected_paths is not None
               else pending_delivery_paths(ctx, task))
    committed = None
    if isinstance(commit_result, dict) and commit_result.get("committed"):
        committed = sorted({str(item) for item in (commit_result.get("paths") or [])})
    if committed is not None:
        missing = [item for item in pending if item not in committed]
        if missing:
            return False, "WF_PERSISTENCE_FAILED", {
                "pending_paths": missing, "committed_paths": committed,
                "reason": "commit did not include these pending delivery paths",
                "exits": ["按实际待交付集合重跑归档（不要只提交预检时看到的那部分）",
                          "路径是预检之后才出现的：先重跑 Check 再归档，不提交未验证的字节"]}
        return True, None, {"paths": committed,
                            "post_commit_edits": post_commit_edits(
                                ctx.root, committed, commit=commit_result.get("head"))}
    if not pending:
        return True, None, {"paths": []}
    granted = commit_grant_paths(task)
    preexisting = preexisting_unchanged_paths(ctx, task, pending)
    # 未授权接手的"开工前已存在且未变"路径不是本任务的交付，不构成阻断；
    # 只有授权显式覆盖它们（--include-preexisting）才进入待提交面。
    required = [item for item in pending
                if item not in preexisting
                or _covered_by_grants(item, granted, getattr(ctx, "root", None),
                                      candidates=pending)]
    if not required:
        return True, None, {"paths": [], "preexisting_not_committed": sorted(preexisting)}
    if not granted:
        return False, "WF_COMMIT_NOT_AUTHORIZED", {"pending_paths": required}
    uncovered = uncovered_commit_paths(required, granted, root=getattr(ctx, "root", None))
    if uncovered:
        return False, "WF_WIP_UNRESOLVED", {
            "pending_paths": pending, "uncovered_paths": uncovered, "grants": len(granted),
            "exits": ["开工前已存在、又在交付面内的路径：`archive --draft --include-preexisting` 重出草稿再签"
                      "（接手，开工前的原有改动一并提交，授权里说明）",
                      "不接手：**先请人裁**这些改动怎么处置（还原/移出/另行提交）——它不是你写的，未经人明确同意不得还原或删除；人同意后照其决定处置，再重跑",
                      "只是确认集合漏了路径：重新 `archive --draft`（同路径加 `--force`）"
                      "并请人确认新集合后重跑"]}
    # 授权已覆盖全部待提交路径：提交动作发生在 `archive` 内。这个函数在归档提交后
    # 作为后置核验调用；提交未落地时由 `cmd_archive` 映射为 WF_PERSISTENCE_FAILED。
    return False, "WF_ACTION_INCOMPLETE", {"pending_paths": pending, "granted": granted}


def required_output_precheck(ctx, task):
    """实例步骤声明的必需产物是否落盘（归档业务提交前的确定性前置）。"""
    from . import runs as runs_mod

    try:
        step_id, missing_outputs = runs_mod.required_output_problems_for_task(ctx, task)
    except runs_mod.DefinitionError as exc:
        return {"ok": False, "code": exc.code,
                "facts": exc.facts,
                "blocking": [{"stage": "step_outputs", "code": exc.code, "facts": exc.facts}]}
    if missing_outputs:
        facts = {"reason": "required step output is missing", "step": step_id,
                 "task": task.get("id"), "missing": missing_outputs,
                 "exits": ["先产出这些路径再归档本任务（实例步骤按定义声明的落点写）",
                           "若产物声明写错：改定义并按 §5.7 的实例迁移/新建路径处理",
                           "不再需要该实例：用 run terminate 按逐任务处置退出"]}
        return {"ok": False, "code": "WF_OUTPUT_MISSING", "facts": facts,
                "blocking": [{"stage": "step_outputs", "code": "WF_OUTPUT_MISSING",
                              "facts": facts}]}
    return {"ok": True, "code": None, "facts": {}, "blocking": []}


def archive_precheck(ctx, task):
    """D4 预检（只读）：归档**业务提交之前**就能看到全部确定阻断。

    组成（矩阵 #37）：
    ① `final_gate_nonstep(ctx, task, ignore_action_id=<当前动作>)`（含 ⑥ 的 C3）；
    ② `evaluate(ctx, task, "before_archive", rule_version=…)` 的 `status == "missing"`
       条目必须为空（`evaluate` 对每个适用步骤都返回条目、
       `status ∈ {missing, completed, satisfied}`，"列表为空"是错的判据）；
    ③ 授权覆盖：本任务的未提交工作 `pending ⊄ 本次提交路径集` → `WF_WIP_UNRESOLVED`。

    **不得只调一次 `final_gate`**：它是顺序短路结构（先跑步骤面，任一步 missing 即返回），
    而预检发生在业务提交之前 → 步骤面可能先短路 → nonstep 十项一次都不会跑。
    返回 `{ok, code, facts, blocking}`；`blocking` 供 `--short` 原样列出"还有哪些确定阻断"。
    """
    from . import gates as gates_mod

    # ④ 实例步骤声明的必需产物：在任务进终态**之前**核真实落盘（r3 后续审查 a.1）。
    #    `run advance` 的同一核对发生在归档之后，此时任务已终态、出口只剩补产物或终止实例；
    #    落盘是确定性事实，没有理由拖到那一步才发现。
    _outputs = required_output_precheck(ctx, task)
    if not _outputs["ok"]:
        return _outputs
    ok, code, facts = gates_mod.final_gate_nonstep(
        ctx, task, ignore_action_id=(task.get("action") or {}).get("id"))
    if not ok:
        return {"ok": False, "code": code, "facts": facts,
                "blocking": [{"stage": "final_gate_nonstep", "code": code, "facts": facts}]}
    findings = gates_mod.evaluate(ctx, task, "before_archive", rule_version=ctx.rule_version())
    missing = [item for item in findings if item.get("status") == "missing"]
    if missing:
        return {"ok": False, "code": missing[0].get("code") or "WF_CHECK_FAILED",
                "facts": dict(_blocking_facts(missing), all=findings),
                "blocking": [{"stage": "steps", "id": item.get("id"), "code": item.get("code"),
                              "facts": item.get("facts")} for item in missing]}
    # 2026-12-21 产品裁决：逐次提交授权已退役。提交内容由 finish 决定摘要与执行点
    # 内容身份核对授权；这里不再要求单独 choice=commit 条目，未覆盖路径也不阻断预检。
    # 保留待提交路径清单供预览/诊断使用（不构成门禁）。
    _unchanged = set(preexisting_unchanged_paths(ctx, task))
    pending = [item for item in pending_delivery_paths(ctx, task) if item not in _unchanged]
    granted = commit_grant_paths(task)

    # 预检不阻断，但要把"本次绿读过、却不随提交走"的验证输入报出来（与草稿同一口径）。
    from . import check as _check_mod

    try:
        _input_state = _check_mod.verification_inputs_commit_state(ctx, task)
    except Exception as exc:      # noqa: BLE001 — 读取失败如实报 unavailable，不折成空集合
        _input_state = {"uncommitted": [], "not_committed": [], "missing": [],
                        "unavailable": f"{type(exc).__name__}: {exc}"}
    # C3 已降为事实（R4）：预检不因"判定后报告不可核"阻断，但要在预览里看见它。
    _evidence_unavailable = (facts or {}).get("evidence_unavailable") or []
    return {"ok": True, "code": None,
            "facts": {"steps": findings, "pending": pending,
                      "evidence_unavailable": _evidence_unavailable,
                      "verification_inputs": dict(
                          {"uncommitted": _input_state["uncommitted"],
                           "not_committed": _input_state["not_committed"],
                           "missing": _input_state.get("missing") or []},
                          **({"unavailable": _input_state["unavailable"]}
                             if _input_state.get("unavailable") else {}))},
            "blocking": []}


def current_check_anchor(ctx, task):
    from . import check as check_mod

    try:
        anchor, parts = check_mod.current_anchor(ctx, task)
    except check_mod.CheckError as exc:
        return {"error": (exc.code, exc.facts)}
    return {"anchor": anchor, "parts": parts}


# --------------------------------------------------------------------------
# 动作封装
# --------------------------------------------------------------------------


def _owner(holder):
    return actions.owner_ref(holder.get("kind"), holder.get("id"), holder.get("scope"))


def _start_task_action(ctx, path, task, operation, holder, inputs, steps, targets=None):
    inputs = dict(inputs or {})
    commit_plan = inputs.pop("__commit_plan", None)
    action = actions.new_action(
        operation,
        _owner(holder),
        int(task.get("revision", 0)),
        inputs,
        steps=steps,
        head_before=actions.head_of(ctx.root),
        targets=targets or [{"kind": "task", "id": task.get("id")}],
    )
    task = dict(task)
    if isinstance(commit_plan, dict):
        commit_plan = dict(commit_plan)
        commit_plan["action_id"] = action.get("id")
        action["state"] = "applying"
        if operation == "spec.update":
            _set_spec_pending_operation(task, action, commit_plan)
        else:
            _set_pending_operation(task, operation, action, commit_plan)
    task["action"] = action
    task = save_task(ctx.root, path, task)
    return task, action


def _finish_task_action(ctx, path, task, operation, holder, inputs, action, evidence_refs=None):
    action = actions.complete(action, summary=operation)
    task = dict(task)
    task["action"] = action
    task["write_mark"] = {"action_id": action.get("id")}
    save_task(ctx.root, path, task)
    return task


def _task_run_id(ctx, task, task_id):
    """The in-flight run this task belongs to, if any.

    Ordinary tasks have no run. Instance tasks carry `run_id`; controlled rework R
    does not, so also check the run bindings/active runs by `_task_in_run`.
    This is an instance-order fact, not a session permission.
    """
    from . import runs as runs_mod

    run_id = task.get("run_id")
    if run_id:
        return str(run_id)
    object_ref = session_mod.object_ref(ctx.key()) or {}
    if object_ref.get("kind") == "run":
        candidate = str(object_ref.get("id"))
        run = runs_mod.load_run(ctx.root, candidate)
        if isinstance(run, dict) and _task_in_run(task, task_id, candidate, run, ctx.root):
            return candidate
    import os as _os
    for run, path in runs_mod.iter_runs(ctx.root):
        if not isinstance(run, dict) or run.get("terminal") is not None:
            continue
        candidate = str(run.get("id") or _os.path.basename(path)[:-5])
        if _task_in_run(task, task_id, candidate, run, ctx.root):
            return candidate
    return None


def _resume_allowed(root, task, resume):
    """这次写入口是否是**已有授权的未完成副作用续做**（不是重新获得普通业务写入资格）。

    只认调用方显式声明的操作类型（`resume`）：任务记录里的动作就是那次操作，且它
    要么还没 `done`，要么对象已归档、记录组还没闭合。别的命令拿不到这个放行——
    例如游标移到继任者之后，只有 `task-abandon` 能补旧任务的记录组，`task-start`
    仍然会被 `_task_focused` 拒绝（0.0.77 复现的 G02）。
    """
    if not resume:
        return False
    action = task.get("action") if isinstance(task.get("action"), dict) else {}
    kind = action.get("kind")
    # 外层操作意图的唯一权威快照在 pending_operation（普通动作可能覆盖 task.action）；
    # 已归档且只剩记录组待提交由下方 settlement_facts 分支放行。
    pending = _pending_operation(task)
    if pending is not None and pending.get("operation") in resume:
        return True
    if kind in resume and action.get("state") != "done":
        return True
    if (task.get("status") == "archived" or task.get("terminal")) and kind in resume:
        return True
    if task.get("status") == "archived":
        try:
            settlement = settlement_facts(root, task)
        except Exception:      # noqa: BLE001 — 读不出事实时不放行（fail-closed）
            return False
        if settlement.get("pending_record"):
            # `resume.operation` 用命令名（task-abandon / archive），动作用 kind
            # （task.abandon / task.archive）：两者是同一操作的两种写法。
            operation = (settlement.get("resume") or {}).get("operation")
            kind_of = {"task-abandon": "task.abandon", "archive": "task.archive",
                       "task-replace": "task.replace"}
            return (kind_of.get(operation, operation) in resume
                    or operation in resume)
    return False


def write_scope(ctx, task_id, resume=None):
    """Task write entrance: return `("task", None)` or `("run", run_id)`.

    Binding is a default pointer, **not a write permission**. Ordinary tasks are
    writable by any session that names them; the record lock serializes concurrent
    writes. Instance tasks/rework still check the run's state and cursor, because
    that is execution order, not session ownership.

    `resume` 是调用方声明的"我在续做哪个已有授权的未完成操作"（`task.abandon` /
    `task.archive` / `task.replace`）。它只放行该操作自己的剩余副作用，不把对象重新
    变成可普通写入的任务：实例结案冻结、游标归属等门禁仍然生效（见 `_resume_allowed`）。
    """
    from . import runs as runs_mod

    # 2026-12-10：平台在册自 S1b 起就不是写前置（`check_platforms` 恒返回 None），
    # 这里的 `if code:` 分支不可达——删除，保留单一门禁（对象/实例归属/冻结）。
    task = load_task(ctx.root, task_id)
    if not isinstance(task, dict):
        raise TaskError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    task_eligibility = eligibility.task_record(task)
    if not task_eligibility["schema_current"]:
        _require_current_task_schema(task, task_id)
    if task_eligibility["frozen"]:
        if not _resume_allowed(ctx.root, task, resume):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "task is archived or terminal; record writes are frozen",
                             "task": task_id, "status": task.get("status"),
                             "terminal": task.get("terminal"),
                             "exits": ["只读查看：status --task <id> / inspect",
                                       "补未完成归档记录走 `archive`/`task-abandon` 的专用恢复入口"]},
                            next_="对象已结束：记录只读；补归档记录走原操作的恢复入口，不再追加新记录")
    run_id = task.get("run_id")
    if not run_id and callable(getattr(ctx, "key", None)):
        run_id = _task_run_id(ctx, task, task_id)
    if not run_id:
        return "task", None
    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise TaskError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    if not eligibility.run_record(run)["schema_current"]:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "unsupported run schema_version",
            "run": run_id, "record_schema": run.get("schema_version"),
            "current_schema": eligibility.RUN_SCHEMA_VERSION,
            "exits": ["旧 schema 实例不提供兼容或迁移；由人核对后重建当前 schema 实例"]})
    if not _task_in_run(task, task_id, run_id, run, ctx.root):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "task does not belong to the run",
                         "run": run_id, "requested": task_id,
                         "task_run_id": task.get("run_id")},
                        next_="实例内只推进本实例生成的任务或它登记的受控返工")
    # 实例异常终止时人选择“保留任务”：run terminate 在任务上写 independent_resume。
    # 该任务不再受已终止实例的 closing/terminal/cursor 约束，由任务轴独立推进。
    if isinstance(task.get("independent_resume"), dict) and run.get("terminal"):
        return "task", None
    if _resume_allowed(ctx.root, task, resume):
        return "run", run_id
    _closing_mode = (run.get("closing") or {}).get("mode")
    if _closing_mode:
        _resume = "run terminate" if _closing_mode == "abnormal" else "run finish"
        raise TaskError("WF_ACTION_INCOMPLETE",
                        {"reason": "instance is being closed; its task writes are frozen",
                         "run": run_id, "task": task_id, "closing_mode": _closing_mode,
                         "resume": _resume},
                        next_=f"实例正在结案：用 `{_resume}` 续做结案，不再写它的任务")
    if run.get("paused"):
        raise TaskError("WF_ACTION_INCOMPLETE",
                        {"reason": "instance is paused; its task writes are frozen",
                         "run": run_id, "task": task_id,
                         "paused_reason": run.get("paused_reason")},
                        next_="先 run resume 解除实例暂停（只解除实例暂停、保留任务暂停是人的选择）")
    if run.get("terminal"):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "run already ended", "run": run_id,
                         "terminal": run.get("terminal")},
                        next_="实例已结束：按异常/正常终态的出口处置，不再推进其任务")
    cursor = run.get("cursor") or {}
    if not _task_focused(run, cursor, task_id, ctx.root):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "instance cursor is not on this task",
                         "cursor": cursor, "task": task_id,
                         "resume_target": _rework_resume_target(run, cursor),
                         "resume_allowed": _rework_resume_allowed(run, cursor, task_id, ctx.root)},
                        next_="只推进游标所指的任务；返工任务 R 归档后才能回到原任务 T")
    return "run", run_id


def _recheck_instance_state(ctx, task_id, *, allow_cursor=False, allow_archived=False,
                            allow_closing=False, stage="lock", run_id=None):
    """长操作（锁外验证/提交）回锁后重核实例暂停/终态/游标与结案冻结。

    与 `write_scope` 的 resume 放行分开：resume 只说明"这是已授权未完成操作的剩余
    副作用"，不表示实例在操作期间被暂停/终止后仍可继续写。调用方在释放对象锁执行
    锁外工作后、回锁继续写记录前调用；任务已归档且只剩记录后置时可用 allow_archived。
    """
    from . import runs as runs_mod

    task = load_task(ctx.root, task_id)
    if not isinstance(task, dict):
        raise TaskError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
    if (task.get("status") == "archived" or task.get("terminal")) and allow_archived:
        return task
    run_id = run_id or task.get("run_id")
    if not run_id and callable(getattr(ctx, "key", None)):
        run_id = _task_run_id(ctx, task, task_id)
    if not run_id:
        return task
    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise TaskError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    if isinstance(task.get("independent_resume"), dict) and run.get("terminal"):
        return task
    closing_mode = (run.get("closing") or {}).get("mode")
    if closing_mode and not allow_closing:
        raise TaskError("WF_ACTION_INCOMPLETE", {
            "reason": "instance is being closed during operation",
            "run": run_id, "task": task_id, "closing_mode": closing_mode,
            "stage": stage,
        }, next_=("实例正在结案：用 `run terminate`/`run finish` 续做结案；"
                  "当前操作保持待恢复，不继续写其任务"))
    # 已确认的异常终止计划负责的是收尾后置；实例暂停约束继续开发，不阻断同一
    # 终止计划已经授权的提交/归档责任。普通任务写与正常结案仍按暂停拒绝。
    if run.get("paused") and not (allow_closing and closing_mode == "abnormal"):
        raise TaskError("WF_ACTION_INCOMPLETE", {
            "reason": "instance was paused while operation was running",
            "run": run_id, "task": task_id, "paused_reason": run.get("paused_reason"),
            "stage": stage,
        }, next_=("先 `run resume` 解除实例暂停，再按当前状态重入原操作"
                  "（已落地部分不重复）"))
    if run.get("terminal"):
        raise TaskError("WF_BINDING_MISMATCH", {
            "reason": "run already ended during operation",
            "run": run_id, "terminal": run.get("terminal"), "task": task_id,
            "stage": stage,
        }, next_="实例已结束：按终态出口处置，不再写它的任务")
    if not allow_cursor:
        cursor = run.get("cursor") or {}
        if not _task_focused(run, cursor, task_id, ctx.root):
            raise TaskError("WF_BINDING_MISMATCH", {
                "reason": "instance cursor moved during operation",
                "cursor": cursor, "task": task_id, "stage": stage,
                "resume_target": _rework_resume_target(run, cursor),
            }, next_="游标已不在本任务：按当前游标对象推进，不拿旧快照继续写")
    return task


def _recheck_dynamic_scope(ctx, task, task_id, *, resume=None, allow_closing=False):
    """锁内用已重读的任务记录重核实例动态资格（暂停/终态/游标/结案冻结）。

    不重新从磁盘加载任务（调用方刚重读过并已核自身字段）；只核运行态变化。
    无实例归属或单元夹具任务时是空操作。
    """
    from . import runs as runs_mod

    if not isinstance(task, dict):
        return
    if task.get("status") == "archived" or task.get("terminal"):
        return
    run_id = task.get("run_id")
    if not run_id and callable(getattr(ctx, "key", None)):
        run_id = _task_run_id(ctx, task, task_id)
    if not run_id:
        return
    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise TaskError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing", "run": run_id})
    if not _task_in_run(task, task_id, run_id, run, ctx.root):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "task does not belong to the run",
                         "run": run_id, "requested": task_id,
                         "task_run_id": task.get("run_id")},
                        next_="实例内只推进本实例生成的任务或它登记的受控返工")
    if isinstance(task.get("independent_resume"), dict) and run.get("terminal"):
        return
    allow_cursor = bool(resume and _resume_allowed(ctx.root, task, resume))
    closing_mode = (run.get("closing") or {}).get("mode")
    if closing_mode and not allow_closing:
        _resume = "run terminate" if closing_mode == "abnormal" else "run finish"
        raise TaskError("WF_ACTION_INCOMPLETE",
                        {"reason": "instance is being closed; its task writes are frozen",
                         "run": run_id, "task": task_id, "closing_mode": closing_mode,
                         "resume": _resume},
                        next_=f"实例正在结案：用 `{_resume}` 续做结案，不再写它的任务")
    if run.get("paused"):
        raise TaskError("WF_ACTION_INCOMPLETE",
                        {"reason": "instance is paused; its task writes are frozen",
                         "run": run_id, "task": task_id,
                         "paused_reason": run.get("paused_reason")},
                        next_="先 run resume 解除实例暂停（只解除实例暂停、保留任务暂停是人的选择）")
    if run.get("terminal"):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "run already ended", "run": run_id,
                         "terminal": run.get("terminal")},
                        next_="实例已结束：按异常/正常终态的出口处置，不再推进其任务")
    cursor = run.get("cursor") or {}
    if not allow_cursor and not _task_focused(run, cursor, task_id, ctx.root):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "instance cursor is not on this task",
                         "cursor": cursor, "task": task_id,
                         "resume_target": _rework_resume_target(run, cursor),
                         "resume_allowed": _rework_resume_allowed(run, cursor, task_id, ctx.root)},
                        next_="只推进游标所指的任务；返工任务 R 归档后才能回到原任务 T")


def _rework_resume_allowed(run, cursor, task_id, root):
    """游标停在 R 上时，T 是否允许被写：只有 **R 已归档**（登记事实）才允许改 T。"""
    if _rework_resume_target(run, cursor) != task_id:
        return False
    for entry in (run.get("sequence_changes") or []):
        if isinstance(entry, dict) and entry.get("resume_task") == task_id:
            return _rework_archived(root, entry)
    return False


def _task_focused(run, cursor, task_id, root):
    """写入口的聚焦判据：游标所指任务，或放行中的返工恢复目标。"""
    if (cursor or {}).get("task_id") == task_id:
        return True
    return _rework_resume_allowed(run, cursor, task_id, root)


def _task_in_run(task, task_id, run_id, run, root):
    """该任务是否可在**这个实例**的写入范围内写（唯一判据）。

    三种来源，各自按**已落盘事实**判：
    ① 实例为步骤生成的任务（`task.run_id == run_id`）；
    ② 该实例登记的**受控返工** R（`sequence_changes[].task_id`）——R 仍是独立任务
       （不写 `run_id`），可写是因为机制已把游标按登记移交给它；
    ③ R 的恢复目标 T（`resume_task`）——只在 **R 已归档**后可写：R 还没归档时 T 的
       挂起不该被改动，否则"返工未完成就先改回原任务"会绕过返工本身（八轮审查 b-1）。
    """
    if task.get("run_id") == run_id:
        return True
    for entry in (run.get("sequence_changes") or []):
        if not isinstance(entry, dict):
            continue
        if task_id == entry.get("task_id"):
            return True
        if task_id == entry.get("resume_task") and _rework_archived(root, entry):
            return True
    return False


def _rework_archived(root, entry):
    """登记的返工 R 是否已归档（按记录事实，不看缓存）。"""
    rework_id = entry.get("task_id")
    if not rework_id:
        return False
    record = load_task(root, rework_id)
    return isinstance(record, dict) and record.get("status") == "archived"


def _rework_resume_target(run, cursor):
    """游标停在受控返工 R 上时登记的原任务 T（`sequence_changes` 是唯一事实来源）。"""
    current = (cursor or {}).get("task_id")
    for entry in (run.get("sequence_changes") or []):
        if isinstance(entry, dict) and entry.get("task_id") == current:
            return entry.get("resume_task")
    return None


def action_holder(ctx):
    """取动作来源视图（**纯诊断**，不做任何门禁）。

    `writer.json` 的写权状态机已退役；实际写入门禁只在 `write_scope`（并有正反例断言）。
    本函数只回答"本次动作以谁的身份记录"，供 action 的 owner 使用；返回合成视图，
    不阻断任何写入。
    """
    return ctx.require_held()


def _load_or_fail(ctx, task_id):
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {
            "reason": "this command requires an explicit --task <id>",
            "exits": ["用 `wf status` 列活动任务，取 id 后带 `--task <id>` 重跑",
                      "新对象用 `wf task-new ...` 创建，回显会给出 id"]})
    task = load_task(ctx.root, task_id)
    if task is None:
        # "不存在"和"已占用"是相反事实：这里的码必须是 WF_TARGET_MISSING
        # （2026-12-08 盲审 P4：同一事实在不同路径给过两个码，AI 会去做改名/核对目录这类
        #  与真实原因无关的恢复动作）。
        raise TaskError("WF_TARGET_MISSING", {
            "reason": "task not found",
            "task": task_id,
            "exits": ["核对 id：`wf status` 列出活动任务，`wf ready` 列出可接续对象",
                      "目录名带 slug（`<id>-<slug>`），命令要的是 task.json 里的 id"],
        })
    return task


def _prd_text(root, task):
    return read_prd(root, task) or ""




# --------------------------------------------------------------------------
# 命令：task-new
# --------------------------------------------------------------------------


# 创建意图的侧车键不再按请求派生：裸调用（未给 --request-id）在中断后重试时无法重建同一个
# 随机摘要，按摘要做键会让"重试"永远看不到自己的未结案意图（写出第二份任务）。
# 意图与幂等判重因此分开：**显式 --request-id** 按请求摘要幂等（任务记录的
# `creation.request_digest` 扫描），**未结案意图**按固定会话键 `task-create` 续做。
CREATE_SESSION_KEY = "task-create"


def _task_request_digest(kind, title, template, request_id):
    return records.H("wf-task-create-v1", {
        "kind": kind, "title": title, "template": template, "request_id": request_id})


def _clear_create_intent(ctx, key, request_digest):
    """清掉**本次请求**的未结案意图；`request_digest=None` 表示只清没有请求身份的旧意图。"""
    pending = _pending_create_intent(ctx, key)
    if pending is None:
        return
    pending_digest = ((pending.get("inputs") or {}).get("request_digest") or None)
    if pending_digest == request_digest:
        session_mod.clear_pending_action(ctx.root, key)


def _lookalike_titles(ctx, kind, title):
    """同名同 kind 的在途任务（只读活动区；归档区的坏记录不参与，也不因它失败）。"""
    found = []
    for _path, other in iter_tasks(ctx.root, include_archived=False):
        if not isinstance(other, dict) or not eligibility.task_record(other)["recommendable"]:
            continue
        if other.get("kind") == kind and other.get("title") == title:
            found.append(other.get("id"))
    return found


def cmd_task_new(ctx, args):
    """首次创建：显式请求幂等 + 未结案意图续做，原子发布任务目录；不写共享绑定。

    2026-12-07 收敛：此前 task-new 以固定 `project` 键读/写 pending 意图与绑定，
    两个聊天建不同任务时会互相续做/互相挡住归档。现在：
    - **显式 `--request-id`** 才有"同一请求"身份（按任务记录的 `creation.request_digest` 幂等）；
    - 裸调用不按标题判重（两个会话各修不同模块、恰好同名很常见），只回显 `same_title_in_flight`；
      创建成功后重跑同一条命令仍**新建第二个任务**（那是人的新请求）；
    - 未结案意图按**请求内容身份**（kind/title/template/request-id）分键：中断后用同一命令重试
      会找到原意图并按原任务 id 续做，不会写出第二份任务；不同请求的意图互不覆盖；
    - 创建成功不写任何共享绑定；对象由后续命令的显式 `--task` 给出。
    """
    from . import cli, lock

    kind = args.value("--kind") or "ordinary"
    title = args.value("--title")
    # --template 缺省取发行模板目录（唯一常规合法值；自举任务发布也用同一目录）——
    # 固定不变的事实不由调用者每次转录（F5，2026-11-29 盲审）。显式传值仍接受（可指向
    # 自定义模板目录），prd.md 缺失由 _publish_task_tree 按同一判据拒绝。
    template = args.value("--template") or join(ctx.root, ".wf/templates/task")
    request_id = (args.value("--request-id") or "").strip() or None
    if kind not in ("ordinary", "initialize", "bootstrap"):
        raise TaskError("WF_USAGE_INVALID", {"reason": "--kind must be ordinary|initialize|bootstrap"})
    if not title:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-new requires --title"})
    request_digest = _task_request_digest(kind, title, template, request_id)
    # 意图键按**请求内容身份**分（R13，2026-12-12）：此前的裸调用用"本次将建的对象 id"作键，
    # 中断后重试会得到新 id ⇒ 找不到原意图 ⇒ 建出第二份任务（`create_dir` 已完成、`write_record`
    # 未落的情况）。内容身份让同一条命令重试必然命中同一意图并续做同一任务；不同请求（不同
    # kind/title/template/request-id）天然分键，互不覆盖。
    # 幂等边界不变：**只有显式 `--request-id`** 才扫任务记录做"同一请求已创建过"的幂等；
    # 裸调用在创建成功（意图已清）后重跑仍是新请求、新建任务。
    key = f"{CREATE_SESSION_KEY}:{request_digest[:16]}"
    # 普通任务按请求键串行（同请求幂等只作用于同一键）；initialize/bootstrap 另取
    # 项目级创建锁 `task-init`，保证同一时间只有一份在途自举任务，不阻塞普通创建。
    creation_scopes = [f"create:{key}"]
    if kind in ("initialize", "bootstrap"):
        creation_scopes.append("task-init")
    with lock.acquire(ctx.root, holder_hint="task-new", scopes=creation_scopes):
        # 同一显式请求已创建过：幂等返回已有任务，不产生第二个。
        if request_id:
            for _path, other in iter_tasks(ctx.root):
                if not isinstance(other, dict) or not eligibility.task_record(other)["recommendable"]:
                    continue
                if ((other.get("creation") or {}).get("request_digest")) == request_digest:
                    _clear_create_intent(ctx, key, request_digest)
                    # 幂等返回已有对象：不新建、不消费配置默认值；新任务创建/续做才核有效配置。
                    return _task_new_result(ctx, other, resumed=True)
        # 续做对显式请求与裸调用都生效：两者都用内容身份键，重试命中同一意图即续做同一任务。
        # （2026-12-08 盲审 P7 的"两会话互相覆盖"由内容分键消除：不同请求不在同一个键上。）
        pending = _pending_create_intent(ctx, key)
        if pending is not None:
            fixed = _intent_targets(pending)
            same_request = (
                fixed.get("title") == title
                and fixed.get("task-kind") == kind
                and fixed.get("template") == template
                and ((pending.get("inputs") or {}).get("request_digest") or None) == request_digest)
            if same_request:
                # 普通任务续做未完成创建仍须复核有效配置；自举任务续做自身不能按
                # "在途自举"与自身冲突（创建目录与记录可能在意图结案前已发布）。
                if kind == "ordinary":
                    task_creation_prerequisite(ctx.root, kind)
                return _resume_task_create(ctx, key, pending)
            # 同一显式键上的另一请求：它自己的意图由它自己的请求摘要决定是否续做。
            _clear_create_intent(ctx, key, None)
        # 自举前置在**创建时**就核（唯一实现；实例生成子任务走同一判定）：
        # 否则批准后开工才被拦，已建成的对象不可开工（回归：创建时未拦会让批准后无法开工）。
        task_creation_prerequisite(ctx.root, kind)

        task = new_task_record(kind, title)
        task["creation"] = {"request_digest": request_digest, "request_id": request_id,
                            "at": records.now_str()}
        task_id = task["id"]
        directory = join(ctx.root, f"{TASKS_REL}/{dir_name(task_id, title)}")
        staging = join(ctx.root, f"{TASKS_REL}/.staging-{task_id}")
        if os.path.exists(directory) or os.path.exists(staging):
            raise cli.CliError("WF_TARGET_COLLISION",
                               {"path": directory if os.path.exists(directory) else staging})
        lookalikes = _lookalike_titles(ctx, kind, title)
        inputs = {"task": task_id, "kind": kind, "title": title, "template": template,
                  "request_id": request_id, "request_digest": request_digest}
        steps = list(CREATION_STEPS)
        action = actions.new_action("task.create", _owner({"kind": "session", "id": key, "scope": None}),
                                    0, inputs,
                                    steps=steps, head_before=actions.head_of(ctx.root),
                                    targets=[{"kind": "task", "id": task_id},
                                             {"kind": "template", "id": template},
                                             {"kind": "title", "id": title},
                                             {"kind": "task-kind", "id": kind}])
        session_mod.save_pending_action(ctx.root, key, action)
        # 逐步推进：每一步都做真实后置断言，缺什么补什么（幂等重放，不整段跳过）。
        action = _run_creation_steps(ctx, key, action)
        # 结案：步骤后置全部核过才允许 done；证据只留任务目录（不再写绑定路径）。
        _finish_intent(ctx, key, action, "task.create",
                       [os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/")])
    return _task_new_result(ctx, load_task(ctx.root, task_id) or task, resumed=False,
                            lookalikes=lookalikes)


def _task_new_result(ctx, task, *, resumed, lookalikes=None):
    """task-new 的统一回显；`facts.object` 只作提示，不写文件、不参与判定。"""
    task_id = task.get("id")
    directory = task_dir(ctx.root, task_id)
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
        next_=("起草 PRD 机读块，然后由人批准规划（task-approve）"
               + ("；**自举任务的固定产物**要把这三条路径写进 `touch_paths`："
                  ".wf/spec/index.md、.wf/spec/pre-dev-checklist.md、.wf/spec/quality-checklist.md"
                  "（另加 .wf/baseline.md 与 .wf/project-config.json）"
                  if task.get("kind") in ("initialize", "bootstrap") else "")),
        facts={
            "task_id": task_id,
            "directory": (os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/")
                          if directory else None),
            "kind": task.get("kind"),
            "object": {"kind": "task", "id": task_id},
            "template_files": (sorted(os.listdir(directory))
                               if directory and os.path.isdir(directory) else []),
            "resumed": bool(resumed),
            **({"same_title_in_flight": lookalikes} if lookalikes else {}),
        },
        # 同名在途要**可见**：只放 facts 时文本模式看不到，AI 重跑一次 task-new 就会
        # 多出一个对象（2026-12-08 盲走实测），随后还得 abandon 收场。
        warnings=([f"已有同名在途任务 {', '.join(lookalikes)}；若不是要建第二个对象，"
                   f"直接带 `--task <id>` 用那个，别重复 task-new"] if lookalikes else None),
    )


def _pending_create_intent(ctx, key):
    """侧车上未结案的 task.create 意图（按对象/请求键）→ 返回动作，否则 None。

    2026-12-05（写权降级批 1）：意图从共享 `writer.json` 迁到对象/请求键侧车。这些意图按定义
    就是该对象/请求键的（目标固定、按同 key 续做），放在共享记录里只会逼出避让逻辑
    （`_skip_writer_write`）与漏守卫（run create 覆盖他人 action）。
    """
    action = session_mod.load_pending_action(ctx.root, key)
    if not isinstance(action, dict) or action.get("kind") != "task.create":
        return None
    return None if action.get("state") == "done" else action


def _publish_task_tree(ctx, directory, staging, template, task):
    """把模板产物与记录一次发布到位：先写临时目录，再 rename。"""
    files = sorted(os.listdir(template)) if os.path.isdir(template) else []
    copied = []
    # staging 是本意图的临时目录：进程在发布前退出会留下它，重入按同一 id 重建。
    # 所有调用方都在写权锁内，且 staging 名按目标 id 唯一，清理不会撞上并发发布。
    if os.path.exists(staging):
        shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=False)
    try:
        for name in files:
            if not name.endswith(".md"):
                continue
            with open(os.path.join(template, name), "r", encoding="utf-8") as handle:
                text = handle.read()
            with open(os.path.join(staging, name), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            copied.append(name)
        if "prd.md" not in copied:
            raise TaskError("WF_TEMPLATE_INCOMPLETE",
                            {"template": template, "reason": "prd.md template missing"})
        save_task(ctx.root, staging, task)
        os.rename(staging, directory)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _advance_intent_steps(ctx, key, action, step_ids):
    """把已完成的步骤标 done 并写回侧车（每步都落盘，中断可续）。"""
    action = dict(action)
    steps = [dict(item) if isinstance(item, dict) else {"id": item, "state": "pending"}
             for item in action.get("steps") or []]
    for step in steps:
        if step.get("id") in step_ids:
            step["state"] = "done"
    action["steps"] = steps
    session_mod.save_pending_action(ctx.root, key, action)
    return action


def _finish_intent(ctx, key, action, operation, evidence_refs):
    """父动作结案：核后置后写回侧车。

    后置按**当前协议**的步骤集核，不按动作里存的历史步骤集——协议去掉某步后，
    在途意图不该被一个已不存在的步骤永远卡住。
    """
    action = dict(action)
    if operation != "task.create":
        raise TaskError("WF_USAGE_INVALID", {
            "reason": f"_finish_intent only supports task.create, not {operation}"})
    protocol = CREATION_STEPS
    done_ids = {item.get("id") for item in action.get("steps") or []
                if isinstance(item, dict) and item.get("state") == "done"}
    pending = [step for step in protocol if step not in done_ids]
    if pending:
        raise TaskError("WF_PERSISTENCE_FAILED",
                        {"reason": "action steps unfinished", "pending": pending},
                        next_="重入以续做未完步骤")
    if operation == "task.create":
        # 步骤字段只是游标：结案前必须回到真实后置（手工标 done 不能代替产物）
        targets = _intent_targets(action)
        task_id = targets.get("task")
        stale = [step for step in protocol
                 if not _step_postcondition(ctx, key, task_id, step, action)]
        if stale:
            raise TaskError("WF_PERSISTENCE_FAILED",
                            {"reason": "step postcondition missing at completion", "steps": stale,
                             "task": task_id},
                            next_="重入以重建缺失后置；不据步骤字段判完成")
    done = actions.complete(action, summary=operation)
    session_mod.save_pending_action(ctx.root, key, done)
    return done


def _intent_targets(action):
    """意图里固定的目标（task / template / title / task-kind）。"""
    return {item.get("kind"): item.get("id") for item in action.get("targets") or []
            if isinstance(item, dict) and item.get("kind")}


def _step_postcondition(ctx, key, task_id, step, action):
    """某一步的真实后置是否成立（不看步骤字段，看文件/记录）。

    创建没有 bind 步骤：绑定已退役，对象由命令行显式给出，不能成为
    创建的前置或后置。
    """
    directory = task_dir(ctx.root, task_id)
    if step == "create_dir":
        return bool(directory and os.path.isdir(directory))
    if step == "write_record":
        return bool(directory and os.path.isfile(os.path.join(directory, "task.json")))
    return False


def _ensure_creation_step(ctx, key, action, step, task_id):
    """把某一步做到位（幂等）：已成立就跳过，否则执行该步的真实写入。"""
    if _step_postcondition(ctx, key, task_id, step, action):
        return action
    directory = task_dir(ctx.root, task_id)
    if step in ("create_dir", "write_record"):
        fixed = _intent_targets(action)
        inputs = action.get("inputs") or {}
        task = load_task(ctx.root, task_id) or new_task_record(
            fixed.get("task-kind") or "ordinary", fixed.get("title") or task_id)
        task["id"] = task_id
        # 请求身份随记录发布：显式请求的幂等重试靠 `creation.request_digest` 找回同一任务。
        task["creation"] = {"request_digest": inputs.get("request_digest"),
                            "request_id": inputs.get("request_id"),
                            "at": (task.get("creation") or {}).get("at") or records.now_str()}
        template = fixed.get("template")
        final = directory or join(ctx.root, f"{TASKS_REL}/{dir_name(task_id, task.get('title') or '')}")
        staging = join(ctx.root, f"{TASKS_REL}/.staging-{task_id}")
        if not os.path.isdir(final):
            if not template or not os.path.isdir(template):
                raise TaskError("WF_PERSISTENCE_FAILED",
                                {"reason": "template missing during resume", "template": template},
                                next_="按原意图补齐模板路径后重入")
            shutil.rmtree(staging, ignore_errors=True)
            _publish_task_tree(ctx, final, staging, template, task)
        elif not os.path.isfile(os.path.join(final, "task.json")):
            save_task(ctx.root, final, task)
    return action


CREATION_STEPS = ("create_dir", "write_record")


def _run_creation_steps(ctx, key, action):
    """按固定顺序逐个推进 task.create 的步骤；每步以真实后置为准。

    创建只剩"建目录 + 写记录"两步：发布用 staging → rename 原子完成；中断后按同一请求
    身份重入，缺失的后置补齐。绑定不在创建路径里；对象由后续命令显式给出。
    """
    task_id = _intent_targets(action).get("task")
    if not task_id:
        raise TaskError("WF_RECORD_INVALID", {"reason": "task.create intent lacks a task target"})
    for step in CREATION_STEPS:
        action = _ensure_creation_step(ctx, key, action, step, task_id)
        if not _step_postcondition(ctx, key, task_id, step, action):
            raise TaskError("WF_PERSISTENCE_FAILED",
                            {"reason": "step postcondition not satisfied", "step": step,
                             "task": task_id},
                            next_="修复可写性/产物后重入续做该步骤")
        action = _advance_intent_steps(ctx, key, action, [step])
    return action


def _resume_task_create(ctx, key, action):
    """按原意图续做 task.create：目标取自意图，不按当前参数重建。"""
    targets = _intent_targets(action)
    task_id = targets.get("task")
    if not task_id:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "task.create intent lacks a task target", "targets": targets},
                        next_="按受控恢复重建意图；不猜测任务标识")
    action = _run_creation_steps(ctx, key, action)
    directory = task_dir(ctx.root, task_id)
    task = load_task(ctx.root, task_id)
    if not isinstance(task, dict):
        # 意图说"已创建"、记录却读不出来：不得用空对象伪造一个创建成功的结果。
        raise TaskError("WF_HISTORY_UNRESOLVED",
                        {"reason": "task.create intent completed but the task record is missing",
                         "task": task_id, "directory": directory,
                         "exits": ["按 `inspect` 核对任务目录与历史",
                                   "记录确实丢失时由人确认后重新创建；不要伪造记录"]})
    task_eligibility = eligibility.task_record(task)
    if not task_eligibility["schema_current"]:
        _require_current_task_schema(task, task_id)
    if task_eligibility["frozen"]:
        raise TaskError("WF_BINDING_MISMATCH", {
            "reason": "created task is already archived or terminal; creation resume is frozen",
            "task": task_id, "status": task.get("status"),
            "terminal": task.get("terminal")})
    _finish_intent(ctx, key, action, "task.create",
                   [os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/")])
    return _task_new_result(ctx, task, resumed=True)


def acceptance_change(previous_plan, block):
    """条件③的变化事实（唯一实现）：按**摘要**判，完整呈现三类可算变化。

    - `acceptance_changed`：验收条目正文变了（同一 id 也算）；
    - `verifications_changed`：验证定义（argv/cwd/input_refs/required/consume_at）变了；
    - `structural`：验收 id 集合或同一 id 的 `verification_ids` 映射变了——只有它能机械
      证明**承诺形态**变了（条件③按复杂）。

    另两类只说明"检测到了变化"：改命令可能只是纠错，改措辞可能只是排版，反之也可能 weakening
    检查——由 AI 判断、人在同一份批准决定里确认（设计稿 §4.6、§4.3 条件③）。三项都参与比较：
    只改验证命令时不能因为验收正文没变就提前返回（2026-12-07 复核）。首次批准没有上一版时
    返回 None，由调用方按路径面（`ACCEPTANCE_SURFACE`）判（六轮复核 a.4）。
    """
    previous = previous_plan or {}
    previous_digest = previous.get("acceptance_digest")
    if previous_digest is None:
        return None
    entries = (block or {}).get("acceptance") or []
    current_digest = fingerprint.acceptance_digest(entries)
    verifications_same = (fingerprint.verifications_digest(previous.get("verifications") or [])
                          == fingerprint.verifications_digest((block or {}).get("verifications") or []))
    if previous_digest == current_digest and verifications_same:
        return None
    previous_ids = list(previous.get("acceptance_ids") or [])
    current_ids = [item.get("id") for item in entries
                   if isinstance(item, dict) and item.get("id")]
    previous_entries = {item.get("id"): item for item in (previous.get("acceptance") or [])
                        if isinstance(item, dict) and item.get("id")}
    current_entries = {item.get("id"): item for item in entries
                       if isinstance(item, dict) and item.get("id")}
    same_ids = sorted(map(str, previous_ids)) == sorted(map(str, current_ids))
    refs_same = same_ids and all(
        sorted(map(str, (previous_entries.get(key) or {}).get("verification_ids") or []))
        == sorted(map(str, entry.get("verification_ids") or []))
        for key, entry in current_entries.items())
    return {"previous_ids": previous_ids, "current_ids": current_ids,
            "previous_digest": previous_digest, "current_digest": current_digest,
            "acceptance_changed": previous_digest != current_digest,
            "verifications_changed": not verifications_same,
            "structural": not (same_ids and refs_same)}


def _complexity_proposal(ctx, task, block, extra_conditions=None):
    """汇总四项条件后给出提议：`true`/`unknown` 提出 complex，`hint` 只做提示
    （机制稿 §1.3、设计稿 §4.3）。

    2026-11-07：②③④ 从"调用方自报"改为**事实核对**——只有证据不可读时才落到 unknown，
    且 unknown 同样按复杂处理（宁高不低）。调用方仍可补声明（`contract_changes`、
    `acceptance_changed`），但不能用"不传"来关掉检查。

    2026-12-11：`prefix-unexcluded` 从 true 降为 `hint`——宽 glob 不能证不相交不等于
    实际触碰治理面；`witnessed` 与实际契约/门禁变化仍按复杂。

    2026-12-07：条件③④ 的"可算变化"（具体路径条数、验收措辞差异）只作 `hint`——它们说明
    "检测到了变化"，不证明"承诺变了"；是否按复杂处理由 AI 判断、并在同一份批准决定里由人
    确认（设计稿 §0.1 判据句、§4.3 条件③④）。提示随草稿与批准 facts 呈现并记入
    `plan.complexity_hints`，不构成降级理由，也不设人签降级门。
    """
    reasons, hints = [], []
    touch_paths = block.get("touch_paths") or []

    def record(condition, value, fact):
        if value not in ("true", "unknown", "hint"):
            return
        entry = dict(fact) if isinstance(fact, dict) else {}
        entry["condition"] = condition
        entry["value"] = value
        (hints if value == "hint" else reasons).append(entry)

    # 2026-11-07 人裁：initialize/bootstrap 豁免机械条件——它要**创建**基线/配置/spec，
    # 拿"还不存在的基线"去判①③④ 只会让每个新项目的第一步必然复杂。
    # ①在基线缺失导致的 unknown 不算事实（bootstrap 场景不适用），③整条不参与；
    # ②（契约面）仍参与：它不依赖基线。
    bootstrap = (task.get("kind") in ("initialize", "bootstrap"))
    value, fact = scope.governance_condition(ctx.root, touch_paths)
    if bootstrap:
        # initialize/bootstrap 的任务就是创建/接管基线、配置与 spec：拿它自己刚写的治理面
        # 反判"触碰治理面"会让每个接入任务在 replan 后必成 complex（自指）。
        value, fact = "false", {"fact": "bootstrap-not-applicable", "detail": fact.get("problems")}
    if value == "unknown" and fact.get("fact") == "governance-unavailable":
        # 证据不可读 ≠ 触碰治理面：根因是基线块缺失/损坏，先给修复出口
        # （修基线走 baseline-apply），再按修复后的事实分级，不让人先吃"宁高不低"再自查。
        fact = dict(fact, exits=["修复基线：把 .wf/baseline.md 的 wf-governance:v1 块修好（缺失/损坏即本因），"
                                 "经 baseline-apply 应用后重新 task-approve --draft 取分级提议",
                                 "确要按 complex 推进也可以：宁高不低合法，但先修基线通常更便宜"])
    record("governance", value, fact)

    extra = extra_conditions or {}
    declared = (extra.get("contract") or {}).get("contract_changes") if isinstance(extra.get("contract"), dict) else None
    # PRD 机读块里写了 `contract_changes: true` 也算声明（2026-12-08 盲审 P6：此前只读决定文件，
    # 按设计稿 §4.3 在 Plan 声明的契约变更被静默丢掉，任务照 light 走、免三件套免外部审查）。
    if declared is None and isinstance(block, dict):
        _plan = block.get("plan")
        if isinstance(_plan, dict) and _plan.get("contract_changes"):
            declared = True
    try:
        value, fact = scope.contract_surface_condition(ctx.root, touch_paths, declared)
    except ValueError as exc:
        # 声明形态非法是**记录错误**，不是"证据不可读"：让 AI 去修基线会永远修不好
        # （2026-12-10 dogfood 复核：`contract_changes: true` 曾被吞成 unknown）。
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "contract_changes declaration has an unsupported type",
            "declared_type": type(declared).__name__,
            "exits": ["PRD 机读块写 `contract_changes: true`（或字符串数组）后重跑",
                      "不声明契约变更就删掉该键"],
        }) from exc
    except Exception as exc:  # noqa: BLE001 — 证据不可读按 unknown（不静默放行）
        value, fact = "unknown", {"fact": f"contract-surface-unavailable: {exc}"}
    record("contract", value, fact)

    previous_plan = task.get("plan") or {}
    acceptance_changed = acceptance_change(previous_plan, block)
    if bootstrap:
        record("acceptance", "false", {"fact": "bootstrap-not-applicable"})
    else:
        try:
            value, fact = scope.acceptance_surface_condition(ctx.root, touch_paths, acceptance_changed)
        except Exception as exc:  # noqa: BLE001
            value, fact = "unknown", {"fact": f"acceptance-surface-unavailable: {exc}"}
        record("acceptance", value, fact)

    if bootstrap:
        record("scope", "false", {"fact": "bootstrap-not-applicable"})
    else:
        try:
            value, fact = scope.expansion_condition(previous_plan.get("touch_paths"), touch_paths)
        except Exception as exc:  # noqa: BLE001
            value, fact = "unknown", {"fact": f"scope-expansion-unavailable: {exc}"}
        record("scope", value, fact)

    for condition in COMPLEXITY_CONDITIONS:
        if condition in ("governance", "contract", "acceptance", "scope"):
            continue
        entry = extra.get(condition)
        if isinstance(entry, dict) and entry.get("value") in ("true", "unknown"):
            record(condition, entry["value"], {"fact": entry.get("fact", "")})
    proposed = "complex" if reasons else "light"
    return proposed, reasons, hints


def _resolve_tdd(ctx, plan_decision, task=None):
    """TDD 生效值与来源（唯一实现：草稿与正式批准共用；机制稿 §2.3、设计稿 §4.3）。

    顺序：决定 `plan.tdd` → 项目配置 `tdd_default` → 发行缺省。请求 `inputs.tdd` 只是提议，
    **不生效**——否则模型可以自行开启 TDD（多出 red→绿证据义务）而不经人确认。
    返回 `(value, source)`，source 取 `decision|project-default|built-in-default`。
    普通任务的项目缺省只从 `effective_baseline_config()` 判定的有效配置读取；配置不生效时
    阻断，不把未批准的 live 文件当默认值。initialize/bootstrap 自身可读写活文件。
    """
    value, source = None, None
    if isinstance(plan_decision, dict) and plan_decision.get("tdd") is not None:
        value, source = plan_decision.get("tdd"), "decision"
    else:
        if isinstance(task, dict) and task.get("kind") == "ordinary":
            _require_effective_config(ctx.root, "task-approve")
        project_config, config_problems = config.load_project_config(ctx.root, allow_missing=True)
        value, tdd_problem = config.value_of(project_config, config_problems, "tdd_default")
        if tdd_problem:
            raise TaskError("WF_CAPABILITY_UNAVAILABLE",
                            {"reason": tdd_problem, "key": "tdd_default"},
                            next_="修正 project-config.json 的该键，或在决定的 plan.tdd 写明取值")
        if value is None:
            value, source = config.DEFAULTS["tdd_default"], "built-in-default"
        else:
            source = "project-default"
    if not isinstance(value, bool):
        raise TaskError("WF_USAGE_INVALID", {"reason": "tdd must be boolean", "value": value})
    return value, source


# 复杂分级的人签判据与文案（唯一实现；批准入口与归档门禁共用，纵深防御不另写一套措辞）。
COMPLEX_DECISION_REASON = "complex 分级须由人在批准决定中确认（decision.plan.complexity）"


def complex_needs_human_decision(plan):
    """True 表示复杂分级没有人的批准决定承载（决定 plan 或旧记录都可能触发）。"""
    plan = plan or {}
    return plan.get("complexity") == "complex" and plan.get("confirmed_source") != "decision"


def _approval_warnings(complexity, confirmed_source, tdd, tdd_source, review_environment=None):
    """批准结果的可见提示（唯一实现）：把"没有人确认过"的地方说在前面。

    - 轻量分级：四项条件全为 false 时机器可证，批准照常通过；但来源记 `proposed`，
      提示人可用决定 plan 把分级记成他的选择。
    - TDD：设计稿 §4.4 要求 Plan 末与复杂度一并由人确认；决定没写时按项目默认/发行缺省执行
      （这是设计允许的缺省），但记录与提示要让"这个值不是人的明确选择"可见。
    复杂分级没有 decision 承载时，批准入口直接拒绝，不会走到这里。
    """
    warnings = []
    if confirmed_source == "proposed":
        warnings.append(f"分级未由人确认：本次记录来源为 proposed（机器提议，值 {complexity}）；"
                        "要按人确认的分级记账，请在决定的 `plan.complexity` 写明")
    if tdd_source in ("project-default", "built-in-default"):
        # TDD 只由决定 plan.tdd 或项目/发行缺省取值；缺省是设计允许的，但不是人的明确选择
        origin = {"project-default": "项目配置", "built-in-default": "发行缺省"}[tdd_source]
        # 「未由人确认」是设计稿 §4.3/机制稿 §3.1 要求的**来源可见性**（不是待办）：
        # 缺省合法、不单独要人签，但这个值不是人的明确选择这件事必须看得见。
        # 2026-12-13 冷启动实测：旧文案只写"要定这个值请在 plan.tdd 写明"，被读成
        # "还差一次确认"——补上"不需要再确认"，消除与 help（只在偏离缺省时写）的表面矛盾，
        # 但保留设计要求的措辞。
        warnings.append(f"TDD 未由人确认：按{origin}取 {str(tdd).lower()}"
                        "（缺省即定值，不需要再确认；要偏离缺省才在决定的 plan.tdd 写明）")
    if complexity == "complex" and not review_environment:
        # 审查环境只是使用指引的载体（2026-12-08 人裁：人数与"是否同一 agent/CLI"靠人自觉，
        # 不是完成条件）；声明会随 plan 保存，缺失不阻断。
        warnings.append("复杂任务未在决定的 plan.review_environment 声明审查 CLI："
                        "批准前可先想好用一个独立 reviewer 会话再审一遍（同一 CLI 新会话即可）"
                        "（建议写上可用的审查 CLI；声明只作指引，缺失不阻断）")
    return warnings or None


def _declaration_landing_map(execution):
    """定义验证声明 id → plan 落点 id（`stored_in.verification_id`，缺省为声明 id 自身）。

    2026-12-01 人裁：声明 id 是定义侧身份，plan 侧唯一引用是落点 id。验证镜像、验收引用
    与 Check 消费共用这一张映射，避免同一关系在三处各解一次（r9 审查 #31）。
    """
    mapping = {}
    for item in (execution or {}).get("verifications") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        stored = item.get("stored_in") if isinstance(item.get("stored_in"), dict) else {}
        landing = stored.get("verification_id")
        # 落点 id 必须是字符串（定义校验已拒坏形状）；旧快照的坏值按缺省回退到声明 id，
        # 与 Check 的消费判据一致（r10 审查 #34）。
        mapping[str(item["id"])] = landing if isinstance(landing, str) and landing else str(item["id"])
    return mapping


def _resolved_verification_entry(ctx, task, item, resolved_id, root=None):
    """定义声明的验证来源在入口可解析时返回那份声明（existing_project / prior_step）。

    批准核对与建任务预填共用这一处：两条来路读的是同一份上游声明，不各解一次。
    返回 `(entry, problem)`：`entry` 为上游声明里同一落点 id 的条目（找不到为 None）；
    `problem` 只对 prior_step 的坏声明给出（上游产物存在但没有该验证的声明块/条目）。
    """
    from . import check as _check_mod

    stored = item.get("stored_in") if isinstance(item.get("stored_in"), dict) else {}
    if (item.get("source") == "existing_project"
            and stored.get("kind") == "project_file" and stored.get("path")):
        source_ctx = ctx
        if source_ctx is None:
            if not root:
                return None, None
            import types as _types

            source_ctx = _types.SimpleNamespace(root=str(root))
        entries, _problems = _check_mod.project_file_verifications(source_ctx, stored["path"])
        return next((entry for entry in entries
                     if str(entry.get("id")) == str(resolved_id)), None), None
    if item.get("source") == "prior_step" and ctx is not None and task is not None:
        path = _prior_step_artifact_path(ctx, task, item)
        if not path:
            return None, None
        entries, block_problems = _check_mod.project_file_verifications(ctx, path)
        entry = next((entry for entry in entries
                      if str(entry.get("id")) == str(resolved_id)), None)
        if block_problems or entry is None:
            return None, {"reason": "upstream artifact does not declare this verification "
                                    "(wf-verifications:v1 block)",
                          "path": path, "problems": block_problems}
        return entry, None
    return None, None


def step_plan_prefill(ctx, task, execution):
    """实例步骤任务 PRD 机读块里**可机械推导**的字段（机制填，AI 只补语义与执行细节）。

    - `acceptance`：定义里带 `id` 的结构化验收原样镜像（同 id；`verification_ids` 经落点
      映射解析）；纯文本验收不预填——把它结构化成验收语义是 AI 的判断。
    - `verifications`：声明 id（落点 id）与 `consume_at` 直接给出；来源可解析时
      （`existing_project` 的项目声明、已落盘的 `prior_step` 产物）连 `invocation`/`cwd`/
      `input_refs` 一起预填——批准会按同一份声明逐项核对，抄一遍没有判断价值。
      来源解析不出时才留 `__WF_REQUIRED__`，由 AI 决定执行方式或人工判据。
    - `touch_paths` 不预填：交付面是本任务的判断，批准时照常要求非空（调查类显式为空）。
    """
    step = (execution or {}).get("step") or {}
    landing = _declaration_landing_map(execution)
    acceptance = []
    for entry in step.get("acceptance") or []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        acceptance.append({
            "id": str(entry["id"]),
            "statement": str(entry.get("statement") or ""),
            "verification_ids": [landing.get(str(ref), str(ref))
                                 for ref in entry.get("verification_ids") or []],
        })
    verifications = []
    for entry in (execution or {}).get("verifications") or []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        stored = entry.get("stored_in") if isinstance(entry.get("stored_in"), dict) else {}
        landing_id = stored.get("verification_id")
        vid = landing_id if isinstance(landing_id, str) and landing_id else str(entry["id"])
        resolved, _problem = _resolved_verification_entry(ctx, task, entry, vid)
        resolved = resolved or {}
        verifications.append({
            "id": vid,
            # 来源可解析就用它的真实调用：批准会按同一份声明核对，不让人抄写
            "invocation": dict(resolved.get("invocation") or
                               {"kind": "argv", "argv": ["__WF_REQUIRED__"]}),
            "cwd": resolved.get("cwd") or ".",
            "input_refs": list(resolved.get("input_refs") or []),
            "required": True,
            "consume_at": entry.get("consume_at") or "check",
        })
    return acceptance, verifications


def prefill_step_plan_block(prd_text, acceptance, verifications):
    """把推导值写进 PRD 的 `wf-plan:v1` 块；块不可解析时原样返回（结构错由正常入口报）。"""
    match = re.search(r"(?s)(<!-- wf-plan:v1 -->\s*)(?P<fence>`{3,})json\s*(?P<body>.*?)(?P<close>\s*(?P=fence))", prd_text)
    if not match:
        return prd_text, False
    try:
        block = json.loads(match.group("body"))
    except (ValueError, TypeError):
        return prd_text, False
    if not isinstance(block, dict):
        return prd_text, False
    if acceptance:
        block["acceptance"] = acceptance
    if verifications:
        block["verifications"] = verifications
    body = json.dumps(block, ensure_ascii=False, indent=2)
    return prd_text[:match.start("body")] + body + prd_text[match.end("body"):], True


def apply_step_plan_prefill(ctx, directory, task):
    """实例步骤任务创建后写入推导字段（只改机读块，散文占位仍由 AI 填）。"""
    execution = task.get("execution") or {}
    acceptance, verifications = step_plan_prefill(ctx, task, execution)
    if not acceptance and not verifications:
        return {"acceptance": [], "verifications": []}
    prd_path = os.path.join(directory, "prd.md")
    try:
        with open(prd_path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return {"acceptance": [], "verifications": [], "problem": "prd.md unreadable"}
    updated, ok = prefill_step_plan_block(text, acceptance, verifications)
    if not ok:
        return {"acceptance": [], "verifications": [], "problem": "plan block unparsable"}
    try:
        records.atomic_write(prd_path, updated)
    except OSError as exc:
        return {"acceptance": [], "verifications": [], "problem": f"write failed: {exc}"}
    return {"acceptance": [item["id"] for item in acceptance],
            "verifications": [item["id"] for item in verifications]}


def step_acceptance_problems(execution, plan):
    """定义步骤的结构化验收必须镜像进任务 PRD 的 acceptance（唯一判据）。

    纯文本 acceptance 是起草指引，不在此核；带 `id` 的条目是定义给出的可机械比对声明。
    验收的 `verification_ids` 引用定义侧声明 id，比对前经落点映射解析到 plan 侧引用
    （r9 审查 #31：声明 `v1` + 落点 `pv1` 时，plan 只写 `pv1` 必须能批准）。
    """
    step = (execution or {}).get("step") or {}
    entries = step.get("acceptance") or []
    approved = {item.get("id"): item for item in (plan.get("acceptance") or [])
                if isinstance(item, dict) and item.get("id")}
    landing = _declaration_landing_map(execution)
    problems = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        target = approved.get(entry["id"])
        if target is None:
            problems.append({"id": entry["id"], "reason": "missing from plan.acceptance"})
            continue
        refs = {landing.get(str(ref), str(ref)) for ref in (entry.get("verification_ids") or [])}
        got = {str(ref) for ref in (target.get("verification_ids") or [])}
        if not refs.issubset(got):
            problems.append({"id": entry["id"], "reason": "verification_ids not covered",
                             "required": sorted(refs), "approved": sorted(got)})
    return problems


def _prior_step_artifact_path(ctx, task, item):
    """`prior_step` 验证引用的上游产物当前路径（含合法略过的替代）；解不出返回 None。"""
    from . import runs as runs_mod

    if ctx is None:
        return None
    return runs_mod.step_output_source_path(
        ctx, task, item.get("stored_in"), consumer_ids=[str(item.get("id"))])


def _reject_unconsumable_input_refs(block, task, ctx=None):
    """批准前拒掉**无法被消费**的 `input_refs` 声明（唯一判据在 `check.input_ref_problems`）。

    此前批准只核条目形状（`from` 在取值域内、必填字段非空），绝对路径与"普通任务用
    `from=input/step/action`"都能过签：绝对路径在锚点侧按 `paths.normalize` 被静默跳过，
    执行侧按 `os.path.join` 却真的读它——已批准的输入既被消费又不参与输入身份，真实测试
    全红而 C1 仍为 true（0.0.74 发行树复现）。这里在**生产端**同一判据上拒绝，出口写清
    该写什么；消费者用同一个 `resolve_input_ref` 解析，不再有第二套语义。
    """
    from . import check as check_mod

    problems = check_mod.input_ref_problems(block.get("verifications") or [],
                                            instance=bool((task or {}).get("run_id")),
                                            ctx=ctx, task=task)
    if not problems:
        return
    first = problems[0]
    raise TaskError(first.get("code") or "WF_USAGE_INVALID", {
        "reason": "verification input_refs declaration cannot be consumed",
        "problems": problems,
        "exits": [item["fix"] for item in problems if item.get("fix")],
    }, next_=(first.get("fix") or "按 problems 修正 input_refs 后重新批准"))


def step_verification_problems(execution, plan, root=None, *, ctx=None, task=None):
    """实例步骤声明的验证经**落点 id** 镜像进已批准 plan（批准时核）。

    声明 id 是定义侧身份（步骤内人签对象、替代映射等都在定义侧消费）；plan 侧引用键是
    声明的持久落点 `stored_in.verification_id`（缺省为声明 id 自身）。2026-12-01 人裁：
    以落点 id 为唯一 plan 侧引用——声明 id 不要求在 plan 中重现，否则同一检查在 plan 里
    有两把键，冲突识别（落点）与批准镜像（声明 id）互相打架（r8 审查 #26）。
    """
    declared = [item for item in (execution or {}).get("verifications") or []
                if isinstance(item, dict) and item.get("id")]
    approved = {item.get("id"): item for item in (plan.get("verifications") or [])
                if isinstance(item, dict) and item.get("id")}
    landing = _declaration_landing_map(execution)
    from . import check as _check_mod
    problems = []
    for item in declared:
        resolved = landing.get(item["id"], item["id"])
        target = approved.get(resolved)
        if target is None:
            problems.append({"id": item["id"], "resolved": resolved,
                             "reason": "missing from plan.verifications"})
            continue
        # existing_project 的调用必须与项目文件声明一致：同名不等于同一检查
        # （2026-12-02 盲审 #8）。prior_step 另核上游产物确实声明了这条验证
        # （r3 后续审查 b.2）——只核"计划里有同名 id"会让计划写成另一条命令。
        # 两条来路与建任务预填共用 `_resolved_verification_entry`。
        declared_entry, source_problem = _resolved_verification_entry(
            ctx, task, item, resolved, root)
        if source_problem is not None:
            problems.append(dict(source_problem, id=item["id"], resolved=resolved))
            continue
        declared_invocation = (declared_entry or {}).get("invocation")
        declared_cwd = (declared_entry or {}).get("cwd")
        declared_input_refs = (declared_entry or {}).get("input_refs")
        # 批准与 Check 共用同一身份判据（r3 R4）：消费时点、定义项不得变成可选、
        # existing_project 的调用一致。Check 另核文件存在/声明块等文件面事实。
        for problem in _check_mod.verification_identity_problems(
                declared_consume_at=item.get("consume_at"), planned=target,
                declared_invocation=declared_invocation, declared_cwd=declared_cwd,
                declared_input_refs=declared_input_refs):
            problems.append(dict(problem, id=item["id"], resolved=resolved))
    return problems


@contextlib.contextmanager
def _replan_failure_facts(ctx, path, applied):
    """同批 replan 已失效旧批准后的失败出口：如实标注状态与恢复动作（机制稿 §5.2）。

    保留回 Plan 是人的决定成立后的状态，不是静默半写：错误 facts 必须让调用方看见
    `replan_applied`/`phase`/`approval_cleared` 与恢复路径（2026-11-30 人裁 A）。
    """
    try:
        yield
    except TaskError as exc:
        if not applied:
            raise
        current = records.load_json(os.path.join(path, "task.json")) or {}
        plan = current.get("plan") or {}
        facts = dict(exc.facts or {})
        facts.setdefault("replan_applied", True)
        facts.setdefault("phase", current.get("phase"))
        facts.setdefault("approval_cleared", not bool(plan.get("approval")))
        facts.setdefault("recovery", [
            "按 current_prd_digest 重出覆盖当前 PRD 的新批准决定后重跑 task-approve",
            "或 task-abandon 放弃该任务",
        ])
        raise TaskError(exc.code, facts, next_=exc.next) from exc


def remove_untouched_template_artifacts(ctx, path, names=("design.md", "implement.md")):
    """删除**未改动的模板副本**（轻量任务 PRD-only 的占位清理，2026-12-01 盲审 #2）。

    判据是可机械核实的同一事实：文件与 `.wf/templates/task/<name>` 逐字节相同且仍含
    `{{WF_REQUIRED:` 占位。编辑过的文件不是占位——保留给人处置，不再按"含任一占位"
    整份删除。调用点必须在批准成功之后。返回被删文件名列表。
    """
    template_dir = join(ctx.root, ".wf/templates/task")
    removed = []
    for name in names:
        target = join(path, name)
        try:
            with open(target, "rb") as handle:
                target_bytes = handle.read()
            with open(join(template_dir, name), "rb") as handle:
                template_bytes = handle.read()
        except OSError:
            continue
        if b"{{WF_REQUIRED:" in target_bytes and target_bytes == template_bytes:
            os.remove(target)
            removed.append(name)
    return removed


def _normalize_artifact_text(name, text):
    """可证明的规范化：行尾、PRD 机读块 JSON 空白/键序、implement 进度勾选。

    只覆盖“语义不变、字节会变”的形态；自然语言改写、取舍与验收措辞不在内。
    """
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    if name == "prd.md":
        match = re.search(r"(?s)(<!-- wf-plan:v1 -->\s*)(?P<fence>`{3,})json\s*(?P<body>.*?)(?P<close>\s*(?P=fence))", text)
        if match:
            try:
                block = json.loads(match.group("body"))
                canonical = json.dumps(block, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":"))
                text = text[:match.start("body")] + canonical + text[match.end("body"):]
            except (ValueError, TypeError):
                pass
    if name == "implement.md":
        text = re.sub(r"(?m)^(\s*[-*+]\s+)\[[ xX]\]", r"\1[ ]", text)
    return text


def _normalize_equivalent(ctx, path, task, holder):
    """对“可证明的规范化等价”直接衔接版本；不可证明时交回机械修订/重批。"""
    plan = task.get("plan") or {}
    approved = plan.get("approved_version") or plan.get("version")
    if not approved:
        raise TaskError("WF_APPROVAL_MISSING",
                        {"reason": "no approved plan version", "task": task.get("id")},
                        next_="先完成一次规划批准，再谈规范化等价")
    current = current_plan_version(ctx.root, task)
    if isinstance(current, dict) and "error" in current:
        raise TaskError("WF_RECORD_INVALID", {"reason": "current plan version unavailable",
                                              "problem": current.get("error")})
    new_version = (current or {}).get("version")
    if not new_version:
        raise TaskError("WF_RECORD_INVALID", {"reason": "current plan version missing"})
    if new_version == approved:
        return codes.result("WF_OK", object={"id": task.get("id"), "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"),
                                                     task_id=task.get("id")),
                            next_="当前规划版本已与批准版本一致，无需衔接",
                            facts={"normalized": True, "old_version": approved,
                                   "new_version": new_version, "changed": False})
    snapshot = next((item.get("snapshot") for item in (plan.get("artifacts") or [])
                     if isinstance(item, dict) and isinstance(item.get("snapshot"), dict)), None)
    if not snapshot:
        raise TaskError("WF_APPROVAL_MISSING",
                        {"reason": "approved snapshot missing; cannot prove normalization",
                         "task": task.get("id")},
                        next_="无法证明等价时走 `task-approve --draft --out` 重新批准")
    approved_contents = {item.get("path"): item.get("content")
                         for item in (snapshot.get("artifacts") or [])
                         if isinstance(item, dict) and item.get("path")}
    names = artifact_names_for(task, plan.get("complexity"))
    changed = []
    for name in names:
        absolute = os.path.join(path, name)
        relative = os.path.relpath(absolute, str(ctx.root)).replace(os.sep, "/")
        if not os.path.isfile(absolute) or relative not in approved_contents:
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "artifact missing from approved snapshot; cannot prove normalization",
                             "artifact": relative},
                            next_="缺产物/无法证明等价：回 Plan 重新批准，不要按机械修订放行")
        with open(absolute, "r", encoding="utf-8", errors="replace") as handle:
            current_text = handle.read()
        if _normalize_artifact_text(name, current_text) != _normalize_artifact_text(
                name, approved_contents.get(relative) or ""):
            changed.append(relative)
    if changed:
        raise TaskError("WF_SEMANTIC_DECISION",
                        {"reason": "plan changed beyond provable normalization",
                         "changed": changed,
                         "exits": ["只是排版/转义：走 `task-approve` 的 choice=机械修订（人签等价性）",
                                   "语义变化：回 Plan 重新批准"]},
                        next_="不可证明为规范化等价的改动仍要人签或重批")
    plan["equivalences"] = list(plan.get("equivalences") or []) + [{
        "old_version": approved,
        "new_version": new_version,
        "decision": {"choice": MECHANICAL_REVISION, "source": "ai:normalization",
                     "reason": "normalized-equal (line endings/JSON whitespace/progress checkboxes)"},
        "at": records.now_str(),
    }]
    plan["version"] = new_version
    # 批准身份保持旧版本：机械等价只改变当前字节，不改变人批准过的规划身份；
    # normalized_plan_version 沿等价链把 new 归一回 old，旧 Check 的范围/验收/快照锚点因此仍成立。
    plan["approved_version"] = approved
    task["plan"] = plan
    save_task(ctx.root, path, task)
    return codes.result("WF_OK", object={"id": task.get("id"), "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"),
                                                 task_id=task.get("id")),
                        next_=("已按可证明的规范化等价衔接版本；"
                               + protocol_mod.next_for_task(
                                   task, approved=_is_approved_plan(task, ctx.root))),
                        facts={"normalized": True, "old_version": approved,
                               "new_version": new_version, "changed": True})


def _human_source_required(args):
    """直连人签通道必须显式给来源；入口不再默认生成 human:chat（避免 AI 自签人来源）。"""
    value = str(args.value("--source") or "").strip()
    if not value:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "直连人签通道需要 --source human:<来源>"},
                        next_="给出来源（如 `--source 'human:terminal (walk)'`）；AI 不代填人来源")
    return _human_source(value)


def _human_source(value):
    """人签来源归一：裸值补 `human:`；已带 human:/ai: 前缀的原样保留。"""
    text = str(value or "").strip()
    if not text or text.startswith(("human:", "ai:")):
        return text
    return "human:" + text


def _quote_from_draft_or_arg(from_draft, quote):
    """`--quote` 缺省时，从草稿里人已填好的 reason 取原话。

    2026-12-04 盲审（r48 P2）：`--quote` 是硬必填却无法核实——会话压缩/换人接手后手里
    没有"人原话"，唯一能过入口的做法是 AI 自己编一句写进记录，等于稳定生产假人签。
    草稿里 `reason` 若已被填成非 TODO 文本，那就是人自己写下的原话，直接用它。
    """
    text = str(quote or "").strip()
    if text:
        return text
    path = from_draft
    if not path:
        return ""
    from . import cli as _cli_mod
    path = _cli_mod.resolve_input_path(path)
    try:
        payload = records.load_json(path)
    except Exception:      # noqa: BLE001 — 读不到就按“没有原话”处理
        return ""
    entries = payload if isinstance(payload, list) else [payload]
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        candidate = str(entry.get("reason") or "").strip()
        if candidate and "TODO" not in candidate:
            return candidate
    return ""


def cmd_task_approve(ctx, args):
    import json as _json
    from . import lock
    _removed_placeholders = []

    task_id = args.value("--task")
    if args.flag("--normalize-equivalent"):
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "--normalize-equivalent requires --task <id>"})
        if args.flag("--draft") or args.value("--decision") or args.value("--from-draft"):
            raise TaskError("WF_USAGE_INVALID",
                            {"reason": "--normalize-equivalent 不与 --draft/--decision/--from-draft 同用",
                             "exits": ["只带 --task 运行；不可证明等价时再走机械修订/重批"]})
        _task = _load_or_fail(ctx, task_id)
        write_scope(ctx, task_id)
        with lock.acquire(ctx.root, holder_hint="task-approve", scopes=["spec", f"task:{task_id}"]):
            _record, holder = action_holder(ctx)
            path = task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(path, "task.json"))
            # 锁前资格可能在等锁期间失效（例如另一进程 run pause）：锁内按最新记录重核。
            _recheck_dynamic_scope(ctx, task, task_id)
            if task.get("kind") == "ordinary":
                _require_effective_config(ctx.root, "task-approve")
            return _normalize_equivalent(ctx, path, task, holder)

    if args.flag("--draft"):
        # 十六轮批V：批准决定草稿——object_digest 由入口按当前 PRD 算好，
        # 人只填 source/quote/reason（TODO 占位，照抄会被预检拒）。
        # a 组 a-2：机械修订骨架移到这里（真实入口是 task-approve 的等价链）；
        # 前置占位必须写明"仅本任务已有批准后使用"——机械修订需先有已批准版本
        # （_mechanical_revision 的 WF_APPROVAL_MISSING），plan 阶段照抄必被拒。
        task_id = args.value("--task")
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "task-approve requires --task <id>"})
        task = _load_or_fail(ctx, task_id)
        if task.get("kind") == "ordinary":
            _require_effective_config(ctx.root, "task-approve")
        # 批准前预检（2026-11-24，P1-4）：正式入口对 PRD 的结构性校验里，只依赖
        # PRD/项目根的部分前移到草稿——人答复之前就把模板问题修完，不再出现
        # "人批准完才第一次暴露 JSON/占位错误"的返工（dogfood 会话1 的原始失败）。
        # 依赖决定文件的校验（未知 choice、摘要比对、subject 绑定、plan-q 答复）不前移；
        # 正式入口保留全套重核（草稿与正式之间 PRD 可变，digest 失配仍会拦截）。
        # 一次读数同时拿文本与摘要：预检对象与预填的 object_digest 因此出自同一份内容，
        # 不再出现"预检过的是这版、摘要指的是那版"。
        prd_text, digest = read_prd_bytes(ctx.root, task)
        if prd_text is None:
            # PRD 文件缺失与「有 PRD 但没写 plan 块」是两个失败：前者连预检对象都没有，
            # 给专门出口，不冒充模板问题（2026-11-24 R6）。
            raise TaskError("WF_TEMPLATE_INCOMPLETE", {
                "problems": [{"reason": "PRD missing"}],
            }, next_="先写 PRD（含 wf-plan 块）再生成批准草稿；正式批准会按同一判据拒绝")
        _block, _block_errors = parse_plan_block(prd_text)
        problems = list(_block_errors)
        if not _block_errors:
            # 与正式批准同一判据（`check.input_ref_problems`）：不能消费的声明不留在人签字前。
            _reject_unconsumable_input_refs(_block, task, ctx)
        pending_qs = extract_plan_questions(prd_text)
        if not problems:
            from . import templates as templates_mod
            from . import paths as paths_mod

            _markers = [{"kind": "required-field", "field": field} for field, _offset in
                        templates_mod.find_markers(prd_text)]
            _markers += [{"kind": "required-value", "pointer": pointer}
                         for pointer in templates_mod.find_value_markers(_block)]
            if _markers:
                problems.append({"unfilled": _markers, "template": "prd.md"})
            problems.extend(question_errors(pending_qs))
            _touch = paths_mod.touch_path_errors(_block.get("touch_paths") or [], ctx.root)
            if _touch:
                problems.append({"invalid_touch_paths": [{"entry": entry, "reason": reason}
                                                         for entry, reason in _touch]})
            # initialize/bootstrap 的三件套必须在**批准前**写进触碰面（2026-12-04 盲审 P4）：
            # 只在 baseline-apply 才核，会让新项目首个任务先签两次字、返工一遍。
            if task.get("kind") in ("initialize", "bootstrap"):
                _patterns = [str(item) for item in (_block.get("touch_paths") or [])]
                _need = [p for p in (".wf/baseline.md", ".wf/project-config.json")
                         if not any(paths_mod.match_path(pattern, p) for pattern in _patterns)]
                if _need:
                    problems.append({"initialize_touch_paths_missing": _need,
                                     "reason": "initialize/bootstrap 的基线/配置必须在批准前进入触碰面",
                                     "exits": ["把 .wf/baseline.md、.wf/project-config.json（及 .wf/spec/**）"
                                               "加进 PRD 的 touch_paths，重出草稿后再请人批准"]})
            # 人签项 id 唯一：直接验收与 manual 验证同 id 时一条决定会同时满足两处
            # （2026-12-01 r1 审查 R1-02）。判据在 `ambiguous_human_ids` 一处，这里只做
            # 批准期准入；解析器保持纯结构（遗留规划的 replan/gate 仍要能读旧 PRD）。
            _ambiguous, _pairs, _conflict_exits = human_id_conflict(_block, task.get("execution"))
            if _ambiguous:
                problems.append({"ambiguous_human_ids": _ambiguous,
                                 "definition_owned": any(pair["definition_owned"] for pair in _pairs),
                                 "pairs": _pairs,
                                 "exits": _conflict_exits,
                                 "reason": "human-signed ids overlap: one decision would cover "
                                           "both items; give them non-overlapping ids"})
            # 实例镜像检查（2026-12-01 盲审 #6）：草稿已经读到 PRD 机读块与固定步骤契约，
            # 正式批准入口用的同一判据可以在这里先跑——不把"签字后才发现漏镜像"留给人返工。
            _draft_step_accept = step_acceptance_problems(task.get("execution"), _block)
            if _draft_step_accept:
                problems.append({"instance_step_acceptance": _draft_step_accept,
                                 "reason": "instance step acceptance not mirrored in plan.acceptance",
                                 "exits": ["把定义步骤的 acceptance（同 id 与 verification_ids）"
                                           "写进 PRD 机读块后再批准"]})
            _draft_step_verify = step_verification_problems(task.get("execution"), _block, ctx.root, ctx=ctx, task=task)
            if _draft_step_verify:
                problems.append({"instance_step_verifications": _draft_step_verify,
                                 "reason": "instance step verifications not mirrored in plan.verifications",
                                 "exits": ["把定义步骤验证的落点 id 与 consume_at 写进 PRD 机读块后再批准"]})
        if problems:
            _definition_conflict = any(item.get("definition_owned") for item in problems
                                       if isinstance(item, dict))
            _repairs = _draft_repairs(problems, _block)
            _first = _repairs[0] if _repairs else None
            raise TaskError("WF_TEMPLATE_INCOMPLETE", {
                "problems": problems,
                # 逐项可修清单（2026-12-02 F1）：字段路径 + 当前值 + 期望形状 + 动作；
                # 让人签字前一次改干净，而不是"批准后才发现必拒"。
                "repairs": _repairs,
            }, next_=("冲突来自工作流定义（步骤人判点/动作 id）：改定义后重新 prepare/run create；"
                      "已固定的实例先 `run terminate` 再按修正定义重建"
                      if _definition_conflict else
                      (f"先按 repairs[0]（{_first['where']}）修正：{_first['fix']}；"
                       "全部清掉后再请人批准" if _first else
                       "先按 problems 修 PRD 再生成批准草稿；正式批准会按同一判据拒绝")))
        # 复杂度提议与生效 TDD 是入口按事实算出的（机制稿 §2.3「先提出复杂度/TDD 交人同批确认」）：
        # 草稿把它们连同四项条件的理由一起给出，并把两值写进 approve 条目的 plan 骨架——
        # 否则 wf-continue「呈现复杂度与 TDD」没有事实可呈现，人批准的分级也从未被看见
        # （2026-11-25 第四轮复审 F1：此前草稿只给 TODO，正式批准把来源记成 inputs）。
        _request_inputs = ctx.inputs() or {}
        proposed, reasons, hints = _complexity_proposal(
            ctx, task, _block, _request_inputs.get("complexity_conditions") or {})
        # 人可以把分级从入口提议改成另一级（设计稿 §4.3「分不清时按复杂处理」）。
        # 草稿必须能表达人的选择，否则重跑 --draft 只会逐字复现同一份 light 骨架，
        # WF_APPROVAL_MISSING 的"重新生成草稿"出口成为死循环（终审 P2-4）。
        draft_complexity = (args.value("--complexity") or "").strip() or proposed
        if draft_complexity not in ("light", "complex"):
            raise TaskError("WF_USAGE_INVALID",
                            {"reason": "--complexity accepts light|complex", "value": draft_complexity})
        # 草稿是只读骨架：项目配置/请求里的 TDD 取值坏掉时，不能连骨架都拿不到。
        # 问题进 facts（与 pending_plan_questions 同性质），由人先修配置/输入再批准；
        # 正式批准仍按严格解析 raise（那里坏值就是拒绝理由）。
        try:
            tdd_value, tdd_source = _resolve_tdd(ctx, None, task=task)
            tdd_problem = None
        except TaskError as exc:
            if exc.code not in ("WF_SEMANTIC_DECISION", "WF_PATH_INVALID",
                                "WF_CAPABILITY_UNAVAILABLE"):
                raise
            tdd_value, tdd_source, tdd_problem = None, "unavailable", dict(exc.facts, code=exc.code)
        _draft_plan = {"complexity": draft_complexity}
        if tdd_problem is None:
            # 草稿展示的 TDD 值是本次批准要人确认的内容：写明后正式批准按决定取值，
            # 项目默认之后变了也不会把同一份草稿批准成另一个 TDD 值。
            _draft_plan["tdd"] = tdd_value
        entry = {"source": "TODO human:<来源>",
                "at": records.now_str(),
                "subject": f"approve {task_id}",
                "object_digest": digest,
                # 人看的是整套规划，不只是 PRD 字节：把 design/implement 的当时摘要一并绑上，
                # 答复之后任一产物再变即拒（否则"批的是旧方案、记的是新方案"）。
                "artifacts": {item["path"]: item["digest"]
                              for item in artifact_digests(
                                  ctx.root, task,
                                  ("prd.md",) if draft_complexity == "light" else ALL_ARTIFACT_NAMES)},
                "choice": "approve",
                # 人的答复可以改这些值；原样保留即"确认入口的提议"（来源记 decision）。
                # TDD 不可解析时不预填该键，让正式批准按同一问题报出（facts.tdd.problem 已先给）。
                "plan": _draft_plan,
                "reason": "TODO（人填写：为什么批准本规划）"}
        mechanical = {"source": "TODO human:<来源>",
                      "at": records.now_str(),
                      "subject": f"机械修订 {task_id}",
                      "object_digest": digest,
                      # 与 approve 条目同源：机械修订也核整套产物，草稿不带就会自我锁死
                      "artifacts": dict(entry["artifacts"]),
                      "choice": "机械修订",
                      "reason": "TODO（人填写：排版/转义等不改验收与触碰面的修订说明）"
                      "——仅本任务已有批准、且只改排版/转义时保留本条，否则删除"}
        # 复杂提议下 design/implement 是否齐备也是入口能算的：草稿先报，别让"人批准完才第一次暴露"。
        complex_artifacts = (complex_artifact_problems(ctx.root, task, draft_complexity)
                             if draft_complexity == "complex" else [])
        _draft_items = [entry] + ([mechanical] if (task.get("plan") or {}).get("approval") else [])
        # 同批 replan 通道的取值：非 plan 阶段才有"回 Plan"可言。草稿不默认生成该条目
        # （避免普通重批被误当回 Plan），但把两个可绑定的对象摘要回显出来，AI 不必猜。
        combined_replan = None
        if (task.get("status") in ("not_started", "in_progress")
                and task.get("phase") != "plan"):
            combined_replan = {
                "available": True,
                "plan_version": normalized_plan_version(task),
                "prd_digest": digest,
                "note": "人明确要求改方案时，在决定文件里补一条 choice=replan（subject 含任务 id），"
                        "object_digest 用 plan_version（当前批准）或 prd_digest（已改的 PRD）；"
                        "与新批准条目同批提交。普通重批不要加这条。",
            }
        return _decision_draft_result(ctx, task_id, _draft_items, command="task-approve",
                                      out=args.value("--out"), force=args.flag("--force"),
                                      extra_facts={"pending_plan_questions": pending_qs,
                                                   "complexity_proposal": {"value": proposed,
                                                                           "reasons": reasons,
                                                                           "hints": hints},
                                                   "draft_complexity": draft_complexity,
                                                   "complex_artifacts": complex_artifacts,
                                                   "combined_replan": combined_replan,
                                                   "tdd": ({"value": tdd_value, "source": tdd_source}
                                                           if tdd_problem is None else
                                                           {"value": None, "source": tdd_source,
                                                            "problem": tdd_problem})})
    from . import cli, lock

    task_id = args.value("--task")
    decision_path = args.value("--decision")
    from_draft = args.value("--from-draft")
    quote = args.value("--quote")
    source = _human_source(args.value("--source"))
    if decision_path and from_draft:
        raise TaskError("WF_USAGE_INVALID", {"reason": "--decision 与 --from-draft 互斥"})
    if not task_id or (not decision_path and not from_draft):
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "task-approve requires --task <id> --decision <path> 或 --from-draft <草稿>"})
    if from_draft:
        quote = _quote_from_draft_or_arg(from_draft, quote)
    decisions = (cli._decisions_from_draft(from_draft, quote, task_id, source=source)
                 if from_draft else cli._load_decision(decision_path))
    task = _load_or_fail(ctx, task_id)
    from . import cli as _cli_mod
    answers_path = _cli_mod.resolve_input_path(args.value("--plan-answers"))
    if answers_path:
        decisions.extend(_plan_answer_decisions(ctx, task, answers_path, source, quote))
    write_scope(ctx, task_id)
    inputs = ctx.inputs()
    with lock.acquire(ctx.root, holder_hint="task-approve", scopes=["spec", f"task:{task_id}"]):
        record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        # 等锁期间实例可能被暂停/终止、游标可能移动、任务记录可能变更：
        # 写入前按锁内最新记录重新核资格，不拿锁前快照批准。
        _recheck_dynamic_scope(ctx, task, task_id)
        _guard_replace_successor_progress(ctx, task_id, task=task)
        if task.get("kind") == "ordinary":
            # task-approve 必须自行复核有效配置：任务创建后、批准前活文件可能被未批准的
            # bootstrap 改动；不能假设 task-new 已经检查过，也不能静默读取 live 默认值。
            _require_effective_config(ctx.root, "task-approve")
        mechanical = [item for item in decisions if item.get("choice") == MECHANICAL_REVISION]
        # 同批未核实项处置（2026-12-07）：批准决定里可带 `resolutions`，与 replan 共用同一实现。
        # 机械修订不改验收/范围语义，不接受该键，避免"看起来收窄了、实际只改了排版"。
        resolution_entries = None
        for item in decisions:
            if isinstance(item, dict) and item.get("resolutions") is not None:
                resolution_entries = item["resolutions"]
                break
        resolution_records = []
        if resolution_entries is not None:
            if mechanical:
                raise TaskError("WF_USAGE_INVALID",
                                {"reason": "机械修订决定不带 resolutions",
                                 "exits": ["删掉 resolutions；收窄验收口径走 task-replan / 重批"]})
            from . import projection as projection_mod

            resolution_records, resolution_problems = projection_mod.apply_resolutions(
                task, resolution_entries)
            if resolution_problems:
                raise TaskError("WF_RECORD_INVALID",
                                {"problems": resolution_problems,
                                 "exits": ["按 problems 修正 resolutions 后重跑（by/quote 必须由人给出）",
                                           "不改收窄时删掉 resolutions，只提交批准决定"]})
        if mechanical:
            # 机械修订不改阶段、不重复批准；在 execute/check/finish 均可接链（机制稿 §1.3）
            return _mechanical_revision(ctx, path, task, holder, mechanical[0], decisions)
        # P4（2026-11-30 修订）：同批 replan——「同意回 Plan + 批准新规划」由一份决定文件承载。
        # 人签一份新规划批准已完整承载变更语义与授权边界（设计稿 §4.1「已有授权在同一范围内
        # 持续有效，不能每步重复请求」）；单独的 choice=replan 开关签是冗余人签点。
        # 触发条件：任务不在 plan 阶段（否则 replan 无意义），决定文件同时含 replan 条目与
        # 批准条目；replan 条目按 task-replan 同判据绑当前规划（subject 含任务 id +
        # object_digest 命中当前规划版本或 PRD 摘要），核不过仍走 task-replan 旧路径。
        replan_items = [item for item in decisions if isinstance(item, dict)
                        and decisions_mod.accepts("replan", item.get("choice"))]
        approve_items = [item for item in decisions if isinstance(item, dict)
                         and item.get("choice") in APPROVE_CHOICES]
        # 失效段会**原地**改 task（phase 翻 plan）；判定"是否真的翻了"必须在调用前取前像，
        # 否则 task 与返回值是同一对象，条件恒假（2026-11-30 复核 03）。
        pre_replan_phase = task.get("phase")
        if (replan_items and approve_items
                and task.get("status") in ("not_started", "in_progress")
                and pre_replan_phase != "plan"):
            _invalidated = _combined_replan_invalidate(ctx, path, task, holder, replan_items[0], task_id)
            replan_combined = (pre_replan_phase != "plan" and _invalidated.get("phase") == "plan")
            task = _invalidated
        else:
            replan_combined = False
        if replan_items and not replan_combined and task.get("phase") != "plan":
            # 同批 replan 的判据没过（subject/object_digest 与当前规划不符）：不要退化成
            # 泛泛的 "approval only in plan phase"，否则调用方不知道是 replan 条目错了。
            _cur = current_plan_version(ctx.root, task)
            _cur_version = (_cur or {}).get("version") if not (_cur or {}).get("error") else None
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "同批 replan 的判据未通过：subject 须含任务 id，object_digest 须等于当前规划版本或 PRD 摘要",
                "replan_subject": replan_items[0].get("subject"),
                "replan_object_digest": replan_items[0].get("object_digest"),
                "current_plan_version": _cur_version,
                "current_prd_digest": prd_digest(ctx.root, task),
                "exits": ["按 facts 修正 replan 条目的 subject/object_digest 后同批重试",
                          "或改用 task-replan → task-approve → task-start"]})
        with _replan_failure_facts(ctx, path, replan_combined):
            if task.get("status") not in ("not_started", "in_progress") or task.get("phase") != "plan":
                raise TaskError("WF_ACTION_INCOMPLETE",
                                {"reason": "approval only in plan phase",
                                 "status": task.get("status"), "phase": task.get("phase"),
                                 "exits": ["回 Plan：`task-replan --decision <文件>` → `task-approve --decision <文件>` → `task-start`",
                                           "同批一次签（推荐）：`task-approve --decision <文件>`，文件里同时含 choice=replan 与新规划批准两条",
                                           "只是排版/转义等机械修订：走 `task-approve` 的 choice=机械修订（不改验证/验收语义）"]})
            prd_text, prd_sha = read_prd_bytes(ctx.root, task)
            # 未知 choice 不得静默忽略：否则人以为"我说了"，记录里却什么都没有
            # （演练实测：{"choice":"complexity","value":"complex"} 被无声丢弃，直到归档门禁才炸）。
            _known_choices = (set(APPROVE_CHOICES) | {MECHANICAL_REVISION, "plan-q", "risk-accept"}
                              | set(decisions_mod.domain("replan")))

            def _answers_plan_q(item):
                """plan-q 的答复靠 **subject 里的编号**识别，choice 写什么都成立（"是"/"是，按推荐"/"plan-q"）。

                审查询问过：旧夹具写 `choice="是"` 被新守卫拒了。守卫的本意是"别静默丢掉我的意图"，
                而 plan-q 答复的意图已经在 subject 里，不该再要求一个特定词。
                """
                subject = item.get("subject")
                text = " ".join(str(x) for x in subject) if isinstance(subject, list) else str(subject or "")
                import re as _re
                return bool(_re.search(r"(?<!\d)plan-q-(\d+)(?!\d)", text))

            _unknown = [item.get("choice") for item in decisions
                        if isinstance(item, dict) and item.get("choice") not in _known_choices
                        and not _answers_plan_q(item)]
            if _unknown:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "unknown decision choice in approval file",
                                 "unknown": _unknown, "known": sorted(_known_choices),
                                 "hint": "分级写在批准决定的 plan 里：{choice=approve, plan:{complexity:...}}"},
                                next_="改决定文件后重新批准（未知 choice 一律拒绝，不猜意图）")
            approvals = [item for item in decisions if item.get("choice") in APPROVE_CHOICES]
            if not approvals:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "no approval decision", "choices": [item.get("choice") for item in decisions],
                                 "accepted": list(APPROVE_CHOICES)},
                                next_="用 choice=approve 的决定重新批准")
            approval = approvals[0]
            # 摘要取自上面那次读（同一读数）：草稿/机械修订/replan 也用它，口径唯一。
            # 必填而不是"有才比"：留空的旧摘要能靠 subject 里的任务 id 混过，人答复之后 PRD
            # 再变也算批准（2026-11-24 复核 b-P1）。subject 含任务 id 退回**次级**绑定。
            declared_digest = approval.get("object_digest")
            if not declared_digest:
                raise TaskError("WF_APPROVAL_MISSING",
                                {"reason": "approval decision lacks object_digest (PRD digest)",
                                 "expected_prd_digest": prd_sha,
                                 "exits": ["用 `task-approve --draft --out <文件>` 生成骨架，"
                                           "再以 `--from-draft <文件> --quote <原话>` 转录",
                                           "或按 expected_prd_digest 手写摘要后重试"]},
                                next_="摘要必须在人看到的内容上固定：先出草稿（--out 落盘）再批准；"
                                      "入口不按批准时刻现算，避免人看 A、批准 B")
            if declared_digest != prd_sha:
                raise TaskError("WF_APPROVAL_MISSING",
                                {"reason": "approval decision does not cover the current PRD",
                                 "decision_digest": declared_digest, "current_digest": prd_sha,
                                 "expected_prd_digest": prd_sha,
                                 "exits": ["用当前 PRD 的摘要（expected_prd_digest）重写批准决定后重试"]},
                                next_="针对当前 PRD 重新出批准决定（object_digest 应为 expected_prd_digest）")
            declared_artifacts = approval.get("artifacts")
            _complexity_hint = (approval.get("plan") or {}).get("complexity")
            _artifact_names = (ALL_ARTIFACT_NAMES if _complexity_hint == "complex"
                               else ("prd.md",))
            if not isinstance(declared_artifacts, dict) or not declared_artifacts:
                raise TaskError("WF_APPROVAL_MISSING",
                                {"reason": "approval decision lacks plan artifacts",
                                 "expected_artifacts": {item["path"]: item["digest"]
                                                        for item in artifact_digests(
                                                            ctx.root, task, _artifact_names)},
                                 "expected_prd_digest": prd_sha,
                                 "exits": ["用 `task-approve --draft --out <文件>` 生成骨架，"
                                           "再以 `--from-draft <文件> --quote <原话>` 转录",
                                           "或按 expected_artifacts 手写后重试"]},
                                next_="产物摘要同样必须在人看到的内容上固定：先出草稿（--out 落盘）再批准")
            changed_artifacts = artifact_drift(ctx.root, task, declared_artifacts, _artifact_names)
            if changed_artifacts:
                raise TaskError("WF_APPROVAL_MISSING",
                                {"reason": "plan artifacts changed after the decision was drafted",
                                 "changed": changed_artifacts,
                                 "expected_artifacts": {item["path"]: item["digest"]
                                                        for item in artifact_digests(
                                                            ctx.root, task, _artifact_names)},
                                 "exits": ["按当前规划重新取 --draft 并请人确认后重试"]},
                                next_="重新生成草稿（task-approve --draft --complexity <light|complex>）并按当前规划请人确认；"
                                      "答复之后新增或改写 design/implement 同样算没看过")
            # 摘要只绑内容：两份任务 PRD 字节相同时，光凭摘要无法说是哪一项。subject 是
            # **次级绑定**，所以仍核任务 id——它不是展示字段，help 的措辞与之对应。
            if task_id not in str(approval.get("subject") or ""):
                raise TaskError("WF_APPROVAL_MISSING",
                                {"reason": "approval decision subject does not name this task",
                                 "subject": approval.get("subject"), "task": task_id,
                                 "expected_prd_digest": prd_sha,
                                 "exits": ["在 subject 写明任务 id 后重试"]},
                                next_="在 subject 写明任务 id（摘要相同不等于同一项任务）；"
                                      "`task-approve --draft` 已按此形态生成")
            _markup = plan_q_markup_problems(prd_text)
            if _markup:
                # 机制稿 §1.3：plan-q 提取失败（格式不可靠）的出口是 WF_SEMANTIC_DECISION，
                # 不是"模板占位未填"的 WF_TEMPLATE_INCOMPLETE——码表语义不能扩用。
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "plan-q markup malformed; questions cannot be extracted reliably",
                                 "problems": _markup,
                                 "exits": ["补齐 `-->` / ``` 后重新批准（未闭合格式会吞掉 plan-q）"]},
                                next_="修好 PRD 的注释/围栏闭合再重试批准")
            questions = extract_plan_questions(prd_text)
            q_errors = question_errors(questions)
            if q_errors:
                raise TaskError("WF_RECORD_INVALID", {
                    "problems": q_errors,
                    "exits": ["把 plan-q 编号改成从 1 连续（这是 PRD 编辑问题，不需要人裁）"]})
            near = near_plan_q_lines(prd_text)
            _hidden_q = plan_q_hidden_lines(prd_text)
            unanswered = unanswered_plan_questions(ctx.root, task, decisions)
            if unanswered:
                raise TaskError("WF_SEMANTIC_DECISION", {"unanswered": unanswered},
                                next_="在决定文件中逐条给出 plan-q 答复")
            block, errors = parse_plan_block(prd_text)
            if errors:
                raise TaskError("WF_TEMPLATE_INCOMPLETE", {"problems": errors})
            _reject_unconsumable_input_refs(block, task, ctx)
            _ambiguous, _pairs, _conflict_exits = human_id_conflict(block, task.get("execution"))
            if _ambiguous:
                raise TaskError("WF_TEMPLATE_INCOMPLETE", {
                    "problems": [{"ambiguous_human_ids": _ambiguous,
                                  "definition_owned": any(pair["definition_owned"] for pair in _pairs),
                                  "pairs": _pairs,
                                  "reason": "human-signed ids overlap: one decision would cover "
                                            "both items; give them non-overlapping ids"}],
                    "exits": _conflict_exits,
                })
            from . import templates as templates_mod

            markers = [{"kind": "required-field", "field": field} for field, _offset in
                       templates_mod.find_markers(prd_text)]
            markers += [{"kind": "required-value", "pointer": pointer}
                        for pointer in templates_mod.find_value_markers(block)]
            if markers:
                raise TaskError("WF_TEMPLATE_INCOMPLETE", {"unfilled": markers, "template": "prd.md"})
            from . import paths as paths_mod

            touch_errors = paths_mod.touch_path_errors(block.get("touch_paths") or [], ctx.root)
            if touch_errors:
                raise TaskError("WF_PATH_INVALID", {"invalid_touch_paths": [{"entry": entry, "reason": reason}
                                                                           for entry, reason in touch_errors]})
            block["touch_paths"] = [paths_mod.validate_glob(item) for item in block.get("touch_paths") or []]
            _step_problems = step_acceptance_problems(task.get("execution"), block)
            if _step_problems:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "instance step acceptance not mirrored in plan.acceptance",
                    "problems": _step_problems,
                    "exits": ["把定义步骤的 acceptance（同 id 与 verification_ids）写进 PRD 机读块的 acceptance，"
                              "再重新批准"]})
            _verification_problems = step_verification_problems(task.get("execution"), block, ctx.root, ctx=ctx, task=task)
            if _verification_problems:
                _exits = ["把定义步骤的 verification id 与 consume_at 写进 PRD 机读块的 verifications，"
                          "再重新批准"]
                if any(not isinstance(((item.get("stored_in") or {}).get("verification_id")), str)
                       for item in (task.get("execution") or {}).get("verifications") or []
                       if isinstance(item, dict) and (item.get("stored_in") or {}).get("verification_id") is not None):
                    _exits.insert(0, "定义声明的落点 id 不是字符串（旧快照坏值）：改定义后重新 prepare/run create；"
                                     "已固定实例先 `run terminate` 再重建")
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "instance step verifications not mirrored in plan.verifications",
                    "problems": _verification_problems,
                    "exits": _exits})
            # 四项条件先汇总，再定分级；人工指定只能降级且须给理由与证据
            extra = inputs.get("complexity_conditions") or {}
            proposed, reasons, hints = _complexity_proposal(ctx, task, block, extra)
            # 人已确认项：优先取决定文件里的 plan 块（人写的），请求 inputs 只作提议；
            # 未登记的键不丢弃，原样留痕并给出 unconfirmed_keys（新增人判项不必改结构）。
            plan_decision = approval.get("plan")
            if plan_decision is None:
                plan_decision = {}
            if not isinstance(plan_decision, dict):
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "decision.plan must be an object", "plan": plan_decision})
            unconfirmed = []
            for key, value in plan_decision.items():
                check = HUMAN_PLAN_KEYS.get(key)
                if check is None:
                    unconfirmed.append(key)
                    continue
                if not check(value):
                    raise TaskError("WF_RECORD_INVALID",
                                    {"reason": "invalid human-confirmed value", "key": key, "value": value})
            complexity = plan_decision.get("complexity") or inputs.get("complexity") or proposed
            if plan_decision.get("contract_changes") and complexity != "complex":
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "plan.contract_changes declares a contract change; complexity must be complex",
                    "contract_changes": plan_decision.get("contract_changes"),
                    "exits": ["把决定 plan.complexity 写成 complex（或删掉 contract_changes 声明）后重批",
                              "复杂分级会要求三件套与外部审查，不能按 light 推进"]})
            if complexity not in ("light", "complex"):
                raise TaskError("WF_USAGE_INVALID", {"reason": "complexity must be light|complex"})
            # 来源如实声明（2026-11-25 第四轮复审 F1）：决定与 inputs 都没有该值时，取值来自机器提议，
            # 旧实现记 "inputs" 会把"没有人确认过"写成"请求输入确认过"。
            if "complexity" in plan_decision:
                confirmed_source = "decision"
            elif inputs.get("complexity") is not None:
                confirmed_source = "inputs"
            else:
                confirmed_source = "proposed"
            # 复杂分级的载体只能是人的批准决定（设计稿 §4.3、机制稿 §2.3）：请求 inputs 是提议，
            # 机器提议更不是确认。只提示"归档会被拒"会让 AI 干完活才撞墙，这里在批准时即拒。
            if complexity == "complex" and confirmed_source != "decision":
                raise TaskError("WF_SEMANTIC_DECISION", {
                    "reason": COMPLEX_DECISION_REASON,
                    "complexity": complexity, "confirmed_source": confirmed_source,
                    "complexity_reasons": reasons,
                    "expected": {"plan": {"complexity": "complex"}},
                    "exits": ["用 `task-approve --draft` 生成骨架（已预填 `plan.complexity`），请人确认后按骨架写决定",
                              "手写决定时在 `plan.complexity` 写明分级；请求 inputs 只作提议，不构成人确认"],
                }, next_="补齐人的分级决定后重新批准")
            downgrade_entry = None
            if complexity == "light" and proposed == "complex":
                # 降级理由必须来自人写的决定 plan.downgrade，不能由请求 inputs 补（2026-11-30 盲审 5）；
                # inputs 里的 downgrade 被忽略，避免“人只批了 light、理由由模型输入补”绕过人签。
                downgrade = plan_decision.get("downgrade") or {}
                if not downgrade.get("reason") or not downgrade.get("evidence"):
                    raise TaskError(
                        "WF_SEMANTIC_DECISION",
                        {"reason": "complexity condition requires complex", "condition": reasons,
                         "downgrade_required": ["reason", "evidence"],
                         "exits": ["在批准决定的 plan.downgrade 里写 reason 与 evidence（人已确认的降级理由）后重批",
                                   "按复杂分级批准：补齐 design/implement 与审查环境"]},
                        next_="按人的降级决定补 plan.downgrade 后重新批准；不要用请求 inputs 补理由",
                    )
                # 降级条目属批准后追加事实，不进 plan 版本哈希域（机制稿 §1.1）
                downgrade_entry = {"downgrade": True, "reason": downgrade["reason"], "evidence": downgrade["evidence"]}
            artifact_problems = complex_artifact_problems(ctx.root, task, complexity)
            if artifact_problems:
                raise TaskError("WF_TEMPLATE_INCOMPLETE",
                                {"reason": "complex task requires complete design/implement",
                                 "complexity": complexity, "artifacts": artifact_problems,
                                 # 轻量任务批准时会把"未动过的模板占位"删掉（省目录噪音）；
                                 # 之后 replan 变复杂时它们就不在了——恢复来源必须写在这里，
                                 # 否则 AI 只能猜（2026-12-08 盲审 P4）。
                                 "restore_from": ".wf/templates/task/design.md、"
                                                 ".wf/templates/task/implement.md",
                                 "exits": ["从 `.wf/templates/task/` 复制 design.md / implement.md 到任务目录并填写必填段",
                                           "补完后重新跑 `task-approve --draft`（产物摘要变了，旧草稿会失配）"]},
                                next_="补回 design.md / implement.md（来源 `.wf/templates/task/`）后重新出草稿再批准")
            # TDD 生效值：决定 → 请求 inputs → 项目配置 → 发行缺省（唯一实现在 _resolve_tdd，
            # 草稿与正式批准共用，避免"草稿显示一个值、正式记另一个值"）。
            tdd, tdd_source = _resolve_tdd(ctx, plan_decision, task=task)
            version = compute_plan_version(ctx.root, task, block, complexity, reasons, tdd,
                                           artifact_names=artifact_names_for(task, complexity))
            if downgrade_entry is not None:
                reasons = reasons + [downgrade_entry]
            # 重新批准后按新面收回不再命中的自动策展：auto 条目是机制按**旧面**推导的，
            # 缩小范围后不该继续当必读（AI 自己写 purpose 的条目保留）。
            _pruned_curation = pruned_curation_entries(ctx, task, block.get("touch_paths") or [])
            if _pruned_curation:
                task["curation"] = [entry for entry in (task.get("curation") or [])
                                    if not (isinstance(entry, dict)
                                            and entry.get("path") in _pruned_curation)]
            artifacts = artifact_digests(ctx.root, task, artifact_names_for(task, complexity))
            snapshot = {"block": block, "artifacts": []}
            for entry in artifacts:
                try:
                    with open(join(ctx.root, entry["path"]), "r", encoding="utf-8") as handle:
                        snapshot["artifacts"].append({"path": entry["path"], "digest": entry["digest"],
                                                      "content": handle.read()})
                except OSError:
                    continue
            plan = dict(task.get("plan") or {})
            plan.update({
                "version": version,
                "approved_version": version,
                "artifacts": artifacts + [{"snapshot": snapshot}],
                "artifact_names": list(artifact_names_for(task, complexity)),
                "touch_paths": block["touch_paths"],
                "acceptance_digest": fingerprint.acceptance_digest(block["acceptance"]),
                "verifications": block["verifications"],
                "acceptance": block["acceptance"],
                "complexity": complexity,
                "complexity_reasons": reasons,
                # 条件③④ 的可算变化：只作提示，随批准留存；不参与版本哈希，也不要求人签降级。
                "complexity_hints": hints,
                "tdd": tdd,
                "tdd_applicability": block.get("tdd_applicability") or "code",
                "approval": approval,
                # 人工载体：谁的值、有哪些未登记的人判项（新增项不会静默消失）
                "confirmed_source": confirmed_source,
                # 审查环境声明：人/主会话在批准决定里写明可用 CLI；缺失时 warning 可见。
                "review_environment": ((plan_decision or {}).get("review_environment")
                                       or (task.get("plan") or {}).get("review_environment")),
                "human_inputs": plan_decision,
                "unconfirmed_keys": unconfirmed,
                "acceptance_ids": [item.get("id") for item in block["acceptance"] if isinstance(item, dict)],
            })
            task["plan"] = plan
            # 升为复杂时清掉轻量默认知识记录：旧默认不能替复杂任务完成知识处置
            # （2026-12-02 盲审 #5）。
            if complexity == "complex" and isinstance(task.get("knowledge"), dict) \
                    and task["knowledge"].get("default"):
                task["knowledge"] = None
            execution = task.setdefault("execution", {})
            human = execution.setdefault("human_decisions", [])
            for decision in decisions:
                if decision is not approval:
                    human.append(decision)
            task, action = _start_task_action(
                ctx, path, task, "task.transition", holder,
                {"task": task_id, "phase": "plan", "action": "approve", "plan_version": version},
                ["verify_block", "verify_touch_paths", "record_approval"],
            )
            projection = {"plan_version": version}
            from . import gates

            gates.write_receipt(task, "task.plan-approved", mode="once", projection=projection,
                                rule_version=ctx.rule_version(), evidence_refs=[records.plain_digest(approval)])
            task = _finish_task_action(
                ctx, path, task, "task.transition", holder,
                {"task": task_id, "phase": "plan", "action": "approve", "plan_version": version}, action,
            )
            # 轻量任务 PRD-only 的占位清理：批准已成功之后再做（2026-12-01 盲审 #2：
            # 删文件是批准后的清理，不是校验前的副作用——此前"含任一占位即删"跑在降级
            # 校验之前，人拒绝降级时已起草的 design/implement 已被删掉且不可恢复）。
            if complexity == "light":
                _removed_placeholders.extend(remove_untouched_template_artifacts(ctx, path))
        _warnings = _approval_warnings(complexity, confirmed_source, tdd, tdd_source,
                                       plan.get("review_environment"))
        if near:
            _warnings = (_warnings or []) + [
                "检测到未按规范起始行书写的 plan-q 行，未计入待决问题全集：" + "；".join(near[:3])
                + "；若它们是待决问题，请改成 `plan-q-<n>：` 起始行后重批"]
        if _hidden_q:
            _warnings = (_warnings or []) + [
                "检测到 HTML 注释/引用块里的 plan-q 行（不参与提取，批准界面看不到）：第 "
                + ",".join(str(item) for item in _hidden_q[:5])
                + " 行；若它们是待决问题，请移到可见起始行后重批"]
        # 直接验收项（无 verification_ids）要给出预警。这里保留条目本身：
        # 2026-12-13 冷启动实测——此前先投影成 id 字符串再对条目调 `.get()`，
        # 任何含直接验收项的 PRD 都会在**批准已落盘之后**抛 AttributeError（exit 70、
        # 无 code/next/facts），调用方只能靠状态页反推成败，重试还会重复写批准动作。
        _direct_items = [item for item in (block.get("acceptance") or [])
                         if isinstance(item, dict) and not item.get("verification_ids")]
        if _direct_items:
            _human_direct = [item for item in _direct_items
                             if not (item.get("observation_allowed") is True)]
            _ai_direct = [str(item.get("id")) for item in _direct_items
                          if item.get("observation_allowed") is True]
            if _human_direct:
                _warnings = (_warnings or []) + [
                    "存在无 verification_ids 的直接验收项：" + "、".join(
                        str(item.get("id")) for item in _human_direct)
                    + "；Check 时需要另行给人判决定（--decision-draft 可取骨架），本句只是预警"]
            if _ai_direct:
                _warnings = (_warnings or []) + [
                    "声明 observation_allowed 的直接验收项：" + "、".join(_ai_direct)
                    + "；Check 可直接提交 ai:<来源> + observation.paths/digests，不需要人签"]
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase="plan", task_id=task_id, action_id=task["action"]["id"],
                                     action_state=task["action"]["state"]),
            next_="人确认后开工：task-start",
            facts={
                "plan_version": version,
                "combined_replan": bool(replan_combined),
                "resolutions": resolution_records,
                "complexity": complexity,
                "complexity_reasons": reasons,
                # 条件③④ 的可算变化（提示档）：不改变分级，只让人在同一份批准里看见。
                "complexity_observations": hints,
                "confirmed_source": confirmed_source,
                "tdd": tdd,
                "tdd_source": tdd_source,
                "review_environment": plan.get("review_environment"),
                "removed_template_placeholders": _removed_placeholders,
                # 重新批准按新面收回的自动策展条目（空列表=没收回；通配面不可证时不收回）
                "curation_auto_pruned": _pruned_curation,
                "near_plan_q": near,
                # 2026-12-01（第七轮盲审 P5）：提取到的 plan-q 全集进 facts——人签"覆盖遗漏面"
                # 时可核对提取面（哪些编号被计入）；与 near_plan_q（近似行）互补。
                "plan_q": list(questions),
                "touch_paths": block["touch_paths"],
                "acceptance_digest": plan["acceptance_digest"],
                "verifications": [item.get("id") for item in block["verifications"]],
                # P2-5：配置了复评提示键就让它们真的出现（提醒复评复杂度，不自动分类）
                "complexity_hints": _complexity_hints(ctx.root),
            },
            warnings=_warnings,
        )


COMPLEXITY_HINT_KEYS = ("split_file_hint", "split_line_hint", "merge_line_hint",
                            "review_file_hint", "review_line_hint")


def _complexity_hints(root):
    """把配置里的复评提示键原样带出（机制稿 §8.1：提醒复评，不自动分类）。

    提示口径：读取活配置即可，不要求有效批准快照，也不参与门禁或任务默认值。
    """
    from . import config as config_mod

    config_data, problems = config_mod.load_project_config(root, allow_missing=True)
    hints = {}
    for key in COMPLEXITY_HINT_KEYS:
        value, problem = config_mod.value_of(config_data, problems, key)
        if value is not None and not problem:
            hints[key] = value
    return hints


# --------------------------------------------------------------------------
# 命令：task-start
# --------------------------------------------------------------------------


def _run_start_verifications(ctx, task):
    """开工时点的验证：`argv` 直接执行；`manual` 不执行，只登记"待人判"。

    **此前 manual 也走命令通道**（`_argv_ready` 拿不到 argv → `WF_VERIFICATION_UNREADY`），
    于是"规划校验接受 kind=manual + consume_at=start、开工必然报错"，AI 只能回 Plan 改
    已批准的验证声明——把一个合法声明变成规划缺陷（2026-11-23 五轮复审 b-3）。
    manual 的语义本来就是"人给结论"：开工只记一条 `human_required` 事实，真正的
    人判证据在 Check 阶段按既有规则（`check.py` 的 manual 分支要求 decision）强制。
    """
    from . import check as check_mod

    plan = task.get("plan") or {}
    referenced = check_mod._referenced_verification_ids(plan)
    # 开工时点就要核来源：`consume_at=start` 的验证如果上游产物/声明文件在批准后
    # 丢失，等到 Check 才拒绝会让已完成的实现返工（r3 后续审查 a.5）。复用步骤契约的
    # 同一核验（只喂 start 的声明，不引入第二套判据）。
    _execution = task.get("execution") or {}
    _step = _execution.get("step") or {}
    # 任务契约把验证声明放在 `execution.verifications`（`step_contract` 的唯一落点）。
    # R12（2026-12-12）：`step.verifications` 的旧落点不再读——wf 从未正式使用，不存在旧记录。
    _declared_verifications = _execution.get("verifications") or []
    _start_items = [item for item in _declared_verifications
                    if isinstance(item, dict) and item.get("consume_at") == "start"]
    if _step and _start_items:
        # `check_step_contract` 从 `execution.verifications` 读声明：probe 必须同形，
        # 否则核验读到空列表，开工仍会执行来源已失效的命令（r3 后续审查 a.4）。
        _probe = dict(task, execution={"step": dict(_step, actions=[], human_points=[]),
                                       "verifications": _start_items})
        _contract = check_mod.check_step_contract(ctx, _probe, plan, [])
        _source_problems = [item for item in _contract.get("problems") or []
                            if item.get("kind") == "declared_verification_not_in_plan"]
        if _source_problems:
            raise TaskError("WF_VERIFICATION_UNREADY", {
                "reason": "start-time verification source is not resolvable",
                "problems": _source_problems,
                "exits": ["恢复上游产物/声明文件后重跑 task-start",
                          "或回 Plan 调整该验证的消费时点与落点后重新批准"]})
    # 验证输入的存在性只在**消费时点**核（check 消费的输入由本任务 Check 产出时，
    # 开工时文件还不存在是正常状态；开工这里只核目录/不可读这类无法在消费前修复的问题）。
    # 可选且未被验收引用的验证不属于开工门禁（与执行/证据复核共用 `_must_run_verification`）。
    # 解析语义不在本入口重写：与批准期、Check 锚点、执行期共用 `check.declared_input_problems`
    # （此前这里另写一份"绝对路径用 os.path.isabs 接受"的判据，是 P01 的第三个消费面）。
    for verification in plan.get("verifications") or []:
        if not check_mod._must_run_verification(verification, referenced):
            continue
        if verification.get("consume_at") != "start":
            continue
        _input_problems = check_mod.declared_input_problems(ctx, verification, task)
        if _input_problems:
            raise TaskError("WF_VERIFICATION_UNREADY", {
                "reason": "declared verification input is not usable at its consume point",
                "verification": verification.get("id"),
                "problems": _input_problems,
                "exits": [item["fix"] for item in _input_problems if item.get("fix")],
            }, next_="先让声明的验证输入可用（或回 Plan 去掉该声明）再开工")
    results = []
    for verification in plan.get("verifications") or []:
        if verification.get("consume_at") != "start":
            continue
        # 可选（required=false）且未被验收项引用的补充验证不属于开工门禁：
        # 就绪/执行/证据复核三处共用 check._must_run_verification（2026-12-01 盲审 #6——
        # 此前开工只按 consume_at 收集，可选诊断缺工具就会让整个任务无法开工，
        # 而同一验证放在 Check 阶段按可选项处理）。
        if not check_mod._must_run_verification(verification, referenced):
            continue
        invocation = verification.get("invocation") or {}
        # 开工验证的输入内容身份必须在执行前固定：锁外跑完后若输入被别的动作改写，
        # 锁内重核会看到差异，不能沿用旧绿结果推进。
        _input_state = check_mod.start_verification_input_state(ctx, task, verification)
        if invocation.get("kind") == "manual":
            # 2026-12-05（批 3 C1）：manual 项也带声明摘要。此前它不带，而锁内复核对**全部**
            # 返回项比对 `definition_digest`（见下方"锁内不再重跑"段），于是 manual 项恒判过期
            # → 整组开工验证在项目锁外预跑：规划变动时拒绝重入，不在锁内重跑，
            # 一条慢命令就能让并发会话撞锁忙。摘要覆盖**整个验证项**（不只 criterion），
            # 因此 manual→argv 翻转也核得出来（证据核验只查 vid、不查 kind）。
            results.append({"verification_id": verification.get("id"), "kind": "manual",
                            "status": "human_required",
                            "criterion": invocation.get("criterion"),
                            "input_refs": _input_state["refs"],
                            "inputs": _input_state["inputs"],
                            "inputs_digest": _input_state["digest"],
                            "definition_digest": records.plain_digest(verification)})
            continue
        cwd = verification.get("cwd") or "."
        ready, reason = check_mod._argv_ready(ctx.root, invocation, cwd)
        if not ready:
            raise TaskError("WF_VERIFICATION_UNREADY",
                            check_mod.verification_unready_facts(
                                {"verification_id": verification.get("id"), "reason": reason}))
        workdir = ctx.root if cwd == "." else join(ctx.root, cwd)
        argv = list(invocation.get("argv") or [])
        # 开工验证在项目锁外执行：没有超时界的话，一条挂起的命令会阻塞本条命令，
        # 操作一起卡住（十四轮 a-3）。这里与 Check 用同一个配置键与同一套归因。
        # 配置非法时**必须报错**：静默退成"无超时"等于把配置契约变成建议，而这条命令
        # 就跑在项目锁内（十五轮 a-1）。只有"未配置"才是合法地无界。
        from . import check as _check_timeout_mod

        _raw_timeout = verification.get("timeout_seconds")
        if _raw_timeout is None:
            _timeout = _check_timeout_mod.verification_timeout(ctx.root, task=task)
        elif isinstance(_raw_timeout, bool) or not isinstance(_raw_timeout, int) or _raw_timeout < 0:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "verification.timeout_seconds must be an integer >= 0",
                             "verification": verification.get("id"), "got": _raw_timeout})
        else:
            _timeout = _raw_timeout or None
        try:
            # 与 Check 的验证执行同一环境口径（`check.clean_verification_env` 是唯一实现）：
            # 只移除 wf 注入的变量，项目自己的 `WF_*` 保留。
            _clean_env = check_mod.clean_verification_env()
            result = subprocess.run(argv, cwd=workdir, capture_output=True, text=True,
                                    check=False, timeout=_timeout, env=_clean_env)
        except subprocess.TimeoutExpired:
            raise TaskError("WF_CHECK_FAILED",
                            {"verification_id": verification.get("id"),
                             "reason": f"timed out after {_timeout}s",
                             "output": ""})
        results.append({"verification_id": verification.get("id"), "kind": "argv",
                        "exit_code": result.returncode,
                        "input_refs": _input_state["refs"],
                        "inputs": _input_state["inputs"],
                        "inputs_digest": _input_state["digest"],
                        # 执行时那条**声明**的摘要（原样取 plan 项，不重新拼装）：锁内据此
                        # 核对"跑过的就是当前声明的"（2026-12-05 复核：同 id 改命令不能沿用
                        # 旧结果；用重拼形式会让 cwd 归一差异把同一条命令误判成变过）。
                        "definition_digest": records.plain_digest(verification)})
        if result.returncode != 0:
            # 与 Check 阶段同一份遮罩（`check.redact_text` 是唯一实现在 check.py）：
            # 开工验证失败会把命令输出带进错误事实并原样回显给调用方/会话日志，
            # 不遮罩就等于**同一命令在 Check 有保护、在开工没有**（2026-11-23 六轮复审 a-2）。
            from . import check as _check_mod

            # 顺序必须是**先遮罩、后截断**：先截断会把长凭据的前缀（`Bearer `、键名）切掉，
            # 遮罩就找不到触发词，整段明文随错误回显（2026-11-23 七轮复审 a-1：
            # 1100 字符的虚构凭据在开工错误里残留 799 字符）。
            masked = _check_mod.redact_text((result.stdout or "") + (result.stderr or ""))
            raise TaskError(
                "WF_CHECK_FAILED",
                {"verification_id": verification.get("id"), "exit_code": result.returncode,
                 "output": masked[-800:]},
            )
    return results




def _start_verification_ids(task):
    """`consume_at=start` 且**必须执行**的验证 id 列表（机制稿 §7.1 的首个消费时点）。

    可选且未被验收引用的补充验证不在此列（与 `check._must_run_verification` 同一判据，
    2026-12-01 盲审 #6）：否则开工证据清单会要求一条根本不必执行的验证留下结果，
    同一验证放在 Check 阶段却按可选项处理。
    """
    from . import check as check_mod

    plan = task.get("plan") or {}
    referenced = check_mod._referenced_verification_ids(plan)
    return [item.get("id") for item in plan.get("verifications") or []
            if isinstance(item, dict) and item.get("consume_at") == "start"
            and check_mod._must_run_verification(item, referenced)]


def _start_verification_evidence(task, action):
    """动作内已固定下来的 start 期验证证据（`{verification_id: entry}`）。"""
    entries = (action or {}).get("inputs") or {}
    fixed = entries.get("start_verifications")
    if not isinstance(fixed, list):
        return {}
    return {item.get("verification_id"): item for item in fixed if isinstance(item, dict)}


def _missing_start_verification_evidence(task, action):
    """真实后置：每个 `consume_at=start` 验证都必须在动作内留下结果，缺即未完成。

    此前证据只进命令 facts（打印一次就没了），归档/复盘时无从核对「开工时那条验证真的跑过」；
    机制稿 §5.1 要求把跨记录写入固定在动作意图与后置里。
    """
    fixed = _start_verification_evidence(task, action)
    return [vid for vid in _start_verification_ids(task) if vid not in fixed]


def _block_overlapping_maintenance(ctx, task, requested=None):
    """与本次请求范围重叠的未结维护组阻断开工（机制稿 §4.5、§5.2 第⑩项）。

    `requested` 由开工入口传**本次批准版本**的触碰面（回 Plan 后旧快照不能再用）；
    其他调用方缺省按任务当前批准面。
    """
    from . import paths as paths_mod

    # 走统一读取：含可达提交查证，已提交的维护组自动派生 persisted（机制稿 §4.5）
    receipts = task_receipts(ctx.root)
    if requested is None:
        requested = approved_touch_paths(task)
    overlapping = []
    unverified = []
    for receipt in receipts:
        state = receipt["state"]
        if state not in ("applied_pending_commit", "pending_check"):
            continue
        for relative in receipt["facts"].get("paths") or []:
            if any(paths_mod.match_path(pattern, relative) for pattern in requested):
                item = {"operation": receipt["operation"], "path": relative, "state": state}
                if state == "pending_check":
                    item["reason"] = receipt["facts"].get("reason")
                    unverified.append(item)
                else:
                    overlapping.append(item)
                break
    if unverified:
        raise TaskError("WF_HISTORY_UNRESOLVED",
                        {"unverified_receipts": unverified,
                         "exits": ["只读核对维护回执与可达提交后重试",
                                   "回执不可核时由人核对现场；不要按文件齐全与否猜持久化"]},
                        next_="只读核对维护回执与可达提交后重试")
    if overlapping:
        raise TaskError("WF_WIP_UNRESOLVED",
                        {"overlapping_receipts": overlapping,
                         "exits": ["按回执登记路径提交（提交范围须覆盖该维护组）后重跑",
                                   "或把维护改动反向修正到变更前状态（HEAD 回到 before）后重跑；"
                                   "归属协商交人，不另设承接状态机"],
                         "next": "按登记路径提交或反向修正该维护组后重跑"},
                        next_="先处置与本任务触碰面重叠的维护组，再重跑 task-start")




def _mechanical_revision(ctx, path, task, holder, decision, decisions):
    """机械修订：校验两端同义后接一条等价链，不重复人批准（机制稿 §1.3）。"""
    from . import paths as paths_mod

    plan = dict(task.get("plan") or {})
    if task.get("status") == "archived":
        raise TaskError("WF_BINDING_MISMATCH", {"reason": "已归档任务不接受机械修订"})
    if not plan.get("approval") or not plan.get("approved_version"):
        raise TaskError("WF_APPROVAL_MISSING", {"reason": "机械修订需先有已批准版本"})
    # 人签必须绑定**人看过的那份 PRD**：`task-approve --draft` 会预填 object_digest，
    # 入口此前不核对——拿旧摘要（草稿生成之后 PRD 又改过）调用仍返回 WF_OK，
    # 等于把旧确认沿用到未确认的内容（2026-11-23 十轮复审 b-1）。
    declared_digest = decision.get("object_digest")
    prd_text, current_digest = read_prd_bytes(ctx.root, task)
    if not declared_digest:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "机械修订的决定缺少 object_digest（需绑定人看过的 PRD 摘要）",
                         "current_object_digest": current_digest,
                         "exits": ["重新生成草稿（task-approve --draft）后请人确认并重跑"]})
    if current_digest is None:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "无法核对 PRD 摘要（任务目录或 prd.md 不可读）",
                         "exits": ["核对任务目录与 prd.md 后重跑；必要时回 Plan 重新批准"]})
    if declared_digest != current_digest:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "决定的 object_digest 与当前 PRD 摘要不一致：人确认的不是这份内容",
                         "declared_object_digest": declared_digest,
                         "current_object_digest": current_digest,
                         "exits": ["重新生成草稿、请人按当前内容确认后重跑",
                                   "若内容实质变化，回 Plan 重新批准"]})
    declared_artifacts = decision.get("artifacts")
    if not isinstance(declared_artifacts, dict) or not declared_artifacts:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "机械修订的决定缺少 artifacts（签认要覆盖整套产物）",
                         "expected_artifacts": {item["path"]: item["digest"]
                                                for item in artifact_digests(ctx.root, task)},
                         "exits": ["重新生成草稿（task-approve --draft）后请人确认并重跑"]})
    changed_artifacts = artifact_drift(ctx.root, task, declared_artifacts)
    if changed_artifacts:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "规划产物在签认之后变过：等价链会把新方案并进旧签认",
                         "changed": changed_artifacts,
                         "exits": ["重新生成草稿、请人确认后再跑",
                                   "产物实质变化时回 Plan 重新批准"]})
    block, errors = parse_plan_block(prd_text)
    if errors:
        raise TaskError("WF_TEMPLATE_INCOMPLETE", {"problems": errors})
    from . import templates as templates_mod

    markers = [{"kind": "required-field", "field": field} for field, _offset in
               templates_mod.find_markers(prd_text)]
    markers += [{"kind": "required-value", "pointer": pointer}
                for pointer in templates_mod.find_value_markers(block)]
    if markers:
        raise TaskError("WF_TEMPLATE_INCOMPLETE", {"unfilled": markers, "template": "prd.md"})
    touch_errors = paths_mod.touch_path_errors(block.get("touch_paths") or [], ctx.root)
    if touch_errors:
        raise TaskError("WF_PATH_INVALID", {"invalid_touch_paths": [
            {"entry": entry, "reason": reason} for entry, reason in touch_errors]})
    touch_paths = [paths_mod.validate_glob(item) for item in block.get("touch_paths") or []]
    acceptance = fingerprint.acceptance_digest(block.get("acceptance") or [])
    current_verifications = block.get("verifications") or []
    approved_verifications = plan.get("verifications") or []
    # 等价域＝plan 版本绑定的全部语义面（机器块内）：触碰面、验收、验证声明、TDD 适用性。
    # 验证声明摘要与门禁侧共用 `fingerprint.verifications_digest`（唯一实现，2026-11-26 二轮审查）；
    # `tdd_applicability` 同批纳入——把它从 code 改成 docs 等于关掉红绿硬要求，不属排版/转义。
    current_applicability = block.get("tdd_applicability") or "code"
    approved_applicability = plan.get("tdd_applicability") or "code"
    if (sorted(touch_paths) != sorted(plan.get("touch_paths") or [])
            or acceptance != plan.get("acceptance_digest")
            or fingerprint.verifications_digest(current_verifications)
            != fingerprint.verifications_digest(approved_verifications)
            or current_applicability != approved_applicability):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "触碰面、验收、验证声明或 TDD 适用性发生变化，不属机械修订；回 Plan 重新批准",
                         "approved_touch_paths": plan.get("touch_paths"),
                         "current_touch_paths": touch_paths,
                         "approved_acceptance_digest": plan.get("acceptance_digest"),
                         "current_acceptance_digest": acceptance,
                         "approved_verifications": approved_verifications,
                         "current_verifications": current_verifications,
                         "approved_tdd_applicability": approved_applicability,
                         "current_tdd_applicability": current_applicability})
    conditions = [item for item in plan.get("complexity_reasons") or [] if not item.get("downgrade")]
    current_version = compute_plan_version(ctx.root, task, block, plan.get("complexity"),
                                           conditions, plan.get("tdd"),
                                           artifact_names=artifact_names_for(task))
    if current_version == plan.get("version"):
        return codes.result(
            "WF_OK",
            object={"id": task.get("id"), "name": task.get("title")},
            position_=codes.position(scope="task", phase="plan", task_id=task.get("id")),
            next_="无需衔接：当前规划版本未变化",
            facts={"mechanical": True, "plan_version": current_version},
        )
    plan["equivalences"] = list(plan.get("equivalences") or []) + [{
        "old_version": plan.get("version"),
        "new_version": current_version,
        "reason": decision.get("reason"),
        "source": decision.get("source"),
        "decision": decision,
    }]
    plan["version"] = current_version
    plan["artifacts"] = artifact_digests(ctx.root, task, artifact_names_for(task))
    plan["artifact_names"] = list(artifact_names_for(task))
    task["plan"] = plan
    execution = task.setdefault("execution", {})
    execution.setdefault("human_decisions", []).append(decision)
    inputs = {"task": task.get("id"), "action": "mechanical-revision",
              "old_version": plan["equivalences"][-1]["old_version"], "new_version": current_version}
    task, action = _start_task_action(ctx, path, task, "task.transition", holder, inputs,
                                      ["verify_synonymy", "record_equivalence"])
    task = _finish_task_action(ctx, path, task, "task.transition", holder, inputs, action,
                                          evidence_refs=[records.plain_digest(decision)])
    normalized = normalized_plan_version(task)
    return codes.result(
        "WF_OK",
        object={"id": task.get("id"), "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task.get("id"),
                                 action_id=task["action"]["id"], action_state=task["action"]["state"]),
        next_=("锚点与回执期次按归一版本保持不变；"
               + protocol_mod.next_for_task(
                   task, approved=_is_approved_plan(task, ctx.root))),
        facts={"mechanical": True, "old_version": plan["equivalences"][-1]["old_version"],
               "new_version": current_version, "normalized_version": normalized,
               "approved_version": plan.get("approved_version"),
               },
    )


def _apply_exclusion_entries(ctx, task, classified, entries, *, receipts=None):
    """把本次声明里的排除落进记录，并返回**重新分类**的结果。

    可排除 c 桶（面外外来改动）与 e 桶里未提交、本任务未提交过的路径（并行会话的
    同面改动）；`owner_task` 绑定归属证据（该任务未结束且批准面覆盖时内容变化只作提示），
    `action=release` 撤回旧排除；摘要按记录时的真实内容固定，校验不通过整批拒绝（零写入）。
    """
    from . import scope as scope_mod

    if not entries:
        return classified
    new_records, problems = scope_mod.exclusion_records(ctx.root, classified, entries)
    if problems:
        raise TaskError("WF_RECORD_INVALID",
                        {"problems": problems,
                         "exits": ["只排除未提交、且本任务未提交过的路径；撤回旧排除用 action=release",
                                   "面内并行会话的改动：先确认归属，再由人签 --workspace-exclusion"
                                   "（可写 owner_task 绑定归属证据；内容再变只作提示）",
                                   "本任务已提交的历史改动才用 task-attribute --commit <sha> 裁决归属"]})
    scope_mod.persist_exclusions(task, new_records)
    return scope_mod.classify_candidates(ctx.root, task, receipts=receipts)


EFFECTIVE_CONFIG_PATHS = (".wf/baseline.md", ".wf/project-config.json")


def _baseline_full_candidate(candidate):
    """候选提案身份是否同时覆盖基线与配置（files/digests/approved_at 齐全）。"""
    if not isinstance(candidate, dict):
        return False
    from . import paths as paths_mod

    def _canon(value):
        try:
            return paths_mod.normalize(str(value))
        except paths_mod.InvalidPath:
            return str(value)

    cover = {_canon(path) for path in candidate.get("files") or [] if isinstance(path, str)}
    raw_dig = candidate.get("digests") if isinstance(candidate.get("digests"), dict) else {}
    raw_time = (candidate.get("approved_at")
                if isinstance(candidate.get("approved_at"), dict) else {})
    digests = {_canon(key): value for key, value in raw_dig.items()}
    times = {_canon(key): value for key, value in raw_time.items()
             if isinstance(value, str) and value}
    return (set(EFFECTIVE_CONFIG_PATHS) <= cover
            and all(digests.get(path) and times.get(path)
                    for path in EFFECTIVE_CONFIG_PATHS))


def effective_baseline_config(root):
    """唯一实现：解析当前对普通任务生效的已批准基线/项目配置快照。

    生效判据（设计稿 §3、机制稿 §8.1）：
    - 首次接入必须有一条已批准 `baseline-apply` 同时覆盖 `.wf/baseline.md` 与
      `.wf/project-config.json`；该记录保证初始两份文件被同一份提案核验；
    - 之后每个文件取最近一次覆盖它的已批准记录（单文件 `baseline-apply` 可接续更新，
      不要求把另一份文件重新签一遍）；当前两份活文件分别等于各自最近批准摘要时生效；
    - 当前活文件偏离最近批准摘要时普通任务阻断，不读取未批准的 live 文件作为默认值；
    - 在途 initialize/bootstrap 只作为事实报告，不单独阻断已有有效批准且活文件未变的普通任务。

    返回字段至少包含：`effective`、`effective_source`、`approved_files`、
    `approved_digests`、`current_digests`、`changed_after_approval`、`pending_bootstrap`。
    """
    from . import paths as paths_mod

    def _canonical(value):
        try:
            return paths_mod.normalize(str(value))
        except paths_mod.InvalidPath:
            return str(value)

    current = {}
    for path in EFFECTIVE_CONFIG_PATHS:
        try:
            current[path] = (fingerprint.item(root, path) or {}).get("digest")
        except records.RecordInvalid:
            current[path] = None
    active, archived = _task_dirs(root)
    archived_set = set(archived)
    pending_bootstrap = None
    approvals = []
    for path in list(active) + list(archived):
        try:
            record = records.load_json(os.path.join(path, "task.json"))
        except records.RecordInvalid:
            continue
        if not isinstance(record, dict) or not eligibility.task_record(record)["schema_current"]:
            # 非当前 schema 的记录不参与生效证据（它本身会被 status/gate 判无效）。
            continue
        if (pending_bootstrap is None
                and record.get("kind") in ("initialize", "bootstrap")
                and eligibility.task_record(record)["recommendable"]):
            pending_bootstrap = {"id": record.get("id"), "kind": record.get("kind"),
                                 "status": record.get("status"), "phase": record.get("phase")}
        applied = record.get("baseline_apply")
        if not isinstance(applied, dict):
            continue
        files = [_canonical(item) for item in (applied.get("files") or [])
                 if isinstance(item, str)]
        raw_digests = applied.get("digests") if isinstance(applied.get("digests"), dict) else {}
        digests = {_canonical(key): value for key, value in raw_digests.items()}
        raw_times = applied.get("approved_at") if isinstance(applied.get("approved_at"), dict) else {}
        approved_at = {_canonical(key): value for key, value in raw_times.items()
                       if isinstance(value, str) and value}
        approvals.append({
            "at": str(applied.get("at") or ""),
            "record": record,
            "path": path,
            "archived": path in archived_set,
            "files": files,
            "digests": dict(digests),
            "approved_at": dict(approved_at),
            "last": (dict(applied.get("last")) if isinstance(applied.get("last"), dict)
                     else None),
            "full_approval": (dict(applied.get("full_approval"))
                              if isinstance(applied.get("full_approval"), dict) else None),
            "config_guard_digest": (str(applied.get("config_guard_digest") or "")
                                    or None),
        })
    def _approval_key(item):
        return (item["at"], str(item["record"].get("id") or ""), item["path"])
    def _file_approval_key(item, path):
        return (item["approved_at"].get(path, ""),
                str(item["record"].get("id") or ""), item["path"])

    approvals.sort(key=_approval_key)
    # 首次接入必须有一份同时覆盖基线/配置的批准；之后每个文件各自取最近一次
    # 覆盖它的批准（单文件 baseline-apply 可以接续更新，不要求重新签另一份文件）。
    def _full_cover(item):
        """首次完整批准必须来自**同一份提案**同时覆盖两文件（设计稿 §3、机制稿 §8.1）。

        `full_approval` 是最近一次同时覆盖两文件的完整提案身份；`last` 是最近一次
        提案（可能只是单文件更新）。后续单文件更新不得抹掉已成立的完整批准。
        缺当前必需字段的记录不是当前形状的完整批准证据（不按累计集合猜批准），
        由人重新 `baseline-apply` 当前内容。
        """
        return (_baseline_full_candidate(item.get("full_approval"))
                or _baseline_full_candidate(item.get("last")))

    full_approvals = [item for item in approvals if _full_cover(item)]
    latest_full = max(full_approvals, key=_approval_key) if full_approvals else None
    latest_by_path = {}
    for item in approvals:
        for path in EFFECTIVE_CONFIG_PATHS:
            if path not in item["files"] or not item["digests"].get(path):
                continue
            if not item["approved_at"].get(path):
                continue
            previous = latest_by_path.get(path)
            if previous is None or _file_approval_key(item, path) > _file_approval_key(previous, path):
                latest_by_path[path] = item
    approved_files = sorted(latest_by_path)
    approved_digests = {path: latest_by_path[path]["digests"][path]
                        for path in approved_files}
    changed = [path for path in EFFECTIVE_CONFIG_PATHS
               if path in approved_digests and approved_digests.get(path) != current.get(path)]
    current_guard = config.current_config_guard_digest(root)
    config_item = latest_by_path.get(".wf/project-config.json")
    config_prompt_only = bool(
        config_item and current.get(".wf/project-config.json") is not None
        and approved_digests.get(".wf/project-config.json") != current.get(".wf/project-config.json")
        and config_item.get("config_guard_digest")
        and current_guard == config_item.get("config_guard_digest"))
    effective = bool(latest_full is not None and all(
        current.get(path) is not None
        and path in latest_by_path
        and (approved_digests.get(path) == current.get(path)
             or (path == ".wf/project-config.json" and config_prompt_only))
        for path in EFFECTIVE_CONFIG_PATHS))
    effective_source = None
    if effective:
        _latest_path, latest = max(
            latest_by_path.items(), key=lambda pair: _file_approval_key(pair[1], pair[0]))
        effective_source = {
            "task": latest["record"].get("id"),
            "kind": latest["record"].get("kind"),
            "archived": latest["archived"],
            "at": latest["approved_at"].get(_latest_path) or None,
            "sources": {
                path: {
                    "task": item["record"].get("id"),
                    "kind": item["record"].get("kind"),
                    "archived": item["archived"],
                    "at": item["approved_at"].get(path) or None,
                }
                for path, item in latest_by_path.items()
            },
        }
    return {
        "effective": effective,
        "effective_source": effective_source,
        "approved_files": approved_files,
        "approved_digests": approved_digests,
        "current_digests": dict(current),
        "changed_after_approval": changed,
        "config_prompt_only": config_prompt_only,
        "pending_bootstrap": pending_bootstrap,
        "full_approval_source": ({
            "task": latest_full["record"].get("id"),
            "kind": latest_full["record"].get("kind"),
            "archived": latest_full["archived"],
            "at": latest_full["at"] or None,
        } if latest_full else None),
    }


def effective_config_problem_facts(state, *, entry=None):
    """把非生效状态转成统一的阻断 facts（出口：baseline-apply 或恢复原字节）。"""
    facts = {
        "effective": state.get("effective"),
        "effective_source": state.get("effective_source"),
        "approved_files": list(state.get("approved_files") or []),
        "approved_digests": dict(state.get("approved_digests") or {}),
        "current_digests": dict(state.get("current_digests") or {}),
        "changed_after_approval": list(state.get("changed_after_approval") or []),
        "pending_bootstrap": state.get("pending_bootstrap"),
        "full_approval_source": state.get("full_approval_source"),
    }
    if entry:
        facts["entry"] = entry
    if state.get("changed_after_approval"):
        facts["reason"] = "baseline/project config changed after approval"
        facts["changed"] = list(state.get("changed_after_approval") or [])
        facts["exits"] = [
            "把当前 `.wf/baseline.md` 与 `.wf/project-config.json` 重新纳入 `baseline-apply` "
            "提案并请人批准",
            "或把这两个文件恢复为已批准摘要对应的内容；普通任务不能使用未批准的草稿",
        ]
        facts["next"] = "先 baseline-apply 批准当前内容，或把文件恢复为已批准摘要对应的内容"
    elif state.get("pending_bootstrap"):
        pending = state["pending_bootstrap"]
        facts["reason"] = ("baseline/project config are only a draft: the active "
                           "initialize/bootstrap task has not approved both via baseline-apply")
        facts["task"] = pending.get("id")
        facts["kind"] = pending.get("kind")
        facts["missing"] = list(EFFECTIVE_CONFIG_PATHS)
        facts["exits"] = [
            "在该接入/初始化任务里把 `.wf/baseline.md` 与 `.wf/project-config.json` "
            "一起纳入 `baseline-apply --preview` 并请人批准",
            "或直接带 `--task <接入任务 id>` 继续它；批准前普通任务不能使用草稿基线",
        ]
        facts["next"] = "在接入/初始化任务里对两份文件执行 baseline-apply 并请人批准"
    else:
        facts["reason"] = ("baseline/project config have no human-approved "
                           "baseline-apply covering both files")
        facts["missing"] = list(EFFECTIVE_CONFIG_PATHS)
        facts["exits"] = [
            "用 `task-new --kind initialize|bootstrap` 建立接入任务，在其里 "
            "`baseline-apply --preview` 并请人批准基线与配置（首次接入必须同时覆盖两份文件）",
            "后续单文件更新可只对变化的文件执行 baseline-apply；当前缺少首次完整批准时先补完整提案",
        ]
        facts["next"] = "先建立并批准覆盖两份文件的 baseline-apply，再创建或推进普通任务"
    return facts


def _require_effective_config(root, entry):
    state = effective_baseline_config(root)
    if state.get("effective"):
        return state
    facts = effective_config_problem_facts(state, entry=entry)
    raise TaskError("WF_CAPABILITY_UNAVAILABLE", facts, next_=facts.get("next"))


def bootstrap_prerequisite(root):
    """普通任务创建/批准/开工前的自举前置（唯一实现）：有效基线/配置必须可用。

    所有普通任务入口共用 `effective_baseline_config()`：只有覆盖两份文件的已批准
    `baseline-apply` 且当前文件摘要仍与批准摘要一致才放行；在途 bootstrap 未批准新的
    baseline-apply 但活文件未变时，旧批准继续有效；活文件已偏离批准摘要时阻断。
    """
    state = effective_baseline_config(root)
    config_path = join(root, ".wf/project-config.json")
    baseline_path = join(root, ".wf/baseline.md")
    if not os.path.exists(config_path) or not os.path.exists(baseline_path):
        missing = ".wf/project-config.json" if not os.path.exists(config_path) else ".wf/baseline.md"
        return {
            "missing": missing,
            "reason": "ordinary task requires project config and baseline",
            "exits": ["新项目：`task-new --kind initialize` 建立基线/配置/spec 骨架后再建普通任务",
                      "存量项目：按项目既有配置补齐这两个文件，或先 `task-new --kind bootstrap` 接入"],
        }
    config_record, config_problems = config.load_project_config(root, allow_missing=True)
    _blocking_config = [item for item in config_problems if item.get("level") != "warning"]
    if _blocking_config:
        return {"reason": "project config is not usable", "problems": _blocking_config,
                "exits": [config.RESTORE_HINT], "next": config.RESTORE_HINT}
    if not state.get("effective"):
        return effective_config_problem_facts(state, entry="bootstrap_prerequisite")
    from . import scope as scope_mod

    _block, governance_problems = scope_mod.parse_governance(root)
    if _block is None or governance_problems:
        return {"reason": "project baseline governance block is not usable",
                "problems": governance_problems or ["governance block missing"],
                "exits": ["按 .wf/templates/baseline.md 补齐 wf-governance:v1 块（paths/reason/decided_by/decided_at）",
                          "再用 baseline-apply 预览+人批更新基线后重试"]}
    return None


def task_creation_prerequisite(root, kind, ignore_task_id=None):
    """创建任务前的自举前置（唯一实现）：`task-new` 与实例生成子任务共用同一判据。

    - ordinary：当前基线/配置必须已生效（见 `bootstrap_prerequisite`）；
    - initialize/bootstrap：同一时间只允许一个在途初始化/接入任务（`WF_TARGET_COLLISION`）。
    `ignore_task_id` 用于实例续做：中断续做已固定的任务 id 不与自己冲突。
    """
    if kind == "ordinary":
        prerequisite = bootstrap_prerequisite(root)
        if prerequisite:
            raise TaskError("WF_CAPABILITY_UNAVAILABLE", prerequisite,
                            next_=prerequisite.get("next") or
                            "先走 initialize（新项目）或 bootstrap（存量接入）自举；普通任务不设无基线旁路")
        return
    if kind not in ("initialize", "bootstrap"):
        return
    _inflight_bootstrap = []
    for _path, _other in iter_tasks(root):
        if not isinstance(_other, dict):
            continue
        if _other.get("kind") not in ("initialize", "bootstrap"):
            continue
        if ignore_task_id and str(_other.get("id")) == str(ignore_task_id):
            continue
        if not eligibility.task_record(_other)["recommendable"]:
            continue
        _inflight_bootstrap.append({"id": _other.get("id"), "kind": _other.get("kind"),
                                    "status": _other.get("status"),
                                    "phase": _other.get("phase")})
    if _inflight_bootstrap:
        raise TaskError(
            "WF_TARGET_COLLISION",
            {"reason": "another initialize/bootstrap task is in flight",
             "tasks": _inflight_bootstrap},
            next_="先完成/归档该自举任务，或直接带 `--task <id>` 继续它；不要并行建第二份基线")


def _ordinary_creation_guard_for_source(root, task):
    """替换/返工创建普通继任者前，复用普通任务创建的有效配置前置。

    按源任务的 kind 判定；旧 schema/合成夹具缺 kind 时不在这里补判，避免把旧对象
    重试测试误当成新普通任务创建。真实写入口已由 `write_scope` 拒绝旧 schema。
    """
    if isinstance(task, dict) and task.get("kind") in ("ordinary", "initialize", "bootstrap"):
        task_creation_prerequisite(root, "ordinary")


def git_readiness_problem(root):
    """开工前的 Git 就绪判据（唯一实现）：仓库存在且已有可解析的 HEAD。

    缺陷形态（2026-11-29 冷启动实测）：无 Git 或无 HEAD 时 `task-start` 只报
    `WF_CAPABILITY_UNAVAILABLE` + 通用出口「改用已交付路径」，没告诉人/模型下一步是
    「按安装清单提交框架骨架、产生首个 HEAD」。新项目主链因此停在第一步，只能读源码猜。
    出口只写事实与动作，不代设 Git 身份、不替人提交。
    """
    skeleton_exits = [
        "在项目根按 `.wf/install/installation.json` 的 assets/roots 把框架骨架提交为首个 HEAD"
        "（`.wf/`、`.gitignore` 与已投放的技能根；不卷入 README/LICENSE 等业务文件），再重跑 task-start",
        "无提交许可或 Git 身份缺失时停下报告「待就绪」；不要自行设置身份或丢弃工作",
    ]
    if not scope.has_git(root):
        return {"reason": "Git repository required", "missing": "git repository",
                "exits": ["在项目根 `git init` 后按安装清单提交框架骨架产生首个 HEAD"]
                         + skeleton_exits}
    if not scope.head(root):
        return {"reason": "no HEAD commit", "missing": "git HEAD", "exits": skeleton_exits}
    return None


def _mechanical_reentry_snapshot(task, entry_touch_paths):
    """可证明的机械修订重入：范围未变时复用旧快照，保留旧 Check 的锚点。

    条件全部可核：旧快照有 plan_version、当前 plan.version 是它经 mechanical 等价链
    得到的新版本、且新触碰面与旧快照逐条相同。任一不满足就返回 None（照常重拍快照）。
    """
    snapshot = task.get("entry_snapshot")
    plan = task.get("plan") or {}
    if not isinstance(snapshot, dict) or not snapshot.get("plan_version"):
        return None
    current = plan.get("version")
    if snapshot.get("plan_version") == current:
        return None
    if list(snapshot.get("touch_paths") or []) != list(entry_touch_paths or []):
        return None
    links = {}
    for link in plan.get("equivalences") or []:
        if (isinstance(link, dict)
                and (link.get("decision") or {}).get("choice") == MECHANICAL_REVISION):
            links[link.get("old_version")] = link
    cursor = snapshot.get("plan_version")
    seen = set()
    while cursor != current:
        if cursor in seen:
            return None
        seen.add(cursor)
        link = links.get(cursor)
        if not link:
            return None
        cursor = link.get("new_version")
    return snapshot


def _expand_touch_patterns(root, patterns):
    """把批准触碰面展开为实际路径集合；失败返回 None（不猜）。"""
    from . import paths as paths_mod

    patterns = [str(pattern) for pattern in (patterns or [])]
    literals = {pattern for pattern in patterns
                if not any(ch in pattern for ch in "*?[")}
    globs = [pattern for pattern in patterns if pattern not in literals]
    # 字面路径不需要扫全仓：即使仓库很大或暂时不是 Git 仓库，也能直接比较。
    if not globs:
        return literals
    limit = 8000
    try:
        tracked = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                                 capture_output=True, text=True, check=False)
        untracked = subprocess.run(["git", "-C", str(root), "ls-files", "-z",
                                    "--others", "--exclude-standard"],
                                   capture_output=True, text=True, check=False)
    except OSError:
        return None
    if tracked.returncode != 0 or untracked.returncode != 0:
        return None
    candidates = []
    for text in (tracked.stdout, untracked.stdout):
        candidates.extend(item for item in text.split("\0") if item)
        if len(candidates) > limit:
            return None
    matched = set(literals)
    for pattern in globs:
        if str(pattern) in candidates or os.path.lexists(os.path.join(str(root), str(pattern))):
            # 条目就是真实路径（如动态路由 `[id]`）：按字面只算它自己，不再让它按 glob
            # 命中 `i`/`d` 等同形文件（2026-12-10 复核）。
            matched.add(str(pattern))
            continue
        for candidate in candidates:
            if paths_mod.match_path(str(pattern), candidate):
                matched.add(candidate)
    return matched


def _touch_overlap_facts(ctx, task_id, task):
    """其他**在途**任务的批准触碰面与本任务相交的实际路径（只读事实，不阻断）。"""
    import glob as _glob

    mine = list(approved_touch_paths(task) or [])
    if not mine:
        return {"paths": [], "tasks": []}
    mine_literals = {pattern for pattern in map(str, mine)
                     if not any(ch in pattern for ch in "*?[")}
    mine_paths = _expand_touch_patterns(ctx.root, mine)
    mine_unexpanded = mine_paths is None
    if mine_unexpanded:
        # 无法展开通配面时仍比较双方的字面路径：大仓库里两个任务都点名同一个
        # `a.py` 是最高频的相交，不应因为别的宽 glob 超过扫描上限而整体漏报。
        mine_paths = mine_literals
    base = join(ctx.root, TASKS_REL)
    others = []
    unexpanded = []
    unreadable = []
    for path in sorted(_glob.glob(join(base, "*/task.json"))):
        try:
            other = records.load_json(path, None)
        except (records.RecordInvalid, OSError, UnicodeError) as exc:
            # 旁系记录损坏只作事实（不阻断当前任务的归档草稿）；记录路径与原因便于处置。
            unreadable.append({
                "task": os.path.basename(os.path.dirname(path)),
                "path": os.path.relpath(path, str(ctx.root)).replace(os.sep, "/"),
                "reason": str(exc),
            })
            continue
        if not isinstance(other, dict) or other.get("id") == task_id:
            continue
        if other.get("status") != "in_progress":
            continue
        try:
            other_patterns = approved_touch_paths(other) or []
        except Exception as exc:      # noqa: BLE001 — 旁系记录坏不阻断当前任务
            unreadable.append({"task": other.get("id"), "reason": str(exc)[:200]})
            others.append({"task": other.get("id"), "title": other.get("title"),
                           "paths": [], "paused": bool(other.get("paused")),
                           "unreadable": str(exc)[:200]})
            continue
        other_paths = _expand_touch_patterns(ctx.root, other_patterns)
        other_unexpanded = other_paths is None
        if other_unexpanded:
            other_paths = {pattern for pattern in map(str, other_patterns)
                           if not any(ch in pattern for ch in "*?[")}
        shared = sorted(mine_paths & other_paths)
        if shared:
            # 2026-12-12（R12）：绑定文件与 `binding_owners` 已删除——"谁在推进这个相交任务"
            # 不再是可读事实（wf 从未正式使用，也没有写者）。相交只报任务与路径，由人/对方
            # 显式对象核对进度。
            others.append({"task": other.get("id"), "title": other.get("title"),
                           "paths": shared, "paused": bool(other.get("paused"))})
        if other_unexpanded:
            unexpanded.append({"task": other.get("id"), "title": other.get("title"),
                               "paths": shared, "paused": bool(other.get("paused"))})
    result = {"paths": sorted({item for entry in others for item in entry["paths"]}),
              "tasks": others,
              "note": ("有在途任务与本次触碰面相交：同一文件的改动可能被两边都算作交付，"
                       "改之前先核对方进度（框架不替你互斥）" if others else None)}
    if mine_unexpanded or unexpanded:
        result["note"] = "unexpanded"
        result["patterns"] = sorted(mine)
        if mine_unexpanded:
            unexpanded.insert(0, {"task": task_id, "mine": True})
        result["unexpanded"] = unexpanded
        if any(not item.get("mine") for item in unexpanded):
            result["other"] = next(item["task"] for item in unexpanded
                                   if not item.get("mine"))
    if unreadable:
        result["unreadable"] = unreadable
    return result


def cmd_task_start(ctx, args):
    from . import gates, lock

    task_id = args.value("--task")
    from . import cli as _cli_mod
    exclusion_file = _cli_mod.resolve_input_path(args.value("--workspace-exclusion"))
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-start requires --task <id>"})
    exclusion_entries, exclusion_problems = scope.load_exclusion_declarations(
        exclusion_file, root=ctx.root)
    if exclusion_problems:
        raise TaskError("WF_RECORD_INVALID",
                        {"problems": exclusion_problems,
                         "exits": ["按问题清单修正声明文件（paths 只写具体路径，确认要带 by/at/quote/source）"]})
    task = _load_or_fail(ctx, task_id)
    write_scope(ctx, task_id)
    # 2026-12-05 收敛：开工验证在项目锁外执行（长构建不阻塞其他会话）。
    _guard_replace_successor_progress(ctx, task_id, task=task)
    # 仅对“正常可开工 + 无机制自动 curation”的任务走锁外；其余仍由锁内路径给出精确错误。
    start_results_outside = None
    # 锁外验证之前先做只读前置：未结案动作/归档/阶段/暂停/依赖/批准都不成立时，
    # 验证命令一条都不该跑（2026-12-05 复核）。
    _pre_task = _load_or_fail(ctx, task_id)
    _pending = actions.pending(_pre_task)
    if _pending and _pending.get("kind") != "task.create":
        raise TaskError("WF_ACTION_INCOMPLETE",
                        {"action": _pending.get("id"), "state": _pending.get("state")},
                        next_="按原意图恢复该动作")
    if _pre_task.get("status") == "archived":
        raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived"})
    if _pre_task.get("phase") != "plan" or _pre_task.get("status") not in ("not_started", "in_progress"):
        raise TaskError("WF_USAGE_INVALID", {
            "reason": "start requires plan phase",
            "status": _pre_task.get("status"), "phase": _pre_task.get("phase")})
    if _pre_task.get("paused") or _pre_task.get("suspended"):
        _facts, _next = pause_suspend_refusal(_pre_task, "再重跑 task-start")
        raise TaskError("WF_ACTION_INCOMPLETE", dict(_facts, reason="task is paused or suspended"),
                        next_=_next)
    if dependency_blockers(ctx.root, _pre_task):
        raise TaskError("WF_DEPENDENCY_UNMET", {"unmet": dependency_blockers(ctx.root, _pre_task)})
    if not (_pre_task.get("plan") or {}).get("approval"):
        raise TaskError("WF_APPROVAL_MISSING", {"reason": "plan not approved"})
    # 规划版本也在锁外先核：PRD 改了却没重新批准时，验证命令不该先跑一遍。
    _current_plan = current_plan_version(ctx.root, _pre_task)
    if _current_plan.get("error"):
        raise TaskError(_current_plan["error"][0], _current_plan["error"][1])
    if _current_plan.get("version") != (_pre_task.get("plan") or {}).get("version"):
        raise TaskError("WF_APPROVAL_MISSING",
                        {"approved": (_pre_task.get("plan") or {}).get("version"),
                         "current": _current_plan.get("version"),
                         "exits": ["规划有实质变化：回 Plan 重新批准（task-replan --decision 后 task-approve）",
                                   "只是排版/进度/说明改动：写 choice=机械修订 的决定文件后"
                                   "重跑 task-approve（接等价链，不重复人批准）"]})
    # 验证一律在锁外跑。spec 策展缺失是否阻断，取决于锁内会不会自动记"无命中"：
    # 先按同一判据算一次（只读），会记自动默认时不在这里拦——否则自动默认永远走不到
    # （2026-12-05 复核）。其余前置照常先拦，避免白跑验证。
    _auto_none = curation_default(ctx, _pre_task)
    # 具体命中由机制落成策展事实（锁内写），所以这里只核"读全/版本"这一半：
    # 读取都满足时，spec-loaded 的缺口只剩可自动登记的那部分，不在这里拦。
    _auto_matched = matched_curation_entries(ctx, _pre_task)
    _auto_spec = bool(_auto_matched) and spec_read_state(
        ctx, _pre_task, extra_curated=[entry["path"] for entry in _auto_matched])["complete"]
    _pre = gates.evaluate(ctx, _pre_task, "before_execute")
    _pre_blocking = [item for item in _pre
                     if item.get("status") == "missing"
                     and not (item.get("id") == "task.spec-loaded" and (_auto_none or _auto_spec))]
    if _pre_blocking:
        _facts = _blocking_facts(_pre_blocking)
        raise TaskError(_pre_blocking[0].get("code") or "WF_SEMANTIC_DECISION",
                        _facts, next_=_facts.get("next"))
    # 只读前置先于锁外验证：Git 未就绪/维护组重叠时，验证命令一条都不该跑。
    # 维护组按**当前批准版本**的触碰面核（回 Plan 后旧 entry_snapshot 已失效）。
    _requested_paths = list((_pre_task.get("plan") or {}).get("touch_paths") or [])
    if _pre_task.get("kind") == "ordinary":
        _prerequisite = bootstrap_prerequisite(ctx.root)
        if _prerequisite:
            raise TaskError("WF_CAPABILITY_UNAVAILABLE", _prerequisite,
                            next_=_prerequisite.get("next") or
                            "先走 initialize（新项目）或 bootstrap（存量接入）自举，再回本任务开工")
    _ready = git_readiness_problem(ctx.root)
    if _ready:
        raise TaskError("WF_CAPABILITY_UNAVAILABLE", _ready,
                        next_="先建立 Git 就绪（首个 HEAD 只含框架安装骨架）后重跑 task-start")
    _block_overlapping_maintenance(ctx, _pre_task, requested=_requested_paths)
    start_results_outside = _run_start_verifications(ctx, _pre_task)
    with lock.acquire(ctx.root, holder_hint="task-start", scopes=["spec", f"task:{task_id}"]):
        record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        # 开工验证在锁外执行；回锁后重核实例暂停/终态/游标与任务记录版本。
        _recheck_dynamic_scope(ctx, task, task_id)
        _guard_replace_successor_progress(ctx, task_id, task=task)
        if int(task.get("revision") or 0) != int(_pre_task.get("revision") or 0):
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "task record changed while start verifications ran",
                "task": task_id,
                "before_revision": int(_pre_task.get("revision") or 0),
                "current_revision": int(task.get("revision") or 0),
                "exits": ["按当前记录重新核对并重入 task-start",
                          "若实例已暂停/结束：先处理实例状态再开工"],
            }, next_="锁外验证期间任务记录已变化：按当前状态重入 task-start")
        pending = actions.pending(task)
        if pending:
            raise TaskError("WF_ACTION_INCOMPLETE", {"action": pending.get("id"), "state": pending.get("state")},
                            next_="按原意图恢复该动作")
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived"})
        if task.get("phase") != "plan" or task.get("status") not in ("not_started", "in_progress"):
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "start requires plan phase",
                "status": task.get("status"), "phase": task.get("phase"),
                "exits": ["已在 Execute：继续实施/Check，不要重跑 task-start",
                          "已在 Finish：走收工归档（wf-finish/archive）",
                          "要改规划：task-replan → task-approve → task-start"]})
        if task.get("paused") or task.get("suspended"):
            _facts, _next = pause_suspend_refusal(task, "再重跑 task-start")
            raise TaskError("WF_ACTION_INCOMPLETE", dict(_facts, reason="task is paused or suspended"),
                            next_=_next)
        blockers = dependency_blockers(ctx.root, task)
        if blockers:
            raise TaskError("WF_DEPENDENCY_UNMET", {"unmet": blockers})
        if not (task.get("plan") or {}).get("approval"):
            raise TaskError("WF_APPROVAL_MISSING", {"reason": "plan not approved"})
        current = current_plan_version(ctx.root, task)
        if current.get("error"):
            raise TaskError(current["error"][0], current["error"][1])
        if current.get("version") != (task.get("plan") or {}).get("version"):
            raise TaskError("WF_APPROVAL_MISSING",
                            {"approved": (task.get("plan") or {}).get("version"),
                             "current": current.get("version"),
                             "exits": ["规划有实质变化：回 Plan 重新批准（task-replan --decision 后 task-approve）",
                                       "只是排版/进度/说明改动：写 choice=机械修订 的决定文件后"
                                       "重跑 task-approve（接等价链，不重复人批准）"]})
        # 触碰面按机制稿 §2.3 从**当前批准版本**的 PRD 重提取；插单边界与随后的
        # entry_snapshot 必须用同一份新范围。回 Plan 后旧快照的范围已失效，不能拿它
        # 判断新方案会不会碰到别人的保留 WIP（否则会放过冲突或误卡已避开的新方案）。
        _prd_source, _prd_at_entry = read_prd_bytes(ctx.root, task)
        _plan_block, _block_errors = parse_plan_block(_prd_source)
        if _block_errors or not isinstance(_plan_block, dict):
            raise TaskError("WF_TEMPLATE_INCOMPLETE",
                            {"problems": _block_errors or ["plan block missing"]})
        from . import paths as paths_mod
        _touch_errors = paths_mod.touch_path_errors(_plan_block.get("touch_paths") or [], ctx.root)
        if _touch_errors:
            raise TaskError("WF_PATH_INVALID", {
                "invalid_touch_paths": [{"entry": item, "reason": reason}
                                        for item, reason in _touch_errors],
                "exits": ["把这些框架资产路径从 touch_paths 移除；改框架走 "
                          "`wf upgrade --export-deviations` → 源仓库修复发版 → 升级回项目"]})
        _entry_touch_paths = _dedupe_paths(_normalized_paths(_plan_block.get("touch_paths") or []))
        if task.get("kind") == "ordinary":
            prerequisite = bootstrap_prerequisite(ctx.root)
            if prerequisite:
                # 与 task-new 同口径（同一判据）：新项目冷启动要给可执行出口，不能只报"缺文件"让人猜
                raise TaskError("WF_CAPABILITY_UNAVAILABLE", prerequisite,
                                next_=prerequisite.get("next") or
                                "先走 initialize（新项目）或 bootstrap（存量接入）自举，再回本任务开工")
        ready = git_readiness_problem(ctx.root)
        if ready:
            raise TaskError("WF_CAPABILITY_UNAVAILABLE", ready,
                            next_="先建立 Git 就绪（首个 HEAD 只含框架安装骨架）后重跑 task-start")
        head = scope.head(ctx.root)
        _block_overlapping_maintenance(ctx, task, requested=_entry_touch_paths)
        # 轻量任务无命中规则时的机制默认：在门禁求值前落记录（事实进 facts，可核对）。
        curation_auto = curation_default(ctx, task)
        if curation_auto:
            task["curation_declared_none"] = curation_auto
            save_task(ctx.root, path, task)
        # 具体路径命中的规则：机制先登记（可推导事实），AI 只需读全；读到后判断
        # "不适用"仍可经 `task-curate --spec ... --purpose ...` 覆写 purpose。
        matched_curation = matched_curation_entries(ctx, task)
        if matched_curation:
            task["curation"] = list(task.get("curation") or []) + matched_curation
            save_task(ctx.root, path, task)
        # 先核前置条件再跑验证命令：缺 spec 读取记录时，命令跑过也白跑，
        # AI 处理完前置还得再跑一次（十六轮 b-4）。
        findings = gates.evaluate(ctx, task, "before_execute")
        spec_finding = next((item for item in findings if item.get("id") == "task.spec-loaded"), None)
        _spec_unparsed = ((spec_finding or {}).get("facts") or {}).get("unparsed") or []
        blocking = [item for item in findings if item["status"] == "missing"]
        if blocking:
            _blocking = _blocking_facts(blocking)
            raise TaskError(blocking[0]["code"] or "WF_SEMANTIC_DECISION",
                            _blocking, next_=_blocking.get("next"))
        ignored_foreign = []
        unattributed_new = []
        if task.get("kind") == "ordinary":
            receipts = task_receipts(ctx.root)
            classified = scope.classify_candidates(ctx.root, task, receipts=receipts)
            classified = _apply_exclusion_entries(ctx, task, classified, exclusion_entries,
                                                  receipts=receipts)
            # 与当前任务无关的外来未提交路径：默认忽略（设计稿 §4.2，2026-12-02 人裁）。
            # 只报告事实：不进交付集合、不参与指纹/审查/提交，也不要求人签排除声明；
            # 人明确要求处置时才走排除声明、提交、移走或具名承接。
            unattributed_new = list(classified.get("new_since_start") or [])
            ignored_foreign = [path for path in classified["buckets"]["c"]
                               if path not in unattributed_new]
            # 再入会用新快照重拍"开工前已存在"的基线；先处置，避免把开工后新增的面外路径
            # 洗成下一轮的既有状态（2026-12-02 六轮审查 b2）。首次开工没有旧快照，不受此限。
            # 2026-12-05：面外新路径只作事实（与 Check 同口径）——它不进交付/指纹/提交，
            # 也不该挡住重新开工；要交付仍须 expand。事实在下面的统一 facts 里回显。

            if classified["buckets"]["f"]:
                raise TaskError("WF_SCOPE_VIOLATION", {"out_of_scope": classified["buckets"]["f"]})
        elif exclusion_entries:
            # 初始化/接入任务不走 c 档门禁，排除声明在这里没有消费点：显式拒绝，不静默丢弃
            raise TaskError("WF_USAGE_INVALID",
                            {"reason": "工作区排除只适用于普通任务；该任务类型不使用 c 档门禁",
                             "kind": task.get("kind"),
                             "exits": ["去掉 --workspace-exclusion 后重跑",
                                       "该路径若确属本任务且已提交：用 task-attribute --commit <sha> 裁决归属；"
                                       "未提交的按批准触碰面归属"]})
        # 2026-12-04 人裁：多会话并行——**不再**要求“全项目唯一执行候选”。
        # 别的会话在自己的对象上执行与本任务无关；本任务只按自己的批准触碰面核对。
        # 2026-12-04 人裁：多会话并行是常态，**不再**在开工时按其他任务的保留 WIP 阻断
        # （设计稿 §4.4/机制稿 §6.4 的“插单窄例外”一并撤回）。本任务仍按自己的批准触碰面核对。
        # Re-entry/replan must keep the **first** entry baseline. Re-capturing the
        # current dirty set would turn this task's own earlier fix into "preexisting"
        # and let archive pass while the fix stays uncommitted (2026-12-06 review).
        _previous_entry = task.get("entry_snapshot") or {}
        _previous_preexisting = _previous_entry.get("preexisting_uncommitted")
        if isinstance(_previous_preexisting, list):
            _preexisting_paths = sorted({str(path) for path in _previous_preexisting if path})
            _preexisting_digests = dict(_previous_entry.get("preexisting_digests") or {})
        else:
            _preexisting_paths = sorted(scope.uncommitted_paths(ctx.root))
            _preexisting_digests = {path: scope.working_state(ctx.root, path)
                                    for path in _preexisting_paths}
        entry = {
            "plan_version": (task.get("plan") or {}).get("version"),
            "approval_ref": records.plain_digest((task.get("plan") or {}).get("approval")),
            "prd_digest": _prd_at_entry,
            "touch_paths": _entry_touch_paths,
            "head_at_entry": head,
            "entered_at": records.now_str(),
            # 预存脏文件清单（九轮审查 b-1）：触碰面说明"允许改哪里"，不证明"是谁改的"。
            # 开工前已存在的未提交路径命中触碰面时仍进交付面（e 桶），但由
            # classify_candidates 的 preexisting_in_scope 事实面单独列出并"事实上抛"；
            # 重入/重规划沿用首次快照，避免把本任务已写修复洗成 preexisting。
            "preexisting_uncommitted": _preexisting_paths,
            # 开工时刻的内容状态：路径没变但内容被本任务改写时，Check 仍能识别它
            "preexisting_digests": _preexisting_digests,
        }
        # 前置条件全部成立后才执行开工验证命令：失败/缺前置时命令没有白跑一次的机会
        # （十六轮 b-4）。锁外已跑过的结果直接复用；锁内不再重跑（并行写收敛）。
        if start_results_outside is not None:
            # 锁内重读了当前规划：锁外那条命令的定义必须仍与当前声明一致，否则重跑。
            _current_defs = {item.get("id"): records.plain_digest(item)
                             for item in (task.get("plan") or {}).get("verifications") or []
                             if isinstance(item, dict)}
            _stale = [entry for entry in start_results_outside
                      if entry.get("definition_digest") != _current_defs.get(entry.get("verification_id"))]
            if _stale:
                # 锁内不重跑慢验证（会占项目锁到命令超时）；规划在开工期间变化时退回重入。
                raise TaskError("WF_ACTION_INCOMPLETE",
                                {"reason": "verification definitions changed during task-start",
                                 "stale": _stale},
                                next_="规划在开工期间变化：重跑 task-start（锁外重新验证，不在锁内跑慢命令）")
            # 定义没变也要重核输入内容身份：锁外运行期间别的动作可能改写了验证读过的文件。
            # 输入变化时不得沿用旧绿结果推进；与规划变化一样退回重跑（不在锁内重跑慢命令）。
            from . import check as _start_check_mod

            _current_vers = {item.get("id"): item
                             for item in (task.get("plan") or {}).get("verifications") or []
                             if isinstance(item, dict)}
            _changed_inputs = []
            for _result_entry in start_results_outside:
                _vid = _result_entry.get("verification_id")
                _ver = _current_vers.get(_vid)
                if _ver is None:
                    continue
                _now_input = _start_check_mod.start_verification_input_state(ctx, task, _ver)
                if _result_entry.get("inputs_digest") != _now_input["digest"]:
                    _changed_inputs.append({
                        "verification_id": _vid,
                        "recorded": _result_entry.get("inputs_digest"),
                        "current": _now_input["digest"],
                        "inputs": _now_input["inputs"],
                    })
            if _changed_inputs:
                raise TaskError("WF_VERIFICATION_UNREADY", {
                    "reason": "verification inputs changed during task-start",
                    "changed": _changed_inputs,
                    "exits": [
                        "重跑 `task-start`：锁外按当前输入重新验证，不沿用旧绿结果",
                        "若输入本应稳定：恢复被改动的输入文件后再重跑 task-start",
                    ],
                }, next_="输入在开工验证期间发生变化：重跑 task-start（锁外按当前输入重新验证）")
            start_results = start_results_outside
        else:
            start_results = _run_start_verifications(ctx, task)
        _reused = _mechanical_reentry_snapshot(task, _entry_touch_paths)
        if _reused is not None:
            # 机械修订后范围未变：保留旧快照（含 prd_digest/head/entered_at），
            # 旧 Check 的 entry_snapshot_digest 与 plan_version 归一后仍匹配。
            entry = _reused
        task["entry_snapshot"] = entry
        if task.get("status") == "not_started":
            task["baseline_head"] = head
        task["status"] = "in_progress"
        task["phase"] = "execute"
        start_inputs = {"task": task_id, "to": "execute", "plan_version": entry["plan_version"],
                        "start_verifications": start_results}
        task, action = _start_task_action(
            ctx, path, task, "task.transition", holder, start_inputs,
            ["verify_approval", "resolve_start_verifications", "write_entry_snapshot", "transition"],
        )
        missing_evidence = _missing_start_verification_evidence(task, action)
        if missing_evidence:
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "start verifications not fixed in the action",
                             "missing": missing_evidence})
        rule_version = ctx.rule_version()
        for item in findings:
            if item["status"] != "satisfied":
                continue
            projection = gates.compute_P(ctx, task, item["id"], rule_version=rule_version)
            gates.write_receipt(
                task, item["id"], mode=item["mode"], projection=projection,
                rule_version=rule_version,
                evidence_refs=[f"task-start:{task_id}"],
            )
        missing_evidence = _missing_start_verification_evidence(task, action)
        if missing_evidence:
            # 结案前按真实后置重核：手工把步骤标 done 不能代替证据
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "start verifications missing before closing the action",
                             "missing": missing_evidence, "action": action.get("id")})
        task = _finish_task_action(
            ctx, path, task, "task.transition", holder, start_inputs, action,
        )
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase="execute", task_id=task_id,
                                 action_id=task["action"]["id"], action_state=task["action"]["state"]),
        next_="在批准触碰面内实施，然后 task-check",
        warnings=([] if not _spec_unparsed else [
            "spec 有不可解析条目（元数据/路径非法）：修 frontmatter（status=template|active|disabled 等）后重跑 task-start；"
            "在此之前不会自动记 curation none"]),
        # 快照完整落盘在 task.json；回显只给路径与摘要计数——全量逐路径摘要是锚点输入，
        # 打印它不是消费点，默认安装树下会把 14KB 噪声塞进上下文（2026-12-03 盲审）。
        facts={"baseline_head": task.get("baseline_head"),
               "entry_snapshot": dict(
                   entry,
                   preexisting_uncommitted=[
                       path for path in (entry.get("preexisting_uncommitted") or [])
                       if path not in scope.installed_asset_paths(ctx.root)],
                   preexisting_install_count=len(
                       [path for path in (entry.get("preexisting_uncommitted") or [])
                        if path in scope.installed_asset_paths(ctx.root)]),
                   preexisting_digests={
                       "count": len(entry.get("preexisting_digests") or {}),
                       "note": "逐路径摘要已存任务记录，Check 从记录读取；回显不重打全量"}),
               "entry_snapshot_digest": records.plain_digest(entry),
               "start_verifications": start_results, # 无关外来改动默认忽略（2026-12-02 人裁）：只报告，不阻断、不进交付；
               # 开工后新出现的面外路径单列（Check 会要求扩面/排除；开工入口只报告）
               "ignored_foreign": ignored_foreign,
               "unattributed_new": unattributed_new,
               # 人签排除后移出交付面的面内未提交路径（并行会话的同面改动；内容再变即回到 e）
               "excluded_in_scope": (classified.get("excluded_in_scope") or []
                                     if task.get("kind") == "ordinary" else []),
               "excluded_content_changed": (classified.get("excluded_content_changed") or []
                                            if task.get("kind") == "ordinary" else []),
               # 命中集与读取状态在开工即可见（机制稿 §2.3：start 只报事实、不提前阻断；
               # 2026-11-30 盲审 1-2 补：此前只在 Check 才看到 matched，开工显示 complete）。
               # 2026-12-04 盲审（r39 P3）：并行写入下两个在途任务的批准触碰面可能相交——
               # 这是可稳定计算且有明确消费点（会不会把别人的半成品算成我的交付）的事实，
               # 只作 facts 投影，不阻断（去向仍由人/AI 判断）。
               "touch_overlap": _touch_overlap_facts(ctx, task_id, task),
               "spec": (spec_finding or {}).get("facts"),
               "spec_unparsed": _spec_unparsed,
               "curation_default": (task.get("curation_declared_none")
                                    if isinstance(task.get("curation_declared_none"), dict)
                                    and task["curation_declared_none"].get("auto") else None),
               # 机制按具体命中自动登记的策展条目（可推导事实，不是 AI 的判断）。
               "curation_matched": [entry.get("path") for entry in matched_curation]}
    )


# --------------------------------------------------------------------------
# 命令：task-replan / task-pause / task-resume
# --------------------------------------------------------------------------


def _combined_replan_invalidate(ctx, path, task, holder, decision, task_id):
    """P4：task-approve 同批 replan 的失效段（判据与 cmd_task_replan 完全一致）。

    核不过返回原 task（调用方按"approval only in plan phase"旧路径拒绝）；
    核得过则打回 plan 阶段（旧批准进 approval_history、phase=plan），批准随后在本命令内继续。
    """
    subject = decision.get("subject")
    subject_text = ",".join(subject) if isinstance(subject, list) else str(subject or "")
    if task_id not in subject_text:
        return task
    current = current_plan_version(ctx.root, task)
    if isinstance(current, dict) and "error" in current:
        return task
    current_version = (current or {}).get("version")
    prd_digest_value = prd_digest(ctx.root, task)
    # 候选三值：已批准版本（草稿给出的值）、按当前 PRD 重算的版本、当前 PRD 摘要。
    # 同批 replan 常伴随 PRD 编辑，重算版本已经不是"被替换的那份批准"；只认它会把
    # 草稿的 plan_version 拒掉（2026-11-30 复核 A3）。
    candidates = [item for item in (normalized_plan_version(task), current_version,
                                   prd_digest_value) if item]
    if not candidates or decision.get("object_digest") not in candidates:
        return task
    plan = dict(task.get("plan") or {})
    history = list(plan.get("approval_history") or [])
    if plan.get("approval") or plan.get("approved_version"):
        history.append({"approval": plan.get("approval"),
                        "approved_version": plan.get("approved_version") or plan.get("version"),
                        "invalidated_at": records.now_str(),
                        "reason": "task-approve:combined-replan"})
    plan["approval_history"] = history
    plan["approval"] = None
    plan["approved_version"] = None
    task["plan"] = plan
    task["phase"] = "plan"
    task.pop("curation_declared_none", None)   # 触碰面将变化：旧声明不成立
    task, action = _start_task_action(ctx, path, task, "task.transition", holder,
                                      {"task": task_id, "to": "plan", "via": "combined-replan"},
                                      ["invalidate", "transition"])
    execution = task.setdefault("execution", {})
    execution.setdefault("human_decisions", []).append(decision)
    action = dict(action or {})
    refs = list(action.get("decision_refs") or [])
    refs.append(records.plain_digest(decision))
    action["decision_refs"] = refs
    task["action"] = action
    task = _finish_task_action(ctx, path, task, "task.transition", holder,
                                           {"task": task_id, "to": "plan", "via": "combined-replan"}, action)
    return task


def cmd_task_replan(ctx, args):
    if args.flag("--draft"):
        # 十六轮批V：规划变更决定草稿（object_digest 预填 PRD 摘要）。
        # 机械修订骨架已移到 task-approve --draft（a 组 a-2）：本命令正式执行只认
        # choice=replan——机械修订走 task-approve 的等价链，不重复人批。
        task_id = args.value("--task")
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "task-replan requires --task <id>"})
        digest = _prd_digest_for_task(ctx, task_id)
        entries = [
            {"source": "TODO human:<来源>", "at": records.now_str(),
             "subject": f"replan {task_id}", "object_digest": digest, "choice": "replan",
             "reason": "TODO（人填写：实质规划变化是什么）"},
        ]
        return _decision_draft_result(ctx, task_id, entries, command="task-replan",
                                      out=args.value("--out"), force=args.flag("--force"))
    from . import lock

    task_id = args.value("--task")
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-replan requires --task <id>"})
    # 打回 Plan 会让既有批准与 Check 失效，属"实质规划变更"：必须有人判证据
    # （机制稿 §2.2 的出口是"人澄清并重批"，第十五轮复审外部 P1）。
    decision_path = args.value("--decision")
    if not decision_path:
        raise TaskError("WF_USAGE_INVALID", {
            "reason": "task-replan 需要人判证据：--decision <文件>（choice=replan）",
            "exits": ["由人出具 choice=replan 的 Decision 后重试",
                      "继续沿用现有规划，不改回 Plan",
                      "如需放弃任务，用 task-abandon（同样需要 Decision）"],
        })
    from . import cli as cli_mod

    decisions = cli_mod._load_decision(decision_path)
    # a 组 a-2：机械修订的真实入口是 task-approve（等价链）；本命令只认 replan。
    # 拒绝时给出指向真实入口的出口，不再让人在不成立的动作上空转。
    _mechanical_misrouted = [item for item in decisions
                             if isinstance(item, dict) and item.get("choice") == MECHANICAL_REVISION
                             and not any(decisions_mod.accepts("replan", other.get("choice"))
                                         for other in decisions if isinstance(other, dict))]
    if _mechanical_misrouted:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "机械修订不经 task-replan（本命令只认 choice=replan）",
                         "choices": [d.get("choice") for d in decisions]},
                        next_="用 task-approve --task <id> --decision <文件> 提交 choice=机械修订 的决定"
                              "（等价链核验后不重复人批）")
    if not any(decisions_mod.accepts("replan", item.get("choice")) for item in decisions):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "决定文件里没有 choice=replan", "choices": [d.get("choice") for d in decisions]})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-replan", scopes=[f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived"})
        decision = next(item for item in decisions if decisions_mod.accepts("replan", item.get("choice")))
        # 同批未核实项处置（2026-12-07）：一次人签同时落档 `verify resolve` 与 replan 决定。
        # 单独入口仍可用；两处共用 `projection.apply_resolutions`，判据只有一份。
        resolution_entries = decision.get("resolutions")
        resolution_records = []
        if resolution_entries is not None:
            from . import projection as projection_mod

            resolution_records, resolution_problems = projection_mod.apply_resolutions(
                task, resolution_entries)
            if resolution_problems:
                raise TaskError("WF_RECORD_INVALID",
                                {"problems": resolution_problems,
                                 "exits": ["按 problems 修正 resolutions 后重跑（by/quote 必须由人给出）",
                                           "不改收窄时删掉 resolutions，只提交 replan 决定"]})
        # 决定必须指向本任务：subject 里要出现任务 id，或 object_digest 命中当前规划版本
        subject = decision.get("subject")
        subject_text = ",".join(subject) if isinstance(subject, list) else str(subject or "")
        current = current_plan_version(ctx.root, task)
        if isinstance(current, dict) and "error" in current:
            code, facts = current["error"]
            raise TaskError(code, dict(facts, reason="PRD 机读块不可解析，replan 无法核验当前规划",
                                       task=task_id))
        current_version = (current or {}).get("version")
        if task_id not in subject_text:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "replan 决定的 subject 未指向本任务", "task": task_id, "subject": subject,
                "exits": ["重出决定，subject 写明任务 id",
                          "继续沿用现有规划，不改回 Plan"],
            })
        prd_digest_value = prd_digest(ctx.root, task)
        candidates = [item for item in (current_version, prd_digest_value) if item]
        if not candidates:
            raise TaskError("WF_TEMPLATE_INCOMPLETE", {
                "reason": "无法从 PRD 重算规划版本，replan 不能以空摘要放行",
                "task": task_id,
                "exits": ["先修正 PRD 的机读块（wf-plan:v1）后重试", "继续沿用现有规划，不改回 Plan"],
            })
        if decision.get("object_digest") not in candidates:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "replan 决定的 object_digest 不等于当前规划版本或 PRD 摘要",
                "task": task_id, "object_digest": decision.get("object_digest"),
                "current_plan_version": current_version, "current_prd_digest": prd_digest_value,
                "exits": [f"用当前 PRD 摘要（{prd_digest_value}）或 plan.version（{current_version}）重出决定",
                          "继续沿用现有规划，不改回 Plan"],
            })
        # 实质规划变更：旧批准必须失效（机制稿 §2.2），但历史保留可追
        plan = dict(task.get("plan") or {})
        history = list(plan.get("approval_history") or [])
        if plan.get("approval") or plan.get("approved_version"):
            history.append({"approval": plan.get("approval"),
                            "approved_version": plan.get("approved_version") or plan.get("version"),
                            "invalidated_at": records.now_str(),
                            "reason": "task-replan"})
        plan["approval_history"] = history
        plan["approval"] = None
        plan["approved_version"] = None
        task["plan"] = plan
        task["phase"] = "plan"
        # 触碰面已变化：旧的“无相关规则”声明基于旧面，不再成立（2026-11-30 盲审 1-2）。
        cleared_none = task.pop("curation_declared_none", None) is not None
        task, action = _start_task_action(ctx, path, task, "task.transition", holder,
                                          {"task": task_id, "to": "plan"},
                                          ["invalidate", "transition"])
        # 消费证据：人判决定入执行记录，动作上留引用（机制稿 §1.1、§11.2）
        execution = task.setdefault("execution", {})
        execution.setdefault("human_decisions", []).append(decision)
        action = dict(action or {})
        refs = list(action.get("decision_refs") or [])
        refs.append(records.plain_digest(decision))
        action["decision_refs"] = refs
        task["action"] = action
        task = _finish_task_action(ctx, path, task, "task.transition", holder,
                                              {"task": task_id, "to": "plan"}, action)
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase="plan", task_id=task_id),
        next_="重新批准规划（task-approve）后 task-start 再入 Execute",
        facts={"note": "原有批准与检查留历史但当前无效；baseline_head 不变",
               "curation_declared_none_cleared": cleared_none,
               "resolutions": resolution_records},
    )


def cmd_task_pause(ctx, args):
    from . import lock

    task_id = args.value("--task")
    reason = args.value("--reason")
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-pause requires --task <id>"})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-pause", scopes=[f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived" or task.get("terminal"):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "object already ended", "status": task.get("status"),
                             "terminal": task.get("terminal")},
                            next_="对象结束后只报告结果；恢复未完成的归档动作走专用恢复分支")
        task["paused"] = True
        handoff = task.setdefault("handoff", {})
        handoff["pending"] = list(handoff.get("pending") or []) + ([{"reason": reason}] if reason else [])
        _pending_op = _pending_operation(task)
        if _pending_op is not None:
            # 暂停只改变任务的暂停状态；未完成动作的计划与动作快照原样保留。
            task = save_task(ctx.root, path, task)
            _projection = pending_operation_projection(ctx.root, task)
            return codes.result(
                "WF_OK", object={"id": task_id, "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                next_=pending_operation_next(task, _projection),
                facts={"paused": True, "pending_operation": _projection,
                       "action_preserved": (task.get("action") or {}).get("id")})
        task, action = _start_task_action(ctx, path, task, "task.pause", holder,
                                          {"task": task_id, "reason": reason}, ["pause"])
        task = _finish_task_action(ctx, path, task, "task.pause", holder,
                                              {"task": task_id, "reason": reason}, action)
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=("已暂停：下一对象直接 `task-new`，或带 `--task <id>` 指向已有对象；继续当前对象 `task-resume`；"
                               "要让另一会话接着做，直接带 `--task <id>` 继续（不需要交接、不需要绑定）；"
                               "未提交改动不影响暂停；只有要提交/移交/返还改动时才用 `stop`"),
                        facts={"paused": True})


def cmd_task_resume(ctx, args):
    from . import lock

    task_id = args.value("--task")
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-resume requires --task <id>"})
    write_scope(ctx, task_id)
    wip_changed = []
    with lock.acquire(ctx.root, holder_hint="task-resume", scopes=[f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived" or task.get("terminal"):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "object already ended", "status": task.get("status"),
                             "terminal": task.get("terminal")},
                            next_="对象结束后只报告结果；恢复未完成的归档动作走专用恢复分支")
        # 恢复前重核保留 WIP：保留路径必须仍在工作树或仍是本任务可见的未提交改动
        retained = wip_paths(task)
        if retained:
            dirty = set(scope.uncommitted_paths(ctx.root))
            # R42：按记录里的指纹（内容/类型/可执行位）核对是否发生变化，不只判存在
            changed = []
            for entry in (task.get("handoff") or {}).get("wip", {}).get("paths") or []:
                if not isinstance(entry, dict) or not entry.get("path"):
                    continue
                now = fingerprint.item(ctx.root, entry["path"])
                saved = {key: entry.get(key) for key in ("path", "exists", "kind", "executable", "digest")}
                if now != saved:
                    changed.append({"path": entry["path"], "saved": saved, "current": now})
            # 2026-12-12（R6）：保留 WIP 的内容变化只作**事实**，不再阻断恢复——人恢复任务
            # 就是为了接着干，内容变了正是"接着干"的常态。原指纹保留（不静默改写证据）。
            wip_changed = changed
            deleted_on_record = {entry.get("path") for entry in
                                 (task.get("handoff") or {}).get("wip", {}).get("paths") or []
                                 if isinstance(entry, dict) and entry.get("exists") is False}
            # 记录即删除且当前仍不存在：属「合法删除」，只要已提交即视为已处置
            vanished = [item for item in retained
                        if item not in dirty and not os.path.exists(join(ctx.root, item))
                        and item not in deleted_on_record]
            if vanished:
                raise TaskError("WF_WORKSPACE_UNRESOLVED",
                                {"reason": "retained WIP changed under the task", "paths": vanished},
                                next_="先核实保留路径的实际去向（提交/反向修正/承接）再恢复")
            still = [item for item in retained if item in dirty]
            if not still:
                # 保留 WIP 已实际处置（提交/反向修正/删除已持久化）：补写解除结论（不新增命令）
                wip = task.setdefault("handoff", {}).setdefault("wip", {})
                wip["resolved"] = {"choice": "resume-after-disposal",
                                   "evidence": {"paths": retained, "dirty": [],
                                                "deleted": sorted(deleted_on_record)},
                                   "at": records.now_str()}
        task["paused"] = False
        _pending_op = _pending_operation(task)
        if _pending_op is not None:
            # 恢复只清除暂停标记；未完成动作仍保留，下一步直接回到原规范更新入口。
            task = save_task(ctx.root, path, task)
        else:
            task, action = _start_task_action(ctx, path, task, "task.transition", holder,
                                              {"task": task_id, "action": "resume"}, ["resume"])
            task = _finish_task_action(ctx, path, task, "task.transition", holder,
                                                  {"task": task_id, "action": "resume"}, action)
    check = task.get("check") or {}
    # 恢复后的下一步必须点名**可执行入口**（"继续当前阶段"不是入口，普通 agent 只能去猜）。
    # 与 `status` 同一张位置表；批准口径也同一实现，避免已批准的任务被提示再批准。
    next_text = protocol_mod.next_for_task(
        task, approved=_is_approved_plan(task, ctx.root))
    _pending_proj = pending_operation_projection(ctx.root, task)
    if _pending_proj:
        next_text = pending_operation_next(task, _pending_proj) or next_text
    if wip_changed:
        next_text += ("；保留 WIP 的内容已变（事实）：按当前内容重核归属与范围；"
                      "要把记录更新成当前内容，再走一次 `stop`（保留记录不会被自动改写）")
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=next_text,
                        facts={# 交接/暂停后的恢复：既有 Check 若锚点未失效仍 usable，
                               # 接收方/恢复方可沿用（不强制重跑）；要新证据时再跑一次 task-check。
                               "check_usable_note": ("既有 Check 结果沿用（锚点未失效即有效，跨交接同样适用）；"
                                                      "需要新证据或旧 Check 已失效时重跑 task-check"
                                                      if check.get("result") else None),
                               **({"wip_changed": wip_changed} if wip_changed else {})})


# --------------------------------------------------------------------------
# 命令：task-curate / task-check / task-knowledge / task-retrospect / task-attribute
# --------------------------------------------------------------------------




def post_pass_adoption_precheck(ctx, task, payload):
    """R9 采纳的入口预检（不含新 Check 字段）：失败在 Check 执行前报，避免跑完才丢结果。"""
    from . import review as review_mod

    if not isinstance(payload, dict):
        raise TaskError("WF_RECORD_INVALID", {"reason": "post-pass adoption must be a JSON object"})
    try:
        round_no = int(payload.get("round"))
    except (TypeError, ValueError):
        raise TaskError("WF_RECORD_INVALID", {"reason": "post-pass adoption requires integer round"})
    decision = review_mod.latest_decision(task, round_no)
    if isinstance(decision, dict) and decision.get("verdict") == "pass" and not decision.get("anchor"):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "pass round lacks anchor; cannot bind adoption",
            "round": round_no,
            "exits": ["按当前格式重新 review-decide 生成带 anchor 的轮次记录"]})
    if not isinstance(decision, dict) or decision.get("verdict") != "pass":
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "post-pass adoption requires a decided pass round",
            "round": round_no,
            "verdict": (decision or {}).get("verdict"),
            "exits": ["先 review-decide 判定该轮为 pass", "改动超出建议范围时开新一轮审查"]})
    from . import gates as gates_mod

    reviews = task.get("reviews") or {}
    latest_round = int(reviews.get("last_round") or 0)
    if latest_round > round_no:
        evidence_rounds = gates_mod._newer_round_evidence(
            reviews, round_no, latest_round)
        if evidence_rounds:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "post-pass adoption cannot bind a round superseded by a newer evidence round",
                "round": round_no, "latest_round": latest_round,
                "latest_evidence_rounds": evidence_rounds,
                "exits": ["在新一轮判定后再采纳", "要改已定轮的结论请先完成最新轮"]})
    decided_rounds = sorted({int(item.get("round") or 0)
                             for item in review_mod.decision_rounds(task)})
    if decided_rounds and max(decided_rounds) != round_no:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "post-pass adoption must bind the latest decided round",
            "round": round_no, "latest_decided_round": max(decided_rounds),
            "exits": ["在最新一轮判定后记录 adoption", "要改已定轮的结论请开新一轮"]})
    finding_ids = payload.get("finding_ids")
    if not isinstance(finding_ids, list) or not finding_ids:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "post-pass adoption requires a non-empty finding_ids array"})
    # 身份是 (round, slot, finding_id)：同名 finding 可出现在多份报告里。
    # 严重性冲突时**拒绝并列出**，不按导入顺序取最后一个。
    severities = {}
    for entry in (task.get("reviews") or {}).get("imported") or []:
        if not isinstance(entry, dict) or int(entry.get("round") or 0) != round_no:
            continue
        if not review_mod.covered_by_pass_decision(task, entry):
            # 迟到/未纳入该轮 pass 判定的报告不能贡献采纳建议。
            continue
        report, cause, _reason = review_mod.read_imported_report(ctx, entry, task)
        if cause:
            continue
        for finding in (report or {}).get("findings") or []:
            if isinstance(finding, dict) and finding.get("id"):
                severities.setdefault(str(finding["id"]), []).append(
                    {"slot": entry.get("slot"), "severity": finding.get("severity")})
    for finding_id in finding_ids:
        rows = severities.get(str(finding_id)) or []
        if not rows:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "adoption names a finding that is not in this round's reports",
                "finding_id": finding_id, "round": round_no,
                "known": sorted(severities)})
        kinds = {row.get("severity") for row in rows}
        if len(kinds) > 1:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "same finding id has conflicting severities across reports; cannot adopt unambiguously",
                "finding_id": finding_id, "round": round_no, "occurrences": rows,
                "exits": ["按 (round, slot, finding_id) 分别处置后再采纳",
                          "只采纳严重性一致的建议项"]})
        severity = next(iter(kinds))
        if severity != "suggestion":
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "adoption only covers suggestions; blocking goes through the normal closing path",
                "finding_id": finding_id, "severity": severity, "occurrences": rows,
                "exits": ["按 blocking 关闭路径处置该 finding（修复 + 复核证据）",
                          "只采纳建议项，或开新一轮审查"]})
    basis = str(payload.get("basis") or "").strip()
    if not basis:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "post-pass adoption requires basis（写清只改了这些建议涉及的什么，无其它改动）"})
    return {"round": round_no, "finding_ids": [str(item) for item in finding_ids],
            "basis": basis, "decision": decision}


def post_pass_adoption_record(ctx, task, payload, check):
    """R9：把一条采纳记录绑定到 pass 轮、旧 Check 与新 Check。

    入口只核可核事实（见 precheck）；"改动是否真的只覆盖建议"由 basis 与人/Check 承担。
    """
    checked = post_pass_adoption_precheck(ctx, task, payload)
    decision = checked["decision"]
    round_no = checked["round"]
    passed_anchor = ((decision.get("anchor") or {}).get("check_anchor")
                     or decision.get("check_anchor"))
    current_anchor = ((check.get("anchor") or {}).get("check_anchor")
                      or check.get("check_anchor"))
    return {"round": round_no,
            "passed_check_id": decision.get("check_id"),
            "passed_anchor": passed_anchor,
            "check_id": check.get("id"),
            "anchor": current_anchor,
            "finding_ids": checked["finding_ids"],
            "basis": checked["basis"],
            "by": "ai:" + str((ctx.key() if hasattr(ctx, "key") else None) or "task-check"),
            "at": records.now_str()}


def apply_curation_records(task, records_):
    """把本次 Check 自动登记的策展条目重放到重读后的记录（幂等，按路径收敛）。

    与排除声明/步骤契约同型：prepare 与定稿都会重读盘上记录，内存态里的推导值必须
    显式重放，否则"机制登记过"只存在于那一次运行里（2026-12-07 复核）。
    """
    if not records_:
        return task
    existing = {entry.get("path") for entry in (task.get("curation") or [])
                if isinstance(entry, dict) and entry.get("path")}
    new_entries = [entry for entry in records_
                   if isinstance(entry, dict) and entry.get("path")
                   and entry.get("path") not in existing]
    if new_entries:
        task["curation"] = list(task.get("curation") or []) + new_entries
    return task


def cmd_task_curate(ctx, args):
    from . import lock

    task_id = args.value("--task")
    spec_path = args.value("--spec")
    specs_arg = args.value("--specs")
    purpose = args.value("--purpose")
    if not task_id or not purpose or (not spec_path and not specs_arg and not args.flag("--none")):
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "task-curate requires --task (--spec|--specs) --purpose, or --task --none --purpose"})
    if specs_arg and (spec_path or args.flag("--none")):
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--specs is exclusive with --spec and --none",
                         "exits": ["多条用 --specs <p1,p2,...>；单条用 --spec <path>；无命中用 --none"]})
    write_scope(ctx, task_id)
    if args.flag("--none"):
        if args.value("--spec"):
            raise TaskError("WF_USAGE_INVALID", {"reason": "--spec and --none are mutually exclusive",
                                                 "exits": ["只给 --spec 策展规则，或只给 --none 声明无适用规则"]})
        with lock.acquire(ctx.root, holder_hint="task-curate", scopes=["spec", f"task:{task_id}"]):
            _record, holder = action_holder(ctx)
            path = task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(path, "task.json"))
            _recheck_dynamic_scope(ctx, task, task_id)
            from . import spec as spec_mod

            planned = list((task.get("plan") or {}).get("touch_paths") or [])
            matched, _unparsed = spec_mod.match(ctx.root, planned) if planned else ([], [])
            task["curation_declared_none"] = {"at": records.now_str(), "purpose": purpose}
            task, action = _start_task_action(ctx, path, task, "task.curate", holder,
                                              {"task": task_id, "spec": None, "purpose": purpose}, ["record"])
            task = _finish_task_action(ctx, path, task, "task.curate", holder,
                                                  {"task": task_id, "spec": None, "purpose": purpose},
                                                  action, evidence_refs=[])
        facts = {"curation_declared_none": task["curation_declared_none"],
                 "matched": [entry.get("path") for entry in matched],
                 }
        if matched:
            # 声明不覆盖命中：start 不提前阻断（机制稿 §2.3），但必须让调用方看见；
            # Check 的覆盖核对仍会按命中逐条阻断（设计稿 §6.2）。
            facts["warning"] = {"reason": "declared_none_does_not_hold",
                                "matched": [entry.get("path") for entry in matched],
                                "note": "批准触碰面命中了 active 规则；--none 声明不成立，Check 会要求逐条策展"}
        next_ = ("已声明本任务无相关规则；Check 将按该声明放行 spec-loaded" if not matched else
                 "声明不成立：Check 会按命中逐条要求策展；先 task-curate --spec <路径> 再重跑")
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_=next_,
                            facts=facts)
    if specs_arg:
        raw_paths = [item.strip() for item in specs_arg.split(",") if item.strip()]
        if not raw_paths:
            raise TaskError("WF_USAGE_INVALID", {"reason": "--specs is empty"})
        with lock.acquire(ctx.root, holder_hint="task-curate", scopes=["spec", f"task:{task_id}"]):
            _record, holder = action_holder(ctx)
            path = task_dir(ctx.root, task_id)
            task = records.load_json(os.path.join(path, "task.json"))
            _recheck_dynamic_scope(ctx, task, task_id)
            if task.get("status") == "archived":
                raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived", "task": task_id},
                                next_="归档后只经人确认的 repair 修记录")
            from . import paths as paths_mod
            from . import spec as spec_mod

            curation = [entry for entry in task.get("curation") or []
                        if entry.get("path") not in {paths_mod.normalize(item) for item in raw_paths}]
            for raw in raw_paths:
                try:
                    normalized = paths_mod.normalize(raw)
                except paths_mod.InvalidPath as exc:
                    raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "spec": raw})
                if spec_mod.is_structure_file(normalized):
                    raise TaskError("WF_USAGE_INVALID",
                                    {"reason": "spec structure file is not a rule; no curation needed",
                                     "spec": normalized,
                                     "exits": ["直接 `spec --file <path>` 读取索引/骨架；它不参与规则匹配与策展"]})
                digest = records.file_digest(join(ctx.root, normalized))
                if digest is None:
                    raise TaskError("WF_PATH_INVALID", {"reason": "spec file missing", "spec": normalized})
                info = spec_mod.load_spec(ctx.root, normalized) or {}
                curation.append({"path": normalized, "digest": digest,
                                 "substantive_digest": spec_mod.rule_digest(info.get("metadata") or {}),
                                 "purpose": purpose,
                                 "selected_at": records.now_str(), "released": None})
            task["curation"] = curation
            inputs = {"task": task_id,
                      "specs": [entry["path"] for entry in curation if entry.get("path") in raw_paths],
                      "purpose": purpose}
            task, action = _start_task_action(ctx, path, task, "task.curate", holder, inputs, ["record"])
            task = _finish_task_action(ctx, path, task, "task.curate", holder, inputs, action,
                                                  evidence_refs=[entry["path"] for entry in curation
                                                                 if entry.get("path") in raw_paths])
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                            next_="逐条读取正文：wf.py spec --file <path>",
                            facts={"curation": curation, })

    with lock.acquire(ctx.root, holder_hint="task-curate", scopes=["spec", f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived", "task": task_id},
                            next_="归档后只经人确认的 repair 修记录")
        from . import paths as paths_mod

        try:
            normalized = paths_mod.normalize(spec_path)
        except paths_mod.InvalidPath as exc:
            raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "spec": spec_path})
        from . import spec as spec_mod

        if spec_mod.is_structure_file(normalized):
            raise TaskError("WF_USAGE_INVALID",
                            {"reason": "spec structure file is not a rule; no curation needed",
                             "spec": normalized,
                             "exits": ["直接 `spec --file <path>` 读取索引/骨架；它不参与规则匹配与策展"]},
                            next_="结构文件用 spec --file 读取即可，不要 task-curate")
        digest = records.file_digest(join(ctx.root, normalized))
        if digest is None:
            raise TaskError("WF_PATH_INVALID", {"reason": "spec file missing", "spec": normalized})
        info = spec_mod.load_spec(ctx.root, normalized) or {}
        curation = [entry for entry in task.get("curation") or [] if entry.get("path") != normalized]
        curation.append({"path": normalized, "digest": digest,
                         "substantive_digest": spec_mod.rule_digest(info.get("metadata") or {}),
                         "purpose": purpose,
                         "selected_at": records.now_str(), "released": None})
        task["curation"] = curation
        inputs = {"task": task_id, "spec": normalized, "purpose": purpose}
        task, action = _start_task_action(ctx, path, task, "task.curate", holder, inputs, ["record"])
        task = _finish_task_action(ctx, path, task, "task.curate", holder, inputs, action,
                                              evidence_refs=[normalized])
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_="读取正文：wf.py spec --file <path>",
                        facts={"curation": curation, })


# `gates.review_binding` 的阻断 token 里"结论本身没问题、只是引用报告失效"的那几档：
# 它们的正确出口是重新导入同一份报告，而不是重跑 Check 或换轮。名单只做文案分流，
# 不构成第二套判据（判定仍只在 `gates.review_binding`）。
_REFERENCE_BLOCKERS = frozenset({"digest_mismatch", "no_cited_reports"})


def check_next_hint(task, check, ctx=None):
    """Check 成功后的下一跳（唯一实现）：复杂任务先审查，light 直接收工。

    此前固定写 "finish"，模型要么读文档、要么撞一次 `WF_REVIEW_INVALID` 才知道要先
    `review-launch`（dogfood 的"首次学费"）。
    """
    if (check or {}).get("result") != "pass":
        return "Check 未通过：按 facts 与 wf-repair-loop 处置后重查"
    if _spec_pending_operation(task) is not None:
        return ("Check 已完成（结果保留），但存在未完成的 `spec-update` 局部恢复计划："
                f"先按原变更文件重入 `spec-update --task {task.get('id')} --changes <原变更文件>` "
                "完成或处置，再继续审查/收工；局部恢复不阻断 Check/暂停/恢复")
    hint = None
    # A3（三轮二审）：审查轮里仍有未关闭 blocking 时，下一跳不静默换到收工——
    # 可稳定计算（open_findings 唯一实现），让"修复→重查→再判"三步出现在 AI 必读的 next_。
    # 列表同时供 _binding 分支条件化：有未关闭 blocking 时不再说"可请人 finish"
    # （归档门禁会拦，同一条提示不能自相矛盾——2026-11-24）。
    open_blocking = []
    if ctx is not None:
        try:
            from . import review as _review_mod

            open_blocking = _review_mod.open_findings(ctx, task)["blocking"]
        except Exception:   # 投影失败不阻断下一跳本身
            open_blocking = []
    # 未关闭 blocking 的收敛动作只写一份：分支说"可以 finish"之前必须先满足它，
    # 否则同一条 next_ 会先叫人收工、再说 blocking 没关（归档门禁必拦）。
    blocking_fix = ""
    if open_blocking:
        rounds = sorted({int(item.get("round") or 0) for item in open_blocking})
        blocking_fix = (f"按处置规则关闭未关闭 blocking（轮次 {rounds}：在批准范围内修复 → "
                        "重跑 task-check → 用 review-launch 发起新一轮（内容变了旧轮不可重判）；"
                        "误报/重分类经复核登记 invalid 可同轮重判，见 wf-review-action）")
    mentions_blocking = False
    if (task.get("plan") or {}).get("complexity") == "complex":
        export_note = ""
        if ctx is not None:
            # 三轮三审 b2／四轮 b3：外发确认是 launch 的前置门禁——与门禁**同一判据**
            # （export_scope_problems：任务 + 材料类集合都要匹配），不是"有没有文件"。
            # 已有确认但范围不符（如早期只确认了部分材料类）同样前置提示，
            # 不让 AI 按 next_ 撞 WF_EXPORT_NOT_AUTHORIZED。
            try:
                from . import authorize as _authorize_mod
                from . import tasks as _tasks_mod_self

                _dir = _tasks_mod_self.task_dir(ctx.root, task.get("id"))
                if _dir:
                    _problems = _authorize_mod.export_scope_problems(
                        _dir, task.get("id"), ["diff", "requirement", "test_results"])
                    if _problems:
                        export_note = ("；发起前先取人外发范围确认：`authorize record` 一条 choice=export"
                                       "（task + materials 三类，同任务同材料类集合持续有效）")
            except Exception:   # 投影失败不阻断下一跳本身
                pass
        # 同锚点重跑 Check 时不该再要一轮审查（十二轮 b-3）：归档判据已按锚点复用，
        # next 文案必须同口径，否则 AI 会照提示白开一轮。
        _result = ((task.get("reviews") or {}).get("result") or {})
        # 只算当前锚点：结论锚点的比较已收进 `gates.review_binding`（含采纳后继续成立），
        # 这里再存一份就等于给了第二处"哪个锚点算绑定"的口径。
        _current = ((task.get("check") or {}).get("anchor") or {}).get("check_anchor")
        # 只有**门禁也认为绑定**时才敢请人收工：报告摘要失配时 gates.review_binding 会拒，
        # next_ 若仍说"直接 finish"就是把 AI 送进一次必然失败的归档（十三轮 a-3）。
        # 原轮尚未判定、且锚点仍是当前锚点：继续那一轮（取材料/导入/判定），不要重新发起
        # 在途轮是否已判定：判据与 review 侧统一（2026-11-24）——走 latest_decision
        # （rounds[] 为空时从存量 result 回退），不再直读 rounds[]。两处判据分裂时
        # 同一轮会同时得到"仍在进行"（本函数）与"已判定"（review-status/repair_scope）。
        _review_mod_decided = None
        try:
            from . import review as _review_mod_hint

            _review_mod_decided = _review_mod_hint.latest_decision
        except Exception:      # 投影失败退回旧判据，不阻断下一跳本身
            _review_mod_decided = None
        # 2026-12-08：只有**最新轮**能继续（结论只属于最新轮）。被新轮取代的未决旧轮
        # 判不了，把它当"在途"会把 AI 送回去继续一轮注定被判拒的审查。
        _launch_list = [item for item in ((task.get("reviews") or {}).get("launches") or [])
                        if isinstance(item, dict)]
        _latest_round = (max(int(item.get("round") or 0) for item in _launch_list)
                         if _launch_list else None)
        _open_round = None
        _superseded_rounds = []
        for _launch in _launch_list:
            _round = int(_launch.get("round") or 0)
            if _review_mod_decided is not None:
                _decided = _review_mod_decided(task, _round) is not None
            else:
                _decided = any(int(item.get("round") or 0) == _round
                               for item in ((task.get("reviews") or {}).get("rounds") or [])
                               if isinstance(item, dict))
            _anchor = (_launch.get("anchor") or {}).get("check_anchor")
            if _decided:
                continue
            if _latest_round is not None and _round != _latest_round:
                _superseded_rounds.append(_round)
                continue
            if _anchor and _anchor == _current:
                _open_round = _round
        # 绑定判定只有 `gates.review_binding` 一个来源（含**采纳后继续成立**的 R9 分支）。
        # 此前这里先用 `result.anchor == check.anchor` 预筛一遍，等于在核心判据之前另写
        # 一条同名判据：`task-check --post-pass-adoption` 合法采纳后门禁判 binding=True，
        # 而本函数因锚点已变仍提示「先 review-launch 发起一轮审查」（2026-12-13 案例 A）。
        _binding = False
        _binding_blockers = []
        if _result.get("verdict") == "pass":
            try:
                from . import gates as _gates_mod

                _binding_facts = _gates_mod.review_binding(ctx, task)
                _binding = bool(_binding_facts.get("binding"))
                _binding_blockers = list(_binding_facts.get("blockers") or [])
            except Exception:      # noqa: BLE001 — 只读判定失败就退回保守提示
                _binding = False
                _binding_blockers = []
        _waived = False
        if _result.get("verdict") == "unavailable":
            try:
                from . import gates as _gates_mod

                _waiver_facts = _gates_mod.review_waiver_binding(ctx, task)
                _waived = bool(_waiver_facts.get("binding"))
            except Exception:      # noqa: BLE001
                _waived = False
        # 在途轮是否可继续由「轮次 + 锚点」决定（十四轮 b-1）：launch 不改写 result.verdict
        # （v66），旧轮的 fail/pass 只是历史，不得把在途轮挤成"重新发起"——那会沿 dogfood
        # 的失败路径再造人工提醒与重复轮次。
        _open_launch = (next((item for item in ((task.get("reviews") or {}).get("launches") or [])
                              if isinstance(item, dict)
                              and int(item.get("round") or 0) == _open_round), None)
                        if _open_round is not None else None)
        _imported = []
        if _open_round is not None:
            from . import review as _review_mod_materials

            _imported = [item for item in ((task.get("reviews") or {}).get("imported") or [])
                         if isinstance(item, dict) and int(item.get("round") or 0) == _open_round]
        if _open_round is not None:
            hint = (f"第 {_open_round} 轮审查仍在进行且锚点未变（同内容重验）："
                    "继续这一轮——review-context 取材料（材料是纯派生数据，按当前 Check 重出）"
                    "→ 人跑 reviewer → 导入 → 判定；不要重新 review-launch")
            _impl = {_review_mod_materials.review_cli((_open_launch or {}).get("implementation_cli"))}
            _impl.discard(None)
            _reviewers = {_review_mod_materials.normalize_agent(item.get("agent") or item.get("slot"))
                          for item in _imported}
            if _impl & _reviewers:
                # 只是提示：同 CLI 的独立会话也算另一次审查，由人判断（review-flow「适用范围」）。
                hint = (f"第 {_open_round} 轮：已导入报告的审查署名与实施 CLI 相同："
                        "请确认这是另一次独立审查（换人/换会话）；判定本身不因它被拒，"
                        "独立性事实见 review-status 的 advisory")
            if _binding and open_blocking:
                hint = (f"第 {_open_round} 轮审查仍在进行且锚点未变（同内容重验）；"
                        "已有绑定当前锚点的 pass 结论（第 %s 轮；空新轮不改变绑定），"
                        "但 blocking 仍未关闭——先" % (_result.get("round") or "?")
                        + blocking_fix + "，才能" + protocol_mod.FINISH_NEXT
                        + "；新轮若导入报告/主会话复核/判定，旧 pass 将不再绑定")
                mentions_blocking = True
            elif _binding:
                hint = (f"第 {_open_round} 轮审查仍在进行且锚点未变（同内容重验）；"
                        "已有绑定当前锚点的 pass 结论（第 %s 轮；空新轮不改变绑定）："
                        "现在也可由人调用" % (_result.get("round") or "?") + protocol_mod.FINISH_NEXT
                        + "；第 %s 轮一旦有报告/主会话复核/判定，旧 pass 不再绑定，须按新轮结果处理"
                        % _open_round)
        elif _binding:
            if open_blocking:
                hint = ("已有审查结论绑定当前内容锚点，但 blocking 仍未关闭：先"
                        + blocking_fix + "，再" + protocol_mod.FINISH_NEXT
                        + "——未关闭的 blocking 会让归档门禁拦下")
                mentions_blocking = True
            else:
                hint = ("已有审查结论绑定当前内容锚点（同内容重跑）：可" + protocol_mod.FINISH_NEXT
                        + "；内容或规划再变才需要重新 review-launch")
                if _superseded_rounds:
                    # 旧轮未决但已被新轮取代：判不了，只可显式留档——如实说，别让人以为还差它。
                    hint += ("（第 %s 轮已被第 %s 轮取代：不在本轮结论内，也不需继续；"
                             "要保留可显式 review-import / review-status --round 查看）"
                             % ("、".join(str(r) for r in sorted(_superseded_rounds)),
                                _latest_round))
        elif _waived:
            if open_blocking:
                hint = ("人已豁免本轮不可用审查，但 blocking 仍未关闭：先" + blocking_fix
                        + "，再" + protocol_mod.FINISH_NEXT
                        + "——豁免不放行未关闭的 blocking")
                mentions_blocking = True
            else:
                hint = ("人已豁免本轮不可用审查（verdict 仍为 unavailable，豁免绑定当前 Check）：可"
                        + protocol_mod.FINISH_NEXT + "；内容或规划再变才需要重新审查/豁免")
        elif _result.get("verdict") == "pass" and set(_binding_blockers) & _REFERENCE_BLOCKERS:
            hint = ("已有审查结论，但引用报告已失效或不再绑定（摘要失配/文件被改）："
                    "重新导入同一份报告，或 review-launch 换一轮后再" + protocol_mod.FINISH_NEXT)
        else:
            hint = ("复杂任务：先 review-launch 发起一轮审查（reviewer 侧 skill `wf-review`），"
                    "导入/判定通过后再" + protocol_mod.FINISH_NEXT + export_note)
            if _superseded_rounds:
                hint += ("；第 %s 轮未判定但已被最新轮取代（旧轮不能重判），"
                         "只可显式留档，不要继续它"
                         % "、".join(str(r) for r in sorted(_superseded_rounds)))
            if open_blocking:
                hint += "；发起前" + blocking_fix
                mentions_blocking = True
    else:
        # 轻量任务本可直收工，但已有 blocking（返工/复核遗留）时先收口再 finish：
        # 否则 finish 必然撞归档门禁 C2。
        hint = ("结果可直接收工：" + protocol_mod.FINISH_NEXT if not open_blocking
                else "先" + blocking_fix + "，再" + protocol_mod.FINISH_NEXT)
        mentions_blocking = bool(open_blocking)
    if blocking_fix and not mentions_blocking:
        hint += "；注意：" + blocking_fix
    return hint


def _single_verification(ctx, task_id, verification_id):
    """`task-check --run-verification <id>`：只跑一条已批准验证并记一次运行（不判 Check）。

    三段与 Check 同型（锁内取记录 → 锁外跑 → 锁内写回），但**不重算锚点、不写 check**：
    这次的产物只是"一次运行的运行身份"，供 TDD 红证据消费。
    """
    from . import check as check_mod, cli as cli_mod, lock

    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-check run-verification", scopes=[f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = _require_task_dir(ctx, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        if (task.get("kind") in ("initialize", "bootstrap")
                and not task.get("baseline_apply")):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "initialize/bootstrap task needs an approved baseline-apply first",
                             "task": task_id,
                             "exits": ["先写 .wf/baseline.md、.wf/project-config.json、.wf/spec/ 骨架",
                                       "用 `baseline-apply --files <paths> --preview` 取 proposal_digest",
                                       "请人把 proposal_digest 写进批准决定后 `baseline-apply --decision`",
                                       "再重跑 task-check"]},
                            next_="先 baseline-apply 预览+人批首次基线内容，再 Check")
        if task.get("status") != "in_progress":
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "check requires in_progress", "status": task.get("status"),
                             "exits": ["任务未开工：先 task-start（已批准规划）",
                                       "任务已暂停/挂起：先恢复到 in_progress",
                                       "任务已归档/放弃：不能重跑 Check"]})
        if task.get("paused") or task.get("suspended"):
            _facts, _next = pause_suspend_refusal(task, "再重跑 task-check --run-verification")
            raise TaskError("WF_ACTION_INCOMPLETE", dict(_facts, reason="task is paused or suspended"),
                            next_=_next)
        # 单项验证只执行**当前仍有效批准**里的命令：task-replan 已清批准后，旧规划的命令
        # 不能继续被执行并留痕（2026-12-02 盲审 #5）。
        if not _is_approved_plan(task, ctx.root):
            raise TaskError("WF_APPROVAL_MISSING", {
                "reason": "single verification run requires a current approved plan",
                "phase": task.get("phase"),
                "exits": ["重新 `task-approve` 批准当前规划后再跑",
                          "replan 后的新规划先完成批准，再跑 --run-verification"],
            }, next_="`task-approve`：先重新批准规划")
    try:
        _task_after, entry = check_mod.run_single_verification(ctx, task, verification_id)
    except check_mod.CheckError as exc:
        raise TaskError(exc.code, exc.facts)
    with lock.acquire(ctx.root, holder_hint="task-check run-verification", scopes=[f"task:{task_id}"]):
        holder = action_holder(ctx)[1]
        path = _require_task_dir(ctx, task_id)
        fresh = records.load_json(os.path.join(path, "task.json"))
        if check_identity(fresh) != check_identity(task):
            raise TaskError("WF_CHECK_STALE",
                            {"reason": "运行期间任务记录的判定身份发生变化",
                             "exits": ["按当前状态重跑该次验证"]})
        execution = dict(fresh.get("execution") or {})
        runs = [item for item in execution.get("verification_runs") or [] if isinstance(item, dict)]
        runs.append(entry)
        execution["verification_runs"] = runs
        fresh["execution"] = execution
        fresh, action = _start_task_action(ctx, path, fresh, "task.verify_run", holder,
                                          {"task": task_id, "verification": verification_id,
                                           "status": entry.get("status")},
                                          ["run", "record"])
        fresh = _finish_task_action(ctx, path, fresh, "task.verify_run", holder,
                                              {"task": task_id, "verification": verification_id,
                                               "status": entry.get("status")}, action,
                                              evidence_refs=[entry.get("evidence_ref") or verification_id])
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": fresh.get("title")},
        position_=codes.position(scope="task", phase=fresh.get("phase"), task_id=task_id,
                                 action_id=fresh["action"]["id"], action_state=fresh["action"]["state"]),
        next_=("这次运行已记录（不产生 Check 结论）：按退出事实决定下一步；"
               "红证据可直接引用它，最终仍要跑 task-check 得到绿证据"),
        facts={"task": task_id, "verification": verification_id,
               "run": entry, "runs": len(execution["verification_runs"]),
               "check": fresh.get("check"), "anchor_unchanged": True,
               },
    )


def _draft_scope(ctx, task, exclusion_file):
    """草稿与正式 Check 用同一排除感知的任务/分类（六轮 b4）。

    正式入口先 `persist_exclusions` 再重分类、再用带排除的任务算锚点；草稿在**副本**上
    走同一序列，不落盘。返回 `(working_task, classified)`；无排除时原样返回。
    """
    import copy

    if not exclusion_file:
        return task, None
    entries, problems = scope.load_exclusion_declarations(exclusion_file, root=ctx.root)
    if problems:
        raise TaskError("WF_RECORD_INVALID",
                        {"problems": problems,
                         "exits": ["按问题清单修正声明文件（paths 只写具体路径，确认要带 by/at/quote/source）"]})
    receipts = task_receipts(ctx.root)
    working = copy.deepcopy(task)
    classified = scope.classify_candidates(ctx.root, working, receipts=receipts)
    classified = _apply_exclusion_entries(ctx, working, classified, entries, receipts=receipts)
    return working, classified


def _prepared_check_matches(prepared, state):
    """两段式 Check 的复用判据：锚点与内容摘要都一致才算同一对象。"""
    return (isinstance(prepared, dict)
            and prepared.get("anchor") == state.get("anchor")
            and prepared.get("content_digest") == (state.get("parts") or {}).get("content_digest"))


def _plan_is_light(ctx, task_id):
    """已批准规划是否为 light：轻量任务的双轴自评可内联一句或省略（设计稿 §1.3）。"""
    directory = task_dir(ctx.root, task_id) if task_id else None
    if not directory:
        return False
    record = records.load_json(os.path.join(directory, "task.json")) or {}
    return ((record or {}).get("plan") or {}).get("complexity") == "light"


def prepare_next_text(commands, complexity=None, tdd=False):
    """`task-check --prepare` 之后的下一步（纯函数，便于单测）。

    准备段的价值是把验证证据**先存下来**，但下一步必须反映实际结果：
    - 声明的本地输入缺失（脚本可能退回默认样本而 exit 0）→ 这次绿不是对本次交付的验证，
      补齐输入后重跑准备段，不写结论；
    - 必需验证失败/未跑 → 先定位修复，不写必然作废的结论（定稿复用同一批结果）；
    - 都通过 → 复杂任务写双轴 notes 再定稿；**轻量任务不需要 notes**，可直接定稿。
    """
    items = [item for item in commands or [] if isinstance(item, dict)]
    input_gaps = [item for item in items if item.get("input_problems")]
    failures = [item for item in items if item.get("status") != "passed"]
    blocked, seen_ids = [], set()
    for item in input_gaps + failures:
        key = item.get("verification_id") or id(item)
        if key in seen_ids:
            continue
        seen_ids.add(key)
        blocked.append(item)
    if blocked:
        gap_ids = sorted({str(item.get("verification_id")) for item in input_gaps
                          if item.get("verification_id")})
        fail_ids = sorted({str(item.get("verification_id")) for item in failures
                           if item.get("verification_id")})
        reasons = []
        if gap_ids:
            reasons.append(f"缺少声明的本地输入（{'、'.join(gap_ids)}；脚本可能已回退默认样本而 exit 0，"
                           "这次结果不是对本次交付的验证）")
        if fail_ids:
            reasons.append(f"验证未通过（{'、'.join(fail_ids)}）")
        return (f"准备阶段：{'；'.join(reasons)}。先补齐输入并定位修复，再重跑 `task-check --prepare` "
                "取证；不要先写审查结论——定稿会按同一批结果判失败",
                [{"verification_id": item.get("verification_id"), "status": item.get("status"),
                  **({"input_problems": item.get("input_problems")} if item.get("input_problems") else {}),
                  "evidence_ref": item.get("evidence_ref")} for item in blocked])
    if complexity == "light" and not tdd:
        return ("验证已准备；轻量任务可直接 `task-check --finalize`（无需双轴 notes；"
                "同一锚点下不重跑）", [])
    if complexity == "light" and tdd:
        return ("验证已准备；轻量任务可免双轴自评，但已批准的 TDD 仍需红绿证据："
                "用 `task-check --review-notes-draft` 生成 notes（红绿引用已预填），"
                "补确认后 `task-check --finalize`（同一锚点下不重跑）", [])
    return ("验证已准备；写好双轴 notes 后带 --review-notes 重跑 task-check --finalize"
            "（同一锚点下不重跑）", [])


def cmd_task_check(ctx, args):
    """Check 的固定五步（机制稿 §3.5），**验证命令在锁外执行**（机制稿 §4.1）。

    短锁读取、锁外计算、短锁写回：
    ① 短锁读取——状态核验、调试声明落点、开工门禁与决定派生；
    ② **锁外**——范围核对、锚点/文件指纹/历史扫描、逐条跑已批准的验证命令、定稿计算；
    ③ 短锁写回——重取锁后核对任务记录身份（变了即 `WF_CHECK_STALE`），再写
       check_history、回执与结案动作。锁内不跑历史/范围/指纹计算。

    「锁外窗口期间对象被改」由记录身份与全量记录摘要核对兜底；锚点重算与
    `run_check_finish` 里既有的扫描前后比对（`scan_after != scan_before`）仍是内容判据。
    """
    from . import check as check_mod, cli, gates, lock

    task_id = args.value("--task")
    decision_path = args.value("--decision")
    review_notes = _resolve_review_notes(ctx, task_id, args.value("--review-notes"))
    self_review = args.value("--self-review")
    from . import cli as _cli_mod
    exclusion_file = _cli_mod.resolve_input_path(args.value("--workspace-exclusion"))
    adoption_path = _cli_mod.resolve_input_path(args.value("--post-pass-adoption"))
    adoption_payload = records.load_json(adoption_path) if adoption_path else None
    if adoption_path and adoption_payload is None:
        raise TaskError("WF_PATH_INVALID", {"reason": "post-pass adoption file missing or unreadable",
                                            "path": adoption_path})
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-check requires --task <id>"})
    _initial_migration_block(ctx, load_task(ctx.root, task_id))
    if review_notes and self_review:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--review-notes 与 --self-review 互斥",
                         "exits": ["轻量任务用 `--self-review` 内联一句；复杂任务写 notes 文件"]})
    if args.flag("--prepare") and args.flag("--finalize"):
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--prepare 与 --finalize 互斥",
                         "exits": ["先 --prepare 跑验证，写好 notes 后再 --finalize --review-notes"]})
    if args.flag("--finalize") and not review_notes and not self_review and not _plan_is_light(ctx, task_id):
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--finalize requires --review-notes (or --self-review for light tasks)",
                         "exits": ["用 --review-notes-draft --out 写骨架，填好后带 --review-notes 重跑 --finalize",
                                   "轻量任务可用 --self-review \"<一句自评>\" 定稿"]})
    if args.flag("--prepare") and review_notes:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--prepare does not consume --review-notes",
                         "exits": ["准备段只跑验证；写好 notes 后用 --finalize --review-notes 定稿"]})
    if args.flag("--prepare") and self_review:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--prepare does not consume --self-review",
                         "exits": ["准备段只跑验证；定稿时带 --self-review 重跑 --finalize"]})
    if args.flag("--prepare") and adoption_payload is not None:
        # 采纳记录只在**定稿**那一步随 Check 落盘（它要绑定新 Check 的锚点与轮次判定时刻）。
        # 准备段此前只做预检就返回：声明被接受、校验通过、然后静默消失，定稿后 C4 仍 false
        # 又要求重开审查（0.0.74 复现的 P03）。不支持的组合在这里明确拒绝并给正确出口。
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "--prepare does not consume --post-pass-adoption",
                         "exits": ["准备段只跑验证；采纳在定稿时同一批提交："
                                   "`task-check --finalize --review-notes <文件> --post-pass-adoption <文件>`",
                                   "已定稿（Check pass）后补采纳：重跑 `--finalize` 并带上两份文件"
                                   "（同内容重跑不改锚点，采纳绑定当前锚点）"]},
                        next_="把采纳声明留到 --finalize 那一批，不要在 --prepare 里提交")
    if args.flag("--decision-draft"):
        # 人工验证/直接验收的决定里，object_digest 与 content_digest 是机制可算的客观字段
        # （2026-11-30 盲审 2）：只读骨架预填，省掉手抄 SHA-256 的错配。
        if args.flag("--review-notes-draft"):
            raise TaskError("WF_USAGE_INVALID", {"reason": "--decision-draft is exclusive with --review-notes-draft"})
        path = _require_task_dir(ctx, task_id)
        task_record = records.load_json(os.path.join(path, "task.json")) or {}
        plan = task_record.get("plan") or {}
        from . import check as _check_mod
        # 人工验收绑定的是等价链归一后的批准版本；机械修订后 plan.version 已变，
        # 直接预填它会让照草稿填的首次 Check 必 not_run（2026-11-30 复核 07）。
        plan_version = normalized_plan_version(task_record) or plan.get("version")
        object_digest = plan.get("approved_version") or plan_version
        if exclusion_file:
            _working, _classified = _draft_scope(ctx, task_record, exclusion_file)
            _anchor, _parts = _check_mod.current_anchor(ctx, _working, classified=_classified)
            content_digest = _parts.get("content_digest")
        else:
            content_digest = _check_mod.object_content_digest(ctx, task_record)
        entries = []
        for item in plan.get("verifications") or []:
            if not isinstance(item, dict) or (item.get("invocation") or {}).get("kind") != "manual":
                continue
            # 声明 content_paths 时 Check 核分项摘要（与同入口的直接验收分支同一实现，
            # 2026-11-30 复核 A4）：填全任务摘要会首次必 not_run。
            item_digest = _check_mod._verification_content_digest(
                ctx, task_record, item, content_digest)
            _ai_observed = item.get("observation_allowed") is True
            _entry = {
                "source": ("TODO ai:<agent>（声明 observation_allowed；填 observation.paths/digests）"
                           if _ai_observed else "TODO human:<来源>（人复核草稿后填）"),
                "at": records.now_str(),
                "subject": item.get("id"),
                "choice": "TODO（passed|failed）",
                "object_digest": object_digest,
                "plan_version": plan_version,
                "content_digest": item_digest,
                # 人工结论同时绑定它**声明的本地输入**：输入变化后旧决定不能重新证明通过
                # （没有声明输入时为 null，不引入新的重复确认）。
                "inputs_digest": _check_mod.verification_input_digest(ctx, task_record, item),
                "reason": "TODO（AI 写：依据）" if _ai_observed else "TODO（人写：依据）",
            }
            if _ai_observed:
                _entry["observation"] = {"paths": [], "digests": {}}
            entries.append(_entry)
        for item in plan.get("acceptance") or []:
            if not isinstance(item, dict) or item.get("verification_ids"):
                continue
            item_digest = _check_mod._verification_content_digest(
                ctx, task_record, item, content_digest)
            _ai_observed = item.get("observation_allowed") is True
            _entry = {
                "source": ("TODO ai:<agent>（声明 observation_allowed；填 observation.paths/digests）"
                           if _ai_observed else "TODO human:<来源>（人复核草稿后填）"),
                "at": records.now_str(),
                "subject": item.get("id"),
                "choice": "TODO（passed|failed）",
                "object_digest": object_digest,
                "plan_version": plan_version,
                "content_digest": item_digest,
                "reason": "TODO（AI 写：依据）" if _ai_observed else "TODO（人写：依据）",
            }
            if _ai_observed:
                _entry["observation"] = {"paths": [], "digests": {}}
            entries.append(_entry)
        # 外部提交：给 AI 结论骨架，diff 摘要与"提交之后通过的验证"候选由机制预填；
        # 证据不足时草稿先空着，AI 补 `--run-verification` 后重跑草稿即可（2026-12-02 人裁）。
        try:
            _external, _findings = scope.external_changes(ctx.root, task_record, include_diff=False)
        except Exception:  # noqa: BLE001 — 草稿只读：读不到就只给通用提示，不阻断
            _findings = []
        for item in _findings or []:
            if not _check_mod._external_touches_task(ctx.root, item, task_record):
                continue
            commit = str(item.get("commit") or "")
            candidates = _check_mod.post_commit_runs(ctx, task_record, commit)
            entries.append({
                "source": "TODO ai:<来源>（AI 附证据；也可改 human:<来源> 由人签）",
                "at": records.now_str(),
                "subject": f"external {commit}",
                "choice": "已核对无影响",
                "commit": commit,
                "diff_digest": _check_mod.commit_diff_digest(ctx.root, commit)
                or "TODO（提交不可读：先核对提交存在）",
                "plan_version": plan_version,
                "object_digest": object_digest,
                "evidence_refs": [f"v:{run.get('verification_id')}" for run in candidates[:3]],
                "reason": ("TODO（AI 写：diff 读了什么、这项验证为什么覆盖该提交影响、"
                           "为什么不影响验收/归属；候选只保证时间/内容/定义一致，相关性由你判断）"
                           if candidates else
                           "TODO（先 `task-check --run-verification <id>` 取得提交之后、当前内容与"
                           "定义上的通过运行，把 v:<id> 填进 evidence_refs；或改由人签）"),
            })
        out = args.value("--out")
        written = None
        if out:
            written = write_draft_checked(ctx, task_id, out, entries,
                                          force=args.flag("--force"))
        facts = {"draft": entries, "plan_version": plan_version,
                 "object_digest": object_digest, "content_digest": content_digest,
                 "note": "草稿只读；外部提交条目要有人签或 AI 证据（diff + 提交后通过的验证）才生效"}
        if written:
            facts["path"] = written
            facts["written"] = written
            next_ = f"草稿已写到 {written}；把 TODO/来源/依据换成结论后，作为 --decision 提交"
        else:
            next_ = "把 TODO/来源/依据换成结论后，作为 --decision 的 JSON 数组提交（不要照抄 TODO）；要直接落盘用 --out <路径>"
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task_record.get("title")},
            position_=codes.position(scope="task", phase=task_record.get("phase"), task_id=task_id),
            next_=next_,
            facts=facts,
        )
    if args.flag("--review-notes-draft"):
        # 2026-11-23：双轴内部审查结论是 AI 必须手写的结构化文件，补只读骨架入口
        # （与 archive/stop/review-decide 的 --draft 同型：只打印不落盘，TODO 照抄会被
        # _parse_review_notes 判为非法 conclusion）。
        path = _require_task_dir(ctx, task_id)
        task_record = records.load_json(os.path.join(path, "task.json")) or {}
        # 结论绑定**整份检查锚点**（内容 + 规划版本 + 验收摘要 + spec 版本 + 基线/配置）：
        # 只绑交付字节时，replan 换验收或 spec 更新（字节不变）仍会沿用旧结论
        # （2026-12-02 盲审 #5）。锚点由 draft 现算，Check 定稿段比对。
        if exclusion_file:
            _working, _classified = _draft_scope(ctx, task_record, exclusion_file)
        else:
            _working, _classified = task_record, None
        _anchor, _parts = check_mod.current_anchor(ctx, _working, classified=_classified)
        skeleton = {
            "check_anchor": _anchor,
            # 结论绑定本次交付内容（2026-12-02 盲审 #4）：Check 会核该摘要与当前交付是否一致，
            # 修复后沿用旧 notes 会被拒——重新取骨架即可。
            "content_digest": _parts.get("content_digest")
            or check_mod.object_content_digest(ctx, _working),
        }
        plan = task_record.get("plan") or {}
        if plan.get("complexity") != "light":
            # 轻量任务的双轴可省（设计稿 §1.3）：骨架不列 TODO 轴，避免“按骨架只补
            # TDD 证据”被 TODO 占位判非法（2026-12-10 复核）。
            skeleton["standard"] = {
                "conclusion": "TODO（pass|fail|undecided）",
                "basis": "TODO（依据：规范/契约条款与核对结果）",
            }
            skeleton["requirement"] = {
                "conclusion": "TODO（pass|fail|undecided）",
                "basis": "TODO（依据：PRD/验收项与实际结果）",
            }
        # TDD 开启且 applicability=code 时，Check 还从同一文件顶层读 `tdd_evidence`
        # （check._parse_review_notes）；骨架不列该块会让"按骨架填写"永远过不了 Check
        # （2026-11-28 独立复审 F1.1/F3.4：字段只存在于消费方，不在任何描述面）。
        tdd_required, _applicability = check_mod.tdd_scope(plan)
        red_candidate = check_mod.tdd_red_candidate(task_record, plan) if tdd_required else None
        if tdd_required:
            skeleton["tdd_evidence"] = {
                "assertion": "TODO（先红的断言：针对哪个目标行为）",
                # 引用值就是验证 id：机制已持有历史失败运行与本次通过运行，可推导的那一半
                # 由骨架预填，AI 只写语义部分（2026-12-10）。
                "red_command_ref": red_candidate or "TODO（先 `--run-verification <id>` 跑出失败，再取骨架）",
                "red_reason": "TODO（为什么失败源于行为缺失，而不是环境启动失败）",
                "green_command_ref": red_candidate or "TODO（同一验证 id 在本次 Check 中的通过运行）",
                "properties": {"可红": "TODO", "确定性": "TODO",
                               "快速": "TODO", "可无人执行": "TODO"},
            }
        out = args.value("--out")
        written = None
        if out:
            written = write_draft_checked(ctx, task_id, out, skeleton,
                                          force=args.flag("--force"))
        target = written or os.path.join(path, "review-notes.json")
        if plan.get("complexity") == "light":
            next_ = ("轻量任务可省略双轴；"
                     + ("补齐 tdd_evidence 的断言/失败原因/四性质"
                        + ("（红/绿引用已按历史失败运行预填）" if red_candidate
                           else "（无历史失败运行：先 `--run-verification <id>` 跑出失败再取骨架）")
                        if tdd_required else "这份草稿只用于绑定内容/锚点；无 TDD 时可直接 finalize（无需 notes）")
                     + f"，写到 {target} 后重跑 task-check")
        else:
            next_ = ("把两个轴的 TODO 换成结论与依据"
                     + ("，并补齐 tdd_evidence 的断言/失败原因/四性质"
                        + ("（红/绿引用已按历史失败运行预填）" if red_candidate
                           else "（无历史失败运行：先 `--run-verification <id>` 跑出失败再取骨架）")
                        if tdd_required else "")
                     + f"，写到 {target} 后再去掉 --review-notes-draft 重跑 task-check")
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task_record.get("title")},
            position_=codes.position(scope="task", phase=task_record.get("phase"), task_id=task_id),
            next_=next_,
            facts={"draft": skeleton, "path": target, "written": written,
                   "tdd_required": tdd_required,
                   "note": "草稿只读；TODO 原样提交会被判为非法 conclusion"},
        )
    run_verification = args.value("--run-verification")
    if run_verification:
        return _single_verification(ctx, task_id, run_verification)
    decisions = cli._load_decision(decision_path, require_human=False) if decision_path else []
    exclusion_entries, exclusion_problems = scope.load_exclusion_declarations(
        exclusion_file, root=ctx.root)
    if exclusion_problems:
        raise TaskError("WF_RECORD_INVALID",
                        {"problems": exclusion_problems,
                         "exits": ["按问题清单修正声明文件（paths 只写具体路径，确认要带 by/at/quote/source）"]})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-check", scopes=["spec", f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = _require_task_dir(ctx, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        _guard_replace_successor_progress(ctx, task_id, task=task)
        if adoption_payload is not None:
            # 采纳输入在跑验证前预检：无效采纳不能等 Check 跑完才报（否则本次结果会丢）。
            post_pass_adoption_precheck(ctx, task, adoption_payload)
        if (task.get("kind") in ("initialize", "bootstrap")
                and not task.get("baseline_apply")):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "initialize/bootstrap task needs an approved baseline-apply first",
                             "task": task_id,
                             "exits": ["先写 .wf/baseline.md、.wf/project-config.json、.wf/spec/ 骨架",
                                       "用 `baseline-apply --files <paths> --preview` 取 proposal_digest",
                                       "请人把 proposal_digest 写进批准决定后 `baseline-apply --decision`",
                                       "再重跑 task-check"]},
                            next_="先 baseline-apply 预览+人批首次基线内容，再 Check")
        if task.get("kind") in ("initialize", "bootstrap"):
            _applied = task.get("baseline_apply") or {}
            _required = {".wf/baseline.md", ".wf/project-config.json"}
            _missing = sorted(_required - set(_applied.get("files") or []))
            # 首次接入必须由完整批准覆盖两文件；后续单文件批准可沿用另一份已批准文件。
            # 与普通任务入口共用 `effective_baseline_config`：累计 files 齐全不等于
            # 存在一份同时覆盖两文件的完整批准。
            _state = effective_baseline_config(ctx.root)
            if not _state.get("effective"):
                _facts = effective_config_problem_facts(_state, entry="task-check")
                if _missing:
                    _facts["missing"] = _missing
                raise TaskError("WF_ACTION_INCOMPLETE", _facts,
                                next_=(_facts.get("next")
                                       or "补齐覆盖基线与配置的完整 baseline-apply 批准后重跑 `wf task-check`"))
            # 摘要与当前内容的比对不在本入口重复实现：`check.run_check_scope` 对**所有任务**
            # 按本任务交付面核已批摘要（2026-12-01 盲审 #1 的唯一实现点）。
        _snapshot = task.get("entry_snapshot") or {}
        _current_plan = (task.get("plan") or {}).get("version")
        _snapshot_paths = set(_snapshot.get("touch_paths") or [])
        _current_paths = set((task.get("plan") or {}).get("touch_paths") or [])
        if (_snapshot.get("plan_version") and _current_plan
                and _snapshot.get("plan_version") != _current_plan
                and _snapshot_paths != _current_paths
                and not (task.get("plan") or {}).get("equivalences")):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "plan changed after the task entered execute; rerun task-start",
                             "snapshot_plan": _snapshot.get("plan_version"),
                             "current_plan": _current_plan,
                             "exits": ["完成 replan+重批后重新 `task-start`，再 Check/归档"]},
                            next_="重新 task-start 刷新范围快照后再 Check")
        if task.get("status") != "in_progress":
            raise TaskError("WF_ACTION_INCOMPLETE", {"reason": "check requires in_progress", "status": task.get("status"),
                                                     "exits": ["任务未开工：先 task-start（已批准规划）",
                                                               "任务已暂停/挂起：先恢复到 in_progress",
                                                               "任务已归档/放弃：不能重跑 Check"]})
        if task.get("paused") or task.get("suspended"):
            _facts, _next = pause_suspend_refusal(task, "再重跑 task-check")
            raise TaskError("WF_ACTION_INCOMPLETE", dict(_facts, reason="task is paused or suspended"),
                            next_=_next)
        # 人签对象冲突先于动作/交付门禁报出：否则遗留固定实例会先撞一个 pending action，
        # 拿不到「终止实例/改定义」的可执行处置（r6 审查 #26 证据 C）。
        _conflict_ids, _conflict_pairs, _conflict_exits = human_id_conflict(
            task.get("plan") or {}, task.get("execution"))
        if _conflict_ids:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "human-signed ids overlap (plan/definition)",
                "ids": _conflict_ids, "pairs": _conflict_pairs, "exits": _conflict_exits,
            })
        # 动作结果由决定派生、且门禁按它判待办：必须在门禁求值**之前**落进内存态
        check_mod.apply_decisions_to_actions(ctx, task, decisions)
        # 人判点答复落进 execution.human_decisions（机制稿 §1.3 的既有承载位）：
        # 只记人来源的答复，正式记录才能还原"人当时选了什么"（2026-12-01 盲审 #1）。
        check_mod.record_human_point_decisions(task, decisions)
        reuse_path = _cli_mod.resolve_input_path(args.value("--reuse"))
        if reuse_path:
            task = _record_reuse(ctx, path, task, reuse_path)
        _fill_observation_digests(ctx, decisions)
        # AI 观察证据只作决定证据（路径/摘要由 Check 的 observation 分支核），
        # 不进入 Check 锚点：两段式定稿时才出现，纳入锚点会让 --prepare 必 stale。
        observation_paths = sorted({
            str(item)
            for decision in decisions or []
            if isinstance(decision, dict)
            for item in ((decision.get("observation") or {}).get("paths") or [])
            if str(item).strip()
        })
        if observation_paths:
            task.setdefault("execution", {})["observation_paths"] = observation_paths

    findings = gates.evaluate(ctx, task, "before_check")
    blocking = [item for item in findings if item["status"] == "missing"]
    if blocking:
        _blocking = _blocking_facts(blocking)
        raise TaskError(blocking[0]["code"] or "WF_SEMANTIC_DECISION",
                        _blocking, next_=_blocking.get("next"))
    try:
        state = check_mod.run_check_scope(ctx, task, decisions, review_notes,
                                          exclusion_entries=exclusion_entries,
                                          require_review_notes=not args.flag("--prepare"),
                                          self_review_text=self_review)
    except check_mod.CheckError as exc:
        raise TaskError(exc.code, exc.facts)

    # ② 锁外执行：这一段可能跑几分钟，不能占着 OS 锁。
    # 两段式：--prepare 跑完存下 commands；--finalize 复用同一锚点下的结果，不再重跑。
    prepared = None
    if args.flag("--finalize"):
        prepared = (task.get("execution") or {}).get("check_prepared")
        if not isinstance(prepared, dict):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "no prepared Check; run task-check --prepare first",
                             "exits": ["先 `task-check --prepare` 跑批准验证并取得证据",
                                       "写好双轴 notes 后 `task-check --finalize --review-notes <文件>`"]},
                            next_="先准备验证证据，再定稿")
        if not _prepared_check_matches(prepared, state):
            raise TaskError("WF_CHECK_STALE",
                            {"reason": "prepared Check is stale; rerun --prepare",
                             "prepared_anchor": prepared.get("anchor"),
                             "current_anchor": state.get("anchor")},
                            next_="对象在准备后变化：重新 --prepare 再 --finalize")
        # 准备段只缓存 argv 结果；人工验证在定稿段按**当前**答复重算，
        # 避免“准备时没答、定稿补答仍用缓存 not_run”。
        prepared_commands = prepared.get("commands") or []
        manual_commands = check_mod.run_check_execute(ctx, task, state, only_manual=True)
        by_id = {item["verification_id"]: item for item in prepared_commands
                 if isinstance(item, dict) and item.get("verification_id")}
        by_id.update({item["verification_id"]: item for item in manual_commands
                      if isinstance(item, dict) and item.get("verification_id")})
        declared_ids = [item.get("id") for item in
                        ((task.get("plan") or {}).get("verifications") or [])
                        if isinstance(item, dict) and item.get("id")]
        commands = [by_id[vid] for vid in declared_ids if vid in by_id]
    else:
        try:
            commands = check_mod.run_check_execute(
                ctx, task, state, skip_manual=args.flag("--prepare"))
        except check_mod.CheckError as exc:
            raise TaskError(exc.code, exc.facts)

    if args.flag("--prepare"):
        with lock.acquire(ctx.root, holder_hint="task-check-prepare", scopes=["spec", f"task:{task_id}"]):
            _record, holder = action_holder(ctx)
            path = _require_task_dir(ctx, task_id)
            fresh = records.load_json(os.path.join(path, "task.json"))
            _recheck_dynamic_scope(ctx, fresh, task_id)
            if state.get("step_contract"):
                check_mod.apply_action_results(fresh, state["step_contract"])
            check_mod.record_human_point_decisions(fresh, decisions)
            if state.get("exclusion_records"):
                scope.persist_exclusions(fresh, state["exclusion_records"])
            apply_curation_records(fresh, state.get("curation_records"))
            if observation_paths:
                fresh.setdefault("execution", {})["observation_paths"] = observation_paths
            if check_identity(fresh) != check_identity(task):
                raise TaskError("WF_CHECK_STALE",
                                {"reason": "准备阶段任务记录发生变化（本次准备不再成立）",
                                 "exits": ["按当前状态重新 task-check --prepare"]})
            if records.plain_digest(fresh) != records.plain_digest(task):
                raise TaskError("WF_CHECK_STALE",
                                {"reason": "准备阶段任务记录的其它字段发生变化（本次准备不再成立）",
                                 "exits": ["按当前状态重新 task-check --prepare"]})
            fresh.setdefault("execution", {})["check_prepared"] = {
                "anchor": state.get("anchor"),
                "content_digest": (state.get("parts") or {}).get("content_digest"),
                "inputs_digest": (state.get("parts") or {}).get("verification_inputs_digest"),
                "commands": commands,
                "at": records.now_str(),
            }
            save_task(ctx.root, path, fresh)
        _tdd_required, _ = check_mod.tdd_scope(task.get("plan") or {})
        next_text, failed_commands = prepare_next_text(
            commands, (task.get("plan") or {}).get("complexity"), _tdd_required)
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
            next_=next_text,
            facts={"prepared": True, "anchor": state.get("anchor"),
                   "failed_commands": failed_commands,
                   "content_digest": (state.get("parts") or {}).get("content_digest"),
                   "inputs_digest": (state.get("parts") or {}).get("verification_inputs_digest"),
                   "commands": [{"verification_id": item.get("verification_id"),
                                 "status": item.get("status"),
                                 "evidence_ref": item.get("evidence_ref")}
                                for item in commands],
                   "manual_deferred": [item.get("id") for item in
                                       ((task.get("plan") or {}).get("verifications") or [])
                                       if isinstance(item, dict)
                                       and (item.get("invocation") or {}).get("kind") == "manual"]},
        )

    # ③ 定稿前短锁：重核任务记录身份并把锁外产生的记录态重放到盘上快照
    with lock.acquire(ctx.root, holder_hint="task-check", scopes=["spec", f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = _require_task_dir(ctx, task_id)
        fresh = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, fresh, task_id)
        if state.get("exclusion_records"):
            scope.persist_exclusions(fresh, state["exclusion_records"])
        apply_curation_records(fresh, state.get("curation_records"))
        if state.get("step_contract"):
            check_mod.apply_action_results(fresh, state["step_contract"])
        check_mod.record_human_point_decisions(fresh, decisions)
        if observation_paths:
            fresh.setdefault("execution", {})["observation_paths"] = observation_paths
        before_identity = check_identity(task)
        after_identity = check_identity(fresh)
        if after_identity != before_identity:
            raise TaskError("WF_CHECK_STALE",
                            {"reason": "检查期间任务记录的判定身份发生变化（本次结论不再成立）",
                             "before": before_identity, "after": after_identity,
                             "exits": ["按当前状态重新 task-check（暂停/挂起先解除）",
                                       "若期间改了规划：重新批准后重检"]})
        if records.plain_digest(fresh) != records.plain_digest(task):
            raise TaskError("WF_CHECK_STALE",
                            {"reason": "检查期间任务记录的其它字段发生变化（本次结论不再成立）",
                             "changed_fields": sorted(
                                 key for key in set(task) | set(fresh)
                                 if task.get(key) != fresh.get(key)),
                             "exits": ["按当前状态重新 task-check（暂停/挂起先解除）",
                                       "若期间改了规划：重新批准后重检"]})
        task = fresh

    # ④ 锁外定稿计算：锚点/范围/文件指纹/历史扫描不占项目锁；写入前回锁核对记录身份。
    anchor_now, _parts_now = check_mod.current_anchor(ctx, task)
    if anchor_now != state["anchor"]:
        raise TaskError("WF_CHECK_STALE",
                        {"reason": "锚点在锁外执行期间发生变化",
                         "before": state["anchor"], "after": anchor_now,
                         "exits": ["按当前内容重新 Check", "确认变化不影响结论后重新批准并重检"]})
    try:
        check, code, facts = check_mod.run_check_finish(ctx, task, state, commands)
    except check_mod.CheckError as exc:
        raise TaskError(exc.code, exc.facts)

    # ⑤ 写入短锁：再次核对记录身份，写入 Check 与动作回执
    with lock.acquire(ctx.root, holder_hint="task-check", scopes=["spec", f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = _require_task_dir(ctx, task_id)
        fresh = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, fresh, task_id)
        if state.get("exclusion_records"):
            scope.persist_exclusions(fresh, state["exclusion_records"])
        apply_curation_records(fresh, state.get("curation_records"))
        if state.get("step_contract"):
            check_mod.apply_action_results(fresh, state["step_contract"])
        check_mod.record_human_point_decisions(fresh, decisions)
        if observation_paths:
            fresh.setdefault("execution", {})["observation_paths"] = observation_paths
        if check_identity(fresh) != check_identity(task):
            raise TaskError("WF_CHECK_STALE",
                            {"reason": "定稿计算期间任务记录发生变化（本次结论不再成立）",
                             "before": check_identity(task),
                             "after": check_identity(fresh),
                             "exits": ["按当前状态重新 task-check",
                                       "若期间改了规划：重新批准后重检"]})
        if records.plain_digest(fresh) != records.plain_digest(task):
            raise TaskError("WF_CHECK_STALE",
                            {"reason": "定稿计算期间任务记录的其它字段发生变化（本次结论不再成立）",
                             "changed_fields": sorted(
                                 key for key in set(task) | set(fresh)
                                 if task.get(key) != fresh.get(key)),
                             "exits": ["按当前状态重新 task-check",
                                       "若期间改了规划：重新批准后重检"]})
        task = fresh
        if check.get("result") == "pass" and isinstance(task.get("execution"), dict):
            task["execution"].pop("check_prepared", None)
        history = list(task.get("check_history") or [])
        if task.get("check"):
            history.append(task["check"])
        task["check_history"] = history
        task["check"] = check
        adoption_skipped = None
        adoption_record = None
        if adoption_payload is not None:
            # R9：采纳只在 Check pass 时写；失败不写、不消耗，但本次 Check 结果照常保存。
            if check.get("result") != "pass":
                adoption_skipped = "check_not_pass"
            else:
                entry = post_pass_adoption_record(ctx, task, adoption_payload, check)
                reviews = task.setdefault("reviews", {})
                reviews["post_pass_adoptions"] = list(reviews.get("post_pass_adoptions") or []) + [entry]
                adoption_record = entry
        inputs = {"task": task_id, "check": check["id"]}
        task, action = _start_task_action(ctx, path, task, "task.check", holder, inputs,
                                          ["scope_check", "resolve_verifications", "run_verifications",
                                           "internal_review", "write_check"])
        rule_version = ctx.rule_version()
        gates.write_receipt(task, "task.work-satisfied", mode="once",
                            projection=gates.compute_P(ctx, task, "task.work-satisfied", rule_version=rule_version),
                            rule_version=rule_version, evidence_refs=[check["id"]])
        if check["result"] == "pass":
            gates.write_receipt(task, "task.check-passed", mode="repeatable",
                                projection=gates.compute_P(ctx, task, "task.check-passed", check=check,
                                                           rule_version=rule_version),
                                rule_version=rule_version, evidence_refs=[check["id"]])
            task["phase"] = "finish"
            default_knowledge = knowledge_default(task)
            if default_knowledge:
                task["knowledge"] = default_knowledge
        task = _finish_task_action(ctx, path, task, "task.check", holder, inputs, action,
                                              evidence_refs=[check["id"]])
    if code:
        raise TaskError(code, dict(facts, check=check["id"]))
    next_hint = check_next_hint(task, check, ctx=ctx)
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id,
                                 action_id=task["action"]["id"], action_state=task["action"]["state"]),
        next_=next_hint,
        facts={"check": check["id"], "anchor": check["anchor"], "object_paths": facts.get("object_paths"),
               "post_pass_adoption_skipped": adoption_skipped,
               # 采纳记录原样回显（哪一轮、哪些 finding、绑到哪次 Check）：否则调用方只能去读
               # 任务记录才能确认自己填的 finding_ids 是否被接受（2026-12-13 冷启动实测）。
               "post_pass_adoption": adoption_record,
               "acceptance_results": check["acceptance_results"], "commands": check["commands"],
               # 已读但过期/extracted 的 spec 是事实面（2026-12-01 盲审 #4）：Check 不阻断，
               # 但 AI 与 finish 人判都要看得见——成功 facts 也回显同一份覆盖核对。
               "spec": check.get("spec_review"),
               # vendor_dirty 消费点（2026-11-21 批C）：框架自有改动不入交付/审查，但必须可见——
               # 非阻断；出现时由人确认归属（回源仓库立项），不能悄悄并入业务任务。
               "vendor_dirty": facts.get("vendor_dirty") or [],
               # W2-7：vendor 归属确认的可审计记录投影（kind=框架改动 的判断条目）——
               # 不阻断、不参与判定，纯事实：出现 vendor_dirty 时人已确认过归属与否一目了然。
               "vendor_judgments": [entry for entry in (task.get("judgments") or [])
                                    if isinstance(entry, dict) and entry.get("kind") == "框架改动"],
               # b-1（九轮，事实不阻断）：开工前已存在的交付路径，Check facts 同步可见
               "preexisting_in_scope": facts.get("preexisting_in_scope") or [],
               # 无关外来改动默认忽略（2026-12-02 人裁）：Check facts 与 record.scope_check 同源可见
               "ignored_foreign": (state.get("scope_facts") or {}).get("ignored_foreign") or [],
               # 开工后新出现/检查期间变化的面外路径：不阻断，但必须让当步看见——
               # 它们不进交付/指纹/材料/提交，要交付须先扩面或由人处置（2026-12-05 收敛）。
               "unattributed_new": (state.get("scope_facts") or {}).get("unattributed_new") or [],
               "unattributed_new_during_check":
                   (state.get("scope_facts") or {}).get("unattributed_new_during_check") or [],
               # 外部提交：机制给 commit/paths/subject/diff_digest，AI 在 Check 轴判断影响
               "external_changes": (state.get("scope_facts") or {}).get("external_changes") or [],
               "external_checked": (state.get("scope_facts") or {}).get("external_checked") or [],
               "external_unreviewed": (state.get("scope_facts") or {}).get("external_unreviewed") or [],
               "external_unreviewed_note":
                   (state.get("scope_facts") or {}).get("external_unreviewed_note"),
               "external_decision_problems":
                   (state.get("scope_facts") or {}).get("external_decision_problems") or [],
               # 任务级机制默认（2026-11-30 人裁 A；2026-12-07 扩到所有任务）：无提议自动记 no-update
               "knowledge_default": (task.get("knowledge")
                                     if isinstance(task.get("knowledge"), dict)
                                     and task["knowledge"].get("default") else None),
               # 未提交的验证输入与重复失败提醒：两条都是事实面，不阻断，但必须在当步可见。
               "verification_inputs": facts.get("verification_inputs") or {},
               "verification_inputs_note": facts.get("verification_inputs_note"),
               # 步骤契约（实例生成的任务）：动作结果与剩余缺口一并回显，便于下一跳判断
               "step_contract": {"step": (state.get("step_contract") or {}).get("step"),
                                 "action_results": (state.get("step_contract") or {}).get("action_results"),
                                 "human_points": (state.get("step_contract") or {}).get("human_points")}},
    )


def _require_task_dir(ctx, task_id):
    """任务记录目录；记录从工作树消失时给结构化原因与恢复出口，不拼 None 路径（N21-3）。"""
    path = task_dir(ctx.root, task_id)
    if path:
        return path
    raise TaskError("WF_RECORD_INVALID", {
        "reason": "task record is missing from the worktree",
        "task": task_id,
        "exits": ["从 Git 恢复该任务目录（git checkout -- <path>）后重试",
                  "确认记录确实作废后按 task-abandon 处置",
                  "不新建同 id 任务覆盖历史"],
    })


def _resolve_review_notes(ctx, task_id, value):
    """`--review-notes` 解析：绝对路径原样；裸文件名先草稿区、再任务目录、再 cwd；
    带目录的相对路径按 cwd（`.wf/` 前缀按项目根）。以 `--out` 回显的 `facts.path` 为准。
    """
    if not value:
        return value
    from . import cli as _cli_mod

    if not os.path.isabs(value) and os.sep not in value and "/" not in value:
        for directory in (drafts_dir(ctx.root, task_id), task_dir(ctx.root, task_id)):
            if directory:
                candidate = os.path.join(directory, value)
                if os.path.exists(candidate):
                    return candidate
    return _cli_mod.resolve_input_path(value)


def knowledge_changes_problems(changes):
    """知识变更条目的唯一形状：`{operation, old_paths, new_paths, reason}`。

    只接受当前形状；旧 `{action, path}` 不提供兼容转换。
    """
    problems = []
    for index, item in enumerate(changes or []):
        if not isinstance(item, dict):
            problems.append({"index": index, "reason": "change must be an object"})
            continue
        operation = item.get("operation")
        if not (isinstance(operation, str) and operation.strip()):
            problems.append({"index": index, "reason": "change requires a non-empty operation"})
        for key in ("old_paths", "new_paths"):
            if key not in item:
                problems.append({"index": index, "reason": f"{key} is required"})
            elif not (isinstance(item[key], list)
                      and all(isinstance(path, str) and path.strip() for path in item[key])):
                problems.append({"index": index, "reason": f"{key} must be a string array"})
        if "reason" in item and not isinstance(item["reason"], str):
            problems.append({"index": index, "reason": "reason must be a string"})
    return problems


def knowledge_changes_from_activity(task):
    """从 task.knowledge_activity 派生知识变更集合（spec-update 已记录的事实，不再手抄）。"""
    derived = []
    for entry in task.get("knowledge_activity") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or not change.get("operation"):
                continue
            derived.append({
                "operation": change.get("operation"),
                "old_paths": list(change.get("old_paths") or []),
                "new_paths": list(change.get("new_paths") or []),
            })
    return derived


def cmd_task_knowledge(ctx, args):
    from . import lock

    task_id = args.value("--task")
    if args.flag("--changes-draft"):
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "--changes-draft requires --task <id>"})
        path = task_dir(ctx.root, task_id)
        if not path:
            raise TaskError("WF_RECORD_INVALID", {"reason": "task record is missing", "task": task_id})
        task_record = records.load_json(os.path.join(path, "task.json")) or {}
        skeleton = [{"operation": "TODO（add|update|merge|rename|delete）",
                     "old_paths": ["TODO（spec 相对路径；新增时为空数组）"],
                     "new_paths": ["TODO（spec 相对路径；删除时为空数组）"],
                     "reason": "TODO（变更理由）"}]
        out = args.value("--out")
        written = None
        if out:
            written = write_draft_checked(ctx, task_id, out, skeleton,
                                          force=args.flag("--force"))
        target = written or os.path.join(path, "knowledge-changes.json")
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task_record.get("title")},
            position_=codes.position(scope="task", phase=task_record.get("phase"), task_id=task_id),
            next_=f"填好 changes 数组写到 {target}，去掉 --changes-draft 后按 --decision updated 重跑",
            facts={"draft": skeleton, "path": target, "written": written},
        )
    decision = "no-update" if args.flag("--no-update") else args.value("--decision")
    changes_path = args.value("--changes")
    if changes_path:
        from . import cli as _cli_mod
        changes_path = _cli_mod.resolve_input_path(changes_path)
    if not task_id or decision not in ("no-update", "updated"):
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-knowledge requires --task <id> --decision no-update|updated"})
    changes = []
    if changes_path:
        loaded = records.load_json(changes_path)
        if loaded is None:
            raise TaskError("WF_PATH_INVALID", {"reason": "changes file missing", "path": changes_path})
        changes = loaded if isinstance(loaded, list) else [loaded]
        problems = knowledge_changes_problems(changes)
        if problems:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "knowledge changes shape invalid", "problems": problems,
                             "exits": ["按 wf help task-knowledge 的 inputs 修正条目后重试",
                                       "不需要手抄时省略 --changes：已有 spec-update 活动会自动派生"]})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-knowledge", scopes=[f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived", "task": task_id},
                            next_="归档后只经人确认的 repair 修记录")
        if decision == "no-update":
            _pending_spec = _spec_pending_operation(task)
            if _pending_spec is not None:
                raise TaskError("WF_ACTION_INCOMPLETE", {
                    "reason": "unfinished spec-update local recovery plan; no-update contradicts it",
                    "pending_spec_update": spec_update_projection(task),
                    "exits": ["按原变更文件重入 `spec-update` 完成局部恢复计划",
                              "完成后再按实际结果登记 `task-knowledge`"]},
                    next_="先完成未完成的 `spec-update` 局部恢复计划，再登记知识处置")
            _activity_changes = knowledge_changes_from_activity(task)
            if _activity_changes:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "task has recorded spec-update knowledge changes; no-update contradicts them",
                    "knowledge_activity_changes": _activity_changes,
                    "exits": ["用 --decision updated（可省略 --changes，入口从 activity 派生）",
                              "若这些 spec 变更不属于本任务知识处置，先在计划/记录中说明归属"]})
        derived_from_activity = False
        if decision == "updated" and not changes:
            changes = knowledge_changes_from_activity(task)
            if not changes:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "updated requires --changes or a recorded spec-update activity",
                    "knowledge_activity": task.get("knowledge_activity") or [],
                    "exits": ["补 --changes <文件>（形状见 wf help task-knowledge）",
                              "本任务确无知识变更时用 --no-update"]})
            derived_from_activity = True
        task["knowledge"] = {"decision": decision, "changes": changes, "evidence": []}
        inputs = {"task": task_id, "decision": decision}
        task, action = _start_task_action(ctx, path, task, "task.knowledge-dispose", holder, inputs, ["record"])
        from . import gates

        gates.write_receipt(task, "task.knowledge-disposed", mode="once",
                            projection=gates.compute_P(ctx, task, "task.knowledge-disposed",
                                                       rule_version=ctx.rule_version()),
                            rule_version=ctx.rule_version())
        task = _finish_task_action(ctx, path, task, "task.knowledge-dispose", holder, inputs, action)
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=protocol_mod.next_for_task(
                            task, approved=_is_approved_plan(task, ctx.root)),
                        facts={"knowledge": task["knowledge"],
                               "changes_derived_from_activity": derived_from_activity,
                               })


def cmd_task_retrospect(ctx, args):
    from . import gates, lock

    task_id = args.value("--task")
    evidence_path = args.value("--evidence")
    if not task_id or not evidence_path:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-retrospect requires --task <id> --evidence <path>"})
    # 复盘只收一份证据：结论在 `evidence.conclusion`，触发集合由入口重算。
    # 此前还接受 `--decision`（决定文件）却从不消费——读入即丢弃，比拒绝更贵
    # （AI 会以为"已经并进记录"）。2026-11-23 五轮复审 a-1 删除该旗标。
    evidence = records.load_json(evidence_path)
    if evidence is None:
        raise TaskError("WF_PATH_INVALID", {"reason": "evidence file missing", "path": evidence_path})
    write_scope(ctx, task_id)
    required = bool(gates.retrospective_triggers(ctx.root, _load_or_fail(ctx, task_id)))
    with lock.acquire(ctx.root, holder_hint="task-retrospect", scopes=[f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived", "task": task_id},
                            next_="归档后只经人确认的 repair 修记录")
        conclusion = evidence.get("conclusion") if isinstance(evidence, dict) else None
        if not conclusion:
            raise TaskError("WF_RECORD_INVALID", {"reason": "retrospective conclusion missing"})
        task["retrospective"] = {"required": required, "evidence": evidence, "conclusion": conclusion}
        inputs = {"task": task_id, "required": required}
        task, action = _start_task_action(ctx, path, task, "task.retrospect", holder, inputs, ["record"])
        gates.write_receipt(task, "task.retrospective-done", mode="once",
                            projection=gates.compute_P(ctx, task, "task.retrospective-done",
                                                       rule_version=ctx.rule_version()),
                            rule_version=ctx.rule_version(), evidence_refs=[evidence_path])
        task = _finish_task_action(ctx, path, task, "task.retrospect", holder, inputs, action,
                                              evidence_refs=[evidence_path])
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=protocol_mod.next_for_task(
                            task, approved=_is_approved_plan(task, ctx.root)),
                        facts={"retrospective": task["retrospective"],
                                                    })






def _commit_identity_matches(stored, full):
    """归属记录里的提交号与待归属提交是否同一提交。

    提交号身份只认完整 40 位长度值精确相等；短号不做前缀兼容。
    """
    value = str(stored or "").strip().lower()
    if not value:
        return False
    return value == full


def attribution_owner(root, commit, exclude_task_id=None):
    """该提交当前已归属的任务（活动区 + 归档区，唯一性契约见设计稿 §4.2）。

    归属只认任务记录的 `attribution.decisions`：带 `wf-task` trailer 的提交由 trailer 本身
    指明归属，不走本函数。返回 `{task, dir}`（dir 只给目录 basename）或 None。
    """
    full = str(commit or "").strip().lower()
    for path, record in iter_tasks(root):
        identifier = record.get("id")
        if not identifier or identifier == exclude_task_id:
            continue
        if not isinstance(record.get("attribution"), dict):
            # 结构异常的其他任务记录不阻断本次归属：它由所属对象的诊断入口报告。
            continue
        if any(_commit_identity_matches(stored, full)
               for stored in scope.attribution_commits(root, record)):
            return {"task": identifier, "dir": os.path.basename(path)}
    return None


def cmd_task_attribute(ctx, args):
    from . import lock, scope as scope_mod

    task_id = args.value("--task")
    commit = args.value("--commit")
    decision_path = args.value("--decision")
    if not task_id or not commit:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-attribute requires --task <id> --commit <oid>"})
    from . import cli as cli_mod
    if decision_path:
        decisions = cli_mod._load_decision(
            decision_path, require_human=False,
            fields=("source", "at", "subject", "choice", "reason"))
        decision = decisions[0] if decisions else {}
    else:
        # 归属是 AI 可自决的事实面（机制稿 §4.2：按快照/提交/WIP 证据自己核实）：
        # 无决定文件时按提交事实记一条 ai:* 来源；证据冲突才要人签。
        decision = {"source": "ai:task-attribute", "at": records.now_str(),
                    "subject": f"attribute {commit} to {task_id}",
                    "choice": "attributed",
                    "reason": "按提交存在与 trailer/路径事实归属（无冲突）"}
    _source = str(decision.get("source") or "")
    if not (_source.startswith("human") or _source.startswith("ai")):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "attribution source must be human:<来源> or ai:<来源>",
                         "source": _source,
                         "exits": ["可核事实（trailer/提交路径）由当前会话以 ai:<来源> 记录；"
                                   "证据冲突或改变承诺时由人给 human:<来源>"]})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-attribute", scopes=[f"task:{task_id}", "attribution"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "attribution only for active tasks"})
        code, _ = scope_mod.git(ctx.root, "cat-file", "-e", f"{commit}^{{commit}}")
        if code != 0:
            raise TaskError("WF_HISTORY_UNRESOLVED", {"commit": commit, "reason": "commit not found"})
        # 归属决定按**完整提交号**记账：短前缀在核对时既可能误命中另一提交，也无法对长串做前缀比对
        # （六轮复核 b.7）。这里把提交号归一为全长，读侧只做精确相等。
        code, full = scope_mod.git(ctx.root, "rev-parse", "--verify", f"{commit}^{{commit}}")
        if code == 0 and str(full or "").strip():
            commit = str(full).strip()
        message = scope_mod.commit_message(ctx.root, commit)
        trailer = scope_mod.commit_trailer_task(message)
        if trailer and trailer != task_id:
            raise TaskError("WF_SEMANTIC_DECISION", {"conflict": {"trailer": trailer, "requested": task_id}})
        owner = attribution_owner(ctx.root, commit, exclude_task_id=task_id)
        if owner:
            # 设计稿 §4.2：一个提交至多归属一个任务。归属是跨任务事实，不能靠"再记一次"并存。
            raise TaskError("WF_SEMANTIC_DECISION", {
                "reason": "commit already attributed to another task",
                "commit": commit, "owner_task": owner["task"], "owner_dir": owner["dir"],
                "exits": [
                    "先由人确认这个提交的唯一归属；对现有归属任务做受控修正（repair 预览）后再重试",
                    "不要用两次 task-attribute 让同一提交进入两个任务的交付面",
                ]})
        attribution = task.setdefault("attribution", {"decisions": [], "inherited": []})
        attribution.setdefault("decisions", []).append({
            "commit": commit, "decision": "attributed",
            "source": decision.get("source"), "at": decision.get("at"),
            "subject": decision.get("subject"), "reason": decision.get("reason"),
        })
        inputs = {"task": task_id, "commit": commit}
        task, action = _start_task_action(ctx, path, task, "task.attribute", holder, inputs, ["record"])
        task = _finish_task_action(ctx, path, task, "task.attribute", holder, inputs, action,
                                              evidence_refs=[commit])
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_="归属已登记：重跑 `wf task-check` 让本次归属进入检查面",
                        facts={"commit": commit, "paths": scope.commit_paths(ctx.root, commit),
                               })


# --------------------------------------------------------------------------
# 命令：task-abandon / archive
# --------------------------------------------------------------------------


def _abandon_resume(ctx, task_id, lock_handle):
    """放弃的续做：按目录位置与提交事实逐步恢复（调用方必须已持有互斥与写权）。

    记录组提交是 git 子进程（可能含 hook/签名）：经 `lock.outside` 在锁外执行，
    回锁后只做只读核对（机制稿 §4.1）。调用方用返回的同一句柄继续持锁。
    """
    task = load_task(ctx.root, task_id)
    if task is None or task.get("status") != "archived" or task.get("terminal") != "abnormal":
        return None, lock_handle
    directory = task_dir(ctx.root, task_id)
    if not directory:
        return None, lock_handle
    record_rel = os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/")
    _resume_operation = ("task.replace"
                         if ((task.get("action") or {}).get("kind") == "task.replace"
                             or task.get("successor_id"))
                         else "task.abandon")
    _resume_command = (f"task-replace --task {task_id}"
                       if _resume_operation == "task.replace"
                       else f"task-abandon --task {task_id}")
    existing_failure = _task_has_proven_commit_failure(task, root=ctx.root)
    if existing_failure is not None:
        code = ("WF_COMMIT_NOT_AUTHORIZED" if existing_failure.get("extra")
                else "WF_PERSISTENCE_FAILED")
        raise TaskError(code, dict(
            existing_failure, commit_failure=existing_failure,
            stage=existing_failure.get("stage") or "abandon.record",
            violation=True, proven_violation=True,
            evidence="persisted_commit_failure",
            exits=["按 `inspect` 只读核对该任务记录与已证明的不合规提交",
                   "由人决定 `git revert`/重置或恢复原字节后重新核实；"
                   "不因重入或干净克隆把它重新认定为成功"]))
    # 先核已结案/不可核实：已入库的记录不得因为续做而补写身份（那会让记录重新变脏）。
    _settlement = settlement_facts(ctx.root, task)
    if _settlement.get("settled"):
        _facts = {"terminal": "abnormal", "record_persisted": True,
                  "note": "放弃已结案，无需重复"}
        if _settlement.get("provenance") == "insufficient":
            _facts["record_provenance"] = "insufficient"
        if _settlement.get("resolved_violation"):
            _facts["resolved_violation"] = True
            _facts["commit_failure_resolution"] = _settlement.get("commit_failure_resolution")
        return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                            facts=_facts), lock_handle
    if _settlement.get("violation"):
        raise TaskError("WF_HISTORY_UNRESOLVED", {
            "reason": "abandon record has a proven non-conforming commit",
            "task": task_id, "record": _settlement.get("record"),
            "commit_failure": _settlement.get("commit_failure"),
            "record_scope_evidence": _settlement.get("record_scope_evidence"),
            "violation": True, "proven_violation": True,
            "exits": ["按 `inspect` 只读核对归档目录、固定文件映射与已证明的不合规提交",
                      "由人合法处置（git revert/重置或恢复原字节）后重新核实"]})
    if _settlement.get("unverifiable"):
        raise TaskError("WF_HISTORY_UNRESOLVED", {
            "reason": "abandon record cannot be verified", "task": task_id,
            "record": _settlement.get("record"), "detail": _settlement.get("reason"),
            "exits": ["按 `inspect` 的治理问题核对归档目录与历史下界",
                      "不要重复提交：记录不在 HEAD、工作树也没有差异，提交不能证明它曾经存在"]})
    plan = _task_commit_plan(task)
    fixed_files = ((plan.get("segments") or {}).get("record") or {}).get("files")         if isinstance(plan, dict) else None
    if isinstance(fixed_files, dict) and not task.get("archive_record_identity"):
        if not record_rel.startswith(".wf/tasks/archive/"):
            _ok, _facts = _verify_fixed_record_files(ctx.root, directory, fixed_files,
                                                     task_id=task_id)
            if not _ok:
                raise TaskError("WF_RECORD_INVALID",
                                dict(_facts, task=task_id, record=record_rel))
            if bind_fixed_record_identity(ctx.root, directory, fixed_files) is None:
                raise TaskError("WF_HISTORY_UNRESOLVED",
                                {"reason": "record group fixed identity cannot be bound",
                                 "task": task_id, "record": record_rel})
            task = records.load_json(os.path.join(directory, "task.json")) or task
            _identity_ok, _identity_facts = True, {}
        else:
            _identity_ok, _identity_facts = False, {
                "reason": "fixed record files cannot be bound at archive location",
                "task": task_id, "record": record_rel}
    else:
        _identity_ok, _identity_facts = verify_record_identity(ctx.root, task, directory)
    if not _identity_ok:
        raise TaskError("WF_RECORD_INVALID",
                        dict(_identity_facts, task=task_id, record=record_rel))
    old_rel = None
    if not record_rel.startswith(".wf/tasks/archive/"):
        # 终态已写但目录未移动：先完成移动
        destination = _archive_destination(ctx.root, task)
        if os.path.exists(destination):
            raise TaskError("WF_TARGET_COLLISION",
                            {"destination": os.path.relpath(destination, str(ctx.root))})
        old_rel = os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/")
        moved = _move_task(ctx.root, directory, destination, task)
        task = records.load_json(os.path.join(moved, "task.json"))
        directory = moved
        record_rel = os.path.relpath(moved, str(ctx.root)).replace(os.sep, "/")
    from . import lock as lock_mod

    moved_from = _moved_from(ctx.root, old_rel) or task.get("moved_from")
    # 记录组提交的固定清单与内容身份（提交前固定、提交后按真实提交树核对）
    record_expected = record_group_commit_ids(ctx.root, record_rel, old_rel=moved_from)
    force_record_paths = _fixed_group_force_paths(record_rel, record_expected)
    message = f"wf: abandon {task_id}\n\nwf-task: {task_id}"
    if task.get("record_commit_token"):
        message += f"\nwf-record-token: {task['record_commit_token']}"
    try:
        lock_mod.outside(
            lock_handle, ctx.root,
            lambda: _commit_paths(ctx.root, [record_rel], message,
                                  moved_from=moved_from, force_paths=force_record_paths,
                                  expected_ids=record_expected),
            holder_hint="task-abandon")
    except TaskError as exc:
        _facts = dict(getattr(exc, "facts", None) or {})
        if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                and _facts.get("commit")):
            _save_task_commit_failure(ctx, task_id, directory, "abandon.record",
                                      _resume_operation, exc)
            extra_facts = _persist_task_failure_fact_commit(
                ctx.root, record_rel, task_id, _resume_operation, exc)
            wrapped = _commit_stage_failure(
                exc, stage="abandon.record", task_id=task_id,
                retry=("已证明的提交偏离留在历史上：按 facts 核对两笔提交/偏离路径、实际 HEAD 与 "
                       "Index，由人合法处置并重新核实；不递归制造补偿提交"))
            wrapped.facts.update(extra_facts)
            raise wrapped from exc
        if exc.code not in ("WF_PERSISTENCE_FAILED", "WF_COMMIT_NOT_AUTHORIZED"):
            raise
        raise _commit_stage_failure(
            exc, stage="abandon.record", task_id=task_id,
            retry=(f"恢复固定记录内容后重入 `{_resume_command}`"
                   f"（沿用同一决定文件）续做记录组提交")) from exc
    if not _record_committed(ctx.root, record_rel):
        raise TaskError("WF_PERSISTENCE_FAILED",
                        {"record": record_rel, "reason": "归档记录尚未进入提交",
                         "stage": "abandon.record", "task": task_id,
                         "exits": [f"重入 `{_resume_command}` 续做记录组提交",
                                   "先 `status --task <id>` 核对对象终态可达"]})
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=_archive_next(ctx, task),
                        facts={"terminal": "abnormal", "record_persisted": True, "resumed_commit": True,
                               "note": "只报告退出完成与保留风险，不报告业务验收通过"}), lock_handle


def _delivery_grant_digest(operation, task_id, contents):
    return records.H("wf-delivery-grant-v1", {"operation": operation, "task": task_id,
                                             "contents": contents})


def preview_contents_digest(operation, task_id, contents):
    """预览内容身份摘要：路径集合 + 每条路径的 git 内容身份（`mode:blob` / None）。

    这是"人看到的那份"的可核对形态：草稿入口生成它，正式入口只消费与核对，**不**按当前
    工作树重新生成授权依据自证。摘要不可反解出身份，所以草稿同时给 `contents` 映射；
    两者一起才能证明"当前集合仍是人确认的那一份"。
    """
    return _delivery_grant_digest(operation, task_id, contents)


def preview_delivery_draft(operation, task_id, contents):
    """逐路径去向前置骨架：集合级预览身份 + 逐路径内容身份（唯一实现）。

    返回 `{"preview_digest": ..., "contents": {路径: "mode:blob"|None}, "changes": [...]}`。
    `changes` 的每条带该路径的 `object_digest`；人只填 `action`/`reason`，不抄摘要。
    读不到内容的路径（unreadable）无法绑定身份：仍列出，但不进 `contents`，正式入口会
    要求重新预览而不是猜它可以提交。
    """
    unreadable = sorted(path for path, identity in (contents or {}).items()
                        if identity == "unreadable")
    bindable = {path: identity for path, identity in (contents or {}).items()
                if identity != "unreadable"}
    changes = []
    for path in sorted(contents or {}):
        entry = {"object": path,
                 "action": "TODO（commit|reverse|transfer|retain）",
                 "reason": "TODO（人填写：这条改动去哪里）"}
        if path not in unreadable:
            entry["object_digest"] = _delivery_grant_digest(
                operation, task_id, {path: bindable[path]})
        changes.append(entry)
    return {"preview_digest": preview_contents_digest(operation, task_id, bindable),
            "contents": bindable,
            "unreadable": unreadable,
            "changes": changes}


def head_delivery_ids(root, paths):
    """HEAD 树里这些路径的 git 内容身份（`NULL_SHA` 不存在记 None）。

    用来区分"预览后内容变了"与"这份内容已被另一个合法操作提交"：后者不再是本次的提交
    责任，但也不能把工作树里后来多出来的改动顺手提交。
    """
    from . import scope as scope_mod

    rels = sorted({str(item) for item in paths or [] if str(item)})
    if not rels:
        return {}
    code, out = scope_mod.git(root, "-c", "core.quotePath=false", "ls-tree", "-r", "-z",
                              "--full-tree", "HEAD", "--", *rels)
    found = {}
    if code == 0:
        for chunk in (out or "").split("\0"):
            if not chunk:
                continue
            meta, _, path = chunk.partition("\t")
            parts = meta.split()
            if len(parts) >= 3 and path:
                found[path] = f"{parts[0]}:{parts[2]}"
    return {path: found.get(path) for path in rels}


def resolve_declared_delivery(root, declared):
    """把"人确认的逐路径内容身份"解析成可执行结论（唯一实现）。

    `declared` = `{路径: "mode:blob"|None}`。每种结论都必须给每个确认路径一个明确结果：

    - `ready`：当前工作树仍是确认的那份 → 可以提交；
    - `already_committed`：当前工作树已不是确认的那份，但 HEAD 里正是它 → 已由另一个
      合法操作落地，不得重复提交，也不得把后来多出来的改动顺手带走；
    - `changed`：当前内容既不是确认的那份、也不是 HEAD 里的那份 → 需要重新确认；
    - `missing`：确认的路径在工作树里消失（未跟踪新文件被移走等）→ 需要重新确认；
    - `unreadable`：当前内容读不到 → 按"不一致"处理。
    """
    paths = sorted(declared or {})
    current = delivery_blob_ids(root, paths) if paths else {}
    head = head_delivery_ids(root, paths) if paths else {}
    resolution = []
    for path in paths:
        want = declared.get(path)
        now = current.get(path)
        landed = head.get(path)
        if want == "unreadable" or now == "unreadable":
            state = "unreadable"
        elif now == want:
            state = "ready"
        elif landed == want:
            state = "already_committed"
        elif now is None:
            state = "missing"
        else:
            state = "changed"
        resolution.append({"path": path, "state": state, "declared": want,
                           "current": now, "head": landed})
    return resolution


def _raise_unresolved_delivery(operation, task_id, resolution, command):
    """确认集合与当前可执行集合不一致时，在首个副作用前拒绝（唯一实现）。"""
    changed = [item for item in resolution if item["state"] == "changed"]
    missing = [item for item in resolution if item["state"] == "missing"]
    unreadable = [item for item in resolution if item["state"] == "unreadable"]
    if not (changed or missing or unreadable):
        return
    facts = {
        "reason": "previewed delivery content no longer matches the worktree",
        "operation": operation, "task": task_id,
        "changed": changed, "missing": missing, "unreadable": unreadable,
        "confirmed_paths": sorted(item["path"] for item in resolution),
        "index_untouched": True,
        "exits": ["重新运行 `%s` 取得覆盖当前内容的预览，再由人确认新决定" % command,
                  "恢复预览时的那份原字节后重入（同一决定只提交同一份内容）",
                  "不得只提交其余路径：确认集合里任何一个路径变化都必须重新确认"],
    }
    raise TaskError("WF_PREVIEW_STALE", facts,
                    next_="预览确认的提交集合与当前工作树不一致：用 `%s` 重新预览并确认后再执行；本次未提交任何内容" % command)


def _delivery_resolution_facts(resolution):
    """把解析结果投影成可读事实（成功路径也要如实报告跳过的已落地路径）。"""
    return {
        "ready": sorted(item["path"] for item in resolution if item["state"] == "ready"),
        "already_committed": sorted(item["path"] for item in resolution
                                    if item["state"] == "already_committed"),
        "changed": sorted(item["path"] for item in resolution if item["state"] == "changed"),
        "missing": sorted(item["path"] for item in resolution if item["state"] == "missing"),
    }


def delivery_grant_draft(operation, task_id, contents):
    return [{"source": "TODO human:<来源>", "at": records.now_str(), "subject": [path],
             "object_digest": _delivery_grant_digest(operation, task_id, {path: identity}),
             "choice": "commit", "reason": "TODO（人填写：为什么提交该路径；不提交则移除本条）"}
            for path, identity in contents.items() if identity != "unreadable"]


def _verify_delivery_grants(operation, task_id, grants, contents):
    command = {"session.stop": "stop", "task.abandon": "task-abandon",
               "task.replace": "task-replace"}[operation]
    for grant in grants:
        subjects = set(_subject_paths(grant.get("subject")))
        covered = {path: contents[path] for path in subjects if path in contents}
        if (not covered or subjects != covered.keys() or "unreadable" in covered.values()
                or grant.get("object_digest") != _delivery_grant_digest(operation, task_id, covered)):
            raise TaskError("WF_PREVIEW_STALE", {
                "reason": "commit grant does not bind the current Git content",
                "operation": operation, "task": task_id, "paths": sorted(covered),
            }, next_=f"重新运行 {command} --task {task_id} --draft，展示当前提交内容并取得新的授权")


def _mechanism_commit_grants(operation, task_id, paths, root):
    """无独立提交授权条目时，由主决定/去向决定授权的提交条目（逐次提交授权已退役）。

    内容身份仍由主决定摘要与执行点 `expected_ids` 核对；这里只把路径与当前内容身份
    规范成内部计划使用的 commit 条目，保持既有固定计划/恢复链可复用。
    """
    paths = sorted({str(path) for path in paths or [] if str(path)})
    if not paths:
        return []
    entry = {"at": records.now_str(), "subject": paths, "choice": "commit",
             "reason": "随主决定/disposition 提交（逐次提交授权已退役）"}
    if operation == "task.abandon":
        contents = delivery_blob_ids(root, paths)
        entry["object_digest"] = _delivery_grant_digest(operation, task_id, contents)
    else:
        entry["object_digest"] = ""
    return [entry]


def cmd_task_abandon(ctx, args):
    """单任务放弃（机制稿 §6.4）。

    绑定、写权与「已异常归档但记录组未提交」的续做入口留在这里；
    放弃本体（预览 → 逐项去向 → 提交授权 → 异常终态 → 目录移动 → 记录组提交）
    在 `_apply_abandon()`，供本入口、`task-replace` 与 `run terminate` 共用（入口的绑定
    对象不同：任务 vs 实例，但「放弃一个任务」的判定只有一处）。两处 git 提交经
    `lock.outside` 在锁外执行（机制稿 §4.1），回锁后重读记录再继续。
    """
    from . import cli, lock

    task_id = args.value("--task")
    decision_path = args.value("--decision")
    disposition_path = args.value("--disposition")
    if args.flag("--draft"):
        # 放弃是低频但最易写错的决定（停止决定 + 逐项去向双文件）：给只读骨架。
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "task-abandon --draft requires --task <id>"})
        task = _load_or_fail(ctx, task_id)
        path = task_dir(ctx.root, task_id)
        if path is None:
            raise TaskError("WF_TARGET_MISSING", {"reason": "task directory not found", "task": task_id})
        # `task` 是**结构化**操作对象（人读的 `subject` 仍允许自然语言）：当前命令的显式
        # `--task` 与它不一致时正式入口拒绝，不再用"文本里出现任务 id"当唯一判据。
        decision = [{"source": "TODO human:<来源>", "at": records.now_str(),
                     "subject": f"放弃 {task_id}", "task": task_id, "object_digest": "",
                     "choice": "放弃", "reason": "TODO（人填写：为什么放弃、去向依据）"}]
        # 骨架只列本任务交付面内、真正需要处置的未提交路径（与 _abandon_preview 同一口径）；
        # 不得把全工作树（含他会话在途记录/交付）摆成人必须处置的对象。
        preview = _abandon_preview(ctx, task)
        uncommitted = list(preview.get("uncommitted") or [])
        commit_contents = delivery_blob_ids(ctx.root, uncommitted)
        # 逐路径去向骨架带**预览内容身份**（集合级 preview_digest + 每条 object_digest）：
        # 人只填 action/reason；正式入口核这份身份，而不是按执行时的工作树重新生成。
        disposition = preview_delivery_draft("task.abandon", task_id, commit_contents)
        _pending_op = pending_operation_projection(ctx.root, task)
        return _decision_draft_result(
            ctx, task_id, decision, command="task-abandon",
            out=args.value("--out"), force=args.flag("--force"),
            formal_extra="--disposition <文件>" if uncommitted else None,
            extra_facts={"disposition_draft": disposition,
                         "commit_contents": commit_contents,
                         "shared_missing_references":
                             preview.get("shared_missing_references") or [],
                         **({("pending_spec_update"
                              if _pending_op.get("operation") == "spec.update"
                              else "pending_operation"): _pending_op}
                            if isinstance(_pending_op, dict) else {}),
                         "note": ("有**本任务交付面内**未提交改动时，把 disposition_draft 原样存成文件后"
                                  "填每条 action/reason，再用 --disposition 传入；其中的 contents 与"
                                  "preview_digest 是这份预览的内容身份，不要手改。面外/外来未提交改动"
                                  "不进这份骨架，也不视为本任务的待处置项")})
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-abandon requires --task <id> --decision <path>"})
    # 已异常归档、记录组未入库的重入**不需要决定文件**：放弃决定与逐项处置都在记录里，
    # 续做只是补记录组提交。新会话可能只拿到任务 id、拿不到原决定路径（0.0.76 复现的 F05）。
    _resume_candidate = None
    _reconstructed = False
    if not decision_path:
        try:
            _resume_candidate = load_task(ctx.root, task_id)
        except records.RecordInvalid:
            _resume_candidate = None
        _archived_resume = bool(
            isinstance(_resume_candidate, dict)
            and _resume_candidate.get("status") == "archived"
            and _resume_candidate.get("terminal") == "abnormal")
        _pending_resume = bool(
            isinstance(_resume_candidate, dict)
            and _resume_candidate.get("status") != "archived"
            and _pending_operation_matches(_resume_candidate, "task.abandon"))
        if not (_archived_resume or _pending_resume):
            raise TaskError("WF_USAGE_INVALID", {"reason": "task-abandon requires --task <id> --decision <path>"})
        if _pending_resume:
            _stored = _resume_candidate.get("disposition")
            _stored = _stored if isinstance(_stored, dict) else {}
            _primary = _stored.get("decision")
            if not isinstance(_primary, dict):
                raise TaskError("WF_USAGE_INVALID", {
                    "reason": "persisted abandon decision is incomplete; original decision is required",
                    "task": task_id,
                    "required_materials": [
                        "原放弃决定文件：`--decision <原决定文件>`",
                        "原 disposition 文件（若原记录缺少逐项去向）：`--disposition <原去向文件>`",
                    ],
                }, next_="记录里缺少可重建的放弃决定：带原决定/去向材料重入，或重新 `--draft` 请人确认")
            _plan = _task_commit_plan(_resume_candidate) or {}
            _plan_disp = (_plan.get("authorization") or {}).get("disposition")
            if isinstance(_plan_disp, list):
                _plan_disp = {"changes": _plan_disp}
            if not isinstance(_plan_disp, dict):
                _plan_disp = {
                    "changes": _stored.get("changes") or [],
                    "targets": _stored.get("targets") or [],
                    "pending": _stored.get("pending") or [],
                }
            disposition = _plan_disp
            _reconstructed = True
    decisions = cli._load_decision(decision_path) if decision_path else []
    if _reconstructed:
        decisions = [_primary]
    # 放弃是 §4.6 人签封闭清单：决定的 choice 必须是人给出的"放弃"语义，
    # 不能拿一份"批准"决定把任务异常归档（终审 P2-2；与 rework/replace/stop 同口径）。
    if decisions and not decisions_mod.accepts("abandon", str(decisions[0].get("choice") or "").strip()):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "abandon decision choice must be 放弃|abandon",
                         "choices": [str(item.get("choice") or "") for item in decisions],
                         "exits": ["由人重写决定文件：choice=放弃，subject 记任务 id 与去向依据，再重跑"]})
    if decisions:
        primary = decisions[0]
        if not decisions_mod.decision_binds_task(primary, task_id):
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "abandon decision does not bind this task through its structured `task`",
                "task": task_id,
                "decision_task": primary.get("task"),
                "subject": primary.get("subject"),
                "exits": ["决定必须带结构化 `task`，且等于当前命令的 `--task`（草稿已预填）",
                          "`subject` 只是人读线索，可以自由表述；不用它判定操作对象",
                          f"重新运行 `task-abandon --task {task_id} --draft` 取得预填好的决定"],
            }, next_="决定的 `task` 缺失或不属于当前任务：用当前任务的 --draft 重出决定")
    if not _reconstructed:
        disposition = None
    if disposition_path and not _reconstructed:
        loaded = records.load_json(disposition_path)
        if loaded is None:
            raise TaskError("WF_PATH_INVALID", {"reason": "disposition file missing"})
        disposition = loaded
    _abandon_pre = load_task(ctx.root, task_id)
    if isinstance(_abandon_pre, dict) and _abandon_pre.get("status") != "archived":
        _pre_owner = _unlanded_replace_info(_abandon_pre)
        if _pre_owner is not None:
            _pre_resume = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "task is in an unlanded task.replace intent; finish the replacement instead of abandoning",
                "blocking_source_task": task_id,
                "successor": _pre_owner["successor"], "exits": [_pre_resume]},
                next_=_pre_resume)
        _pre_successor = _successor_unlanded_source(ctx.root, task_id, _abandon_pre)
        if _pre_successor is not None:
            _pre_resume = f"task-replace --task {_pre_successor['task']}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "successor cannot be abandoned while its source replacement is unlanded",
                "blocking_source_task": _pre_successor["task"], "successor": task_id,
                "exits": [_pre_resume]}, next_=_pre_resume)
    write_scope(ctx, task_id, resume=("task.abandon",))
    with lock.acquire(ctx.root, holder_hint="task-abandon", scopes=[f"task:{task_id}"]) as abandon_lock:
        pending_resume = load_task(ctx.root, task_id)
        if pending_resume is not None and pending_resume.get("status") == "archived" \
                and pending_resume.get("terminal") == "abnormal":
            action_holder(ctx)
            payload, abandon_lock = _abandon_resume(ctx, task_id, abandon_lock)
            return payload
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived"})
        _recheck_instance_state(ctx, task_id, stage="task-abandon.lock")
        _abandon_replace_owner = _unlanded_replace_info(task)
        if _abandon_replace_owner is not None:
            _abandon_resume_cmd = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "task is in an unlanded task.replace intent; finish the replacement instead of abandoning",
                "blocking_source_task": task_id,
                "successor": _abandon_replace_owner["successor"],
                "exits": [_abandon_resume_cmd],
            }, next_=_abandon_resume_cmd)
        _abandon_successor_owner = _successor_unlanded_source(ctx.root, task_id, task)
        if _abandon_successor_owner is not None:
            _abandon_successor_cmd = f"task-replace --task {_abandon_successor_owner['task']}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "successor cannot be abandoned while its source replacement is unlanded",
                "blocking_source_task": _abandon_successor_owner["task"],
                "successor": task_id,
                "exits": [_abandon_successor_cmd],
            }, next_=_abandon_successor_cmd)
        payload, abandon_lock = _apply_abandon(ctx, task_id, task, path, decisions,
                                               disposition, holder, abandon_lock)
        return payload


def _reload_after_git(ctx, task_id, path, expected_revision):
    """锁外 git 提交后重读本任务记录（机制稿 §4.1 的锁边界义务）。

    提交期间项目锁已交出，别的写者可以合法改写同一条记录。回锁后一律重读：
    记录不在原位 / 已归档 / revision 变了都停在这里给重入出口，不拿锁外的旧内存继续写，
    也不覆盖别人刚落盘的记录。本次提交按精确路径幂等，重入不会重复提交。
    """
    fresh = records.load_json(os.path.join(path, "task.json"))
    if not isinstance(fresh, dict):
        elsewhere = load_task(ctx.root, task_id)
        if isinstance(elsewhere, dict) and (elsewhere.get("status") == "archived"
                                            or elsewhere.get("terminal")):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "task archived during abandon commit",
                             "task": task_id, "terminal": elsewhere.get("terminal")},
                            next_="对象已归档，不再接受放弃；按 `wf status` 的当前位置选择")
        raise TaskError("WF_TARGET_MISSING",
                        {"task": task_id,
                         "path": os.path.relpath(path, str(ctx.root)).replace(os.sep, "/")},
                        next_="重入 task-abandon 前先用 `wf status` 核对任务目录与记录")
    if fresh.get("status") == "archived" or fresh.get("terminal"):
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "task archived during abandon commit",
                         "task": task_id, "terminal": fresh.get("terminal")},
                        next_="对象已归档，不再接受放弃；按 `wf status` 的当前位置选择")
    if int(fresh.get("revision") or 0) != int(expected_revision or 0):
        raise TaskError("WF_PERSISTENCE_FAILED",
                        {"reason": "task record changed during abandon commit",
                         "task": task_id,
                         "saved_revision": int(expected_revision or 0),
                         "current_revision": int(fresh.get("revision") or 0)},
                        next_="重入 `task-abandon --task <id> --decision <同一决定文件>`："
                              "提交按精确路径幂等，不会重复提交")
    return fresh


ABANDON_DISPOSITION_ACTIONS = {
    "commit": "commit",
    "retain": "retain",
    "reverse": "reverse",
    "transfer": "transfer",
    "保留": "retain",
    "保留现状": "retain",
}


def _normalize_abandon_disposition(ctx, task_id, disposition):
    """校验并归一预览对象 `{preview_digest, contents, changes}` 的每条去向。

    只接受预览入口产出的对象（裸数组/缺 `contents`、`preview_digest` 一律拒绝，2026-12-22）；
    路径统一成仓库相对规范形式（`./src/a.py` 与 `src/a.py` 是同一实际路径），动作归一成
    `commit|retain|reverse|transfer`。缺少动作或动作不在取值域时在首个副作用前拒绝。
    """
    from . import paths as paths_mod

    if disposition is None:
        return None, []
    if not isinstance(disposition, dict):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "disposition must be the preview object {preview_digest, contents, changes}",
            "task": task_id, "got": type(disposition).__name__,
            "exits": ["用预览入口的 disposition_draft 原样作为去向文件，只填 action/reason",
                      "不要只交 changes 数组：contents/preview_digest 是预览内容身份的唯一载体"],
        }, next_="disposition 必须是预览入口给出的对象（含 preview_digest/contents）；重新预览后再试")
    disposition = dict(disposition)
    if "contents" not in disposition or "preview_digest" not in disposition:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "disposition is missing its preview identity (contents/preview_digest)",
            "task": task_id, "missing": [key for key in ("contents", "preview_digest")
                                          if key not in disposition],
            "exits": ["用预览入口的 disposition_draft 原样作为去向文件（含 contents 与 preview_digest）",
                      "只改每条去向的 action/reason；不要手抄或省略身份字段"],
        }, next_="disposition 缺预览身份：用 `--draft`/`--preview` 的 disposition_draft 重新生成")
    if not isinstance(disposition.get("contents"), dict):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "disposition.contents must be a mapping",
            "task": task_id, "got": type(disposition.get("contents")).__name__,
        }, next_="disposition.contents 必须是 {路径: 内容身份} 映射；用预览入口重新生成")
    if (not isinstance(disposition.get("preview_digest"), str)
            or not disposition.get("preview_digest").strip()):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "disposition.preview_digest must be a non-empty string",
            "task": task_id, "got": disposition.get("preview_digest"),
            "exits": ["用预览入口的 disposition_draft 原样作为去向文件（preview_digest 必填）",
                      "干净工作树也要保留空 contents 对应的有效摘要，不要置空"],
        }, next_="disposition.preview_digest 缺失/为空：用预览入口的 disposition_draft 重新生成")
    changes = disposition.get("changes")
    if changes is None:
        changes = []
    if not isinstance(changes, list):
        raise TaskError("WF_PATH_INVALID",
                        {"reason": 'disposition.changes 须为数组',
                         "got": type(changes).__name__})
    normalized = []
    for index, item in enumerate(changes):
        if not isinstance(item, dict):
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "disposition change must be an object",
                             "index": index, "got": type(item).__name__})
        item = dict(item)
        raw = item.get("object")
        if raw is None or str(raw).strip() == "":
            raw = item.get("path")
        if not isinstance(raw, str) or not raw.strip():
            raise TaskError("WF_PATH_INVALID",
                            {"reason": "disposition change requires an object/path",
                             "index": index, "task": task_id})
        try:
            normalized_path = paths_mod.normalize(raw.strip())
        except paths_mod.InvalidPath as exc:
            raise TaskError("WF_PATH_INVALID",
                            {"reason": str(exc), "path": raw, "index": index}) from exc
        other = item.get("path")
        if item.get("object") is not None and other is not None and str(other).strip():
            try:
                other_path = paths_mod.normalize(str(other).strip())
            except paths_mod.InvalidPath as exc:
                raise TaskError("WF_PATH_INVALID",
                                {"reason": str(exc), "path": other, "index": index}) from exc
            if other_path != normalized_path:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "disposition object and path disagree",
                    "index": index, "object": item.get("object"), "path": other,
                    "exits": ["同一处置条目只指向一个实际路径；删除冲突的 object/path 后重入"],
                }, next_="修正 disposition 条目的 object/path 后重入；本次未写入任何记录")
        action_raw = str(item.get("action") or "").strip()
        action = ABANDON_DISPOSITION_ACTIONS.get(action_raw)
        if action is None:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "disposition action must be commit|reverse|transfer|retain",
                "index": index, "object": normalized_path,
                "got": item.get("action"),
                "accepted": ["commit", "reverse", "transfer", "retain"],
                "exits": ["逐路径写明实际去向（commit|reverse|transfer|retain）后重入",
                          "缺失去向的路径不会进入执行；不会替人默认提交或保留"],
            }, next_="为每个待处置路径写明 action（commit|reverse|transfer|retain）后重入")
        if item.get("object") is not None:
            item["object"] = normalized_path
        item["path"] = normalized_path
        item["action"] = action
        normalized.append(item)
    disposition["changes"] = normalized
    for key in ("targets", "pending"):
        if key in disposition and not isinstance(disposition.get(key), list):
            raise TaskError("WF_PATH_INVALID",
                            {"reason": f"disposition {key} must be an array",
                             "got": type(disposition.get(key)).__name__})
    # 预览身份（2026-12-22）：`contents` 是人确认时的逐路径 git 内容身份，`preview_digest`
    # 绑定这份映射。它们由 `--draft`/`--preview` 生成，人只填去向；形状不对即拒绝，
    # 不静默忽略（忽略等于退回"按当前工作树重新生成授权依据"）。
    if "contents" in disposition and disposition.get("contents") is not None:
        contents = disposition.get("contents")
        if not isinstance(contents, dict):
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "disposition contents must be an object mapping path to git content id",
                "task": task_id, "got": type(contents).__name__,
                "exits": ["用 `task-abandon --draft`/`run terminate --preview` 的 disposition_draft",
                          "不要手写 contents：它是预览入口给出的内容身份"],
            })
        for key, value in contents.items():
            try:
                normalized_key = paths_mod.normalize(str(key))
            except paths_mod.InvalidPath as exc:
                raise TaskError("WF_PATH_INVALID",
                                {"reason": str(exc), "path": key, "field": "contents"}) from exc
            if value is not None and not isinstance(value, str):
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "disposition contents values must be git content ids or null",
                    "task": task_id, "path": normalized_key,
                    "got": type(value).__name__,
                })
        disposition["contents"] = {paths_mod.normalize(str(key)): value
                                   for key, value in contents.items()}
    if "preview_digest" in disposition and disposition.get("preview_digest") is not None:
        if not isinstance(disposition.get("preview_digest"), str):
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "disposition preview_digest must be a string",
                "task": task_id, "got": type(disposition.get("preview_digest")).__name__})
    return disposition, normalized


def _abandon_object_matches(root, object_path, path, candidates):
    from . import paths as paths_mod

    return (object_path == path
            or paths_mod.match_declared(root, object_path, path, candidates=candidates))


def _reject_extra_decisions(task_id, decisions, operation):
    """放弃/替换/终止的决定数组只接受首条决定；commit 授权条目已退役。

    内容身份只由去向骨架的 `contents`/`preview_digest` 与逐路径条目的摘要承载
    （2026-12-22）：另附一条 `choice=commit` 只是第二套输入形状，不提供任何能力。
    """
    if len(decisions) <= 1:
        return
    raise TaskError("WF_RECORD_INVALID", {
        "reason": "only the primary decision is accepted; commit grant entries are retired",
        "operation": operation, "task": task_id,
        "extra": [item.get("choice") for item in decisions[1:]],
        "exits": ["删除后续 commit 条目：提交内容身份已由 disposition_draft 的 "
                  "contents/preview_digest 承载",
                  "用预览入口的 disposition_draft 原样作为去向文件，只填 action/reason"],
    }, next_="决定数组只保留首条决定；提交路径的身份写在去向里，不要附 commit 授权条目")


def _declared_delivery_identities(task_id, operation, changes, commit_paths, contents):
    """把"人确认的提交路径"归一到逐路径的内容承诺（唯一实现）。

    内容承诺有两种等价来源：disposition 的 `contents`（含身份本体）与逐路径去向条目的
    `object_digest`。任何一条 commit 路径都必须至少有一个来源；多个来源同时出现时必须一致。
    **不会**用当前工作树补出缺失的承诺（那正是"执行时重新生成授权依据"）。
    """
    entry_digests = {}
    for item in changes or []:
        path = item.get("path")
        if not path or item.get("action") != "commit":
            continue
        digest = item.get("object_digest")
        if isinstance(digest, str) and digest:
            entry_digests[path] = digest
    declared = {}
    missing = []
    conflicts = []
    for path in commit_paths:
        candidates = []
        if path in (contents or {}):
            candidates.append(("contents",
                               _delivery_grant_digest(operation, task_id,
                                                      {path: contents[path]})))
        if path in entry_digests:
            candidates.append(("disposition", entry_digests[path]))
        if not candidates:
            missing.append({"path": path, "reason": "no previewed content identity"})
            continue
        digests = {digest for _source, digest in candidates}
        if len(digests) > 1:
            conflicts.append({"path": path, "reason": "preview identities disagree",
                              "sources": [source for source, _digest in candidates]})
            continue
        declared[path] = candidates[0][1]
    return declared, missing, conflicts


def _resolve_commit_delivery(ctx, task_id, operation, declared, commit_paths):
    """按"预览承诺 vs 当前工作树 / HEAD"给出每个确认提交路径的唯一结论。"""
    ordered = sorted(set(commit_paths))
    current = delivery_blob_ids(ctx.root, ordered) if ordered else {}
    head = head_delivery_ids(ctx.root, ordered) if ordered else {}
    resolution = []
    for path in ordered:
        want = declared.get(path)
        now = current.get(path)
        landed = head.get(path)
        if now == "unreadable":
            state = "unreadable"
        elif want and _delivery_grant_digest(operation, task_id, {path: now}) == want:
            state = "ready"
        elif want and _delivery_grant_digest(operation, task_id, {path: landed}) == want:
            state = "already_committed"
        elif want:
            state = "changed"
        else:
            # 缺内容身份已在 `_declared_delivery_identities` 按"未获提交授权"拒绝；
            # 走到这里只作防御性结论，不臆造可执行状态。
            state = "missing"
        resolution.append({"path": path, "state": state, "declared": want,
                           "current": now, "head": landed})
    return resolution


def _preview_command(operation, task_id, preview_command=None):
    """失败出口里的"重新预览"命令（按操作区分，不能写死 task-abandon）。"""
    if preview_command:
        return preview_command
    if operation == "task.replace":
        return f"task-replace --task {task_id} --preview --decision 原决定文件路径"
    if operation == "run.terminate":
        return "run terminate --run <实例 id> --preview"
    if operation == "task.archive":
        return f"archive --task {task_id} --draft"
    return f"task-abandon --task {task_id} --draft"


def _resolve_abandon_operation(ctx, task_id, task, decisions, disposition, *,
                               preview=None, changes=None, operation="task.abandon",
                               preview_command=None):
    """新放弃操作的全量预检：去向覆盖/唯一、授权覆盖/内容身份、冲突全部在首个副作用前。

    返回解析结果；未覆盖路径与尚未落实的反向/承接路径通过结果字段返回（由调用方按
    既有软出口报告），硬冲突/缺授权直接抛 TaskError（零写入）。
    """
    preview = preview if isinstance(preview, dict) else _abandon_preview(ctx, task)
    pending_paths = sorted(preview.get("uncommitted") or [])
    if changes is None:
        disposition, changes = _normalize_abandon_disposition(ctx, task_id, disposition)
    actions = {}
    uncovered = []
    duplicates = []
    candidates = sorted(set(pending_paths)
                        | {str(item.get("path")) for item in changes
                           if item.get("path")})
    for path in candidates:
        matched = [item for item in changes
                   if _abandon_object_matches(ctx.root, item.get("path") or item.get("object"),
                                              path, candidates)]
        if not matched:
            continue
        if len(matched) > 1:
            duplicates.append({"path": path,
                               "objects": [item.get("path") or item.get("object") for item in matched]})
            continue
        actions[path] = matched[0].get("action")
    uncovered = [path for path in pending_paths if path not in actions]
    if duplicates:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "duplicate or overlapping disposition entries for the same actual path",
            "task": task_id, "duplicates": duplicates,
            "exits": ["每个实际路径只保留一条去向（字面/不同写法/glob 重叠都算重复）",
                      "去掉重复条目后重入；本次未写入任何记录"],
        }, next_="每个实际路径只保留一条去向条目后重入；本次未提交任何内容")
    if uncovered:
        return {"uncovered": sorted(uncovered), "preview": preview,
                "changes": changes, "pending": disposition.get("pending") or [] if isinstance(disposition, dict) else [],
                "retain_paths": [], "commit_paths": [], "expected_ids": {},
                "decision_digest": _operation_decision_digest(
                    decisions, {"disposition": disposition})}
    unresolved = sorted(path for path, action in actions.items()
                        if action in ("reverse", "transfer") and path in set(pending_paths))
    commit_paths = sorted(path for path, action in actions.items() if action == "commit")
    contents = disposition.get("contents") if isinstance(disposition, dict) else None
    contents = dict(contents or {})
    preview_digest = (disposition.get("preview_digest")
                      if isinstance(disposition, dict) else "") or ""
    # 集合身份必须始终核对（`preview_digest` 已在归一阶段要求非空；空 contents 也合法，
    # 它对应"无待处置改动"的有效摘要）。不能因为摘要为空/contents 为空就退回只核逐路径摘要。
    if isinstance(disposition, dict):
        expected_preview = preview_contents_digest(operation, task_id, contents)
        if preview_digest != expected_preview:
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "disposition preview identity does not match its contents",
                "task": task_id, "preview_digest": preview_digest,
                "computed": expected_preview,
                "exits": ["disposition 的 contents/preview_digest 必须来自同一次预览，不要手改",
                          "重新预览并确认新决定"],
            }, next_="disposition 的预览身份与其内容不一致：重新预览后重入；本次未写入任何记录")
        not_previewed = sorted(path for path in actions if path not in contents)
        if not_previewed:
            raise TaskError("WF_PREVIEW_STALE", {
                "reason": "disposition names paths that were not part of the preview",
                "task": task_id, "paths": not_previewed,
                "previewed": sorted(contents),
                "exits": ["只对人当时看到的路径写去向；新出现的路径会要求重新预览",
                          "重新运行预览命令取得覆盖当前工作树的新骨架"],
            }, next_="disposition 里有预览未展示的路径：重新预览后重入；本次未写入任何记录")
    if commit_paths:
        # 共享结构文件的悬空引用是结构性错误：先于内容身份核验（只读、零写入）。
        _ensure_abandon_shared_structure_refs(ctx, task_id, commit_paths)
    _reject_extra_decisions(task_id, decisions, operation)
    declared, identity_missing, identity_conflicts = _declared_delivery_identities(
        task_id, operation, changes, commit_paths, contents)
    if identity_missing:
        # 去向写了 commit，但没有任何预览内容身份（也没有兼容的提交授权条目）覆盖它：
        # 这与"未获提交授权"是同一业务事实，按既有码给出可执行的补齐出口。
        raise TaskError("WF_COMMIT_NOT_AUTHORIZED", {
            "reason": "paths marked commit have no previewed content identity",
            "operation": operation, "task": task_id,
            "uncovered": [item["path"] for item in identity_missing],
            "paths": commit_paths,
            "index_untouched": True,
            "exits": [f"重新运行预览入口（task-abandon --task {task_id} --draft / "
                      "task-replace --preview / run terminate --preview），"
                      "把 disposition_draft 原样存成去向文件后只填 action/reason",
                      "或把该路径的 disposition 改为 retain（保留现场）并按人的决定重入",
                      "正式入口不会按当前工作树重新生成授权依据"],
        }, next_="提交路径缺预览内容身份：用预览入口的 disposition_draft 重新确认后重入；本次未提交任何内容")
    if identity_conflicts:
        raise TaskError("WF_PREVIEW_STALE", {
            "reason": "commit paths have inconsistent previewed content identities",
            "operation": operation, "task": task_id,
            "problems": identity_conflicts,
            "paths": commit_paths,
            "index_untouched": True,
            "exits": [f"重新运行预览入口（task-abandon/task-replace --preview 或 "
                      f"run terminate --preview）取得带内容身份的去向骨架",
                      "把 disposition_draft 原样保存后只填 action/reason（不要手改 contents/preview_digest）",
                      "不得由正式入口按当前工作树重新生成授权依据"],
        }, next_=(f"提交路径的预览内容身份互相矛盾：用 `{_preview_command(operation, task_id, preview_command)}` "
                  "重新预览并确认后重入；本次未提交任何内容"))
    resolution = _resolve_commit_delivery(ctx, task_id, operation, declared,
                                          commit_paths)
    _raise_unresolved_delivery(operation, task_id, resolution,
                               _preview_command(operation, task_id, preview_command))
    ready = [item["path"] for item in resolution if item["state"] == "ready"]
    already_committed = [item["path"] for item in resolution
                         if item["state"] == "already_committed"]
    commit_paths = sorted(ready)
    expected_ids = {}
    for item in resolution:
        if item["state"] == "ready":
            expected_ids[item["path"]] = item["current"]
    retain_paths = sorted(path for path, action in actions.items() if action == "retain")
    settled_paths = sorted(set(ready) | set(already_committed) | set(retain_paths))
    return {
        "uncovered": [], "preview": preview,
        "changes": changes,
        "pending": disposition.get("pending") or [] if isinstance(disposition, dict) else [],
        "retained_list": retain_paths,
        "retain_paths": retain_paths,
        "commit_paths": commit_paths,
        "already_committed_paths": already_committed,
        "settled_paths": settled_paths,
        "delivery_resolution": _delivery_resolution_facts(resolution),
        "expected_ids": expected_ids,
        "unresolved": unresolved,
        "decision_digest": _operation_decision_digest(
            decisions, {"disposition": disposition}),
    }


def _stored_abandon_pending(task, plan):
    """已有固定计划/记录里的未落实项（空列表表示无待决项）。"""
    stored = task.get("disposition") if isinstance(task, dict) else None
    if isinstance(stored, dict) and isinstance(stored.get("pending"), list):
        return list(stored.get("pending"))
    disposition = ((plan or {}).get("authorization") or {}).get("disposition")
    if isinstance(disposition, list):
        return []
    if isinstance(disposition, dict) and isinstance(disposition.get("pending"), list):
        return list(disposition.get("pending"))
    return []


def _abandon_pending_error(task_id, pending):
    return TaskError("WF_WORKSPACE_UNRESOLVED", {
        "reason": "disposition.pending records unresolved items; abandon cannot proceed",
        "task": task_id, "pending": list(pending or []),
        "index_untouched": True,
        "exits": ["先实际处置 disposition.pending 列出的未落实项，再从 disposition 移除后重入",
                  "待决时不继续业务、不提前归档；不会先提交业务改动再报未落实"],
    }, next_="先落实 disposition.pending 中的未落实项后再放弃；本次未提交任何内容")


def _abandon_archive_preflight(ctx, task_id, task, commit_paths, *, check_index=True):
    """放弃/替换/终止共用的目标位置与暂存冲突预检（只读、零写入）。

    目标目录已存在时在业务提交前拒绝；拟提交路径已被用户独立暂存时也用与
    `_commit_paths` 同一个判据拒绝，不等到提交器才发现。执行点仍会重新核对。
    """
    destination = _archive_destination(ctx.root, task)
    if os.path.exists(destination):
        raise TaskError("WF_TARGET_COLLISION", {
            "reason": "archive destination already exists",
            "task": task_id,
            "destination": os.path.relpath(destination, str(ctx.root)).replace(os.sep, "/"),
            "index_untouched": True,
            "exits": ["核对同名归档目录是否已有记录，不覆盖或合并既有目录",
                      "由人清理/移走冲突目标后重入；本次未提交任何内容"],
        }, next_="归档目标位置已存在：先核对并处置目标位置后重入")
    if check_index and commit_paths:
        conflict_error = _index_conflict_error(ctx.root, list(commit_paths), task_id=task_id)
        if conflict_error is not None:
            raise conflict_error


def _new_abandon_commit_plan(ctx, task_id, path, operation, decision_digest, disposition_norm,
                             commit_paths, expected_ids, already_committed_paths):
    """构造唯一形状的放弃固定计划（_apply_abandon 与替换首意图登记共用同一实现）。"""
    old_rel_now = os.path.relpath(path, str(ctx.root)).replace(os.sep, "/")
    projected, fixed_record_files = _record_group_git_files(ctx.root, path)
    if projected is None or fixed_record_files is None:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "abandon record group files cannot be fixed before commit",
            "task": task_id, "record": old_rel_now})
    return {
        "schema": 1,
        "operation": operation,
        "action_id": None,
        "authorization": {
            "decision_digest": decision_digest,
            "disposition": disposition_norm,
            "already_committed": sorted(already_committed_paths or []),
        },
        "head_before": actions.head_of(ctx.root),
        "segments": {
            "changes": {"paths": list(commit_paths or []),
                        "expected_ids": dict(expected_ids or {}),
                        "deletions": []},
            "record": {"files": dict(fixed_record_files),
                       "deletions": _tracked_under(ctx.root, old_rel_now)},
        },
    }


def abandon_operation_preflight(ctx, task_id, task, decisions, disposition,
                                operation="task.abandon", preview_command=None):
    """组合入口（实例终止）在写父对象状态前复用的放弃全量预检（零写入）。

    与 `_apply_abandon` 共用同一对象绑定、去向解析、授权/内容身份和固定计划判据；
    返回解析结果；任何可提前确定的缺口在调用方写 `closing` 之前抛出。
    """
    if not decisions or not isinstance(decisions[0], dict):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "abandon decision is required",
            "task": task_id,
        }, next_="为终止计划中的放弃条目提供完整决定（六字段齐全）")
    if not decisions_mod.decision_binds_task(decisions[0], task_id):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "abandon decision does not bind this task through its structured `task`",
            "task": task_id,
            "decision_task": decisions[0].get("task"),
            "subject": decisions[0].get("subject"),
            "exits": ["内联决定必须带结构化 `task`，且等于该计划条目的 `object`（预览骨架已预填）",
                      "`subject` 只是人读线索，不参与对象判定"],
        }, next_="为当前任务重写内联放弃决定（含结构化 task）后重入；本次未写入任何记录")
    preview = _abandon_preview(ctx, task)
    disposition_norm, changes = _normalize_abandon_disposition(ctx, task_id, disposition)
    decision_digest = _operation_decision_digest(
        decisions, {"disposition": disposition_norm})
    existing_plan = _task_commit_plan(task)
    same_operation = _pending_operation_matches(task, operation)
    if operation != "task.replace" and _pending_operation_matches(task, "task.replace"):
        _occupy_resume = f"task-replace --task {task_id}"
        raise TaskError("WF_ACTION_INCOMPLETE", {
            "reason": "an unlanded task.replace intent owns this task; finish it before another abandon-like operation",
            "task": task_id, "operation": operation, "exits": [_occupy_resume],
        }, next_=_occupy_resume)
    if existing_plan is not None and not same_operation:
        _landing_detail = _plan_irreversible_landing_detail(
            ctx.root, existing_plan, task_id, task=task)
        _landing = _landing_detail["state"]
        if _landing == "violating":
            _raise_plan_landing_violation(ctx, _landing_detail, task_id, operation)
        if _landing == "unknown":
            _raise_plan_landing_unknown(ctx.root, existing_plan, task_id,
                                        existing_plan.get("operation") or operation)
        if _landing == "landed":
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "another unfinished operation already landed its commit",
                "task": task_id, "operation": existing_plan.get("operation"),
                "head": actions.head_of(ctx.root),
                "exits": ["先重入原操作完成剩余步骤，不要用新的放弃决定覆盖已落地内容"],
            }, next_="先完成已落地的原操作剩余步骤")
    if (same_operation
            and (existing_plan.get("authorization") or {}).get(
                "decision_digest") != decision_digest):
        _landing_detail = _plan_irreversible_landing_detail(
            ctx.root, existing_plan, task_id, task=task)
        _landing = _landing_detail["state"]
        if _landing == "violating":
            _raise_plan_landing_violation(ctx, _landing_detail, task_id, operation)
        if _landing == "unknown":
            _raise_plan_landing_unknown(ctx.root, existing_plan, task_id, operation)
        if _landing == "not_landed":
            same_operation = False
        else:
            raise TaskError("WF_RECORD_INVALID", dict({
                "reason": "a different decision arrived after this abandon operation started",
                "task": task_id, "operation": operation,
                "head": actions.head_of(ctx.root),
                "exits": ["用原决定与已固定内容续做，或由人核对已落地提交后处置"],
            }, **({"exits": [f"task-replace --task {task_id}"]} if operation == "task.replace" else {})),
                            next_=(f"task-replace --task {task_id}" if operation == "task.replace"
                                   else "同一放弃操作已固定原内容；恢复原字节重入或用新决定重新发起"))
    if same_operation:
        stored_pending = _stored_abandon_pending(task, existing_plan)
        if stored_pending:
            raise _abandon_pending_error(task_id, stored_pending)
        changes_seg = (existing_plan.get("segments") or {}).get("changes") or {}
        fixed_changes = list(changes_seg.get("paths") or [])
        changes_expected = dict(changes_seg.get("expected_ids") or {})
        _detail = _plan_landed_since_head_detail(
            ctx.root, existing_plan, "changes", task_id, task=task)
        state = _detail.get("state")
        if state == "violating":
            _raise_plan_landing_violation(ctx, _detail, task_id, operation)
        if state == "unknown":
            _raise_plan_landing_unknown(ctx.root, existing_plan, task_id, operation)
        landed = state == "landed"
        if not landed:
            _ensure_abandon_shared_structure_refs(
                ctx, task_id, fixed_changes, resume_plan=True)
            fixed_record_files = dict(
                (existing_plan.get("segments") or {}).get("record", {}).get("files") or {})
            if fixed_record_files:
                _ok, _facts = _verify_fixed_record_files(
                    ctx.root, task_dir(ctx.root, task_id), fixed_record_files,
                    task_id=task_id)
                if not _ok:
                    raise TaskError("WF_RECORD_INVALID",
                                    dict(_facts, stage="abandon.record"),
                                    next_="恢复首次核过的记录字节后重入；或重新出草稿确认新决定")
        _abandon_archive_preflight(ctx, task_id, task, fixed_changes,
                                   check_index=not landed)
        return {
            "same_operation": True, "changes_landed": landed,
            "commit_paths": fixed_changes, "expected_ids": changes_expected,
        }
    if disposition_norm is None and (
            preview.get("uncommitted") or preview.get("required_disposition_for")):
        raise TaskError("WF_SEMANTIC_DECISION", {
            "reason": "abandon disposition is required while WIP is uncommitted",
            "task": task_id, "preview": preview,
            "need": ["--disposition 覆盖 preview.uncommitted 的每一项"],
        }, next_="为终止计划的放弃条目补 disposition（逐路径去向）后重入；本次未写入任何记录")
    resolution = _resolve_abandon_operation(
        ctx, task_id, task, decisions, disposition_norm, preview=preview,
        changes=changes, operation=operation, preview_command=preview_command)
    if resolution.get("uncovered"):
        raise TaskError("WF_WORKSPACE_UNRESOLVED", {
            "reason": "abandoned task has un-disposed WIP",
            "task": task_id, "uncovered": resolution["uncovered"],
            "preview": preview,
        }, next_="给该任务补 disposition（逐路径去向）后重入；本次未写入任何记录")
    if resolution.get("unresolved"):
        raise TaskError("WF_WORKSPACE_UNRESOLVED", {
            "reason": "abandon disposition paths still have unresolved WIP",
            "task": task_id, "leftover": resolution["unresolved"],
            "preview": preview,
        }, next_="这些路径的去向尚未实际落实：先实际处置（提交授权/保留现场）后重入")
    if resolution.get("pending"):
        raise _abandon_pending_error(task_id, resolution["pending"])
    _abandon_archive_preflight(ctx, task_id, task, resolution["commit_paths"])
    _ensure_abandon_shared_structure_refs(ctx, task_id, resolution["commit_paths"])
    return dict(resolution, same_operation=False, changes_landed=False,
                disposition_norm=disposition_norm, decision_digest=decision_digest)


def _apply_abandon(ctx, task_id, task, path, decisions, disposition, holder, lock_handle,
                   operation="task.abandon", preview_command=None,
                   outer_action=None, outer_inputs=None, resume_command=None):
    """放弃本体（机制稿 §6.4）：调用方负责绑定/写权与「任务未归档」的前置。

    两处 git 提交（WIP 去向、放弃记录组）是子进程（可能含 hook/签名），经
    `lock.outside` 在锁外执行；回锁后重读记录再继续（机制稿 §4.1）。返回
    `(payload, lock_handle)`，调用方用同一句柄继续持锁。

    提交内容核验不是可选强度：直接入口、实例终止与替换共用同一必要约束（始终核验）。
    """
    from . import cli  # noqa: F401  （保留入口层引用，便于调试时同源调用）
    from . import lock as lock_mod
    from . import paths as paths_mod

    existing_failure = _task_has_proven_commit_failure(task, root=ctx.root)
    if existing_failure is not None:
        code = ("WF_COMMIT_NOT_AUTHORIZED" if existing_failure.get("extra")
                else "WF_PERSISTENCE_FAILED")
        raise TaskError(code, dict(
            existing_failure, commit_failure=existing_failure,
            stage=existing_failure.get("stage") or "abandon.changes",
            violation=True, proven_violation=True,
            evidence="persisted_commit_failure",
            exits=["按 `inspect` 只读核对该任务记录与已证明的不合规提交",
                   "由人决定 `git revert`/重置或恢复原字节后重新核实；"
                   "不因重入或干净克隆把它重新认定为成功"]))
    if operation != "task.replace" and _pending_operation_matches(task, "task.replace"):
        _occupy_resume = f"task-replace --task {task_id}"
        raise TaskError("WF_ACTION_INCOMPLETE", {
            "reason": "an unlanded task.replace intent owns this task; finish it before another abandon-like operation",
            "task": task_id, "operation": operation, "exits": [_occupy_resume],
        }, next_=_occupy_resume)
    # 主决定必须唯一绑定当前任务；不能拿任务 A 的放弃决定操作任务 B。
    if decisions and not decisions_mod.decision_binds_task(decisions[0], task_id):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "abandon decision does not bind this task through its structured `task`",
            "task": task_id,
            "decision_task": decisions[0].get("task"),
            "subject": decisions[0].get("subject"),
            "exits": ["决定必须带结构化 `task`，且等于当前命令的显式对象（草稿已预填）",
                      "`subject` 只是人读线索，可以自由表述；不用它判定操作对象",
                      f"重新运行 `task-abandon --task {task_id} --draft` 取得预填好的决定"],
        }, next_="决定的 `task` 缺失或不属于当前任务：用当前任务的 --draft 重出决定")
    preview = _abandon_preview(ctx, task)
    # 输入形态归一与逐路径去向校验（路径表示先规范成仓库相对形式，冲突/缺失去向在
    # 首个写入与提交之前拒绝）。
    disposition, changes = _normalize_abandon_disposition(ctx, task_id, disposition)
    # 空处置（工作树干净 / 无必须处置项）应放行，而不是卡在预览态：
    # 「没给处置」与「处置为空」是两回事，前者要预览、后者是有效结论。
    needs_disposition = bool(preview.get("uncommitted")) or bool(preview.get("required_disposition_for"))
    if disposition is None and needs_disposition:
        return codes.result(
            "WF_SEMANTIC_DECISION",
            object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
            next_="人逐项给出 --disposition（object/decision_ref/reason）后重入",
            facts={"preview": preview,
                   "need": ["--disposition 覆盖 preview.uncommitted 的每一项"],
                   "note": "预览只读；本次未写入任何记录"},
        ), lock_handle
    decision_digest = _operation_decision_digest(decisions, {"disposition": disposition})
    inputs = {"task": task_id, "kind": "abandon", "decision_digest": decision_digest}
    existing_action = task.get("action") if isinstance(task.get("action"), dict) else {}
    existing_plan = _task_commit_plan(task)
    same_operation = _pending_operation_matches(task, operation)
    if existing_plan is not None and not same_operation:
        _landing_detail = _plan_irreversible_landing_detail(
            ctx.root, existing_plan, task_id, task=task)
        _landing = _landing_detail["state"]
        if _landing == "violating":
            _raise_plan_landing_violation(ctx, _landing_detail, task_id, operation)
        if _landing == "unknown":
            _raise_plan_landing_unknown(ctx.root, existing_plan, task_id,
                                        existing_plan.get("operation") or operation)
        if _landing == "landed":
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "another unfinished operation already landed its commit",
                "task": task_id, "operation": existing_plan.get("operation"),
                "head": actions.head_of(ctx.root),
                "exits": ["先重入原操作完成剩余步骤，不要用新的放弃决定覆盖已落地内容",
                          "按 `status --task` 核对未完成操作"],
            }, next_="先完成已落地的原操作剩余步骤")
    if same_operation and (existing_plan.get("authorization") or {}).get(
            "decision_digest") != decision_digest:
        # 是否允许换成新决定只看原操作有没有产生不可逆业务副作用；分支上由无关提交
        # 推进的 HEAD 不构成原操作的副作用（未落地内容的旧计划可安全被新决定替换）。
        _landing_detail = _plan_irreversible_landing_detail(
            ctx.root, existing_plan, task_id, task=task)
        _landing = _landing_detail["state"]
        if _landing == "violating":
            _raise_plan_landing_violation(ctx, _landing_detail, task_id, operation)
        if _landing == "unknown":
            _raise_plan_landing_unknown(ctx.root, existing_plan, task_id, operation)
        if _landing == "not_landed":
            same_operation = False
        else:
            raise TaskError("WF_RECORD_INVALID", dict({
                "reason": "a different decision arrived after this abandon operation started",
                "task": task_id, "operation": operation,
                "head": actions.head_of(ctx.root),
                "exits": ["用原决定与已固定内容续做，或由人核对已落地提交后处置"],
            }, **({"exits": [f"task-replace --task {task_id}"]} if operation == "task.replace" else {})),
                            next_=(f"task-replace --task {task_id}" if operation == "task.replace"
                                   else "同一放弃操作已固定原内容；恢复原字节重入或用新决定重新发起"))
    # R24：未提交改动须「已授权提交」或「由人实际处置」，不遗留无主 WIP（机制稿 §6.4）。
    # 所有可提前确定的去向/冲突/授权/内容身份在首次写入或提交前核完；已有固定计划的重试
    # 沿用原计划（内容变化由执行点按固定身份拒绝），不重复绑定当前工作树。
    preview_uncommitted = list(preview["uncommitted"])
    changes_commit = None
    settled_paths = set()
    if same_operation:
        action = _pending_operation_action(task, operation) or existing_action
        plan = existing_plan
        changes_seg = (plan.get("segments") or {}).get("changes") or {}
        fixed_changes = list(changes_seg.get("paths") or [])
        changes_expected = dict(changes_seg.get("expected_ids") or {})
        fixed_record_files = dict((plan.get("segments") or {}).get("record", {}).get("files") or {})
        _changes_detail = _plan_landed_since_head_detail(
            ctx.root, plan, "changes", task_id, task=task)
        _changes_state = _changes_detail["state"]
        if _changes_state == "violating":
            _raise_plan_landing_violation(ctx, _changes_detail, task_id, operation)
        if _changes_state == "unknown":
            _raise_plan_landing_unknown(ctx.root, plan, task_id, operation)
        changes_landed = _changes_state == "landed"
        if not changes_landed:
            _ensure_abandon_shared_structure_refs(
                ctx, task_id, fixed_changes, resume_plan=True)
        if not changes_landed:
            _ok_early, _early_facts = _verify_fixed_record_files(
                ctx.root, path, fixed_record_files, task_id=task_id)
            if not _ok_early:
                raise TaskError("WF_RECORD_INVALID",
                                dict(_early_facts, stage="abandon.record"))
        stored = task.get("disposition") if isinstance(task.get("disposition"), dict) else {}
        plan_disposition = (plan.get("authorization") or {}).get("disposition") or {}
        if isinstance(plan_disposition, list):
            plan_disposition = {"changes": plan_disposition}
        stored_changes = stored.get("changes")
        if not isinstance(stored_changes, list):
            stored_changes = (plan_disposition or {}).get("changes") or changes
        stored_retained = stored.get("retained")
        if not isinstance(stored_retained, list):
            stored_retained = sorted({str(item.get("path") or item.get("object"))
                                      for item in stored_changes
                                      if isinstance(item, dict)
                                      and str(item.get("action") or "") == "retain"
                                      and (item.get("path") or item.get("object"))})
        stored_pending = _stored_abandon_pending(task, plan)
        changes = stored_changes
        retain_paths = sorted({str(item) for item in stored_retained if str(item)})
        pending = stored_pending
        settled_paths = set(
            (plan.get("authorization") or {}).get("already_committed") or [])
    else:
        resolution = _resolve_abandon_operation(
            ctx, task_id, task, decisions, disposition, preview=preview,
            changes=changes, operation=operation, preview_command=preview_command)
        if resolution.get("uncovered"):
            return codes.result(
                "WF_WORKSPACE_UNRESOLVED",
                object={"id": task_id, "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                next_="在 disposition.changes 中为每个未提交路径给出实际去向后重入",
                facts={"preview": preview, "uncovered": resolution["uncovered"]},
            ), lock_handle
        if resolution.get("unresolved"):
            return codes.result(
                "WF_WORKSPACE_UNRESOLVED",
                object={"id": task_id, "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                next_="这些路径的去向尚未实际落实（仍有未提交差异）：先实际处置（提交授权/保留现场）后重入",
                facts={"preview": preview, "leftover": resolution["unresolved"]},
            ), lock_handle
        changes = resolution["changes"]
        retain_paths = resolution["retain_paths"]
        pending = resolution["pending"]
        fixed_changes = resolution["commit_paths"]
        changes_expected = dict(resolution["expected_ids"])
        settled_paths = set(resolution.get("settled_paths") or [])
        already_committed_paths = list(resolution.get("already_committed_paths") or [])
        changes_landed = False
        _ensure_abandon_shared_structure_refs(ctx, task_id, fixed_changes)
        plan = _new_abandon_commit_plan(ctx, task_id, path, operation, decision_digest,
                                        disposition, fixed_changes, changes_expected,
                                        already_committed_paths)
        fixed_record_files = dict(plan["segments"]["record"]["files"])
        if not changes_landed:
            _ok_early, _early_facts = _verify_fixed_record_files(
                ctx.root, path, fixed_record_files, task_id=task_id)
            if not _ok_early:
                raise TaskError("WF_RECORD_INVALID",
                                dict(_early_facts, stage="abandon.record"))
        action = actions.new_action(
            "task.abandon", _owner(holder), int(task.get("revision", 0)), inputs,
            steps=["record_decision", "apply_disposition"],
            head_before=actions.head_of(ctx.root))
        plan["action_id"] = action.get("id")
        action["state"] = "applying"
        changes_landed = False
    if outer_action is not None:
        # 外层 task.replace 的固定动作身份、inputs 与候选关系只有一份事实来源；
        # 内层放弃计划只在自己的 segments 中持有业务/记录文件内容身份，
        # plan.replace 仅存身份引用，供状态投影快速定位继任者，不复制决定/继承副本。
        action = dict(outer_action)
        inputs = dict(outer_inputs or (action.get("inputs") if isinstance(action.get("inputs"), dict) else None)
                      or inputs)
        action["inputs"] = dict(inputs)
        action["inputs_digest"] = actions.inputs_digest(inputs)
        action["state"] = "applying"
        if isinstance(plan, dict):
            plan["replace"] = {"task": task_id, "successor": inputs.get("successor")}
            plan["action_id"] = action.get("id")
    if pending:
        raise _abandon_pending_error(task_id, pending)
    _abandon_archive_preflight(ctx, task_id, task, fixed_changes,
                               check_index=not changes_landed)
    # 业务决定与固定计划必须在任何索引/提交副作用之前落盘：重入只消费这份已核实事实。
    # 若计划/处置/动作快照均已是当前目标值（例如同决定连续重试失败且外部字段未变），
    # 跳过 save_task，不让 revision/updated_at 空涨。
    _track_keys = ("disposition", "commit_grants", "pending_operation", "action", "successor_id")
    _before_digests = {key: records.plain_digest(task.get(key)) for key in _track_keys}
    if not (same_operation and isinstance(task.get("disposition"), dict)):
        task["disposition"] = {
            "kind": "abandon",
            "decision": decisions[0],
            "changes": changes,
            "retained": retain_paths,
            "targets": (disposition or {}).get("targets") or [],
            "pending": pending,
        }
    task["commit_grants"] = []
    _set_pending_operation(task, operation, action, plan)
    task["action"] = action
    _after_digests = {key: records.plain_digest(task.get(key)) for key in _track_keys}
    if _before_digests != _after_digests:
        task = save_task(ctx.root, path, task)
    else:
        task = dict(task, revision=int(task.get("revision") or 0))
    if fixed_changes and not changes_landed:
        # K6 第 2/5 类第二份确认已退役（2026-12-13 人裁）：本批只是放弃时按授权提交，
        # 授权覆盖已由上面的 `fixed_changes` 过滤表达；未覆盖路径根本进不了这里。
        # 业务提交可能含 git hook/签名：释放项目锁交给 git 自己的索引锁，回锁后重读记录
        # （与 archive/stop 同一边界；锁外窗口里别的写者可以取锁）。
        try:
            changes_commit = lock_mod.outside(
                lock_handle, ctx.root,
                lambda: _commit_paths(ctx.root, fixed_changes,
                                      f"wf: abandon {task_id}\n\nwf-task: {task_id}"
                                      f"{_chain_trailer(task)}",
                                      expected_ids=changes_expected),
                holder_hint="task-abandon")
        except TaskError as exc:
            _facts = dict(getattr(exc, "facts", None) or {})
            if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                    and _facts.get("commit")):
                _save_task_commit_failure(ctx, task_id, path, "abandon.changes",
                                          operation, exc)
                raise _commit_stage_failure(
                    exc, stage="abandon.changes", task_id=task_id,
                    retry=("由人核对 facts.commit/extra 与当前 HEAD/Index 后合法处置并重新核实；"
                           "不自动制造补偿提交，不重放原决定覆盖已证明失败")) from exc
            if exc.code not in ("WF_PERSISTENCE_FAILED", "WF_COMMIT_NOT_AUTHORIZED"):
                raise
            raise _commit_stage_failure(
                exc, stage="abandon.changes", task_id=task_id,
                retry=((f"恢复首次固定时核过的那份原字节后重入 "
                        f"`{resume_command or f'task-replace --task {task_id}'}`（沿用同一决定与处置文件）；"
                        f"如内容确实要变，由人给出新的决定")
                       if operation == "task.replace" else
                       (f"恢复首次固定时核过的那份原字节后重入 "
                        f"`task-abandon --task {task_id}`（沿用同一决定与处置文件）；"
                        f"如内容确实要变，由人给出新的决定"))) from exc
        task = _reload_after_git(ctx, task_id, path, task.get("revision"))
        _recheck_instance_state(ctx, task_id, allow_cursor=True,
                                allow_closing=True, stage="abandon.commit")
    elif fixed_changes and changes_landed:
        changes_commit = {
            "committed": True, "already_clean": True,
            "paths": sorted(changes_expected), "committed_now": [],
            "satisfied": sorted(changes_expected), "head": actions.head_of(ctx.root),
        }
    # 设计稿 §5.6：放弃可「保留现状」并记录风险——retain 是合法去向，不再要求
    # 提交/反向修正/承接才放行（2026-11-30 盲审 16-①-2）。
    # 已确认并已由另一个合法操作落地的路径（`already_committed_paths`）同样算已处置：
    # 人不为它重复提交；工作树里后来多出来的改动保持未提交并被如实报告。
    settled_paths = set(settled_paths) | set(retain_paths) | set(fixed_changes)
    leftover = [path for path in scope.uncommitted_paths(ctx.root)
                if path in set(preview_uncommitted) and path not in settled_paths]
    if leftover:
        return codes.result(
            "WF_WORKSPACE_UNRESOLVED",
            object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
            next_="为残留路径补提交授权，或由人实际处置（提交/反向修正/承接）后重入",
            facts={"leftover": leftover, "granted": sorted(fixed_changes), "preview": preview,
                   "settled": sorted(settled_paths)},
        ), lock_handle
    # 记录组非 task 文件在提交前已经固定；终态写盘后只按固定映射绑定，不重扫目录。
    _ok, _fixed_facts = _verify_fixed_record_files(ctx.root, path, fixed_record_files,
                                                   task_id=task_id)
    if not _ok:
        raise TaskError("WF_RECORD_INVALID", dict(_fixed_facts, stage="abandon.record"))
    destination = _archive_destination(ctx.root, task)
    old_rel = os.path.relpath(path, str(ctx.root)).replace(os.sep, "/")
    record_rel_future = os.path.relpath(destination, str(ctx.root)).replace(os.sep, "/")
    tracked_old = list(plan.get("segments", {}).get("record", {}).get("deletions") or [])
    allowed_paths = sorted({f"{record_rel_future}/task.json"}
                           | {f"{record_rel_future}/{relative}" for relative in fixed_record_files}
                           | set(tracked_old))
    task["paused"] = False
    task["suspended"] = False
    task["terminal"] = "abnormal"
    task["status"] = "archived"
    task["archived_at"] = records.now_str()
    task["moved_from"] = old_rel
    task["record_commit_token"] = "wfrec-" + uuid.uuid4().hex
    task["record_commit_parent"] = actions.head_of(ctx.root)
    task["record_commit_paths"] = allowed_paths
    _clear_pending_operation(task)
    _clear_spec_pending_operation(task)
    if action.get("state") != "done":
        task = _finish_task_action(ctx, path, task, operation, holder, inputs, action)
    else:
        task = save_task(ctx.root, path, task)
    # 记录组身份必须在移动/提交前固定（含旧位置可预见的删除与固定文件集合）。
    if bind_fixed_record_identity(ctx.root, path, fixed_record_files) is None:
        _ok2, _facts2 = _verify_fixed_record_files(ctx.root, path, fixed_record_files,
                                                   task_id=task_id)
        raise TaskError("WF_RECORD_INVALID", dict(_facts2, stage="abandon.record"))
    task = records.load_json(os.path.join(path, "task.json"))
    _move_task(ctx.root, path, destination, task)
    task = records.load_json(os.path.join(destination, "task.json"))
    record_rel = os.path.relpath(destination, str(ctx.root)).replace(os.sep, "/")
    moved_from = _moved_from(ctx.root, old_rel) or task.get("moved_from")
    record_expected = record_group_commit_ids(ctx.root, record_rel, old_rel=moved_from)
    force_record_paths = _fixed_group_force_paths(record_rel, record_expected)
    record_message = f"wf: abandon {task_id}\n\nwf-task: {task_id}"
    if task.get("record_commit_token"):
        record_message += f"\nwf-record-token: {task['record_commit_token']}"
    # 记录组提交同样是 git 子进程（可能含 hook/签名）：锁外执行，回锁后只做只读核对。
    try:
        lock_mod.outside(
            lock_handle, ctx.root,
            lambda: _commit_paths(ctx.root, [record_rel], record_message,
                                  moved_from=moved_from, force_paths=force_record_paths,
                                  expected_ids=record_expected),
            holder_hint="task-abandon")
    except TaskError as exc:
        _facts = dict(getattr(exc, "facts", None) or {})
        if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                and _facts.get("commit")):
            _save_task_commit_failure(ctx, task_id, destination, "abandon.record",
                                      operation, exc, committed=changes_commit)
            extra_facts = _persist_task_failure_fact_commit(
                ctx.root, record_rel, task_id, operation, exc)
            wrapped = _commit_stage_failure(
                exc, stage="abandon.record", task_id=task_id, committed=changes_commit,
                retry=("已证明的提交偏离留在历史上：按 facts 核对两笔提交/偏离路径、实际 HEAD 与 "
                       "Index，由人合法处置并重新核实；不递归制造补偿提交"))
            wrapped.facts.update(extra_facts)
            raise wrapped from exc
        if exc.code not in ("WF_PERSISTENCE_FAILED", "WF_COMMIT_NOT_AUTHORIZED"):
            raise
        raise _commit_stage_failure(
            exc, stage="abandon.record", task_id=task_id,
            committed=changes_commit,
            retry=((f"对象已异常归档、改动去向段已落地：恢复固定记录内容后重入 "
                    f"`task-replace --task {task_id}`（沿用原替换意图）续做记录组提交"
                    f"（不重复处置/提交）")
                   if operation == "task.replace" else
                   (f"对象已异常归档、改动去向段已落地：恢复固定记录内容后重入 "
                    f"`task-abandon --task {task_id}`（沿用同一决定文件）续做记录组提交"
                    f"（不重复处置/提交）"))) from exc
    if not _record_committed(ctx.root, record_rel):
        raise TaskError("WF_PERSISTENCE_FAILED",
                        {"record": record_rel, "reason": "归档记录尚未进入提交",
                         "stage": "abandon.record", "task": task_id,
                         "exits": [(f"重入 `task-replace --task {task_id}` 续做记录组提交"
                                    if operation == "task.replace" else
                                    f"重入 `task-abandon --task {task_id}`（沿用同一决定文件）续做记录组提交"),
                                   "先 `status --task <id>` 核对对象终态可达"]})
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                    position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                    next_=_archive_next(ctx, task),
                    facts={"terminal": "abnormal", "archived_at": task["archived_at"],
                           "record_persisted": True, "commit": changes_commit,
                           "note": "只报告退出完成与保留风险，不报告业务验收通过"}), lock_handle

def _abandon_preview(ctx, task):
    """放弃前的只读预览：未提交改动、已有提交、下游与未完返工。"""
    receipts = task_receipts(ctx.root)
    classified = scope.classify_candidates(ctx.root, task, receipts=receipts)
    uncommitted = sorted(set(classified["buckets"]["e"]) & set(scope.uncommitted_paths(ctx.root)))
    attributed = scope.attributed_paths(ctx.root, task.get("id"), task.get("baseline_head"))
    downstream = []
    unfinished_rework = []
    for _path, other in iter_tasks(ctx.root):
        if other.get("id") == task.get("id"):
            continue
        if task.get("id") in (other.get("prerequisites") or []):
            downstream.append(other.get("id"))
        if other.get("rework_of") == task.get("id") and other.get("status") != "archived":
            unfinished_rework.append(other.get("id"))
    return {
        "task": {"id": task.get("id"), "status": task.get("status"), "phase": task.get("phase"),
                 "terminal": task.get("terminal")},
        "uncommitted": uncommitted,
        "shared_missing_references": shared_structure_missing_references(
            ctx, uncommitted, task.get("id")),
        "attributed_paths": attributed,
        "downstream": sorted(downstream),
        "unfinished_rework": sorted(unfinished_rework),
        "required_disposition_for": uncommitted,
    }


def _uncovered_paths(paths, disposition):
    from . import paths as paths_mod

    objects = [item.get("object") for item in (disposition or {}).get("changes") or []
               if isinstance(item, dict)]
    uncovered = []
    for path in paths:
        if any(obj == path or (isinstance(obj, str) and paths_mod.match_path(obj, path)) for obj in objects):
            continue
        uncovered.append(path)
    return uncovered


def _archive_destination(root, task):
    archived_at = task.get("archived_at") or records.now_str()
    month = archived_at[:7]
    name = os.path.basename(task_dir(root, task["id"]) or dir_name(task["id"], task.get("title", "task")))
    return join(root, f"{ARCHIVE_REL}/{month}/{name}")


def _move_task(root, source, destination, task=None):
    if os.path.exists(destination):
        raise TaskError("WF_TARGET_COLLISION", {"destination": os.path.relpath(destination, str(root))})
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    if isinstance(task, dict):
        # 移动来源必须在 move 之前落进源记录：移动后、续做前崩溃时重入才能按意图核删除
        # （2026-12-01 复核 13）。落盘在源目录，随目录一起移走。
        task["moved_from"] = os.path.relpath(source, str(root)).replace(os.sep, "/")
        save_task(root, source, task)
    shutil.move(source, destination)
    return destination


def _deleted_paths(root, rel):
    """返回 `rel` 目录下**仍处于未提交删除**的精确文件路径（不含新增/修改）。"""
    from . import scope as scope_mod

    if not rel:
        return []
    _code, text = scope_mod.git(root, "status", "--porcelain", "-z", "--", rel)
    fields = [item for item in (text or "").split("\0")]
    deleted = []
    index = 0
    while index < len(fields):
        item = fields[index]
        if not item:
            index += 1
            continue
        status, path = item[:2], item[3:]
        # 改名/复制（R/C）在 -z 下把"源路径"放在紧随其后的独立字段里
        if status[:1] in ("R", "C") or status[1:2] in ("R", "C"):
            index += 2
            if status[1:2] == "D" and path:
                deleted.append(path)
            continue
        index += 1
        if "D" in status and path:
            deleted.append(path)
    return deleted


def _moved_from(root, rel):
    """目录移动的源路径：只要 Git 侧仍有未提交删除就纳入提交。

    "目录是否存在"不能代表"旧文件已恢复"——空目录或部分恢复都会让 exists() 骗过判定
    （第十四轮复审 F14-1）。判据改为 `git status --porcelain` 是否报出删除。
    """
    if not rel:
        return None
    from . import scope as scope_mod

    _code, text = scope_mod.git(root, "status", "--porcelain", "--", rel)
    if any(line.strip().startswith(("D ", "D	", " D")) or " D " in line for line in text.splitlines()):
        return rel
    return None


def _chain_trailer(task):
    """K9：把记录写链的链头写进提交 trailer（只承诺可检出，不承诺防伪造）。"""
    # 当前动作优先：归档业务/记录提交发生在动作仍 applying 时，write_mark 可能还是上一个
    # 动作（Check/Plan），用它会写错本次操作的稳定标识，恢复时无法按 action_id 定位提交。
    head = ((task.get("action") or {}).get("id")
            or (task.get("write_mark") or {}).get("action_id"))
    return f"\nwf-chain-head: {head}" if head else ""


def _tracked_under(root, relative):
    """HEAD 里该目录下的**已跟踪**路径（未跟踪目录返回空：没有删除可提交）。"""
    if not relative:
        return []
    code, out = scope.git(root, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only",
                          "HEAD", "--", relative)
    if code != 0:
        return []
    return [line for line in (out or "").splitlines() if line.strip()]


def record_group_commit_ids(root, record_rel, *, old_rel=None, force_paths=None):
    """记录组提交的**固定文件清单与内容身份**（唯一实现，提交前固定、提交后核对）。

    返回 `{路径: "<mode>:<blob>" | None}`：

    - 已绑定 `archive_record_files` 的记录：直接取登记过的**固定文件集合**（含
      `--include-check-logs` 强制纳入的日志）；没有绑定时才按目录当前实际文件枚举
      （被 gitignore 排除的不进，除非在 `force_paths` 里被显式越过）；
    - `old_rel` 下 HEAD 里已跟踪的旧路径：仍在磁盘上的按当前 git 内容身份，已经删除的记
      `None`（提交树里必须没有它）。

    调用方把这份映射作为 `_commit_paths(expected_ids=...)` 传入：它既是提交前的工作树
    比对基准，也是提交后真实提交树的比对基准。目录授权因此不会"自然扩展"到提交期间
    新增的未确认文件——新增文件不在清单里，提交前被拒或提交后被退回。
    """
    from . import paths as paths_mod

    try:
        record_rel = paths_mod.normalize(str(record_rel))
    except paths_mod.InvalidPath as exc:
        raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "path": str(record_rel)})
    try:
        record = records.load_json(os.path.join(str(root), record_rel, "task.json"))
    except Exception:      # noqa: BLE001 — 读取失败时回退到目录枚举，由身份核对兜底
        record = None
    fixed = (record.get("archive_record_files")
             if isinstance(record, dict) else None)
    if isinstance(fixed, dict):
        ids = {}
        for relative, identity in fixed.items():
            normalized = os.path.normpath(str(relative)).replace(os.sep, "/")
            if (not normalized or normalized in (".", "..")
                    or normalized.startswith("../") or os.path.isabs(normalized)
                    or not isinstance(identity, str)):
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "archive_record_files contains an invalid entry",
                    "path": relative, "identity": identity,
                    "exits": ["按 `inspect` 核对 task.json 的固定文件映射"]})
            ids[f"{record_rel}/{normalized}"] = identity
        # `task.json` 本身不进内容身份（身份字段在它里面），但它是记录组提交的成员；
        # 提交前/提交树核对必须包含它，否则目录里的记录文件会被当成未确认文件。
        task_rel = f"{record_rel}/task.json"
        if os.path.lexists(os.path.join(str(root), task_rel)):
            value = delivery_blob_ids(root, [task_rel]).get(task_rel)
            if not isinstance(value, str) or not value or value == "unreadable":
                raise TaskError("WF_PERSISTENCE_FAILED", {
                    "reason": "task record cannot be hashed for the record-group commit",
                    "path": task_rel})
            ids[task_rel] = value
        for path in _tracked_under(root, old_rel) if old_rel else []:
            if path in ids:
                continue
            if os.path.lexists(os.path.join(str(root), path)):
                ids.update(delivery_blob_ids(root, [path]))
            else:
                ids[path] = None
        return ids
    absolute = os.path.join(str(root), record_rel)
    files = []
    if os.path.isdir(absolute) and not os.path.islink(absolute):
        for base, dirs, names in os.walk(absolute):
            for name in names:
                files.append(os.path.relpath(os.path.join(base, name), str(root))
                             .replace(os.sep, "/"))
            # 指向目录的符号链接不会被 os.walk 当文件列出，但 git 会把它记成一个条目
            for name in list(dirs):
                full = os.path.join(base, name)
                if os.path.islink(full):
                    files.append(os.path.relpath(full, str(root)).replace(os.sep, "/"))
    elif os.path.lexists(absolute):
        files.append(record_rel)
    ignored = set(ignored_record_paths(root, [record_rel])) if files else set()
    forced = set()
    for item in force_paths or []:
        try:
            forced.add(paths_mod.normalize(str(item)))
        except paths_mod.InvalidPath:
            continue
    files = sorted({path for path in files if path not in ignored or path in forced})
    ids = delivery_blob_ids(root, files) if files else {}
    for path in _tracked_under(root, old_rel) if old_rel else []:
        if path in ids:
            continue
        if os.path.lexists(os.path.join(str(root), path)):
            ids.update(delivery_blob_ids(root, [path]))
        else:
            ids[path] = None
    return ids


def ignored_record_paths(root, paths):
    """记录目录内被 gitignore 排除的文件（相对路径）；不强制暂存，只报告。

    2026-11-30 盲审 F1：机制稿要求“已批准交付被 ignore 遮住则报告需处理，而非强制
    暂存”。记录组提交尊重用户 ignore，归档/完成回显这些路径与出口。
    """
    found = []
    for item in paths or []:
        token = str(item).strip()
        if not token:
            continue
        target = os.path.join(str(root), token)
        candidates = []
        if os.path.isdir(target):
            for base, _dirs, files in os.walk(target):
                for name in files:
                    full = os.path.join(base, name)
                    candidates.append(os.path.relpath(full, str(root)).replace(os.sep, "/"))
        else:
            candidates.append(token)
        for relative in candidates:
            result = subprocess.run(["git", "check-ignore", "-q", "--", relative],
                                    cwd=str(root), capture_output=True, text=True, check=False)
            if result.returncode == 0:
                found.append(relative)
    return sorted(set(found))


def _record_task_projection(record):
    """任务记录里进入内容身份投影的字段（去掉身份字段与每次保存都会变的簿记字段）。"""
    projected = dict(record)
    for volatile in ("archive_record_identity", "archive_record_files",
                     "updated_at", "revision"):
        projected.pop(volatile, None)
    return projected


def _record_git_identity_digest(projected, files):
    """记录组 git 内容身份：投影 + 文件 `mode:blob`（仓库内容，与检出无关）。"""
    payload = {"schema": "wf-record-git-v1", "task": projected, "files": files}
    return "sha256:" + records.sha256_hex(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8"))


def _record_group_files(root, directory, force_paths=None, *, restrict_check_logs=False):
    """记录组投影与目录内实际文件：`(projected_task, [(相对键, 仓库路径, 绝对路径)])`。

    读不出 `task.json` 时返回 `(None, None)`（调用方按"无法证明"处理，不折成空身份）。
    文件键取**目录内相对路径**，所以目录从活动根移到归档根不改变身份；被 gitignore
    排除的文件不进入身份（记录组提交也不带它们），但显式强制纳入的路径（`force_paths`，
    即 `--include-check-logs` 的最后一轮日志）是固定清单的一部分。
    """
    from . import paths as paths_mod

    directory = os.path.abspath(str(directory))
    task_path = os.path.join(directory, "task.json")
    try:
        record = records.load_json(task_path)
    except Exception:      # noqa: BLE001 — 读不出即无法证明，不猜
        return None, None
    if not isinstance(record, dict):
        return None, None
    # 身份字段本身与框架的簿记字段（每次 save 都会变的 updated_at/revision）不进投影：
    # 续做时的移动会 save_task，簿记变化不代表内容被改。
    projected = _record_task_projection(record)
    project_rel = os.path.relpath(directory, str(root)).replace(os.sep, "/")
    ignored = set(ignored_record_paths(root, [project_rel]))
    # check-logs 不是按目录枚举猜出来的记录成员：只有当前有效 Check 的
    # `commands[].evidence_ref` 能映射到本目录的日志才可能进入记录组（忽略规则仍
    # 决定未显式强制的日志是否入库）；更早轮次日志与未声明辅助文件不进入固定集合。
    _proven_rel = _proven_check_log_relative_paths(root, project_rel, record)
    forced = set()
    for item in force_paths or []:
        try:
            forced.add(paths_mod.normalize(str(item)))
        except paths_mod.InvalidPath:
            continue
    files = []
    for base, _dirs, names in os.walk(directory):
        for name in names:
            full = os.path.join(base, name)
            relative = os.path.relpath(full, directory).replace(os.sep, "/")
            if relative == "task.json":
                continue
            absolute_rel = os.path.relpath(full, str(root)).replace(os.sep, "/")
            if (restrict_check_logs and relative.startswith("check-logs/")
                    and relative not in _proven_rel and absolute_rel not in forced):
                continue
            if absolute_rel in ignored and absolute_rel not in forced:
                continue
            files.append((relative, absolute_rel, full))
    return projected, files


def _proven_check_log_relative_paths(root, project_rel, record):
    """当前有效 Check 能证明、且位于该记录目录内的 `check-logs/` 相对路径集合。"""
    try:
        proven, _ = _check_evidence_logs(root, project_rel, record)
    except Exception:      # noqa: BLE001 — 读取失败不把未证明文件当合法日志
        proven = []
    prefix = str(project_rel or "").rstrip("/") + "/"
    out = set()
    for item in proven or []:
        if item.startswith(prefix):
            relative = item[len(prefix):]
            if relative.startswith("check-logs/"):
                out.add(relative)
    return out


def _record_group_git_files(root, directory, force_paths=None, *,
                            restrict_check_logs=False):
    """记录组的固定文件身份映射：`(projected_task, {目录内相对路径: "mode:blob"})`。

    与工作树字节无关：LF/CRLF 检出、clean/smudge 过滤器、符号链接与可执行位都收敛到
    Git 仓库内容的同一份身份，绑定、续做与 HEAD 复核因此可以逐项直接比较。
    """
    projected, files = _record_group_files(
        root, directory, force_paths, restrict_check_logs=restrict_check_logs)
    if projected is None:
        return None, None
    ids = (delivery_blob_ids(root, [absolute_rel for _rel, absolute_rel, _full in files])
           if files else {})
    mapping = {}
    for relative, absolute_rel, _full in files:
        value = ids.get(absolute_rel)
        if not isinstance(value, str) or not value or value == "unreadable":
            return None, None
        mapping[relative] = value
    return projected, mapping


def _record_group_git_identity(root, directory, force_paths=None, *,
                               restrict_check_logs=False):
    """记录组内容身份（当前格式）：投影 + 每个文件的 git 内容身份 `mode:blob`。"""
    projected, mapping = _record_group_git_files(
        root, directory, force_paths, restrict_check_logs=restrict_check_logs)
    if projected is None:
        return None
    return _record_git_identity_digest(projected, mapping)


def _git_check_ignored(root, relative):
    result = subprocess.run(["git", "check-ignore", "-q", "--", relative],
                            cwd=str(root), capture_output=True, text=True, check=False)
    return result.returncode == 0


def _head_record_blobs(root, record_rel):
    """HEAD 记录目录下的 blob 条目 `{仓库相对路径: (mode, blob_sha)}`；读不出返回 None。"""
    from . import paths as paths_mod

    proc = subprocess.run(
        ["git", "-c", "core.quotePath=false", "ls-tree", "-r", "-z", "--full-tree",
         "HEAD", "--", paths_mod.git_literal(record_rel)],
        cwd=str(root), capture_output=True, check=False)
    if proc.returncode != 0:
        return None
    entries = {}
    for raw in proc.stdout.split(b"\0"):
        if not raw:
            continue
        meta, _, raw_path = raw.partition(b"\t")
        parts = meta.split(b" ")
        if len(parts) < 3 or parts[1] != b"blob":
            continue
        entries[raw_path.decode("utf-8", "surrogateescape")] = (parts[0].decode(),
                                                                parts[2].decode())
    return entries


def _head_blob_filtered_bytes(root, head_sha, repo_rel):
    """按 HEAD 的 `.gitattributes` 做检出形态转换后的字节（eol/clean/smudge 对照）。"""
    env = dict(os.environ, GIT_ATTR_SOURCE=head_sha)
    proc = subprocess.run(
        ["git", "-c", "safe.directory=*", "cat-file", "--filters",
         f"--path={repo_rel}", f"{head_sha}:{repo_rel}"],
        cwd=str(root), capture_output=True, env=env, check=False)
    return proc.stdout if proc.returncode == 0 else None


def committed_record_identity_problems(root, record_rel, committed_task):
    """核对 HEAD 已提交的记录组内容是否仍等于 `task.json` 里登记的身份（唯一实现）。

    当前格式（`archive_record_files`）按 HEAD 树**逐文件精确比对**：记录下来的固定文件
    集合必须与提交树完全一致——缺失、新增、删除、模式或内容变化都判不可核实。读取侧
    不再猜哪些忽略文件“可能合法”，因此 `pre-commit` 强制暂存到 `check-logs/` 的未确认
    文件不会被排除在核对之外；`--include-check-logs` 的合法日志在写入时已进入固定文件
    记录必须带当前文件映射；缺失即按当前记录完整性错误处理。
    """
    recorded = (committed_task or {}).get("archive_record_identity")
    if not recorded:
        return False, {
            "reason": "record lacks archive_record_identity (current schema requires it)",
            "exits": ["核对归档记录是否完整；缺失身份字段的记录不能作为当前记录恢复",
                      "由人核对后重新建立记录"]}
    blobs = _head_record_blobs(root, record_rel)
    if blobs is None:
        return False, {"reason": "HEAD record directory is unreadable",
                       "expected": recorded, "record": record_rel}
    prefix = str(record_rel).rstrip("/") + "/"
    task_path = prefix + "task.json"
    files = {path: entry for path, entry in blobs.items() if path != task_path}
    projected = _record_task_projection(committed_task)
    actual = {path[len(prefix):]: f"{mode}:{blob}"
              for path, (mode, blob) in files.items()}
    recorded_files = committed_task.get("archive_record_files")
    if isinstance(recorded_files, dict):
        if _record_git_identity_digest(projected, recorded_files) != recorded:
            return False, {
                "reason": "record group identity fields disagree",
                "expected": recorded, "record": record_rel,
                "files": sorted(actual)}
        missing = sorted(set(recorded_files) - set(actual))
        extra = sorted(set(actual) - set(recorded_files))
        changed = sorted(path for path in set(actual) & set(recorded_files)
                         if actual[path] != recorded_files[path])
        if missing or extra or changed:
            return False, {
                "reason": "committed record group content does not match its recorded identity",
                "expected": recorded, "record": record_rel,
                "missing": missing, "extra": extra, "changed": changed,
                "files": sorted(actual)}
        return True, {"identity": "verified", "mode": "files"}

    return False, {
        "reason": "record lacks archive_record_files (current schema requires it)",
        "expected": recorded, "record": record_rel,
        "exits": ["核对归档记录是否完整；缺失文件映射的记录不能作为当前记录恢复",
                  "由人核对后重新建立记录"],
    }


def _operation_decision_digest(decisions, extra=None):
    """一次业务决定文件的稳定身份：同一份决定重放 = 同一操作；改内容 = 新决定。"""
    payload = {"decisions": list(decisions or [])}
    if extra is not None:
        payload["extra"] = extra
    return records.plain_digest(payload)


def _pending_operation(task):
    """未完成业务操作的持久事实（跨命令/跨会话；不依赖会被普通动作覆盖的 task.action）。"""
    if not isinstance(task, dict):
        return None
    pending = task.get("pending_operation")
    plan = pending.get("plan") if isinstance(pending, dict) else None
    if (isinstance(pending, dict)
            and isinstance(pending.get("operation"), str)
            and isinstance(plan, dict)
            and isinstance(plan.get("segments"), dict)):
        return pending
    return None


def _spec_pending_operation(task):
    """规范更新的局部恢复状态（独立于任务生命周期动作）。"""
    if not isinstance(task, dict):
        return None
    pending = task.get("spec_update_pending")
    plan = pending.get("plan") if isinstance(pending, dict) else None
    if (isinstance(pending, dict)
            and pending.get("operation") == "spec.update"
            and isinstance(plan, dict)
            and isinstance(plan.get("steps"), list)):
        return pending
    return None


def spec_update_projection(task):
    """局部规范恢复状态的只读投影（只供 spec-update/归档预览使用）。"""
    pending = _spec_pending_operation(task)
    if pending is None:
        return None
    plan = pending.get("plan") or {}
    action = pending.get("action") or {}
    return {
        "operation": "spec.update",
        "action_id": action.get("id"),
        "action_state": action.get("state"),
        "steps": [step.get("id") for step in (plan.get("steps") or [])
                  if isinstance(step, dict)],
        "targets": sorted({target.get("path")
                           for step in (plan.get("steps") or [])
                           if isinstance(step, dict)
                           for target in (step.get("targets") or [])
                           if isinstance(target, dict) and target.get("path")}),
    }


def _set_spec_pending_operation(task, action, plan):
    if not isinstance(task, dict):
        return task
    plan = dict(plan or {})
    plan.pop("remaining_steps", None)
    if isinstance(action, dict):
        plan["action_id"] = action.get("id")
        action_snapshot = dict(action)
        action_snapshot.pop("commit_plan", None)
    else:
        action_snapshot = {}
    task["spec_update_pending"] = {
        "schema": 1,
        "operation": "spec.update",
        "action": action_snapshot,
        "plan": plan,
    }
    return task


def _clear_spec_pending_operation(task):
    if isinstance(task, dict):
        task.pop("spec_update_pending", None)
    return task


def _task_commit_plan(task):
    """记录里已经固定下来的操作计划（没有返回 None）。

    当前 schema 把计划放在 `task.pending_operation.plan`；旧记录的
    `task.action.commit_plan` 不再读取（D1 人裁 2026-12-17）。
    """
    if not isinstance(task, dict):
        return None
    pending = _pending_operation(task)
    if pending is not None:
        return pending.get("plan")
    return None


def _pending_operation_matches(task, operation):
    """当前未完成操作是否就是指定类型。"""
    if not isinstance(task, dict):
        return False
    pending = _pending_operation(task)
    if pending is not None:
        return pending.get("operation") == operation
    return False


def _pending_operation_action(task, operation=None):
    """未完成操作对应的动作快照（普通 pause/resume 覆盖 task.action 后仍可续做）。"""
    if not isinstance(task, dict):
        return None
    pending = _pending_operation(task)
    if pending is not None:
        if operation is not None and pending.get("operation") != operation:
            return None
        action = pending.get("action")
        return action if isinstance(action, dict) else None
    action = task.get("action") if isinstance(task.get("action"), dict) else {}
    if operation is not None and action.get("kind") != operation:
        return None
    return action or None


def _set_pending_operation(task, operation, action, plan):
    """写入唯一一份未完成操作计划（动作快照 + 固定计划）。"""
    if not isinstance(task, dict):
        return task
    plan = dict(plan or {})
    plan.pop("remaining_steps", None)
    if isinstance(action, dict):
        plan["action_id"] = action.get("id")
        action_snapshot = dict(action)
        action_snapshot.pop("commit_plan", None)
    else:
        action_snapshot = {}
    task["pending_operation"] = {
        "schema": 1,
        "operation": operation,
        "action": action_snapshot,
        "plan": plan,
    }
    return task


def _clear_pending_operation(task):
    if isinstance(task, dict):
        task.pop("pending_operation", None)
    return task


def _pending_instance_snapshot(root, task):
    """任务所属实例的只读动态事实（暂停/结案/终态）；读不出返回 None。"""
    if not isinstance(task, dict) or not task.get("id"):
        return None
    try:
        from . import runs as runs_mod

        _rid = task.get("run_id")
        _run = None
        for _candidate, _path in runs_mod.iter_runs(root):
            if not isinstance(_candidate, dict):
                continue
            _candidate_id = str(_candidate.get("id") or "")
            if _rid and _candidate_id == str(_rid):
                _run = _candidate
                break
            if not _rid and _task_in_run(task, task.get("id"), _candidate_id,
                                         _candidate, root):
                _rid, _run = _candidate_id, _candidate
                break
        if _run is None:
            return None
        return {
            "run": _run.get("id"),
            "paused": bool(_run.get("paused")),
            "closing_mode": (_run.get("closing") or {}).get("mode"),
            "terminal": _run.get("terminal"),
            "cursor": _run.get("cursor"),
        }
    except Exception:      # noqa: BLE001 — 投影读不出时不阻断状态页
        return None


def pending_operation_projection(root, task):
    """未完成业务操作的只读投影（阶段由真实 HEAD 副作用决定，不依赖 remaining_steps）。"""
    instance = _pending_instance_snapshot(root, task)
    spec_pending = _spec_pending_operation(task)
    if spec_pending is not None:
        plan = spec_pending.get("plan") or {}
        action = spec_pending.get("action") or {}
        return {
            "operation": "spec.update",
            "action_id": action.get("id"),
            "action_state": action.get("state"),
            "steps": [step.get("id") for step in plan.get("steps") or []
                      if isinstance(step, dict)],
            "targets": sorted({target.get("path")
                               for step in plan.get("steps") or []
                               if isinstance(step, dict)
                               for target in (step.get("targets") or [])
                               if isinstance(target, dict) and target.get("path")}),
            "stage": "recovery",
            "instance": instance,
        }
    plan = _task_commit_plan(task)
    if not isinstance(plan, dict):
        return None
    operation = plan.get("operation") or (_pending_operation(task) or {}).get("operation")
    segment = {"task.archive": "business", "session.stop": "commit",
               "task.abandon": "changes", "task.replace": "changes"}.get(operation)
    landing_detail = (_plan_segment_landing_detail(root, plan, segment, task.get("id"),
                                                   task=task)
                      if segment else {"state": "not_landed"})
    landing_state = landing_detail["state"]
    landed = landing_state == "landed"
    action = _pending_operation_action(task, operation) or (
        task.get("action") if isinstance(task.get("action"), dict) else {})
    return {
        "operation": operation,
        "action_state": (action or {}).get("state"),
        "business_landed": (None if landing_state in ("unknown", "violating") else landed),
        "landing_state": landing_state,
        "head_before": plan.get("head_before"),
        "stage": ("record" if landed
                  else ("business" if landing_state == "not_landed" else landing_state)),
        "instance": instance,
    }


def pending_operation_next(task, projection=None):
    """未完成业务操作的下一步入口（同一事实的查询与执行给同一条可执行指引）。"""
    projection = projection or {}
    operation = projection.get("operation")
    task_id = (task or {}).get("id")
    instance = projection.get("instance") or {}
    if isinstance(instance, dict) and instance.get("run"):
        run_id = instance.get("run")
        if instance.get("closing_mode") == "abnormal":
            return (f"实例正在结案（异常终止未完成）：先 `run terminate --run {run_id}` "
                    "续做同一计划（不需要重新决定）；不要直接重入任务级操作")
        if instance.get("closing_mode") == "normal":
            return (f"实例正在结案（正常结束未完成）：先 `run finish --run {run_id}` "
                    "续做结案；不要直接重入任务级操作")
        if instance.get("paused"):
            return (f"实例已暂停：先 `run resume --run {run_id}` 解除实例暂停，"
                    "再按当前状态重入原操作（已落地部分不重复）")
        if instance.get("terminal"):
            return (f"实例已结束：先 `run locate --run {run_id}` 核对终态与记录组，"
                    "不要直接重入任务级操作")
    if operation == "spec.update":
        return (f"存在未完成的 `spec-update` 局部恢复计划：按原变更文件重入 "
                f"`spec-update --task {task_id} --changes <原变更文件>` 完成剩余步骤；"
                "该计划不阻断 Check/暂停/恢复，但正式归档前必须先完成或经人明确确认放弃任务")
    if operation == "task.archive":
        if projection.get("landing_state") == "violating":
            return ("归档操作尚未完成，且原业务提交的内容/范围与固定计划不符："
                    "先按 `wf inspect` 核对提交的 changed/extra 并合法处置，不要只补记录或重复提交")
        if projection.get("landing_state") == "unknown":
            return (f"归档操作尚未完成，但原业务段是否已落地无法从历史核实："
                    f"先按 `wf inspect` / `wf repair` 核对 Git 历史与任务记录，"
                    f"不要把未知当作未落地或替换原计划")
        if projection.get("business_landed"):
            return (f"归档操作尚未完成（业务段已提交、记录待落地）：重入 `archive --task {task_id}`"
                    "（消费已持久化计划与授权，只补记录组；不重复业务提交，不需要原临时草稿）")
        _plan = _task_commit_plan(task) or {}
        _logs = ((_plan.get("segments") or {}).get("record") or {}).get("logs") or {}
        _log_flag = " --include-check-logs" if _logs else ""
        return (f"归档操作尚未完成（业务段未落地）：带原归档决定重入 "
                f"`archive --task {task_id} --decision <原决定文件>{_log_flag}`，或以 `archive --task {task_id} "
                f"--from-draft <原草稿> --quote <人的原话> --source human:<来源>{_log_flag}` 重入；"
                "原决定/草稿已丢失且内容未变时用 `archive --task <id> --draft` 重新确认")
    if operation == "session.stop":
        if projection.get("landing_state") == "violating":
            return ("收工操作尚未完成，且原提交的内容/范围与固定计划不符："
                    "先按 `wf inspect` 核对提交的 changed/extra 并合法处置，不要替换原计划")
        if projection.get("landing_state") == "unknown":
            return ("收工操作尚未完成，但原提交是否已落地无法从历史核实："
                    "先按 `wf inspect` / `wf repair` 核对 Git 历史与任务记录，不要替换原计划")
        return (f"收工操作尚未完成：重入 `stop --task {task_id} --decision <同一决定>`"
                "（恢复首次固定内容或新决定才可推进）")
    if operation == "task.abandon":
        if projection.get("landing_state") == "violating":
            return ("放弃操作尚未完成，且原提交的内容/范围与固定计划不符："
                    "先按 `wf inspect` 核对提交的 changed/extra 并合法处置，不要替换原计划")
        if projection.get("landing_state") == "unknown":
            return ("放弃操作尚未完成，但原提交是否已落地无法从历史核实："
                    "先按 `wf inspect` / `wf repair` 核对 Git 历史与任务记录，不要替换原计划")
        return (f"放弃操作尚未完成：重入 `task-abandon --task {task_id}`"
                "（沿用原决定与逐项处置；不重复已完成的业务提交）")
    if operation == "task.replace":
        if projection.get("landing_state") == "violating":
            return ("替换操作尚未完成，且原业务提交的内容/范围与固定计划不符："
                    "先按 `wf inspect` 核对提交的 changed/extra 并合法处置，不要新建第二个继任者")
        if projection.get("landing_state") == "unknown":
            return ("替换操作尚未完成，但原业务段是否已落地无法从历史核实："
                    "先按 `wf inspect` / `wf repair` 核对 Git 历史与任务记录，"
                    "不要把未知当作未落地或新建继任者")
        _plan = _task_commit_plan(task) or {}
        _replace = _plan.get("replace") if isinstance(_plan.get("replace"), dict) else {}
        _successor = _replace.get("successor")
        _where = f"（继任者 {_successor} 已固定）" if _successor else ""
        return (f"替换操作尚未完成{_where}：重入 `task-replace --task {task_id}`"
                "（沿用已登记的继任者、决定与逐项处置；不新建第二个继任者，"
                "不重复已完成的业务提交）")
    return None


def _commit_tree_ids(root, commit, paths):
    tree = _tree_entries(str(root), commit) if commit else {}
    out = {}
    for path in paths or []:
        entry = tree.get(path)
        out[path] = f"{entry[0]}:{entry[1]}" if entry else None
    return out


def _head_tree_ids(root, paths):
    """当前 HEAD 树里这些路径的 `mode:blob` 身份（缺失为 None）。"""
    return _commit_tree_ids(root, scope.head(root), paths)


def _expected_head_matches(root, expected_ids):
    """固定内容身份是否已经全部在 HEAD 里满足（真实业务副作用已落地的判据）。"""
    if not isinstance(expected_ids, dict) or not expected_ids:
        return False
    actual = _head_tree_ids(root, sorted(expected_ids))
    return all(actual.get(path) == identity for path, identity in expected_ids.items())


def _commit_chain_head(message):
    for line in (message or "").splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("wf-chain-head:"):
            return stripped.split(":", 1)[1].strip()
    return None


def _plan_segment_landing_detail(root, plan, segment, task_id=None, task=None):
    """核实该段固定内容是否曾作为本次操作的提交落地，返回状态与提交核对事实。

    状态：landed / not_landed / unknown / violating。
    - 用计划里的 `action_id` + 提交的 `wf-chain-head` 定位同一次操作的提交；`wf-task`
      仍表达任务归属；标题只作辅助信息（commit-msg hook 可加工）。
    - 命中后复用正常提交的范围/内容核对：提交树里的固定路径身份必须匹配，且提交相对
      父提交不能带出固定清单之外的路径；不符返回 violating，不能当作已核实业务段。
    - 历史读不到返回 unknown，不能当作未落地或可替换旧计划的依据。
    """
    seg = ((plan or {}).get("segments") or {}).get(segment) or {}
    expected_ids = seg.get("expected_ids")
    if not isinstance(expected_ids, dict) or not expected_ids:
        return {"state": "not_landed"}
    head_before = (plan or {}).get("head_before")
    if not task_id:
        return {"state": "unknown", "reason": "missing task id"}
    action_id = (plan or {}).get("action_id")
    if not action_id:
        return {"state": "unknown", "reason": "plan has no action_id"}
    # 原操作的提交可能已被后续提交覆盖内容：按稳定提交标记 + 固定路径内容在计划起点
    # 之后的历史里核实它确实落地过；今天的 HEAD 内容不冒充历史。
    if head_before:
        commits = scope.commits_since(root, head_before)
        if commits is None:
            return {"state": "unknown", "reason": "history before plan is unreadable"}
    else:
        proc = subprocess.run(["git", "-c", "core.quotePath=false", "rev-list",
                               "--reverse", "HEAD"], cwd=str(root),
                              capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            return {"state": "unknown", "reason": "history is unreadable"}
        commits = [line.strip() for line in (proc.stdout or "").splitlines()
                   if line.strip()]
    for sha in commits:
        message = scope.commit_message(root, sha)
        if scope.commit_trailer_task(message) != str(task_id):
            continue
        chain = _commit_chain_head(message)
        if chain != str(action_id):
            continue
        actual = _commit_tree_ids(root, sha, sorted(expected_ids))
        changed = sorted(path for path in expected_ids
                         if actual.get(path) != expected_ids.get(path))
        committed_paths = scope.commit_paths(root, sha)
        if committed_paths is None:
            return {"state": "unknown", "reason": f"commit paths unreadable: {sha}"}
        extra = sorted(path for path in committed_paths if path not in expected_ids)
        if changed or extra:
            # 已证明的违规若已由人合法处置（记录里的 commit_failure 同一提交且内容已恢复），
            # 不把历史坏提交继续当作当前违规；按当前 HEAD 是否已满足固定内容继续判定。
            failure = (task or {}).get("commit_failure") if isinstance(task, dict) else None
            if isinstance(failure, dict) and failure.get("commit") == sha:
                resolution = _commit_failure_resolution(root, task, failure)
                if resolution.get("state") == "resolved":
                    if _expected_head_matches(root, expected_ids):
                        return {"state": "landed", "commit": sha,
                                "resolved_violation": True}
                    return {"state": "not_landed", "resolved_violation": True}
            return {
                "state": "violating",
                "commit": sha,
                "changed": changed,
                "extra": extra,
                "expected": {path: expected_ids.get(path) for path in changed},
                "authorized": sorted(expected_ids),
            }
        return {"state": "landed", "commit": sha}
    return {"state": "not_landed"}


def _plan_segment_landing_state(root, plan, segment, task_id=None, task=None):
    return _plan_segment_landing_detail(root, plan, segment, task_id, task)["state"]


def _plan_segment_landed(root, plan, segment, task_id=None):
    """该段的固定内容是否曾作为本次操作的提交落地（不是只看今天的 HEAD）。"""
    return _plan_segment_landing_state(root, plan, segment, task_id) == "landed"


def _plan_landed_since_head_detail(root, plan, segment, task_id=None, task=None):
    """HEAD 已前移时，该段固定内容是否落地（含 violating 事实）。"""
    if not isinstance(plan, dict):
        return {"state": "not_landed"}
    head_now = actions.head_of(root)
    if not head_now or head_now == plan.get("head_before"):
        return {"state": "not_landed"}
    return _plan_segment_landing_detail(root, plan, segment, task_id, task)


def _plan_landed_since_head_state(root, plan, segment, task_id=None, task=None):
    return _plan_landed_since_head_detail(root, plan, segment, task_id, task)["state"]


def _plan_landed_since_head(root, plan, segment, task_id=None):
    """该段的固定内容已经落地（当前 HEAD 或计划起点后的历史提交），且 HEAD 已前移。"""
    return _plan_landed_since_head_state(root, plan, segment, task_id) == "landed"


def _plan_irreversible_landing_detail(root, plan, task_id=None, task=None):
    """该操作是否已经产生不可逆的 Git 业务副作用（含 violating 事实）。"""
    if not isinstance(plan, dict):
        return {"state": "not_landed"}
    operation = plan.get("operation")
    segment = {"task.archive": "business", "session.stop": "commit",
               "task.abandon": "changes", "task.replace": "changes"}.get(operation)
    if not segment:
        return {"state": "not_landed"}
    return _plan_segment_landing_detail(root, plan, segment, task_id, task)


def _plan_irreversible_landing_state(root, plan, task_id=None, task=None):
    return _plan_irreversible_landing_detail(root, plan, task_id, task)["state"]


def _plan_irreversible_landed(root, plan, task_id=None):
    """该操作是否已经产生不可逆的 Git 业务副作用。"""
    return _plan_irreversible_landing_state(root, plan, task_id) == "landed"


def _raise_plan_landing_unknown(root, plan, task_id, operation):
    """历史读不到时明确报未知，不把未知当作未落地或可替换旧计划的依据。"""
    raise TaskError("WF_HISTORY_UNRESOLVED", {
        "reason": "original operation landing state cannot be verified from history",
        "task": task_id, "operation": operation,
        "head_before": (plan or {}).get("head_before"),
        "head": actions.head_of(root),
        "exits": [
            "核对 head_before 是否仍在当前历史中（历史改写/浅克隆会读不到）；修复历史或记录锚点后重试",
            "按 `wf inspect` / `wf repair` 核对；不要把未知当作未落地或可替换原计划",
        ],
    }, next_="原操作是否已落地无法从历史核实：先核对 Git 历史与任务记录，不要替换原计划或重复提交")


def _raise_plan_landing_violation(ctx, detail, task_id, operation):
    """历史提交命中本次动作但内容/范围不符：复用正常提交核对的违规报告。"""
    root = ctx.root
    changed = list(detail.get("changed") or [])
    extra = list(detail.get("extra") or [])
    code = "WF_PERSISTENCE_FAILED" if changed else "WF_COMMIT_NOT_AUTHORIZED"
    facts = {
        "reason": "historical operation commit does not match the fixed plan",
        "task": task_id, "operation": operation, "commit": detail.get("commit"),
        "changed": changed, "extra": extra,
        "expected": detail.get("expected") or {},
        "authorized": list(detail.get("authorized") or []),
        "paths": changed or extra,
        "rolled_back": False, "head_moved": True,
        "head": actions.head_of(root),
        "exits": [
            "按 `wf inspect` 核对该提交的 changed/extra 与固定计划；不要当作已核实业务段只补记录",
            "由人合法处置该提交（revert/重置或恢复被核过字节）后重新核实；不自动改写历史",
        ],
    }
    exc = TaskError(
        code, facts,
        next_="原操作提交内容/范围与固定计划不符：先按 inspect 核对并合法处置，不要只补记录或重复提交")
    # 恢复时发现的偏离必须进入与正常提交失败相同的 commit_failure 事实，后续人工
    # revert/恢复预期内容才能由同一解除判据核实，而不是反复扫描同一历史提交。
    path = task_dir(root, task_id)
    if path is not None:
        try:
            fresh = records.load_json(os.path.join(str(path), "task.json"))
        except Exception:      # noqa: BLE001 — 记录读不出时仍报告原始违规
            fresh = None
        existing = fresh.get("commit_failure") if isinstance(fresh, dict) else None
        if not (isinstance(existing, dict) and existing.get("commit") == detail.get("commit")):
            stage = {"task.archive": "archive.business",
                     "session.stop": "stop.wip",
                     "task.abandon": "abandon.changes",
                     "task.replace": "abandon.changes"}.get(operation, operation)
            try:
                failure = _save_task_commit_failure(
                    ctx, task_id, path, stage, operation, exc)
            except Exception as save_exc:      # noqa: BLE001 — 不掩盖原始违规
                facts["failure_fact_saved_locally"] = False
                facts["failure_fact_git_persisted"] = False
                facts["failure_fact_persistence"] = "none"
                facts["failure_fact_error"] = str(save_exc)
            else:
                facts["failure_fact_saved_locally"] = True
                facts["failure_fact_git_persisted"] = False
                facts["failure_fact_persistence"] = "local_worktree_only"
                facts["failure_fact_boundary"] = (
                    "commit_failure 已写入当前工作树的 task.json，尚未进入 Git 历史；"
                    "同一工作树的新会话可读，换检出或干净克隆读不到")
                facts["commit_failure"] = failure
    raise exc


def _index_tree_ids(root, paths):
    """当前 Index 里这些路径的 `mode:blob` 身份（缺失为 None）。"""
    if not paths:
        return {}
    proc = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", "-s", "-z", "--", *paths],
                          cwd=str(root), capture_output=True, text=True, check=False)
    found = {}
    for raw in (proc.stdout or "").split("\0"):
        if not raw.strip():
            continue
        meta, _, path = raw.partition("\t")
        parts = meta.split()
        if len(parts) >= 3 and path:
            found[path] = f"{parts[0]}:{parts[1]}"
    return {path: found.get(path) for path in paths}


def _commit_failure_baseline_ids(root, commit, paths):
    """坏提交父树里这些路径的内容身份（人工处置后的目标基线）。"""
    paths = sorted({str(item) for item in (paths or []) if item})
    if not commit or not paths:
        return {}
    proc = subprocess.run(["git", "-c", "core.quotePath=false", "rev-list", "--parents",
                           "-n", "1", str(commit)],
                          cwd=str(root), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {}
    parts = (proc.stdout or "").split()
    if len(parts) < 2:
        return {path: None for path in paths}
    parent = parts[1]
    tree = _tree_entries(str(root), parent)
    out = {}
    for path in paths:
        entry = tree.get(path)
        out[path] = f"{entry[0]}:{entry[1]}" if entry else None
    return out


def _record_failure_resolution(root, failure, expected_map=None, active_task=False):
    """已证明的提交偏离是否已被人工合法处置（按当前 HEAD/Index/工作树内容核实）。

    只认内容事实：坏提交里的非合规内容不得仍是当前 HEAD/Index 的内容；受影响路径
    回到授权内容（或回到坏提交之前的基线），且活动任务的工作树已恢复成待提交的授权
    内容。保留历史失败事实，不删除、不改写历史，也不凭提交消息或“做过一次 revert”
    直接认定解决。
    """
    if not isinstance(failure, dict) or not failure.get("commit"):
        return {"state": "none"}
    if failure.get("rolled_back") is True:
        return {"state": "none"}
    affected = sorted({str(item) for item in (
        list(failure.get("extra") or []) + list(failure.get("changed") or [])
        + list(failure.get("paths") or [])) if item})
    if not affected:
        return {"state": "unresolved", "reason": "no affected paths recorded",
                "failure": failure}
    expected_map = dict(expected_map or {})
    recorded_expected = failure.get("expected") if isinstance(failure.get("expected"), dict) else {}
    baseline = failure.get("baseline_ids") if isinstance(failure.get("baseline_ids"), dict) else {}
    if not baseline:
        baseline = _commit_failure_baseline_ids(root, failure.get("commit"), affected)
    targets = {}
    missing_targets = []
    for path in affected:
        if path in recorded_expected:
            targets[path] = recorded_expected[path]
        elif path in expected_map:
            targets[path] = expected_map[path]
        elif path in baseline:
            targets[path] = baseline[path]
        else:
            missing_targets.append(path)
    if missing_targets:
        return {"state": "unresolved", "reason": "authorized target content is unknown",
                "paths": missing_targets, "failure": failure}
    head_ids = _head_tree_ids(root, affected)
    index_ids = _index_tree_ids(root, affected)
    worktree_ids = delivery_blob_ids(root, affected)
    bad_ids = _commit_tree_ids(root, failure.get("commit"), affected)
    problems = []
    for path in affected:
        authorized = targets[path]
        before_bad = baseline.get(path, authorized)
        bad = bad_ids.get(path)
        head = head_ids.get(path)
        index = index_ids.get(path)
        worktree = worktree_ids.get(path)
        allowed_head = {authorized, before_bad}
        if bad is not None and bad != authorized and head == bad:
            problems.append({"path": path, "surface": "HEAD",
                             "reason": "non-conforming commit content is still at HEAD",
                             "expected": authorized, "actual": head})
        elif head not in allowed_head:
            problems.append({"path": path, "surface": "HEAD",
                             "expected": sorted(str(item) for item in allowed_head),
                             "actual": head})
        if bad is not None and bad != authorized and index == bad:
            problems.append({"path": path, "surface": "Index",
                             "reason": "non-conforming content is still staged",
                             "expected": authorized, "actual": index})
        if active_task:
            if worktree != authorized:
                problems.append({"path": path, "surface": "worktree",
                                 "expected": authorized, "actual": worktree})
        else:
            if head != worktree:
                problems.append({"path": path, "surface": "worktree",
                                 "expected": head, "actual": worktree})
            if index != head:
                problems.append({"path": path, "surface": "Index",
                                 "expected": head, "actual": index})
    if problems:
        return {"state": "unresolved", "failure": failure,
                "head": scope.head(root), "problems": problems}
    return {"state": "resolved", "failure": failure,
            "head": scope.head(root), "verified": targets}


def _commit_failure_resolution(root, task, failure=None):
    if not isinstance(task, dict):
        return {"state": "none"}
    failure = failure if isinstance(failure, dict) else task.get("commit_failure")
    if not isinstance(failure, dict) or not failure.get("commit"):
        return {"state": "none"}
    if failure.get("rolled_back") is True:
        return {"state": "none"}
    plan = _task_commit_plan(task) or {}
    expected = {}
    for seg in (plan.get("segments") or {}).values():
        if isinstance(seg, dict) and isinstance(seg.get("expected_ids"), dict):
            expected.update(seg["expected_ids"])
    return _record_failure_resolution(root, failure, expected_map=expected,
                                      active_task=task.get("status") != "archived")


def task_commit_failure_state(root, task):
    """任务提交偏离的统一投影：未解决 / 已由人合法处置 / 无。"""
    if not isinstance(task, dict):
        return {"state": "none"}
    failure = task.get("commit_failure")
    if not isinstance(failure, dict) or not failure.get("commit"):
        return {"state": "none"}
    if failure.get("rolled_back") is True:
        return {"state": "none"}
    resolution = _commit_failure_resolution(root, task, failure)
    if resolution.get("state") == "resolved":
        return {"state": "resolved", "failure": failure, "resolution": resolution}
    return {"state": "unresolved", "failure": failure, "resolution": resolution}


def _task_has_proven_commit_failure(task, operation=None, root=None):
    """任务记录里已直接证明、尚未处置的提交偏离（没有返回 None）。"""
    if not isinstance(task, dict):
        return None
    failure = task.get("commit_failure")
    if not isinstance(failure, dict) or not failure.get("commit"):
        return None
    if failure.get("rolled_back") is True:
        return None
    if operation and failure.get("operation") not in (None, operation):
        return None
    if root is not None:
        if _commit_failure_resolution(root, task, failure).get("state") == "resolved":
            return None
    return failure


def _index_state(root, git):
    """当前 HEAD 与 Index 的真实状态（失败回执必须可独立核对）。"""
    head = git("rev-parse", "--verify", "HEAD^{commit}")
    staged = git("diff", "--cached", "--name-status")
    status = git("status", "--porcelain")
    return {
        "head": (head.stdout or "").strip() or None,
        "staged_paths": sorted(line.split("\t", 1)[-1] for line in
                               (staged.stdout or "").splitlines() if line.strip()),
        "status": [line for line in (status.stdout or "").splitlines() if line.strip()],
    }


def _task_commit_failure_record(root, task_id, stage, operation, exc, *,
                                committed=None, extra_paths=()):
    """把一次已证明「不合规提交留在分支上」的失败固化成任务记录事实。"""
    facts = dict(getattr(exc, "facts", None) or {})
    failure = {
        "kind": ("scope_violation" if facts.get("extra") else "content_mismatch"),
        "operation": operation,
        "stage": stage,
        "task": task_id,
        "commit": facts.get("commit"),
        "changed": list(facts.get("changed") or []),
        "extra": list(facts.get("extra") or []),
        "paths": list(facts.get("paths") or []),
        "reason": facts.get("reason") or str(exc),
        "rolled_back": False,
        "head_moved": True,
        "index_restored": bool(facts.get("index_restored")),
        "index_restore_detail": facts.get("index_restore_detail"),
        "authorized": list(facts.get("authorized") or []),
        "detected_at": records.now_str(),
    }
    if isinstance(facts.get("expected"), dict):
        failure["expected"] = dict(facts.get("expected"))
    affected = sorted({str(item) for item in (
        failure.get("extra") or []) + (failure.get("changed") or [])
        + (failure.get("paths") or []) if item})
    if affected and failure.get("commit"):
        failure["baseline_ids"] = _commit_failure_baseline_ids(
            root, failure.get("commit"), affected)
    if committed is not None:
        failure["committed"] = committed
    if extra_paths:
        failure["extra_paths"] = list(extra_paths)
    def _git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(root), capture_output=True, text=True, check=False)
    state = _index_state(root, _git)
    failure["head"] = state.get("head")
    failure["index_state"] = state
    return failure


def _save_task_commit_failure(ctx, task_id, path, stage, operation, exc, *,
                              committed=None) -> dict:
    """把已证明失败写进任务记录（调用方持锁）；保留原计划/授权，不递归提交补偿。"""
    fresh = records.load_json(os.path.join(str(path), "task.json"))
    if not isinstance(fresh, dict):
        fresh = {"id": task_id}
    failure = _task_commit_failure_record(ctx.root, task_id, stage, operation, exc,
                                          committed=committed)
    fresh["commit_failure"] = failure
    save_task(ctx.root, path, fresh)
    return failure


def bind_record_identity(root, directory, force_paths=None):
    """把当前记录组的内容身份写进 `task.json`（**记录组提交之前**调用）。

    这是"路径授权只覆盖被授权的那份内容"的落点：首次归档/放弃时把当时的内容身份固定
    下来，提交失败后的重入按它逐字节核对；之后任何人改了记录组内容，旧授权都不能
    再自动覆盖（0.0.79 复现的 J01 在实例记录组上的同类问题）。

    `force_paths` 是本次显式强制纳入的忽略日志（`--include-check-logs`）；它们进入
    **固定文件身份映射**，因此读取侧可以按 HEAD 逐文件精确比对，不需要猜哪些忽略文件
    是合法的。
    """
    task_path = os.path.join(str(directory), "task.json")
    try:
        record = records.load_json(task_path)
    except Exception:      # noqa: BLE001
        return None
    if not isinstance(record, dict):
        return None
    projected, mapping = _record_group_git_files(root, directory, force_paths)
    if projected is None:
        return None
    identity = _record_git_identity_digest(projected, mapping)
    record.pop("archive_record_identity", None)
    record.pop("archive_record_files", None)
    record["archive_record_identity"] = identity
    record["archive_record_files"] = mapping
    records.write_json(task_path, record)
    return identity


def _persist_task_failure_fact_commit(root, record_rel, task_id, operation, failure_exc):
    """记录段已证明违规后，尝试一次只改记录失败事实的提交（不递归）。

    成功则干净克隆也能从 HEAD 记录读到已证明失败；失败则如实报告第二笔提交事实，
    不再制造第三笔补偿提交。
    """
    record_rel = str(record_rel).strip("/")
    task_rel = f"{record_rel}/task.json"
    directory = join(str(root), record_rel)
    try:
        record = records.load_json(join(str(root), task_rel))
    except Exception:      # noqa: BLE001
        record = None
    if isinstance(record, dict):
        files = record.get("archive_record_files")
        if isinstance(files, dict):
            record["archive_record_identity"] = _record_git_identity_digest(
                _record_task_projection(record), files)
        records.write_json(join(str(root), task_rel), record)
    facts = dict(getattr(failure_exc, "facts", None) or {})
    first = dict(facts, stage="record_commit", operation=operation)
    result = {"failure_record_commit": None, "failure_record_error": None,
              "failure_record_failure": None, "commit_failures": [first],
              "failure_fact_persisted": False, "failure_fact_boundary": None}
    try:
        expected = delivery_blob_ids(root, [task_rel])
        result["failure_record_commit"] = _commit_paths(
            root, [task_rel],
            f"wf: record {operation} failure {task_id}\n\nwf-task: {task_id}",
            expected_ids=expected)
        result["failure_fact_persisted"] = bool(
            (result["failure_record_commit"] or {}).get("committed"))
    except Exception as second:  # noqa: BLE001 — 第二笔失败不递归
        second_facts = dict(getattr(second, "facts", None) or {})
        entry = dict(second_facts, stage="failure_record", operation=operation,
                     error=f"{type(second).__name__}: {second}")
        result["failure_record_error"] = f"{type(second).__name__}: {second}"
        result["failure_record_failure"] = entry
        result["commit_failures"].append(entry)
        result["failure_fact_boundary"] = (
            "the proven failure fact was written only to the original workspace task record; "
            "the commit carrying it failed, so HEAD and clean clones cannot observe it and "
            "must not claim a proven violation from it")
    def _git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(root), capture_output=True, text=True, check=False)
    result["head"] = (_git("rev-parse", "--verify", "HEAD^{commit}").stdout or "").strip() or None
    result["index_state"] = _index_state(root, _git)
    return result


def _fixed_record_files_from_plan(root, source_rel, task, include_check_logs):
    """在首次不可逆副作用前固定记录组非 task 文件与日志证据：`(files, log_files)`。

    `files` 是相对记录目录的 `{路径: mode:blob}` 固定映射（含显式授权的
    `--include-check-logs` 日志）；`log_files` 另外登记这些日志的相对路径与 Check
    记录里的 `log_digest`。读取侧/恢复只消费这份事实，不再扫描目录。
    """
    from . import paths as paths_mod

    source_rel = paths_mod.normalize(str(source_rel).strip().strip("/"))
    proven_sources = []
    if include_check_logs:
        # 在活动目录位置按 Check 的 evidence_ref + log_digest 自证（移动前 evidence_ref
        # 指向活动目录；这次结果在业务提交前固定下来，之后不再按当前内容重算）。
        proven, problems = _check_evidence_logs(root, source_rel, task)
        if problems:
            raise TaskError("WF_PERSISTENCE_FAILED", {
                "reason": "last check log evidence is missing or changed",
                "record": source_rel, "logs": problems, "index_untouched": True,
                "exits": ["恢复被 Check 记录证明的原日志字节后重入",
                          "或重跑 task-check 生成新的日志与检查记录",
                          "不会把缺失/被改写的日志当成合法证据强制提交"],
            })
        proven_sources = list(proven)
    projected, mapping = _record_group_git_files(
        root, join(str(root), source_rel), force_paths=proven_sources,
        restrict_check_logs=bool(include_check_logs))
    if projected is None or mapping is None:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "record group files cannot be fixed before the first side effect",
            "record": source_rel})
    if isinstance(mapping, dict) and all(isinstance(v, str) and v for v in mapping.values()):
        # `_record_group_git_files` returns relative->identity already
        pass
    else:
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "record group content identity cannot be fixed", "record": source_rel})
    prefix = source_rel + "/"
    logs = {}
    for target in proven_sources:
        target = str(target)
        relative = (target[len(prefix):] if target.startswith(prefix)
                    else target.split("/check-logs/", 1)[1]
                    if "/check-logs/" in target else None)
        if relative and ("check-logs/" + relative if not relative.startswith("check-logs/")
                         else relative) in mapping:
            key = relative if relative.startswith("check-logs/") else "check-logs/" + relative
            logs[key] = {"identity": mapping[key]}
    return dict(mapping), logs


def _fixed_record_file_problems(root, directory, fixed_files):
    """当前记录目录相对固定文件映射的偏离（缺失/新增/内容或模式变化）。"""
    from . import paths as paths_mod

    directory = os.path.abspath(str(directory))
    project_root = os.path.abspath(str(root))
    force = []
    for relative in sorted(fixed_files or {}):
        if not isinstance(relative, str) or not relative:
            continue
        force.append(os.path.relpath(os.path.join(directory, *relative.split("/")),
                                     project_root).replace(os.sep, "/"))
    projected, current = _record_group_git_files(
        root, directory, force_paths=force, restrict_check_logs=True)
    if projected is None or current is None:
        return [{"path": None, "reason": "record group files cannot be read"}]
    fixed = {str(k): v for k, v in (fixed_files or {}).items()}
    problems = []
    for relative in sorted(set(fixed) - set(current)):
        problems.append({"path": relative, "expected": fixed[relative],
                         "current": None, "reason": "fixed record file is missing"})
    for relative in sorted(set(current) - set(fixed)):
        problems.append({"path": relative, "expected": None,
                         "current": current[relative],
                         "reason": "file is not in the fixed record set"})
    for relative in sorted(set(fixed) & set(current)):
        if current[relative] != fixed[relative]:
            problems.append({"path": relative, "expected": fixed[relative],
                             "current": current[relative],
                             "reason": "fixed record file content changed"})
    return problems


def _verify_fixed_record_files(root, directory, fixed_files, *, task_id=None):
    problems = _fixed_record_file_problems(root, directory, fixed_files)
    if not problems:
        return True, {}
    record_rel = os.path.relpath(os.path.abspath(str(directory)),
                                 os.path.abspath(str(root))).replace(os.sep, "/")
    return False, {
        "reason": "record group content changed after the operation fixed it",
        "record": record_rel, "problems": problems,
        "paths": [item.get("path") for item in problems if item.get("path")],
        "task": task_id,
        "exits": ["按 `inspect` 只读核对归档目录与固定文件映射",
                  "恢复首次核过的那份原字节后重入；内容确实变了要由人重新处置",
                  "不会用当前内容重新绑定并宣称原授权仍然成立"],
    }


def bind_fixed_record_identity(root, directory, fixed_files):
    """按**首次固定的文件集合/预期内容**绑定记录组身份（不重扫授权范围）。"""
    task_path = os.path.join(str(directory), "task.json")
    try:
        record = records.load_json(task_path)
    except Exception:      # noqa: BLE001
        return None
    if not isinstance(record, dict):
        return None
    ok, _facts = _verify_fixed_record_files(root, directory, fixed_files,
                                            task_id=record.get("id"))
    if not ok:
        return None
    projected = _record_task_projection(record)
    mapping = {str(k): v for k, v in (fixed_files or {}).items()}
    identity = _record_git_identity_digest(projected, mapping)
    record.pop("archive_record_identity", None)
    record.pop("archive_record_files", None)
    record["archive_record_identity"] = identity
    record["archive_record_files"] = mapping
    records.write_json(task_path, record)
    return identity


def _record_commit_token_from_message(message):
    for line in (message or "").replace("\r\n", "\n").splitlines():
        if line.startswith("wf-record-token:"):
            value = line.split(":", 1)[1].strip()
            if value:
                return value
    return None


def _archive_record_commit_violation(root, record_rel, committed_task):
    """已提交记录组的来源核对：只把可直接归因的原记录提交判为已证明越权。"""
    if not isinstance(committed_task, dict):
        return None
    token = committed_task.get("record_commit_token")
    parent = committed_task.get("record_commit_parent")
    allowed = committed_task.get("record_commit_paths")
    if not token or not parent or not isinstance(allowed, list):
        return None
    def _git(*args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(root), capture_output=True, text=True, check=False)
    log = _git("log", "-1", "--format=%H", "--", f"{record_rel}/task.json")
    commit = (log.stdout or "").strip()
    if log.returncode != 0 or not commit:
        return None
    message = _git("log", "-1", "--format=%B", commit).stdout or ""
    if _record_commit_token_from_message(message) != token:
        return None
    parents = (_git("rev-list", "--parents", "-n", "1", commit).stdout or "").split()
    if len(parents) < 2 or parents[1] != str(parent):
        # 合法历史整合（squash/rebase）会改写父提交：只作证据不足，不判越权。
        return {"state": "insufficient", "commit": commit,
                "reason": "record commit is not a direct child of the recorded base; "
                          "history integration cannot be attributed"}
    shown = _git("show", "--no-renames", "--name-only", "-z", "--format=", commit)
    committed = [item for item in (shown.stdout or "").split("\0") if item.strip()]
    extra = sorted(path for path in committed if path not in set(allowed))
    if not extra:
        return None
    # 只有消息令牌 + 父提交关系无法区分"原始记录提交越权"与"合法 squash/autosquash
    # 历史整合"（新提交不改写 Git 身份）；没有已保存的直接失败事实时只给证据不足。
    return {"state": "insufficient", "commit": commit, "extra": extra,
            "paths": extra,
            "reason": ("the record commit has extra paths but no persisted direct failure fact; "
                       "history integration cannot be distinguished from an original violation"),
            "evidence": "unattributable_extra_paths"}


def verify_record_identity(root, task, directory):
    """续做记录组前的**内容身份**核对（唯一实现）。返回 `(ok, facts)`。

    - 有 `archive_record_identity` 与 `archive_record_files`：逐字节核对；不一致即拒绝。
    - 缺当前身份字段：按当前记录完整性错误处理，不补写身份。
    """
    identity = (task or {}).get("archive_record_identity")
    recorded_files = (task or {}).get("archive_record_files")
    if identity and isinstance(recorded_files, dict):
        # 当前格式：逐文件固定身份。除内容变化外还要求目录里没有新增的**未忽略**文件
        # （忽略文件不随记录组提交；强制纳入的日志由调用方 rebind 进固定映射）。
        projected = _record_task_projection(task)
        if _record_git_identity_digest(projected, recorded_files) != identity:
            return False, {
                "reason": "record group identity fields disagree",
                "expected": identity,
                "record": os.path.relpath(directory, str(root)).replace(os.sep, "/"),
                "exits": ["按 `inspect` 核对 `archive_record_identity` 与 "
                          "`archive_record_files` 是否一致；不要按其中一份继续提交"]}
        problems = []
        for relative, expected in recorded_files.items():
            if (not isinstance(relative, str) or not relative
                    or os.path.isabs(relative) or relative.startswith("..")):
                problems.append({"path": relative, "reason": "invalid recorded path"})
                continue
            absolute = os.path.join(str(directory), *relative.split("/"))
            absolute_rel = os.path.relpath(absolute, str(root)).replace(os.sep, "/")
            current = delivery_blob_ids(root, [absolute_rel]).get(absolute_rel)
            if current != expected:
                problems.append({"path": relative, "expected": expected,
                                 "current": current,
                                 "reason": "content changed, missing, or mode changed"})
        _recorded_force = [
            os.path.relpath(os.path.join(str(directory), *str(relative).split("/")),
                            str(root)).replace(os.sep, "/")
            for relative in recorded_files if isinstance(relative, str) and relative]
        _, current_files = _record_group_files(
            root, directory, force_paths=_recorded_force, restrict_check_logs=True)
        recorded_keys = set(recorded_files)
        # `_record_group_files` 已排除忽略文件；目录里其余非忽略文件都必须属于固定映射。
        for relative, _absolute_rel, _full in current_files:
            if relative not in recorded_keys:
                problems.append({"path": relative, "reason": "file is not in the fixed record set"})
        if problems:
            return False, {
                "reason": "record group content changed after the archive attempt",
                "expected": identity, "current": None, "problems": problems,
                "exits": ["按 `inspect` 核对归档目录里被改动的文件与 Git 锚点",
                          "不要用原授权提交变化后的内容；由人核对后按当前事实重新处置"]}
        return True, {"identity": "verified", "mode": "files"}
    if identity:
        return False, {
            "reason": "record lacks archive_record_files (current schema requires it)",
            "expected": identity,
            "exits": ["核对归档记录是否完整；缺失文件映射的记录不能作为当前记录恢复",
                      "由人核对后重新建立记录"]}
    return False, {
        "reason": "record lacks archive_record_identity (current schema requires it)",
        "exits": ["核对归档记录是否完整；缺失身份字段的记录不能作为当前记录恢复",
                  "由人核对后重新建立记录"]}


def _check_evidence_logs(root, record_rel, task):
    """最后一条有效 Check 记录能够证明的日志：`(proven, problems)`（唯一判据）。

    日志不是按目录排序、扩展名或文件存在性猜出来的：逐条取最后一次通过 Check 的
    `commands[].evidence_ref` 与 `log_digest`，把 `evidence_ref` 映射到当前记录目录
    （任务目录移动前后由 `moved_from` 对应），并核对工作树文件的原始字节摘要。

    - `proven`：存在、路径在当前记录组的 `check-logs/` 下、字节摘要等于 `log_digest`；
    - `problems`：被引用但缺 `log_digest`、文件缺失或字节摘要不符（都不能当合法日志）。
    """
    from . import paths as paths_mod

    task = task if isinstance(task, dict) else {}
    record_rel = str(record_rel or "").strip().strip("/")
    checks = [entry for entry in (task.get("check_history") or []) if isinstance(entry, dict)]
    if isinstance(task.get("check"), dict):
        checks.append(task["check"])
    selected = None
    for entry in reversed(checks):
        if entry.get("result") == "pass":
            selected = entry
            break
    if selected is None:
        for entry in reversed(checks):
            if entry.get("result") is None:
                selected = entry
                break
    if selected is None:
        return [], []
    moved = str(task.get("moved_from") or "").strip().strip("/")
    try:
        record_rel = paths_mod.normalize(record_rel)
    except paths_mod.InvalidPath:
        return [], [{"path": record_rel, "reason": "record path is not representable"}]

    def _current_ref(reference):
        reference = str(reference or "").strip().replace("\\", "/")
        if not reference:
            return None
        try:
            reference = paths_mod.normalize(reference)
        except paths_mod.InvalidPath:
            return None
        if reference == record_rel or reference.startswith(record_rel + "/"):
            mapped = reference
        elif moved and (reference == moved or reference.startswith(moved + "/")):
            mapped = record_rel + reference[len(moved):]
        elif "/check-logs/" in reference:
            mapped = record_rel + "/" + reference[reference.index("check-logs/"):]
        else:
            return None
        prefix = record_rel + "/check-logs/"
        if not mapped.startswith(prefix):
            return None
        return mapped

    proven = []
    problems = []
    commands = selected.get("commands")
    for command in commands if isinstance(commands, list) else []:
        if not isinstance(command, dict):
            continue
        reference = command.get("evidence_ref")
        if not reference:
            continue
        mapped = _current_ref(reference)
        if mapped is None:
            continue
        digest = command.get("log_digest")
        if not isinstance(digest, str) or not digest:
            problems.append({"path": mapped, "reason": "check command has no log_digest"})
            continue
        # 映射目标是记录组固定后的仓库路径；首次归档在移动之前校验时，日志仍在活动
        # 任务目录下（evidence_ref 指向原位置）。两个位置任一存在即按同一字节摘要核对。
        candidates = [mapped]
        try:
            source_ref = paths_mod.normalize(str(reference).strip().replace("\\", "/"))
        except paths_mod.InvalidPath:
            source_ref = None
        if source_ref and source_ref not in candidates:
            candidates.append(source_ref)
        found = None
        for candidate in candidates:
            absolute = join(root, candidate)
            if os.path.isfile(absolute):
                found = (candidate, absolute)
                break
        if found is None:
            problems.append({"path": mapped, "reason": "check log is missing"})
            continue
        actual = records.file_digest(found[1])
        if actual is None:
            problems.append({"path": mapped, "reason": "check log is missing"})
            continue
        if actual != digest:
            problems.append({"path": mapped, "reason": "check log content changed",
                             "expected": digest, "actual": actual})
            continue
        proven.append(mapped)
    return sorted(set(proven)), problems


def _last_check_log_paths(root, record_rel, task):
    """`--include-check-logs` 的合法日志集合：最后有效 Check 记录自证的那些日志。

    被记录引用却缺失/无摘要/内容变化的日志不进入合法集合，并立刻按持久化失败拒绝——
    不能把无法证明的日志当"最后一轮日志"强制入库。
    """
    proven, problems = _check_evidence_logs(root, record_rel, task)
    if problems:
        raise TaskError("WF_PERSISTENCE_FAILED", {
            "reason": "last check log evidence is missing or changed",
            "record": record_rel, "logs": problems, "index_untouched": True,
            "exits": ["恢复被 Check 记录证明的原日志字节后重入",
                      "或重跑 task-check 生成新的日志与检查记录",
                      "不会把缺失/被改写的日志当成合法证据强制提交"],
        })
    return proven


def _fixed_group_force_paths(record_rel, expected_ids):
    """固定记录组里已授权文件的强制暂存列表（含原先 `--include-check-logs` 的日志）。

    恢复时不再重新扫描目录：清单来自记录里固定的文件映射；被 ignore 规则遮住的已授权
    日志仍按原授权 `git add -f` 入库，调用方因此不需要记住首次的参数。
    """
    prefix = str(record_rel).rstrip("/") + "/"
    return sorted(path for path, identity in (expected_ids or {}).items()
                  if identity is not None and path.startswith(prefix))


def _commit_sha(root, stdout, before_head, git):
    """Resolve the commit created by this `git commit` process.

    `git show HEAD` is not an identity: another session may commit between our
    `git commit` and the readback. Prefer the SHA printed by git itself; falling
    back to HEAD is allowed only when its first parent is the HEAD we observed
    before committing.
    """
    match = re.search(r"\[[^\]]*?\s([0-9a-f]{7,40})\]", stdout or "")
    if match:
        result = git("rev-parse", "--verify", f"{match.group(1)}^{{commit}}")
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    result = git("rev-parse", "--verify", "HEAD^{commit}")
    sha = result.stdout.strip() if result.returncode == 0 else ""
    if not sha:
        raise TaskError("WF_PERSISTENCE_FAILED",
                        {"command": "git rev-parse HEAD", "reason": "commit identity unavailable"})
    parents = git("rev-list", "--parents", "-n", "1", sha).stdout.split()
    if before_head and (len(parents) < 2 or parents[1] != before_head):
        raise TaskError("WF_PERSISTENCE_FAILED", {
            "command": "git commit", "reason": "commit identity unknown",
            "observed_head": sha, "expected_parent": before_head,
            "exits": ["核对 git log 后重入同一归档命令；不要把别的会话的提交算作本次提交"],
        })
    return sha


def _git_runner(root):
    """统一的 Git 子进程入口（保留原始路径与可执行查询的最小封装）。"""
    def git(*args, env=None):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=str(root),
                              capture_output=True, text=True, check=False, env=env)
    return git


def _commit_paths(root, paths, message, moved_from=None, force_paths=None, expected_ids=None):
    """按精确路径暂存并提交：不捎带索引中的其他内容，提交后回读核对（机制稿 §5.3）。

    **所有真实提交都必须给固定内容身份**（`expected_ids` 非空映射）：内容核对不是调用方
    可选开启的弱化档。没有明确身份即拒绝提交，避免 `stop`/`task-abandon` 等入口退回
    "只看提交后工作区是否干净"的弱判据。任何 `git add` 之前按工作树核对（见
    `_require_expected_delivery`）：不一致即拒绝且不动索引；提交后再按**提交树里的 blob 身份**
    兜底一次（同一 git 内容身份，过滤器无关），不一致即报 `WF_PERSISTENCE_FAILED` 并给出
    提交号，同时尝试把不合规提交从分支退回（`_rollback_commit`）；分支策略拒绝回退时如实
    报告 `rolled_back=false` / `head_moved=true`，由调用方持久化失败事实。

    **幂等判据（D3，归档失败后重入靠它）**：同一批路径第二次提交时，暂存区为空 →
    返回 `{"committed": True, "already_clean": True}` 且 **HEAD 不变**；也就是说重入
    不会重复提交。提交只用**精确路径**（授权里的 glob 先展开），所以重入也不会顺手
    带走别人的改动。

    `moved_from`：目录移动的**源路径**。移动会让旧路径变成未提交删除，只 add 新路径
    会把它留给项目（下一任务的 c 桶），所以删除必须进同一提交（第十三轮复审外部 P1）。

    用户 ignore（含全局 `*.log`）不被越过：记录目录内被 ignore 的文件不随记录提交，
    由调用方在归档/完成回显 `record_ignored` 与出口（2026-11-30 盲审 F1：机制稿要求
    “报告需处理，而非强制暂存”）。`--include-check-logs` 是越过 ignore 的**可选**通道：
    只有调用方显式把它转成 `force_paths` 才对那些日志 `git add -f`；恢复时
    `force_paths` 由已固定的记录文件映射推导（`_fixed_group_force_paths`），不重新扫描目录。

    提交身份完全保留用户 Git 配置的作者/提交者身份：不再用 committer 名字承载工作流令牌。
    """
    from . import paths as paths_mod

    if not isinstance(expected_ids, dict):
        raise TaskError("WF_PERSISTENCE_FAILED", {
            "reason": "commit requires fixed expected content identities",
            "command": "git commit", "index_untouched": True,
            "exits": ["调用入口必须固定待提交文件的内容身份后重试；不会执行无身份保护的提交"],
        })
    # 调用方给的固定身份不就地改写：`moved_from` 自动发现的删除只补进本函数的副本。
    expected_ids = dict(expected_ids)

    authorized = []
    pending = None
    for raw in paths or []:
        token = str(raw).strip()
        if not token:
            continue
        has_meta = any(char in token for char in "*?[")
        try:
            literal = paths_mod.normalize(token)
        except paths_mod.InvalidPath as exc:
            if not has_meta:
                raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "path": token})
            literal = None
        if has_meta:
            # 先按**实际路径**判定：真实文件名叫 `[id]`/`*.py` 时原样提交，否则才当 glob
            # 展开（2026-12-10 dogfood：`app/items/[id]/page.tsx` 被当字符类漏提交，
            # Check 通过却永远归档不完）。删除路径看未提交集合（工作树已无文件）。
            if pending is None:
                pending = scope.uncommitted_paths(root)
            if literal is not None and (os.path.lexists(os.path.join(str(root), literal))
                                        or literal in pending):
                authorized.append(literal)
                continue
            # 授权可以写 glob，但提交按展开后的精确路径执行；无匹配即视为无效授权
            matches = [item for item in pending if paths_mod.match_path(token, item)]
            authorized.extend(matches)
            continue
        authorized.append(literal)
    authorized = sorted(set(authorized))
    if not authorized:
        return {"committed": False, "reason": "no paths"}
    git = _git_runner(root)

    def _spec(path):
        # git 的 pathspec 默认按 glob 解析：`[id]` 会被当字符类、`*` 会被当通配。
        # 本函数提交的是**精确路径**，统一走共享的 literal helper。
        return paths_mod.git_literal(path)

    # 目录移动的源路径：用 -A 把"旧路径删除"和新路径一起暂存，避免给项目留下无主删除
    staging = list(authorized)
    if moved_from:
        # 只并入"确切的删除文件"，不并入目录：目录级 `git add -A` 会把同目录下
        # 别的任务的未授权改动一起提交（第十五轮复审 F15-2）。
        for token in ([moved_from] if isinstance(moved_from, str) else list(moved_from)):
            for path in _deleted_paths(root, str(token or "").strip()):
                try:
                    normalized = paths_mod.normalize(path)
                    staging.append(normalized)
                    # 自动并入的删除同样是"必须没有"的固定条目（不是新增内容）
                    expected_ids.setdefault(normalized, None)
                except paths_mod.InvalidPath as exc:
                    # 无法表示就整批拒绝：静默跳过会让"旧文件仍在 HEAD"却报成功（第二十三轮复审 N23-2）
                    raise TaskError("WF_PATH_INVALID", {
                        "reason": "移动源里的删除路径无法规范化，拒绝提交以免遗留旧文件",
                        "path": path, "detail": str(exc),
                        "exits": ["手工清理该路径后用同一命令重入",
                                  "如属历史遗留，走 repair 处置"],
                    })
        staging = sorted(set(staging))
    # R1 预检（在任何索引写入之前，索引原样保留）：工作树的**内容身份**必须仍是预检看过的那一份。
    # 它先于索引冲突门也有语义原因：三个身份里若只有索引是另一份、工作树已被改，
    # 报告的是"内容在预检之后变了"（该恢复原字节），不是"你的暂存挡路"。
    _require_expected_delivery(root, staging, expected_ids)
    # 原则 D（2026-12-14 K03/复核缺陷 1）：暂存前按操作前的三份身份核对索引。用户对
    # **同路径**有独立暂存时，`git add` / `git commit -- <path>` 都会把它换成工作树内容；
    # 索引快照只在失败分支恢复，成功提交后那份暂存就永久消失（归档重试实测）。
    # 这里在**任何**索引写入之前明确阻断并保留现场：不 reset、不覆盖工作树、不丢暂存。
    conflict_error = _index_conflict_error(root, staging, git)
    if conflict_error is not None:
        raise conflict_error
    # 已在 HEAD 满足的路径：不暂存、不提交（J02）。这不是"拒绝预暂存"：它只跳过
    # **没有差异**的路径，用户对这些路径的索引原样保留；真正需要提交的路径照常处理。
    # 固定清单下，"已在 HEAD 满足"必须按**清单里的每个文件**核：目录路径在 HEAD
    # 里存在、已跟踪文件也未改，不足以证明清单里的新成员（例如 `--include-check-logs`
    # 强制入库的忽略日志）已经入库——否则会在重入/续做时跳过提交，回执说完成而文件
    # 从未进入历史。
    satisfied = [path for path in staging
                 if _expected_head_satisfied(root, path, expected_ids, git, _spec)]
    staging = [path for path in staging if path not in satisfied]
    if not staging:
        # `paths` 保持旧契约（本操作"满足"的路径集合，含已在 HEAD 的那份）；
        # `committed_now` 才是本次真正产生的提交内容（没有提交时为空）。
        return {"committed": True, "already_clean": True, "paths": sorted(satisfied),
                "committed_now": [], "satisfied": satisfied, "head": scope.head(root)}
    # 提交会失败（hook/签名/身份），而 `git add` 已经把"工作树整份内容"写进了索引——
    # 不恢复就把用户的分块暂存换成了整份内容（实测）。所以**在任何索引写入之前**
    # （含下面的 `git add -f`）留一份快照，只在提交失败时按它逐路径恢复。
    index_before = _index_snapshot(root, staging, git, _spec)
    # `git add` 之前这些路径的工作树身份：它既决定本次 add 会写进索引的内容，也用来区分
    # "本次操作写出的索引"与"之后外部进程（如用户 git add -p）重新暂存的索引"。
    def _under_staging(path):
        return any(path == item or path.startswith(str(item).rstrip("/") + "/")
                   for item in staging)

    _scope_paths = sorted({
        path for path in expected_ids if _under_staging(path)
    } | {
        path for path in staging
        if not os.path.isdir(join(root, path)) and _under_staging(path)
    })

    def _identity_tuple(identity):
        if identity is None:
            return None
        if not isinstance(identity, str) or ":" not in identity:
            return ("unreadable", str(identity))
        mode, _, blob = identity.partition(":")
        return (mode, blob)

    expected_after = {
        path: _identity_tuple(identity)
        for path, identity in delivery_blob_ids(root, _scope_paths).items()
    }
    # 目录暂存按固定清单展开成实际成员：目录里未确认的 check-logs（旧轮次日志/辅助文件）
    # 不属于本次授权，不能因为 `git add -A -- <目录>` 被顺带写入索引；清单内的文件与
    # 明确的删除仍逐路径暂存。`staging` 本身保留目录范围，索引冲突/恢复仍覆盖整目录。
    # 这个展开在任何 `git add`（包括下面的 force_paths）之前完成；目录没有固定清单成员时
    # 直接拒绝，不能靠调用方保证非空后退化为整目录暂存。
    add_targets = []
    for item in staging:
        absolute = join(root, item)
        if os.path.isdir(absolute) and not os.path.islink(absolute):
            prefix = str(item).rstrip("/") + "/"
            under = sorted(path for path in expected_ids
                           if path == item or path.startswith(prefix))
            if not under:
                raise TaskError("WF_PERSISTENCE_FAILED", {
                    "reason": "authorized directory has no fixed expected files",
                    "path": item,
                    "index_untouched": True,
                    "exits": ["调用入口必须为目录内的每个待提交文件固定内容身份后重试",
                              "不会退化为整目录 `git add -A`，索引保持操作前状态"],
                })
            add_targets.extend(under)
            continue
        add_targets.append(item)
    add_targets = sorted(set(add_targets))
    # 2026-12-21 B-log-1：**可选**。check-logs 默认由托管忽略段排除（留运行态、只记摘要），
    # 只有显式 `--include-check-logs` 才把最后一轮有效 Check 日志 `git add -f` 纳入记录组；
    # 无论哪种都不改 `.gitignore`、不触发规则文件确认（该确认已退役）。历史轮次始终按 log_digest 可核、原文不入库。
    # 已声明的代价：默认路径下 `evidence_ref` 指向的日志不入库，归档后该引用悬空；需要留档时显式强制纳入。
    force_set = set()
    for item in (force_paths or []):
        try:
            force_set.add(paths_mod.normalize(str(item).strip()))
        except paths_mod.InvalidPath:
            force_set.add(str(item).strip())
        git("add", "-f", "--", _spec(item))
    # 分类：已暂存的删除（索引里就是 D，工作树没有文件）不能再 add；未跟踪但已消失的路径也不能 add。
    def _staged_deleted(path):
        status = git("status", "--porcelain", "--", _spec(path))
        line = (status.stdout or "").strip()
        return bool(line) and line[0] == "D"

    to_add = [path for path in add_targets
              if path not in force_set and not _staged_deleted(path)]
    add = git("add", "-A", "--", *[_spec(item) for item in to_add]) if to_add else git("status", "--porcelain")
    if add.returncode != 0:
        # 逐路径剔除"git 认为不匹配"的项后重试一次（未跟踪且已消失的旧路径）
        keep = []
        for path in to_add:
            status = git("status", "--porcelain", "--", _spec(path))
            if status.returncode == 0 and status.stdout.strip():
                keep.append(path)
        if keep != to_add and keep:
            add = git("add", "-A", "--", *[_spec(item) for item in keep])
            to_add = keep
        if add.returncode != 0:
            restored, restore_detail = _restore_index(
                root, index_before, staging, git, _spec, expected_after=expected_after)
            facts = {
                "command": "git add", "stderr": add.stderr[-500:],
                "index_restored": restored, "index_restore_detail": restore_detail,
                "exits": (["暂存失败；索引已按操作前的状态恢复，修正路径/权限后重入"]
                          if restored else
                          ["暂存失败且索引恢复未通过回读核对：按 facts 里的快照人工核对暂存区后再重入"])}
            if (restore_detail or {}).get("preserved"):
                facts["index_preserved_external"] = restore_detail["preserved"]
                facts["exits"].append(
                    "本次操作之后被外部改过的索引条目已保留并见 index_preserved_external")
            raise TaskError("WF_PERSISTENCE_FAILED", facts)
    staged = git("status", "--porcelain", "--", *[_spec(item) for item in staging])
    if staged.returncode == 0 and not staged.stdout.strip():
        return {"committed": True, "already_clean": True,
                "paths": sorted(set(satisfied) | set(staging)),
                "committed_now": [], "satisfied": satisfied, "head": scope.head(root)}
    # 提交前的门（2026-12-15 复核缺陷 11）：`git commit -- <路径>` 按**工作树**内容记录这些
    # 路径，所以紧挨提交前再核一次工作树的内容身份——预检与提交之间被改过的内容因此不会
    # 进历史（此前这段窗口只能靠提交后的树核对事后发现，HEAD 已经前移）。
    # pre-commit 一类的 hook 在 `git commit` **内部**改写并重新暂存文件，任何提交前检查都
    # 看不到；那种偏离由提交后的树核对发现，并把这条引用退回 before_head（不让错误内容
    # 留在分支历史里）。
    try:
        _require_expected_delivery(root, staging, expected_ids)
    except TaskError as exc:
        # 第二次核对发生在 `git add` 之后：索引已经被本次操作写过（外部进程还可能重新暂存过
        # 该路径），所以这里必须与 `git add`/`git commit` 失败走同一恢复协议，只按操作前的
        # 快照恢复本次操作影响的路径。工作树与用户其他暂存都不动；恢复结论只认实际索引回读。
        restored, restore_detail = _restore_index(
            root, index_before, staging, git, _spec, expected_after=expected_after)
        facts = dict(getattr(exc, "facts", None) or {})
        facts["index_untouched"] = False
        facts["index_restored"] = restored
        facts["index_restore_detail"] = restore_detail
        if (restore_detail or {}).get("preserved"):
            facts["index_preserved_external"] = restore_detail["preserved"]
        facts["index_state"] = _index_state(root, git)
        if restored:
            facts["exits"] = list(facts.get("exits") or []) + [
                "索引已按本次操作前的状态恢复本次操作仍拥有的条目；之后被外部改过的条目已保留"
                "并见 index_restore_detail.preserved（工作树与用户其他暂存未改动）",
            ]
        else:
            facts["exits"] = [
                "索引恢复未通过回读核对：按 facts.index_restore_detail 与 index_state 人工核对暂存区后再重入",
                "工作树里的外部修改仍保留；不要用 reset/clean 丢弃它",
            ]
        raise TaskError(getattr(exc, "code", None) or "WF_PERSISTENCE_FAILED",
                        facts, next_=getattr(exc, "next", None)) from exc
    before_head = git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    commit = git("commit", "-m", message, "--", *[_spec(item) for item in staging])
    if commit.returncode != 0:
        restored, restore_detail = _restore_index(
            root, index_before, staging, git, _spec, expected_after=expected_after)
        facts = {"command": "git commit",
                 "stderr": commit.stderr[-500:],
                 "stdout": commit.stdout[-500:],
                 "index_restored": restored,
                 "index_restore_detail": restore_detail,
                 "exits": (["提交未成功；索引已按提交前的状态恢复，修正提交问题后重入"]
                           if restored else
                           ["提交未成功，索引恢复失败：按 facts 里的快照人工核对暂存区后再重入"])}
        if (restore_detail or {}).get("preserved"):
            facts["index_preserved_external"] = restore_detail["preserved"]
            facts["exits"].append(
                "本次操作之后被外部改过的索引条目已保留并见 index_preserved_external")
        raise TaskError("WF_PERSISTENCE_FAILED", facts)
    sha = _commit_sha(root, commit.stdout, before_head, git)
    tree = _tree_entries(root, sha)

    def _tree_id(path):
        entry = tree.get(path)
        # 提交树里的 mode 与工作树侧同形（100644/100755/120000）；删除的路径没有条目
        return f"{entry[0]}:{entry[1]}" if entry else None

    # 提交内容的**唯一核对**：授权范围内每条路径的树身份 == 预检身份，且树里没有授权
    # 范围之外的路径（`git commit -- <路径>` 里 pre-commit 可以先 `git add` 别的文件，
    # 于是越权内容随这次提交进历史——2026-12-15 复核缺陷 12）。
    changed = sorted(path for path in expected_ids
                     if _tree_id(path) != expected_ids.get(path))
    # `--no-renames` 是**范围核对的前提**：`show --name-only` 在 `diff.renames=true` 时会把
    # 同 blob 的删除+新增折叠成 `R100 old -> new`，只列目标路径——越权删除因此逃过授权范围
    # 核对（2026-12-15 复核缺陷 14：结案提交里带上了 `D prior-release-cases.md` 却报 persisted）。
    shown = git("show", "--no-renames", "--name-only", "-z", "--format=", sha)
    committed = [item for item in (shown.stdout or "").split("\0") if item.strip()]
    # 固定清单是**封闭集合**：提交里出现清单之外的路径就是未确认内容（目录授权不得
    # 自然扩展到提交期间新增的文件）。
    extra = sorted(path for path in committed if path not in expected_ids)
    if changed or extra:
        # 两条都在这里收口：不一致的提交不能留在分支上。`update-ref` 带 old-value 做 CAS
        # （HEAD 仍是这次提交、父仍是提交前的 HEAD 才退回）；退回成功才把索引恢复成提交前
        # 的样子——**退回失败时绝不能恢复旧索引**，否则索引相对新 HEAD 会显示成暂存删除
        # （2026-12-15 复核缺陷 13：分支策略拒绝回退时索引与新 HEAD 错位、重入被挡）。
        rolled_back = _rollback_commit(root, sha, before_head, git)
        restored, restore_detail = (False, {"reason": "commit stays on the branch"})
        if rolled_back:
            restored, restore_detail = _restore_index(
                root, index_before, staging, git, _spec, expected_after=expected_after)
        # 固定清单只由**目录**（记录组）构成时，目录里多出的未确认文件属于"提交内容与
        # 预检不一致"，不是"路径越出授权"：用同一个持久化失败码，调用方能补阶段事实。
        under_directory = [path for path in extra
                           if any(str(item) and path.startswith(str(item).rstrip("/") + "/")
                                  and os.path.isdir(os.path.join(str(root), str(item)))
                                  for item in authorized)]
        reason = ("commit content does not match the precheck content"
                  if changed or under_directory
                  else "commit contains paths outside the authorized set")
        code = ("WF_PERSISTENCE_FAILED" if changed or under_directory
                else "WF_COMMIT_NOT_AUTHORIZED")
        facts = {"reason": reason, "commit": sha, "changed": changed, "extra": extra,
                 "paths": changed or extra, "rolled_back": rolled_back,
                 "head_moved": not rolled_back,
                 "index_restored": restored, "index_restore_detail": restore_detail,
                 "authorized": authorized,
                 "head": git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip() or None,
                 "index_state": _index_state(root, git)}
        if (restore_detail or {}).get("preserved"):
            facts["index_preserved_external"] = restore_detail["preserved"]
        if changed:
            facts["expected"] = {path: expected_ids.get(path) for path in changed}
        if rolled_back:
            facts["exits"] = [
                "这次提交的内容与授权/预检不一致（典型来源：pre-commit 改写了待提交文件或 "
                "`git add` 了别的路径）：提交已从当前分支退回，HEAD 未前移，索引按提交前状态恢复",
                "恢复被核过的那份字节后重入同一命令；若希望保留 hook 的改写，重跑 Check 后再归档",
                "被退回的提交只留在对象库/引用日志里（不可达），分支历史里没有它"]
        else:
            facts["exits"] = [
                "这次提交的内容与授权/预检不一致，且**分支策略拒绝了回退**（例如只允许快进的 "
                "reference-transaction hook）：提交仍在分支上，HEAD 已前移，索引保持提交后的样子",
                "提交对象的可达性受分支策略保护，不做隐式改写：由人核对 `facts.commit` 的改动，"
                "决定 `git revert`/重置，或恢复被核过的字节后由人处置该提交",
                "处理完之前不要重入同一结案命令：它会继续按记录组待提交状态处理"]
        if (restore_detail or {}).get("preserved"):
            facts["exits"].append(
                "本次操作之后被外部改过的索引条目已保留并见 index_preserved_external")
        raise TaskError(code, facts)
    return {"committed": True, "paths": sorted(set(committed) | set(satisfied)),
            "committed_now": committed, "satisfied": satisfied, "head": sha}


def _rollback_commit(root, sha, before_head, git):
    """把刚产生、内容/范围不合规的提交从当前分支退回（CAS，唯一实现）。

    只在 HEAD 仍是这次提交、且它的父仍是提交前的 HEAD 时才退回——分支策略（如只允许快进
    的 `reference-transaction` hook）拒绝时返回 False，由调用方如实报告"提交仍在分支上"，
    不伪装成已退回、也不隐式改写分支。
    """
    head_now = git("rev-parse", "HEAD").stdout.strip()
    if head_now != sha:
        return False
    parents = git("rev-list", "--parents", "-n", "1", sha).stdout.split()[1:]
    if parents != ([before_head] if before_head else []):
        return False
    back = git("update-ref", "-m", "wf: rollback non-conforming commit",
               "HEAD", before_head or "0" * 40, sha)
    return back.returncode == 0


def _commit_stage_failure(exc, *, stage, task_id, retry, committed=None):
    """给**分段提交**失败补足"失败在哪一段、已落地什么、从哪里续做"（唯一实现）。

    `_commit_paths` 只知道自己跑了一次 `git commit`，不知道调用方处在业务段、记录段
    还是收工处置段。此前失败直接抛出：`exit` 只有码表通用文案、facts 里没有阶段，
    调用方必须另跑 `status` 才能知道怎么续做（2026-12-13 dogfood beta 实测：归档记录段
    失败后 next=null、facts 无摘要，恢复指令只在 `status --task` 里）。
    `exit` 仍是码表的通用出口；**本命令的具体恢复动作只在 `facts.exits`**（与
    `changes_persisted_fact` 等既有失败面同形）。
    """
    facts = dict(getattr(exc, "facts", None) or {})
    facts["stage"] = stage
    facts["task"] = task_id
    if committed is not None:
        facts["committed"] = committed
    exits = list(facts.get("exits") or [])
    # 内容类失败（预检后交付字节变了 / 提交树与预检不一致）已有自己的出口，不再叠加
    # "重入同一命令"——那样会让人拿着已变的内容去重试，等于绕过重检。
    if retry and not facts.get("reason"):
        exits.append(retry)
    facts["exits"] = exits
    return TaskError(getattr(exc, "code", None) or "WF_PERSISTENCE_FAILED", facts, next_=None)


def _unexpected_group_paths(root, staging, expected):
    """固定清单之外、当前确实存在的目录内文件（唯一判据）。

    被 gitignore 排除且没有被 `force_paths` 纳入清单的文件不算"未确认"：`git add -A`
    本来就不会带上它们，记录组提交也明确尊重用户 ignore。
    """
    unexpected = []
    for path in staging or []:
        absolute = os.path.join(str(root), path)
        if not os.path.isdir(absolute) or os.path.islink(absolute):
            continue
        ignored = set(ignored_record_paths(root, [path]))
        proven_rel = set()
        try:
            _record = records.load_json(os.path.join(absolute, "task.json"))
        except Exception:      # noqa: BLE001
            _record = None
        if isinstance(_record, dict):
            proven_rel = _proven_check_log_relative_paths(
                root, str(path).replace(os.sep, "/"), _record)
        prefix = str(path).rstrip("/") + "/"
        for base, dirs, names in os.walk(absolute):
            for name in names:
                relative = os.path.relpath(os.path.join(base, name), str(root)) \
                    .replace(os.sep, "/")
                inside = relative[len(prefix):] if relative.startswith(prefix) else relative
                if inside.startswith("check-logs/") and inside not in proven_rel:
                    continue
                if relative not in expected and relative not in ignored:
                    unexpected.append(relative)
            for name in list(dirs):
                full = os.path.join(base, name)
                if os.path.islink(full):
                    relative = os.path.relpath(full, str(root)).replace(os.sep, "/")
                    inside = relative[len(prefix):] if relative.startswith(prefix) else relative
                    if inside.startswith("check-logs/") and inside not in proven_rel:
                        continue
                    if relative not in expected and relative not in ignored:
                        unexpected.append(relative)
    return sorted(set(unexpected))


def _require_expected_delivery(root, staging, expected):
    """R1 的提交前核对：工作树的 **git 内容身份**必须仍等于预检看过的那一份（唯一实现）。

    为什么在 `git add` 之前：`git add` 会改索引，而"撤销本次暂存"只能用 `git reset`——
    它把该路径的索引恢复成 HEAD，会连用户已暂存的部分改动一起清掉（实测丢暂存）。
    在 add 之前拒绝就没有需要撤销的副作用，索引原样留给开发者。

    **目录要按固定清单核对**（L01）：记录组提交传的是归档目录，`git add -A -- <目录>`
    会把提交期间新出现的文件一起暂存。这里在提交前把目录展开成实际文件，和调用方固定的
    清单比较：清单之外的新文件同样算"内容在预检之后变了"，不进入索引。

    **声明边界**：`git commit -m <msg> -- <精确路径>` 会再读一次工作树；这次读取与提交之间
    仍有极小窗口。窗口内的并发改写无法在提交前原子拦住（那要持有 git 的索引锁），由提交后的
    **提交树 blob 身份**兜底报出（`commit content does not match the precheck content`，
    记录不进终态），不伪造"已拦住"。
    """
    expected = expected or {}
    keys = sorted(expected)
    actual = delivery_blob_ids(root, keys) if keys else {}
    changed = sorted(path for path in keys if actual.get(path) != expected.get(path))
    unexpected = _unexpected_group_paths(root, staging, expected)
    if not changed and not unexpected:
        return
    facts = {
        "reason": ("delivery content changed after precheck" if changed else
                   "authorized directory gained files that were not fixed before the commit"),
        "paths": changed or unexpected,
        "expected": {path: expected.get(path) for path in changed},
        "actual": {path: actual.get(path) for path in changed},
        "unexpected_files": unexpected,
        "index_untouched": True,
        "staged_expectation": True,
        "exits": ["恢复首次固定时核过的那份原字节后重入（同一授权只提交同一份内容）",
                  "若确实要提交后来变化的字节：由人给出覆盖新内容的新决定，不能重放旧决定",
                  "另一会话正在改同一路径时，先让对方提交或把这些路径移出本次提交面",
                  "索引未被 reset：已暂存的其他改动原样保留"],
    }
    raise TaskError("WF_PERSISTENCE_FAILED", facts)


def _head_satisfied(root, path, git, spec):
    """该路径在 HEAD 里已经就是当前工作树的那份字节（唯一判据）。

    "已在 HEAD 满足"不等于"索引里没有差异"：用户可能独立暂存了另一份内容
    （HEAD=v1 / Index=v2 / WorkingTree=v1）。此时重新 `git add` 会把索引覆盖成 v1，
    即使本次提交根本没有该文件的差异（0.0.79 复现的 J02）。所以提交前先按
    **工作树字节与 HEAD** 判定：满足的路径既不暂存、也不进提交路径。
    """
    tracked = git("cat-file", "-e", f"HEAD:{path}")
    if tracked.returncode != 0:
        return False
    if not os.path.lexists(os.path.join(str(root), path)):
        return False
    diff = git("diff", "--quiet", "HEAD", "--", spec(path))
    return diff.returncode == 0


def _expected_head_satisfied(root, path, expected, git, spec):
    """固定清单给定时，"已在 HEAD 满足"的判据（唯一实现）。

    目录路径在 HEAD 里存在、已跟踪文件也未改，不足以证明**清单里的每个文件**都已入库：
    清单可能包含 HEAD 里还没有的新成员（强制入库的忽略日志、补写的新记录）。这里按清单
    逐项比较 HEAD 树里的 `mode:blob`，并要求工作树没有清单之外的新文件；全部一致才算
    满足、才允许跳过提交。
    """
    absolute = os.path.join(str(root), path)
    if not (os.path.isdir(absolute) and not os.path.islink(absolute)):
        return _head_satisfied(root, path, git, spec)
    prefix = str(path).rstrip("/") + "/"
    under = {item: identity for item, identity in expected.items()
             if item == path or item.startswith(prefix)}
    if not under:
        return _head_satisfied(root, path, git, spec)
    head = git("rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    tree = _tree_entries(str(root), head) if head else {}
    for relative, identity in under.items():
        entry = tree.get(relative)
        head_id = f"{entry[0]}:{entry[1]}" if entry else None
        if head_id != identity:
            return False
    return not _unexpected_group_paths(root, [path], under)


def index_conflicts(root, paths, git, spec):
    """这些路径里，**索引保存着用户独立内容**的那些（唯一判据；全部取操作前事实）。

    原则 D（Git Index 是独立用户工作）：暂存路径前必须知道操作前的 HEAD / Index /
    WorkingTree 关系，不能只看"HEAD 与工作树是否一致"。

    **请求路径必须按 git 的展开语义落到具体文件**：调用方常把目录（归档记录目录）交给
    提交器，而 `git add -A -- <dir>` 会重写它下面每个文件的索引，`_index_entries` 的键也是
    文件路径。此前用目录名去索引/HEAD 里查，两侧都取不到 → "索引 == HEAD"成立 → 冲突被
    漏过，用户的 `prd.md` 暂存被 `git add` 覆盖（复核缺陷 1）。这里先把请求范围展开成
    索引条目 ∪ HEAD 条目里落在该范围内的**文件**，再逐文件比较三份身份：

    - 索引条目 == HEAD 条目：没有用户暂存，`git add` 只是把工作树写进索引；
    - 索引条目 == 工作树的 git 内容身份：暂存的就是工作树这份内容，`git add` 幂等
      （含"两侧都没有该条目"＝本来就该删除/新增一致）；
    - 其余（索引同时不同于 HEAD 与工作树，含"HEAD 尚无该路径但索引里是另一份"、
      "索引已暂存删除而 HEAD 仍有"）：这是用户独立工作。`git add` 与
      `git commit -- <path>` 都会把它换成工作树内容，所以调用方必须据此阻断并给出
      人处理出口——不得用 reset、清理索引或覆盖工作树来"修复"。

    读不出的身份（`delivery_blob_ids` 的 `unreadable`）按冲突处理：无法证明安全就不动索引。
    身份一律用 **git 内容身份**（mode:blob，过滤器已应用），所以 `.gitattributes` 的
    换行/clean 规则不会造成假阳性。
    """
    scopes = sorted({str(item) for item in paths or [] if str(item)})
    if not scopes:
        return []
    head = git("rev-parse", "--verify", "HEAD^{commit}")
    head_tree = _tree_entries(str(root), head.stdout.strip()) if head.returncode == 0 else {}
    index = _index_entries(root, scopes, git, spec)      # 目录已按实际条目展开

    def _under(relative):
        return any(relative == scope or relative.startswith(scope.rstrip("/") + "/")
                   for scope in scopes)

    candidates = sorted(path for path in (set(index) | set(head_tree)) if _under(path))
    if not candidates:
        return []
    worktree = delivery_blob_ids(root, candidates)
    conflicts = []
    for relative in candidates:
        index_entry = index.get(relative)
        head_entry = head_tree.get(relative)
        worktree_id = worktree.get(relative)
        index_id = f"{index_entry[0]}:{index_entry[1]}" if index_entry else None
        same_as_head = index_entry == head_entry
        same_as_worktree = worktree_id != "unreadable" and index_id == worktree_id
        if same_as_head or same_as_worktree:
            continue
        conflicts.append({
            "path": relative,
            "index": index_id,
            "head": (f"{head_entry[0]}:{head_entry[1]}" if head_entry else None),
            "worktree": worktree_id,
            "reason": "the index holds content that is neither in HEAD nor in the working tree",
        })
    return conflicts


def _index_conflict_error(root, paths, git=None, *, task_id=None):
    """提交/预检共用的人已独立暂存冲突；没有冲突返回 None。"""
    from . import paths as paths_mod

    git = git or _git_runner(root)
    conflicts = index_conflicts(root, list(paths or []), git, paths_mod.git_literal)
    if not conflicts:
        return None
    facts = {
        "reason": "the index holds your own staged content for paths this commit must write",
        "paths": [item["path"] for item in conflicts],
        "conflicts": conflicts,
        "index_untouched": True,
        "exits": ["先处置这些路径的暂存（提交它，或 `git restore --staged <path>` 后重入同一命令）",
                  "或把这些路径移出本次提交面（决定/授权的 subject 不含它），再重入",
                  "工具不会 reset 索引、不会用工作树覆盖你已暂存的内容，也不会丢弃工作树改动"],
    }
    if task_id is not None:
        facts["task"] = task_id
    return TaskError("WF_WORKSPACE_UNRESOLVED", facts,
                     next_="这些路径上有你自己的独立暂存：先提交它或取消暂存，然后重入同一命令")


def _index_entries(root, scopes, git, spec):
    """这些路径（文件或目录）在索引里的**实际条目**：`{path: (mode, blob)}`。

    目录按 git 的展开语义取到其下每个文件——记录组提交传的就是归档目录。
    这是"提交失败时把索引放回原样"的唯一事实来源，也是恢复后的回读基准。
    """
    entries = {}
    if not scopes:
        return entries
    proc = git("ls-files", "-s", "-z", "--", *[spec(item) for item in scopes])
    for record in (proc.stdout or "").split("\0"):
        if not record:
            continue
        meta, _, path = record.partition("\t")
        parts = meta.split(" ")
        if len(parts) < 3 or parts[2] != "0":
            continue
        entries[path] = (parts[0], parts[1])
    return entries


def _index_snapshot(root, paths, git, spec):
    """提交前记录这些路径的索引状态：`{实际条目路径: (mode, blob)}`。

    与旧实现的区别：不再用"请求的路径"作键。目录请求会展开成它下面的每个文件，
    否则恢复时会把目录当成一个索引条目，`update-index --force-remove` 静默不匹配，
    却以退出码 0 被当成"已恢复"（0.0.77 复现的 G04）。
    """
    return _index_entries(root, paths, git, spec)


def _restore_index(root, snapshot, paths, git, spec, *, expected_after=None):
    """按快照恢复这些路径的索引（只在提交失败后调用）。返回 `(ok, detail)`。

    唯一判据是**实际索引回读**，不是恢复命令的退出码：
    - 快照里有的条目：写回原 (mode, blob)（不碰工作树）；
    - 快照里没有的条目（本次 add 新增的）：从索引删除（工作树文件保留）；
    - 请求里的目录按展开后的实际条目处理（`update-index` 不展开目录）。
    `expected_after` 给出本次操作刚写出的索引状态时，只有当前条目仍等于它的路径才归本次
    操作所有、按快照恢复；当前条目已被外部改过的路径保留现场并列入 `preserved`，不覆盖
    用户后来做的暂存选择。恢复后按同一范围回读，逐条与期望状态比对；不一致即 `ok=False`
    并列出差异。
    """
    snapshot = snapshot or {}
    current = _index_entries(root, paths, git, spec)
    preserved = []
    if expected_after is not None:
        expected_after = expected_after or {}
        preserved = sorted(
            path for path in set(current) | set(expected_after)
            if current.get(path) != expected_after.get(path)
            and current.get(path) != snapshot.get(path))
    preserved_set = set(preserved)
    lines = []
    for path, entry in sorted(snapshot.items()):
        if path in preserved_set:
            continue
        mode, blob = entry
        lines.append(f"{mode} {blob} 0\t{path}")
    removed = sorted(path for path in set(current) - set(snapshot)
                     if path not in preserved_set)
    for path in removed:
        # `--index-info` 的删除行：mode 0 + 空对象 id。按**字面路径**写，
        # 不经 pathspec magic（`update-index` 的路径参数不展开 `:(literal)`）。
        lines.append(f"0 {'0' * 40} 0\t{path}")
    detail = {"restored": sorted(path for path in snapshot if path not in preserved_set),
              "removed": removed, "problems": []}
    if expected_after is not None:
        detail["preserved"] = [
            {
                "path": path,
                "current": (f"{current[path][0]}:{current[path][1]}"
                            if path in current else None),
                "expected_after_operation": (
                    f"{expected_after[path][0]}:{expected_after[path][1]}"
                    if path in expected_after else None),
                "reason": "index entry changed externally after this operation staged it; preserved",
            }
            for path in preserved
        ]
    if lines:
        proc = subprocess.run(["git", "-c", "core.quotePath=false", "update-index", "--index-info"],
                              cwd=str(root), input="\n".join(lines) + "\n",
                              capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            detail["problems"].append({"command": "update-index --index-info",
                                       "stderr": (proc.stderr or "")[-300:]})
    expected_final = dict(snapshot)
    for path in preserved:
        if path in current:
            expected_final[path] = current[path]
        else:
            expected_final.pop(path, None)
    after = _index_entries(root, paths, git, spec)
    if after != expected_final:
        missing = sorted(set(expected_final) - set(after))
        unexpected = sorted(set(after) - set(expected_final))
        changed = sorted(path for path in set(expected_final) & set(after)
                         if expected_final[path] != after[path])
        detail["problems"].append({
            "reason": "index readback does not match the expected post-restore state",
            "missing": missing, "unexpected": unexpected, "changed": changed})
    return (not detail["problems"]), detail



def _prerequisite_graph(root):
    """活动任务的 `{task_id: [prereq]}`（环检测只看活动记录；归档成员按 §6.1 只作就绪判定）。"""
    graph = {}
    for _path, task in iter_tasks(root):
        if task.get("status") == "archived" or task.get("terminal"):
            continue
        task_id = task.get("id")
        if task_id:
            graph[task_id] = [item for item in task.get("prerequisites") or [] if item]
    return graph


def _find_cycle(graph, start):
    """从 `start` 出发的 DFS 三色；返回参与环的 id 序列，无环返回 None。"""
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {}
    stack = []

    def walk(node):
        colour[node] = GREY
        stack.append(node)
        for child in graph.get(node) or []:
            state = colour.get(child, WHITE)
            if state == GREY:
                index = stack.index(child)
                return stack[index:] + [child]
            if state == WHITE:
                found = walk(child)
                if found:
                    return found
        stack.pop()
        colour[node] = BLACK
        return None

    return walk(start)


def cmd_dep(ctx, args):
    """`dep add|rm --task <id> --prereq <id>`（机制稿 §6.1：唯一 prerequisites 集合）。

    只做四件事：两端存在性、自环/环（DFS 三色）、活动区约束、写回 `prerequisites`。
    建边/删边都是 `dependency.change` 状态动作，targets 同时覆盖两端——
    跨任务目标碰撞因此走既有判定，而不是各入口另写一份。
    """
    from . import lock

    task_id = args.value("--task")
    prereq = args.value("--prereq")
    sub = (args.positional() or [None])[0]
    if sub not in ("add", "rm") or not task_id or not prereq:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "dep requires add|rm --task <id> --prereq <id>",
                         "got": {"op": sub, "task": task_id, "prereq": prereq}})
    if task_id == prereq:
        raise TaskError("WF_DEPENDENCY_UNMET", {"reason": "self edge", "task": task_id})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint=f"dep {sub}",
                      scopes=["deps", f"task:{task_id}", f"task:{prereq}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        if not path:
            raise TaskError("WF_TARGET_MISSING", {"reason": "task record missing", "task": task_id})
        task = records.load_json(os.path.join(path, "task.json"))
        if not isinstance(task, dict):
            raise TaskError("WF_RECORD_INVALID", {"task": task_id})
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived" or task.get("terminal"):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "archived object does not accept dependency writes",
                             "task": task_id})
        current = [item for item in task.get("prerequisites") or [] if item]
        if sub == "add":
            other = load_task(ctx.root, prereq)
            if other is None:
                raise TaskError("WF_TARGET_MISSING",
                                {"reason": "prerequisite task not found", "prereq": prereq},
                                next_="核对 id 与目录后重试；不猜 id、不自动建对象")
            if other.get("status") == "archived" or other.get("terminal"):
                # §6.1：独立建边要求两端都在活动区且前置未归档；已归档历史前置只可由定义引用
                raise TaskError("WF_DEPENDENCY_UNMET",
                                {"reason": "prerequisite already archived", "prereq": prereq,
                                 "terminal": other.get("terminal")})
            if prereq in current:
                return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                                    position_=codes.position(scope="task", phase=task.get("phase"),
                                                             task_id=task_id),
                                    next_="边已存在（幂等，不重复写入）",
                                    facts={"edge": {"task": task_id, "prereq": prereq},
                                           "prerequisites": current})
            _guard_dep_during_replace(ctx.root, "add", task_id, prereq,
                                      task=task, prereq_record=other)
            candidate = current + [prereq]
            graph = _prerequisite_graph(ctx.root)
            graph[task_id] = candidate
            cycle = _find_cycle(graph, task_id)
            if cycle:
                raise TaskError("WF_DEPENDENCY_UNMET",
                                {"reason": "candidate graph has a cycle", "cycle": cycle,
                                 "exits": ["换一个前置", "先删掉环上的边", "由人确认返工/重连"]})
            task["prerequisites"] = candidate
        else:
            if prereq not in current:
                return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                                    position_=codes.position(scope="task", phase=task.get("phase"),
                                                             task_id=task_id),
                                    next_="边不存在（幂等）",
                                    facts={"edge": {"task": task_id, "prereq": prereq},
                                           "prerequisites": current})
            _guard_dep_during_replace(ctx.root, "rm", task_id, prereq, task=task)
            # 删边只改未归档持有侧；目标可在归档区（死引用由 repair 处置，不在这里追认）
            task["prerequisites"] = [item for item in current if item != prereq]
        inputs = {"task": task_id, "prereq": prereq, "operation": sub}
        targets = [{"kind": "task", "id": task_id}, {"kind": "task", "id": prereq}]
        task, action = _start_task_action(
            ctx, path, task, "dependency.change", holder, inputs,
            ["validate_graph", "write_prerequisites"], targets=targets,
        )
        task = _finish_task_action(
            ctx, path, task, "dependency.change", holder, inputs, action,
            evidence_refs=[f"dep:{task_id}:{prereq}"],
        )
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id,
                                 action_id=task["action"]["id"], action_state=task["action"]["state"]),
        next_="前置变化只挡收尾；首次开工/恢复/重入 Execute 仍各自核前置",
        facts={"edge": {"task": task_id, "prereq": prereq},
               "prerequisites": task.get("prerequisites") or [],
               },
    )


def dependency_blockers(root, task):
    """前置任务必须正常归档且归档持久化可核（机制稿 §6.1、§9.3 门禁 6）。"""
    blockers = []
    for prereq in task.get("prerequisites") or []:
        other = load_task(root, prereq)
        if other is None:
            blockers.append({"task": prereq, "reason": "missing"})
            continue
        if other.get("terminal") != "normal":
            blockers.append({"task": prereq, "reason": f"terminal={other.get('terminal')}"})
            continue
        persisted = archive_persisted(root, other)
        if not persisted.get("persisted"):
            blockers.append({"task": prereq, "reason": persisted.get("reason") or "archive not persisted"})
    return blockers


def archive_persisted(root, task, lower_override=None):
    """可达提交查证：核归档记录是否进入历史（机制稿 §5.3/§5.4）。

    判据按证据强度分三层，**不把"不能证明已完成"折成"已证明需要重新提交"**：

    ① 记录在 HEAD 且工作树对该目录没有未提交差异 → 已持久化。这是直接事实，
       不依赖 `action.head_before` 是否可达（浅克隆里下界不可达，但记录就在 HEAD：
       0.0.77 复现的 G06 把这种情况误报成 record_pending 并要求重新归档）。
    ② 记录有未提交差异（未跟踪/已修改）→ 可证明未提交，可续做（`verifiable=True`）。
       目录仍在活动根（固定步骤 `move` 未完成）同属这一层：活动根目录从不入库，
       所以"未提交"同样是可证明的，续做先补移动再提交记录组（0.0.78 复现的 H01）。
    ③ 记录既不在 HEAD、工作树又没有差异（目录缺失/提交内容损坏/历史被改写）→
       **不可核实**（`verifiable=False`）：调用方报原因与诊断入口，不引导重复提交。

    下界扫描保留为①的补充证据（同一提交里旧路径仍在 = 目录移动没进历史）。
    """
    action = task.get("action") or {}
    # 归档动作不只有正常归档：放弃（`task.abandon`）同样移动目录并提交记录组，
    # 它的 `head_before` 是同一个下界（2026-12-05 复核）。
    if action.get("kind") in ("task.archive", "task.abandon", "task.replace") and action.get("head_before"):
        lower = action.get("head_before")
        lower_source = "action.head_before"
    else:
        lower = lower_override
        lower_source = "record_commit"
    directory = task_dir(root, task.get("id"))
    if not directory:
        return {"persisted": False, "verifiable": False, "state": "unverifiable",
                "reason": "task directory not found"}
    record_rel = os.path.relpath(directory, str(root)).replace(os.sep, "/")
    saved_failure = _task_has_proven_commit_failure(task, root=root)
    failure_state = task_commit_failure_state(root, task)
    resolved_failure = (failure_state.get("resolution")
                        if failure_state.get("state") == "resolved" else None)
    if saved_failure is not None:
        return {"persisted": False, "verifiable": False, "state": "violation",
                "violation": True,
                "reason": ("committed record group does not match its recorded identity: "
                           "a proven non-conforming commit remains unresolved"),
                "record": f"{record_rel}/task.json", "commit": saved_failure.get("commit"),
                "commit_failure": saved_failure,
                "evidence": "persisted_commit_failure",
                "extra": list(saved_failure.get("extra") or []),
                "changed": list(saved_failure.get("changed") or []),
                "problem": ("a previously proven non-conforming commit remains unresolved: "
                            + ", ".join((saved_failure.get("extra")
                                         or saved_failure.get("changed")
                                         or saved_failure.get("paths") or [])[:5])),
                "exits": ["按 `inspect` 只读核对该任务记录与已证明的不合规提交",
                          "由人决定 `git revert`/重置或恢复原字节后重新核实；"
                          "本框架不自动改写历史、不把它重新当成完成"]}
    if not record_rel.startswith(".wf/tasks/archive/"):
        # 终态已落、目录仍在活动根：这是归档动作**合法中断点**（机制稿 §5.3 的固定步骤
        # `move` 未完成），不是历史损坏。活动根下的任务目录从不入库，所以"记录未提交"
        # 可以直接证明；续做入口按原操作补做移动与记录组提交（0.0.78 复现的 H01：
        # 这里原先把该状态归入"不可核实"，于是合法中断被报成 WF_HISTORY_UNRESOLVED）。
        return {"persisted": False, "verifiable": True, "state": "pending",
                "reason": "record directory has not been moved to the archive root",
                "record": record_rel, "pending_move": True}
    record_file = f"{record_rel}/task.json"
    expected_terminal = task.get("terminal") or "normal"

    def _matches(blob):
        if blob is None:
            return False
        try:
            committed = json.loads(blob)
        except ValueError:
            return False
        if not isinstance(committed, dict):
            return False
        # 终态取**任务自己的** terminal（normal 或 abnormal）：放弃也是合法归档，
        # 不能只认 normal——否则放弃后的记录永远"未持久化"（2026-12-05 复核）。
        return (committed.get("id") == task.get("id")
                and committed.get("terminal") == expected_terminal)

    git_ok = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=str(root),
                            capture_output=True, text=True, check=False).returncode == 0
    if not git_ok:
        # 不是"记录不可核实"，而是**环境**读不出来：按待提交处理，让提交入口给出
        # 真实的 git 错误（而不是把环境故障伪装成历史结论）。
        return {"persisted": False, "verifiable": True, "state": "pending",
                "reason": "git repository unavailable", "record": record_file}
    head_blob = _committed_text(root, "HEAD", record_file)
    _status = subprocess.run(
        ["git", "-c", "core.quotePath=false", "status", "--porcelain", "-uall", "--", record_rel],
        cwd=str(root), capture_output=True, text=True, check=False).stdout
    _fixed_files = task.get("archive_record_files")
    _fixed_files = _fixed_files if isinstance(_fixed_files, dict) else {}
    _prefix = record_rel.rstrip("/") + "/"
    _dirty_lines = []
    for _line in _status.splitlines():
        if not _line.strip():
            continue
        _code = _line[:2]
        _path = _line[3:].strip() if len(_line) > 3 else ""
        if (_code == "??" and _path.startswith(_prefix + "check-logs/")
                and _path[len(_prefix):] not in _fixed_files):
            # 未确认的 check-logs 文件（旧轮次日志/辅助文件）不进入固定记录组；
            # 它们留在工作树只作事实，不把已入库且身份符合的记录组降成未提交。
            continue
        _dirty_lines.append(_line)
    dirty = "\n".join(_dirty_lines).strip()
    if _matches(head_blob):
        # 先核**已提交**记录组身份，再看工作树差异：HEAD 里的记录组若不等于登记身份，
        # 即使工作树另有差异也只是"坏提交 + 现场"，不能退回可续做的 pending（分支策略
        # 拒绝回退后重入会得到同一坏 HEAD，永远补不齐）。0.0.81 的缺陷形态正是如此。
        committed_task = json.loads(head_blob) if isinstance(head_blob, str) else None
        history_violation = _archive_record_commit_violation(root, record_rel, committed_task)
        identity_ok, identity_facts = committed_record_identity_problems(
            root, record_rel, committed_task)
        if not identity_ok:
            return {"persisted": False, "verifiable": False, "state": "unverifiable",
                    "reason": identity_facts.get("reason"),
                    "record": record_file, "record_identity": identity_facts}
        if not dirty:
            old_rel = task.get("moved_from")
            if old_rel and scope.git(root, "cat-file", "-e",
                                     f"HEAD:{old_rel}/task.json")[0] == 0:
                # 旧路径仍在同一提交里：目录移动没有真正进入历史，干净检出会出现两份同 id 记录。
                return {"persisted": False, "verifiable": True, "state": "pending",
                        "reason": "record move did not reach history", "record": record_file}
            result = {"persisted": True, "commit": scope.head(root), "record": record_file,
                      "lower_bound": lower, "lower_bound_source": lower_source,
                      "evidence": "head_record"}
            if isinstance(history_violation, dict) and history_violation.get("state") == "insufficient":
                # 合法历史整合（squash/autosquash）保留消息令牌时无法与原始越权区分：
                # 只把来源标成证据不足，不误判为 violation；当前记录组内容完整性仍成立。
                result["provenance"] = "insufficient"
                result["record_scope_evidence"] = history_violation
            if resolved_failure is not None:
                result["resolved_violation"] = True
                result["commit_failure_resolution"] = resolved_failure
                if result.get("provenance") in (None, "insufficient"):
                    result["provenance"] = "resolved_violation"
            return result
        return {"persisted": False, "verifiable": True, "state": "pending",
                "reason": "record has uncommitted changes", "record": record_file}
    if dirty:
        return {"persisted": False, "verifiable": True, "state": "pending",
                "reason": "record is not committed", "record": record_file}
    # HEAD 里没有、工作树也干净：不能证明已完成，也不能证明需要重新提交。
    if head_blob is not None:
        reason = "committed record does not match this task or its terminal"
    else:
        reason = "record is neither in HEAD nor in the working tree"
    return {"persisted": False, "verifiable": False, "state": "unverifiable",
            "reason": reason, "record": record_file}


def settlement_facts(root, task):
    """任务终态的可恢复判定（**唯一实现**，I08）。

    状态必须分开表达，不能用一句 `terminal` 布尔判断合并：

    1. **在途**：没有终态（`state=in_progress`）；
    2. **终态已落且记录组入库**（`settled=True`，`state=settled`）：正常完成；异常终态同时给 `abnormal`；
    3. **终态已落但记录组未入库**（`pending_record=True`，`state=pending`）：可续做——
       重入原操作只补记录组；
    4. **记录不可核实**（`unverifiable=True`，`state=unverifiable`，`reason`）：记录不在 HEAD、
       工作树也没有差异（目录缺失/内容损坏/历史被改写）。**不能证明已完成，也不等于已经
       证明需要重新提交**：给原因与诊断入口，不把对象送进重复归档（0.0.77 的浅克隆复现 G06）。

    此前 `runs.advance` 只写 `terminal == "normal" and persisted` → 否则一律当异常终止，
    于是"正常归档、记录段待提交"被报成"任务已异常归档，建议 run terminate"，同一个返回里
    `terminal` 却是 `normal`（0.0.74 复现的 P02）。`status`/`gate`/`ready` 各自另判一次，
    现在都读这一个投影。

    **续做动作按原操作类型给出**（`resume`）：正常归档待提交 → 重入 `archive`；异常归档
    （放弃）待提交 → 重入 `task-abandon`。只按 `pending_record=True` 统一给 `archive`
    会让放弃的任务被送去一个必然被拒的入口（0.0.76 复现的 F04）。
    """
    task = task if isinstance(task, dict) else {}
    terminal = task.get("terminal")
    archived = task.get("status") == "archived"
    persisted = None
    if archived:
        try:
            persisted = archive_persisted(root, task)
        except Exception as exc:      # noqa: BLE001 — 读不出的记录事实照实上报，不折成"已完成"
            persisted = {"persisted": False, "verifiable": False,
                         "reason": f"unreadable: {exc}"}
    active_failure = None if archived else _task_has_proven_commit_failure(task, root=root)
    failure_state = task_commit_failure_state(root, task)
    resolved_failure = (failure_state.get("resolution")
                        if failure_state.get("state") == "resolved" else None)
    violation = bool(
        (archived and not (persisted or {}).get("persisted")
         and ((persisted or {}).get("violation") is True
              or (persisted or {}).get("state") == "violation"))
        or active_failure is not None)
    verifiable = (persisted or {}).get("verifiable", True)
    pending_record = bool(archived and not (persisted or {}).get("persisted")
                          and verifiable and not violation)
    unverifiable = bool(archived and not (persisted or {}).get("persisted")
                        and not verifiable and not violation)
    state = ("violation" if violation else
             "in_progress" if not archived else
             "settled" if (persisted or {}).get("persisted") else
             "pending" if pending_record else "unverifiable")
    return {
        "status": task.get("status"),
        "terminal": terminal,
        "archived": archived,
        "state": state,
        "persisted": (persisted or {}).get("persisted") if archived else None,
        "verifiable": verifiable if archived else None,
        "pending_record": pending_record,
        "unverifiable": unverifiable,
        "violation": violation,
        "proven_violation": violation,
        "resolved_violation": bool(resolved_failure is not None),
        "commit_failure_resolution": resolved_failure,
        "provenance": (persisted or {}).get("provenance") if archived else None,
        "commit_failure": ((persisted or {}).get("commit_failure") if archived
                            else active_failure),
        "extra": (list((persisted or {}).get("extra") or []) if archived
                  else list((active_failure or {}).get("extra") or [])),
        "problem": ((persisted or {}).get("problem") if archived else
                    (("a proven non-conforming commit remains unresolved: "
                      + ", ".join((active_failure or {}).get("extra")
                                  or (active_failure or {}).get("changed")
                                  or (active_failure or {}).get("paths") or [])[:5])
                     if active_failure else None)),
        "record_scope_evidence": (persisted or {}).get("record_scope_evidence")
        if archived else None,
        "settled": bool(archived and (persisted or {}).get("persisted")),
        "abnormal": terminal == "abnormal",
        "reason": ((persisted or {}).get("reason") if archived else
                   ((active_failure or {}).get("reason") if active_failure else None)),
        "record": (persisted or {}).get("record"),
        "commit": (persisted or {}).get("commit"),
        "resume": _settlement_resume(task, pending_record) if pending_record else None,
    }


def pending_record_tasks(root):
    """归档记录组未入库的任务（公开恢复入口的发现面，唯一实现）。

    只用一个 git 事实筛候选：`.wf/tasks/` 下仍有未提交路径的目录。记录组已入库的任务
    不会出现在 `git status` 里，因此这里不逐条扫描历史提交（0.0.76 复现的 F05：`status`/
    `status --short`/`ready` 只列活动任务，待提交的归档任务完全不可发现，只有预先知道
    任务 id 才能恢复）。

    返回项的形状：`{record, state, task?, title?, terminal?, resume?, reason?}`；
    `state` 取 `pending`（可续做）或 `unreadable`（记录读不出来，**不**伪装成可续做）。
    """
    from . import scope as scope_mod

    try:
        dirty = scope_mod.uncommitted_paths(root)
    except Exception:      # noqa: BLE001 — 没有 git 或读不出工作区：不新增失败面
        return []
    seen, candidates = set(), []
    for path in dirty:
        parts = str(path).split("/")
        if len(parts) < 3 or parts[0] != ".wf" or parts[1] != "tasks":
            continue
        # 归档落点 `.wf/tasks/archive/<月>/<任务目录>`；活动落点 `.wf/tasks/<任务目录>`。
        rel_dir = "/".join(parts[:5]) if parts[2] == "archive" else "/".join(parts[:3])
        if rel_dir in seen:
            continue
        seen.add(rel_dir)
        candidates.append(rel_dir)
    found = []
    for rel_dir in candidates:
        record_path = os.path.join(str(root), rel_dir, "task.json")
        if not os.path.isfile(record_path):
            # 目录移动的源路径（旧位置已不存在）：由目标位置那一项代表。
            continue
        archived_area = rel_dir.startswith(".wf/tasks/archive/")
        try:
            task = records.load_json(record_path)
        except records.RecordInvalid as exc:
            # 在途记录的损坏由 inspect 的 broken_task_dirs 报；这里只认归档区的不可核实。
            if archived_area:
                found.append({"record": rel_dir, "state": "unreadable", "reason": str(exc)})
            continue
        if not isinstance(task, dict):
            continue
        if task.get("status") != "archived":
            # 在途任务的记录目录本来就没提交：不是"记录组待提交"（不得当活动任务之外的
            # 恢复对象，也不得让新任务一建出来就被报成待提交）。
            continue
        try:
            settlement = settlement_facts(root, task)
        except Exception as exc:      # noqa: BLE001 — 读不出的事实照实上报
            found.append({"record": rel_dir, "state": "unreadable", "reason": str(exc)})
            continue
        if settlement.get("settled"):
            continue
        if settlement.get("violation"):
            found.append({"record": rel_dir, "state": "violation",
                          "task": task.get("id"), "title": task.get("title"),
                          "terminal": settlement.get("terminal"),
                          "reason": settlement.get("problem") or settlement.get("reason"),
                          "commit_failure": settlement.get("commit_failure"),
                          "extra": settlement.get("extra") or []})
            continue
        if settlement.get("unverifiable"):
            # 记录不可核实：列出事实与原因，但**不给 resume**——不能把"无法证明已完成"
            # 伪装成"已证明需要重新提交"（机制稿 §5.4；0.0.77 的浅克隆复现 G06）。
            found.append({"record": rel_dir, "state": "unverifiable",
                          "task": task.get("id"), "title": task.get("title"),
                          "terminal": settlement.get("terminal"),
                          "reason": settlement.get("reason")})
            continue
        found.append({"record": rel_dir, "state": "pending",
                      "task": task.get("id"), "title": task.get("title"),
                      "terminal": settlement.get("terminal"),
                      "resume": settlement.get("resume"),
                      "reason": settlement.get("reason")})
    return found


def _settlement_resume(task, pending_record):
    """待提交记录的**续做动作**（唯一实现）：按原操作类型，不按一个布尔值。

    `archive` 只续做正常归档（它要求 finish 决定）；放弃走 `task-abandon` 的续做分支
    （授权与逐项处置都在记录里）。两者都是"补记录组提交"，但不能互换。
    """
    if not pending_record:
        return None
    kind = ((task or {}).get("action") or {}).get("kind")
    task_id = (task or {}).get("id")
    if (task or {}).get("terminal") == "abnormal" or kind == "task.abandon":
        if kind == "task.replace" or (task or {}).get("successor_id"):
            return {"operation": "task-replace", "task": task_id,
                    "command": f"task-replace --task {task_id}"}
        return {"operation": "task-abandon", "task": task_id,
                "command": f"task-abandon --task {task_id}"}
    return {"operation": "archive", "task": task_id,
            "command": f"archive --task {task_id}"}


def resume_archived_record_group(ctx, task_id, lock_handle):
    """已归档任务（正常归档 / 放弃）的**记录组续做**（唯一实现）。

    `archive`、`task-abandon` 与 `run terminate` 共用：终态已落、记录组未入库时，
    补提交是**原操作的固定步骤**，不是重新获得业务写入资格（授权与逐项处置都在记录里）。
    父操作（实例终止）的完成条件因此可以真实核对子任务的记录后置条件。

    返回 `(outcome, lock_handle)`；outcome 形状：
    `{persisted, record, commit, ignored, resumed, unverifiable, reason, blocked, blocked_facts}`。
    记录不可核实（`unverifiable`）时不猜完成、也不重复提交。
    """
    from . import lock as lock_mod

    task = load_task(ctx.root, task_id)
    if not isinstance(task, dict) or task.get("status") != "archived":
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "task is not archived", "task": task_id,
                         "status": (task or {}).get("status")})
    settlement = settlement_facts(ctx.root, task)
    if settlement.get("settled"):
        persisted_facts = {"persisted": True, "already": True,
                           "record": settlement.get("record"),
                           "provenance": settlement.get("provenance"),
                           "resolved_violation": bool(settlement.get("resolved_violation")),
                           "commit_failure_resolution": settlement.get("commit_failure_resolution")}
        return ({"persisted": True, "already": True, "resumed": False,
                 "record": settlement.get("record"),
                 "persisted_facts": persisted_facts}, lock_handle)
    if settlement.get("violation"):
        evidence = settlement.get("record_scope_evidence") or {}
        return ({"persisted": False, "resumed": False,
                 "record": settlement.get("record"),
                 "blocked": "WF_HISTORY_UNRESOLVED",
                 "blocked_facts": {
                     "reason": settlement.get("problem") or settlement.get("reason"),
                     "task": task_id, "record": settlement.get("record"),
                     "violation": True, "proven_violation": True,
                     "commit_failure": settlement.get("commit_failure"),
                     "extra": settlement.get("extra") or [],
                     "record_scope_evidence": evidence,
                     "exits": ["按 `inspect` 只读核对该任务记录与已证明的不合规提交",
                               "由人合法处置（git revert/重置或恢复原字节）后重新核实；"
                               "不因重入或干净克隆把它重新认定为成功"]}},
                lock_handle)
    if settlement.get("unverifiable"):
        return ({"persisted": False, "unverifiable": True, "resumed": False,
                 "record": settlement.get("record"),
                 "reason": settlement.get("reason")}, lock_handle)
    resume = settlement.get("resume") or {}
    if resume.get("operation") in ("task-abandon", "task-replace"):
        payload, lock_handle = _abandon_resume(ctx, task_id, lock_handle)
        return ({"persisted": True, "resumed": True,
                 "record": settlement.get("record"),
                 "commit": (payload or {}).get("facts", {}).get("resumed_commit")},
                lock_handle)
    # 正常归档：只补记录组（业务提交已在首轮落地）。授权在记录里（finish_decision /
    # commit_grants），续做不重新要求决定文件。
    directory = task_dir(ctx.root, task_id)
    if not directory:
        raise TaskError("WF_HISTORY_UNRESOLVED",
                        {"reason": "task directory not found", "task": task_id})
    rel_now = os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/")
    # 先核内容身份、再做任何写入/移动：内容在失败之后被改过时零写入拒绝。
    _plan = _task_commit_plan(task)
    _fixed_plan_files = ((_plan.get("segments") or {}).get("record") or {}).get("files") \
        if isinstance(_plan, dict) else None
    if isinstance(_fixed_plan_files, dict) and not task.get("archive_record_identity"):
        _identity_ok, _identity_facts = _verify_fixed_record_files(
            ctx.root, directory, _fixed_plan_files, task_id=task_id)
        if _identity_ok:
            if bind_fixed_record_identity(ctx.root, directory, _fixed_plan_files) is None:
                _identity_ok, _identity_facts = _verify_fixed_record_files(
                    ctx.root, directory, _fixed_plan_files, task_id=task_id)
                if _identity_ok:
                    _identity_facts = {"reason": "fixed record identity cannot be bound"}
                    _identity_ok = False
            else:
                task = records.load_json(os.path.join(directory, "task.json")) or task
    else:
        _identity_ok, _identity_facts = verify_record_identity(ctx.root, task, directory)
    if not _identity_ok:
        return ({"persisted": False, "resumed": False, "record": rel_now,
                 "blocked": "WF_RECORD_INVALID",
                 "blocked_facts": dict(_identity_facts, task=task_id, record=rel_now)},
                lock_handle)
    old_rel = None
    if not rel_now.startswith(".wf/tasks/archive/"):
        destination = _archive_destination(ctx.root, task)
        if os.path.exists(destination):
            raise TaskError("WF_TARGET_COLLISION",
                            {"destination": os.path.relpath(destination, str(ctx.root))})
        old_rel = rel_now
        moved = _move_task(ctx.root, directory, destination, task)
        task = records.load_json(os.path.join(moved, "task.json"))
        directory = moved
        rel_now = os.path.relpath(moved, str(ctx.root)).replace(os.sep, "/")
    record_rel = rel_now
    if not task.get("finish_decision"):
        return ({"persisted": False, "resumed": False, "record": record_rel,
                 "blocked": "WF_APPROVAL_MISSING",
                 "blocked_facts": {"reason": "record group resume requires the recorded finish decision",
                                   "task": task_id,
                                   "exits": ["记录里没有 finish 决定：按 `status --task` 的出口核对原归档"]}},
                lock_handle)
    grant_paths = [path for grant in (task.get("commit_grants") or [])
                   if isinstance(grant, dict) for path in _subject_paths(grant.get("subject"))]
    pending_now = sorted(set(pending_delivery_paths(ctx, task)))
    violation = _commit_scope_violation(ctx, task, directory, grant_paths, pending_now)
    if violation:
        code_, facts_ = violation
        return ({"persisted": False, "resumed": False, "record": record_rel,
                 "blocked": code_, "blocked_facts": facts_}, lock_handle)
    business = {"committed": False, "paths": [],
                "skipped": "record-only resume; business commit belongs to the first pass"}
    move_source = (_moved_from(ctx.root, old_rel) or task.get("moved_from"))
    fixed_files = task.get("archive_record_files")
    # 恢复只执行原授权剩余动作：已有固定清单时绝不按当前目录重新绑定/扩大（重入也不再
    # 重新扫描 check-logs；首次 `--include-check-logs` 的合法日志已在清单里，恢复不需要
    # 调用方再记起那个参数）。当前 schema 必须已有固定清单；旧记录缺映射按 D1 拒绝。
    if isinstance(fixed_files, dict):
        force_record_paths = None
    else:
        return ({"persisted": False, "unverifiable": True, "resumed": False,
                 "record": record_rel,
                 "reason": "record lacks archive_record_files (current schema requires it)"},
                lock_handle)
    record_expected = record_group_commit_ids(
        ctx.root, record_rel, old_rel=move_source, force_paths=force_record_paths)
    commit_force_paths = _fixed_group_force_paths(record_rel, record_expected)
    record_message = f"wf: archive {task_id}\n\nwf-task: {task_id}"
    if task.get("record_commit_token"):
        record_message += f"\nwf-record-token: {task['record_commit_token']}"
    try:
        commit_result = lock_mod.outside(
            lock_handle, ctx.root,
            lambda: _commit_paths(ctx.root, [record_rel],
                                  record_message,
                                  moved_from=move_source,
                                  force_paths=commit_force_paths,
                                  expected_ids=record_expected),
            holder_hint="archive")
    except TaskError as exc:
        _facts = dict(getattr(exc, "facts", None) or {})
        if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                and _facts.get("commit")):
            _save_task_commit_failure(ctx, task_id, directory, "archive.record",
                                      "task.archive", exc, committed=business)
            extra_facts = _persist_task_failure_fact_commit(
                ctx.root, record_rel, task_id, "task.archive", exc)
            wrapped = _commit_stage_failure(
                exc, stage="archive.record", task_id=task_id, committed=business,
                retry=("已证明的提交偏离留在历史上：按 facts 核对两笔提交/偏离路径、实际 HEAD 与 "
                       "Index，由人合法处置并重新核实；不递归制造补偿提交"))
            wrapped.facts.update(extra_facts)
            raise wrapped from exc
        if exc.code not in ("WF_PERSISTENCE_FAILED", "WF_COMMIT_NOT_AUTHORIZED"):
            raise
        raise _commit_stage_failure(
            exc, stage="archive.record", task_id=task_id, committed=business,
            retry=(f"业务段已在首轮落地、对象已归档：先 `wf status --task {task_id}` 核对可达提交，"
                   f"恢复固定记录内容后重入 `archive --task {task_id}` 续做记录组提交"
                   f"（只补记录段，不重复业务提交）")) from exc
    bound = _parent_of(ctx.root, commit_result.get("head"))
    persisted = archive_persisted(ctx.root, task, lower_override=bound)
    persisted["resumed_commit"] = True
    persisted["business_commit"] = business
    fresh = task_dir(ctx.root, task_id)
    if fresh:
        task = records.load_json(os.path.join(fresh, "task.json")) or task
    return ({"persisted": bool(persisted.get("persisted")), "resumed": True,
             "record": record_rel, "commit": commit_result,
             "persisted_facts": persisted,
             "ignored": ignored_record_paths(ctx.root, [record_rel])}, lock_handle)


def _parent_of(root, commit):
    """提交的父提交；无父（首个提交）返回 None，由 archive_persisted 走全量可达查证。"""
    if not commit:
        return None
    code, out = scope.git(root, "rev-list", "--parents", "-n", "1", commit)
    if code != 0:
        return None
    parts = out.split()
    return parts[1] if len(parts) > 1 else None


def _record_committed(root, record_rel):
    """记录目录已进入提交、无未提交差异，且内容仍是登记的记录组身份。"""
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", f"{record_rel}/task.json"],
                             cwd=str(root), capture_output=True, text=True, check=False)
    if tracked.returncode != 0:
        return False
    status = subprocess.run(["git", "status", "--porcelain", "--", record_rel],
                            cwd=str(root), capture_output=True, text=True, check=False).stdout.strip()
    if status:
        return False
    try:
        record = records.load_json(os.path.join(str(root), record_rel, "task.json"))
    except Exception:      # noqa: BLE001 — 记录读不出即不能证明身份一致
        return False
    if not isinstance(record, dict):
        return False
    ok, _facts = committed_record_identity_problems(root, record_rel, record)
    return ok


def _committed_text(root, sha, path):
    """读取某次提交中指定路径的内容；不存在或读取失败返回 None。"""
    proc = subprocess.run(["git", "-c", "core.quotePath=false", "show", f"{sha}:{path}"],
                          cwd=str(root), capture_output=True, text=True, check=False)
    return proc.stdout if proc.returncode == 0 else None


def review_acceptance_echo(task):
    """当前生效的放行清单（归档回显）：机制自身的读取点，不复制 `review` 的判据。"""
    from . import review as review_mod

    return review_mod.acceptance_echo(task)


def _archive_next(ctx, task):
    """对象终态收尾后的下一步（唯一措辞）：按**真实业务关系**分档。

    不能用 `terminal == "abnormal"` 一个布尔推断"整个实例必须终止"——被替换的旧任务
    异常归档后，实例仍在继任者上继续（0.0.78 复现的 H06）。分档：

    - **已替换旧任务**（有 `successor_id`）：按继任者的当前阶段推进；实例已结束时继任者
      是独立任务；
    - **直接放弃**且实例在途：该步骤不会再被记 satisfied，实例层只剩 `run terminate`
      （已归档对象不接受 `task-replace`，0.0.77 复现的 G05）；
    - **正常归档**且实例在途：`run advance` 记 satisfied 并推进；
    - **实例已结束**：先核它的记录组是否已入库（未入库时续做结案提交），否则直接选下一对象。

    R12（2026-12-12）：本函数不再读 `write_release`——写权记录已退役，没有"释放"这一步可指引。
    """
    from . import runs as runs_mod

    task = task if isinstance(task, dict) else {}
    terminal = task.get("terminal")
    run_id = task.get("run_id")
    run = runs_mod.load_run(ctx.root, run_id) if run_id else None
    if not run_id and task.get("successor_id"):
        for candidate, _path in runs_mod.iter_runs(ctx.root):
            if not isinstance(candidate, dict) or candidate.get("terminal"):
                continue
            if any(isinstance(item, dict) and item.get("task_id") == task.get("successor_id")
                   for item in (candidate.get("sequence_changes") or [])):
                run_id = candidate.get("id")
                run = candidate
                break
    run_terminal = (run or {}).get("terminal") if isinstance(run, dict) else None
    kept_run = bool(run_id) and not run_terminal
    successor = task.get("successor_id")
    if successor:
        if kept_run:
            return (f"对象已由继任任务 `{successor}` 替换并异常归档：实例仍在继续——"
                    f"按继任者的当前阶段推进（`status --task {successor}`），"
                    "不要用 `run terminate`（仍有合法继任者的实例不因这一步而终止）")
        return (f"对象已由继任任务 `{successor}` 替换并异常归档；继任者按 `status --task {successor}` "
                "所示的当前阶段与位置继续")
    if terminal == "abnormal":
        if kept_run:
            return ("对象已异常归档（放弃）：该步骤不会再被记 satisfied，不要用 run advance；"
                    "按实例处置继续——`run terminate` 逐任务处置（已归档对象不再接受替换）")
        return ("对象已异常归档（放弃）；直接 `task-new` 建下一对象，或直接带 `--task <id>` "
                "指向已有对象")
    if kept_run:
        return ("归档已完成；实例仍在途：下一步 run advance（游标在该步骤上）记 satisfied 并推进，"
                "不要在这里选择下一对象")
    if isinstance(run, dict) and run_terminal:
        pending, _reason = runs_mod._run_record_pending(ctx, run, run_id)
        if pending:
            _cmd = ("run terminate" if (run.get("closing") or {}).get("mode") == "abnormal"
                    else "run finish")
            return (f"对象已终态；所属实例已结束但记录组未入库：先重入 `{_cmd} --run {run_id}` "
                    "续做记录组提交，再选择下一对象")
    return "对象已终态；直接 `task-new` 建下一对象，或直接带 `--task <id>` 指向已有对象"


def _verification_inputs_receipt(ctx, task):
    """归档回执里的验证输入缺口事实；读取失败如实报 unavailable，不折成空集合。"""
    from . import check as check_mod

    try:
        state = check_mod.verification_inputs_commit_state(ctx, task)
    except Exception as exc:      # noqa: BLE001 — 未知不能伪装成"没有缺口"
        return {"uncommitted": [], "not_committed": [], "missing": [],
                "unavailable": f"{type(exc).__name__}: {exc}"}
    return {"uncommitted": list(state.get("uncommitted") or []),
            "not_committed": list(state.get("not_committed") or []),
            "missing": list(state.get("missing") or [])}


def terminal_next(ctx, task):
    """已归档对象的下一步（唯一实现）：`status`/`gate`/各续做回执共用。"""
    if not isinstance(task, dict) or task.get("status") != "archived":
        return None
    try:
        return _archive_next(ctx, task)
    except Exception:      # noqa: BLE001 — 只读投影失败不阻断状态页
        return None


def _archive_shared_references(ctx, task, commit_paths, *, classified=None):
    """共享索引引用可一并交付的路径与 Check 域外的缺口。"""
    missing = shared_structure_missing_references(ctx, commit_paths, task["id"])
    if not missing:
        return [], set()
    from . import check as check_mod

    try:
        checked = set(check_mod.content_paths(ctx, task, classified=classified))
    except (TaskError, check_mod.CheckError, records.RecordInvalid):
        checked = set()
    return missing, checked


def _consume_archive_review_recovery(ctx, path, task):
    from . import review as review_mod

    if review_mod.consume_recovered(ctx, task):
        save_task(ctx.root, path, task)
        return True
    return False


def _archive_confirmation(task, contents, *, include_check_logs=False):
    """同一 Check 对象重跑可复用；首次业务段绑定展示的路径和 Git 内容。"""
    check = task.get("check") or {}
    anchor = (check.get("anchor") or {}).get("check_anchor")
    if (not anchor or check.get("result") != "pass" or "unreadable" in contents.values()
            or (include_check_logs and not check.get("id"))):
        return None
    return records.plain_digest({"task": task["id"], "check_anchor": anchor,
                                 "contents": contents,
                                 "logs_from_check": check.get("id") if include_check_logs else None})


def finish_commit_contents(task_id, finish):
    """把 `finish` 决定里**人确认的提交集合**归一成 `{路径: "mode:blob"|None}`。

    这是 `archive --draft` 生成、随 finish 决定一起保存的确认集合：`object_digest` 绑定它，
    但摘要不可反解。正式入口因此消费这份映射来恢复"人当时选中的完整路径集合"，而不是按
    当前工作树重新推导默认集合（那在"开工前已存在且内容未变"的路径上会静默缩小提交集合）。
    **新归档决定必须携带该字段**（草稿预填；缺失即 `WF_PREVIEW_STALE`）。返回 None 只剩
    "按首次固定计划续做"的路径，不再有"按当前工作树重新推导集合"的语义。
    """
    from . import paths as paths_mod

    item = finish[0] if isinstance(finish, list) and finish else None
    if not isinstance(item, dict) or "commit_contents" not in item:
        return None
    contents = item.get("commit_contents")
    if not isinstance(contents, dict):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "finish decision commit_contents must be an object mapping path to content id",
            "task": task_id, "got": type(contents).__name__,
            "exits": ["用 `archive --draft` 重新生成决定文件（其中 commit_contents 由入口预填）",
                      "不要手写 commit_contents：它是预览时的内容身份"],
        }, next_="finish 决定的 commit_contents 形状无效：重新出草稿后重入")
    normalized = {}
    for raw_path, identity in contents.items():
        try:
            path = paths_mod.normalize(str(raw_path))
        except paths_mod.InvalidPath as exc:
            raise TaskError("WF_PATH_INVALID",
                            {"reason": str(exc), "path": raw_path,
                             "field": "commit_contents"}) from exc
        if identity is not None and not isinstance(identity, str):
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "finish decision commit_contents values must be git content ids or null",
                "task": task_id, "path": path, "got": type(identity).__name__,
            }, next_="重新出 `archive --draft` 决定文件；不要手改 contents")
        normalized[path] = identity
    return normalized


def _archive_draft(ctx, task_id, include_preexisting=False, include_check_logs=False):
    """archive --draft 的草稿生成（2026-11-21）：只读、不要求写权与绑定。

    条目**只有 `finish` 一条**（archive 决定域形状，DECISION_FIELDS 六键占位）：
    `task`/`object_digest`/`commit_contents` 由机制算好，`subject`/`reason`/`source`
    留占位——框架不替人写"已了解结果与未核实项"。**不再输出 `choice=commit` 条目**：
    提交集合只由 `finish.commit_contents` 决定，多一个可编辑条目只会制造"改它就能
    选路/收窄/扩大"的错觉（2026-12-22）。

    `preexisting_in_scope` 仍是交付候选（可被接手、仍进 Check/审查），但**默认不纳入
    确认集合**：内容已变的文件默认纳入（含本任务修复，文件粒度无法拆开），内容未变的
    只作 `preexisting_suggested_entry` 建议。要接手须用 `--include-preexisting`
    重新出草稿并请人确认；确认集合在预览时固定，草稿里没有可编辑的路径条目。
    """
    from . import cli

    task = load_task(ctx.root, task_id)
    if task is None:
        raise TaskError("WF_RECORD_INVALID", {"missing_task": task_id})
    receipts = task_receipts(ctx.root)
    classified = scope.classify_candidates(ctx.root, task, receipts=receipts)
    delivery = scope.delivery_set(ctx.root, task, receipts=receipts, classified=classified)
    pending = sorted(set(delivery["paths"]) & set(scope.uncommitted_paths(ctx.root)))
    preexisting_in_scope = sorted(
        path for path in (classified.get("preexisting_in_scope") or [])
        if path in pending)
    # 已采纳的建议不再属于"主会话未核实"：判定复用 `gates._post_pass_adoption` 的同一条件，
    # 不按 finding_id 另写一套"是否采纳"。（2026-12-13 冷启动实测：采纳后草稿仍列 3 条未核实）
    from . import gates as gates_mod

    _reviews = task.get("reviews") or {}
    adopted_ids, adopted_round = gates_mod.adopted_finding_ids(
        _reviews, _reviews.get("result") or {}, task.get("check") or {})
    deferred_suggestions = []
    seen_deferred = set()
    for record in (_reviews.get("main_reviews") or []):
        if not isinstance(record, dict):
            continue
        for item in record.get("deferred_suggestions") or []:
            if not isinstance(item, dict):
                continue
            if (int(item.get("round") or 0) == adopted_round
                    and str(item.get("finding_id")) in adopted_ids):
                continue
            key = (item.get("round"), item.get("slot"), item.get("finding_id"))
            if key in seen_deferred:
                continue
            seen_deferred.add(key)
            deferred_suggestions.append({"round": item.get("round"), "slot": item.get("slot"),
                                         "finding_id": item.get("finding_id")})

    def _entry(choice, subject):
        # 六键占位从 DECISION_FIELDS 生成，不手抄（唯一事实源）。
        # 十轮审查 P2-3：占位统一带 TODO 前缀——_load_decision 拒绝任何 TODO 占位值，
        # "照抄草稿"在六个字段上同等被拒（不出现"半可过"）。
        return {
            "source": "TODO human:<来源>（人复核草稿后填）",
            "at": records.now_str(),
            "subject": subject,
            "object_digest": "",
            "choice": choice,
            "reason": "TODO（人填写：为什么这样处置）",
        }

    _preexisting_set = set(preexisting_in_scope)
    # A preexisting path whose content changed now contains this task's fix. Excluding
    # the whole file would let the fix stay uncommitted while archive passes; including
    # it means the user's original change in the same file is committed too. That is
    # unavoidable at file granularity, so draft must show it as a commit entry, not
    # only as a "suggested" preexisting entry.
    _preexisting_unchanged = set(preexisting_unchanged_paths(ctx, task))
    _preexisting_changed = [path for path in preexisting_in_scope
                            if path not in _preexisting_unchanged]
    _default_commit = (set(pending) - _preexisting_set) | set(_preexisting_changed)
    _commit_paths = sorted(set(pending) if include_preexisting else _default_commit)
    # 与正式入口使用同一规则：已被 Check 覆盖且获授权的共享规则引用可随组提交。
    missing, checked = _archive_shared_references(ctx, task, _commit_paths, classified=classified)
    if missing:
        covered = {item.get("referenced") for item in missing} & checked
        _commit_paths = sorted(set(_commit_paths) | {
            ref for ref in covered if os.path.isfile(join(ctx.root, ref))})
    _overlap, _shared = archive_overlap_shared(ctx, task_id, task, _commit_paths)
    # 共享结构文件（索引/两份 checklist）是整文件提交：并行写者的知识条目会被一起带走。
    _shared_knowledge_index = shared_knowledge_index(ctx, task_id, _commit_paths)
    _shared_missing_references = shared_structure_missing_references(
        ctx, _commit_paths, task_id)
    # 本次绿依赖、却不随本次提交的验证输入：人在签提交授权前必须看得见——
    # 否则"Check 绿"与"交付提交可复现"在授权时看不出差别（验证读的是共享工作树）。
    from . import check as _check_mod

    try:
        _input_state = _check_mod.verification_inputs_commit_state(ctx, task)
    except Exception as exc:      # noqa: BLE001 — 读取失败如实报 unavailable，不折成空集合
        _input_state = {"uncommitted": [], "not_committed": [], "missing": [],
                        "unavailable": f"{type(exc).__name__}: {exc}"}
    _commit_set = set(_commit_paths)
    _input_gaps = [path for path in _input_state["uncommitted"] if path not in _commit_set]
    # 已读但过期/extracted 的 spec 是 finish 人判的输入（设计稿 §6.4）：Check 不再阻断，
    # 但人签"已了解结果与未核实项"前必须看得见它们（2026-12-01 盲审 #4）。
    from . import check as check_mod

    _coverage = check_mod._spec_coverage(ctx, task, [])
    spec_stale = _coverage.get("stale_curated") or []
    # finish 条目绑定当前任务；任务 id 由机制填，人的确认原话由 --quote 承载。
    # 草稿里不再留 TODO 占位——否则 `--from-draft --quote --source` 会被占位符拒绝。
    _finish = _entry("finish", f"finish {task_id}")
    _finish["task"] = task_id
    contents = delivery_blob_ids(ctx.root, _commit_paths)
    _finish["object_digest"] = _archive_confirmation(
        task, contents, include_check_logs=include_check_logs) or ""
    # 人确认的**提交集合 + 内容身份**随 finish 决定一起保存：摘要绑定它，映射让正式入口
    # 能恢复"人当时选中的完整路径集合"，而不是按当前工作树重新推导默认集合（A06）。
    _finish["commit_contents"] = contents
    entries = [_finish]
    _preexisting_suggested = [path for path in preexisting_in_scope
                              if path not in _commit_paths]
    preexisting_entry = _entry("commit", _preexisting_suggested) if _preexisting_suggested else None
    _delivery_evidence = delivery_evidence(
        ctx, task, sorted(set(_commit_paths) | set(preexisting_in_scope)),
        overlap=_overlap, classified=classified)
    _shared_evidence = {item.get("path"): item for item in _delivery_evidence
                        if isinstance(item, dict)}
    _shared_detail = []
    for path in _shared:
        evidence = _shared_evidence.get(path) or {}
        _shared_detail.append({
            "path": path,
            "other_task_pending": evidence.get("other_task_pending") or [],
            "other_task_approved": bool(evidence.get("other_task_approved")),
            "diff_digest": evidence.get("diff_digest"),
            "included_in_commit": path in set(_commit_paths),
            "note": ("本次提交按整文件提交该路径，可能带走另一在途任务尚未提交的改动；"
                     "确认接手整文件后再签，否则先与对方/人协调归属，再重新 --draft 请人确认新集合"
                     "（归档草稿只有 finish 条目，没有可编辑的路径条目）"),
        })
    return {
        "title": task.get("title"),
        "entries": entries,
        "spec_stale": spec_stale,
        "pending_spec_update": spec_update_projection(task),
        # r3 R5：让人的最终决策看见两类此前只存在于中间事实里的对象。
        "preexisting_in_scope": preexisting_in_scope,
        "preexisting_included": bool(include_preexisting),
        "preexisting_suggested_entry": preexisting_entry,
        # 措辞按**来源**分（2026-12-08 盲审 P4）：与在途任务相交的路径不是"人的原改动"，
        # 提交它们等于捎带另一个会话未完成的 WIP，授权时必须说清。
        "preexisting_note": (("其中有路径同时被在途任务列为待交付（`shared_paths`）：内容已变的文件里"
                              "可能含**另一个会话尚未完成的工作**，不是'人的原改动'——提交前逐条确认归属。"
                              "提交集合已在本次预览固定（`commit_contents`），草稿里没有可编辑的路径条目。"
                              "不接手就先与对方/人协调归属，再重新 `archive --draft`（同路径加 `--force`）"
                              "并请人确认新集合。")
                             if _shared else
                             ("开工前已存在、又落在本任务交付面内的路径：内容已变的文件含本任务修复，"
                              "草稿**默认**把它列进确认集合（文件粒度无法拆开，人的原有改动会一并提交，"
                              "授权里要说明）；内容未变的文件默认不提交，只作 preexisting_suggested_entry。"
                              "提交集合已在本次预览固定（`commit_contents`），草稿里没有可编辑的路径条目；"
                              "要接手/改变集合就重新 `archive --draft --include-preexisting`"
                              "（同路径加 `--force`）并请人确认。")),
        "touch_overlap": _overlap,
        "shared_paths": _shared,
        "shared_paths_detail": _shared_detail,
        # 共享知识结构文件的并行写者（只作事实：索引整文件提交会带上对方未提交的条目）
        "shared_knowledge_index": _shared_knowledge_index,
        "shared_missing_references": _shared_missing_references,
        # R2：逐路径归属证据——人签"提交这些路径"时看得见每条路径是谁的（本任务触碰面/
        # 开工前就脏/另一在途任务也在交付/面外新增）。只给事实与摘要，不新增门禁。
        "delivery_evidence": _delivery_evidence,
        # 开工后新出现、面外的未提交路径：Check 已作事实回显，收工摘要必须让它跟到人签
        # （2026-12-10 复核：否则"工作树跑绿"会被当成"回归测试已交付"）。
        "unattributed_new": sorted(classified.get("new_since_start") or []),
        "unattributed_new_note": ("开工后新出现、不在批准触碰面内的未提交路径：不会随本次提交；"
                                  "若是本任务产物，先扩面（authorize record choice=expand）或回 Plan，"
                                  "重跑 Check 后再归档；确属他人改动可忽略/排除"),
        "deferred_suggestions": deferred_suggestions,
        # 验证输入缺口：本次绿读到的未提交字节里，哪些不随本次提交走。
        "verification_inputs": dict(
            {"uncommitted": _input_state["uncommitted"],
             "not_committed": _input_gaps,
             "missing": _input_state.get("missing") or []},
            **({"unavailable": _input_state["unavailable"]}
               if _input_state.get("unavailable") else {})),
        "verification_inputs_note": ("已声明的验证输入中，缺失的见 verification_inputs.missing"
                                     "（验证可能回退默认样本或跳过用例而仍绿，是否支撑验收由人/AI 判断）；"
                                     "未提交的见 verification_inputs.uncommitted；"
                                     "不在本次提交里的那些（not_committed）不会随交付提交，从提交检出后"
                                     "相关验证可能失败。要接手就把该路径纳入批准触碰面与提交授权；"
                                     "不接手也可归档，但别把这次绿当成交付提交可复现。未声明的输入"
                                     "（导入的模块、被忽略的本地 fixture 等）不在覆盖面内，空列表不构成证明"),
    }




def _commit_scope_violation(ctx, task, path, grant_paths, commit_paths):
    """归档提交面的统一守卫：提交授权必须覆盖本次提交的每个路径 + K5（框架资产）。

    K6 第 2/5 类的**第二份确认**已于 2026-12-07 收窄、2026-12-13 人裁正式退役；其中规则文件
    （`repo_rules`）的确认通道也于同日**彻底退役**：那份提交授权（`subject` 就是人看到的路径集合）
    覆盖到的删除随提交处理，未被覆盖的路径由本函数的第一个判据拦。
    """
    uncovered = uncovered_commit_paths(commit_paths, grant_paths, root=ctx.root)
    if uncovered:
        return ("WF_WIP_UNRESOLVED",
                {"pending_paths": uncovered, "granted": sorted(set(grant_paths)),
                 "exits": ["把未覆盖路径移出交付面（排除/处置）",
                           "或重新出带这些路径的提交授权后重试归档"]})
    vendor_hits = scope.vendor_assets(ctx.root, task, commit_paths)
    if vendor_hits:
        return ("WF_SCOPE_VIOLATION",
                {"reason": "提交范围包含框架自有资产（vendor）",
                 "vendor_paths": vendor_hits,
                 "exits": ["从 --subject 里去掉 .wf/** 后重试",
                           "框架改动单独作为维护变更（install/upgrade/repair）处理"]})
    return None


def _archive_with_shown_draft(ctx, task_id, draft_path, quote, source, *, include_check_logs=False):
    """组合用法复用正式入口的校验、内容绑定及重入身份。"""
    from . import cli

    argv = ["--task", task_id, "--from-draft", draft_path]
    if str(quote or "").strip():
        argv.extend(["--quote", quote])
    if source:
        argv.extend(["--source", source])
    if include_check_logs:
        argv.append("--include-check-logs")
    result = cmd_archive(ctx, cli.Args(argv))
    result.setdefault("facts", {})["draft_reused"] = draft_path
    return result


def _other_pending_by_task(ctx, overlap):
    """`{other_task_id: set(该任务仍待交付的路径)}`：来自同一份 `_touch_overlap_facts`。

    判据与 `archive_overlap_shared` 同源：只算对方**实际可能改过**的路径——开工前已存在
    且内容未变的路径不算（否则对方只声明了同一 glob、从未改过该文件也会被算成待交付）。
    """
    found = {}
    for other in (overlap or {}).get("tasks") or []:
        other_task = load_task(ctx.root, other.get("task")) or {}
        if not other_task:
            continue
        found[other.get("task")] = (set(pending_delivery_paths(ctx, other_task))
                                   - preexisting_unchanged_paths(ctx, other_task))
    return found


def shared_knowledge_index(ctx, task_id, commit_paths):
    """共享知识结构文件的并行写者事实（`{paths, tasks[, unreadable]}`；没有命中时返回 `{}`）。

    索引是**一个整文件**：本任务提交它会连对方已写、尚未提交的条目一起带走（Git 对共享文件
    的既有模型：先归档方提交整文件）。但知识面不在触碰面里、`touch_overlap` 看不到它，
    所以单独给一条事实——只说"这个文件也被别的在途任务改过"，判不判由人/AI 看。

    旁系任务记录逐条读取：单条记录损坏只把该记录作为 `unreadable` 事实列出（任务目录名、
    相对路径、原因），继续算其余可解析的写者；不能把"有损坏记录"折叠成"没有共享任务"。
    旁系记录损坏只作 `unreadable`/`uncertain` 事实，不单独阻断当前任务（设计稿 §4.2 /
    机制稿 §3.5）；实际提交是否缺项由 `shared_structure_missing_references` 按本次索引 diff
    与提交内容核对。
    """
    from . import spec as spec_mod

    shared = sorted(path for path in set(str(item) for item in (commit_paths or []))
                    if spec_mod.is_structure_file(path))
    if not shared:
        return {}
    import glob as _glob

    others = []
    unreadable = []
    for path in sorted(_glob.glob(join(join(ctx.root, TASKS_REL), "*/task.json"))):
        try:
            other = records.load_json(path, None)
        except (records.RecordInvalid, OSError, UnicodeError) as exc:
            rel = os.path.relpath(path, str(ctx.root)).replace(os.sep, "/")
            unreadable.append({
                "task": os.path.basename(os.path.dirname(path)),
                "path": rel,
                "reason": str(exc),
            })
            continue
        if not isinstance(other, dict) or other.get("id") == task_id:
            continue
        if other.get("status") != "in_progress":
            continue
        if not any(isinstance(entry, dict) and entry.get("operation") == "spec.update"
                   for entry in other.get("knowledge_activity") or []):
            continue
        others.append({"task": other.get("id"), "title": other.get("title")})
    if not others and not unreadable:
        return {}
    result = {"paths": shared, "tasks": others}
    if unreadable:
        result.update({
            "unreadable": unreadable,
            "uncertain": True,
            "reason": ("shared knowledge files are being committed while some task records "
                       "are unreadable; cannot rule out parallel writers"),
            "exits": [
                "旁系记录损坏只作事实、不阻断本次归档；可按 `wf inspect` / `wf repair` 另行核对",
                "提交前核对实际索引 diff 与规则文件：引用文件未入库时由缺项检查阻断",
            ],
        })
    return result


def shared_structure_missing_references(ctx, commit_paths, task_id=None):
    """共享结构文件在本次提交后是否会留下悬空引用。

    两类真实缺项：结构文件新增指针引用的文件既不在本次提交也不在 HEAD；本次提交删除/改名
    了规则文件，但提交后的结构文件（含未随本次提交的 HEAD 版本）仍保留指向它的旧链接。
    与本次提交无关的历史悬空链接不作阻断；旁系任务记录损坏本身也不在这里变成阻断。
    """
    from . import paths as paths_mod
    from . import spec as spec_mod
    import difflib

    commit_set = set(str(item) for item in commit_paths or [])
    head = actions.head_of(ctx.root)
    head_tree = _tree_entries(str(ctx.root), head) if head else {}
    structure_paths = sorted(
        {f".wf/spec/{name}" for name in spec_mod.SPEC_STRUCTURE_FILES}
        | {path for path in commit_set if spec_mod.is_structure_file(path)})
    if not structure_paths:
        return []
    deleted = {path for path in commit_set
               if path in head_tree and not os.path.lexists(join(ctx.root, path))}
    owners = {}
    for _path, other in iter_tasks(ctx.root):
        if not isinstance(other, dict) or other.get("status") != "in_progress":
            continue
        if task_id is not None and other.get("id") == task_id:
            continue
        written = set()
        for activity in other.get("knowledge_activity") or []:
            if not isinstance(activity, dict):
                continue
            written.update(str(path) for path in activity.get("written_paths") or [])
            for change in activity.get("changes") or []:
                if not isinstance(change, dict):
                    continue
                written.update(str(path) for path in change.get("new_paths") or [])
                written.update(str(path) for path in change.get("old_paths") or [])
        for path in written:
            owners.setdefault(path, other.get("id"))
    def _targets(rel, text):
        found = []
        for target in re.findall(r"\]\(([^)\s]+)\)", text or ""):
            target = target.strip()
            if (not target.endswith(".md") or "://" in target
                    or target.startswith("#") or target.startswith("/")
                    or ".." in target.split("/")):
                continue
            if target.startswith(".wf/"):
                try:
                    found.append(paths_mod.normalize(target))
                except Exception:      # noqa: BLE001 — 非项目相对路径不是本检查对象
                    continue
            else:
                base = os.path.dirname(rel)
                normalized = os.path.normpath(os.path.join(base, target)).replace(os.sep, "/")
                if not normalized.startswith("../"):
                    found.append(normalized)
        return found

    problems = {}
    for rel in structure_paths:
        in_commit = rel in commit_set
        current = None
        if in_commit:
            try:
                with open(join(ctx.root, rel), "r", encoding="utf-8") as handle:
                    current = handle.read()
            except OSError:
                continue
        head_text = ""
        if head:
            proc = subprocess.run(
                ["git", "-c", "core.quotePath=false", "show", f"{head}:{rel}"],
                cwd=str(ctx.root), capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                head_text = proc.stdout
        if not in_commit and not head_text:
            continue
        post_text = current if in_commit else head_text
        # 本次提交删除/改名的规则，提交后的结构文件若仍指向它就是新产生的悬空引用。
        for normalized in _targets(rel, post_text):
            if normalized in deleted:
                problems[(rel, normalized, "referenced file is deleted by this commit")] = {
                    "structure": rel,
                    "referenced": normalized,
                    "reason": "referenced file is deleted by this commit",
                    "owner_task": owners.get(normalized),
                }
        if not in_commit:
            continue
        added_lines = [
            line[2:] for line in difflib.ndiff(head_text.splitlines(), current.splitlines())
            if line.startswith("+ ")
        ]
        for line in added_lines:
            for normalized in _targets(rel, line):
                if normalized in commit_set:
                    if normalized in deleted:
                        problems[(rel, normalized,
                                  "referenced file is deleted by this commit")] = {
                            "structure": rel,
                            "referenced": normalized,
                            "reason": "referenced file is deleted by this commit",
                            "owner_task": owners.get(normalized),
                        }
                    continue
                if normalized in head_tree and normalized not in deleted:
                    continue
                problems[(rel, normalized,
                          "referenced file is not in this commit or HEAD")] = {
                    "structure": rel,
                    "referenced": normalized,
                    "reason": "referenced file is not in this commit or HEAD",
                    "owner_task": owners.get(normalized),
                }
    return sorted(problems.values(),
                  key=lambda item: (item["structure"], item["referenced"], item["reason"]))


def _ensure_stop_shared_structure_refs(ctx, task_id, paths, *, resume_plan=False):
    """stop 实际提交共享结构文件前的只读引用核验；通过后才允许固定计划。"""
    missing = shared_structure_missing_references(ctx, paths, task_id)
    if not missing:
        return
    exits = [
        "各自交付：由 AI 按实际 diff 协调共享索引，移除对方在途规则的新增指针"
        "（拆分索引变更）后重试 stop",
        "让所属任务先提交/归档该规则后重试；stop 不要求完整 Check，但不能提交悬空引用",
        "若要暂停而不提交，改用 task-pause（或 stop 的 keep/其他处置）",
    ]
    if resume_plan:
        exits.append("旧计划已固定内容：拆分索引后用包含新内容的新决定重跑 stop（原提交未落地可替换计划）")
    raise TaskError("WF_RECORD_INVALID", {
        "reason": "stop commit would leave dangling shared knowledge structure references",
        "missing_shared_references": missing,
        "shared_knowledge_index": shared_knowledge_index(ctx, task_id, paths),
        "stage": "stop.wip",
        "exits": exits,
    }, next_="收工提交会让共享索引引用未入库的规则：先拆分索引或让对方先提交，或改用 task-pause")


def _ensure_abandon_shared_structure_refs(ctx, task_id, paths, *, resume_plan=False):
    """放弃时实际提交共享结构文件前的只读引用核验；通过后才允许固定计划。"""
    missing = shared_structure_missing_references(ctx, paths, task_id)
    if not missing:
        return
    exits = [
        "各自交付：由 AI 按实际 diff 拆分共享索引、移除对方在途规则的新增指针后重试",
        "放弃任务仍可保留现场或只提交经授权且引用完整的部分成果：把共享结构文件改为 retain",
        "或让所属任务先提交/归档该规则后重试",
    ]
    if resume_plan:
        exits.append("旧计划已固定内容：拆分索引后用包含新内容的新决定重跑 task-abandon（原提交未落地可替换计划）")
    raise TaskError("WF_RECORD_INVALID", {
        "reason": "abandon commit would leave dangling shared knowledge structure references",
        "missing_shared_references": missing,
        "shared_knowledge_index": shared_knowledge_index(ctx, task_id, paths),
        "stage": "abandon.changes",
        "exits": exits,
    }, next_="放弃提交会让共享索引引用未入库的规则：先拆分索引、改为保留现场或让对方先提交")


def archive_overlap_shared(ctx, task_id, task, commit_paths):
    """三重交集：本任务提交路径 ∩ 对方待交付路径 ∩ 对方批准触碰面。"""
    overlap = _touch_overlap_facts(ctx, task_id, task)
    shared = set()
    pending_by_task = _other_pending_by_task(ctx, overlap)
    for other in overlap.get("tasks") or []:
        other_pending = pending_by_task.get(other.get("task")) or set()
        for candidate in commit_paths:
            if candidate in other_pending and candidate in (other.get("paths") or []):
                shared.add(candidate)
    return overlap, sorted(shared)


def delivery_evidence(ctx, task, paths, *, overlap=None, classified=None):
    """逐路径归属证据（R2）：只给事实，不做判决、不新增门禁。

    人签"提交这些路径"时最需要看到的是**这条路径是谁的**：本任务触碰面内？开工前就脏？
    另一在途任务也在交付它？`diff_digest` 复用审查材料的逐路径片段摘要（同一算法），
    只给摘要、不展开 diff 正文。
    """
    from . import paths as paths_mod
    from . import review as review_mod

    overlap = overlap if overlap is not None else _touch_overlap_facts(ctx, task.get("id"), task)
    pending_by_task = _other_pending_by_task(ctx, overlap)
    approved_by_task = {}
    for other in overlap.get("tasks") or []:
        approved_by_task[other.get("task")] = list(other.get("paths") or [])
    approved = list(approved_touch_paths(task) or [])
    candidates = sorted({str(item) for item in paths or []})
    material = review_mod.materialize_delivery(ctx.root, candidates,
                                               base=task.get("baseline_head"))
    digests = {entry.get("path"): entry.get("diff_digest")
               for entry in material.get("files") or [] if isinstance(entry, dict)}
    preexisting = set((classified or {}).get("preexisting_in_scope") or [])
    unattributed = set((classified or {}).get("new_since_start") or [])
    evidence = []
    for path in candidates:
        other_pending = sorted(key for key, values in pending_by_task.items() if path in values)
        other_approved = any(paths_mod.match_declared(ctx.root, pattern, path, candidates=candidates)
                             for pattern in (pattern for values in approved_by_task.values()
                                             for pattern in values))
        evidence.append({
            "path": path,
            "diff_digest": digests.get(path),
            "in_scope": any(paths_mod.match_declared(ctx.root, pattern, path, candidates=candidates)
                            for pattern in approved),
            "preexisting": path in preexisting,
            "shared_path": bool(other_pending),
            "other_task_pending": other_pending,
            "other_task_approved": bool(other_approved),
            "unattributed_new": path in unattributed,
        })
    return evidence


def _evidence_line(path, evidence):
    """一条路径的归属行：标记 + 路径 + 片段摘要（人签时看得出"这是谁的路径"）。"""
    marks = []
    if evidence.get("shared_path"):
        marks.append("shared: " + ",".join(evidence.get("other_task_pending") or []))
    elif evidence.get("other_task_approved"):
        marks.append("对方触碰面覆盖（尚未改动）")
    if evidence.get("preexisting"):
        marks.append("开工前已存在")
    if evidence.get("in_scope") is False:
        marks.append("面外(仅扩面授权)")
    if evidence.get("unattributed_new"):
        marks.append("面外新增")
    digest = evidence.get("diff_digest")
    head = marks[0] if marks else "本任务"
    line = f"{head}: {path}" + (f"（diff {str(digest)[:19]}…）" if digest else "")
    for extra in marks[1:]:
        line += f"；{extra}"
    return line


def archive_draft_summary(task, facts):
    """把 `archive --draft` 已算出的 facts 渲染成人可读的收工摘要。

    只读同一份 facts，不新增判据；`wf-finish` 只负责原样呈现，避免手工转录 15 项。
    摘要必须包含**人真正要批准的提交路径**，以及哪些路径会把开工前的改动一并带走。
    """
    lines = []
    check = (task or {}).get("check") or {}
    anchor = (check.get("anchor") or {}).get("check_anchor")
    lines.append(f"Check: {check.get('id') or '无'} {check.get('result') or '无'}"
                 + (f"（锚点 {anchor}）" if anchor else ""))
    plan = (task or {}).get("plan") or {}
    # `False or '未记录'` 会把"明确关闭 TDD"渲染成"未记录"（2026-12-08 盲审 P7）。
    _tdd = plan.get("tdd")
    _tdd_text = ("未记录" if _tdd is None else ("开" if _tdd else "关"))
    lines.append(f"复杂度: {plan.get('complexity') or '未记录'}；TDD: {_tdd_text}"
                 f"（来源 {plan.get('tdd_source') or '未记录'}）")
    review = ((task or {}).get("reviews") or {}).get("result") or {}
    if review:
        lines.append(f"审查: {review.get('verdict') or '未判定'}"
                     f"（轮次 {review.get('round') or '未知'}）")
    knowledge = (task or {}).get("knowledge") or {}
    lines.append(f"知识处置: {knowledge.get('decision') or '未记录'}")
    entries = facts.get("draft") or []
    # 提交集合只由 finish 条目的 `commit_contents`（预览时人确认的集合）决定；`commit`
    # 条目不再选路，摘要若按它渲染会把"删掉条目"或"追加路径"显示成实际效果（2026-12-22）。
    finish_entry = next((item for item in entries if isinstance(item, dict)
                         and str(item.get("choice")) == "finish"), None) or {}
    confirmed = finish_entry.get("commit_contents")
    commit_paths = sorted(confirmed) if isinstance(confirmed, dict) else []
    finish_count = sum(1 for item in entries
                       if isinstance(item, dict) and str(item.get("choice")) == "finish")
    lines.append(f"人签确认: finish {finish_count} 条"
                 + (f"；本次提交 {len(commit_paths)} 条路径（集合随预览固定）"
                    if commit_paths else "；本次不提交业务路径"))
    for path in commit_paths:
        lines.append(f"  提交: {path}")
    # R2：逐路径归属证据（人签前要看得出"这条路径也属于另一个在途任务"）。
    # 只给摘要与归属标记，不展开 diff 正文（正文在审查材料里）。
    _evidence = {item.get("path"): item for item in (facts.get("delivery_evidence") or [])
                 if isinstance(item, dict)}
    if commit_paths and _evidence:
        lines.append("逐路径归属: 我改的 / 不确定 / 别人的（shared=另一在途任务也在交付）")
        for path in commit_paths:
            lines.append("  " + _evidence_line(path, _evidence.get(path) or {}))
    # 与另一在途任务相交的路径要出现在**人签摘要**里（2026-12-08 盲审 P1）：
    # 此前只在 facts 与提交后的结果里，人签时看不到"这次提交会把另一个会话未完成的工作一起提交"。
    # 面内"开工后才出现、且不是本任务写入"的路径若进了提交，必须在人签摘要里点名
    # （2026-12-08 盲审 F3：glob 触碰面会把另一个会话的在途文件一并提交）。
    _unattributed = [path for path in (facts.get("unattributed_new") or [])
                     if path in set(commit_paths)]
    if _unattributed:
        lines.append(f"⚠ 开工后才出现、未确认属本任务的路径也在提交里: {len(_unattributed)} 条"
                     "（glob 触碰面的常见后果；确认确属本任务再签，否则先 `task-attribute`/排除）")
        for item in _unattributed:
            lines.append(f"  未归属: {item}")
    # 面外新增但**不在**提交里的路径：最容易被误当成"已经交付"（例如顺手补的回归测试
    # 被自动发现命令跑绿）。它是事实，不阻断归档，但必须在人签摘要里可见。
    _offscope = [path for path in (facts.get("unattributed_new") or [])
                 if path not in set(commit_paths)]
    if _offscope:
        lines.append(f"面外新增、不会随本次提交: {len(_offscope)} 条"
                     "（若是本任务产物：先扩面或回 Plan，重跑 Check 后再归档；"
                     "否则按他人改动忽略/排除）")
        for item in _offscope:
            lines.append(f"  面外: {item}")
    _shared = facts.get("shared_paths") or []
    if _shared:
        lines.append(f"⚠ 与另一在途任务相交的路径: {len(_shared)} 条"
                     "（本次提交会整文件带入，可能包含对方尚未完成的工作；确认接手整文件再签）")
        for item in _shared:
            lines.append(f"  相交: {item}")
    for item in facts.get("shared_paths_detail") or []:
        if not isinstance(item, dict):
            continue
        lines.append(
            f"  整文件影响: {item.get('path')}（对方待交付任务: "
            + ", ".join(str(task) for task in item.get("other_task_pending") or [])
            + f"；本次提交包含: {item.get('included_in_commit')}；"
            + f"diff {item.get('diff_digest')}）")
    pre = facts.get("preexisting_in_scope") or []
    if pre:
        lines.append(f"开工前已存在的面内路径: {len(pre)} 条"
                     "（内容已变的默认进 commits，人的原改动会一并提交；内容未变的只作建议）")
        for path in pre:
            lines.append("  既有: " + _evidence_line(path, _evidence.get(path) or {}))
    vi = facts.get("verification_inputs") or {}
    for key, label in (("uncommitted", "已声明验证输入未提交"),
                       ("missing", "已声明验证输入缺失"),
                       ("not_committed", "验证输入不随本次提交")):
        values = vi.get(key) or []
        if values:
            lines.append(f"{label}: {len(values)} 条")
    # K6 第 2/5 类的第二份确认已退役（2026-12-13 人裁）：摘要不再有「K6 缺确认」一行——
    # 那份承诺不会发生（未覆盖路径由归档守卫报 WF_WIP_UNRESOLVED）。
    irr = facts.get("irreversible") or {}
    # 审查独立性提示（2026-12-08 人裁）：人数/同名只是提醒，不是门禁。
    advisory = facts.get("review_advisory") or irr.get("review_advisory") or {}
    if advisory:
        kinds = "、".join(str(item.get("kind")) for item in advisory.get("items") or [] if item.get("kind"))
        lines.append(f"审查独立性提示: {kinds or advisory.get('note')}")
    gates = facts.get("missing_gates") or []
    if gates:
        lines.append("归档前缺项: " + "、".join(str(item.get("id")) for item in gates))
    _evidence_gap = facts.get("evidence_unavailable") or []
    if _evidence_gap:
        lines.append(f"判定后报告不可核: {len(_evidence_gap)} 条"
                     "（verdict 仍按记录成立；只作事实，不阻断归档）")
        for item in _evidence_gap:
            lines.append(f"  不可核: 轮次 {item.get('round')} / {item.get('slot')}"
                         f"（{item.get('cause') or item.get('reason') or 'unavailable'}）")
    _shared_index = facts.get("shared_knowledge_index") or {}
    if _shared_index.get("tasks"):
        _ids = ", ".join(item.get("task") for item in _shared_index.get("tasks") or [])
        lines.append("共享知识索引: " + ", ".join(_shared_index.get("paths") or [])
                     + f" 同时被在途任务改过（{_ids}）"
                     "：这是整文件提交，会带上对方已写但未提交的条目——确认对方的规则文件也会"
                     "提交，或等对方先归档")
    if _shared_index.get("unreadable"):
        _bad = ", ".join(str(item.get("path") or item.get("task"))
                         for item in _shared_index.get("unreadable") or [])
        lines.append("共享知识索引: " + ", ".join(_shared_index.get("paths") or [])
                     + f" 有无法解析的旁系任务记录（{_bad}）"
                     "：无法判断是否存在并行写者；只作事实，不单独阻断归档。提交前核对实际索引 "
                     "diff 与引用规则文件是否会随本次提交入库")
    _shared_missing = facts.get("shared_missing_references") or []
    if _shared_missing:
        lines.append(f"共享结构文件引用了未随本次提交入库的规则文件: {len(_shared_missing)} 条")
        for item in _shared_missing:
            owner = item.get("owner_task")
            lines.append(
                f"  缺失: {item.get('structure')} -> {item.get('referenced')}"
                + (f"（所属任务 {owner}）" if owner else ""))
        lines.append(
            "  处置：各自交付时由 AI 按实际 diff 协调共享索引（移除对方在途规则的新增指针，"
            "拆分索引变更）；确需合提时先把规则纳入本任务交付范围并重跑 task-check，"
            "Check 实际覆盖后重新 `archive --draft`（同路径加 `--force`）生成覆盖该规则的 "
            "`finish.commit_contents` 并请人确认（归档决定只含 finish 条目，不再接受 commit 条目）")
    _evidence_pending = facts.get("unverifiable_evidence_pending") or []
    if _evidence_pending:
        lines.append(f"未判定轮的不可核证据: {len(_evidence_pending)} 条"
                     "（会阻断归档：找回原字节 / 重新判定 / 人按 review-accept-unknown 放行）")
        for item in _evidence_pending:
            lines.append(f"  待处置: 轮次 {item.get('round')} / {item.get('slot')}"
                         f"（{item.get('cause') or item.get('reason') or 'unavailable'}）")
    stale = facts.get("spec_stale") or []
    if stale:
        lines.append(f"已读但过期/extracted 的 spec: {len(stale)} 条")
    deferred = facts.get("deferred_suggestions") or []
    if deferred:
        lines.append(f"主会话未核实的非阻塞建议: {len(deferred)} 条")
    if facts.get("gate_error"):
        lines.append(f"门禁求值失败: {facts.get('gate_error')}")
    if facts.get("record_ignored"):
        lines.append(f"记录目录内被 gitignore 排除的文件: {len(facts.get('record_ignored'))} 个")
    return lines


def _archive_state(ctx, task):
    """归档快速路径的"提交窗口前后是否同一判定对象"（唯一实现）。

    三项都必须参与：记录侧判定身份（`check_identity`）、交付内容锚点（`check_anchor`），
    以及**批准绑定的实际 PRD**（`current_plan_version` 读工作树 PRD 重算）。前两项都取自
    记录/交付指纹，PRD 本身不在交付集里——只比前两项时，Git hook 在提交期间改了 PRD
    也会被判"未变"，快速路径就跳过了本应报 `WF_APPROVAL_MISSING` 的步骤面复核
    （2026-12-10 复核）。
    """
    return {
        "identity": check_identity(task),
        "anchor": current_check_anchor(ctx, task),
        "plan_version": current_plan_version(ctx.root, task),
    }


def _content_only_delta(before, after):
    """两个 `_archive_state` 快照是否**只**差在交付内容摘要上。

    R1 用：提交窗口里只有工作树字节变了（提交后的新编辑）时，记录身份、批准 PRD 与其余
    锚点输入都必须完全相同——只比 `content_digest` 是不够的，任何一项不同都要回退
    `final_gate`（fail-closed）。
    """
    if not isinstance(before, dict) or not isinstance(after, dict) or before == after:
        return False

    def _rest(state):
        anchor = state.get("anchor") or {}
        parts = dict(anchor.get("parts") or {})
        parts.pop("content_digest", None)
        return {"identity": state.get("identity"), "plan_version": state.get("plan_version"),
                "error": anchor.get("error"), "parts": parts}

    return _rest(before) == _rest(after)


def _archive_retry_command(task_id, *, decision_path=None, from_draft=None,
                           quote=None, source=None, include_check_logs=False):
    """可复制重试命令的唯一生成处（业务段未落地时必须保留决定/草稿材料）。"""
    import shlex

    parts = ["archive", "--task", str(task_id)]
    if from_draft:
        parts.extend(["--from-draft", str(from_draft)])
        if str(quote or "").strip():
            parts.extend(["--quote", str(quote)])
        if str(source or "").strip():
            parts.extend(["--source", str(source)])
    else:
        parts.extend(["--decision", str(decision_path or "<原决定文件>")])
    if include_check_logs:
        parts.append("--include-check-logs")
    return "`" + shlex.join(parts) + "`"


def cmd_archive(ctx, args):
    persisted = None      # 首归档路径没有续做分支，必须先初始化（否则引用未定义变量）
    from . import cli, gates, lock

    task_id = args.value("--task")
    decision_path = args.value("--decision")
    from_draft = args.value("--from-draft")
    quote = args.value("--quote")
    source = _human_source(args.value("--source"))
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "archive requires --task <id> --decision <path>"})
    if not args.flag("--draft"):
        _pending_spec_task = load_task(ctx.root, task_id)
        _pending_spec = spec_update_projection(_pending_spec_task)
        if _pending_spec is not None:
            raise TaskError(
                "WF_ACTION_INCOMPLETE",
                {"reason": "unfinished spec.update local recovery plan must be disposed before archive",
                 "pending_spec_update": _pending_spec,
                 "exits": [
                     "用原变更文件重入 `spec-update` 完成该局部计划，再重新 Check/归档",
                     "经人明确确认放弃任务时走 `task-abandon`（放弃会按人的处置处理未提交规范文件并清除局部计划）",
                 ]},
                next_="归档前先处置未完成的 spec-update 局部恢复计划")
    _initial_migration_block(ctx, load_task(ctx.root, task_id))
    if decision_path and from_draft:
        raise TaskError("WF_USAGE_INVALID", {"reason": "--decision 与 --from-draft 互斥"})
    if from_draft:
        quote = _quote_from_draft_or_arg(from_draft, quote)
    if args.flag("--draft"):
        # 草稿模式（2026-11-21）：只读、免决定；在 _load_decision/action 启动/取锁之前返回，
        # 不要求写权与绑定。由 pending_delivery_paths/commit_grant_paths 生成决定文件草稿
        # （archive_finish + commit_grant 骨架，每条含 DECISION_FIELDS 六键占位；
        # 草稿只有 finish 条目（commit 条目已退役）；finish 条目的 subject/reason 留占位——
        # 框架不替人写"已了解结果与未核实项"）。人把草稿写成决定文件即授权。
        if decision_path:
            raise TaskError("WF_USAGE_INVALID", {"reason": "--draft 与 --decision 互斥：草稿模式不消费决定文件"})
        draft = _archive_draft(ctx, task_id,
                               include_preexisting=args.flag("--include-preexisting"),
                               include_check_logs=args.flag("--include-check-logs"))
        from . import scope as _scope_mod

        _draft_task = load_task(ctx.root, task_id) or {"id": task_id}
        _classified = _scope_mod.classify_candidates(ctx.root, _draft_task)
        _draft_dir = task_dir(ctx.root, task_id)
        _draft_rel = (os.path.relpath(_draft_dir, str(ctx.root)).replace(os.sep, "/")
                      if _draft_dir else None)
        _record_ignored = ignored_record_paths(ctx.root, [_draft_rel]) if _draft_rel else []
        from . import cli as _cli_mod

        # 草稿阶段就把 before_archive 的必需缺项列出来：让人签之前看到"还差什么"，
        # 避免签完才发现 knowledge 未处置（盲走 M2）。
        _gate_problem = None
        try:
            _gate_findings = gates.evaluate(ctx, _draft_task, "before_archive")
            _missing_gates = [{"id": item["id"], "code": item.get("code"), "facts": item.get("facts")}
                              for item in _gate_findings if item.get("status") == "missing"]
        except Exception as exc:  # noqa: BLE001 — 预览失败不阻断草稿，但必须可见
            _missing_gates = None
            _gate_problem = f"{type(exc).__name__}: {exc}"
        # 步骤之外的归档阻断（未关闭 blocking、暂停/挂起、未完成动作等）也必须在人签前
        # 可见：gate 只承诺"该时点 required 步骤满足"，不等于现在一定可以归档。
        try:
            _nonstep_ok, _nonstep_code, _nonstep_facts = gates.final_gate_nonstep(
                ctx, _draft_task)
        except Exception as exc:  # noqa: BLE001 — 只读预览失败仍作事实可见
            _nonstep_ok = False
            _nonstep_code = "WF_HISTORY_UNRESOLVED"
            _nonstep_facts = {"reason": f"{type(exc).__name__}: {exc}"}
        if not _nonstep_ok and _nonstep_code:
            _nonstep_entry = {"id": f"final_gate_nonstep:{_nonstep_code}",
                              "code": _nonstep_code, "facts": _nonstep_facts}
            if _missing_gates is None:
                _missing_gates = [_nonstep_entry]
            elif not any(item.get("code") == _nonstep_code for item in _missing_gates):
                _missing_gates.append(_nonstep_entry)
        # 提交授权是本次要签的输入，不是“先补齐”的门禁缺项（`changes-persisted` 已从
        # required 步骤移出，作为归档提交后的后置核验）。
        from . import review as review_mod

        try:
            _draft_decided, _draft_pending = review_mod.split_unverifiable(ctx, _draft_task)
        except Exception as exc:      # noqa: BLE001 — 草稿是只读预览：读不出就报事实，不抛
            _draft_decided = [{"reason": "review evidence unreadable",
                               "detail": f"{type(exc).__name__}: {exc}"[:200]}]
            _draft_pending = []
        facts_payload = {"draft": draft["entries"],
                         # r5 盲审 #1：三个已算出的收工事实必须进人签前的可见面——
                         # `wf-finish`/`task-flow`/设计稿 §4.2 都承诺它们在草稿里，此前只算不投影。
                         "preexisting_in_scope": draft.get("preexisting_in_scope") or [],
                         "preexisting_included": bool(draft.get("preexisting_included")),
                         "preexisting_suggested_entry": draft.get("preexisting_suggested_entry"),
                         "preexisting_note": draft.get("preexisting_note"),
                         # 面外新增路径：Check 已作事实回显，收工摘要/人签面必须同源可见
                         # （2026-12-10 复核：只算不投影，摘要渲染器读不到）。
                         "unattributed_new": draft.get("unattributed_new") or [],
                         "unattributed_new_note": draft.get("unattributed_new_note"),
                         "touch_overlap": draft.get("touch_overlap") or {},
                         "shared_paths": draft.get("shared_paths") or [],
                         "shared_paths_detail": draft.get("shared_paths_detail") or [],
                         # R2：逐路径归属证据（算出来就必须投影出来，否则摘要读不到）。
                         "delivery_evidence": draft.get("delivery_evidence") or [],
                         # 共享知识结构文件（索引/两份 checklist）也被别的在途任务改过：只作事实。
                         "shared_knowledge_index": draft.get("shared_knowledge_index") or {},
                         "shared_missing_references": draft.get("shared_missing_references") or [],
                         # R4：判定后报告不可核只作事实（判定时的可读要求不变）；
                         # 未判定轮次的不可核证据会阻断归档，必须在人签前面就看见。
                         "evidence_unavailable": _draft_decided,
                         "unverifiable_evidence_pending": _draft_pending,
                         "spec_stale": draft.get("spec_stale") or [],
                         **({"pending_spec_update": draft["pending_spec_update"]}
                            if draft.get("pending_spec_update") else {}),
                         "deferred_suggestions": draft.get("deferred_suggestions") or [],
                         # 未提交的验证输入：本次绿的证据可能不随交付提交，签字前必须可见。
                         "verification_inputs": draft.get("verification_inputs") or {},
                         "verification_inputs_note": draft.get("verification_inputs_note"),
                         "missing_gates": _missing_gates,
                         # 2026-11-30 盲审 F1：记录目录内被 ignore 的文件不随记录提交，
                         # 但必须在人签前可见（机制稿“报告需处理，而非强制暂存”）。
                         "record_ignored": _record_ignored,
                         # 2026-11-30 盲审 3：求值失败不能投影成“没有缺项”
                         "gate_error": _gate_problem,
                         "note": "草稿只读；本次未写入任何记录",
                         # P1-1（九轮）：草稿同样给不可逆确认投影——缺 record 的在写决定前就要看到
                         # 预览必须按**本份草稿**的提交授权判 K6：已按精确路径授权提交的
                         # 规则文件/删除不再提示补 authorize record，否则"预览可收工、签完才被拒"。
                         "irreversible": _cli_mod._irreversible_projection(
                             ctx.root, _draft_task)}
        facts_payload["summary"] = archive_draft_summary(_draft_task, facts_payload)
        out = args.value("--out")
        written = None
        if out:
            written = write_draft_checked(ctx, task_id, out, draft["entries"],
                                          force=args.flag("--force"))
            facts_payload["path"] = written
            facts_payload["written"] = written
        if from_draft:
            # `--from-draft <刚展示的草稿>`：人确认的就是那份文件，**原样复用**为决定，
            # 不再按当前工作区重算（否则人看过 A、入口授权 B）。
            return _archive_with_shown_draft(
                ctx, task_id, from_draft, quote, source,
                include_check_logs=args.flag("--include-check-logs"))
        log_flag = " --include-check-logs" if args.flag("--include-check-logs") else ""
        next_ = (f"草稿已写到 {written}；人确认后，再以 "
                 f"`archive --task {task_id} --from-draft {written} --quote <原话> --source human:<来源>{log_flag}` "
                 f"正式归档" if written else
                 "草稿只打印不落盘；人确认后把内容写成决定文件，再以 --decision 正式归档；"
                 "要直接落盘用 --out <路径>")
        if _record_ignored:
            _forced = bool(args.flag("--include-check-logs"))
            next_ += ("；记录目录内有 " + str(len(_record_ignored)) + " 个文件被 gitignore 排除："
                      + ("**最后一轮 Check 日志将随记录提交（已给 --include-check-logs）**；"
                         if _forced else
                         "**最后一轮 Check 日志不会入库**（默认由托管忽略段排除，只记摘要；"
                         "要强制纳入加 `--include-check-logs`）；")
                      + "更早轮次按 log_digest 可核、原文不入库")
        if draft.get("pending_spec_update"):
            next_ += ("；存在未完成的 `spec-update` 局部恢复计划：先按原变更文件重入 "
                      "`spec-update` 完成，或经人明确确认后走 `task-abandon` 放弃任务；"
                      "正式归档前必须先处置该计划")
        if _gate_problem:
            next_ += "；门禁求值失败（草稿不能据此认为无缺项）：" + _gate_problem[:300]
        elif _missing_gates:
            next_ += ("；before_archive 仍有缺项：" +
                      "、".join(item["id"] for item in _missing_gates[:5]) + "（先补齐再签）")
        # K6 第 2/5 类的"缺确认"已退役（2026-12-13 人裁）：草稿的 next 不再提示补
        # `authorize record choice=delete`；规则文件的 repo_rules 确认也已彻底退役。
        if facts_payload["preexisting_in_scope"]:
            if facts_payload["preexisting_included"]:
                next_ += ("；开工前已存在的面内未提交路径见 preexisting_in_scope，"
                          "已随本次预览纳入确认集合")
            else:
                next_ += ("；开工前已存在的面内未提交路径见 preexisting_in_scope，默认**未**纳入本次确认集合，"
                          "归档不因此阻断；若接手，加 --include-preexisting 重新出草稿（同路径加 --force）"
                          "并请人确认新集合")
        if facts_payload["shared_paths"]:
            next_ += ("；另一个在途任务也把同一路径列为待交付（touch_overlap/shared_paths）："
                      "shared_paths_detail 列出每条路径的对方任务、diff 摘要与是否随本次提交；"
                      "本次确认会整文件带入，确认接手后再签，否则先与对方/人协调实际归属，"
                      "再重新 --draft（同路径加 --force）请人确认新集合；"
                      "草稿里没有可编辑的路径条目（集合已随预览固定）")
        if (facts_payload["shared_knowledge_index"] or {}).get("unreadable"):
            next_ += ("；共享知识结构文件存在无法解析的旁系任务记录（见 "
                      "shared_knowledge_index.unreadable）：只作事实，不单独阻断归档；提交前核对"
                      "实际索引 diff 与引用规则文件是否入库（发现真实缺项才阻断）")
        if facts_payload.get("shared_missing_references"):
            next_ += ("；共享结构文件引用了未随本次提交入库的规则文件（见 "
                      "shared_missing_references）：各自交付时由 AI 按实际 diff 协调共享索引、"
                      "移除对方在途规则的新增指针；确需合提时先纳入本任务交付范围并重跑 "
                      "task-check，Check 覆盖后重新 `archive --draft`（同路径加 `--force`）"
                      "生成覆盖该规则的新确认集合并请人确认（归档决定不再接受 commit 条目）")
        if facts_payload["spec_stale"]:
            next_ += "；已读但过期/extracted 的 spec 见 spec_stale（收工前逐条看影响）"
        if (facts_payload["verification_inputs"] or {}).get("missing"):
            next_ += ("；已声明的验证输入不在工作树（verification_inputs.missing）：验证可能已回退"
                      "默认样本或跳过用例——先确认这次绿覆盖了哪些验收，再决定补回输入、改验证或如实说明")
        if (facts_payload["verification_inputs"] or {}).get("not_committed"):
            next_ += ("；已声明的验证输入中，不随本次提交的见 verification_inputs.not_committed"
                      "（从提交检出后相关验证可能失败）：确属本任务交付就把路径纳入批准触碰面与 "
                      "新 `commit_contents`（重新 `archive --draft`，同路径加 `--force`）；"
                      "不接手也可归档，但别声称交付提交可复现该绿。未声明的输入"
                      "（导入模块、被忽略 fixture）不在覆盖面内——空列表不是「可独立复现」的证明")
        if facts_payload["deferred_suggestions"]:
            next_ += ("；主会话复核未核实的非阻塞建议见 deferred_suggestions（逐条决定是否接受为遗留）")
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": draft["title"]},
            position_=codes.position(scope="task", task_id=task_id),
            next_=next_,
            facts=facts_payload)
    # 已终态对象的重入不需要决定文件：授权（finish/放弃决定）已经在记录里，续做只是
    # 补记录组提交。新会话可能只拿到任务 id、拿不到原决定路径（0.0.76 复现的 F05）。
    _existing = None
    _unreadable = None
    try:
        _existing = load_task(ctx.root, task_id)
    except records.RecordInvalid as exc:
        # 记录读不出来不是"少给了决定文件"：按启动校验⑤的同一码报告，给诊断入口，
        # 不把损坏记录当作可续做对象（0.0.78 复现的 H01 反例面）。
        _unreadable = str(exc)
    if _unreadable:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "task record is unreadable", "task": task_id,
                         "detail": _unreadable,
                         "exits": ["按 `wf inspect` 的治理问题核对记录原文与 Git 锚点",
                                   "用 `wf repair` 预览修复方案；不要把它当作可续做对象"]})
    if not (isinstance(_existing, dict) and _existing.get("status") == "archived"):
        _archive_replace_owner = _unlanded_replace_info(_existing)
        if _archive_replace_owner is not None:
            _archive_resume_cmd = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "task is in an unlanded task.replace intent; finish the replacement instead of archiving",
                "blocking_source_task": task_id,
                "successor": _archive_replace_owner["successor"],
                "exits": [_archive_resume_cmd],
            }, next_=_archive_resume_cmd)
        _guard_replace_successor_progress(ctx, task_id, task=_existing)
    _archived_resume = isinstance(_existing, dict) and _existing.get("status") == "archived"
    _resume_landed_record = False
    if not decision_path and not from_draft and not _archived_resume:
        if isinstance(_existing, dict) and _pending_operation_matches(_existing, "task.archive"):
            _pending_plan = _task_commit_plan(_existing) or {}
            _landing = _plan_landed_since_head_detail(
                ctx.root, _pending_plan, "business", task_id, task=_existing)
            _state = _landing.get("state")
            if _state == "violating":
                _raise_plan_landing_violation(ctx, _landing, task_id, "task.archive")
            if _state == "unknown":
                _raise_plan_landing_unknown(ctx.root, _pending_plan, task_id, "task.archive")
            if _state == "landed":
                _resume_landed_record = True
            else:
                raise TaskError("WF_USAGE_INVALID", {
                    "reason": "archive requires a decision while the business commit has not landed",
                    "task": task_id, "stage": "business",
                    "required_materials": [
                        "原归档决定文件：`--decision <原决定文件>`",
                        "或原草稿：`--from-draft <原草稿> --quote <人的原话> --source human:<来源>`",
                    ],
                    "exits": [
                        f"带原归档决定重入 `archive --task {task_id} --decision <原决定文件>`",
                        f"或以原草稿重入 `archive --task {task_id} --from-draft <原草稿> --quote <人的原话> --source human:<来源>`",
                        "原决定/草稿已丢失且 Check 与内容未变：用 `archive --task <id> --draft` 重新展示并请人确认新决定",
                    ],
                }, next_=(f"业务提交尚未落地：带原归档决定重入 `archive --task {task_id} --decision <原决定文件>`，"
                          f"或 `--from-draft <原草稿> --quote <原话> --source human:<来源>`；"
                          "不能只凭任务 id 恢复"))
        else:
            raise TaskError("WF_USAGE_INVALID", {"reason": "archive requires --task <id> --decision <path> 或 --from-draft <草稿>"})
    if _archived_resume and _existing.get("terminal") == "abnormal":
        # 放弃（异常归档）的记录组只能由原操作续做：`archive` 按 finish 决定工作，走到
        # 这里只会给出 "finish decision required" 的死路（0.0.76 复现的 F04）。
        _settlement = settlement_facts(ctx.root, _existing)
        _resume = _settlement.get("resume") or {"command": f"task-abandon --task {task_id}"}
        raise TaskError("WF_BINDING_MISMATCH", {
            "reason": "task was archived abnormally (abandon); archive cannot resume it",
            "terminal": "abnormal", "task": task_id,
            "record_pending": _settlement.get("pending_record"),
            "record": _settlement.get("record"),
            "exits": [f"重入原操作 `{_resume['command']}` 续做记录组提交"
                      "（授权与逐项处置都在记录里，不需要重新决定）",
                      "`archive` 只续做正常归档（它按 finish 决定工作）；放弃不走这里"]},
            next_=f"这是异常归档（放弃）：用 `{_resume['command']}` 续做，不要用 archive")
    if _resume_landed_record:
        _persisted_finish = _existing.get("finish_decision") if isinstance(_existing, dict) else None
        if not isinstance(_persisted_finish, dict):
            raise TaskError("WF_APPROVAL_MISSING", {
                "reason": "recorded finish decision is missing; cannot resume record-only completion",
                "task": task_id,
                "exits": ["带原归档决定重入 `archive --task <id> --decision <原决定文件>`",
                          "或用 `archive --task <id> --draft` 重新确认新决定"],
            }, next_="持久化记录里没有 finish 决定：带原归档决定或重新草稿确认后重入")
        decisions = [_persisted_finish] + [
            item for item in (_existing.get("commit_grants") or []) if isinstance(item, dict)]
    else:
        decisions = (cli._decisions_from_draft(from_draft, quote, task_id, source=source)
                     if from_draft else (cli._load_decision(decision_path)
                                         if decision_path else []))
    finish = [item for item in decisions if decisions_mod.accepts("archive_finish", item.get("choice"))]
    grants = [item for item in decisions if decisions_mod.accepts("commit_grant", item.get("choice"))]
    if not finish and not _archived_resume:
        raise TaskError("WF_RECORD_INVALID", {"reason": "finish decision required",
                                                 "exits": ["先跑 task-check 得到 pass（phase=finish）",
                                                           "在 --decision 文件里写 choice=finish 的收工决定",
                                                           "归档入口按 `wf help archive` 的输入形状重试"],
                                                 "choices": [item.get("choice") for item in decisions]})
    # The finish decision must belong to this task. A decision file from A passed to
    # `archive --task B` would otherwise authorize B's commit paths when they overlap.
    for item in finish:
        declared_task = item.get("task")
        if declared_task is not None and str(declared_task) != str(task_id):
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "finish decision is explicitly bound to another task",
                             "task": task_id, "decision_task": declared_task,
                             "subject": item.get("subject"),
                             "exits": ["为当前任务重出 `archive --draft` 决定文件"]},
                            next_="核对决定文件属于当前任务；不要用另一个任务的草稿")
        if not decisions_mod.decision_binds_task(item, task_id):
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "finish decision does not bind this task through its structured `task`",
                             "task": task_id, "decision_task": item.get("task"),
                             "subject": item.get("subject"),
                             "exits": ["为当前任务重出 `archive --draft` 决定文件（里面的 task 已预填）",
                                       "`subject` 只是人读线索；不要用另一个任务的收工决定"]},
                            next_="决定的 `task` 缺失或不属于当前任务：用当前任务的 --draft 重出决定")
    # 外部决定（--decision/--from-draft）不再接受 `choice=commit` 条目：提交集合已由
    # finish.commit_contents 完整承载，多一条通道只会让人以为可以选路/收窄/扩大。
    # 记录续做（`_resume_landed_record`/`_archived_resume`）回放的是内部保存的授权，不在此列。
    if grants and (from_draft or decision_path):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "archive decisions no longer accept choice=commit entries; "
                      "the confirmed set is finish.commit_contents",
            "task": task_id,
            "entry_paths": sorted({path for grant in grants
                                   for path in _subject_paths(grant.get("subject"))}),
            "confirmed_paths": sorted(finish_commit_contents(task_id, finish) or {}),
            "index_untouched": True,
            "exits": ["用 `archive --draft` 重新生成决定：只含 finish 条目，提交集合已预填",
                      "`commit` 条目不能选择/缩小/扩大本次提交；要改集合先处置归属，"
                      "再重新 --draft（同路径加 --force）并请人确认"],
        }, next_="归档决定不再接受 commit 条目：用 `archive --draft` 重出并确认；本次未提交任何内容")
    # 人确认的提交集合（含内容身份）：`archive --draft` 生成，正式入口只消费与核对。
    declared_contents = finish_commit_contents(task_id, finish)
    write_scope(ctx, task_id, resume=("task.archive",))
    archive_overlap = {}
    archive_lock = lock.acquire(ctx.root, holder_hint="archive", scopes=[f"task:{task_id}"])
    try:
        path = task_dir(ctx.root, task_id)
        if path is None:
            raise TaskError("WF_RECORD_INVALID", {"missing_task": task_id})
        task = records.load_json(os.path.join(path, "task.json"))
        if task is None:
            # 同一事实同一码：任务不存在 → WF_TARGET_MISSING（不写成"目标占用"）。
            raise TaskError("WF_TARGET_MISSING", {"reason": "task not found", "task": task_id})
        _recheck_instance_state(ctx, task_id, allow_archived=True, stage="archive.lock")
        _archive_failure = _task_has_proven_commit_failure(task, root=ctx.root)
        if task.get("status") != "archived" and _archive_failure is not None:
            _code = ("WF_COMMIT_NOT_AUTHORIZED" if _archive_failure.get("extra")
                     else "WF_PERSISTENCE_FAILED")
            raise TaskError(_code, dict(
                _archive_failure, commit_failure=_archive_failure,
                stage=_archive_failure.get("stage") or "archive.business",
                violation=True, proven_violation=True,
                evidence="persisted_commit_failure",
                exits=["按 `inspect` 只读核对该任务记录与已证明的不合规提交",
                       "由人合法处置（git revert/重置或恢复原字节）后重新核实；"
                       "不因重入或干净克隆把它重新认定为成功、不自动改写历史"]))
        if task.get("status") == "archived":
            # 终态已落：只补记录组。唯一实现在 `resume_archived_record_group`
            # （`archive`、`task-abandon` 与 `run terminate` 共用同一份），
            # 记录不可核实时不猜完成、也不重复提交。
            outcome, archive_lock = resume_archived_record_group(
                ctx, task_id, archive_lock)
            _fresh = load_task(ctx.root, task_id)
            if isinstance(_fresh, dict):
                task = _fresh
            record_rel = outcome.get("record")
            if outcome.get("blocked"):
                _blocked = outcome.get("blocked_facts") or {}
                _needs_inspect = "inspect" in json.dumps(_blocked, ensure_ascii=False)
                return codes.result(
                    outcome["blocked"], facts=_blocked,
                    next_=("按 `inspect` 只读核对记录组内容与 Git 锚点后重入；"
                           "不提交变化后或未授权的内容" if _needs_inspect else
                           "按出口修正授权/确认后重入；不提交未授权或未确认的路径"))
            if outcome.get("unverifiable"):
                raise TaskError("WF_HISTORY_UNRESOLVED", {
                    "reason": "archive record cannot be verified", "task": task_id,
                    "record": record_rel, "detail": outcome.get("reason"),
                    "exits": ["按 `inspect` 的治理问题核对归档目录与历史下界",
                              "不要重复提交：记录不在 HEAD、工作树也没有差异，"
                              "提交不能证明它曾经存在"]})
            persisted = outcome.get("persisted_facts") or {
                "persisted": outcome.get("persisted"), "record": record_rel,
                "resumed_commit": bool(outcome.get("resumed"))}
            code = "WF_OK" if outcome.get("persisted") else "WF_PERSISTENCE_FAILED"
            _resumed_ignored = list(outcome.get("ignored") or [])
            _resumed_next = (_archive_next(ctx, task)
                             if outcome.get("persisted")
                             else "按可达提交查证结果交人核对（不重复归档）")
            _persisted_prov = (persisted or {}).get("provenance")
            if _persisted_prov == "insufficient":
                _resumed_next += ("；记录来源证据不足（浅历史边界或历史整合）：只读 `inspect` "
                                  "核对当前内容与历史边界，不要据此 revert、重置或改写已完成记录")
            elif (persisted or {}).get("resolved_violation"):
                _resumed_next += "；历史上已证明的提交偏离已由人合法处置并经当前内容核实"
            if _resumed_ignored:
                _resumed_next += ("；记录目录内有 " + str(len(_resumed_ignored)) +
                                  " 个文件被 gitignore 排除，未随记录提交")
            return codes.result(
                code,
                object={"id": task_id, "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id,
                                         action_id=(task.get("action") or {}).get("id"),
                                         action_state=(task.get("action") or {}).get("state")),
                next_=_resumed_next,
                facts={"archive_persisted": persisted, "terminal": task.get("terminal"),
                       "record_ignored": _resumed_ignored,
                       "verification_inputs": _verification_inputs_receipt(ctx, task),
                       # vendor_dirty 消费点（2026-11-21 批C）：归档收尾同样可见，人确认归属后不阻断
                       "vendor_dirty": (scope.classify_candidates(ctx.root, task, receipts=task_receipts(ctx.root))
                                        .get("buckets", {}).get("v", [])),
                       # W2-7：vendor 归属确认记录（kind=框架改动）随终态可见，纯事实投影
                       "vendor_judgments": [entry for entry in (task.get("judgments") or [])
                                            if isinstance(entry, dict) and entry.get("kind") == "框架改动"],
                       # ⑥：归档强制回显当前生效的放行清单（人裁接受的风险必须跟着终态可见）
                       "unknown_acceptances": review_acceptance_echo(task)},
            )
        _record, holder = action_holder(ctx)
        if task.get("status") != "in_progress" or task.get("phase") != "finish":
            raise TaskError("WF_ACTION_INCOMPLETE", {"reason": "normal archive requires finish phase",
                                                     "status": task.get("status"), "phase": task.get("phase")})
        if not grants and not _resume_landed_record and not _archived_resume:
            # 授权面只有两个来源：人确认的提交集合，或原操作固定计划里的路径（续做）。
            # **不从当前工作树推导**——没有前两者时留空，由下面"缺确认集合"分支拒绝。
            _plan_now = _task_commit_plan(task)
            if declared_contents is not None:
                _auto_grant_paths = sorted(declared_contents)
            elif _plan_now is not None and _pending_operation_matches(task, "task.archive"):
                _auto_grant_paths = list(
                    ((_plan_now.get("segments") or {}).get("business") or {}).get("paths") or [])
            else:
                _auto_grant_paths = []
            if _auto_grant_paths:
                grants = _mechanism_commit_grants(
                    "task.archive", task_id, _auto_grant_paths, ctx.root)
        task["commit_grants"] = grants
        task["finish_decision"] = finish[0]
        destination = _archive_destination(ctx.root, task)
        if os.path.exists(destination):
            raise TaskError("WF_TARGET_COLLISION", {"destination": os.path.relpath(destination, str(ctx.root))})
        from . import check as check_mod
        from . import review as review_mod
        target_record_rel = os.path.relpath(destination, str(ctx.root)).replace(os.sep, "/")
        old_rel_plan = os.path.relpath(path, str(ctx.root)).replace(os.sep, "/")
        if from_draft:
            # `--from-draft` 每次都会给生成的 Decision 填当前 `at`；同一份草稿 + 同一句
            # 人的原话仍是同一操作，不能因时间戳变化被误当成"新决定"。
            normalized_decisions = [
                {key: value for key, value in item.items() if key != "at"}
                if isinstance(item, dict) else item
                for item in decisions]
            draft_digest = None
            try:
                draft_digest = records.plain_digest(
                    records.load_json(cli.resolve_input_path(from_draft)))
            except Exception:      # noqa: BLE001 — 读不出草稿时仍按已解析决定比较
                draft_digest = None
            decision_digest = _operation_decision_digest(
                normalized_decisions,
                {"task": task_id, "archive": target_record_rel,
                 "from_draft": True, "quote": quote, "source": source,
                 "draft_digest": draft_digest})
        else:
            decision_digest = _operation_decision_digest(
                decisions, {"task": task_id, "archive": target_record_rel})
        existing_plan = _task_commit_plan(task)
        same_operation = _pending_operation_matches(task, "task.archive")
        if existing_plan is not None and not same_operation:
            _landing_detail = _plan_irreversible_landing_detail(
                ctx.root, existing_plan, task_id, task=task)
            _landing = _landing_detail["state"]
            if _landing == "violating":
                _raise_plan_landing_violation(ctx, _landing_detail, task_id, "task.archive")
            if _landing == "unknown":
                _raise_plan_landing_unknown(ctx.root, existing_plan, task_id,
                                            existing_plan.get("operation") or "task.archive")
            if _landing == "landed":
                raise TaskError("WF_ACTION_INCOMPLETE", {
                    "reason": "another unfinished operation already landed its commit",
                    "task": task_id, "operation": existing_plan.get("operation"),
                    "head": actions.head_of(ctx.root),
                    "exits": ["先重入原操作完成剩余记录段，不要用新操作覆盖已落地的授权",
                              "按 `status --task` 核对未完成操作"],
                }, next_="先完成已落地的原操作剩余步骤")
        if (same_operation and not _resume_landed_record
                and (existing_plan.get("authorization") or {}).get(
                    "decision_digest") != decision_digest):
            # 同上：只看原操作是否已产生不可逆副作用，不因无关提交前移 HEAD 拒绝新决定。
            _landing_detail = _plan_irreversible_landing_detail(
                ctx.root, existing_plan, task_id, task=task)
            _landing = _landing_detail["state"]
            if _landing == "violating":
                _raise_plan_landing_violation(ctx, _landing_detail, task_id, "task.archive")
            if _landing == "unknown":
                _raise_plan_landing_unknown(ctx.root, existing_plan, task_id, "task.archive")
            if _landing == "not_landed":
                same_operation = False
            else:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "a different decision arrived after this archive operation started",
                    "task": task_id, "operation": "task.archive",
                    "head": actions.head_of(ctx.root),
                    "exits": ["用原决定与已固定内容续做，或由人核对已落地提交后处置"],
                }, next_="同一归档操作已固定原内容；恢复原字节重入或用新决定重新发起")
        # 先识别原操作与业务落地阶段：纯记录续做只核原决定、已落地业务提交和固定记录组；
        # 当前待提交路径、授权覆盖与 Finish 验证就绪只用于还要执行的业务段。
        _business_landed_pre = False
        fixed_business = {}
        commit_paths = []
        _declared_ready_ids = None
        _already_committed = []
        if same_operation:
            fixed_business = (existing_plan.get("segments") or {}).get("business") or {}
            commit_paths = list(fixed_business.get("paths") or commit_paths)
            _business_detail = _plan_landed_since_head_detail(
                ctx.root, existing_plan, "business", task_id, task=task)
            _business_state = _business_detail["state"]
            if _business_state == "violating":
                _raise_plan_landing_violation(ctx, _business_detail, task_id, "task.archive")
            if _business_state == "unknown":
                _raise_plan_landing_unknown(ctx.root, existing_plan, task_id, "task.archive")
            _business_landed_pre = _business_state == "landed"
        if not _business_landed_pre:
            unresolved = check_mod.resolve_verifications(ctx, task, "finish")
            if unresolved:
                raise TaskError("WF_VERIFICATION_UNREADY",
                                check_mod.verification_unready_facts(
                                    {"consume_at": "finish", "unresolved": unresolved}))
        inputs = {"task": task_id, "archive": os.path.relpath(destination, str(ctx.root)).replace(os.sep, "/")}
        action = _pending_operation_action(task, "task.archive") or {}
        grant_paths = [path for grant in grants for path in _subject_paths(grant.get("subject"))]
        if _business_landed_pre:
            commit_paths = list(fixed_business.get("paths") or commit_paths)
        else:
            if declared_contents is None and not same_operation:
                # 新归档决定必须携带人确认的提交集合（`archive --draft` 生成，含空集合）。
                # 没有它就只能按执行时工作树推导提交范围——那正是要消除的第二套授权语义。
                raise TaskError("WF_PREVIEW_STALE", {
                    "reason": "finish decision is missing the confirmed commit set (commit_contents)",
                    "task": task_id,
                    "index_untouched": True,
                    "exits": ["用 `archive --draft` 重新生成决定文件（commit_contents 由入口预填）",
                              "不要手写或删除 commit_contents：它是人预览时确认的提交集合",
                              "业务段未落地且要续做原决定时，用原草稿/原决定文件重入"],
                }, next_="finish 决定缺人确认的提交集合：用 `archive --draft --out <文件>` 重新展示并确认"
                         "（同路径重出加 `--force`）；本次未提交任何内容")
            if declared_contents is not None and not same_operation:
                # 人确认的集合是唯一提交面：先核它仍是人看到的那份，再逐路径给出结论。
                _confirmed = _archive_confirmation(
                    task, declared_contents,
                    include_check_logs=args.flag("--include-check-logs"))
                if (_confirmed is None
                        or finish[0].get("object_digest") != _confirmed):
                    raise TaskError("WF_PREVIEW_STALE", {
                        "reason": "archive decision does not match the current Check and commit content",
                        "task": task_id, "paths": sorted(declared_contents),
                        "decision_object_digest": finish[0].get("object_digest"),
                        "current_object_digest": _confirmed,
                        "index_untouched": True,
                        "exits": ["用 `archive --task <id> --draft --out <文件>` 重新展示当前内容与提交路径",
                                  "恢复预览时的那份原字节后重入（同一决定只提交同一份内容）"],
                    }, next_="预览确认的提交集合与当前内容不一致：用 `archive --draft` 重新展示当前内容"
                          f"（`archive --task {task_id} --draft --out <文件>`；同路径重出加 `--force`），"
                          "由人确认后再归档；本次未提交任何内容")
                _resolution = resolve_declared_delivery(ctx.root, declared_contents)
                _raise_unresolved_delivery(
                    "task.archive", task_id, _resolution,
                    f"archive --task {task_id} --draft")
                pending_at_commit = pending_delivery_paths(ctx, task)
                _preexisting_now = set(preexisting_unchanged_paths(
                    ctx, task, pending_at_commit))
                unconfirmed = [item for item in pending_at_commit
                               if item not in declared_contents
                               and item not in _preexisting_now]
                if unconfirmed:
                    raise TaskError("WF_PREVIEW_STALE", {
                        "reason": "pending delivery paths appeared after the preview",
                        "task": task_id, "paths": sorted(unconfirmed),
                        "confirmed_paths": sorted(declared_contents),
                        "index_untouched": True,
                        "exits": ["重新运行 `archive --draft`，让人确认这批新路径的去向",
                                  "不得把预览之后新出现的路径顺手纳入本次提交"],
                    }, next_="预览之后交付面出现了未确认的路径：用 `archive --draft --out <文件>` 重新预览"
                             "（同路径重出加 `--force`）并确认后再归档；本次未提交任何内容")
                commit_paths = sorted(item["path"] for item in _resolution
                                      if item["state"] == "ready")
                _declared_ready_ids = {item["path"]: item["current"]
                                       for item in _resolution
                                       if item["state"] == "ready"}
                _already_committed = [item["path"] for item in _resolution
                                      if item["state"] == "already_committed"]
            elif same_operation:
                # 续做：提交范围与内容身份已固定在原操作计划里（`expected_ids`），
                # 不再按当前工作树重新推导；内容偏离由下面的 `_require_expected_delivery` 拦。
                _declared_ready_ids = None
                _already_committed = []
        # 开工前已存在的面内路径只作事实：默认不纳入提交，也不阻断归档；要接手由草稿
        # `--include-preexisting` 显式纳入（2026-12-06 第三批收敛）。
        # 并行会话同工作树：重叠只作事实，不阻断归档。提交入口仍只提交本任务
        # 待交付集合；归属判断由 AI/人按事实处理（2026-12-06 收敛）。
        # 共享知识结构文件（索引/checklist）只按实际新增指针与本次提交内容核对真实缺项；
        # 旁系任务记录损坏只作 unreadable 事实，不单独阻断当前任务（设计稿 §4.2）。
        # 业务段已落地、只剩记录段时不再用当前工作树里的共享结构文件重判业务缺项。
        # 缺失引用可由调用方纳入交付面并重新出草稿（新 commit_contents 覆盖）一起提交；否则给出拆分/等对方处置。
        if not _business_landed_pre:
            _shared_missing, _check_paths = _archive_shared_references(ctx, task, commit_paths)
            if _shared_missing:
                _authorized_missing = []
                _unverified_missing = []
                for item in _shared_missing:
                    ref = item.get("referenced")
                    if not ref or ref not in _check_paths:
                        _unverified_missing.append(item)
                    elif (not same_operation and os.path.isfile(join(ctx.root, ref))
                            and _covered_by_grants(
                                ref, grant_paths, ctx.root,
                                candidates=sorted(set(commit_paths) | {ref}))):
                        _authorized_missing.append(ref)
                if _authorized_missing:
                    commit_paths = sorted(set(commit_paths) | set(_authorized_missing))
                    _shared_missing = shared_structure_missing_references(
                        ctx, commit_paths, task_id)
                if _unverified_missing:
                    action = actions.fail(
                        dict(task.get("action") or {}),
                        "shared knowledge structure: missing rules outside current Check content domain")
                    task["action"] = action
                    save_task(ctx.root, path, task)
                    exits = [
                        "确需合交付：先把缺失规则纳入本任务批准触碰面/交付范围并重跑 task-check，"
                        "使 Check 内容域实际覆盖后，重新 `archive --draft`（同路径加 `--force`）"
                        "生成覆盖该规则的新确认集合并请人确认",
                        "各自交付：由 AI 按实际 diff 协调共享索引，移除对方在途规则的新增指针"
                        "（拆分索引变更）后重试",
                    ]
                    if same_operation:
                        exits.append("旧计划已固定提交清单：用包含缺失规则的新决定重跑并先重跑 Check")
                    raise TaskError("WF_CHECK_FAILED", {
                        "reason": "missing shared references are not covered by the current Check content domain",
                        "missing_shared_references": _unverified_missing,
                        "shared_knowledge_index": shared_knowledge_index(ctx, task_id, commit_paths),
                        "exits": exits,
                        "stage": "archive.business",
                    }, next_="缺失规则未进入本任务实际核验范围：先扩面/纳入交付并重跑 task-check，或拆分共享索引后重试")
            if _shared_missing:
                action = actions.fail(dict(task.get("action") or {}),
                                      "shared knowledge structure: referenced files missing from commit")
                task["action"] = action
                save_task(ctx.root, path, task)
                exits = [
                    "确认一起提交：重新 `archive --draft`（同路径加 `--force`）生成覆盖该规则的"
                    "新确认集合并请人确认（归档决定不再接受 commit 条目）",
                    "不一起提交：让所属任务先提交/归档该规则，或从共享结构文件移除新增指针（拆分索引变更）后重跑",
                ]
                if same_operation:
                    exits.append("旧计划已固定提交清单：用包含缺失规则的新决定重跑（原业务段未落地时可替换计划）")
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "shared knowledge structure files reference files that will not be committed",
                    "missing_shared_references": _shared_missing,
                    "shared_knowledge_index": shared_knowledge_index(ctx, task_id, commit_paths),
                    "exits": exits,
                    "stage": "archive.business",
                }, next_="共享结构文件引用的规则文件未随本次提交入库：按 facts.exits 选择显式一起提交或拆分索引后重跑 archive")
            overlap, shared = archive_overlap_shared(ctx, task_id, task, commit_paths)
            archive_overlap = {"touch_overlap": overlap, "shared_paths": shared}
            _shared_index_fact = shared_knowledge_index(ctx, task_id, commit_paths)
            violation = _commit_scope_violation(ctx, task, path, grant_paths, commit_paths)
            if violation:
                code_, facts_ = violation
                action = actions.fail(dict(task.get("action") or {}), f"archive commit scope: {code_}")
                task["action"] = action
                save_task(ctx.root, path, task)
                raise TaskError(code_, facts_)
        # R1：交付内容摘要**在预检之前**取。这样"预检 → 状态快照 → 提交"整段窗口都被覆盖：
        # 预检之后（含预检与状态快照之间）任何人改过交付路径，`_commit_paths` 的提交前核对
        # 都会看到工作树与这份摘要不符而拒绝；窗口内改动不再只靠状态比对兜底。
        if same_operation:
            fixed_business = (existing_plan.get("segments") or {}).get("business") or {}
            fixed_record = (existing_plan.get("segments") or {}).get("record") or {}
            expected_ids = dict(fixed_business.get("expected_ids") or {})
            fixed_record_files = dict(fixed_record.get("files") or {})
            log_files = dict(fixed_record.get("logs") or {})
            plan = existing_plan
            action = _pending_operation_action(task, "task.archive") or (
                task.get("action") if isinstance(task.get("action"), dict) else {})
            force_record_paths = None
            _business_detail = _plan_landed_since_head_detail(
                ctx.root, plan, "business", task_id, task=task)
            _business_state = _business_detail["state"]
            if _business_state == "violating":
                _raise_plan_landing_violation(ctx, _business_detail, task_id, "task.archive")
            if _business_state == "unknown":
                _raise_plan_landing_unknown(ctx.root, plan, task_id, "task.archive")
            business_landed = _business_state == "landed"
            if not business_landed:
                # 业务段尚未落地时，失败历史不赋予旧决定额外授权：当前 Check 锚点与固定
                # 业务内容必须仍等于原决定确认的对象；输入变化后重检会使旧决定过期。
                _current_confirmation = _archive_confirmation(
                    task, expected_ids,
                    include_check_logs=args.flag("--include-check-logs"))
                if not finish or finish[0].get("object_digest") != _current_confirmation:
                    raise TaskError("WF_PREVIEW_STALE", {
                        "reason": "archive decision does not match the current Check and commit content",
                        "task": task_id, "paths": commit_paths,
                        "decision_object_digest": (finish[0].get("object_digest")
                                                   if finish else None),
                        "current_object_digest": _current_confirmation,
                    }, next_=("当前 Check 或提交内容已变化：用 `archive --task <id> --draft --out <文件>` "
                              "重新展示当前内容与提交路径，再由人确认新决定"))
                # 先核固定内容身份（同一决定只消费首次固定的字节），再重新观察动态有效性：
                # 内容已偏离时明确报告持久化失败；内容未变而 Check/审查/批准/必需产物/
                # 验证输入变化时由动态门禁拒绝。
                _outputs = required_output_precheck(ctx, task)
                if not _outputs["ok"]:
                    action = actions.fail(dict(action or {}),
                                          f"archive precheck: {_outputs['code']}")
                    task["action"] = action
                    save_task(ctx.root, path, task)
                    raise TaskError(_outputs["code"], _outputs["facts"])
                if commit_paths:
                    try:
                        _require_expected_delivery(ctx.root, commit_paths, expected_ids)
                    except TaskError as _exc:
                        raise _commit_stage_failure(
                            _exc, stage="archive.business", task_id=task_id,
                            retry=(f"恢复首次固定时核过的那份原字节后重入 "
                                   f"{_archive_retry_command(task_id, decision_path=decision_path, from_draft=from_draft, quote=quote, source=source, include_check_logs=args.flag('--include-check-logs'))}；"
                                   f"若内容确实要变，由人给出覆盖新内容的新决定")) from _exc
                _consume_archive_review_recovery(ctx, path, task)
                precheck = archive_precheck(ctx, task)
                if not precheck["ok"]:
                    action = actions.fail(dict(action or {}), f"archive precheck: {precheck['code']}")
                    task["action"] = action
                    save_task(ctx.root, path, task)
                    raise TaskError(precheck["code"], precheck["facts"])
                if isinstance(fixed_record_files, dict):
                    _ok_early, _early_facts = _verify_fixed_record_files(
                        ctx.root, path, fixed_record_files, task_id=task_id)
                    if not _ok_early:
                        action = actions.fail(dict(action or {}), "archive record files changed")
                        task["action"] = action
                        save_task(ctx.root, path, task)
                        _early_facts = dict(_early_facts, stage="archive.record")
                        _early_facts.setdefault("exits", [])
                        _early_facts["exits"] = [
                            "固定记录集合不会默默扩大：恢复首次核过的原字节后重入 "
                            + _archive_retry_command(
                                task_id, decision_path=decision_path, from_draft=from_draft,
                                quote=quote, source=source,
                                include_check_logs=args.flag("--include-check-logs")),
                            "若确认当前记录内容变化（例如显式强制的 check-logs 成员变化）："
                            f"重新运行 `archive --task {task_id} --draft --out <新草稿>`，"
                            "由人确认后以 `--from-draft <新草稿> --quote <原话> --source human:<来源>` 归档",
                        ]
                        raise TaskError("WF_RECORD_INVALID",
                                        _early_facts,
                                        next_=("记录目录在首次固定后发生变化（固定记录集合不会默默扩大）："
                                               "恢复原字节后重入，或重新 `archive --draft` 确认新决定"))
        else:
            expected_ids = (_declared_ready_ids if _declared_ready_ids is not None
                            else (delivery_blob_ids(ctx.root, commit_paths)
                                  if commit_paths else {}))
            precheck = archive_precheck(ctx, task)
            if not precheck["ok"]:
                raise TaskError(precheck["code"], precheck["facts"])
            confirmation = _archive_confirmation(
                task,
                declared_contents if declared_contents is not None else expected_ids,
                include_check_logs=args.flag("--include-check-logs"))
            if confirmation is None or finish[0].get("object_digest") != confirmation:
                raise TaskError("WF_PREVIEW_STALE", {
                    "reason": "archive decision does not match the current Check and commit content",
                    "task": task_id, "paths": commit_paths,
                }, next_="用 `archive --draft --out <文件>` 重新展示当前内容和提交路径，再由人确认")
            # 按原约定观察已恢复报告，再复核归档条件。
            if _consume_archive_review_recovery(ctx, path, task):
                precheck = archive_precheck(ctx, task)
                if not precheck["ok"]:
                    raise TaskError(precheck["code"], precheck["facts"])
            task, action = _start_task_action(
                ctx, path, task, "task.archive", holder, inputs,
                ["preflight", "commit_business", "final_gate", "write_terminal", "move", "persist", "verify"])
            # `--include-check-logs` 的合法日志必须在任何状态写入/业务提交之前确定：被 Check
            # 记录引用却缺失/无摘要/内容变化的日志不能被当成最后一轮日志，也不能拖到已写终态
            # 或移动目录之后才发现。固定清单在业务提交前固化进操作计划并随记录持久化。
            try:
                force_record_paths = (_last_check_log_paths(ctx.root, target_record_rel, task)
                                      if args.flag("--include-check-logs") else None)
                fixed_record_files, log_files = _fixed_record_files_from_plan(
                    ctx.root, old_rel_plan, task,
                    include_check_logs=bool(args.flag("--include-check-logs")))
            except TaskError:
                action = actions.fail(dict(task.get("action") or {}), "archive check log evidence")
                task["action"] = action
                save_task(ctx.root, path, task)
                raise
            if isinstance(fixed_record_files, dict):
                _ok_early, _early_facts = _verify_fixed_record_files(
                    ctx.root, path, fixed_record_files, task_id=task_id)
                if not _ok_early:
                    action = actions.fail(dict(task.get("action") or {}), "archive record files changed")
                    task["action"] = action
                    save_task(ctx.root, path, task)
                    raise TaskError("WF_RECORD_INVALID",
                                    dict(_early_facts, stage="archive.record"))
            plan = {
                "schema": 1,
                "operation": "task.archive",
                "action_id": (task.get("action") or {}).get("id"),
                "authorization": {
                    "decision_digest": decision_digest,
                    "grants": sorted(set(grant_paths)),
                },
                "head_before": actions.head_of(ctx.root),
                "segments": {
                    "business": {"paths": list(commit_paths),
                                 "expected_ids": dict(expected_ids),
                                 "deletions": []},
                    "record": {"files": dict(fixed_record_files),
                               "logs": dict(log_files),
                               "deletions": _tracked_under(ctx.root, old_rel_plan)},
                },
            }
            action = dict(action)
            action["state"] = "applying"
            _set_pending_operation(task, "task.archive", action, plan)
            task["action"] = action
            task = save_task(ctx.root, path, task)
            business_landed = False
        # re-read action after save (for same_operation, keep task's persisted action)
        if same_operation:
            action = dict(action or {})
            if action.get("state") != "applying":
                action["state"] = "applying"
            task["action"] = action
        elif action.get("state") != "applying":
            action = dict(action, state="applying")
            task["action"] = action
        # 2026-12-10：提交后不再整组重跑 `evaluate`。提交前记下判定身份与内容锚点，
        # 提交后比对：未变则只核"提交事实 + nonstep（评审/知识/终态）"；任何不等
        # 回退到原 `final_gate`（fail-closed），覆盖 hook/签名改内容或并行写记录。
        state_before = _archive_state(ctx, task)
        chain_head = _chain_trailer(task)
        # 业务提交可能含 git hook/签名，长于记录写：释放项目锁，交给 git 自己的索引锁。
        archive_lock.release()
        try:
            if business_landed:
                # 业务副作用已经真实落地：只补剩余记录段，不重复业务提交，也不因
                # 提交后的工作树编辑重新要求业务执行资格。
                business_commit = {
                    "committed": True, "already_clean": True,
                    "paths": sorted(expected_ids), "committed_now": [],
                    "satisfied": sorted(expected_ids), "head": actions.head_of(ctx.root),
                }
            else:
                business_commit = _commit_paths(ctx.root, commit_paths,
                                                f"wf: complete {task_id}\n\nwf-task: {task_id}{chain_head}",
                                                expected_ids=expected_ids) if commit_paths else {
                    "committed": False, "reason": "no grant paths"}
        except TaskError as exc:
            archive_lock = lock.acquire(ctx.root, holder_hint="archive-record", scopes=[f"task:{task_id}"])
            _facts = dict(getattr(exc, "facts", None) or {})
            if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                    and _facts.get("commit")):
                _save_task_commit_failure(ctx, task_id, path, "archive.business",
                                          "task.archive", exc)
                task = records.load_json(os.path.join(path, "task.json"))
                raise _commit_stage_failure(
                    exc, stage="archive.business", task_id=task_id,
                    retry=("已证明的提交偏离留在历史上：按 facts 核对 commit/extra、实际 HEAD 与 "
                           "Index，由人合法处置并重新核实；不自动制造补偿提交，不重放旧决定")) from exc
            if exc.code not in ("WF_PERSISTENCE_FAILED", "WF_COMMIT_NOT_AUTHORIZED"):
                raise
            raise _commit_stage_failure(
                exc, stage="archive.business", task_id=task_id,
                retry=(f"业务段未落地、终态未写入：恢复首次固定时核过的那份原字节后重入 "
                       f"{_archive_retry_command(task_id, decision_path=decision_path, from_draft=from_draft, quote=quote, source=source, include_check_logs=args.flag('--include-check-logs'))}"
                       f"（提交按精确路径幂等，"
                       f"不会重复）；若内容确实要变，由人给出覆盖新内容的新决定并重跑 Check")) from exc
        archive_lock = lock.acquire(ctx.root, holder_hint="archive-record", scopes=[f"task:{task_id}"])
        task = records.load_json(os.path.join(path, "task.json"))
        # 业务提交在锁外执行；回锁后重核实例暂停/终态/游标（已提交的事实保留，
        # 暂停时停在记录待补状态，恢复后由 `archive --task <id>` 续做）。
        _recheck_instance_state(ctx, task_id, stage="archive.commit")
        if (task.get("action") or {}).get("id") != (action or {}).get("id"):
            task["action"] = action
        task["commit_grants"] = grants
        task["finish_decision"] = finish[0]
        if isinstance(fixed_record_files, dict):
            _ok_fixed, _fixed_facts = _verify_fixed_record_files(
                ctx.root, path, fixed_record_files, task_id=task_id)
            if not _ok_fixed:
                raise TaskError("WF_RECORD_INVALID",
                                dict(_fixed_facts, stage="archive.record"))
        state_after = _archive_state(ctx, task)
        committed_paths = sorted({str(item) for item in (business_commit or {}).get("paths") or []})
        post_edits = post_commit_edits(ctx.root, committed_paths,
                                       commit=(business_commit or {}).get("head"))
        # 提交窗口里只有**已提交交付路径**的工作树内容变了：提交本身已按暂存区摘要核过
        # （R1），这类差异只可能是提交之后的新编辑 → 作事实，不重跑整组门禁。其余任何
        # 不等（记录身份/PRD/外部提交/其他内容路径）仍回退 `final_gate`（fail-closed）。
        explained = bool(post_edits) and _content_only_delta(state_before, state_after)
        if state_after == state_before or explained:
            # 同一判据一次命令只权威求值一遍：提交窗口没改内容时，步骤面结论仍成立。
            # `changes-persisted` 已从 required 步骤移出，作为**归档提交后**的后置核验：
            # 仍待交付、却不在本次提交里的路径即持久化失败（不是"下一步再做"）。
            persisted_ok, _persisted_code, persisted_facts = changes_persisted_fact(
                ctx, task, business_commit,
                expected_paths=sorted(expected_ids))
            persisted_facts = dict(persisted_facts, post_commit_edits=post_edits)
            ok, code, facts = ((True, None, {}) if persisted_ok
                               else (False, "WF_PERSISTENCE_FAILED",
                                     dict(persisted_facts,
                                          reason="commit did not persist the pending delivery paths")))
            if ok:
                ok, code, facts = gates.final_gate_nonstep(
                    ctx, task, ignore_action_id=(task.get("action") or {}).get("id"))
        else:
            ok, code, facts = gates.final_gate(
                ctx, task, ignore_action_id=(task.get("action") or {}).get("id"))
        if not ok:
            action = actions.fail(dict(task["action"]), f"final gate: {code}")
            task["action"] = action
            save_task(ctx.root, path, task)
            raise TaskError(code, facts)
        task = records.load_json(os.path.join(path, "task.json"))
        plan = _task_commit_plan(task) or plan
        _clear_pending_operation(task)
        action = dict(task["action"])
        action["state"] = "persist_pending"
        task["action"] = action
        task["write_mark"] = {"action_id": action.get("id")}
        task["terminal"] = "normal"
        task["status"] = "archived"
        task["archived_at"] = records.now_str()
        old_rel = os.path.relpath(path, str(ctx.root)).replace(os.sep, "/")
        future_rel = target_record_rel
        fixed_record_files = dict(fixed_record_files or {})
        tracked_old = list((plan.get("segments") or {}).get("record", {}).get("deletions")
                           or _tracked_under(ctx.root, old_rel))
        task["moved_from"] = old_rel
        task["record_commit_token"] = "wfrec-" + uuid.uuid4().hex
        task["record_commit_parent"] = actions.head_of(ctx.root)
        task["record_commit_paths"] = sorted(
            {f"{future_rel}/task.json"}
            | {f"{future_rel}/{relative}" for relative in fixed_record_files}
            | set(tracked_old))
        # 2026-12-05 盲审（r54 P3）：动作必须在**记录组提交之前**结案——否则要么
        # 提交进库的是 persist_pending（下一对象被轮换守卫挡住），要么提交后再补写
        # 让刚提交的记录永远处于未提交状态（工作区随任务数线性变脏）。
        task["action"] = actions.complete(dict(task["action"]), summary="task.archive")
        task["paused"] = False
        task["suspended"] = False
        task = save_task(ctx.root, path, task)
        if fixed_record_files is not None:
            if bind_fixed_record_identity(ctx.root, path, fixed_record_files) is None:
                _ok_bind, _facts_bind = _verify_fixed_record_files(
                    ctx.root, path, fixed_record_files, task_id=task_id)
                raise TaskError("WF_RECORD_INVALID",
                                dict(_facts_bind, stage="archive.record"))
            task = records.load_json(os.path.join(path, "task.json"))
            moved = _move_task(ctx.root, path, destination, task)
            task = save_task(ctx.root, moved, task)
            record_rel = os.path.relpath(moved, str(ctx.root)).replace(os.sep, "/")
        else:
            moved = _move_task(ctx.root, path, destination, task)
            save_task(ctx.root, moved, task)
            record_rel = os.path.relpath(moved, str(ctx.root)).replace(os.sep, "/")
            bind_record_identity(ctx.root, moved, force_paths=force_record_paths)
            task = records.load_json(os.path.join(moved, "task.json"))
        # 记录段要连**旧位置的删除**一起提交（否则 `D .wf/tasks/<旧任务目录>/*` 留在工作树里），
        # 但只能提交 HEAD 里**确实存在**的旧路径：首次归档的任务目录从未入库，
        # 把它当 pathspec 会让 `git add` 直接失败（"did not match any file(s) known to git"）。
        commit_paths = [record_rel] + _tracked_under(ctx.root, old_rel)
        move_source = (_moved_from(ctx.root, old_rel) or task.get("moved_from"))
        # 记录组提交的固定文件清单与内容身份：目录授权只覆盖此刻的这一份内容，
        # 提交期间新增/改写/删除的文件都会在提交前或提交树核对时被拦下。
        record_expected = record_group_commit_ids(
            ctx.root, record_rel, old_rel=move_source, force_paths=force_record_paths)
        commit_force_paths = _fixed_group_force_paths(record_rel, record_expected)
        record_message = f"wf: archive {task_id}\n\nwf-task: {task_id}{chain_head}"
        if task.get("record_commit_token"):
            record_message += f"\nwf-record-token: {task['record_commit_token']}"
        # 记录组提交同样是 git 子进程；释放项目锁，避免 hook/签名拖住其他会话。
        archive_lock.release()
        try:
            commit_result = _commit_paths(ctx.root, commit_paths,
                                          record_message,
                                          moved_from=move_source,
                                          force_paths=commit_force_paths,
                                          expected_ids=record_expected)
        except TaskError as exc:
            archive_lock = lock.acquire(ctx.root, holder_hint="archive-record", scopes=[f"task:{task_id}"])
            _facts = dict(getattr(exc, "facts", None) or {})
            if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                    and _facts.get("commit")):
                _save_task_commit_failure(ctx, task_id, moved, "archive.record",
                                          "task.archive", exc, committed=business_commit)
                extra_facts = _persist_task_failure_fact_commit(
                    ctx.root, record_rel, task_id, "task.archive", exc)
                _facts.update(extra_facts)
                wrapped = _commit_stage_failure(
                    exc, stage="archive.record", task_id=task_id,
                    committed=business_commit,
                    retry=("已证明的提交偏离留在历史上：按 facts 核对两笔提交/偏离路径、实际 HEAD 与 "
                           "Index，由人合法处置并重新核实；不递归制造补偿提交"))
                wrapped.facts.update(extra_facts)
                raise wrapped from exc
            if exc.code not in ("WF_PERSISTENCE_FAILED", "WF_COMMIT_NOT_AUTHORIZED"):
                raise
            raise _commit_stage_failure(
                exc, stage="archive.record", task_id=task_id, committed=business_commit,
                retry=(f"业务段已落地、对象已归档：先 `wf status --task {task_id}` 核对可达提交，"
                       f"恢复固定记录内容后重入 `archive --task {task_id}` 续做记录组提交"
                       f"（只补记录段，不重复业务提交）")) from exc
        commit_result["business_commit"] = business_commit
        # 首归档路径同样要能回答"是否已持久化"：以记录组提交本身为下界做可达提交查证
        persisted = archive_persisted(ctx.root, task,
                                      lower_override=_parent_of(ctx.root, commit_result.get("head")))
        # R1：提交之后工作树里又出现的改动只作事实。此前这里按 `uncommitted_paths` 里的
        # 实际提交路径直接判 `WF_PERSISTENCE_FAILED`——提交已然落地，后续编辑（hook 改写、
        # 并行会话）被误报成"没持久化"。持久化判据已由 `changes_persisted_fact` 按实际
        # 提交的 blob 给出；这里只把差异投影成人可见的事实。
        post_edits = post_commit_edits(ctx.root, committed_paths,
                                       commit=(business_commit or {}).get("head"))
        reassessment = _reassess_empty_set(ctx)
    finally:
        archive_lock.release()
    _final_ignored = ignored_record_paths(ctx.root, [record_rel])
    _final_next = _archive_next(ctx, task)
    if (archive_overlap or {}).get("shared_paths"):
        _final_next += ("；另一个在途任务的批准触碰面与本次交付集相交（"
                        + ", ".join((archive_overlap.get("shared_paths") or [])[:3])
                        + "）：提交前确认这些改动属本任务，不要静默把对方改动算作本任务交付")
    if _final_ignored:
        _forced = bool(args.flag("--include-check-logs"))
        _final_next += ("；记录目录内有 " + str(len(_final_ignored)) + " 个文件被 gitignore 排除（"
                        + ("**最后一轮 Check 日志已强制入库**；"
                           if _forced else
                           "**最后一轮 Check 日志未入库**（未给 `--include-check-logs`，默认托管忽略段排除）；")
                        + "更早轮次按 log_digest 可核，原文不入库；确需全量保留时由人取消忽略或另行授权提交）")
    if persisted.get("persisted"):
        _final_code = "WF_OK"
        _final_action_state = "done"
    else:
        _persisted_state = persisted.get("state")
        if _persisted_state == "violation":
            _final_code = ("WF_COMMIT_NOT_AUTHORIZED" if persisted.get("extra")
                           else "WF_PERSISTENCE_FAILED")
            _final_next = ("归档记录提交后仍存在已证明的不合规提交：按 `inspect` 只读核对"
                           "实际 HEAD/Index 与偏离路径，由人合法处置后重新核实；不自动改写历史")
        elif _persisted_state == "unverifiable":
            _final_code = "WF_HISTORY_UNRESOLVED"
            _final_next = ("归档记录提交后无法核实（" + str(persisted.get("reason") or "unknown")
                           + "）：按 `inspect` 核对归档目录与历史下界；不要重复提交，"
                             "也不要把对象当作已持久化")
        else:
            _final_code = "WF_PERSISTENCE_FAILED"
            _final_next = (f"记录组提交后仍未闭合（{persisted.get('reason') or 'record pending'}）："
                           f"先 `wf status --task {task_id}` 核对记录身份与工作树，"
                           "恢复固定记录内容后重入 `archive --task <id>` 续做记录组提交"
                           "（不重复业务提交）")
        _final_action_state = "persist_pending"
    return codes.result(
        _final_code,
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase="finish", task_id=task_id,
                                 action_id=task["action"]["id"],
                                 action_state=_final_action_state),
        next_=_final_next,
        facts={"terminal": "normal", "archived_at": task["archived_at"], "moved_to": record_rel,
               "touch_overlap": (archive_overlap or {}).get("touch_overlap") or {},
               "overlap_shared_paths": (archive_overlap or {}).get("shared_paths") or [],
               "record_ignored": _final_ignored,
               # R1：提交后又被改动的已提交路径（只作事实；持久化已按提交 blob 判定）
               "post_commit_edits": post_edits,
               # R4：判定后报告不可核（只作事实；未判定轮次的不可核证据在预检就已阻断）
               "evidence_unavailable": review_mod.split_unverifiable(ctx, task)[0],
               # 共享知识结构文件的并行写者（索引整文件提交会带上对方尚未提交的条目）
               "shared_knowledge_index": shared_knowledge_index(ctx, task_id, grant_paths),
               "commit": commit_result, "reassessment": reassessment,
               # 预览确认集合里已由另一个合法操作落地的路径：不重复提交，也如实报告。
               "confirmed_contents": (sorted(declared_contents)
                                      if declared_contents is not None else None),
               "already_committed": sorted(_already_committed),
               # 归档后"是否已持久化"要能被外部核对（续做路径会带 resumed_commit）：
               # 只给 stages 不够，调用方（含独立进程重入）无法判断终态是否落库。
               "archive_persisted": dict(persisted or {"available": False},
                                          resumed_commit=bool((persisted or {}).get("resumed_commit"))),
               # 验证输入缺口（I07）：首次成功、--from-draft/--decision 与重入/记录恢复
               # 都按同一声明面与真实提交给出 uncommitted/not_committed/missing；
               # 读取失败报 unavailable，不折成空集合。
               "verification_inputs": _verification_inputs_receipt(ctx, task),
               # K7：三段逐段回报（运行态按设计不入库，只报告它被排除）
               "stages": [
                   {"stage": "business", "paths": sorted(set(grant_paths)),
                    "result": business_commit,
                    "recovery": "业务段失败：按可达提交查证后重入；不改终态、不重复提交"},
                   {"stage": "record", "paths": [record_rel], "result": commit_result,
                    "recovery": "记录段失败：归档记录保持 persist_pending，按可达提交查证后重入"},
                   {"stage": "runtime", "paths": [],
                    "result": {"committed": False, "reason": "运行态按 S10 不入库（gitignore 托管段）"},
                    "recovery": "无需恢复：运行态可丢弃重建"},
               ],
               # ⑥：归档强制回显当前生效的放行清单
               "unknown_acceptances": review_acceptance_echo(task)},
    )


def _inspection_hint(ctx):
    """status 的本地巡检提示；复用 inspect 的正常归档计数规则。"""
    try:
        tasks, unreadable = _task_record_view(ctx.root)
        normal, abnormal, incomplete = _archive_inventory(ctx.root, tasks)
        incomplete.extend(item for item in unreadable
                          if item["path"].startswith(".wf/tasks/archive/"))
        inspection = _inspection_summary(ctx.root, (normal, abnormal, incomplete))
    except (OSError, records.RecordInvalid):
        return {"due": None, "reason": "archive scan failed"}
    facts = {"archived": inspection.get("normal_archived"),
             "abnormal": inspection.get("abnormal_archived"),
             "every": inspection.get("every_tasks")}
    if inspection.get("problem"):
        facts["problem"] = inspection.get("problem")
    if inspection.get("due") is None:
        facts["due"] = None
        facts["reason"] = "normal-archive count or inspection_every_tasks is unknown; no conclusion"
        return facts
    facts["due"] = bool(inspection.get("due"))
    if facts["due"]:
        facts["next"] = "用 `wf inspect` 只读核对工作区分类与冲突后继续"
    return facts

def _reassess_empty_set(ctx):
    """挂起复评的触发面：报告挂起集合，**不阻断**已成立的归档/启动（第十六/十七轮复审）。

    分两档（设计稿 §5.4「关键非法组合」）：
    - 合法挂起（有返工集合）→ `waiting`，由任一有该任务 id 的会话 `task-reassess` 清挂起；
    - 残留/非法挂起（`suspended` 但返工集合为空）→ `unknown`，`task-reassess` 永远无法成功，
      出口是 `task-abandon` 或 `wf repair`（不能与合法挂起共用一条 waiting）。
    迭代记录本身按"读不出≠没有"处理：任何记录不可解析只记 `unreadable` 事实，不抛——
    否则归档会在终态+提交之后抛错、写权不释放。
    """
    try:
        records = list(iter_tasks(ctx.root))
    except Exception as exc:      # 兄弟记录损坏：只报告未知，不让归档/启动在收尾处炸
        return {"suspended_tasks": [], "unknown": [], "waiting": False, "reassessed": [],
                "unreadable": str(exc), "note": "挂起集合不可读；按未知报告，不阻断调用方"}
    found, waiting, unknowns, conditions = [], [], [], {}
    for _path, task in records:
        if not task.get("suspended"):
            continue
        identifier = task.get("id")
        found.append({"id": identifier, "phase": task.get("phase")})
        try:
            items = reassess_problems(ctx.root, task)
        except Exception:
            items = None
        conditions[identifier] = items
        if items is None:
            unknowns.append({"id": identifier, "reason": "reassessment conditions unreadable",
                             "exits": ["task-abandon", "wf repair"]})
            continue
        if any(not item.get("ok") for item in items):
            blocked = [item.get("condition") for item in items if not item.get("ok")]
            if "rework_set_non_empty" in blocked:
                unknowns.append({"id": identifier, "reason": "suspended without rework set",
                                 "unmet": blocked, "exits": ["task-abandon", "wf repair"]})
                continue
            waiting.append({"id": identifier, "unmet": blocked})
        else:
            waiting.append({"id": identifier, "unmet": []})
    return {"suspended_tasks": found, "waiting_tasks": waiting, "unknown": unknowns,
            "conditions": conditions, "reassessed": [],
            "waiting": bool(waiting),
            "note": ("存在挂起任务：任何会话都可 `task-reassess --task <id>` 清挂起（写权已退役；本入口只报告事实）"
                     if waiting else "无待复评的挂起任务")}


def _reenter_check_from_finish(ctx, path, task, action, operation):
    """Finish→Check 受控迁移（机制稿 §2.2「Finish 中变更 → 回 check」）。

    作为父动作内部的一步：保留旧检查结果并登记失效事实，不伪造新的 Check 成功回执。
    """
    if task.get("phase") != "finish":
        return task, False
    check = task.get("check")
    if isinstance(check, dict) and check.get("id"):
        check = dict(check)
        check["invalidated"] = {"at": records.now_str(),
                                "by": operation,
                                "action_id": (action or {}).get("id"),
                                "reason": "对象/规范变化使旧结果失效（回 check）"}
        task["check"] = check
    task["phase"] = "check"
    task["updated_at"] = records.now_str()
    save_task(ctx.root, path, task)
    return task, True


# --------------------------------------------------------------------------
# 命令：baseline-apply / spec-update
# --------------------------------------------------------------------------


def _spec_rule_frontmatter_problems(relative, content):
    """spec 规则文件的 frontmatter 问题（preview 与 apply 共用同一判据）。

    2026-12-03 盲走：preview 只算摘要不校验，apply 才拒——人先按摘要批准，再被拒，
    批准作废、还要重新 preview/批准。预览必须拒绝与 apply 相同的非法条目。
    """
    from . import spec as spec_mod

    return spec_mod.rule_content_problems(relative, content)


def _project_config_content_problems(relative, content):
    """基线应用预览/应用共用的项目配置内容校验；warning 不阻断，结构/字段错误阻断。"""
    if relative != config.PROJECT_CONFIG_REL:
        return []
    try:
        raw = records.loads(content)
    except records.RecordInvalid as exc:
        return [{"reason": f"project config is not valid JSON: {exc}", "path": relative}]
    _config, problems = config.validate_config_data(raw)
    return [item for item in problems if item.get("level") != "warning"]


def _baseline_governance_problems(relative, content):
    if relative != ".wf/baseline.md":
        return []
    block, problems = scope.parse_governance_text(content)
    if block is None or problems:
        return [{"reason": item, "path": relative}
                for item in (problems or ["governance block unavailable"])]
    return []


def _baseline_apply_content_problems(relative, content):
    problems = _spec_rule_frontmatter_problems(relative, content)
    config_problems = _project_config_content_problems(relative, content)
    governance_problems = _baseline_governance_problems(relative, content)
    return list(problems or []) + list(config_problems or []) + list(governance_problems or [])


def cmd_baseline_apply(ctx, args):
    from . import lock

    task_id = args.value("--task")
    proposal_path = args.value("--proposal")
    files_arg = args.value("--files")
    files_from = args.value("--files-from")
    decision_path = args.value("--decision")
    if files_arg and files_from:
        raise TaskError("WF_USAGE_INVALID", {"reason": "baseline-apply accepts --files or --files-from, not both"})
    if files_from:
        from . import cli as cli_mod
        list_path = files_from if os.path.isabs(files_from) else join(ctx.root, files_from)
        try:
            with open(list_path, "r", encoding="utf-8") as handle:
                files_arg = [line.strip() for line in handle.read().splitlines() if line.strip()]
        except OSError as exc:
            raise TaskError("WF_PATH_INVALID", {"reason": f"file list unreadable: {exc}", "path": files_from})
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "baseline-apply requires --task <id>"})
    if proposal_path:
        if args.flag("--preview"):
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "--preview does not consume --proposal",
                "exits": ["预览用 --files/--files-from；--proposal 只用于已批准提案的应用"]})
        proposal = records.load_json(proposal_path)
        _approval = proposal.get("approval") or proposal.get("decision") if isinstance(proposal, dict) else None
        if not isinstance(_approval, dict):
            raise TaskError("WF_RECORD_INVALID", {"reason": "proposal requires approval object"})
        from . import cli as cli_mod
        try:
            _approval = cli_mod._validate_decisions([_approval], require_human=True)[0]
        except cli_mod.CliError as exc:
            raise TaskError(exc.code, exc.facts)
        if _approval.get("choice") not in APPROVE_CHOICES:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "proposal approval is not an approval",
                             "choice": _approval.get("choice"), "accepted": list(APPROVE_CHOICES)})
        decisions = [_approval]
    else:
        # 2026-11-07：提案是机械结构（哪些文件、什么内容、前像是什么），不该由人/模型手写。
        # 给出 `--files <a,b,c> --decision <人的批准文件>` 即可，由入口读工作树生成提案。
        preview_only = args.flag("--preview")
        if not files_arg or (not decision_path and not preview_only):
            raise TaskError("WF_PATH_INVALID",
                            {"reason": "baseline-apply needs --proposal <json>, or --files <a,b,c> --decision <approve.json>",
                             "hint": "wf.py help baseline-apply 看结构"},
                            next_="用 --files + --decision 让入口生成提案（推荐），或提供既有格式的 --proposal")
        # 只读批准骨架（2026-12-01 盲审 P1）：`object_digest` 等客观字段由入口预填转录——
        # 人不再手工誊写 71 字符摘要（对照设计稿 §1.2「入口生成的时间、路径、摘要等
        # 客观字段即为转录」，与 task-approve --draft 的 expected_prd_digest 同型）。
        # 落位：并进既有 `--preview` 的 facts.draft（不新增旗标/入口）；
        # 摘要与 preview/应用侧同一算法（entries 含 before/content，project-config 走
        # 同一 finalize——draft 与 preview 同批计算，内容变了两边同时失效，须重出）。
        approval = None
        if decision_path:
            from . import cli as cli_mod

            decisions = cli_mod._load_decision(decision_path)
            approvals = [item for item in decisions if item.get("choice") in APPROVE_CHOICES]
            if not approvals:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "decision file has no approval entry",
                                 "choices": [item.get("choice") for item in decisions]})
            approval = approvals[0]
        if isinstance(files_arg, list):
            wanted = [item for item in files_arg if item]
        else:
            from . import cli as cli_mod
            wanted = cli_mod._files_arg_entries(str(files_arg))
        if not wanted:
            raise TaskError("WF_USAGE_INVALID", {"reason": "--files is empty"})
        entries = []
        for relative in wanted:
            absolute = join(ctx.root, relative)
            if not os.path.isfile(absolute):
                raise TaskError("WF_PATH_INVALID", {"reason": "file missing in worktree", "path": relative})
            with open(absolute, "r", encoding="utf-8") as handle:
                content = handle.read()
            # 模板占位不是知识：原样把发行模板写进基线/规则会让"已建立基线"成为空壳，
            # 后续任务的范围与验收全部落空（终审 P3-4）。应用入口就拒，不等人批准后才发现。
            # 2026-12-05 盲审（r56 P4）：模板登记了两种占位（行级 `{{WF_REQUIRED:...}}` 与
            # 值级 `__WF_REQUIRED__`），这里只扫行级 → 治理块里 `"decided_at": "__WF_REQUIRED__"`
            # 能一路通过 baseline-apply 与 Check，空壳基线照样“已建立”。
            markers = [line.strip() for line in content.splitlines()
                       if "{{WF_REQUIRED:" in line or "__WF_REQUIRED__" in line]
            if markers:
                raise TaskError("WF_TEMPLATE_INCOMPLETE",
                                {"reason": "file still carries template placeholders",
                                 "path": relative, "markers": markers[:5],
                                 "exits": ["把人要的内容写进文件、删掉 {{WF_REQUIRED:...}} 与 \"__WF_REQUIRED__\" 占位后重跑"]})
            # 前像＝当前工作树内容（应用前的真实状态），用来发现"生成后文件又被改过"
            before = "sha256:" + records.sha256_hex(content.encode("utf-8"))
            _content_problems = _baseline_apply_content_problems(relative, content)
            if _content_problems:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "baseline proposal contains invalid file content",
                                 "path": relative, "problems": _content_problems,
                                 "exits": ["按 problems 修正文件内容（spec frontmatter 或项目配置类型/结构）后重新 --preview",
                                           "不要先批准一份会被 apply 拒绝的提案"]},
                                next_="先修被拒文件内容，再重新预览/批准 baseline-apply")
            entries.append({"path": relative, "before": before, "content": content})
        proposal = {"files": entries}
        if approval is not None:
            # 批准引用完整保留（含结构化 task）：正式应用要同时核对对象归属与内容摘要，
            # 不能在转录时把任务绑定丢掉。
            proposal["approval"] = dict(approval)
        # 批准必须绑定到**提案内容**：人先看 --preview 给的结构摘要并据此写下 object_digest，
        # 避免"先批准再生成内容"（机制稿 §3.4）。这里把摘要算好回显，供人确认。
        proposal_digest = records.plain_digest({"files": entries})
        if args.flag("--preview"):
            # 2026-12-06 盲审 P0：预填摘要只打印、不可直接消费，AI 必须手抄 71 字符
            # `object_digest`——违反「机制算出的绑定字段由机制填」。补 `--out` 落盘
            # （与 task-approve/archive 的 draft 通道同形）；不带 --out 仍只打印。
            draft = [{"choice": "approve", "task": task_id,
                      "subject": f"baseline-apply {task_id}",
                      "object_digest": proposal_digest,
                      "at": records.now_str(),
                      "source": "TODO human:<来源>（人复核草稿后填）",
                      "reason": "TODO（人填写：为什么批准这组基线/配置变更）"}]
            _paths_arg = ",".join(item["path"] for item in entries)
            return _decision_draft_result(
                ctx, task_id, draft, command="baseline-apply",
                extra_facts={"preview": True, "proposal_digest": proposal_digest,
                             # 2026-12-06 盲审 F7：人审的是内容，不只是路径+摘要；
                             # 预览带最终内容（project-config 已 finalize），避免"先写后签"看不见差异。
                             # 回显**摘要 + 前 400 字**，不把整份正文塞进 facts：真实项目的
                             # baseline/spec 动辄数十 KB，中文按 \uXXXX 转义还要再翻一倍
                             # （2026-12-08 盲审 P2-1 实测 112KB → 322KB）。正文仍在工作树，
                             # apply 按工作树重算；要看全文直接看文件。
                             "files": [{"path": item["path"], "before": item["before"],
                                        "digest": "sha256:" + records.sha256_hex(item["content"].encode("utf-8")),
                                        "content_bytes": len(item["content"].encode("utf-8")),
                                        "content_preview": (item["content"] if len(item["content"]) <= 400
                                                            else item["content"][:400] + "\n…（已截断，全文见工作树）")}
                                       for item in entries]},
                out=args.value("--out"), force=args.flag("--force"),
                formal_extra=f'--files "{_paths_arg}"')
    if not isinstance(proposal, dict):
        raise TaskError("WF_PATH_INVALID", {"reason": "proposal file missing or not an object"})
    files = proposal.get("files")
    if not isinstance(files, list) or not files:
        raise TaskError("WF_RECORD_INVALID", {"reason": "proposal has no files"})
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="baseline-apply", scopes=["spec", f"task:{task_id}"]):
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        from . import gates as gates_mod
        from . import paths as paths_mod
        from . import spec as spec_mod

        # 阶段、状态与批准：只在执行中的已批准任务上应用基线/配置变更（机制稿 §3.4）
        if task.get("status") == "archived" or task.get("terminal"):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "object already ended", "status": task.get("status"),
                             "terminal": task.get("terminal")},
                            next_="对象结束后只报告结果；恢复未完成的归档动作走专用恢复分支")
        if task.get("paused") or task.get("suspended"):
            _facts, _next = pause_suspend_refusal(task, "再应用基线变更")
            raise TaskError("WF_ACTION_INCOMPLETE", dict(_facts, reason="task is paused or suspended"),
                            next_=_next)
        if task.get("phase") not in ("execute", "check", "finish"):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "baseline apply requires an executing task", "phase": task.get("phase")})
        approved_ok, approved_code, approved_facts = gates_mod.verify_step(ctx, task, "task.plan-approved")
        if not approved_ok:
            raise TaskError(approved_code, approved_facts)
        touch_paths = approved_touch_paths(task)
        # 提案须带针对本次变更的批准引用（机制稿 §3.4）：规划获批不足以证明任意版本提案已获批
        approval = proposal.get("approval") or proposal.get("decision")
        if not isinstance(approval, dict) or not approval.get("choice") or not approval.get("subject"):
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "proposal requires an approval reference {choice, subject}",
                             "approval": approval},
                            next_="把人对本次基线提案的批准写入 proposal.approval 后重新提交")
        if approval.get("choice") not in APPROVE_CHOICES:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "approval reference is not an approval", "choice": approval.get("choice"),
                             "accepted": list(APPROVE_CHOICES)},
                            next_="拒绝或无关决定不能作为基线变更的批准引用")
        if not decisions_mod.decision_binds_task(approval, task_id):
            declared = approval.get("task")
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": ("baseline approval is explicitly bound to another task"
                                        if declared is not None
                                        else "baseline approval does not bind this task through its structured task"),
                             "task": task_id, "decision_task": declared,
                             "subject": approval.get("subject"),
                             "exits": ["用当前任务的 `baseline-apply --task <id> --preview --out <文件>` "
                                       "重出批准草稿并请人确认",
                                       "不要把另一任务的决定文件用于本任务；subject 只是人读线索"]},
                            next_="核对批准决定的结构化 `task`：与 --task 不一致即重出草稿")
        proposal_digest = records.plain_digest({"files": files})
        if approval.get("object_digest") != proposal_digest:
            # 批准必须绑定到本次提案内容，不能用无关旧提案的批准（机制稿 §3.4）
            raise TaskError("WF_APPROVAL_MISSING",
                            {"reason": "approval does not cover this proposal",
                             "expected_digest": proposal_digest,
                             "decision_digest": approval.get("object_digest")},
                            next_="针对本次提案内容重新请人批准")


        # 整批预校验：任一非法条目都不产生写入
        planned = []
        for entry in files:
            if not isinstance(entry, dict):
                raise TaskError("WF_RECORD_INVALID", {"reason": "file entry must be an object"})
            target = entry.get("path")
            content = entry.get("content")
            if not target or not isinstance(content, str):
                raise TaskError("WF_RECORD_INVALID", {"reason": "file entry requires path and content",
                                                         "path": target})
            if "before" not in entry:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "proposal entry requires before fingerprint (null = must not exist)",
                                 "path": target},
                                next_="补上旧指纹后重新请人批准")
            declared_before = entry["before"]
            if not isinstance(declared_before, (str, dict, type(None))):
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "before fingerprint must be a digest, fingerprint object or null",
                                 "path": target})
            if isinstance(declared_before, dict):
                # 空对象等于没有前像约束：必须给出摘要或显式「不存在」
                if not declared_before.get("digest") and declared_before.get("exists") is not False:
                    raise TaskError("WF_RECORD_INVALID",
                                    {"reason": "before fingerprint needs digest or exists=false",
                                     "path": target, "before": declared_before})
            try:
                normalized = paths_mod.normalize(target)
            except paths_mod.InvalidPath as exc:
                raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "path": target})
            # 目标类别：只允许基线文件、项目配置与 spec 骨架；控制记录一律拒绝
            if not paths_mod.write_target_allowed(normalized):
                raise TaskError("WF_SCOPE_UNRESOLVED",
                                {"reason": "baseline apply target class not allowed", "path": normalized,
                                 "allowed": paths_mod.write_target_allowed_list()})
            if not any(paths_mod.match_path(pattern, normalized) for pattern in touch_paths):
                raise TaskError("WF_SCOPE_UNRESOLVED",
                                {"reason": "target not covered by approved touch_paths", "path": normalized,
                                 "touch_paths": touch_paths,
                                 "exits": ["取人签 `task-replan --decision`（choice=replan）回 Plan，"
                                           "把该路径写进 PRD touch_paths 后重新 `task-approve`、`task-start`，"
                                           "再重跑 baseline-apply",
                                           "initialize/bootstrap 的基线/配置/spec 三件套应在首次批准时全部覆盖"]})
            # 与 spec 写入共用同一套边界判定（项目包含性 + 字面/真实祖先的嵌套仓库）
            violation = paths_mod.boundary_violation(ctx.root, normalized)
            if violation:
                raise TaskError("WF_PATH_INVALID", {"reason": violation, "path": normalized})
            _content_problems = _baseline_apply_content_problems(normalized, content)
            if _content_problems:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "baseline proposal contains invalid file content",
                                 "path": normalized, "problems": _content_problems,
                                 "exits": ["按 problems 修正文件内容后重新预览/批准",
                                           "结构文件与项目配置共用同一当前校验"]})
            planned.append((normalized, content))
        # 1) 先在内存里算好计划与生成值（不写任何记录、不登记意图）
        inputs = {"task": task_id, "files": [item[0] for item in planned],
                  "content_digests": [records.plain_digest(item[1]) for item in planned]}
        pending = actions.pending(task)
        if pending is not None and pending.get("kind") != "baseline.apply":
            raise TaskError("WF_ACTION_INCOMPLETE", {"action": pending.get("id"), "state": pending.get("state"),
                                                     "kind": pending.get("kind")},
                            next_="先按原动作意图恢复，再发起基线应用")
        # 2) 与未结案意图比对：不同提案不得覆盖（这条要早于前像冲突，语义更具体）
        if pending is not None:
            if pending.get("inputs_digest") != actions.inputs_digest(inputs):
                raise TaskError("WF_ACTION_INCOMPLETE", {"action": pending.get("id"),
                                                         "reason": "proposal differs from the pending action"},
                                next_="用同一提案重入以续做，或先核对未完成动作")
        # 3) 整批前像预检：任何冲突都在登记意图之前判定（N20-1/N21-1）
        before_of = {}
        for entry in files:
            if isinstance(entry, dict) and entry.get("path"):
                before_of[entry["path"]] = entry.get("before")
        classification = []
        conflicts = []
        for normalized, content in planned:
            current = fingerprint.item(ctx.root, normalized)
            target_digest = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
            before = before_of.get(normalized)
            already_applied = bool(current.get("exists")) and current.get("digest") == target_digest \
                and current.get("kind") == "file"
            if already_applied:
                classification.append(("skipped", normalized, content, current, before))
            elif _fp_matches(before, current):
                classification.append(("write", normalized, content, current, before))
            else:
                conflicts.append({"path": normalized, "declared_before": before, "current": current})
        if conflicts:
            raise TaskError("WF_WORKSPACE_UNRESOLVED",
                            {"reason": "proposal before-state does not match current files",
                             "conflicts": conflicts},
                            next_="按当前内容重新生成提案后再次请人批准")
        # 4) 校验通过后才登记/续做动作
        if pending is not None:
            action = pending
            task["action"] = action
            save_task(ctx.root, path, task)
        else:
            task, action = _start_task_action(ctx, path, task, "baseline.apply", holder, inputs,
                                              ["verify_proposal", "apply", "verify_result"])
        written = []
        skipped = []
        for kind, normalized, content, current, before in classification:
            if kind == "skipped":
                skipped.append(normalized)
                continue
            try:
                records.atomic_write(join(ctx.root, normalized), content)
            except OSError as exc:
                raise TaskError("WF_PERSISTENCE_FAILED",
                                {"reason": f"写入失败：{exc}", "path": normalized, "written": written},
                                next_="修正可写性后用同一提案重入以续做（已完成路径不重复写入）")
            written.append(normalized)
        task, _moved = _reenter_check_from_finish(ctx, path, task, action, "baseline.apply")
        task = _finish_task_action(ctx, path, task, "baseline.apply", holder, inputs, action,
                                              evidence_refs=written)
        _applied_paths = sorted({item.get("path") for item in files if isinstance(item, dict)
                                 and item.get("path")})
        _previous = task.get("baseline_apply") or {}
        _applied_at = records.now_str()
        _current_digests = {path: (fingerprint.item(ctx.root, path) or {}).get("digest")
                            for path in _applied_paths}
        # 覆盖集合按累计记录：Check 核的是"基线/配置都曾被人批过"，
        # 不是"最近一次提案同时包含两者"——否则补一次基线就要把配置再签一遍（终审 P2-3）。
        _all_files = sorted(set(_previous.get("files") or []) | set(_applied_paths))
        _all_digests = dict(_previous.get("digests") or {})
        _all_digests.update(_current_digests)
        _prev_times = _previous.get("approved_at") if isinstance(_previous.get("approved_at"), dict) else {}
        _prev_times = {str(key): value for key, value in _prev_times.items()
                       if isinstance(value, str) and value}
        _all_times = {
            _state_path: _prev_times[_state_path] for _state_path in _all_files
            if isinstance(_prev_times.get(_state_path), str) and _prev_times[_state_path]
        }
        for _state_path in _applied_paths:
            _all_times[_state_path] = _applied_at
        _guard = (_previous.get("config_guard_digest")
                  if ".wf/project-config.json" not in _applied_paths else
                  config.current_config_guard_digest(ctx.root))
        _last = {"proposal_digest": records.plain_digest({"files": files}),
                 "files": _applied_paths, "digests": _current_digests,
                 "approved_at": {path: _applied_at for path in _applied_paths}}
        _previous_full = _previous.get("full_approval")
        if not _baseline_full_candidate(_previous_full):
            _previous_full = _previous.get("last")
        _full_approval = (_last if _baseline_full_candidate(_last)
                          else (_previous_full if _baseline_full_candidate(_previous_full)
                                else None))
        task["baseline_apply"] = {
            "at": _applied_at,
            "proposal_digest": records.plain_digest({"files": files}),
            "files": _all_files,
            "digests": _all_digests,
            "approved_at": _all_times,
            "config_guard_digest": _guard,
            "last": _last,
            "full_approval": _full_approval,
            "written": sorted(written), "skipped": sorted(skipped),
            # 2026-12-04 盲走 A12：人的批准原话/来源进**任务记录**（此前只留在 gitignore
            # 的运行态决定文件里，事后无法审计“谁按什么批准了这组基线”）。
            "decision": [{"source": item.get("source"), "reason": item.get("reason"),
                          "quote": item.get("quote"), "at": item.get("at")}
                         for item in ([approval] if approval else (locals().get("decisions") or [])[:1])],
        }
        records.write_json(os.path.join(path, "task.json"), task)
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=("已回 check（Finish 期变更使旧检查失效，旧结果保留并登记 invalidation）；"
                               "重跑 `wf task-check`"
                               if _moved else
                               ("重跑 `wf task-check`（基线/配置变化会使旧检查失效）"
                                if task.get("check")
                                else "下一步：在批准触碰面内完成实施后运行 `wf task-check`")),
                        facts={"written": written, "skipped": skipped, "unchanged": skipped,
                               "phase": task.get("phase"), "reentered_check": _moved})


def _spec_update_scope_problem(ctx, task_id, touch_paths, normalized):
    """`spec-update` 的逐路径范围判定（唯一实现）：知识面是**固定职责**，其余仍要覆盖。

    知识面（`.wf/spec/**`、`.wf/out-of-scope/**`）不需要写进批准触碰面——"这次学到了什么"
    无法在 Plan 期预告；它的范围由知识通道自己的校验承担（可写类别、项目边界、引用冲突、
    结构/元数据、策展同步），事后面对人是提交签名与 Check 的规则版本锚点（改规则会让旧 Check
    失效重跑）。非知识面目标（例如 `.wf/baseline.md`/`.wf/project-config.json`）仍要求批准
    触碰面或 `expand` 确认——那条路本来就不该由 spec-update 顺手走。

    返回 `None`（允许）或错误 facts（`WF_SCOPE_UNRESOLVED`）。
    """
    from . import paths as paths_mod

    if paths_mod.knowledge_target_allowed(normalized):
        return None
    if any(paths_mod.match_path(pattern, normalized) for pattern in touch_paths):
        return None
    from . import authorize as authorize_mod

    directory = task_dir(ctx.root, task_id)
    if directory and authorize_mod.covers(directory, "expand", [normalized], root=ctx.root)[0]:
        return None
    return {"reason": "spec target not covered by approved touch_paths or expand authorization",
            "path": normalized, "touch_paths": touch_paths,
            "fixed_duty": list(paths_mod.KNOWLEDGE_TARGET_PREFIXES),
            "exits": ["属本任务的必要扩面：`authorize record` choice=expand 加该路径后重跑",
                      "范围本身变了：回 Plan 把该路径写进 touch_paths 重新批准后再 start",
                      "不属本任务：交给拥有该路径的任务，或在收工后另行处理",
                      "知识面（.wf/spec/**、.wf/out-of-scope/**）不需要这一条：直接 spec-update"]}


def _spec_update_affected_task_ids(root, task_id, changes):
    """spec-update 可能间接写入的任务：当前任务、pending 计划的关联任务与本次引用变更对象。"""
    ids = {str(task_id)}
    directory = task_dir(root, task_id)
    if directory:
        record = records.load_json(os.path.join(directory, "task.json"))
        if isinstance(record, dict):
            pending = _spec_pending_operation(record)
            if isinstance(pending, dict) and isinstance(pending.get("plan"), dict):
                for step in pending["plan"].get("steps") or []:
                    if isinstance(step, dict) and step.get("task_id"):
                        ids.add(str(step["task_id"]))
    for change in changes or []:
        if not isinstance(change, dict):
            continue
        operation = change.get("operation")
        if operation == "rename":
            old_paths = change.get("old_paths") or []
            source = old_paths[0] if old_paths else None
            if not isinstance(source, str) or not source:
                continue
            for _path, other in iter_tasks(root):
                if not isinstance(other, dict) or other.get("id") == task_id:
                    continue
                if not eligibility.task_record(other)["indirect_write"]:
                    continue
                if any(isinstance(item, dict) and item.get("path") == source
                       for item in other.get("curation") or []):
                    ids.add(str(other.get("id")))
        elif operation in ("delete", "disable"):
            for entry in change.get("reference_dispositions") or []:
                if isinstance(entry, dict) and entry.get("task_id"):
                    ids.add(str(entry["task_id"]))
    return ids


@contextlib.contextmanager
def _spec_update_locks(ctx, task_id, changes):
    """共享 spec 文件/结构写入用 `spec` 锁串行，再锁定本次所有会被间接写入的任务。"""
    from . import lock

    with lock.acquire(ctx.root, holder_hint="spec-update-spec", scopes=["spec"]):
        affected = _spec_update_affected_task_ids(ctx.root, task_id, changes)
        scopes = sorted({f"task:{item}" for item in affected if item})
        with lock.acquire(ctx.root, holder_hint="spec-update", scopes=scopes) as handle:
            yield handle


def cmd_spec_update(ctx, args):
    from . import lock, spec as spec_mod

    task_id = args.value("--task")
    if args.flag("--changes-draft"):
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "--changes-draft requires --task <id>"})
        path = task_dir(ctx.root, task_id)
        if not path:
            raise TaskError("WF_RECORD_INVALID", {"reason": "task record is missing", "task": task_id})
        task_record = records.load_json(os.path.join(path, "task.json")) or {}
        skeleton = [{"operation": "TODO（add|update|merge|rename|delete|disable）",
                     "new_paths": [], "old_paths": [],
                     "content": "TODO（add/update 的完整正文，含 frontmatter）"}]
        out = args.value("--out")
        written = None
        if out:
            written = write_draft_checked(ctx, task_id, out, skeleton,
                                          force=args.flag("--force"))
        target = written or os.path.join(path, "spec-changes.json")
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task_record.get("title")},
            position_=codes.position(scope="task", phase=task_record.get("phase"), task_id=task_id),
            next_=(f"填好 changes 数组写到 {target}；update/merge/rename/delete/disable 必须在 "
                   "before_digests 中按路径顺序填入 `wf spec --file <path>` 返回的 facts.digest "
                   "作为起草依据（不需要手算 SHA-256）；执行前像由入口另取自真实文件；"
                   "去掉 --changes-draft 后重跑 spec-update"),
            facts={"draft": skeleton, "path": target, "written": written},
        )
    changes_path = args.value("--changes")
    if not task_id or not changes_path:
        raise TaskError("WF_USAGE_INVALID", {"reason": "spec-update requires --task <id> --changes <path>"})
    from . import cli as _cli_mod
    changes_path = _cli_mod.resolve_input_path(changes_path)
    if not os.path.exists(changes_path):
        raise TaskError("WF_PATH_INVALID", {"reason": f"changes file not found: {changes_path}",
                                            "path": changes_path,
                                            "exits": ["用 `--changes-draft --out` 回显的落点，或改传绝对路径；"
                                                      "相对路径以 `.wf/` 开头的按项目根解析"]})
    changes = records.load_json(changes_path)
    if not isinstance(changes, list):
        raise TaskError("WF_PATH_INVALID", {"reason": "changes file must be a JSON array"})
    changes = spec_mod.normalize_changes(changes)
    write_scope(ctx, task_id)
    with _spec_update_locks(ctx, task_id, changes) as spec_lock:
        _record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        # R17：与基线入口同口径的动作授权（阶段 + 批准 + 未暂停/挂起）
        from . import gates as gates_mod

        if task.get("phase") not in ("execute", "check", "finish"):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "spec update requires an executing task", "phase": task.get("phase"),
                             "allowed": ["execute", "check", "finish"]})
        if task.get("paused") or task.get("suspended"):
            raise TaskError("WF_ACTION_INCOMPLETE",
                            {"reason": "spec update requires a non-paused task",
                             "paused": bool(task.get("paused")), "suspended": bool(task.get("suspended"))})
        approved_ok, approved_code, approved_facts = gates_mod.verify_step(ctx, task, "task.plan-approved")
        if not approved_ok:
            raise TaskError(approved_code, approved_facts)
        from . import paths as paths_mod

        touch_paths = approved_touch_paths(task)
        for change in changes:
            # 路径清单统一走 paths.path_list：字符串形态在这里也不能炸（此前这处裸拼接抛 internal error）
            declared = []
            for key in ("old_paths", "new_paths"):
                try:
                    declared.extend(paths_mod.path_list(change, key))
                except paths_mod.InvalidPath as exc:
                    raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "key": key,
                                                        "change": change.get("operation")})
            for raw in declared:
                try:
                    normalized = paths_mod.normalize(raw)
                except paths_mod.InvalidPath as exc:
                    raise TaskError("WF_PATH_INVALID", {"path": raw, "reason": str(exc)})
                problem = _spec_update_scope_problem(ctx, task_id, touch_paths, normalized)
                if problem:
                    raise TaskError("WF_SCOPE_UNRESOLVED", problem)
        base_inputs = {"task": task_id, "changes": len(changes),
                       "digests": [records.plain_digest(item) for item in changes]}
        pending = actions.pending(task)
        pending_op = _pending_operation(task)
        spec_pending = _spec_pending_operation(task)
        resume = False
        before_images = None
        plan = None
        if pending_op is not None:
            raise TaskError(
                "WF_ACTION_INCOMPLETE",
                {"reason": "another unfinished operation owns this task",
                 "operation": pending_op.get("operation"),
                 "action": (pending_op.get("action") or {}).get("id"),
                 "exits": [pending_operation_next(task, pending_operation_projection(ctx.root, task))
                           or "先按原操作恢复，不要覆盖未完成动作"]},
                next_=pending_operation_next(task, pending_operation_projection(ctx.root, task))
                or "先按原操作恢复，再发起 spec 变更")
        if pending is not None and pending.get("kind") != "spec.update":
            raise TaskError("WF_ACTION_INCOMPLETE", {"action": pending.get("id"), "state": pending.get("state"),
                                                     "kind": pending.get("kind")},
                            next_="先按原动作意图恢复，再发起 spec 变更")
        if spec_pending is not None:
            stored_action = spec_pending.get("action") or {}
            stored_inputs = stored_action.get("inputs") or {}
            if not isinstance(spec_pending.get("plan"), dict):
                raise TaskError(
                    "WF_RECORD_INVALID",
                    {"reason": "pending spec.update lacks its fixed operation plan",
                     "action": stored_action.get("id"),
                     "exits": ["先按 status --task 核对现场",
                               "由人确认当前文件内容后，重新发起 spec-update（不猜前像）"]},
                    next_="待续做的 spec.update 缺少固定计划：核对现场后重新发起变更")
            if (stored_inputs.get("task") != base_inputs["task"]
                    or stored_inputs.get("changes") != base_inputs["changes"]
                    or stored_inputs.get("digests") != base_inputs["digests"]):
                raise TaskError("WF_ACTION_INCOMPLETE", {"action": stored_action.get("id"),
                                                         "reason": "changes differ from the pending action"},
                                next_="用同一变更集重入以续做")
            before_images = stored_inputs.get("before_images")
            if (not isinstance(before_images, list)
                    or len(before_images) != len(changes)):
                raise TaskError(
                    "WF_RECORD_INVALID",
                    {"reason": "pending spec.update lacks its mechanism-captured before images",
                     "action": stored_action.get("id"),
                     "exits": ["按当前真实文件重新发起 spec-update（先核对原动作现场）",
                               "不依赖调用方填写的 before_digests 猜测前像"]},
                    next_="待续做的 spec.update 没有机制前像：核对现场后重新发起变更")
            inputs = stored_inputs
            plan = spec_pending.get("plan")
            resume = True
        else:
            before_images = spec_mod.capture_before_images(ctx.root, changes)
            inputs = dict(base_inputs, before_images=before_images)
        # 语义先行：校验不过不留动作、零写入；续做时按已落盘事实识别已完成步骤
        spec_mod.validate_changes(ctx.root, changes, resume=resume, current_task_id=task_id,
                                  before_images=before_images,
                                  expected_after_by_change=(
                                      plan.get("expected_after_by_change")
                                      if isinstance(plan, dict) else None))
        if resume:
            action = spec_pending.get("action") or {}
            task["action"] = action
            if action.get("state") != "applying":
                action = dict(action, state="applying")
                task["action"] = action
            spec_pending["action"] = action
            task["spec_update_pending"] = spec_pending
            task = save_task(ctx.root, path, task)
        else:
            plan = spec_mod.build_change_plan(ctx.root, changes, before_images, task=task,
                                              current_task_id=task_id)
            step_ids = [step.get("id") for step in plan.get("steps") or []] or ["apply_changes"]
            task, action = _start_task_action(
                ctx, path, task, "spec.update", holder,
                dict(inputs, __commit_plan=plan), step_ids)
            plan = (_spec_pending_operation(task) or {}).get("plan") or plan
        try:
            applied = spec_mod.apply_change_plan(ctx.root, changes, plan, task=task)
        except Exception as exc:
            try:
                fresh = records.load_json(os.path.join(path, "task.json"))
                if (isinstance(fresh, dict)
                        and (fresh.get("action") or {}).get("id") == action.get("id")):
                    fresh["action"] = actions.fail(dict(fresh.get("action") or {}),
                                                   f"spec.update: {exc}")
                    save_task(ctx.root, path, fresh)
            except Exception:      # noqa: BLE001 — 保留原始失败；恢复现场由 pending_operation 承载
                pass
            raise
        # 变更动作可能同步了其他任务的策展引用；重读本任务记录，避免用旧副本覆盖关联写入
        task = records.load_json(os.path.join(path, "task.json"))
        spec_mod.apply_current_task_plan_updates(task, plan)
        # 知识变更的持久活动事实：action/write_mark 会被后续入口覆盖，无法支撑
        # “轻量默认不得把 spec-update 记成 no-update”的判断（2026-11-30 盲审 1-3）。
        activity = list(task.get("knowledge_activity") or [])
        activity.append({"at": records.now_str(), "operation": "spec.update",
                         "changes": [{key: item.get(key) for key in ("operation", "old_paths", "new_paths")}
                                     for item in applied if isinstance(item, dict)],
                         "written_paths": spec_mod.applied_written_paths(plan, applied)})
        task["knowledge_activity"] = activity
        # 已自动记过轻量 no-update 的，实际发生 spec-update 后必须失效：否则记录同时
        # 声称“无知识更新”和“知识已变更”，门禁还会放行（2026-11-30 盲审 4）。
        knowledge = task.get("knowledge")
        if isinstance(knowledge, dict) and knowledge.get("default"):
            task.pop("knowledge", None)
        # knowledge 是人判字段，写者只应是 task-knowledge；变更事实由动作证据承载
        # （沿用 execution.actions 的既有载体，不新增未登记字段）
        _clear_spec_pending_operation(task)
        task, _moved = _reenter_check_from_finish(ctx, path, task, action, "spec.update")
        task = _finish_task_action(ctx, path, task, "spec.update", holder, inputs, action,
                                              evidence_refs=[item.get("new_paths") for item in applied][:8])
    return codes.result("WF_OK", object={"id": task_id, "name": task.get("title")},
                        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                        next_=("已回 check（Finish 期变更使旧检查失效，旧结果保留并登记 invalidation）；重新 Check"
                               if _moved else "知识变更已入记录；重新 Check 后方可 Finish"),
                        facts={"applied": applied, "phase": task.get("phase"),
                               "reentered_check": _moved,
                               "warnings": spec_mod.out_of_scope_warnings(ctx.root, changes)})


# --------------------------------------------------------------------------
# 收工、释放与巡检
# --------------------------------------------------------------------------


def task_write_entry(ctx, task_id, resume=None):
    """任务的写入入口定位 + 动作来源（决策类入口与 review 共用）。

    判定本体只有一处：`write_scope`（绑定面与实例归属）；`action_holder` 只提供动作来源
    视图，不做门禁。本函数组合成既有返回形状 `("task"|"run", run_or_None, (record, holder))`，
    不再自带第二套归属判据（机制稿 §6.1；实例内任务只可由绑定该实例且游标正确的会话推进）。
    """
    scope_kind, run_id = write_scope(ctx, task_id, resume=resume)
    record, holder = action_holder(ctx)
    from . import runs as runs_mod

    run = runs_mod.load_run(ctx.root, run_id) if run_id else None
    return scope_kind, run, (record, holder)


def rework_set(root, task_id):
    """返工集合：所有 `rework_of=T` 的活动与归档记录（机制稿 §6.2）。"""
    members = []
    for _path, other in iter_tasks(root):
        if other.get("rework_of") == task_id:
            members.append(other)
    return members


def pause_suspend_refusal(task, suffix):
    """暂停/挂起的恢复顺序（单一实现）：挂起先复评，暂停再恢复。

    `task-resume` 只清 `paused`；`suspended` 由 `task-reassess` 在返工条件满足时清。
    两者合报同一条 resume 出口，会让挂起任务永远被 Check 拦回（2026-12-01 r2 审查 #14）。
    返回 `(facts, next_)`，调用方只补自己的错误码与动作后缀。
    """
    suspended = bool(task.get("suspended"))
    paused = bool(task.get("paused"))
    exits = []
    if suspended:
        exits.append("先 `wf task-reassess --task <id>` 复评（返工全部归档时清挂起；仍在等返工则保持挂起）")
    if paused:
        exits.append("再 `wf task-resume --task <id>` 清暂停（暂停不解除对象归属）")
    if suspended and paused:
        # 复评只清挂起、保留暂停：下一步还必须恢复，否则照 next 重跑会再撞一次暂停拒绝
        # （r3 审查 #23）。
        next_ = "先 task-reassess 复评任务，再 task-resume 清暂停，" + suffix
    elif suspended:
        next_ = "先 task-reassess 复评任务，" + suffix
    else:
        next_ = "先 task-resume 恢复任务，" + suffix
    return {"paused": paused, "suspended": suspended, "exits": exits}, next_


def reassess_problems(root, task):
    """挂起复评的四条条件（机制稿 §6.2，逐条给事实，不做优先级遮蔽）。"""
    task_id = task.get("id")
    members = rework_set(root, task_id)
    conditions = [
        {"condition": "task_suspended", "ok": bool(task.get("suspended")),
         "fact": {"suspended": bool(task.get("suspended"))}},
        {"condition": "rework_set_non_empty", "ok": bool(members),
         "fact": {"members": sorted(item.get("id") for item in members)}},
        {"condition": "rework_set_all_archived", "ok": bool(members) and all(
            item.get("status") == "archived" for item in members),
         "fact": {"unarchived": sorted(item.get("id") for item in members
                                       if item.get("status") != "archived")}},
        {"condition": "prerequisites_satisfied", "ok": not dependency_blockers(root, task),
         "fact": {"unmet": dependency_blockers(root, task)}},
        {"condition": "no_pending_action", "ok": actions.pending(task) is None,
         "fact": {"action": (task.get("action") or {}).get("kind"),
                  "state": (task.get("action") or {}).get("state")}},
    ]
    return conditions


def cmd_task_reassess(ctx, args):
    """挂起复评（机制稿 §6.2）：条件逐条核，满足则清 `suspended`（保留 `paused`，不代恢复）。

    动作来源只作诊断事实，不阻断本入口；条件不满足不是失败——那正是"还在等返工"的正常状态，
    所以返回 `waiting` 与逐条事实，而不是造一个原因码。复评只解除等待返工这一层；人的暂停
    由 `task-resume` 解除，其他执行候选只作事实、不影响本任务的暂停状态（设计稿 §5.6）。
    """
    from . import lock

    task_id = args.value("--task")
    if not task_id:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-reassess requires --task <id>"})
    # 对象由显式 `--task` 给出（绑定只是提示，不核）；写入范围要求在锁内由 write_scope 判定。
    # 2026-12-04 人裁：动作来源是诊断事实，复评不再要求持有——直接进入写路径，
    # 锁内仍按绑定与复评条件核对。
    task_write_entry(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="task-reassess", scopes=[f"task:{task_id}"]):
        holder = action_holder(ctx)[1]
        path = _require_task_dir(ctx, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        unresolved_after_rework = []      # 核销被"全或不动"挡下时仍 dirty 的登记路径（受 §19 消费）
        if task.get("status") == "archived":
            raise TaskError("WF_BINDING_MISMATCH", {"reason": "task archived", "task": task_id})
        if not task.get("suspended"):
            return codes.result(
                "WF_OK", object={"id": task_id, "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                next_="该任务未挂起，无需复评（幂等）",
                facts={"reassessed": False, "suspended": False,
                       "conditions": reassess_problems(ctx.root, task)})
        conditions = reassess_problems(ctx.root, task)
        unmet = [item["condition"] for item in conditions if not item["ok"]]
        if unmet:
            return codes.result(
                "WF_OK", object={"id": task_id, "name": task.get("title")},
                position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
                next_="返工尚未全部归档或前置未满足：保持挂起，待复评（清挂起只在这些条件成立时发生）",
                facts={"reassessed": False, "waiting": True, "unmet": unmet,
                       "conditions": conditions})
        task["suspended"] = False
        # 核销点（机制稿 §6.2）：返工集合全部归档后，T 的保留 WIP 由已归档的 R 承接处置，
        # 清挂起时把 wip 记为已解除（否则 T 的旧登记会继续挡住其他对象）。
        wip = ((task.get("handoff") or {}).get("wip")) or {}
        if wip.get("paths") and not wip.get("resolved"):
            archived = [item for item in rework_set(ctx.root, task_id)
                        if item.get("status") == "archived"]
            # 全或不动（机制稿 §6.2，2026-11-27 人裁 §19）：只有登记路径都已不在工作区差异里
            # 才核销；仍有残留就保留登记并如实报告，交给承接方/人处置。
            dirty_now = set(scope.uncommitted_paths(ctx.root))
            still_dirty = [item for item in wip.get("paths") or []
                           if (item if isinstance(item, str) else (item or {}).get("path")) in dirty_now]
            if archived and not still_dirty:
                wip["resolved"] = {"choice": "rework-completed",
                                   "rework": archived[-1].get("id"), "at": records.now_str()}
            elif archived and still_dirty:
                # facts 面统一成路径字符串（记录里的历史形状可能是字符串或 fingerprint.item）
                unresolved_after_rework = [item if isinstance(item, str) else item.get("path")
                                           for item in still_dirty]
        # 复评只清 suspended；paused 是人的休息决定，复评不改它（设计稿 §5.6）。
        # 其他执行候选只作事实、不因它改变本任务的暂停状态（2026-12-04 多候选裁定）；
        # 本任务若仍暂停（普通返工的交接暂停），出口是 task-resume，不是复评代劳。
        inputs = {"task": task_id, "cleared": True}
        task, action = _start_task_action(ctx, path, task, "task.transition", holder, inputs,
                                          ["recheck_conditions", "clear_suspended"])
        task = _finish_task_action(ctx, path, task, "task.transition", holder, inputs,
                                              action, evidence_refs=[f"reassess:{task_id}"])
    return codes.result(
        "WF_OK", object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
        next_=("已清挂起；本任务仍在暂停（paused 保留）：需要继续推进时 `task-resume --task <id>`"
               if task.get("paused") else "已清挂起；按就绪选择恢复"),
        facts={"reassessed": True, "suspended": False, "paused": bool(task.get("paused")),
               "conditions": conditions,
               "unresolved_after_rework": unresolved_after_rework,
               })


REPLACE_STEPS = (
    "preflight", "create_successor", "register_inheritance",
    "reconnect_downstream", "update_run_map", "abandon_task",
)
REPLACE_CHOICES = ("replace", "替换")
REPLACE_CANCEL_CHOICES = ("cancel", "撤回")
REPLACE_PRIOR_STATE_KEYS = ("action", "pending_operation", "disposition", "commit_grants",
                            "successor_id", "write_mark", "commit_failure",
                            "archive_record_identity", "archive_record_files")


def _successor_record(task_id, task, successor_id=None, run_id=None, inherited=None,
                      decision=None, commits=None, prerequisites=None):
    """继任者 S 的规划记录：新建与续做共用（续做强制沿用已固定意图的 id）。"""
    record = new_task_record("ordinary", f"{task.get('title') or task_id}（接替）")
    if successor_id:
        record["id"] = str(successor_id)
    record["run_id"] = run_id
    # S 继承固定候选中的原前置（不含被替换任务与 S 自身）与返工来源。
    if prerequisites is None:
        prerequisites = [item for item in (task.get("prerequisites") or [])
                         if item != record["id"] and item != task_id]
    record["prerequisites"] = [
        item for item in dict.fromkeys(prerequisites)
        if item and item != record["id"] and item != task_id]
    if task.get("rework_of"):
        record["rework_of"] = task.get("rework_of")
    record["attribution"] = {"decisions": [],
                             "inherited": [{"source_task": task_id,
                                            "paths": list(inherited or []),
                                            "commits": list(commits or []),
                                            "decision": decision}]}
    return record


def _replace_binding_error(ctx, task, decision, task_id, decision_path=None):
    """替换决定的绑定核验（预览与应用共用；机制稿 §6.3 的「人的替换决定」）。

    只核两件可机械比对的事实：结构化 `task` 是否等于被替换的任务（`subject` 只是人读
    线索）、object_digest 是否等于**当前**规划/PRD 的摘要之一。
    """
    from . import decisions as decisions_mod

    plan = task.get("plan") or {}
    approved = bool(plan.get("approval") or plan.get("approved_version"))
    accepted = []
    for value in (((plan.get("approval") or {}).get("object_digest")),
                  plan.get("approved_version"),
                  normalized_plan_version(task)):
        if value and value not in accepted:
            accepted.append(value)
    if not approved:
        current = prd_digest(ctx.root, task)
        if current and current not in accepted:
            accepted.append(current)
    problems = []
    if not decisions_mod.decision_binds_task(decision, task_id):
        problems.append({"field": "task",
                         "reason": "decision must carry structured `task` equal to the replaced task",
                         "decision_task": decision.get("task"),
                         "subject": decision.get("subject")})
    if decision.get("object_digest") not in accepted:
        problems.append({"field": "object_digest",
                         "reason": "does not bind the current plan/PRD",
                         "got": decision.get("object_digest")})
    if problems:
        raise TaskError("WF_APPROVAL_MISSING",
                        {"reason": "replace decision does not bind this task's current plan",
                         "problems": problems, "task": task_id,
                         "accepted_object_digests": accepted},
                        next_=(f"task-replace --task {task_id} --decision {decision_path} --preview"
                                 if decision_path else
                                 "重新预览当前任务取得带新摘要的 decision_draft 后填写决定重入"))


def _replace_decisions_from_inputs(inputs):
    if not isinstance(inputs, dict):
        return []
    stored = inputs.get("decisions")
    if isinstance(stored, list) and stored:
        return [item for item in stored if isinstance(item, dict)]
    single = inputs.get("decision")
    return [single] if isinstance(single, dict) else []


def _replace_intent(task):
    """读取并规范化 `task.replace` 的持久化恢复意图为唯一形状 `{"id","kind","action","inputs"}`。

    首选权威载体 `pending_operation`（operation == task.replace 且带固定 segments 计划）中的
    动作快照；T 归档后内层放弃按协议清理 `pending_operation` 并把同一动作留在 `task.action`
    （记录组续做阶段），此处从 `task.action` 读回同一份动作。绝不从只含身份引用的
    `plan.replace` 拼装残缺 `inputs`；缺关键固定字段由调用方 fail-closed。
    """
    if not isinstance(task, dict):
        return None

    def _normalized(action, fallback_id=None):
        if not isinstance(action, dict) or not isinstance(action.get("inputs"), dict):
            return None
        raw_inputs = action["inputs"]
        if not raw_inputs.get("successor"):
            return None
        inputs = dict(raw_inputs)
        decisions = _replace_decisions_from_inputs(inputs)
        if decisions:
            inputs["decisions"] = decisions
            inputs.setdefault("decision", decisions[0])
        normalized_action = dict(action)
        normalized_action.setdefault("kind", "task.replace")
        if not normalized_action.get("id"):
            normalized_action["id"] = fallback_id
        normalized_action["inputs"] = dict(inputs)
        return {"id": normalized_action.get("id"), "kind": "task.replace",
                "action": normalized_action, "inputs": inputs}

    pending = _pending_operation(task)
    if pending is not None and pending.get("operation") == "task.replace":
        plan = pending.get("plan") or {}
        got = _normalized(pending.get("action"), plan.get("action_id"))
        if got is not None:
            return got
    action = task.get("action")
    got = _normalized(action, None)
    if got is not None:
        # 未归档时只有携带完整固定 relation 的动作视图可作回退读取（正常路径已由
        # pending_operation 优先命中；无 relation 的旧残缺动作不作为可续做意图放行）。
        if not (task.get("status") == "archived" or task.get("terminal")):
            if not isinstance(got["inputs"].get("relation"), dict):
                return None
        return got
    return None


def _replace_existing_successors(root, task_id):
    """历史上已登记为 task_id 继任者的任务 id（活动与归档都算）。"""
    found = []
    for _path, other in iter_tasks(root):
        if not isinstance(other, dict):
            continue
        inherited = ((other.get("attribution") or {}).get("inherited") or [])
        if any(isinstance(row, dict) and row.get("source_task") == task_id
               for row in inherited):
            found.append(other.get("id"))
    return sorted(item for item in set(found) if item)


def _replace_applicability(ctx, task, successor_paths, intent=None):
    """替换对象的适用性（预览与正式执行共用；已登记意图续做由意图本身证明）。"""
    task_id = task.get("id")
    source = _successor_unlanded_source(ctx.root, task_id, task)
    if source is not None:
        resume_cmd = f"task-replace --task {source['task']}"
        return ("WF_ACTION_INCOMPLETE",
                {"reason": "predecessor business disposition of this replacement is not landed yet; "
                           "finish or cancel the replacement of the source task before replacing its successor",
                 "blocking_source_task": source["task"], "successor": task_id,
                 "exits": [resume_cmd]},
                resume_cmd)
    existing_successors = _replace_existing_successors(ctx.root, task_id)
    if intent is not None:
        fixed_successor = str((intent.get("inputs") or {}).get("successor") or "")
        if (fixed_successor and existing_successors
                and existing_successors != [fixed_successor]):
            return ("WF_HISTORY_UNRESOLVED",
                    {"reason": "multiple successor records exist for one replaced task",
                     "task": task_id, "registered": fixed_successor,
                     "successors": existing_successors,
                     "exits": [f"status --task {fixed_successor}"]},
                    f"status --task {fixed_successor}")
        return None
    if existing_successors:
        return ("WF_HISTORY_UNRESOLVED",
                {"reason": "task already has successor records but no registered replace intent",
                 "task": task_id, "successors": existing_successors,
                 "exits": [f"status --task {existing_successors[0]}"]},
                f"status --task {existing_successors[0]}")
    if task.get("status") == "archived" or task.get("terminal"):
        return ("WF_BINDING_MISMATCH",
                {"reason": "archived object does not accept replace", "task": task_id,
                 "status": task.get("status"), "terminal": task.get("terminal"),
                 "exits": [f"status --task {task_id}"]},
                f"status --task {task_id}")
    if task.get("suspended"):
        return ("WF_ACTION_INCOMPLETE",
                {"reason": "suspended task must dispose its rework first", "task": task_id,
                 "exits": [f"task-reassess --task {task_id}"]},
                f"task-reassess --task {task_id}")
    if task.get("paused"):
        return ("WF_ACTION_INCOMPLETE",
                {"reason": "paused task must be resumed before replacement", "task": task_id,
                 "exits": [f"task-resume --task {task_id}"]},
                f"task-resume --task {task_id}")
    if not successor_paths:
        return ("WF_RECORD_INVALID",
                {"reason": "replace decision must declare the successor's touch_paths",
                 "hint": "人确认 S 的拟触碰面；它必须覆盖继承路径"},
                "补齐覆盖继承路径的 touch_paths 后重新生成替换预览并确认决定")
    return None


def _replace_source_commits(root, task):
    commits = set(scope.attribution_commits(root, task))
    for sha in (scope.commits_since(root, task.get("baseline_head")) or []):
        if scope.commit_trailer_task(scope.commit_message(root, sha)) == task.get("id"):
            commits.add(sha)
    return sorted(item for item in commits if item)


def _replace_inherited_for(ctx, task, disposition):
    """统一继承路径口径：T 已有归属交付路径 ∪ 本次 disposition=commit 的交付路径。

    两条路径（先 stop 提交再替换 vs 替换内 commit）产出的交付路径都随本次替换进入 S
    的继承集合；固定职责控制记录始终剔除。返回 `(inherited_paths, source_commits)`。
    """
    from . import paths as paths_mod

    task_id = task.get("id")
    imported = scope.installed_asset_paths(ctx.root)
    paths = set(scope.attributed_paths(ctx.root, task_id, task.get("baseline_head")))
    paths |= set(scope.attributed_by_decision(ctx.root, task))
    for item in ((disposition or {}).get("changes") or []):
        if not isinstance(item, dict):
            continue
        action = ABANDON_DISPOSITION_ACTIONS.get(str(item.get("action") or "").strip())
        if action != "commit":
            continue
        raw = item.get("object") if item.get("object") is not None else item.get("path")
        try:
            normalized = paths_mod.normalize(str(raw or "").strip())
        except Exception:  # noqa: BLE001 — 预检另行校验非法路径；这里只收集可规范的路径
            continue
        if normalized:
            paths.add(normalized)
    clean_paths = sorted(
        path for path in paths
        if not scope._is_control_record(path, task_id, imported, ctx.root))
    return clean_paths, _replace_source_commits(ctx.root, task)


def _replace_run_candidate_info(ctx, task):
    """候选快照中的实例映射标识（普通实例步骤任务与受控返工 R 共用）。"""
    from . import runs as runs_mod

    task_id = task.get("id")
    runs_to_check = []
    if task.get("run_id"):
        run = runs_mod.load_run(ctx.root, task["run_id"])
        if isinstance(run, dict):
            runs_to_check.append(run)
    else:
        for run, _path in runs_mod.iter_runs(ctx.root):
            if isinstance(run, dict) and not run.get("terminal"):
                runs_to_check.append(run)
    for run in runs_to_check:
        if run.get("terminal"):
            continue
        task_map = run.get("task_map") or {}
        sequence = run.get("sequence_changes") or []
        step_id = next((sid for sid, mapping in task_map.items()
                        if isinstance(mapping, dict) and mapping.get("task_id") == task_id), None)
        seq_index = next((index for index, item in enumerate(sequence)
                          if isinstance(item, dict) and item.get("task_id") == task_id), None)
        if step_id is None and seq_index is None:
            continue
        seq = sequence[seq_index] if seq_index is not None else {}
        return {"run_id": run.get("id"),
                "step_id": step_id or seq.get("step_id") or (run.get("cursor") or {}).get("step_id"),
                "task_map_step": step_id is not None,
                "seq_index": seq_index,
                "seq_resume_was_task": bool(seq.get("resume_task") == task_id)}
    return None


def _replace_candidate_plan(ctx, task, decision, successor_id, disposition=None):
    """唯一候选关系构造函数（预览与首次正式执行共用；重入消费固定进意图的快照）。

    只固定受控关系字段与目标值；下游候选严格限定为 `indirect_write` 为真且未归档的
    直接下游（排除 T 与 S 自身），正式写入集合与预览/确认集合一致。
    """
    task_id = task.get("id")
    sid = str(successor_id)
    prereqs = list(dict.fromkeys(
        item for item in (task.get("prerequisites") or [])
        if item and item != task_id and item != sid))
    inherited, commits = _replace_inherited_for(ctx, task, disposition)
    by_id = {}
    unfinished = []
    for _path, other in iter_tasks(ctx.root, include_archived=False):
        if not isinstance(other, dict):
            continue
        oid = other.get("id")
        if not oid:
            continue
        if other.get("rework_of") == task_id and other.get("status") != "archived":
            unfinished.append(oid)
        if (oid in (task_id, sid) or task_id not in (other.get("prerequisites") or [])
                or not eligibility.task_record(other)["indirect_write"]):
            continue
        before = list(other.get("prerequisites") or [])
        after = list(dict.fromkeys(sid if item == task_id else item for item in before))
        by_id[oid] = {"id": oid, "before": before, "after": after}
    downstream = [by_id[key] for key in sorted(by_id)]
    return {
        "task": task_id,
        "successor": sid,
        "prerequisites": prereqs,
        "inherited": inherited,
        "inherited_commits": commits,
        "rework_of": task.get("rework_of"),
        "downstream": downstream,
        "downstream_ids": [item["id"] for item in downstream],
        "unfinished_rework": sorted(set(unfinished)),
        "run": _replace_run_candidate_info(ctx, task),
    }


def _replace_preview(ctx, task, decision, successor_paths, decision_path):
    """替换的只读预览：固定 S id、原前置、继承路径、下游集合与实例映射，并写入决定骨架。"""
    task_id = task.get("id")
    fixed_intent = _replace_intent(task)
    fixed_sid = ((fixed_intent or {}).get("inputs") or {}).get("successor")
    requested_sid = (decision.get("successor_id")
                     if isinstance(decision.get("successor_id"), str)
                     and re.match(r"^\d{4}-[0-9a-f]{32}$", decision["successor_id"])
                     else None)
    candidate_sid = (str(fixed_sid) if fixed_sid else
                     requested_sid if requested_sid and not task_dir(ctx.root, requested_sid)
                     else new_task_id())
    preview_disposition = decision.get("disposition")
    if not isinstance(preview_disposition, dict):
        # 预览视图对尚未填写去向时的默认建议（commit）：正式入口仍以正式决定里确认的
        # disposition 重算完整 inherited 并固定进意图。
        preview_disposition = {"changes": [{"object": path, "action": "commit"}
                                           for path in _abandon_preview(ctx, task)["uncommitted"]]}
    relation = _replace_candidate_plan(ctx, task, decision, candidate_sid,
                                       disposition=preview_disposition)
    inherited = list(relation["inherited"])
    from . import paths as paths_mod
    uncovered = [item for item in inherited
                 if not any(paths_mod.match_path(pattern, item) for pattern in successor_paths)]
    abandon_preview = _abandon_preview(ctx, task)
    uncommitted = list(abandon_preview.get("uncommitted") or [])
    commit_contents = delivery_blob_ids(ctx.root, uncommitted) if uncommitted else {}
    disposition_draft = preview_delivery_draft("task.replace", task_id, commit_contents)
    decision_draft = {
        "source": "TODO human:<来源>",
        "at": records.now_str(),
        "subject": f"替换 {task_id}",
        "task": task_id,
        "object_digest": ((task.get("plan") or {}).get("approval") or {}).get("object_digest")
                          or normalized_plan_version(task),
        "choice": "replace",
        "reason": "TODO（人填写：为什么替换、继任者接手什么）",
        "touch_paths": successor_paths,
        "disposition": disposition_draft,
        "successor_id": candidate_sid,
        "expected_downstream": list(relation["downstream_ids"]),
        "expected_prerequisites": list(relation["prerequisites"]),
    }
    run_map = None
    sequence_change = None
    info = relation.get("run")
    if info:
        from . import runs as runs_mod

        run = runs_mod.load_run(ctx.root, info["run_id"])
        if isinstance(run, dict):
            run_map = {"run": run.get("id"), "step_id": info.get("step_id"),
                       "would_point_to_successor": True,
                       "cursor": run.get("cursor"), "run_terminal": run.get("terminal")}
            if info.get("seq_index") is not None:
                seq = run.get("sequence_changes") or []
                if 0 <= info["seq_index"] < len(seq) and isinstance(seq[info["seq_index"]], dict):
                    sequence_change = dict(seq[info["seq_index"]])
            run_map["sequence_change"] = sequence_change
    elif task.get("run_id"):
        from . import runs as runs_mod

        run = runs_mod.load_run(ctx.root, task["run_id"])
        if not isinstance(run, dict):
            run_map = {"run": task.get("run_id"), "unreadable": True,
                       "reason": "run record missing or unreadable"}
        else:
            run_map = {"run": task.get("run_id"), "step_id": None,
                       "would_point_to_successor": False,
                       "cursor": run.get("cursor"), "run_terminal": run.get("terminal")}
    if uncovered:
        next_ = (f"在 {decision_path} 调整 touch_paths 覆盖 facts.uncovered_by_touch_paths 后重新执行 "
                 f"task-replace --task {task_id} --decision {decision_path} --preview")
    else:
        next_ = f"task-replace --task {task_id} --decision {decision_path}"
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
        next_=next_,
        facts={"preview": True, "task": task_id,
               "successor_id": candidate_sid, "successor": candidate_sid,
               "predecessor_prerequisites": list(task.get("prerequisites") or []),
               "successor_prerequisites": list(relation["prerequisites"]),
               "rework_of": task.get("rework_of"),
               "successor_rework_of": task.get("rework_of"),
               "inherited_paths": inherited, "uncovered_by_touch_paths": uncovered,
               "touch_paths": successor_paths,
               "uncommitted": uncommitted,
               "commit_contents": commit_contents,
               "disposition_draft": disposition_draft,
               "decision_draft": decision_draft,
               "shared_missing_references": abandon_preview.get("shared_missing_references") or [],
               "downstream_to_repoint": list(relation["downstream_ids"]),
               "unfinished_rework": relation["unfinished_rework"],
               "run_mapping": run_map,
               "sequence_change": sequence_change,
               "relation_digest": records.plain_digest(relation),
               "decision": decision_path, "paused": bool(task.get("paused")),
               "suspended": bool(task.get("suspended"))})


@contextlib.contextmanager
def _task_replace_locks(ctx, task_id, scope_kind, run, extra_task_ids=None, run_ids=None):
    """替换的锁层：一次扁平获取 deps + 源/S/固定下游/当前下游任务 + 所属实例锁。

    `lock.acquire` 内部对 scopes 字典序排序并一次取齐，无嵌套 AB-BA 顺序；内层
    `_apply_abandon` / `_abandon_resume` 的 `lock.outside` 在 git 提交期间释放同一
    句柄的全部 scope，回锁后重装同一作用域集合，不长期占锁跑 Git 提交。
    """
    from . import lock

    def _current_downstream():
        return {
            other.get("id") for _path, other in iter_tasks(ctx.root, include_archived=False)
            if isinstance(other, dict) and other.get("id") and other.get("id") != task_id
            and task_id in (other.get("prerequisites") or [])
            and eligibility.task_record(other)["indirect_write"]
        }

    scopes = {"deps", f"task:{task_id}"}
    for item in [str(x) for x in (extra_task_ids or []) if x]:
        if item and item != task_id:
            scopes.add(f"task:{item}")
    if scope_kind == "run" and isinstance(run, dict) and run.get("id"):
        scopes.add(f"run:{run.get('id')}")
    for rid in (run_ids or []):
        if rid:
            scopes.add(f"run:{rid}")

    for _attempt in range(8):
        with lock.acquire(ctx.root, holder_hint="task-replace",
                          scopes=sorted(scopes)) as handle:
            # 持 deps 后复扫当前下游：合法前置写者都持 deps，此后集合稳定；
            # 出现未持锁的下游则释放并按并集重取，保证正式写入集合 ⊆ 已持锁集合。
            missing = {f"task:{item}" for item in _current_downstream()
                       if f"task:{item}" not in scopes}
            if not missing:
                yield handle
                return
        scopes |= missing
    raise TaskError("WF_WRITER_BUSY", {
        "reason": "downstream task set kept changing while acquiring task-replace locks",
        "task": task_id,
        "exits": [f"task-replace --task {task_id}"],
    }, next_=f"task-replace --task {task_id}")


def _unlanded_replace_info(task_rec):
    """T 尚未异常归档且存在 task.replace 意图时的固定关系摘要（供 dep/S 守卫共用）。"""
    if not isinstance(task_rec, dict) or task_rec.get("status") == "archived" or task_rec.get("terminal"):
        return None
    intent = _replace_intent(task_rec)
    if intent is None:
        return None
    inputs = intent.get("inputs") or {}
    sid = inputs.get("successor")
    if not sid:
        return None
    relation = inputs.get("relation") if isinstance(inputs.get("relation"), dict) else {}
    prereqs = relation.get("prerequisites")
    if not isinstance(prereqs, list):
        prereqs = [item for item in (task_rec.get("prerequisites") or []) if item != sid]
    return {"task": task_rec.get("id"), "successor": str(sid),
            "prerequisites": list(prereqs), "intent": intent}


def _successor_unlanded_source(root, successor_id, successor_record=None):
    rec = successor_record if isinstance(successor_record, dict) else load_task(root, successor_id)
    if not isinstance(rec, dict):
        return None
    seen = set()
    for entry in (rec.get("attribution") or {}).get("inherited") or []:
        if not isinstance(entry, dict):
            continue
        src_id = entry.get("source_task")
        if not src_id or src_id in seen:
            continue
        seen.add(src_id)
        info = _unlanded_replace_info(load_task(root, src_id))
        if info is not None and info["successor"] == str(successor_id):
            return info
    return None


def _guard_replace_successor_progress(ctx, task_id, task=None):
    """S 推进守卫：仅当来源 T 的业务处置尚未落地（未归档）时阻止 S 抢跑。

    T 已异常归档、只剩记录组待提交时不冻结 S（H02/G02 契约）；只读查询与 PRD 起草
    不调用本守卫，无关任务也不受影响。
    """
    rec = task if isinstance(task, dict) else load_task(ctx.root, task_id)
    info = _successor_unlanded_source(ctx.root, task_id, rec)
    if info is None:
        return
    resume_cmd = f"task-replace --task {info['task']}"
    raise TaskError("WF_ACTION_INCOMPLETE", {
        "reason": "predecessor business disposition of this replacement is not landed yet; "
                  "finish the replacement of the source task before progressing its successor",
        "blocking_source_task": info["task"], "successor": str(task_id),
        "exits": [resume_cmd],
    }, next_=resume_cmd)


def _dep_rm_block_reason(root, task_id, prereq):
    """`dep rm --task X --prereq Y` 被未完成替换守卫拒绝时返回对应来源信息，否则 None。"""
    info = _successor_unlanded_source(root, task_id)
    if info is not None and prereq in info["prerequisites"]:
        return info
    return None


def _guard_dep_during_replace(root, sub, task_id, prereq, task=None, prereq_record=None):
    """未完成替换占有关系面的 dep 增删守卫（调用方须已持 `deps` 与两端任务锁）。"""
    info = None
    if sub == "add":
        info = _unlanded_replace_info(task if isinstance(task, dict) else load_task(root, task_id))
        if info is None:
            info = _unlanded_replace_info(
                prereq_record if isinstance(prereq_record, dict) else load_task(root, prereq))
        if info is None:
            candidate_s = _successor_unlanded_source(root, task_id, task)
            if candidate_s is not None and prereq not in candidate_s["prerequisites"]:
                info = candidate_s
    elif sub == "rm":
        info = _dep_rm_block_reason(root, task_id, prereq)
    if info is None:
        return
    if sub == "add" and prereq == info.get("task"):
        relation = (info.get("intent", {}).get("inputs") or {}).get("relation") or {}
        holder_prereqs = list((task if isinstance(task, dict) else {}).get("prerequisites") or [])
        if (task_id in (relation.get("downstream_ids") or [])
                and prereq not in holder_prereqs
                and info.get("successor") not in holder_prereqs):
            # 允许固定下游恢复被删掉的原 T 前置（前像恢复，不扩大关系面）
            return
    resume_cmd = f"task-replace --task {info['task']}"
    raise TaskError("WF_ACTION_INCOMPLETE", {
        "reason": "dependency relation is owned by an unfinished task.replace intent; "
                  "resume the replacement before changing this edge",
        "blocking_source_task": info["task"], "successor": info["successor"],
        "edge": {"task": task_id, "prereq": prereq}, "operation": sub,
        "exits": [resume_cmd],
    }, next_=resume_cmd)


def _replace_downstream_state(other, task_id, successor_id):
    """下游受控关系四态：target（只指 S）/ preimage（仍指 T）/ conflict / missing。"""
    if not isinstance(other, dict):
        return "missing"
    prereqs = [item for item in (other.get("prerequisites") or []) if item]
    has_t = task_id in prereqs
    has_s = successor_id in prereqs
    if not has_t and has_s:
        return "target"
    if has_t and not has_s:
        return "preimage"
    return "conflict"


def _replace_run_postcondition(run, info, task_id, successor_id, check_cursor=True):
    if not isinstance(run, dict) or not isinstance(info, dict):
        return False
    if run.get("terminal"):
        return True
    if info.get("task_map_step"):
        mapping = (run.get("task_map") or {}).get(info.get("step_id"))
        if (not isinstance(mapping, dict) or mapping.get("task_id") != successor_id
                or task_id not in (mapping.get("superseded_ids") or [])):
            return False
    if info.get("seq_index") is not None:
        sequence = [item for item in (run.get("sequence_changes") or []) if isinstance(item, dict)]
        target_found = any(
            item.get("task_id") == successor_id
            and task_id in (item.get("superseded_ids") or [])
            and (not info.get("seq_resume_was_task") or item.get("resume_task") != task_id)
            for item in sequence)
        leftover_old = any(item.get("task_id") == task_id for item in sequence)
        if not target_found or leftover_old:
            return False
    if check_cursor and not run.get("terminal"):
        if (run.get("cursor") or {}).get("task_id") != successor_id:
            return False
    return True


def _replace_postconditions(ctx, task, relation, preflight_done=True):
    """按真实对象记录计算六个步骤的后置，返回与 REPLACE_STEPS 同序的 `(id, ok)` 列表。"""
    task_id = relation.get("task") or task.get("id")
    sid = str(relation.get("successor") or "")
    t_archived = task.get("status") == "archived" and task.get("terminal") == "abnormal"
    s_dir = task_dir(ctx.root, sid) if sid else None
    s_rec = load_task(ctx.root, sid) if s_dir else None
    create_ok = bool(s_dir and isinstance(s_rec, dict) and s_rec.get("id") == sid
                     and eligibility.task_record(s_rec)["indirect_write"])
    inherit_ok = False
    if create_ok:
        entries = [item for item in ((s_rec.get("attribution") or {}).get("inherited") or [])
                    if isinstance(item, dict) and item.get("source_task") == task_id]
        expected_inherited = list(relation.get("inherited") or [])
        expected_commits = list(relation.get("inherited_commits") or [])
        inherit_ok = bool(
            entries
            and list(entries[0].get("paths") or []) == expected_inherited
            and list(entries[0].get("commits") or []) == expected_commits
            and set(relation.get("prerequisites") or []).issubset(
                set(s_rec.get("prerequisites") or [])))
    downstream_ok = all(
        _replace_downstream_state(load_task(ctx.root, item.get("id")), task_id, sid) == "target"
        for item in (relation.get("downstream") or []))
    info = relation.get("run")
    run_ok = True
    if info:
        from . import runs as runs_mod

        run = runs_mod.load_run(ctx.root, info.get("run_id"))
        run_ok = _replace_run_postcondition(run, info, task_id, sid,
                                            check_cursor=not t_archived)
    return [
        ("preflight", bool(preflight_done)),
        ("create_successor", create_ok),
        ("register_inheritance", inherit_ok),
        ("reconnect_downstream", downstream_ok),
        ("update_run_map", run_ok),
        ("abandon_task", t_archived),
    ]


def _replace_project_action(action, post_pairs):
    """把真实后置投影合并进动作快照（不产生额外 save_task，不引入新 state 枚举）。"""
    projected = dict(action)
    projected["steps"] = [{"id": step_id, "state": "done" if ok else "pending"}
                          for step_id, ok in post_pairs]
    next_step = next((step_id for step_id, ok in post_pairs if not ok), None)
    projected["next_step"] = next_step
    projected["state"] = "done" if next_step is None else "applying"
    return projected


def _find_graph_cycle(graph):
    """全活动图三色 DFS 找任一依赖环（不只查单一起点），返回节点序列或 None。"""
    colour = {}
    stack = []

    def walk(node):
        colour[node] = 1
        stack.append(node)
        for nxt in graph.get(node) or []:
            if nxt not in graph:
                continue
            state = colour.get(nxt, 0)
            if state == 1:
                return stack[stack.index(nxt):] + [nxt]
            if state == 0:
                found = walk(nxt)
                if found:
                    return found
        stack.pop()
        colour[node] = 2
        return None

    for node in sorted(graph):
        if colour.get(node, 0) == 0:
            found = walk(node)
            if found:
                return found
    return None


def _replace_graph_with_plan(root, relation, downstream_prereqs=None):
    graph = _prerequisite_graph(root)
    task_id = relation.get("task")
    sid = relation.get("successor")
    for item in (relation.get("downstream") or []):
        did = item.get("id")
        current = (downstream_prereqs or {}).get(did)
        if current is None and isinstance(item.get("before"), list):
            other = load_task(root, did)
            current = list(other.get("prerequisites") or []) if other else list(item["before"])
        current = list(current or [])
        if did in graph:
            graph[did] = list(dict.fromkeys(sid if p == task_id else p for p in current))
    s_rec = load_task(root, sid) if sid else None
    s_prereqs = set(relation.get("prerequisites") or [])
    if isinstance(s_rec, dict):
        s_prereqs |= set(s_rec.get("prerequisites") or [])
    graph[sid] = [p for p in sorted(s_prereqs) if p and p != sid]
    graph.pop(task_id, None)
    return graph


def _dep_rm_command_allowed(root, holder_id, prereq_id):
    if not holder_id or not prereq_id or holder_id == prereq_id:
        return False
    if _dep_rm_block_reason(root, holder_id, prereq_id) is not None:
        return False
    holder = load_task(root, holder_id)
    return bool(holder and holder.get("status") != "archived" and not holder.get("terminal"))


def _replace_relation_conflict(ctx, task, relation, decision_path=None):
    """纯只读冲突核验：候选全图 DAG、下游受控关系、继任者与实例映射是否允许补齐。

    返回 None（无冲突）或 `{code, facts, next}`。冲突出口给出最小且不丢第三方边的修边
    命令，且每条 `dep` 命令都与 `cmd_dep`（存在性/归档/动态写资格/守卫）及 `task-replace`
    （真实 `--decision` 决定文件）同判；无法机械修复时只给只读诊断出口。
    """
    from . import runs as runs_mod

    root = ctx.root
    task_id = relation.get("task") or task.get("id")
    sid = str(relation.get("successor") or "")
    resume_cmd = (f"task-replace --task {task_id}"
                  + (f" --decision {decision_path}" if decision_path else ""))
    diag_cmd = f"status --task {task_id}"

    s_rec = load_task(root, sid) if sid else None
    if isinstance(s_rec, dict) and not eligibility.task_record(s_rec)["indirect_write"]:
        s_cmd = f"status --task {sid}"
        return {"code": "WF_HISTORY_UNRESOLVED",
                "next": s_cmd,
                "facts": {"reason": "fixed successor record is archived/terminal or not current schema",
                          "task": task_id, "successor": sid,
                          "successor_status": s_rec.get("status"),
                          "successor_terminal": s_rec.get("terminal"),
                          "exits": [s_cmd]}}
    fixed_downstream_ids = list(relation.get("downstream_ids") or [])

    def _dep_cmd_writable(holder_id, prereq_id, op):
        if not holder_id or not prereq_id or holder_id == prereq_id:
            return False
        holder = load_task(root, holder_id)
        if not isinstance(holder, dict) or holder.get("status") == "archived" or holder.get("terminal"):
            return False
        if not eligibility.task_record(holder)["indirect_write"]:
            return False
        if _unlanded_replace_info(holder) is not None:
            return False
        if op == "add":
            prereq = load_task(root, prereq_id)
            if (not isinstance(prereq, dict) or prereq.get("status") == "archived"
                    or prereq.get("terminal")
                    or not eligibility.task_record(prereq)["indirect_write"]):
                return False
            prereq_intent = _unlanded_replace_info(load_task(root, prereq_id))
            if prereq_intent is not None:
                holder_prereqs = list(holder.get("prerequisites") or [])
                restoring = (prereq_id == task_id
                             and holder_id in fixed_downstream_ids
                             and task_id not in holder_prereqs
                             and sid not in holder_prereqs)
                if not restoring:
                    return False
            s_info = _successor_unlanded_source(root, holder_id, holder)
            if s_info is not None and prereq_id not in s_info["prerequisites"]:
                return False
        else:
            if _dep_rm_block_reason(root, holder_id, prereq_id) is not None:
                return False
        rid = holder.get("run_id")
        if not rid and not isinstance(holder.get("independent_resume"), dict):
            for cand_run, _rp in runs_mod.iter_runs(root):
                if not isinstance(cand_run, dict) or cand_run.get("terminal"):
                    continue
                if _task_in_run(holder, holder_id, cand_run.get("id"), cand_run, root):
                    rid = cand_run.get("id")
                    break
        if rid:
            run = runs_mod.load_run(root, rid)
            if not isinstance(run, dict):
                return False
            if run.get("schema_version") != eligibility.RUN_SCHEMA_VERSION:
                return False
            if run.get("terminal"):
                return False
            if run.get("paused") or (run.get("closing") or {}).get("mode"):
                return False
            if not _task_focused(run, run.get("cursor") or {}, holder_id, root):
                return False
        return True

    downstream_prereqs = {}
    downstream_conflicts = []
    repair_cmds = []
    for item in (relation.get("downstream") or []):
        did = item.get("id")
        other = load_task(root, did)
        state = _replace_downstream_state(other, task_id, sid)
        if state == "target":
            downstream_prereqs[did] = list(other.get("prerequisites") or [])
            continue
        if (state == "preimage" and other.get("status") != "archived"
                and not other.get("terminal") and eligibility.task_record(other)["indirect_write"]):
            downstream_prereqs[did] = list(other.get("prerequisites") or [])
            continue
        prereqs = list(other.get("prerequisites") or []) if isinstance(other, dict) else []
        downstream_conflicts.append({
            "task": did, "state": state, "before": item.get("before"),
            "after": item.get("after"), "actual": prereqs,
            "status": (other or {}).get("status") if isinstance(other, dict) else None,
        })
        if task_id in prereqs and sid in prereqs:
            # 同时指 T 与 S：删 T 保 S，最小且保留其他前置
            cmd = f"dep rm --task {did} --prereq {task_id}"
            if _dep_cmd_writable(did, task_id, "rm") and cmd not in repair_cmds:
                repair_cmds.append(cmd)
        elif task_id not in prereqs and sid not in prereqs:
            if isinstance(s_rec, dict):
                cmd = f"dep add --task {did} --prereq {sid}"
                probe_graph = _prerequisite_graph(root)
                if did in probe_graph and sid in probe_graph:
                    probe_graph[did] = list(dict.fromkeys(list(probe_graph[did]) + [sid]))
                if (_dep_cmd_writable(did, sid, "add")
                        and not _find_graph_cycle(probe_graph) and cmd not in repair_cmds):
                    repair_cmds.append(cmd)
            elif did in fixed_downstream_ids:
                # S 尚未发布：恢复固定下游的原 T 前置（前像），不扩大关系面
                cmd = f"dep add --task {did} --prereq {task_id}"
                if _dep_cmd_writable(did, task_id, "add") and cmd not in repair_cmds:
                    repair_cmds.append(cmd)
    if downstream_conflicts:
        exits = (repair_cmds + [resume_cmd]) if repair_cmds else [diag_cmd]
        next_ = repair_cmds[0] if repair_cmds else diag_cmd
        return {"code": "WF_SEMANTIC_DECISION",
                "next": next_,
                "facts": {
                    "reason": "downstream dependency relation conflicts with the fixed replace intent",
                    "task": task_id, "successor": sid,
                    "conflicting_downstream": downstream_conflicts,
                    "repair_commands": repair_cmds, "exits": exits,
                }}
    graph = _replace_graph_with_plan(root, relation, downstream_prereqs)
    cycle = _find_graph_cycle(graph)
    if cycle:
        disk_prereqs = {}
        for _p, doc in iter_tasks(root, include_archived=False):
            if isinstance(doc, dict) and doc.get("id"):
                disk_prereqs[doc["id"]] = list(doc.get("prerequisites") or [])
        exits = []
        for index in range(len(cycle) - 1):
            holder_id, prereq_id = cycle[index], cycle[index + 1]
            if prereq_id not in (disk_prereqs.get(holder_id) or []):
                continue
            cmd = f"dep rm --task {holder_id} --prereq {prereq_id}"
            if _dep_cmd_writable(holder_id, prereq_id, "rm") and cmd not in exits:
                exits.append(cmd)
        repair_cycle = list(exits)
        edges = [{"task": cycle[i], "prereq": cycle[i + 1]} for i in range(len(cycle) - 1)]
        if repair_cycle:
            exits.append(resume_cmd)
        else:
            exits = [diag_cmd]
        return {"code": "WF_DEPENDENCY_UNMET",
                "next": repair_cycle[0] if repair_cycle else diag_cmd,
                "facts": {
                    "reason": "candidate dependency graph has a cycle after planned reconnect",
                    "task": task_id, "successor": sid, "cycle": cycle,
                    "conflicting_edges": edges, "repair_commands": repair_cycle, "exits": exits,
                }}
    info = relation.get("run")
    if info:
        run = runs_mod.load_run(root, info.get("run_id"))
        if not isinstance(run, dict):
            locate_cmd = f"run locate --run {info.get('run_id')}"
            return {"code": "WF_HISTORY_UNRESOLVED",
                    "next": locate_cmd,
                    "facts": {"reason": "instance record for fixed run mapping is missing",
                              "task": task_id, "run": info.get("run_id"), "exits": [locate_cmd]}}
        if not run.get("terminal"):
            mapping = ((run.get("task_map") or {}).get(info.get("step_id"))
                       if info.get("task_map_step") else None)
            map_bad = bool(info.get("task_map_step")
                           and (not isinstance(mapping, dict)
                                or mapping.get("task_id") not in (task_id, sid)))
            sequence = list(run.get("sequence_changes") or [])
            seq_chosen = (_select_replace_seq_entry(sequence, info, task_id, sid)
                          if info.get("seq_index") is not None else None)
            seq_bad = bool(info.get("seq_index") is not None
                           and (not isinstance(seq_chosen, dict)
                                or seq_chosen.get("task_id") not in (task_id, sid)))
            if map_bad or seq_bad:
                locate_cmd = f"run locate --run {info.get('run_id')}"
                return {"code": "WF_SEMANTIC_DECISION",
                        "next": locate_cmd,
                        "facts": {"reason": "instance mapping entry diverged from fixed replace preimage/postimage",
                                  "task": task_id, "run": info.get("run_id"),
                                  "step_id": info.get("step_id"),
                                  "mapped_task": mapping.get("task_id") if isinstance(mapping, dict) else None,
                                  "exits": [locate_cmd]}}
    return None


def _replace_stage(ctx, task, intent):
    """纯只读阶段推导（不读步骤标签，不改任何记录或 Git）：
    settled / business_landed_record_pending / partially_applied / not_started / conflicted。
    """
    if not isinstance(task, dict):
        return "not_started"
    if task.get("status") == "archived" or task.get("terminal"):
        settlement = settlement_facts(ctx.root, task)
        if settlement.get("settled") and not settlement.get("violation"):
            return "settled"
        if settlement.get("violation") or settlement.get("unverifiable"):
            return "conflicted"
        return "business_landed_record_pending"
    if intent is None:
        return "not_started"
    relation = (intent.get("inputs") or {}).get("relation")
    if not isinstance(relation, dict) or not relation.get("successor"):
        return "conflicted"
    if _replace_relation_conflict(ctx, task, relation) is not None:
        return "conflicted"
    post = dict(_replace_postconditions(ctx, task, relation, preflight_done=True))
    if (task.get("successor_id") == relation.get("successor")
            or any(post.get(step) for step in ("create_successor", "register_inheritance",
                                               "reconnect_downstream", "update_run_map"))):
        return "partially_applied"
    return "not_started"


def _replace_sync_successor(ctx, task, relation, decision):
    """同步 S 的固定前置与继承元数据：已是目标则跳过 save_task（revision 不涨）。"""
    sid = str(relation["successor"])
    task_id = relation["task"]
    s_dir = task_dir(ctx.root, sid)
    s_rec = load_task(ctx.root, sid)
    if not s_dir or not isinstance(s_rec, dict):
        raise TaskError("WF_TARGET_MISSING", {"reason": "successor record missing after publish",
                                              "task": task_id, "successor": sid},
                        next_=f"task-replace --task {task_id}")
    if not eligibility.task_record(s_rec)["indirect_write"]:
        s_cmd = f"status --task {sid}"
        raise TaskError("WF_HISTORY_UNRESOLVED", {
            "reason": "fixed successor record is archived/terminal or not current schema",
            "task": task_id, "successor": sid,
            "status": s_rec.get("status"), "terminal": s_rec.get("terminal"),
            "exits": [s_cmd]}, next_=s_cmd)
    current_prereqs = list(s_rec.get("prerequisites") or [])
    desired_prereqs = list(current_prereqs)
    for item in (relation.get("prerequisites") or []):
        if item not in desired_prereqs:
            desired_prereqs.append(item)
    target_entry = {"source_task": task_id,
                    "paths": list(relation.get("inherited") or []),
                    "commits": list(relation.get("inherited_commits") or []),
                    "decision": decision}
    old_attr = s_rec.get("attribution") if isinstance(s_rec.get("attribution"), dict) else {}
    old_inherited = [dict(item) for item in (old_attr.get("inherited") or []) if isinstance(item, dict)]
    new_inherited = [target_entry if item.get("source_task") == task_id else item
                     for item in old_inherited]
    if not any(item.get("source_task") == task_id for item in old_inherited):
        new_inherited.append(target_entry)
    if desired_prereqs == current_prereqs and new_inherited == old_inherited:
        return s_dir, s_rec
    updated = dict(s_rec, prerequisites=desired_prereqs,
                   attribution={"decisions": list(old_attr.get("decisions") or []),
                                "inherited": new_inherited})
    saved = save_task(ctx.root, s_dir, updated)
    return s_dir, saved


def _select_replace_seq_entry(sequence, info, task_id, successor_id):
    """按固定快照定位 sequence_changes 目标条目（预检冲突与执行共用同一选择判据）。"""
    idx = info.get("seq_index")
    if isinstance(idx, int) and 0 <= idx < len(sequence) and isinstance(sequence[idx], dict) \
            and sequence[idx].get("task_id") in (task_id, successor_id):
        return sequence[idx]
    return next((item for item in sequence if isinstance(item, dict)
                 and item.get("task_id") == task_id), None)


def _replace_run_mapping_apply(ctx, info, task_id, successor_id, task=None):
    """实例 task_map/sequence_changes/cursor 幂等更新：已是同动作后像或实例已终止则跳过写。"""
    from . import runs as runs_mod

    run_id = info.get("run_id")
    run = runs_mod.load_run(ctx.root, run_id)
    if not isinstance(run, dict):
        raise TaskError("WF_HISTORY_UNRESOLVED", {"reason": "run record missing for replace mapping",
                                                  "run": run_id, "task": task_id},
                        next_=f"run locate --run {run_id}")
    if run.get("terminal") or (isinstance(task, dict) and task.get("independent_resume")):
        return False
    if _replace_run_postcondition(run, info, task_id, successor_id, check_cursor=True):
        return False
    task_map = dict(run.get("task_map") or {})
    sequence = [dict(item) if isinstance(item, dict) else item
                for item in (run.get("sequence_changes") or [])]
    if info.get("task_map_step"):
        step_id = info.get("step_id")
        entry = task_map.get(step_id)
        if not isinstance(entry, dict) or entry.get("task_id") not in (task_id, successor_id):
            raise TaskError("WF_SEMANTIC_DECISION",
                            {"reason": "instance task_map entry diverged from replace preimage/postimage",
                             "run": run_id, "step_id": step_id,
                             "exits": [f"run locate --run {run_id}"]},
                            next_=f"run locate --run {run_id}")
        updated_entry = dict(entry)
        superseded = list(updated_entry.get("superseded_ids") or [])
        if task_id not in superseded:
            superseded.append(task_id)
        updated_entry["superseded_ids"] = superseded
        updated_entry["task_id"] = successor_id
        task_map[step_id] = updated_entry
    step_cursor = info.get("step_id")
    if info.get("seq_index") is not None:
        seq = run.get("sequence_changes") or []
        chosen = _select_replace_seq_entry(sequence, info, task_id, successor_id)
        if chosen is None:
            raise TaskError("WF_SEMANTIC_DECISION",
                            {"reason": "sequence_changes rework entry missing during replace",
                             "run": run_id, "exits": [f"run locate --run {run_id}"]},
                            next_=f"run locate --run {run_id}")
        superseded = list(chosen.get("superseded_ids") or [])
        if task_id not in superseded:
            superseded.append(task_id)
        chosen["superseded_ids"] = superseded
        chosen["task_id"] = successor_id
        if chosen.get("resume_task") == task_id or info.get("seq_resume_was_task"):
            chosen["resume_task"] = successor_id
        if not chosen.get("step_id"):
            chosen["step_id"] = step_cursor
        step_cursor = chosen.get("step_id") or step_cursor
    cursor = run.get("cursor") or {}
    new_cursor = {"step_id": step_cursor or cursor.get("step_id"), "task_id": successor_id}
    if (task_map != (run.get("task_map") or {})
            or sequence != (run.get("sequence_changes") or [])
            or new_cursor != (run.get("cursor") or {})):
        runs_mod.save_run(ctx.root, dict(run, task_map=task_map,
                                         sequence_changes=sequence, cursor=new_cursor))
        return True
    return False


def _replace_result_context(ctx, task, intent_or_inputs, relation=None):
    """汇总替换回执的兼容 facts 片段（S 目录、继承、下游、实例更新事实）。"""
    inputs = ((intent_or_inputs or {}).get("inputs")
              if isinstance(intent_or_inputs, dict) and "inputs" in intent_or_inputs
              else (intent_or_inputs or {}))
    relation = relation or inputs.get("relation") or {}
    sid = relation.get("successor") or inputs.get("successor") or task.get("successor_id")
    s_dir_abs = task_dir(ctx.root, sid) if sid else None
    directory_rel = (os.path.relpath(s_dir_abs, str(ctx.root)).replace(os.sep, "/")
                     if s_dir_abs else
                     join(TASKS_REL, dir_name(str(sid), "task")) if sid else None)
    inherited = list(relation.get("inherited") if relation.get("inherited") is not None
                     else (inputs.get("inherited") or []))
    repointed = list(relation.get("downstream_ids") or [])
    run_info = relation.get("run")
    return sid, directory_rel, inherited, repointed, bool(run_info)


def _replace_completed_result(ctx, task, intent, resumed=True, phase="settled"):
    sid, directory_rel, inherited, repointed, run_flag = _replace_result_context(
        ctx, task, intent)
    settlement = settlement_facts(ctx.root, task)
    persisted = bool(settlement.get("settled"))
    facts = {"task": task.get("id"), "successor": sid, "directory": directory_rel,
             "inherited": inherited, "repointed": repointed,
             "run_mapping_updated": run_flag, "abandoned": True,
             "terminal": task.get("terminal") or "abnormal",
             "record_persisted": persisted, "resumed": bool(resumed),
             "phase": phase}
    return codes.result(
        "WF_OK", object={"id": task.get("id"), "name": task.get("title")},
        position_=codes.position(scope="task", phase="finish", task_id=task.get("id"),
                                 action_id=(task.get("action") or {}).get("id"),
                                 action_state=(task.get("action") or {}).get("state")),
        next_=_archive_next(ctx, task), facts=facts)


def _replace_enrich_error(exc, ctx, task_id, relation=None, decision_path=None, resume_cmd=None):
    """统一替换内部错误的事实与出口：优先给可直接传给 CLI 的子命令（不带 `wf ` 前缀或占位符）。"""
    facts = dict(getattr(exc, "facts", None) or {})
    relation = relation if isinstance(relation, dict) else {}
    sid = facts.get("successor") or relation.get("successor")
    facts.setdefault("task", task_id)
    if sid:
        facts["successor"] = sid
        s_dir_abs = task_dir(ctx.root, sid)
        if s_dir_abs and not facts.get("directory"):
            facts["directory"] = os.path.relpath(s_dir_abs, str(ctx.root)).replace(os.sep, "/")
    if relation.get("inherited") is not None:
        facts.setdefault("inherited", list(relation.get("inherited") or []))
    if relation.get("downstream_ids") is not None:
        facts.setdefault("repointed", list(relation.get("downstream_ids") or []))
    original_exits = [str(item) for item in (facts.get("exits") or []) if isinstance(item, str)]
    resume_cmd = (resume_cmd or (f"task-replace --task {task_id}"
                                 + (f" --decision {decision_path}" if decision_path else "")))
    preview_cmd = (f"task-replace --task {task_id} --decision {decision_path} --preview"
                   if decision_path else None)

    if facts.get("violation") or facts.get("proven_violation"):
        facts["exits"] = list(dict.fromkeys(["inspect"] + original_exits))
        exc.next = "inspect"
    elif exc.code == "WF_HISTORY_UNRESOLVED":
        facts["exits"] = ["inspect"] + [item for item in original_exits if item != "inspect"]
        exc.next = "inspect"
    else:
        cmd_exits = [resume_cmd]
        if preview_cmd and facts.get("stage") == "abandon.changes":
            cmd_exits.append(preview_cmd)
        prose = []
        for item in original_exits:
            if "run terminate" in item or "task-abandon" in item:
                continue
            if item not in cmd_exits and item not in prose:
                prose.append(item)
        facts["exits"] = cmd_exits + prose
        reason_text = str(facts.get("reason") or "")
        content_stale = facts.get("stage") == "abandon.changes" and (
            "delivery content changed" in reason_text or bool(facts.get("changed")))
        exc.next = preview_cmd if (content_stale and preview_cmd) else resume_cmd
    exc.facts = facts
    return exc


def _replace_cancel_plan(task_id, task, intent):
    """撤回前的权威形状校验：必须存在 task.replace 的 pending_operation 固定计划、
    完整 prior_state 与可枚举的 relation/run/downstream；否则 fail-closed 零写入。"""
    diag = f"status --task {task_id}"
    pending = _pending_operation(task)
    plan = (pending or {}).get("plan") if isinstance(pending, dict) else None
    if (not isinstance(pending, dict) or pending.get("operation") != "task.replace"
            or not isinstance(plan, dict) or not isinstance(plan.get("segments"), dict)):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "cancel requires the authoritative pending_operation task.replace plan with fixed segments",
            "task": task_id, "exits": ["inspect"]}, next_="inspect")
    inputs = intent.get("inputs") or {}
    relation = inputs.get("relation") if isinstance(inputs.get("relation"), dict) else {}
    if (not isinstance(relation, dict) or not relation.get("successor")
            or not isinstance(relation.get("downstream"), list)):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "persisted task.replace intent lacks fixed candidate relation fields",
            "task": task_id, "action": intent.get("id"), "exits": [diag]}, next_=diag)
    run_info = relation.get("run")
    if run_info is not None and not isinstance(run_info, dict):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "persisted task.replace relation has invalid run info",
            "task": task_id, "action": intent.get("id"), "exits": [diag]}, next_=diag)
    for item in relation.get("downstream") or []:
        if not isinstance(item, dict) or not item.get("id"):
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "persisted task.replace relation has invalid downstream entry",
                "task": task_id, "action": intent.get("id"), "exits": [diag]}, next_=diag)
    prior_state = inputs.get("prior_state")
    if (not isinstance(prior_state, dict)
            or any(key not in prior_state for key in REPLACE_PRIOR_STATE_KEYS)):
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "persisted task.replace intent lacks complete prior T state for cancel",
            "task": task_id, "action": intent.get("id"), "exits": [diag]}, next_=diag)
    return inputs, relation, prior_state, plan


def _replace_cancel(ctx, task_id, decision, decision_path=None):
    """人签撤回未落地的 task.replace 意图：恢复 T 原状态与受控关系，剥离 S 的来源/实例绑定。

    只允许 T 未归档且固定业务计划 `not_landed` 时执行；先对 T/S/固定下游/实例映射做全量
    只读校验，任一对象处于不可安全恢复状态时零写入拒绝并给只读诊断出口。写入顺序为
    实例映射 → 下游 → S → T（T 最后，保证中途崩溃后重入仍能凭 T 上的意图继续撤回）。
    S 不删除（保留其 PRD/草稿），只清来源与实例绑定，使其成为可独立处置的普通任务。
    """
    from . import decisions as decisions_mod

    task = _load_or_fail(ctx, task_id)
    if not decisions_mod.decision_binds_task(decision, task_id):
        guidance = (f"task-replace --task {task_id} --decision {decision_path}"
                    if decision_path else f"status --task {task_id}")
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "cancel decision does not bind this task through its structured `task`",
            "task": task_id, "decision_task": decision.get("task"),
            "subject": decision.get("subject"), "exits": [guidance]}, next_=guidance)
    intent = _replace_intent(task)
    if intent is None:
        diag = f"status --task {task_id}"
        raise TaskError("WF_USAGE_INVALID", {
            "reason": "no unlanded task.replace intent to cancel",
            "task": task_id, "exits": [diag]}, next_=diag)
    if task.get("status") == "archived" or task.get("terminal"):
        resume_cmd = f"task-replace --task {task_id}"
        raise TaskError("WF_ACTION_INCOMPLETE", {
            "reason": "replacement already landed or archived; finish it instead of canceling",
            "task": task_id, "status": task.get("status"), "terminal": task.get("terminal"),
            "exits": [resume_cmd]}, next_=resume_cmd)
    inputs, relation, prior_state, plan_old = _replace_cancel_plan(task_id, task, intent)
    landing = _plan_irreversible_landing_detail(ctx.root, plan_old, task_id, task=task)["state"]
    if landing != "not_landed":
        if landing == "landed":
            resume_cmd = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "original business commit already landed; finish the fixed operation instead of canceling",
                "task": task_id, "landing_state": landing, "exits": [resume_cmd]},
                next_=resume_cmd)
        diag = "inspect"
        raise TaskError("WF_HISTORY_UNRESOLVED" if landing == "unknown" else "WF_PERSISTENCE_FAILED", {
            "reason": "cannot cancel an unverifiable or violating business commit",
            "task": task_id, "landing_state": landing, "exits": [diag]}, next_=diag)
    successor_id = str(inputs.get("successor") or relation.get("successor") or "")
    if not successor_id:
        diag = f"status --task {task_id}"
        raise TaskError("WF_RECORD_INVALID", {
            "reason": "persisted task.replace intent lacks successor identity",
            "task": task_id, "exits": [diag]}, next_=diag)
    _scope_kind, _run, holder = task_write_entry(ctx, task_id, resume=("task.replace",))
    fixed_run_id = (relation.get("run") or {}).get("run_id") or task.get("run_id")
    extra_lock_tasks = [successor_id] + [str(item) for item in (relation.get("downstream_ids") or []) if item]
    with _task_replace_locks(ctx, task_id, _scope_kind, _run,
                             extra_task_ids=extra_lock_tasks,
                             run_ids=[fixed_run_id] if fixed_run_id else None) as cancel_lock:
        holder = action_holder(ctx)[1]
        path = _require_task_dir(ctx, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_instance_state(ctx, task_id, allow_cursor=True, allow_archived=True,
                                stage="task-replace.cancel.lock", run_id=fixed_run_id)
        intent = _replace_intent(task)
        if intent is None:
            diag = f"status --task {task_id}"
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "no unlanded task.replace intent to cancel",
                "task": task_id, "exits": [diag]}, next_=diag)
        if task.get("status") == "archived" or task.get("terminal"):
            resume_cmd = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "replacement already landed or archived; finish it instead of canceling",
                "task": task_id, "status": task.get("status"), "terminal": task.get("terminal"),
                "exits": [resume_cmd]}, next_=resume_cmd)
        inputs, relation, prior_state, plan_old = _replace_cancel_plan(task_id, task, intent)
        landing = _plan_irreversible_landing_detail(ctx.root, plan_old, task_id, task=task)["state"]
        if landing != "not_landed":
            if landing == "landed":
                resume_cmd = f"task-replace --task {task_id}"
                raise TaskError("WF_ACTION_INCOMPLETE", {
                    "reason": "original business commit already landed; finish the fixed operation instead of canceling",
                    "task": task_id, "landing_state": landing, "exits": [resume_cmd]},
                    next_=resume_cmd)
            diag = "inspect"
            raise TaskError("WF_HISTORY_UNRESOLVED" if landing == "unknown" else "WF_PERSISTENCE_FAILED", {
                "reason": "cannot cancel an unverifiable or violating business commit",
                "task": task_id, "landing_state": landing, "exits": [diag]}, next_=diag)
        successor_id = str(inputs.get("successor") or relation.get("successor") or "")

        # ---- 全量只读校验：任何对象不可安全恢复都在首个写入前拒绝 ----
        run_plan = None
        info = relation.get("run")
        if info and not (isinstance(task, dict) and task.get("independent_resume")):
            from . import runs as runs_mod

            run = runs_mod.load_run(ctx.root, info.get("run_id"))
            if not isinstance(run, dict):
                locate_cmd = f"run locate --run {info.get('run_id')}"
                raise TaskError("WF_HISTORY_UNRESOLVED", {
                    "reason": "run record missing for replace cancel",
                    "task": task_id, "run": info.get("run_id"), "exits": [locate_cmd]},
                    next_=locate_cmd)
            if not run.get("terminal"):
                task_map = dict(run.get("task_map") or {})
                sequence = [dict(item) if isinstance(item, dict) else item
                            for item in (run.get("sequence_changes") or [])]
                if info.get("task_map_step"):
                    step_id = info.get("step_id")
                    entry = task_map.get(step_id)
                    if not isinstance(entry, dict) or entry.get("task_id") not in (task_id, successor_id):
                        locate_cmd = f"run locate --run {info.get('run_id')}"
                        raise TaskError("WF_SEMANTIC_DECISION", {
                            "reason": "instance task_map entry diverged from replace preimage/postimage",
                            "task": task_id, "run": info.get("run_id"), "step_id": step_id,
                            "exits": [locate_cmd]}, next_=locate_cmd)
                    if entry.get("task_id") == successor_id:
                        updated_entry = dict(entry)
                        updated_entry["superseded_ids"] = [
                            item for item in (updated_entry.get("superseded_ids") or [])
                            if item != task_id]
                        updated_entry["task_id"] = task_id
                        task_map[step_id] = updated_entry
                if info.get("seq_index") is not None:
                    chosen = _select_replace_seq_entry(sequence, info, task_id, successor_id)
                    if not isinstance(chosen, dict) or chosen.get("task_id") not in (task_id, successor_id):
                        locate_cmd = f"run locate --run {info.get('run_id')}"
                        raise TaskError("WF_SEMANTIC_DECISION", {
                            "reason": "sequence_changes rework entry diverged from replace preimage/postimage",
                            "task": task_id, "run": info.get("run_id"),
                            "exits": [locate_cmd]}, next_=locate_cmd)
                    if chosen.get("task_id") == successor_id:
                        chosen["superseded_ids"] = [
                            item for item in (chosen.get("superseded_ids") or [])
                            if item != task_id]
                        chosen["task_id"] = task_id
                        if chosen.get("resume_task") == successor_id:
                            chosen["resume_task"] = task_id
                cursor = run.get("cursor") or {}
                new_cursor = dict(cursor)
                if new_cursor.get("task_id") == successor_id:
                    new_cursor["task_id"] = task_id
                elif new_cursor.get("task_id") not in (None, task_id):
                    locate_cmd = f"run locate --run {info.get('run_id')}"
                    raise TaskError("WF_SEMANTIC_DECISION", {
                        "reason": "instance cursor diverged from replace preimage/postimage",
                        "task": task_id, "run": info.get("run_id"),
                        "cursor": cursor, "exits": [locate_cmd]}, next_=locate_cmd)
                if (task_map != (run.get("task_map") or {})
                        or sequence != (run.get("sequence_changes") or [])
                        or new_cursor != cursor):
                    run_plan = dict(run, task_map=task_map, sequence_changes=sequence,
                                    cursor=new_cursor)
        downstream_updates = []
        for item in (relation.get("downstream") or []):
            did = item.get("id") if isinstance(item, dict) else None
            if not did:
                continue
            other = load_task(ctx.root, did)
            if not isinstance(other, dict):
                diag = f"status --task {did}"
                raise TaskError("WF_HISTORY_UNRESOLVED", {
                    "reason": "fixed downstream record missing for replace cancel",
                    "task": task_id, "downstream": did, "exits": [diag]}, next_=diag)
            prereqs = list(other.get("prerequisites") or [])
            if successor_id in prereqs:
                if not eligibility.task_record(other)["indirect_write"]:
                    diag = f"status --task {did}"
                    raise TaskError("WF_HISTORY_UNRESOLVED", {
                        "reason": "fixed downstream is frozen and still references the successor",
                        "task": task_id, "downstream": did, "exits": [diag]}, next_=diag)
                new_prereqs = []
                for value in prereqs:
                    mapped = task_id if value == successor_id else value
                    if mapped not in new_prereqs:
                        new_prereqs.append(mapped)
                if new_prereqs != prereqs:
                    downstream_updates.append((did, other, new_prereqs))
        s_dir = task_dir(ctx.root, successor_id)
        s_rec = load_task(ctx.root, successor_id) if s_dir else None
        s_detach = None
        if s_dir:
            if not isinstance(s_rec, dict):
                diag = f"status --task {successor_id}"
                raise TaskError("WF_HISTORY_UNRESOLVED", {
                    "reason": "fixed successor record missing or invalid for replace cancel",
                    "task": task_id, "successor": successor_id, "exits": [diag]}, next_=diag)
            inherited = [dict(item) for item in
                         ((s_rec.get("attribution") or {}).get("inherited") or [])
                         if isinstance(item, dict)]
            linked = [item for item in inherited if item.get("source_task") == task_id]
            if linked:
                if not eligibility.task_record(s_rec)["indirect_write"]:
                    diag = f"status --task {successor_id}"
                    raise TaskError("WF_HISTORY_UNRESOLVED", {
                        "reason": "fixed successor is archived/terminal and cannot be detached",
                        "task": task_id, "successor": successor_id,
                        "successor_status": s_rec.get("status"), "exits": [diag]}, next_=diag)
                if s_rec.get("pending_operation") is not None:
                    diag = f"status --task {successor_id}"
                    raise TaskError("WF_ACTION_INCOMPLETE", {
                        "reason": "fixed successor has its own pending operation; dispose it before canceling",
                        "task": task_id, "successor": successor_id, "exits": [diag]}, next_=diag)
                if s_rec.get("successor_id"):
                    diag = f"status --task {successor_id}"
                    raise TaskError("WF_HISTORY_UNRESOLVED", {
                        "reason": "fixed successor itself has a successor record",
                        "task": task_id, "successor": successor_id, "exits": [diag]}, next_=diag)
                remaining = [item for item in inherited if item.get("source_task") != task_id]
                s_detach = dict(
                    s_rec,
                    attribution={"decisions": list((s_rec.get("attribution") or {}).get("decisions") or []),
                                 "inherited": remaining},
                    rework_of=None, run_id=None)

        # ---- 写入：实例映射 → 下游 → S → T（T 最后） ----
        run_changed = False
        if run_plan is not None:
            from . import runs as runs_mod

            runs_mod.save_run(ctx.root, run_plan)
            run_changed = True
        for did, other, new_prereqs in downstream_updates:
            save_task(ctx.root, task_dir(ctx.root, did), dict(other, prerequisites=new_prereqs))
        if s_detach is not None:
            save_task(ctx.root, s_dir, s_detach)
        restored = dict(task)
        for key in REPLACE_PRIOR_STATE_KEYS:
            restored[key] = prior_state[key]
        restored = save_task(ctx.root, path, restored)
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": restored.get("title")},
            position_=codes.position(scope="task", phase=restored.get("phase"), task_id=task_id,
                                     action_id=(restored.get("action") or {}).get("id"),
                                     action_state=(restored.get("action") or {}).get("state")),
            next_=f"status --task {task_id}",
            facts={"task": task_id, "successor": successor_id, "canceled": True,
                   "successor_disposition": ("detached" if s_detach is not None
                                             else ("absent" if not s_dir else "unchanged")),
                   "restored_downstream": [did for did, _other, _new in downstream_updates],
                   "run_mapping_restored": run_changed})


def cmd_task_replace(ctx, args):
    """替换（机制稿 §6.3、设计稿 §5.6）：单一固定意图 + 统一候选关系 + 幂等前向恢复。"""
    from . import cli, paths as paths_mod

    task_id = args.value("--task")
    decision_path = args.value("--decision")
    if not task_id:
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "task-replace requires --task <id> --decision <path>"})
    if args.flag("--preview"):
        if not decision_path:
            raise TaskError("WF_USAGE_INVALID",
                            {"reason": "task-replace --preview requires --decision <path>"})
        decisions = cli._load_decision(decision_path)
        if not decisions:
            raise TaskError("WF_RECORD_INVALID", {"reason": "replace decision file is empty",
                                                  "task": task_id})
        decision = decisions[0]
        if str(decision.get("choice") or "") in REPLACE_CANCEL_CHOICES:
            cancel_cmd = f"task-replace --task {task_id} --decision {decision_path}"
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "cancel decision does not take --preview",
                "task": task_id, "exits": [cancel_cmd]}, next_=cancel_cmd)
        if str(decision.get("choice") or "") not in REPLACE_CHOICES:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "replace decision choice must be 替换/replace or 撤回/cancel",
                             "got": decision.get("choice"),
                             "accepted": list(REPLACE_CHOICES) + list(REPLACE_CANCEL_CHOICES)})
        successor_paths = [path for path in (decision.get("touch_paths") or [])
                           if isinstance(path, str)]
        task = _load_or_fail(ctx, task_id)
        blocked = _replace_applicability(ctx, task, successor_paths,
                                         intent=_replace_intent(task))
        if blocked:
            raise TaskError(blocked[0], blocked[1], next_=blocked[2])
        _replace_binding_error(ctx, task, decision, task_id, decision_path=decision_path)
        return _replace_preview(ctx, task, decision, successor_paths, decision_path)

    # 已完全结清的快速只读出口：在任何决定文件读取、写入口定位与 save_task 之前返回。
    _probe = _load_or_fail(ctx, task_id)
    _probe_intent = _replace_intent(_probe)
    if (_probe_intent is not None and _probe.get("status") == "archived"
            and _probe.get("terminal") == "abnormal"):
        _settle = settlement_facts(ctx.root, _probe)
        if _settle.get("settled") and not _settle.get("violation"):
            _cancel_peek = False
            if decision_path:
                try:
                    _peek_decisions = cli._load_decision(decision_path)
                except cli.CliError:
                    _peek_decisions = None
                if _peek_decisions and str(_peek_decisions[0].get("choice") or "") in REPLACE_CANCEL_CHOICES:
                    _cancel_peek = True
            if not _cancel_peek:
                return _replace_completed_result(ctx, _probe, _probe_intent,
                                                 resumed=True, phase="settled")

    resume_cmd = (f"task-replace --task {task_id}"
                  + (f" --decision {decision_path}" if decision_path else ""))
    if not decision_path:
        _stored_decisions = _replace_decisions_from_inputs((_probe_intent or {}).get("inputs") or {})
        if not _stored_decisions:
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "task-replace requires --task <id> --decision <path> when no intent is stored",
                "task": task_id,
                "exits": [f"提供 choice=替换 且含 touch_paths 的决定 JSON 文件路径后重跑 "
                          f"task-replace --task {task_id} --decision 该路径"],
            }, next_=f"提供含 touch_paths 的替换决定文件路径后重跑 task-replace --task {task_id} --decision 该路径")
        decisions = list(_stored_decisions)
    else:
        decisions = cli._load_decision(decision_path)
    if not decisions:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "replace decision file is empty", "task": task_id})
    decision = decisions[0]
    if str(decision.get("choice") or "") in REPLACE_CANCEL_CHOICES:
        return _replace_cancel(ctx, task_id, decision, decision_path)
    if str(decision.get("choice") or "") not in REPLACE_CHOICES:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "replace decision choice must be 替换/replace or 撤回/cancel",
                         "got": decision.get("choice"),
                         "accepted": list(REPLACE_CHOICES) + list(REPLACE_CANCEL_CHOICES)})
    successor_paths = [path for path in (decision.get("touch_paths") or []) if isinstance(path, str)]

    # 在取锁前确定候选 S id（重入用固定 S id；首次优先采用预览固定的合法 id），
    # 使扁平锁同时包含 task:<candidate_sid>，杜绝在锁外写继任者。
    if _probe_intent is not None and _probe_intent["inputs"].get("successor"):
        planned_sid = str(_probe_intent["inputs"]["successor"])
    else:
        req_sid = (decision.get("successor_id")
                   if isinstance(decision.get("successor_id"), str)
                   and re.match(r"^\d{4}-[0-9a-f]{32}$", decision["successor_id"])
                   else None)
        planned_sid = req_sid or new_task_id()

    _scope_kind, _run, holder = task_write_entry(ctx, task_id, resume=("task.replace",))
    extra_lock_tasks = [planned_sid]
    fixed_run_id = _probe.get("run_id")
    if _probe_intent is not None:
        _probe_relation = (_probe_intent.get("inputs") or {}).get("relation") or {}
        extra_lock_tasks.extend(_probe_relation.get("downstream_ids") or [])
        fixed_run_id = fixed_run_id or (_probe_relation.get("run") or {}).get("run_id")
    preview_cmd = (f"task-replace --task {task_id} --decision {decision_path} --preview"
                   if decision_path else None)
    preview_or_guidance = preview_cmd or (
        "用 task-replace --preview 重新预览并确认扩大后的 touch_paths 决定")

    with _task_replace_locks(ctx, task_id, _scope_kind, _run,
                             extra_task_ids=extra_lock_tasks,
                             run_ids=[fixed_run_id] if fixed_run_id else None) as replace_lock:
        holder = action_holder(ctx)[1]
        path = _require_task_dir(ctx, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_instance_state(ctx, task_id, allow_cursor=True,
                                allow_archived=True, stage="task-replace.lock",
                                run_id=fixed_run_id)
        intent = _replace_intent(task)
        if task.get("status") == "archived" or task.get("terminal"):
            # 已归档 T 的业务处置与关系已落定：绝不重跑下游/实例写入或业务放弃。
            blocked = _replace_applicability(ctx, task, successor_paths, intent=intent)
            if blocked:
                raise TaskError(blocked[0], blocked[1], next_=blocked[2])
            stage = _replace_stage(ctx, task, intent)
            try:
                if stage == "settled":
                    return _replace_completed_result(ctx, task, intent or {"inputs": {}},
                                                     resumed=True, phase="settled")
                payload, replace_lock = _abandon_resume(ctx, task_id, replace_lock)
            except TaskError as exc:
                raise _replace_enrich_error(
                    exc, ctx, task_id, {},
                    resume_cmd=f"task-replace --task {task_id}") from exc
            fresh_t = load_task(ctx.root, task_id) or task
            if not isinstance(payload, dict):
                payload = codes.result("WF_OK", facts={})
            merged = dict(payload)
            facts = dict(merged.get("facts") or {})
            sid, directory_rel, inherited, repointed, _run_flag = _replace_result_context(
                ctx, fresh_t, intent or {"inputs": {}},
                (intent or {}).get("inputs", {}).get("relation"))
            persisted_now = bool(settlement_facts(ctx.root, fresh_t).get("settled"))
            facts.update({"task": task_id, "successor": sid, "directory": directory_rel,
                          "inherited": inherited, "repointed": repointed,
                          "abandoned": True,
                          "terminal": fresh_t.get("terminal") or facts.get("terminal") or "abnormal",
                          "record_persisted": persisted_now,
                          "resumed": True,
                          "phase": ("settled" if persisted_now else "business_landed_record_pending")})
            merged["facts"] = facts
            merged["next"] = _archive_next(ctx, fresh_t)
            return merged

        # T 尚未异常归档：统一候选、预检、冲突核对与幂等关系步骤。
        blocked = _replace_applicability(ctx, task, successor_paths, intent=intent)
        if blocked:
            raise TaskError(blocked[0], blocked[1], next_=blocked[2])
        _replace_binding_error(ctx, task, decision, task_id, decision_path=decision_path)
        _unarchived_stage = _replace_stage(ctx, task, intent)
        if _unarchived_stage == "conflicted":
            _stage_relation = ((intent or {}).get("inputs") or {}).get("relation") or {}
            _stage_conflict = _replace_relation_conflict(ctx, task, _stage_relation,
                                                         decision_path=decision_path)
            if _stage_conflict is not None:
                raise TaskError(_stage_conflict["code"], _stage_conflict["facts"],
                                next_=_stage_conflict["next"])
            _stage_cmd = f"status --task {task_id}"
            raise TaskError("WF_RECORD_INVALID", {
                "reason": "persisted task.replace relation is missing or malformed",
                "task": task_id, "action": (intent or {}).get("id"),
                "exits": [_stage_cmd]}, next_=_stage_cmd)

        if intent is None:
            successor_id = planned_sid
            # 既有任务目录/记录绝不被首次替换当作 S 占用（即使调用方自带了已存在的 successor_id）。
            if task_dir(ctx.root, successor_id):
                raise TaskError("WF_TARGET_COLLISION", {
                    "reason": "candidate successor id already belongs to an existing task record",
                    "task": task_id, "successor": successor_id,
                    "exits": ([preview_cmd] if preview_cmd else []),
                }, next_=preview_or_guidance)
            pref_res = abandon_operation_preflight(
                ctx, task_id, task, decisions, decision.get("disposition"),
                operation="task.replace", preview_command=preview_cmd)
            relation = _replace_candidate_plan(ctx, task, decision, successor_id,
                                               disposition=decision.get("disposition"))
            expected_down = decision.get("expected_downstream")
            if isinstance(expected_down, list):
                _existing_ids = {item["id"] for item in relation["downstream"]}
                for did in sorted(str(x) for x in expected_down):
                    if did in _existing_ids:
                        continue
                    other = load_task(ctx.root, did)
                    if _replace_downstream_state(other, task_id, successor_id) == "target":
                        relation["downstream"].append({
                            "id": did, "before": [],
                            "after": list((other or {}).get("prerequisites") or [])})
                relation["downstream"].sort(key=lambda item: item["id"])
                relation["downstream_ids"] = [item["id"] for item in relation["downstream"]]
            drift = []
            if decision.get("expected_downstream") is not None:
                expected_down = sorted(str(item) for item in (decision.get("expected_downstream") or []))
                if expected_down != relation["downstream_ids"]:
                    drift.append({"field": "expected_downstream", "expected": expected_down,
                                  "current": relation["downstream_ids"]})
            if decision.get("expected_prerequisites") is not None:
                expected_pre = list(decision.get("expected_prerequisites") or [])
                if expected_pre != relation["prerequisites"]:
                    drift.append({"field": "expected_prerequisites", "expected": expected_pre,
                                  "current": relation["prerequisites"]})
            if drift:
                raise TaskError("WF_PREVIEW_STALE", {
                    "reason": "candidate downstream or prerequisite relations changed since preview",
                    "task": task_id, "drift": drift,
                    "expected_downstream": decision.get("expected_downstream"),
                    "current_downstream": relation["downstream_ids"],
                    "exits": [preview_cmd] if preview_cmd else [],
                }, next_=preview_or_guidance)
            uncovered = [item for item in relation["inherited"]
                         if not any(paths_mod.match_path(pattern, item)
                                    for pattern in successor_paths)]
            if uncovered:
                raise TaskError("WF_SEMANTIC_DECISION", {
                    "reason": "successor touch_paths do not cover the inherited paths",
                    "inherited": relation["inherited"], "uncovered": uncovered,
                    "successor_paths": successor_paths,
                    "exits": [preview_cmd] if preview_cmd else [],
                }, next_=preview_or_guidance)
            conflict = _replace_relation_conflict(ctx, task, relation, decision_path=decision_path)
            if conflict is not None:
                raise TaskError(conflict["code"], conflict["facts"], next_=conflict["next"])
            successor = _successor_record(
                task_id, task, successor_id,
                run_id=(task.get("run_id") if _scope_kind == "run" and isinstance(_run, dict)
                        and not _run.get("terminal") else None),
                inherited=relation["inherited"], decision=decision,
                commits=relation["inherited_commits"], prerequisites=relation["prerequisites"])
            directory = join(ctx.root, f"{TASKS_REL}/{dir_name(successor_id, successor['title'])}")
            staging = join(ctx.root, f"{TASKS_REL}/.staging-{successor_id}")
            if os.path.exists(directory) or os.path.exists(staging):
                raise cli.CliError("WF_TARGET_COLLISION", {"path": directory})
            _ordinary_creation_guard_for_source(ctx.root, task)

            # 在发布 S / 改下游 / 写实例映射之前，把含完整 segments 的固定放弃计划与动作快照
            # 通过 _start_task_action 的 __commit_plan 一次原子写入 task.action 与 pending_operation。
            disposition_norm = pref_res.get("disposition_norm")
            if disposition_norm is None:
                disposition_norm, _norm_changes = _normalize_abandon_disposition(
                    ctx, task_id, decision.get("disposition"))
            pre_plan = _new_abandon_commit_plan(
                ctx, task_id, path, "task.replace",
                pref_res.get("decision_digest") or _operation_decision_digest(
                    decisions, {"disposition": disposition_norm}),
                disposition_norm, pref_res.get("commit_paths") or [],
                pref_res.get("expected_ids") or {}, pref_res.get("already_committed_paths") or [])
            pre_plan["replace"] = {"task": task_id, "successor": successor_id}
            prior_state = {key: copy.deepcopy(task.get(key))
                           for key in REPLACE_PRIOR_STATE_KEYS}
            task = dict(task, disposition={
                "kind": "abandon", "decision": decisions[0],
                "changes": pref_res.get("changes") or [],
                "retained": pref_res.get("retain_paths") or [],
                "targets": (disposition_norm or {}).get("targets") or [],
                "pending": pref_res.get("pending") or [],
            })
            inputs = {"task": task_id, "successor": successor_id,
                      "inherited": list(relation["inherited"]), "decision": decision,
                      "decisions": list(decisions), "relation": relation,
                      "prior_state": prior_state}
            targets = ([{"kind": "task", "id": task_id}, {"kind": "task", "id": successor_id}]
                       + [{"kind": "task", "id": did} for did in relation["downstream_ids"]])
            task, action = _start_task_action(
                ctx, path, task, "task.replace", holder,
                dict(inputs, __commit_plan=pre_plan), list(REPLACE_STEPS), targets=targets)
            published = False
        else:
            old_inputs = intent["inputs"]
            old_relation = old_inputs.get("relation") or {}
            if (not isinstance(old_relation, dict) or not old_relation.get("successor")
                    or not isinstance(old_relation.get("downstream"), list)
                    or "prerequisites" not in old_relation):
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "persisted task.replace intent lacks fixed candidate relation fields",
                    "task": task_id, "action": intent.get("id"),
                    "exits": [f"status --task {task_id}"]},
                    next_=f"status --task {task_id}")
            successor_id = str(old_inputs["successor"])
            stored_decisions = _replace_decisions_from_inputs(old_inputs)
            if not stored_decisions:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "persisted task.replace intent lacks fixed decision entries",
                    "task": task_id, "action": intent.get("id"),
                    "exits": [f"status --task {task_id}"]},
                    next_=f"status --task {task_id}")
            is_new_decision = bool(
                decision_path is not None
                and records.plain_digest(stored_decisions) != records.plain_digest(decisions))
            if is_new_decision:
                plan_old = _task_commit_plan(task)
                landing = (_plan_irreversible_landing_detail(ctx.root, plan_old, task_id, task=task)["state"]
                           if plan_old else "not_landed")
                if landing != "not_landed":
                    if landing == "landed":
                        resume_cmd = f"task-replace --task {task_id}"
                        raise TaskError("WF_ACTION_INCOMPLETE", {
                            "reason": "original business commit already landed; finish the fixed operation before new decisions",
                            "task": task_id, "landing_state": landing,
                            "exits": [resume_cmd],
                        }, next_=resume_cmd)
                    raise TaskError("WF_HISTORY_UNRESOLVED" if landing == "unknown" else "WF_PERSISTENCE_FAILED", {
                        "reason": "cannot replace an unverifiable or violating business commit with a new decision",
                        "task": task_id, "landing_state": landing, "exits": ["inspect"],
                    }, next_="inspect")
                decision = decisions[0]
            else:
                # 同决定续做：严格沿用固定快照（inherited/commits/downstream/run 均不重算）。
                decisions = list(stored_decisions)
                decision = decisions[0]
            successor_paths = [p for p in (decision.get("touch_paths") or []) if isinstance(p, str)]
            abandon_operation_preflight(
                ctx, task_id, task, decisions, decision.get("disposition"),
                operation="task.replace", preview_command=preview_cmd)
            if is_new_decision:
                inherited, commits = _replace_inherited_for(ctx, task, decision.get("disposition"))
                relation = dict(old_relation, inherited=inherited, inherited_commits=commits)
            else:
                relation = dict(old_relation)
                inherited = list(old_inputs.get("inherited") or relation.get("inherited") or [])
                relation["inherited"] = inherited
                commits = list(relation.get("inherited_commits") or [])
            uncovered = [item for item in inherited
                         if not any(paths_mod.match_path(pattern, item) for pattern in successor_paths)]
            if uncovered:
                raise TaskError("WF_SEMANTIC_DECISION", {
                    "reason": "successor touch_paths do not cover the inherited paths",
                    "inherited": inherited, "uncovered": uncovered,
                    "successor_paths": successor_paths,
                    "exits": [preview_cmd] if preview_cmd else [],
                }, next_=preview_or_guidance)
            conflict = _replace_relation_conflict(ctx, task, relation, decision_path=decision_path)
            if conflict is not None:
                raise TaskError(conflict["code"], conflict["facts"], next_=conflict["next"])
            inputs = dict(old_inputs, decision=decision, decisions=list(decisions),
                          inherited=list(inherited), relation=relation, successor=successor_id,
                          task=task_id)
            action = dict(intent.get("action") or task.get("action") or {})
            action["id"] = intent.get("id") or action.get("id")
            action["kind"] = "task.replace"
            action["inputs"] = inputs
            action["inputs_digest"] = actions.inputs_digest(inputs)
            if is_new_decision:
                action["head_before"] = actions.head_of(ctx.root)
            s_dir_existing = task_dir(ctx.root, successor_id)
            if s_dir_existing:
                existing_s = load_task(ctx.root, successor_id)
                has_source = any(
                    isinstance(row, dict) and row.get("source_task") == task_id
                    for row in ((existing_s or {}).get("attribution") or {}).get("inherited") or [])
                if not has_source:
                    raise TaskError("WF_TARGET_COLLISION", {
                        "reason": "existing task at fixed successor id does not belong to this replacement",
                        "task": task_id, "successor": successor_id,
                        "exits": [f"status --task {successor_id}"],
                    }, next_=f"status --task {successor_id}")
            directory = s_dir_existing or join(
                ctx.root, f"{TASKS_REL}/{dir_name(successor_id, task.get('title') or task_id)}")
            staging = join(ctx.root, f"{TASKS_REL}/.staging-{successor_id}")
            if not s_dir_existing and os.path.exists(directory):
                raise cli.CliError("WF_TARGET_COLLISION", {"path": directory})
            published = bool(s_dir_existing)

        # 确保 S 已发布（未发布才写目录；同步 S 的固定继承与前置，已是目标跳过写）。
        if not published:
            if intent is not None:
                _ordinary_creation_guard_for_source(ctx.root, task)
            successor = _successor_record(
                task_id, task, successor_id,
                run_id=(task.get("run_id") if _scope_kind == "run" and isinstance(_run, dict)
                        and not _run.get("terminal") else None),
                inherited=relation["inherited"], decision=decision,
                commits=relation["inherited_commits"], prerequisites=relation["prerequisites"])
            directory = join(ctx.root, f"{TASKS_REL}/{dir_name(successor_id, successor['title'])}")
            _publish_task_tree(ctx, directory, staging,
                               join(ctx.root, ".wf/templates/task"), successor)
            published = True
        _s_dir, s_rec = _replace_sync_successor(ctx, task, relation, decision)

        # ④ 下游重连：只遍历固定候选下游集合，已是目标后像跳过写，仅前像执行替换。
        repointed = []
        for item in relation["downstream"]:
            did = item["id"]
            other = load_task(ctx.root, did)
            state = _replace_downstream_state(other, task_id, successor_id)
            if state == "target":
                repointed.append(did)
                continue
            if state != "preimage" or not eligibility.task_record(other)["indirect_write"]:
                conflict = _replace_relation_conflict(ctx, task, relation, decision_path=decision_path)
                if conflict is not None:
                    raise TaskError(conflict["code"], conflict["facts"], next_=conflict["next"])
                raise TaskError("WF_SEMANTIC_DECISION", {
                    "reason": "downstream prerequisites cannot be safely rewritten",
                    "task": task_id, "downstream": did,
                    "exits": [resume_cmd]}, next_=resume_cmd)
            updated_prereqs = list(dict.fromkeys(
                successor_id if value == task_id else value
                for value in (other.get("prerequisites") or [])))
            if updated_prereqs != list(other.get("prerequisites") or []):
                save_task(ctx.root, task_dir(ctx.root, did), dict(other, prerequisites=updated_prereqs))
            repointed.append(did)

        # ⑤ 在途实例映射与游标（已终止实例不改写游标/映射；已是后像跳过 save_run）。
        run_mapping_updated = False
        if relation.get("run"):
            try:
                run_mapping_updated = _replace_run_mapping_apply(
                    ctx, relation["run"], task_id, successor_id, task=task)
            except TaskError as exc:
                raise _replace_enrich_error(exc, ctx, task_id, relation, decision_path) from exc

        # ⑥ 整体业务关系后置核对通过后才进入业务放弃与归档（合并进 _apply_abandon 的原子保存点）。
        task["successor_id"] = successor_id
        post_pairs = _replace_postconditions(ctx, task, relation, preflight_done=True)
        unmet_relation_steps = [step_id for step_id, ok in post_pairs
                                if step_id != "abandon_task" and not ok]
        action = _replace_project_action(action, post_pairs)
        inputs = dict(action["inputs"])
        if unmet_relation_steps:
            raise TaskError("WF_PERSISTENCE_FAILED", {
                "reason": "replace relation postconditions not satisfied before abandon",
                "task": task_id, "unmet_steps": unmet_relation_steps,
                "stage": "replace.relations",
                "exits": [resume_cmd],
            }, next_=resume_cmd)
        task["action"] = action
        try:
            payload, replace_lock = _apply_abandon(
                ctx, task_id, task, path, list(decisions), decision.get("disposition"), holder,
                replace_lock, operation="task.replace", preview_command=preview_cmd,
                outer_action=action, outer_inputs=inputs, resume_command=resume_cmd)
        except TaskError as exc:
            raise _replace_enrich_error(exc, ctx, task_id, relation, decision_path,
                                        resume_cmd=resume_cmd) from exc
        code = (payload or {}).get("code")
        if code not in (None, "WF_OK"):
            facts = dict((payload or {}).get("facts") or {})
            facts.update({"task": task_id, "successor": successor_id,
                          "directory": os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/"),
                          "inherited": list(relation["inherited"]), "repointed": repointed,
                          "run_mapping_updated": run_mapping_updated, "abandoned": False})
            payload_next = (payload or {}).get("next")
            next_ = (payload_next if payload_next and "task-replace" in str(payload_next)
                     and "task-abandon" not in str(payload_next) and "run terminate" not in str(payload_next)
                     else resume_cmd)
            raise _replace_enrich_error(
                TaskError(code, facts, next_=next_), ctx, task_id, relation, decision_path)
        _result_facts = dict((payload or {}).get("facts") or {})
        fresh_t = load_task(ctx.root, task_id) or task
        result_dir = task_dir(ctx.root, successor_id) or directory
        record_persisted = bool(_result_facts.get("record_persisted")) and bool(
            settlement_facts(ctx.root, fresh_t).get("settled"))
        next_ = _archive_next(ctx, fresh_t) if record_persisted else f"task-replace --task {task_id}"
        return codes.result(
            "WF_OK",
            object={"id": task_id, "name": task.get("title")},
            position_=codes.position(scope="task", phase="finish", task_id=task_id,
                                     action_id=action.get("id"),
                                     action_state=((fresh_t.get("action") or {}).get("state"))),
            next_=next_,
            facts={"task": task_id, "successor": successor_id,
                   "directory": os.path.relpath(result_dir, str(ctx.root)).replace(os.sep, "/"),
                   "inherited": list(relation["inherited"]), "repointed": repointed,
                   "run_mapping_updated": bool(relation.get("run")),
                   "abandoned": True,
                   "terminal": _result_facts.get("terminal") or "abnormal",
                   "record_persisted": record_persisted,
                   "resumed": bool(intent is not None),
                   "phase": "settled" if record_persisted else "business_landed_record_pending"})


REWORK_CHOICES = ("rework", "返工")


def drafts_dir(root, task_id):
    """框架自产草稿的统一落点（运行态、按任务隔离）。"""
    return join(root, f".wf/.runtime/drafts/{task_id}")


def _draft_output_path(ctx, task_id, out):
    """draft `--out` 的安全落点：任务目录或 `.wf/.runtime/`，其余项目路径拒绝。

    骨架是输入，不是业务交付；把它限制在两个已知安全目录，避免路径写错覆盖业务文件或
    控制记录。相对路径的解析根按前缀分：**以 `.wf/` 开头的按项目根解析**；裸文件名统一
    落到 `.wf/.runtime/drafts/<task-id>/`（`facts.path` 回显权威落点）；带目录的相对路径
    按 cwd。旧任务目录内的草稿仍可显式给出或被读取端回退找到。
    """
    path = _require_task_dir(ctx, task_id)
    if (not out or os.path.normpath(out) in (".", "..")
            or out.rstrip().endswith(("/", os.sep))):
        raise TaskError("WF_PATH_INVALID",
                        {"reason": "draft --out must name a file, not a directory",
                         "path": out},
                        next_="把 --out 改成文件路径（如 notes.json）")
    if os.path.isabs(out):
        candidate = out
    elif os.path.normpath(out).split(os.sep)[0] == ".wf":
        # `.wf/` 前缀按项目根解析；不再把 `.wf/.runtime/<name>` 别名到任务草稿区。
        candidate = os.path.join(ctx.root, out)
    elif os.sep not in out and "/" not in out:
        # 裸文件名统一落到框架草稿区；带目录的相对路径按 cwd。
        candidate = os.path.join(drafts_dir(ctx.root, task_id), out)
    else:
        candidate = os.path.join(os.getcwd(), out)
    root_real = os.path.realpath(ctx.root)
    task_real = os.path.realpath(path)
    runtime_real = os.path.realpath(os.path.join(ctx.root, ".wf", ".runtime"))
    cand_real = os.path.realpath(candidate)
    allowed = (cand_real == task_real or cand_real.startswith(task_real + os.sep)
               or cand_real == runtime_real or cand_real.startswith(runtime_real + os.sep))
    if not allowed:
        raise TaskError("WF_PATH_INVALID",
                        {"reason": "draft --out must stay in the task directory or .wf/.runtime",
                         "path": out},
                        next_="把 --out 改成任务目录内或 .wf/.runtime/ 下的路径")
    if os.path.isdir(candidate):
        raise TaskError("WF_PATH_INVALID",
                        {"reason": "draft --out must name a file, not a directory",
                         "path": out},
                        next_="把 --out 改成文件路径（如 notes.json）")
    # 权威记录不能被草稿覆盖（--force 也只放开“草稿目标”，不放开 task.json/PRD/三件套）。
    protected = {"task.json", "prd.md", "design.md", "implement.md"}
    parts = candidate.split(os.sep)
    base = os.path.basename(candidate)
    if (base in protected or base.startswith("authorization-")
            or "check-logs" in parts or "review" in parts):
        raise TaskError("WF_PATH_INVALID",
                        {"reason": "draft --out cannot target an authoritative task record",
                         "path": os.path.relpath(candidate, ctx.root).replace(os.sep, "/")},
                        next_="改用草稿文件名（如 notes.json/approve.json/finish.json）")
    return candidate


def _write_draft(ctx, task_id, out, payload, *, force=False):
    """写 draft 骨架；默认不覆盖已有文件，避免把填好的结论改回 TODO。"""
    candidate = _draft_output_path(ctx, task_id, out)
    if os.path.exists(candidate) and os.path.getsize(candidate) > 0 and not force:
        # 2026-12-04 盲审（r50 P4）：草稿目标已存在是**用法**问题，不是记录损坏；
        # 用 RECORD_INVALID 会把 AI 引向 `wf repair`。
        raise TaskError("WF_USAGE_INVALID",
                        {"reason": "draft target exists; remove it or pass --force",
                         "path": os.path.relpath(candidate, ctx.root).replace(os.sep, "/")},
                        next_="删除旧草稿后重跑，或显式 --force 覆盖（会丢失已填结论）")
    records.write_json(candidate, payload)
    return os.path.abspath(candidate)


def write_draft_checked(ctx, task_id, out, payload, *, force=False):
    """draft `--out` 的统一写入口：写入范围 + 安全落点 + 覆盖约束。"""
    from . import lock
    write_scope(ctx, task_id)
    with lock.acquire(ctx.root, holder_hint="draft", scopes=[f"task:{task_id}"]):
        action_holder(ctx)
        return _write_draft(ctx, task_id, out, payload, force=force)


def _decision_draft_result(ctx, task_id, entries, *, command, extra_facts=None,
                           out=None, force=False, formal_extra=None):
    """决定文件草稿（十六轮批V）：结构由入口算好；`--out` 时直接落盘。

    **作决定 vs 转录（设计稿 §1.2）**：决定内容必须是人已明确给出的选择；本骨架只消除
    "猜字段/抄摘要"的成本，模型可按人的明确答复填写并落盘，但不得推测、补造或替人选择。
    占位统一 TODO 前缀（`_load_decision` 会拒绝照抄）。
    """
    facts = {"draft": entries, "note": "草稿只读；未指定 --out 时不写入任何记录"}
    if extra_facts:
        facts.update(extra_facts)
    if out:
        written = write_draft_checked(ctx, task_id, out, entries, force=force)
        facts["path"] = written
        facts["written"] = written
        if command in ("task-approve", "archive"):
            formal = f"{command} --task {task_id} --from-draft {written}"
        else:
            formal = f"{command} --task {task_id} {formal_extra + ' ' if formal_extra else ''}--decision {written}"
        next_ = (f"草稿已写到 {written}；按人的明确答复填写（去掉 TODO；不得推测或替人选择）后，"
                 f"以 `{formal}` 正式执行")
    else:
        if command in ("task-approve", "archive"):
            formal = f"{command} --task {task_id} --from-draft <文件>"
        else:
            formal = f"{command} --task {task_id} {formal_extra + ' ' if formal_extra else ''}--decision <文件>"
        next_ = (f"草稿只打印；按人的明确答复填写（去掉 TODO；不得推测或替人选择）并写成决定文件后，"
                 f"以 `{formal}` 正式执行；要直接落盘用 --out <路径>")
    return codes.result(
        "WF_OK",
        object={"id": task_id},
        position_=codes.position(scope="task", task_id=task_id),
        next_=next_,
        facts=facts)


def _plan_answer_decisions(ctx, task, path, source, quote):
    """把 plan-q 批量作答文件展开成决定条目（人答一轮，入口展开，AI 不写六字段）。

    文件形状：`{"plan-q-1": {"choice": "...", "reason": "..."}, ...}` 或
    `[{"id": "plan-q-1", "choice": "...", "reason": "..."}]`；字符串值按 choice 处理。
    仍需 `--decision`/`--from-draft` 提供批准条目；这里只补 plan-q 答复。
    """
    try:
        data = records.load_json(path)
    except records.RecordInvalid as exc:
        raise TaskError("WF_RECORD_INVALID", {"reason": f"plan answers file invalid: {exc}", "path": path})
    except OSError as exc:
        raise TaskError("WF_RECORD_INVALID", {"reason": f"plan answers file unreadable: {exc}", "path": path})
    if not isinstance(data, dict):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "plan answers must be an object with prd_digest and question keys",
                         "path": path})
    current_digest = prd_digest(ctx.root, task)
    declared_digest = str(data.get("prd_digest") or "")
    if declared_digest != current_digest:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "plan answers are bound to a different PRD; re-answer the current questions",
                         "declared_prd_digest": declared_digest,
                         "current_prd_digest": current_digest,
                         "exits": ["按当前 PRD 重新作答；不要复用旧问题的答案"]},
                        next_="PRD 已变：重新读问题并作答，不能按编号沿用旧答案")
    items = [(str(qid), answer) for qid, answer in data.items() if qid != "prd_digest"]
    known = set(plan_questions(ctx.root, task))
    unknown = [qid for qid, _answer in items if qid not in known]
    if unknown:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "plan answers name unknown questions", "unknown": unknown,
                         "known": sorted(known)},
                        next_="只回答 PRD 里实际存在的 plan-q-<n>；未知编号不猜")
    digest = prd_digest(ctx.root, task)
    decisions = []
    for qid, answer in items:
        if isinstance(answer, dict):
            choice = str(answer.get("choice") or "").strip()
            reason = str(answer.get("reason") or quote or "人批量作答")
        else:
            choice = str(answer or "").strip()
            reason = str(quote or "人批量作答")
        if not choice:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "plan answer choice is empty", "question": qid},
                            next_="每个问题必须有明确 choice；空回答不能当已答")
        item = {"at": records.now_str(), "subject": qid, "object_digest": digest,
                "choice": choice, "reason": reason}
        if source:
            item["source"] = str(source)
        decisions.append(item)
    return decisions


def _prd_digest_for_task(ctx, task_id):
    """当前任务 PRD 的内容摘要（与正式批准同一读数；任务目录缺失仍按记录错误报）。"""
    _require_task_dir(ctx, task_id)
    return prd_digest(ctx.root, {"id": task_id})


def _pending_rework(root, task_id):
    """T 名下尚未归档的返工记录（返工中断后的续做锚点，机制稿 §6.2）。"""
    for _path, other in iter_tasks(root):
        if other.get("rework_of") == task_id and other.get("status") != "archived":
            return other
    return None


def _archived_task_record(root, task_id):
    """按 id 在归档区找记录，返回 `(record, directory)`；没有返回 None。

    重试分支用它识别"R 已归档"：返工已完成，只补 T 侧事实，不重建 R。
    归档区同 id 多份时不静默选一个——与 `task_dir` 同型的重复诊断。
    """
    _active, archived = _task_dirs(root)
    matches = []
    for path in archived:
        record = records.load_json(os.path.join(path, "task.json"))
        if isinstance(record, dict) and record.get("id") == task_id:
            matches.append((record, path))
    if not matches:
        return None
    if len(matches) > 1:
        raise records.RecordInvalid(
            f"duplicate task records for {task_id}: "
            f"{[os.path.basename(item[1]) for item in matches]}"
        )
    return matches[0]


def _rework_record(task_id, task, rework_id=None):
    """返工任务记录（续做时可强制沿用已登记意图里的 id）。"""
    record = new_task_record("ordinary", f"{task.get('title') or task_id}（返工）")
    if rework_id:
        record["id"] = str(rework_id)
    record["rework_of"] = task_id
    record["prerequisites"] = [item for item in (task.get("prerequisites") or [])
                               if item != record["id"]]
    return record


def _rework_handover(ctx, task, decision, rework_id):
    """普通任务返工的 T 侧交接字段：显式暂停 + 保存交接/工作区（与 suspended 同批落盘）。"""
    preview = _abandon_preview(ctx, task)
    # 交接 WIP 与 `stop --keep` 同形：每项是 fingerprint.item（含 digest）。纯字符串会让
    # `task-resume` 的"有变化重核"与写权前置的按摘要豁免在这条来源上静默失效（R22 F3）。
    retained = [fingerprint.item(ctx.root, item)
                for item in sorted(preview.get("uncommitted") or [])]
    return dict(task, paused=True,
                pause_reason={"reason": "rework handover", "at": records.now_str(),
                              "by": "task.rework", "rework": rework_id},
                handoff=dict(task.get("handoff") or {},
                             wip={"decision": decision,
                                  "object": {"kind": "task", "id": task.get("id")},
                                  "task_id": task.get("id"), "step_id": task.get("phase"),
                                  "paths": retained, "risks": [], "pending": [],
                                  "resolved": None,
                                  "note": "rework handover：T 暂停并把工作区交给 R 会话处置"}))


def cmd_task_rework(ctx, args):
    """返工（机制稿 §6.2）：建 R 并让 T 挂起，R 独立批准/开工，不消费 T 的批准。

    在 T 的动作里**一次固定完整候选**（R 继承 T 的原前置与 `rework_of=T`、T 的 `prerequisites`
    增 R 且 `suspended=true`）；先预检目标碰撞与候选图，再落盘。同实例时在 `sequence_changes`
    登记并让 `cursor.task_id` 临时定位 R（T 不自动 paused）；普通任务绑定则 T 显式暂停并释放写权，
    由新会话绑定 R。
    """
    if args.flag("--draft"):
        # 十六轮批V：返工决定草稿——subject 指向本任务，reason 由人写返工原因。
        task_id = args.value("--task")
        if not task_id:
            raise TaskError("WF_USAGE_INVALID", {"reason": "task-rework requires --task <id>"})
        entry = {"source": "TODO human:<来源>", "at": records.now_str(),
                 "subject": f"rework {task_id}", "object_digest": "",
                 "choice": "rework",
                 "reason": "TODO（人填写：为什么返工、返工范围）"}
        return _decision_draft_result(ctx, task_id, [entry], command="task-rework",
                                      out=args.value("--out"), force=args.flag("--force"))
    from . import cli, lock
    from . import decisions as decisions_mod

    task_id = args.value("--task")
    decision_path = args.value("--decision")
    if not task_id or not decision_path:
        raise TaskError("WF_USAGE_INVALID", {"reason": "task-rework requires --task <id> --decision <path>"})
    decisions = cli._load_decision(decision_path)
    decision = decisions[0]
    if str(decision.get("choice") or "") not in REWORK_CHOICES:
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "rework decision choice must be 返工/rework",
                         "got": decision.get("choice"), "accepted": list(REWORK_CHOICES)})
    # 返工决定必须指向被返工的任务：只认 choice 会把"另一个任务的返工决定"当成 T 的，
    # 把 T 错误挂起并把那份决定写进 T 的交接（2026-11-30 复核 A2）。subject 的
    # 整词覆盖判定与批准决定同源（decisions.subject_mentions）。
    if not decisions_mod.subject_mentions(decision.get("subject"), task_id):
        raise TaskError("WF_RECORD_INVALID",
                        {"reason": "rework decision subject does not name this task",
                         "subject": decision.get("subject"), "task": task_id},
                        next_=f"决定 subject 须含任务 id（如 `rework {task_id}`）；"
                              "用 `task-rework --draft` 取骨架后由人填写")
    _scope_kind, _run, holder = task_write_entry(ctx, task_id)
    rework_scopes = ["deps", f"task:{task_id}"]
    if _scope_kind == "run" and isinstance(_run, dict) and _run.get("id"):
        rework_scopes.append(f"run:{_run.get('id')}")
    with lock.acquire(ctx.root, holder_hint="task-rework", scopes=rework_scopes):
        holder = action_holder(ctx)[1]
        path = _require_task_dir(ctx, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _recheck_dynamic_scope(ctx, task, task_id)
        if task.get("status") == "archived" or task.get("terminal"):
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "archived object does not accept rework", "task": task_id})
        _rw_replace_owner = _unlanded_replace_info(task)
        if _rw_replace_owner is not None:
            _rw_resume = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "task has an unlanded task.replace intent; finish the replacement before rework",
                "blocking_source_task": task_id, "successor": _rw_replace_owner["successor"],
                "exits": [_rw_resume],
            }, next_=_rw_resume)
        _guard_replace_successor_progress(ctx, task_id, task=task)
        intent = task.get("action") if isinstance(task.get("action"), dict) else None
        intent_active = (intent is not None
                         and intent.get("kind") == "task.rework"
                         and (bool(task.get("suspended")) or intent.get("state") != "done"))
        archived_rework = None
        if intent_active:
            # 续做以**已登记意图**为准：R id 与决定都从 action 取，不另生成、不混两份决定
            # （机制稿 §5.1「首次失败重入从意图取这些值」；2026-11-30 复核 01/06/F4）。
            intent_inputs = intent.get("inputs") or {}
            intent_decision = intent_inputs.get("decision")
            if not isinstance(intent_decision, dict):
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "rework intent lacks the registered decision",
                                 "action": intent.get("id"), "task": task_id})
            if records.plain_digest(intent_decision) != records.plain_digest(decision):
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "rework intent already registered with a different decision",
                                 "task": task_id, "action": intent.get("id"),
                                 "registered_decision": records.plain_digest(intent_decision),
                                 "received_decision": records.plain_digest(decision)},
                                next_="续做必须提交原决定；要改用新决定，先完成/放弃已登记的返工")
            decision = intent_decision
            rework_id = str(intent_inputs.get("rework") or "")
            if not rework_id:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "rework intent lacks the fixed rework id",
                                 "action": intent.get("id"), "task": task_id})
            pending = _pending_rework(ctx.root, task_id)
            if pending is not None and pending.get("id") != rework_id:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "existing rework record does not match the registered intent",
                                 "intent_rework": rework_id,
                                 "found": pending.get("id"), "task": task_id})
            if pending is not None:
                rework = pending
                directory = task_dir(ctx.root, rework_id)
            else:
                # 意图已落、R 已归档：返工本身已完成，重试只补 T 侧事实，**不得**按固定 id
                # 再发布一份活动任务——同 id 双记录会让 task_dir 报重复、复评卡死
                # （2026-12-01 r1 审查 R1-03）。
                archived_rework = _archived_task_record(ctx.root, rework_id)
                if archived_rework is not None:
                    rework, directory = archived_rework
                else:
                    # 意图已落、R 目录未建（或记录不可读）：按固定 id 重建路径；
                    # 目录若已存在但不是可读记录，给受控碰撞出口，不让 rename 抛 TypeError。
                    _ordinary_creation_guard_for_source(ctx.root, task)
                    rework = _rework_record(task_id, task, rework_id)
                    directory = join(ctx.root, f"{TASKS_REL}/{dir_name(rework_id, rework['title'])}")
                    if os.path.exists(directory):
                        raise cli.CliError("WF_TARGET_COLLISION",
                                           {"path": directory, "rework": rework_id,
                                            "exits": ["核对并移走该目录（不是可读任务记录）后重跑",
                                                      "若它属于本意图的残留发布，先确认内容再由人处置"]})
            staging = join(ctx.root, f"{TASKS_REL}/.staging-{rework_id}")
            resumed = True
            published = pending is not None or archived_rework is not None
        else:
            if task.get("suspended"):
                raise TaskError("WF_ACTION_INCOMPLETE",
                                {"reason": "task already suspended by another rework",
                                 "task": task_id,
                                 "exits": ["先 `task-reassess --task <id>` 处置既有返工集合，再发起新的返工"]})
            _ordinary_creation_guard_for_source(ctx.root, task)
            rework = _rework_record(task_id, task)
            rework_id = rework["id"]
            directory = join(ctx.root, f"{TASKS_REL}/{dir_name(rework_id, rework['title'])}")
            staging = join(ctx.root, f"{TASKS_REL}/.staging-{rework_id}")
            if os.path.exists(directory) or os.path.exists(staging):
                raise cli.CliError("WF_TARGET_COLLISION", {"path": directory})
            graph = _prerequisite_graph(ctx.root)
            graph[task_id] = list(task.get("prerequisites") or []) + [rework_id]
            graph[rework_id] = list(rework["prerequisites"])
            cycle = _find_cycle(graph, task_id)
            if cycle:
                raise TaskError("WF_DEPENDENCY_UNMET",
                                {"reason": "candidate graph has a cycle", "cycle": cycle})
            resumed, published = False, False
        # 实例内任务（含受控返工 R）的归属由**写作用域**给出：R 自己的 run_id 为空，
        # 用 task.run_id 判会把嵌套返工误当普通任务并释放实例写权（2026-11-30 复核 09）。
        same_instance = (_scope_kind == "run" and isinstance(_run, dict)
                         and not _run.get("terminal"))
        inputs = {"task": task_id, "rework": rework_id, "same_instance": same_instance,
                  "decision": decision}
        if intent_active:
            action = intent
        else:
            task, action = _start_task_action(
                ctx, path, task, "task.rework", holder, inputs,
                ["preflight_graph", "create_rework", "suspend_task", "pause_handover"])
        if not published:
            _publish_task_tree(ctx, directory, staging,
                               join(ctx.root, ".wf/templates/task"), rework)
        prerequisites = list(task.get("prerequisites") or [])
        if rework_id not in prerequisites:
            prerequisites.append(rework_id)
        task["prerequisites"] = prerequisites
        task["suspended"] = True
        if not same_instance:
            # 交接字段与挂起同一次落盘：`done` 之前 T 已带 paused/handoff，不再先标 done 后补交接。
            task = _rework_handover(ctx, task, decision, rework_id)
        if action.get("state") != "done":
            task = _finish_task_action(
                ctx, path, task, "task.rework", holder, inputs, action,
                evidence_refs=[f"rework:{rework_id}"])
        else:
            save_task(ctx.root, path, task)
        # 顺序：T 的挂起/前置/交接与动作 done 先落盘，最后才把实例游标移到 R。
        # 反过来的话，游标已指向 R 而 T 的动作未完成时，T 既不能被本入口续做（游标不符），
        # 又会让复评永远等一个没有出口的"未完成动作"（同类中断，2026-11-30 复核 A1）。
        sequence = []
        if same_instance:
            from . import runs as runs_mod

            run = _run
            if isinstance(run, dict) and not run.get("terminal"):
                cursor = run.get("cursor") or {}
                step_id = (cursor.get("step_id")
                           or next((sid for sid, mapping in (run.get("task_map") or {}).items()
                                    if (mapping or {}).get("task_id") == task_id), None))
                sequence = list(run.get("sequence_changes") or [])
                if not any(isinstance(item, dict) and item.get("task_id") == rework_id
                           for item in sequence):
                    sequence.append({
                        "kind": "rework", "step_id": step_id, "source_task": task_id,
                        "task_id": rework_id, "resume_task": task_id, "decision": decision})
                run = dict(run, sequence_changes=sequence,
                           cursor={"step_id": step_id, "task_id": rework_id})
                runs_mod.save_run(ctx.root, run)
    # R 已归档时返工本身已完成，只剩 T 侧复评：本会话直接 `task-reassess`（写权已退役，无释放动作）。
    # 仍按「换会话绑定 R」的出口会让 agent 白换一次会话、且切换对象后归档 R 必被拒
    # （2026-12-01 r2 审查 #03）。
    # 2026-12-05（写权降级批 1）：交接字段（paused/handoff.wip）已与 suspended 同批落盘；
    # 写权释放已退役，这里只保留"是否移交到新会话"的事实供出口文案使用。
    paused_for_handover = not same_instance and not archived_rework
    released = paused_for_handover
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id,
                                 action_id=task["action"]["id"],
                                 action_state=task["action"]["state"]),
        next_=("R 已归档：在本会话 `task-reassess --task " + task_id + "` 完成复评后 `run advance` 继续"
               if archived_rework and same_instance else
               "R 已归档：在本会话 `task-reassess --task " + task_id + "` 完成复评（对象归属不变，无需换会话）"
               if archived_rework else
               "同一实例：cursor 已临时定位到 R，完成 R 后 task-reassess 恢复 T"
               if same_instance else
               "T 已暂停；先对 T 出处置（`task-resume` 继续 / `task-abandon` 放弃）；R 是独立对象，直接带 `--task R` 推进"
               "（R 须独立批准与开工，不消费 T 的批准）；需要独立身份才新开聊天/终端"),
        facts={"task": task_id, "rework": rework_id,
               "directory": os.path.relpath(directory, str(ctx.root)).replace(os.sep, "/"),
               "prerequisites": task["prerequisites"], "suspended": True,
               "same_instance": same_instance, "sequence_changes": sequence, "resumed": resumed,
               "rework_archived": archived_rework is not None,
               "paused_for_handover": paused_for_handover, "released": released,
               })


def wip_paths(task):
    """任务真实保留的 WIP 路径（handoff.wip.paths 为指纹条目或字符串）。"""
    wip = ((task.get("handoff") or {}).get("wip")) or {}
    if not wip or wip.get("resolved"):
        return []
    paths = []
    for item in wip.get("paths") or []:
        if isinstance(item, str):
            paths.append(item)
        elif isinstance(item, dict) and item.get("path"):
            paths.append(str(item["path"]))
    return paths


def stop_work(ctx, decisions, choice, task_id=None):
    from . import cli, lock

    key = ctx.key(required=False)
    if task_id:
        # 显式目标（设计稿 §1.3：绑定只是默认指针，不参与对象选择）。身份歧义下
        # `stop --task <id>` 是唯一不需要换会话的出口。`object_ref` 同时是 WIP 登记
        # 的对象字段，显式分支必须补齐（否则写 WIP 时 UnboundLocalError）。
        object_ref = {"kind": "task", "id": task_id}
    else:
        if not key:
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "stop requires an explicit --task <id>",
                "exits": ["用 `wf status` 列活动任务，带 `--task <id>` 重跑"]})
        object_ref = session_mod.object_ref(key) or {}
        if not object_ref:
            raise TaskError("WF_USAGE_INVALID", {"reason": "no explicit object selected"})
        if object_ref.get("kind") != "task":
            raise TaskError("WF_BINDING_MISMATCH",
                            {"reason": "实例对象不用 stop 收工", "bound": object_ref},
                            next_="实例内任务用 task-pause 保存暂停；实例整体用 run pause（可再 run resume）或 run terminate")
        task_id = object_ref.get("id")
    # 2026-12-05（写权降级批 1）：补 `write_scope`。此前 stop 只核绑定存在与对象类别，
    # 缺「实例标识匹配」这一项门禁——绑定文件的 instance_id 与请求携带值不符时仍能收工。
    # `write_scope` 是实例/绑定门禁的唯一实现，stop 不该是唯一绕过它的入口。
    scope_kind, _run_id = write_scope(ctx, task_id)
    if scope_kind == "run":
        raise TaskError("WF_BINDING_MISMATCH",
                        {"reason": "实例内任务不用 stop 收工", "task": task_id,
                         "run": _run_id},
                        next_="实例内任务用 task-pause 保存暂停；实例整体用 run pause（可再 run resume）或 run terminate")
    # 与 archive 同一边界：锁只保护记录更新，Git 提交（含 hook/签名）在锁外跑。
    stop_lock = lock.acquire(ctx.root, holder_hint="stop", scopes=[f"task:{task_id}"])
    try:
        record, holder = action_holder(ctx)
        path = task_dir(ctx.root, task_id)
        task = records.load_json(os.path.join(path, "task.json"))
        _stop_replace_owner = _unlanded_replace_info(task)
        if _stop_replace_owner is not None:
            _stop_resume_cmd = f"task-replace --task {task_id}"
            raise TaskError("WF_ACTION_INCOMPLETE", {
                "reason": "task is in an unlanded task.replace intent; finish the replacement instead of stopping",
                "blocking_source_task": task_id,
                "successor": _stop_replace_owner["successor"],
                "exits": [_stop_resume_cmd],
            }, next_=_stop_resume_cmd)
        _guard_replace_successor_progress(ctx, task_id, task=task)
        _stop_failure = _task_has_proven_commit_failure(task, root=ctx.root)
        if _stop_failure is not None:
            _code = ("WF_COMMIT_NOT_AUTHORIZED" if _stop_failure.get("extra")
                     else "WF_PERSISTENCE_FAILED")
            raise TaskError(_code, dict(
                _stop_failure, commit_failure=_stop_failure,
                stage=_stop_failure.get("stage") or "stop.wip",
                violation=True, proven_violation=True,
                evidence="persisted_commit_failure",
                exits=["按 `inspect` 只读核对该任务记录与已证明的不合规提交",
                       "由人决定 `git revert`/重置或恢复原字节后重新核实；"
                       "不因重入或干净克隆把它重新认定为成功"]))
        _previous_wip = (task.get("handoff") or {}).get("wip") or {}
        if (isinstance(_previous_wip, dict) and _previous_wip
                and not _previous_wip.get("resolved")
                and not any(item.get("replace_previous") for item in decisions)):
            raise TaskError("WF_SEMANTIC_DECISION", {
                "reason": "previous WIP disposition is still unresolved",
                "previous": {
                    "decision": _previous_wip.get("decision"),
                    "paths": _previous_wip.get("paths"),
                    "at": (_previous_wip.get("decision") or {}).get("at"),
                },
                "exits": ["确认要覆盖上一次收工去向时，在任一条目加 `replace_previous=true` 后重试",
                          "先按上一次去向处置（提交/保留/返还/移交）后再收工"],
            })
        from . import paths as paths_mod

        # 2026-12-12（R7）：每条决定只按自身 `choice` + `subject` 解释，不看位置——
        # `commit` 是该条 `subject` 的提交授权，`keep` 是该条 `subject` 的保留子集；
        # `reverse`/`transfer` 是整任务去向，不与 commit/keep 条目混用。
        commit_entries = [item for item in decisions if item.get("choice") == "commit"]
        keep_entries = [item for item in decisions if item.get("choice") == "keep"]
        whole_entries = [item for item in decisions
                         if item.get("choice") in ("reverse", "transfer")]
        if whole_entries and (commit_entries or keep_entries):
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "reverse/transfer 不与 commit/keep 条目混用",
                "whole": [item.get("choice") for item in whole_entries],
                "mixed": [item.get("choice") for item in decisions]})
        if len(whole_entries) > 1:
            raise TaskError("WF_USAGE_INVALID", {
                "reason": "reverse/transfer 只能给一条整任务去向",
                "choices": [item.get("choice") for item in whole_entries]})
        if whole_entries:
            choice_now = whole_entries[0].get("choice")
            commit_paths = []
            keep_paths = []
            paths = _subject_paths(whole_entries[0].get("subject"))
        else:
            commit_paths = [path for entry in commit_entries
                            for path in _subject_paths(entry.get("subject"))]
            keep_paths = [path for entry in keep_entries
                          for path in _subject_paths(entry.get("subject"))]
            if not commit_entries and not keep_entries:
                raise TaskError("WF_USAGE_INVALID", {
                    "reason": "stop requires commit/keep/reverse/transfer entries",
                    "choices": [item.get("choice") for item in decisions]})
            choice_now = "commit" if commit_entries else "keep"
            paths = commit_paths + keep_paths
        overlap = sorted(set(commit_paths) & set(keep_paths))
        if overlap:
            raise TaskError("WF_RECORD_INVALID",
                            {"reason": "同一路径不能既提交又保留", "overlap": overlap})
        # subject 只接受字面路径（2026-11-28 人裁 §39）：归属门禁按字面成员比较。
        # 真实文件名可能含 `[`/`*`/`?`（动态路由）：存在或在未提交集合里的条目按字面接受，
        # 只有真正的通配声明才拒绝（2026-12-11 与归档提交同口径）。
        dirty = set(scope.uncommitted_paths(ctx.root))
        globbed = [item for item in paths
                   if any(token in item for token in "*?[")
                   and item not in dirty
                   and not os.path.lexists(join(ctx.root, item))]
        if globbed:
            raise TaskError("WF_USAGE_INVALID",
                            {"reason": "收工 subject 只接受字面路径，不接受 glob/通配",
                             "patterns": globbed,
                             "exits": ["把这些条目改写为实际路径后重试（可用 `stop --draft` 的预填）",
                                       "或先按 `--workspace-exclusion` 声明排除，再只列本任务路径"]})
        # 空 subject 守卫只看**本任务业务 WIP**：`scope.uncommitted_paths` 含归档前恒脏的
        # `.wf/tasks/<本任务>/**` 控制记录与 a 桶回执路径，直接拿它判会把"没有业务 WIP 的
        # 正常收工"误拒（2026-11-28 外审 A2-2）。b 桶控制记录、a 桶本任务回执都不算待处置。
        touch = approved_touch_paths(task)
        # 单点扩面授权（authorize record choice=expand）与分类器同一来源：这些路径虽然不在
        # 批准触碰面内，但已进交付桶 e，收工覆盖核对必须认它们（2026-12-01 盲审 #6——
        # 此前扩面文件进得了交付，`stop --keep` 却因"超出原 touch_paths"被拒）。
        expand_patterns = scope.expansion_patterns(ctx.root, task)
        receipts = task_receipts(ctx.root)
        try:
            classified = scope.classify_candidates(ctx.root, task, receipts=receipts)
        except TaskError:
            raise
        except Exception as exc:  # noqa: BLE001 — 分类失败要给结构化出口，不能裸异常
            raise TaskError("WF_SCOPE_UNRESOLVED", {
                "reason": "stop classification failed",
                "error": str(exc)[:300],
                "exits": ["先修复工作区/记录后重试", "或 `wf repair` 核对记录后重试"]})
        pending = sorted(set(classified["buckets"]["e"]) & dirty)
        if not paths and choice_now != "transfer":
            if pending:
                raise TaskError("WF_RECORD_INVALID",
                                {"reason": "本任务仍有未提交改动，收工决定须在 subject 列出覆盖路径",
                                 "unlisted": pending,
                                 "exits": ["用 `stop --draft` 取预填路径后重试",
                                           "没有业务 WIP 时 subject 可留空；控制记录不列入"]})
        commit_result = None
        items = []
        for relative in paths:
            try:
                items.append(fingerprint.item(ctx.root, relative))
            except records.RecordInvalid as exc:
                raise TaskError("WF_PATH_INVALID", {"reason": str(exc), "path": relative})

        def covered(candidate, patterns):
            if any(candidate == pattern
                   or paths_mod.match_declared(ctx.root, pattern, candidate,
                                              candidates=pending) for pattern in patterns):
                return True
            # 扩面授权的匹配与 classifier 的 `_expand_hit` 同口径（字面优先 / 前缀 / glob）。
            return any(candidate == pat or candidate.startswith(pat + "/")
                       or paths_mod.match_declared(ctx.root, pat, candidate,
                                                   candidates=pending) for pat in expand_patterns)

        unlisted = [item for item in pending if not covered(item, paths)]
        if unlisted:
            raise TaskError("WF_WORKSPACE_UNRESOLVED",
                            {"reason": "收工选择未覆盖本任务全部未提交改动",
                             "unlisted": unlisted, "declared": paths})
        if keep_paths:
            out_of_scope = [item for item in keep_paths if not covered(item, touch)]
            if out_of_scope:
                raise TaskError("WF_WORKSPACE_UNRESOLVED",
                                {"reason": "保留 WIP 只适用于当前批准范围内且归属明确的路径",
                                 "out_of_scope": out_of_scope, "approved": touch,
                                 "exits": ["把面外路径从 `subject` 里去掉（保留只登记本任务交付面内的路径）",
                                           "这些路径确实属于本任务：回 Plan 补进 touch_paths 重新批准后再收工",
                                           "不属于本任务：改用 `choice=commit`（需人给提交授权）或另行处置"]})
            # 机制稿 §4.3（2026-11-27 人裁）：无归属、跨任务混杂或外来改动不能纳入 keep 例外。
            # 归属按本任务 e ∪ a 判：a 是**本任务回执**路径（baseline-apply 等），同样是本任务
            # 交付，不能因它在 receipts 里就被判 foreign（2026-11-28 外审 A2-2 死路 B）。
            owned = set(classified["buckets"]["e"]) | set(classified["buckets"]["a"])
            foreign = [item for item in keep_paths if item not in owned]
            if foreign:
                raise TaskError("WF_WORKSPACE_UNRESOLVED",
                                {"reason": "保留 WIP 只能登记本任务归属的未提交路径",
                                 "foreign": foreign, "owned": sorted(owned),
                                 "exits": ["把这些路径从 subject 移除，或改选 commit/transfer/reverse 处置",
                                           "由人实际处置这些改动后重试"]})
            # 开工前就在工作区、归属未确认的路径（e 桶的 preexisting 子集）不机械阻断：设计稿
            # §4.2 九轮 b-1 明确它们"只证明允许改、不证明是本任务改的"，事实由 Check/status 的
            # `preexisting_in_scope` 上抛（不落第二事实源，第十三轮复审 F3）。
        if choice_now == "keep":
            commit_result = None
        elif choice_now == "commit":
            # R7：`choice=commit` 条目本身就是该条 `subject` 的提交授权，不看位置。
            grant_paths = list(commit_paths)
            uncovered = [item for item in commit_paths if not covered(item, grant_paths)]
            if not commit_paths or uncovered:
                raise TaskError("WF_COMMIT_NOT_AUTHORIZED",
                                {"reason": "提交授权须覆盖本次收工的每个路径",
                                 "uncovered": uncovered, "grant_paths": grant_paths})
            # 归属同口径（机制稿 §4.3，2026-11-27 人裁 §20）：授权覆盖后再核归属——提交只能覆盖
            # 本任务 e 桶路径，不能借人签 grant 把 d/c 档（他人登记的未处置 WIP）一并入库。
            # 顺序先授权后归属：未覆盖的授权仍报 WF_COMMIT_NOT_AUTHORIZED（既有契约）。
            owned_commit = set(classified["buckets"]["e"]) | set(classified["buckets"]["a"])
            # 上次执行在"提交后、写记录前"中断时，同一批路径已在 attributed（带本任务 trailer）里：
            # 重入按幂等续做，不再判 foreign（否则收工永远补不上记录）。
            owned_commit |= set(classified.get("attributed") or [])
            foreign_commit = [item for item in commit_paths if item not in owned_commit]
            if foreign_commit:
                raise TaskError("WF_WORKSPACE_UNRESOLVED",
                                {"reason": "提交只能覆盖本任务归属的路径",
                                 "foreign": foreign_commit, "owned": sorted(owned_commit),
                                 "exits": ["把这些路径从 subject 移除，或先按归属处置（排除/承接/人裁）",
                                           "改选 transfer/reverse（同样只覆盖本任务路径）"]})
            # K6 第 2/5 类第二份确认已退役（2026-12-13 人裁）：授权覆盖 + 归属已在上面核过。
            commit_result = None      # 锁外提交后再填（见下方提交窗口）
            if not commit_paths:
                commit_result = {"committed": False, "reason": "no commit paths"}
        elif choice_now == "reverse":
            # reverse 只核"撤销是否已实际完成"：归属门禁不能套用（撤销后路径既不在 uncommitted
            # 也不在 attributed，e 桶为空——门禁会永远拒绝合法的未提交撤销，第十四轮复审 F2）。
            # 归属风险由"只删不改"与捕获的 dirty 判据承担；commit 才需要 e 桶口径（见下）。
            dirty = [item for item in paths
                     if scope.git(ctx.root, "status", "--porcelain", "--", item)[1].strip()]
            if dirty:
                raise TaskError("WF_WORKSPACE_UNRESOLVED",
                                {"reason": "反向修正尚未实际完成（路径仍有差异）", "dirty": dirty})
            commit_result = {"reversed": True, "paths": paths}
        else:  # transfer
            # 承接对象用**专用字段** `target_task`（与 repair 的 disposition 同一约定，机制稿 §5.6）；
            # subject 只列待承接路径。早期实现把 subject 首项当 id，导致 id 与路径混在一张清单里
            # 被逐项指纹化，实际无法表达"承接任务 + 待承接路径"（2026-11-05 第七轮复审后续查证）。
            declared = decisions[0]
            target = str(declared.get("target_task") or "").strip()
            # 不做"subject 首项即 id"的兼容回退：真实 WIP 路径可能与任务 id 同形，
            # 回退会把它从核验面里静默移走（2026-11-05 第八轮复审 F8-1）。
            wip_paths = paths
            if not target or not TASK_ID_RE.match(target):
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "transfer 须在 Decision.target_task 给出承接任务 id",
                    "target_task": declared.get("target_task"), "subject": declared.get("subject"),
                    "exits": ["补 Decision.target_task 后重试",
                              "改选 keep 保留 WIP（当前批准范围内）",
                              "由人实际处置这些改动后重试"],
                })
            target_task = load_task(ctx.root, target)
            if target_task is None or target == task_id:
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "transfer 须给出存在且不同于本任务的具名承接任务 id",
                    "target": target, "is_self": target == task_id,
                    "exits": ["补一个存在且属于其他任务的 Decision.target_task 后重试",
                              "先新建并批准承接任务，再重试本次收工",
                              "改选 keep 保留 WIP（当前批准范围内）"],
                })
            # 「选择不等于已落实」（设计稿 §4.4）：承接必须可核——任务未归档、已批准，
            # 且批准触碰面覆盖待承接的全部路径；否则保留待决，不写 resolved。
            if target_task.get("status") == "archived" or target_task.get("terminal"):
                raise TaskError("WF_RECORD_INVALID", {
                    "reason": "承接任务已归档/终止，不能承接 WIP",
                    "target": target, "status": target_task.get("status"),
                    "terminal": target_task.get("terminal"),
                    "exits": ["改选一个未归档、已批准且覆盖这些路径的任务承接",
                              "由人实际处置这些改动后重试",
                              "改选 keep 保留 WIP（当前批准范围内）"],
                })
            # 承接范围与写入口同一判定（F7-2）：已开工任务不回退可变 plan，空数组照用
            target_approved = approved_touch_paths(target_task)
            target_plan = target_task.get("plan") or {}
            target_approval = target_plan.get("approval")
            target_approval_valid = _is_approved_plan(target_task, ctx.root)
            uncovered_transfer = [item for item in wip_paths
                                  if not covered(item, target_approved)]
            if not target_approval_valid or uncovered_transfer:
                raise TaskError("WF_APPROVAL_MISSING", {
                    "reason": "承接任务尚未有效批准，或批准触碰面未覆盖待承接路径",
                    "target": target, "approved": target_approved,
                    "approval_valid": target_approval_valid,
                    "uncovered": uncovered_transfer,
                    "exits": ["先让承接任务批准并覆盖这些路径后重试",
                              "改选另一个已批准且覆盖这些路径的承接任务",
                              "由人实际处置这些改动，或改选 keep 保留 WIP"],
                })
            commit_result = {"transferred_to": target,
                             "approved": target_approved,
                             "approval": target_approval}
        action = None
        stop_commit_error = None
        if not (choice_now == "commit" and commit_paths):
            _existing_plan = _task_commit_plan(task)
            if _existing_plan is not None:
                _landing_detail = _plan_irreversible_landing_detail(
                    ctx.root, _existing_plan, task_id, task=task)
                _landing = _landing_detail["state"]
                if _landing == "violating":
                    _raise_plan_landing_violation(
                        ctx, _landing_detail, task_id, "session.stop")
                if _landing == "unknown":
                    _raise_plan_landing_unknown(ctx.root, _existing_plan, task_id,
                                                _existing_plan.get("operation") or "session.stop")
                if _landing == "landed":
                    raise TaskError("WF_ACTION_INCOMPLETE", {
                        "reason": "an unfinished stop already landed its commit",
                        "task": task_id, "head": actions.head_of(ctx.root),
                        "exits": ["先用原决定重入 stop 完成剩余步骤",
                                  "不要用 keep/reverse/transfer 覆盖已落地提交"],
                    }, next_="先重入原 stop 决定完成剩余步骤")
                _clear_pending_operation(task)
        if choice_now == "commit" and commit_paths:
            decision_digest = _operation_decision_digest(decisions, {"choice": choice})
            existing_plan = _task_commit_plan(task)
            same_operation = _pending_operation_matches(task, "session.stop")
            if existing_plan is not None and not same_operation:
                _landing_detail = _plan_irreversible_landing_detail(
                    ctx.root, existing_plan, task_id, task=task)
                _landing = _landing_detail["state"]
                if _landing == "violating":
                    _raise_plan_landing_violation(
                        ctx, _landing_detail, task_id, "session.stop")
                if _landing == "unknown":
                    _raise_plan_landing_unknown(ctx.root, existing_plan, task_id,
                                                existing_plan.get("operation") or "session.stop")
                if _landing == "landed":
                    raise TaskError("WF_ACTION_INCOMPLETE", {
                        "reason": "another unfinished operation already landed its commit",
                        "task": task_id, "operation": existing_plan.get("operation"),
                        "head": actions.head_of(ctx.root),
                        "exits": ["先重入原操作完成剩余步骤，不要用新的收工决定覆盖已落地内容",
                                  "按 `status --task` 核对未完成操作"],
                    }, next_="先完成已落地的原操作剩余步骤")
            if same_operation and (existing_plan.get("authorization") or {}).get(
                    "decision_digest") != decision_digest:
                # 同一操作重试必须消费原计划；只有首个不可逆副作用尚未发生、且调用方
                # 明确给出不同的新决定时，才按新操作固定新内容。
                _landing_detail = _plan_irreversible_landing_detail(
                    ctx.root, existing_plan, task_id, task=task)
                _landing = _landing_detail["state"]
                if _landing == "violating":
                    _raise_plan_landing_violation(
                        ctx, _landing_detail, task_id, "session.stop")
                if _landing == "unknown":
                    _raise_plan_landing_unknown(ctx.root, existing_plan, task_id, "session.stop")
                if (_landing == "landed"
                        or _task_has_proven_commit_failure(task, root=ctx.root) is not None):
                    raise TaskError("WF_SEMANTIC_DECISION", {
                        "reason": "a different decision arrived after this stop operation started",
                        "task": task_id, "operation": "session.stop",
                        "recorded_decision": (existing_plan.get("authorization") or {}).get(
                            "decision_digest"),
                        "supplied_decision": decision_digest,
                        "head": actions.head_of(ctx.root),
                        "exits": ["用原决定与已固定内容续做，或由人核对已落地提交后处置",
                                  "首次提交被退回且内容确实变化时，用一份新决定重新发起操作"],
                    }, next_="同一收工操作已固定原内容；恢复原字节重入或用新决定重新发起")
                same_operation = False
            if same_operation and isinstance(existing_plan, dict):
                action = _pending_operation_action(task, "session.stop") or (
                    task.get("action") if isinstance(task.get("action"), dict) else {})
                plan = existing_plan
                seg = (plan.get("segments") or {}).get("commit") or {}
                fixed_paths = list(seg.get("paths") or commit_paths)
                stop_expected = dict(seg.get("expected_ids") or {})
                _commit_detail = _plan_landed_since_head_detail(
                    ctx.root, plan, "commit", task_id, task=task)
                _commit_state = _commit_detail["state"]
                if _commit_state == "violating":
                    _raise_plan_landing_violation(
                        ctx, _commit_detail, task_id, "session.stop")
                if _commit_state == "unknown":
                    _raise_plan_landing_unknown(ctx.root, plan, task_id, "session.stop")
                commit_landed = _commit_state == "landed"
                if not commit_landed:
                    _ensure_stop_shared_structure_refs(
                        ctx, task_id, fixed_paths, resume_plan=True)
            else:
                fixed_paths = list(commit_paths)
                stop_expected = delivery_blob_ids(ctx.root, fixed_paths)
                _ensure_stop_shared_structure_refs(ctx, task_id, fixed_paths)
                _verify_delivery_grants("session.stop", task_id, commit_entries, stop_expected)
                plan = {
                    "schema": 1,
                    "operation": "session.stop",
                    "action_id": None,
                    "authorization": {"decision_digest": decision_digest,
                                      "choice": choice, "paths": fixed_paths},
                    "head_before": actions.head_of(ctx.root),
                    "segments": {
                        "commit": {"paths": fixed_paths,
                                   "expected_ids": dict(stop_expected),
                                   "deletions": []},
                    },
                }
                inputs = {"task": task_id, "choice": choice,
                          "decision_digest": decision_digest,
                          "__commit_plan": plan}
                task, action = _start_task_action(
                    ctx, path, task, "session.stop", holder, inputs,
                    ["record_wip", "pause"])
                plan = _task_commit_plan(task) or plan
                commit_landed = False
            if action.get("state") != "applying":
                action = dict(action, state="applying")
            task["action"] = action
            # 业务提交可能含 git hook/签名，长于记录写：释放项目锁，交给 git 自身的索引锁
            # （与 archive 同一边界）。续做按显式对象键进行；回锁后重核并重读记录。
            stop_lock.release()
            commit_result = None
            try:
                try:
                    if commit_landed:
                        commit_result = {
                            "committed": True, "already_clean": True,
                            "paths": sorted(stop_expected), "committed_now": [],
                            "satisfied": sorted(stop_expected),
                            "head": actions.head_of(ctx.root),
                        }
                    else:
                        commit_result = _commit_paths(ctx.root, fixed_paths,
                                                      f"wf: wip {task_id}\n\nwf-task: {task_id}"
                                                      f"{_chain_trailer(task)}",
                                                      expected_ids=stop_expected)
                except TaskError as exc:
                    stop_commit_error = exc
                if stop_commit_error is None:
                    leftover = [item for item in scope.uncommitted_paths(ctx.root)
                                if item in set(fixed_paths)]
                    if leftover:
                        raise TaskError("WF_PERSISTENCE_FAILED",
                                        {"reason": "收工提交后仍有未提交差异", "leftover": leftover,
                                         "stage": "stop.wip", "task": task_id,
                                         "exits": [f"核对 facts.leftover 后重入 `stop --task {task_id} --decision <同一决定>`",
                                                   "或由人实际处置这些残留改动后重试"]})
            finally:
                stop_lock = lock.acquire(ctx.root, holder_hint="stop-record", scopes=[f"task:{task_id}"])
                record, holder = action_holder(ctx)
                fresh = records.load_json(os.path.join(path, "task.json"))
                if int(fresh.get("revision", 0)) != int(task.get("revision", 0)):
                    raise TaskError("WF_PERSISTENCE_FAILED", {
                        "reason": "收工提交期间任务记录被改写（本次未写入 WIP 记录）",
                        "committed": commit_result,
                        "task": task_id,
                        "saved_revision": int(task.get("revision", 0)),
                        "current_revision": int(fresh.get("revision", 0)),
                        "stage": "stop.wip",
                        "exits": [f"按当前状态重跑 `stop --task {task_id} --decision <同一决定>`"
                                  "（提交按精确路径幂等，不会重复提交）",
                                  "或 `wf repair` 核对记录后重试"]})
                task = fresh
            if stop_commit_error is not None:
                _facts = dict(getattr(stop_commit_error, "facts", None) or {})
                if (_facts.get("rolled_back") is False and _facts.get("head_moved") is True
                        and _facts.get("commit")):
                    _save_task_commit_failure(ctx, task_id, path, "stop.wip",
                                              "session.stop", stop_commit_error)
                    task = records.load_json(os.path.join(path, "task.json"))
                if stop_commit_error.code not in ("WF_PERSISTENCE_FAILED",
                                                  "WF_COMMIT_NOT_AUTHORIZED"):
                    raise stop_commit_error
                raise _commit_stage_failure(
                    stop_commit_error, stage="stop.wip", task_id=task_id,
                    retry=(f"恢复首次固定时核过的那份原字节后重入 "
                           f"`stop --task {task_id} --decision <同一决定>`；"
                           f"若内容确实要变，由人给出覆盖新内容的新决定")) from stop_commit_error
        # 同一对象重复 `stop` 不得静默覆盖上一次人签：已有未处置 WIP 时，本次决定
        # 必须显式 `replace_previous=true`（上方守卫）。这里不再保留只写不读的
        # `wip_history`；上一次去向要么已处置，要么由人的显式覆盖决定取代。
        if choice_now == "commit" and commit_paths:
            _clear_pending_operation(task)
        _keep_set = set(keep_paths)
        _keep_items = [item for item in items if item.get("path") in _keep_set]
        # transfer 的承接关系要靠 `wip.paths` + `resolved.evidence.transferred_to` 一起读：
        # 只写 keep 组会让单独 transfer 的路径在归属面消失（2026-12-12 复核）。
        _transfer_items = ([item for item in items
                            if item.get("path") in set(paths)]
                           if choice_now == "transfer" else [])
        _keep_decision = (keep_entries[0] if keep_paths and keep_entries
                          else decisions[0])
        _handoff = task.setdefault("handoff", {})
        _handoff["wip"] = {
            "decision": _keep_decision,
            "object": object_ref,
            "task_id": task_id,
            "step_id": task.get("phase"),
            # keep 组 + transfer 组；commit/reverse 不写入（按提交/反向事实收口）。
            "paths": _keep_items + _transfer_items,
            "risks": [item.get("reason") for item in decisions],
            "pending": [],
            # 有 keep 组就是「保留未处置」；没有 keep 时按实际处置写解除结论与证据（机制稿 §6.4）
            "resolved": None if keep_paths else {
                "choice": choice,
                "evidence": commit_result,
                "at": records.now_str(),
            },
        }
        task["paused"] = True
        if action is not None:
            inputs = dict(action.get("inputs") or {"task": task_id, "choice": choice})
            if action.get("state") != "done":
                task = _finish_task_action(ctx, path, task, "session.stop", holder,
                                           inputs, action)
            else:
                task = save_task(ctx.root, path, task)
        else:
            inputs = {"task": task_id, "choice": choice}
            task, action = _start_task_action(ctx, path, task, "session.stop", holder, inputs,
                                              ["record_wip", "pause"])
            task = _finish_task_action(ctx, path, task, "session.stop", holder, inputs, action)
    finally:
        stop_lock.release()
    # 收工把任务置为暂停：恢复入口是 `task-resume`（与"今天先停"同一个出口）。
    # 此前回「同对象恢复需核真实 WIP 与批准范围」——那是判断，不是入口名。
    return codes.result(
        "WF_OK",
        object={"id": task_id, "name": task.get("title")},
        position_=codes.position(scope="task", phase=task.get("phase"), task_id=task_id),
        next_="wf task-resume（恢复同一个对象继续推进；保留的 WIP 只作事实、恢复时核）",
        facts={"wip": task["handoff"]["wip"], "commit": commit_result},
    )




def subject_paths(subject):
    """Decision.subject 中的路径/对象列表：接受数组或 `,;/换行/空格` 分隔的字符串。

    任务归档与实例结束共用这一口径（唯一实现）；只认数组会拒掉 help 示例里常见的
    "一条决定写多路径"。
    """
    if isinstance(subject, list):
        return [str(item).strip() for item in subject if str(item).strip()]
    if not isinstance(subject, str):
        return []
    import re

    # 空格也算分隔：help 示例是单路径，AI 很容易写成空格分隔；拒收只会浪费一轮试错
    return [token.strip() for token in re.split(r"[,;\n\s]+", subject) if token.strip()]


def _subject_paths(subject):
    """兼容旧调用点：同一实现。"""
    return subject_paths(subject)


def _removal_attributed(ctx, path, task, receipts):
    """该路径的"已不存在"是否有本任务的删除/改名事实支撑（机制稿 §4.2 触碰路径含删除与旧路径）。"""
    from . import scope as scope_mod

    # attributed_paths 返回的是路径列表（不是带 changes 的字典）：判定归属用成员关系
    attributed = scope_mod.attributed_paths(ctx.root, task.get("id"),
                                            task.get("baseline_head")) or []
    if path in set(attributed) and not os.path.exists(join(ctx.root, path)):
        return True
    for receipt in receipts or []:
        for change in receipt.get("changes") or []:
            if isinstance(change, dict) and change.get("path") == path:
                after = change.get("after")
                if isinstance(after, dict) and after.get("exists") is False:
                    return True
    return False


def inspect(ctx, short=False):
    from . import runs as runs_mod

    active, archived = _task_dirs(ctx.root)
    # 一次遍历建立 task/run/binding 引用视图（机制稿 §8.5）；读不出的记录进 unknown，
    # 引用核对与策展统计都不把「读不出」当成「不存在」。
    view = _reference_view(ctx.root)
    tasks = view["tasks"]
    ids = {}
    for path, task in tasks:
        identifier = task.get("id")
        # 非字符串 id 是记录结构缺口：按"未知 id"归组，不让不可哈希值把 inspect 抛成内部错误
        key = identifier if isinstance(identifier, str) else None
        ids.setdefault(key, []).append(os.path.relpath(path, str(ctx.root)))
    duplicates = {key: value for key, value in ids.items() if len(value) > 1}
    broken_dirs = broken_task_dirs(ctx.root)
    receipts = task_receipts(ctx.root)  # 巡检同样消费可达提交查证（机制稿 §4.5）
    _maint = _maintenance_marker(ctx.root)
    facts = {
        "tasks": {"active": len(active), "archived": len(archived), "total": len(tasks)},
        "duplicate_ids": duplicates,
        "broken_task_dirs": broken_dirs,
        # 维护事实只读 journal 与运行态标记；不设 writer 记录。
        "maintenance": ({"receipts_count": len(receipts), "marker": _maint}
                        if short else {"receipts": receipts, "marker": _maint}),
        "spec": _spec_summary(ctx.root),
        "governance": _governance_summary(ctx.root, tasks, archived, view=view),
        # 治理面声明本轮**未输出**的类别（A5 纪律）：交付后不得再有「未声明且未输出」的类。
        # 2026-11-12：`manual_compare`/`author_order`/`out_of_scope_duplicates` 均已交付，
        # 清单据此清空——空列表本身是断言（「没有隐瞒的类别」），不是省略。
        "governance_omitted": [],
    }
    if not short:
        facts["run_closings"] = {
            run_id: runs_mod.inspect_closing(ctx, run, run_id)
            for run_id, run in sorted(view["runs"].items())
            if run.get("terminal") and eligibility.run_record(run)["schema_current"]
        }
    warnings = []
    for receipt in receipts:
        if receipt["state"] in ("pending_check",):
            warnings.append({"receipt": receipt["operation"], "state": receipt["state"]})
    governance_facts = facts.get("governance") or {}
    for problem in (governance_facts.get("archive_terminals") or {}).get("problems") or []:
        warnings.append({"area": "archive_terminals", "problem": problem})
    for problem in (governance_facts.get("archive_references") or {}).get("dangling") or []:
        warnings.append({"area": "archive_references", "problem": problem})
    for item in (governance_facts.get("archive_references") or {}).get("unknown") or []:
        warnings.append({"area": "archive_references", "unknown": item})
    from . import config as _config_mod

    # 诊断口径：inspect 只报告活配置的结构问题与警告，不把活文件当普通任务默认值。
    _config_record, _config_problems = _config_mod.load_project_config(ctx.root, allow_missing=True)
    _config_diagnostic = _config_mod.diagnostic(_config_problems)
    if _config_diagnostic:
        facts["project_config"] = _config_diagnostic
    for warning in _config_mod.warnings_of(_config_problems):
        warnings.append({"area": "project_config", **warning})
    # D-10：目录数与可解析记录数不一致说明有孤儿目录
    if len(active) != len([1 for _p, t in tasks if t.get("status") != "archived"]):
        warnings.append({"area": "tasks", "problem": "active directory count differs from parsed records",
                         "active_dirs": len(active)})
    return codes.result("WF_OK", position_=codes.position(scope="maintenance" if _maint.get("active") else None),
                        next_=((_config_diagnostic or {}).get("recovery")
                               or "按报告逐项处置；需要修记录时先 `wf repair` 预览（人确认指纹后 --apply）"),
                        facts=facts, warnings=warnings)


def _maintenance_marker(root):
    """运行态维护标记（只读事实，与状态页/写入口/repair 同一投影）。"""
    from . import maintenance as maintenance_mod

    state = maintenance_mod.project(root)
    return {"active": bool(state.get("blocks_writes")),
            "state": state.get("state"),
            "status": state.get("status"),
            "operation": state.get("operation"),
            "blocks_writes": bool(state.get("blocks_writes")),
            "exits": state.get("exits") or []}


def _scan_repo_paths(root):
    """本次巡检可读的合法仓库路径：已跟踪 + 未忽略的未跟踪（不含 `.git/`）。

    只看工作树，不做历史回扫（机制稿 §8.5 的比对范围就是「本次有效 active spec 的合法模式
    × 同一次巡检的项目路径范围」）。读不出就抛 OSError，由调用方记 unknown 而不是当零。
    """
    proc = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", "-z",
                           "--cached", "--others", "--exclude-standard"],
                          cwd=str(root), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return None
    paths = []
    for item in proc.stdout.split("\0"):
        if not item or item.startswith(".git/"):
            continue
        paths.append(item)
    return sorted(set(paths))


def _manual_compare(root):
    """「需人工比对」清单（机制稿 §8.5 三步算法；设计稿 §6.2）。

    分类只有两种：`witnessed`（有当前路径同时命中两份规则——证明适用范围相交，**不证明内容矛盾**）
    与 `potential`（前缀规则不能排除重叠、且无当前见证）。**不判定语义矛盾**：那要人对照正文。
    未知不当零：无合法 paths、条目非法、扫描不可用都进 `unverified`，且不据此给出候选结论。
    """
    from . import paths as paths_mod
    from . import spec as spec_mod

    unverified = []
    entries = []
    for entry in spec_mod.all_specs(root):
        problems = list(entry.get("problems") or []) + list(entry.get("path_problems") or [])
        if problems:
            unverified.append({"path": entry.get("path"), "reason": "spec unparsable or illegal",
                               "problems": problems})
            continue
        if (entry.get("metadata") or {}).get("status") != "active":
            continue
        patterns = [item for item in entry.get("paths") or [] if isinstance(item, str) and item]
        if not patterns:
            unverified.append({"path": entry.get("path"),
                               "reason": "active spec declares no legal paths"})
            continue
        entries.append({"path": entry.get("path"), "patterns": sorted(set(patterns))})

    repo_paths = _scan_repo_paths(root)
    if repo_paths is None:
        unverified.append({"reason": "repository path scan unavailable"})
        repo_paths = []

    hits = {}
    for item in entries:
        matched = {}
        for pattern in item["patterns"]:
            for path in repo_paths:
                if paths_mod.match_path(pattern, path):
                    matched.setdefault(path, set()).add(pattern)
        hits[item["path"]] = matched

    witnessed, potential = [], []
    for index, left in enumerate(entries):
        for right in entries[index + 1:]:
            pair = [left["path"], right["path"]]
            shared = sorted(set(hits[left["path"]]) & set(hits[right["path"]]))
            if shared:
                pairs = sorted({tuple(sorted((sorted(hits[left["path"]][path])[0],
                                              sorted(hits[right["path"]][path])[0])))
                                for path in shared})
                witnessed.append({
                    "pair": pair,
                    "patterns": [[a, b] for a, b in pairs],
                    "witnesses": shared,
                    "class": "witnessed",
                    "label": "已证实交集",
                })
                continue
            unexcluded = [[a, b] for a in left["patterns"] for b in right["patterns"]
                          if not paths_mod.provably_disjoint(a, b)]
            if not unexcluded:
                continue     # 全部模式组合可证不相交 → 不进比对候选
            potential.append({
                "pair": pair,
                "unexcluded": unexcluded,
                "basis": "前缀检查不能排除、无当前路径见证",
                "class": "potential",
                "label": "待核实的潜在交集",
            })

    return {
        "witnessed": witnessed,
        "potential": potential,
        "unverified": unverified,
        "counts": {"witnessed": len(witnessed), "potential": len(potential),
                   "candidates": len(witnessed) + len(potential),
                   "unexpanded": 0},
        "scan": {"spec_files": len(entries) + len(unverified), "repo_paths_scanned": len(repo_paths)},
    }


def _author_order(root):
    """`author` 复核顺序（机制稿 §8.5 知识治理清单）：`extracted` 前置、`author=ai` 优先。

    只给**顺序与依据**，不判「该不该复核」——那是人按正文与证据决定。
    """
    from . import spec as spec_mod

    queue = []
    for entry in spec_mod.all_specs(root):
        problems = list(entry.get("problems") or []) + list(entry.get("path_problems") or [])
        if problems or (entry.get("metadata") or {}).get("status") != "active":
            continue
        metadata = entry.get("metadata") or {}
        verified = metadata.get("verified_at")
        extracted = verified in (None, "extracted")
        author = metadata.get("author")
        reasons = []
        if extracted:
            reasons.append("extracted" if verified == "extracted" else "verified_at 缺失")
        if author == "ai":
            reasons.append("author=ai")
        queue.append((0 if extracted else 1, 0 if author == "ai" else 1,
                      entry.get("path") or "", {
                          "path": entry.get("path"),
                          "author": author,
                          "verified_at": verified,
                          "reason": " 且 ".join(reasons) if reasons else "已核实的 human 结论",
                      }))
    queue.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in queue]


def _out_of_scope_duplicates(root):
    """知识拒绝项的重复登记核对（机制稿 §8.4：同 concept 多文件由巡检报重复）。

    一概念一文件；重提只追加 `## 既往请求`，不新建文件。出现多份即**报重复登记**，
    由人合并或删除——不自动取舍（哪一份是权威是判断，不是事实）。
    读不出/无 concept 的文件单列 `unverified`：未知不当零。
    """
    from . import spec as spec_mod

    directory = join(root, ".wf/out-of-scope")
    if not os.path.isdir(directory):
        return {"duplicates": [], "unverified": [], "files": 0}
    by_concept = {}
    unverified = []
    files = 0
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".md"):
            continue
        relative = f".wf/out-of-scope/{name}"
        try:
            with open(os.path.join(directory, name), "r", encoding="utf-8") as handle:
                metadata, problems = spec_mod.parse_frontmatter_text(handle.read())
        except OSError as exc:
            unverified.append({"path": relative, "reason": f"unreadable: {exc}"})
            continue
        files += 1
        concept = metadata.get("concept")
        if problems or not isinstance(concept, str) or not concept:
            unverified.append({"path": relative,
                               "reason": "frontmatter unparsable or concept missing",
                               "problems": problems})
            continue
        by_concept.setdefault(concept, []).append(relative)
    duplicates = [{"concept": concept, "files": sorted(paths)}
                  for concept, paths in sorted(by_concept.items()) if len(paths) > 1]
    return {"duplicates": duplicates, "unverified": unverified, "files": files}


def _archive_inventory(root, tasks):
    """巡检提醒和回收统计共用正常/异常归档事实。"""
    # 归档事实的完整性前置：status=archived、terminal 合法、archived_at 可解析且可排序
    normal, abnormal = [], []
    incomplete = []
    for path, task in tasks:
        rel = os.path.relpath(path, str(root)).replace(os.sep, "/")
        if not rel.startswith(".wf/tasks/archive/"):
            continue
        task_id = str(task.get("id") or "")
        terminal = task.get("terminal")
        status = task.get("status")
        archived_at = task.get("archived_at")
        if status != "archived":
            incomplete.append({"task": task_id, "reason": "archived record is not status=archived",
                               "status": status})
            continue
        if terminal not in ("normal", "abnormal"):
            incomplete.append({"task": task_id, "reason": "archived record lacks a legal terminal",
                               "terminal": terminal})
            continue
        stamp = _parse_stamp(archived_at)
        if stamp is None:
            incomplete.append({"task": task_id, "reason": "archived_at missing or unparsable",
                               "archived_at": archived_at})
            continue
        record = (stamp, task_id, task)
        (normal if terminal == "normal" else abnormal).append(record)

    normal.sort(key=lambda item: (item[0], item[1]))
    return normal, abnormal, incomplete


def _inspection_summary(root, archive_inventory, config_data=None):
    """巡检节奏是提示口径：读取活配置，不参与门禁或任务默认值。"""
    if config_data is None:
        config_data = config.load_project_config(root, allow_missing=True)
    every, problem = config.value_of(*config_data, "inspection_every_tasks")
    normal, abnormal, incomplete = archive_inventory
    due = None if problem or incomplete or not every else bool(normal and len(normal) % every == 0)
    return {"every_tasks": every, "normal_archived": len(normal),
            "abnormal_archived": len(abnormal), "due": due, "problem": problem}


def _governance_summary(root, tasks, archived, view=None):
    """inspect 的只读治理提示；样本和引用未核实时保留未知。

    回收窗口等键是提示口径：读取活配置，不参与门禁或任务默认值。
    """
    from . import spec as spec_mod

    view = view or _reference_view(root)
    config_data = config.load_project_config(root, allow_missing=True)
    window, window_problem = config.value_of(*config_data, "spec_reclaim_tasks")
    archive_inventory = _archive_inventory(root, tasks)
    normal, _, incomplete = archive_inventory
    inspection = _inspection_summary(root, archive_inventory, config_data)
    every_problem = inspection["problem"]
    recent = normal[-window:] if window else []
    active_tasks = [task for _path, task in tasks
                    if task.get("status") != "archived" and not task.get("terminal")]

    def curated(task):
        """完整策展清单：缺字段或非列表返回 None（不能当零）。"""
        entries = task.get("curation")
        return entries if isinstance(entries, list) else None

    def entry_path(entry):
        """只接受对象条目；非对象或不可解析返回 None（由调用方记 unknown）。"""
        if not isinstance(entry, dict):
            return None
        path = entry.get("path")
        return path if isinstance(path, str) and path else None

    unknown = []

    # 归档记录不完整：样本不可信，候选与触发都不成立
    for item in incomplete:
        unknown.append(dict(item, reason=f"archive record incomplete: {item['reason']}"))

    # 配置非法：不再计算依赖它的结论（设计稿 §3）
    if window_problem:
        unknown.append({"reason": "invalid spec_reclaim_tasks", "detail": window_problem})
    if every_problem:
        unknown.append({"reason": "invalid inspection_every_tasks", "detail": every_problem})

    # 活动任务同样纳入「未知压制候选」：依赖优先保护，不能把"读不出"当成"没依赖"
    active_refs = set()
    for task in active_tasks:
        entries = curated(task)
        task_label = task.get("id")
        if entries is None:
            unknown.append({"reason": "active task lacks curation list", "task": task_label})
            continue
        for entry in entries:
            path = entry_path(entry)
            if path is None:
                unknown.append({"reason": "active task curation entry unparsable", "task": task_label})
                continue
            if not (isinstance(entry, dict) and entry.get("released")):
                active_refs.add(path)

    if window and len(normal) < window:
        unknown.append({"reason": "not enough normal-archived samples",
                        "have": len(normal), "window": window})
    for _at, task_id, task in recent:
        entries = curated(task)
        if entries is None:
            unknown.append({"reason": "sample lacks curation list", "task": task_id})
            continue
        bad = [entry for entry in entries if entry_path(entry) is None and entry is not None]
        if bad:
            unknown.append({"reason": "sample curation entry unparsable", "task": task_id,
                            "entries": len(bad)})

    referenced_recently = set()
    for _at, _task_id, task in recent:
        for entry in curated(task) or []:
            path = entry_path(entry)
            if path:
                referenced_recently.add(path)

    existing = set(_spec_paths(root))
    # 改名/合并：样本或活动任务引用过、但现在已不存在的 spec 路径无法可靠映射 → unknown
    vanished = sorted({path for path in (referenced_recently | active_refs) if path not in existing})
    for path in vanished:
        unknown.append({"reason": "curation path no longer exists; rename/merge mapping unverifiable",
                        "path": path})

    # 有任何未知就不给候选：候选只在"窗口完整且可解释"时成立
    candidates = []
    if not unknown:
        for path in sorted(existing):
            if path in active_refs or path in referenced_recently:
                continue
            candidates.append({"path": path, "reason": "unreferenced in recent normal archives"})

    # 策展引用统计（机制稿 §8.4：报告名称固定为"策展引用统计"；§8.5 的知识治理部分）。
    # 单一实现在 `spec.curation_stats`，这里传同一次遍历的记录；读不出的记录并入 unknown，
    # 统计不完整就不给出"完整"结论（未知不当零）。
    curation = spec_mod.curation_stats(root, tasks=tasks)
    curation_unknown = list(curation["problems"]) + list(
        (view.get("unreadable") or {}).get("tasks") or [])

    return {
        "archive_terminals": {"problems": _archive_terminal_problems(root, tasks)},
        "archive_references": _archive_reference_summary(root, tasks, view),
        "spec_usage": {
            "reclaim_threshold": window,
            "window_samples": [task_id for _at, task_id, _task in recent],
            "reclaim_candidates": candidates,
            "unknown": unknown,
            "problem": window_problem,
            "statistic_complete": not unknown,
        },
        "curation_references": {
            "counts": curation["counts"],
            "tasks_scanned": curation["tasks"],
            "statistic_complete": not curation_unknown,
            "unknown": curation_unknown,
        },
        # 两级治理输出（机制稿 §8.5）：只给事实与分类，语义矛盾交人对照正文。
        "manual_compare": _manual_compare(root),
        "author_order": _author_order(root),
        "out_of_scope_duplicates": _out_of_scope_duplicates(root),
        "inspection": inspection,
        # 机制稿 §8.5：**四类各自 passed/failed/unknown 及未覆盖对象**，不能只给知识统计就称巡检通过。
        # 三类结论的判定口径（脚本只核结构）：结构探针跑通且未发现处置项 = passed；
        # 发现需处置/待核对项 = failed；样本不足、条目不可解析、声明缺失 = unknown（不当作 0）。
        "four_class_verdicts": _four_class_verdicts(
            tasks,
            archive_terminals=_archive_terminal_problems(root, tasks),
            archive_references=_archive_reference_summary(root, tasks, view),
            spec_usage={"unknown": unknown, "problem": window_problem,
                        "statistic_complete": not unknown},
            incomplete=incomplete,
            every_problem=every_problem,
            manual_compare=_manual_compare(root),
            author_order=_author_order(root),
            out_of_scope_duplicates=_out_of_scope_duplicates(root),
        ),
    }


def _four_class_verdicts(tasks, *, archive_terminals, archive_references, spec_usage,
                         incomplete, every_problem, manual_compare, author_order,
                         out_of_scope_duplicates):
    """四类断言各自的三态结论（机制稿 §8.5）与「未覆盖对象」清单。

    四类＝归档引用 / 归档终态 / 归档 id / 知识（设计稿 §5.4）。每条结论**必须带事实**，
    `unknown` 不等于通过——只要有一类是 unknown，整体就不能称"巡检通过"。
    """
    def verdict(kind, failed, unknown_items):
        if unknown_items:
            status = "unknown"
        elif failed:
            status = "failed"
        else:
            status = "passed"
        return {"class": kind, "status": status, "failed": failed, "unknown": unknown_items}

    # `_archive_terminal_problems` 直接返回条目列表
    terminal_failed = list(archive_terminals or [])
    terminal_unknown = [item for item in incomplete
                        if item.get("reason", "").startswith("archived record lacks")]
    id_failed = [item for item in incomplete if item.get("reason") == "archived record is not status=archived"]
    stamp_unknown = [item for item in incomplete
                     if item in terminal_unknown or item.get("reason") == "archived_at missing or unparsable"]
    reference_failed = list(archive_references.get("dangling") or [])
    reference_unknown = list(archive_references.get("unknown") or [])
    # 三个治理输出直接以条目列表返回（`unverified`/重复项各在其内），这里只按事实分类：
    # 有「未核实/重复/非法」条目即 failed，不把它们降级成通过。
    # 2026-12-04 盲审（r48 P1）：样本不足 = unknown（既不是 0 也不是 failed）。
    # 此前把 unknown 条目算进 failed，干净仓库首日就报“治理失败”，属于把无法成立的
    # 结论当事实输出（设计稿 §0.1 判据句：无消费点的派生结论不该进机制）。
    knowledge_failed = []
    def _items(value):
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            found = []
            for key in ("witnessed", "potential", "unverified"):
                for item in value.get(key) or []:
                    found.append(item if isinstance(item, dict) else {"item": item})
            return found
        return []

    knowledge_failed = (knowledge_failed + _items(manual_compare)
                        + _items(author_order) + _items(out_of_scope_duplicates))
    knowledge_unknown = []
    if spec_usage.get("problem") or every_problem:
        knowledge_unknown = [spec_usage.get("problem") or every_problem]
    verdicts = [
        verdict("archive_references", reference_failed, reference_unknown),
        verdict("archive_terminals", terminal_failed, stamp_unknown),
        verdict("archive_ids", id_failed, []),
        verdict("knowledge", knowledge_failed, knowledge_unknown),
    ]
    uncovered = [item for entry in verdicts for item in entry["failed"] + entry["unknown"]]
    return {
        "verdicts": verdicts,
        "uncovered": uncovered,
        "overall": ("failed" if any(entry["status"] == "failed" for entry in verdicts)
                    else "unknown" if any(entry["status"] == "unknown" for entry in verdicts)
                    else "passed"),
        "note": "unknown 不等于通过；本结论只核结构，语义矛盾交人对照正文",
    }


def _parse_stamp(value):
    """把 archived_at 解析成可排序的 datetime；缺失或不可解析返回 None。"""
    import datetime

    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return stamp


TASK_REF_FIELDS = ("prerequisites", "rework_of", "successor_id")


def _task_record_view(root):
    """任务记录视图：可解析记录 + 读不出的路径（未知不当零）。

    与 `iter_tasks` 同形（`(path, record)`），但**不静默跳过**损坏记录：引用核对与策展
    统计据此区分「不存在」与「读不出」。缺 `task.json` 的非空目录（`broken_task_dirs`）
    同样让视图不完整，一并进 `unreadable`。
    """
    active, archived = _task_dirs(root)
    items, unreadable = [], []
    for path in active + archived:
        rel = os.path.relpath(path, str(root)).replace(os.sep, "/")
        record_path = os.path.join(path, "task.json")
        if not os.path.isfile(record_path):
            # 缺记录目录由 broken_task_dirs 另行报告（空壳跳过，非空并入 unreadable）
            continue
        try:
            record = records.load_json(record_path)
        except records.RecordInvalid as exc:
            unreadable.append({"path": rel, "reason": f"task record unreadable: {exc}"})
            continue
        if isinstance(record, dict):
            items.append((path, record))
        else:
            # 合法 JSON 但非对象（含 `null`）：记录没有可核事实，不能当"没有引用"
            unreadable.append({"path": rel, "reason": "task record is not an object"})
    for broken in broken_task_dirs(root):
        rel = os.path.relpath(broken["path"], str(root)).replace(os.sep, "/")
        unreadable.append({"path": rel, "reason": "task record missing (broken task directory)"})
    return items, unreadable


def _run_record_view(root):
    """实例记录视图 `{run_id: record}` + 读不出的路径（`iter_runs` 的 (None, path) 不当不存在）。"""
    from . import runs as runs_mod

    found, unreadable = {}, []
    try:
        entries = runs_mod.iter_runs(root)
    except OSError as exc:
        return {}, [{"path": ".wf/workflow-runs", "reason": f"run directory unreadable: {exc}"}]
    for record, path in entries:
        rel = os.path.relpath(path, str(root)).replace(os.sep, "/")
        if not isinstance(record, dict):
            unreadable.append({"path": rel, "reason": "run record unreadable"})
            continue
        run_id = record.get("id")
        # 实例的**定位**按文件名（`load_run` 就是 `<id>.json`）；记录里的 id 只作身份事实。
        filename_id = os.path.basename(path)[:-5]
        if not isinstance(run_id, str) or not run_id:
            unreadable.append({"path": rel, "reason": "run record lacks a string id (filename used)"})
        elif run_id != filename_id:
            unreadable.append({"path": rel,
                               "reason": "run record id does not match its filename"})
        found[filename_id] = record
    return found, unreadable


def _reference_view(root):
    """巡检引用视图（机制稿 §8.5：一次遍历建立仅存内存的 task/run 引用视图）。

    旧会话绑定不读、不巡检；引用核对只按任务与实例记录。
    """
    tasks, unreadable_tasks = _task_record_view(root)
    runs, unreadable_runs = _run_record_view(root)
    return {
        "tasks": tasks,
        "runs": runs,
        "unreadable": {"tasks": unreadable_tasks, "runs": unreadable_runs},
    }


def _instance_mapping_refs(run):
    """实例映射里的任务引用（机制稿 §8.5「实例映射」）：`task_map`、`sequence_changes` 与 `cursor`。

    返回 `(refs, structural)`：`refs` 为 `(field, ref)`；`structural` 表示映射本身不可解析
    （非对象/非数组/条目非对象），调用方按 unknown 报告，不静默当成"没有引用"。
    """
    refs, structural = [], False
    task_map = run.get("task_map")
    if task_map is None:
        task_map = {}
    if not isinstance(task_map, dict):
        structural = True
    else:
        for _step_id, mapping in task_map.items():
            if not isinstance(mapping, dict):
                structural = True
                continue
            if mapping.get("task_id") is not None:
                refs.append(("task_map.task_id", mapping.get("task_id")))
            superseded = mapping.get("superseded_ids")
            if superseded is None:
                continue
            if not isinstance(superseded, list):
                structural = True
                continue
            refs.extend(("task_map.superseded_ids", item) for item in superseded
                        if item is not None)
    sequence = run.get("sequence_changes")
    if sequence is None:
        sequence = []
    if not isinstance(sequence, list):
        structural = True
    else:
        for entry in sequence:
            if not isinstance(entry, dict):
                structural = True
                continue
            for field in ("source_task", "task_id", "resume_task"):
                if entry.get(field) is not None:
                    refs.append((f"sequence_changes.{field}", entry.get(field)))
    cursor = run.get("cursor")
    if cursor is not None:
        if not isinstance(cursor, dict):
            structural = True
        elif cursor.get("task_id") is not None:
            refs.append(("cursor.task_id", cursor.get("task_id")))
    return refs, structural


def _dangling_archive_refs(root, tasks, view=None):
    """归档引用核对（机制稿 §8.5 归档引用类）：任务引用、实例映射与历史绑定。

    「读不出」与「不存在」分开：引用视图不完整时只报 unknown（无法排除被引用对象藏在
    读不出的记录里）；视图完整且确实找不到才判 dangling。实例映射按**双向**核：
    任务指向 `run_id`，实例的 `task_map`/`sequence_changes` 也必须指向现存任务。
    `independent_resume` 的引用键是 `termination_action`（实例终止动作 id，按 `run.action.id` 定位）。
    """
    view = view or _reference_view(root)
    known_tasks = {task.get("id") for _path, task in tasks
                   if isinstance(task.get("id"), str) and task.get("id")}
    run_index = view.get("runs") or {}
    run_actions = {}
    action_view_incomplete = False
    malformed_actions = []
    for run_id, run in run_index.items():
        action = run.get("action")
        if action is None:
            continue
        if not isinstance(action, dict):
            action_view_incomplete = True
            malformed_actions.append({"path": f".wf/workflow-runs/{run_id}.json",
                                      "field": "action",
                                      "reason": "run action is not an object"})
            continue
        if action.get("id"):
            run_actions[str(action["id"])] = run_id
    unreadable = view.get("unreadable") or {}
    task_view_incomplete = bool(unreadable.get("tasks"))
    run_view_incomplete = bool(unreadable.get("runs"))
    problems, unknown = [], []

    for area, entries in unreadable.items():
        for entry in entries or []:
            unknown.append(dict(entry, area=area))
    unknown.extend(malformed_actions)

    def _missing(rel, field, ref, incomplete, reason, **extra):
        entry = dict({"path": rel, "field": field, "ref": ref}, **extra)
        if incomplete:
            unknown.append(dict(entry, reason="record view incomplete; cannot verify reference"))
        else:
            problems.append(dict(entry, reason=reason))

    def _reference_value(rel, field, ref, owner):
        """引用值必须是字符串：非字符串是结构缺口，不静默跳过、也不冒充悬空。"""
        if isinstance(ref, str) and ref:
            return True
        unknown.append({"path": rel, "field": field, "ref": None, "owner": owner,
                        "reason": "reference is not a non-empty string"})
        return False

    for path, task in tasks:
        rel = os.path.relpath(path, str(root)).replace(os.sep, "/")
        for field in TASK_REF_FIELDS:
            value = task.get(field)
            if not value:
                continue
            for ref in (value if isinstance(value, list) else [value]):
                if not _reference_value(rel, field, ref, task.get("id")):
                    continue
                if ref not in known_tasks:
                    _missing(rel, field, ref, task_view_incomplete,
                             "referenced task is not in the archive/active view")
        run_id = task.get("run_id")
        if run_id not in (None, ""):
            if _reference_value(rel, "run_id", run_id, task.get("id")):
                if run_id not in run_index:
                    _missing(rel, "run_id", run_id, run_view_incomplete,
                             "referenced run is not in the run view")
        resume = task.get("independent_resume")
        if resume is not None:
            if not isinstance(resume, dict):
                problems.append({"path": rel, "field": "independent_resume", "ref": None,
                                 "reason": "independent_resume is not an object"})
                continue
            action_id = resume.get("termination_action")
            if not resume.get("decision") or not action_id:
                problems.append({"path": rel, "field": "independent_resume", "ref": action_id,
                                 "reason": "independent_resume lacks decision/termination_action"})
            elif str(action_id) not in run_actions:
                _missing(rel, "independent_resume", action_id,
                         run_view_incomplete or action_view_incomplete,
                         "termination action is not in any run record")
            else:
                owner = run_actions[str(action_id)]
                if not run_index[owner].get("terminal"):
                    problems.append({"path": rel, "field": "independent_resume", "ref": action_id,
                                     "reason": "termination action belongs to a run without terminal",
                                     "run": owner})
    for run_id, run in run_index.items():
        rel = f".wf/workflow-runs/{run_id}.json"
        refs, structural = _instance_mapping_refs(run)
        if structural:
            unknown.append({"path": rel, "field": "task_map",
                            "reason": "instance mapping is not parsable"})
        for field, ref in refs:
            if not isinstance(ref, str) or not ref:
                unknown.append({"path": rel, "field": field, "ref": None,
                                "reason": "instance mapping reference is not a non-empty string"})
                continue
            if ref not in known_tasks:
                _missing(rel, field, ref, task_view_incomplete,
                         "instance mapping names a task not in the task view")
    return problems, unknown


def _archive_reference_summary(root, tasks, view=None):
    dangling, unknown = _dangling_archive_refs(root, tasks, view)
    return {"dangling": dangling, "unknown": unknown,
            "status": "failed" if dangling else ("unknown" if unknown else "passed")}


def _spec_paths(root):
    from . import spec as spec_mod

    directory = os.path.join(str(root), ".wf", "spec")
    if not os.path.isdir(directory):
        return []
    found = []
    for base, _dirs, files in os.walk(directory):
        for name in files:
            if name.endswith(".md"):
                found.append(os.path.relpath(os.path.join(base, name), str(root)).replace(os.sep, "/"))
    return found


def _archive_terminal_problems(root, tasks):
    problems = []
    for path, task in tasks:
        rel = os.path.relpath(path, str(root)).replace(os.sep, "/")
        if not rel.startswith(".wf/tasks/archive/"):
            continue
        name = os.path.basename(str(path).rstrip("/"))  # iter_tasks 给的是任务目录本身
        # 三类问题各自独立报：写成 elif 链时，目录名不符会把"记录未提交/未持久化"
        # 一并掩掉，处置项在巡检里看不见。
        if task.get("terminal") not in ("normal", "abnormal"):
            problems.append({"path": rel, "kind": "terminal-missing",
                             "reason": "terminal not recorded",
                             "terminal": task.get("terminal")})
        # 两类失配要能分开消费：拿目录名当 id（`carries_id` 出口）与记录 id 无对应目录
        # （本节）。此前都只剩一句自由文本 reason，巡检输出无法按类筛选。
        if not name.startswith(str(task.get("id"))):
            problems.append({"path": rel, "kind": "dir-name-mismatch",
                             "reason": "record id does not match directory name",
                             "record_id": task.get("id"), "dir_name": name})
        if task.get("terminal") == "abnormal":
            # 异常归档用 _record_committed（记录已入提交且无未提交差异），与 archive_persisted 判据不同
            if not _record_committed(root, rel):
                problems.append({"path": rel, "reason": "abnormal archive record is not committed"})
        elif task.get("terminal") == "normal":
            # 终态未记录时不再跑持久化核对：判据依赖 terminal，缺了只会叠一条推断结果。
            persisted = archive_persisted(root, task)
            if not persisted.get("persisted"):
                problems.append({"path": rel, "reason": "archive record is not persisted",
                                 "detail": persisted.get("reason")})
    return problems


def _spec_summary(root):
    from . import spec as spec_mod

    directory = join(root, ".wf/spec")
    if not os.path.isdir(directory):
        return {"files": 0, "unparsed": []}
    entries, unparsed = [], []
    for base, _dirs, files in os.walk(directory):
        for name in files:
            if not name.endswith(".md"):
                continue
            path = os.path.join(base, name)
            relative = os.path.relpath(path, str(root)).replace(os.sep, "/")
            if spec_mod.is_structure_file(relative):
                continue
            metadata, problems = spec_mod.parse_frontmatter(path)
            if problems:
                unparsed.append(relative)
                continue
            entries.append({"path": relative,
                            "status": metadata.get("status")})
    return {"files": len(entries), "unparsed": unparsed,
            "active": len([item for item in entries if item.get("status") == "active"])}
