"""spec.py — 本地 spec 元数据、匹配排序、预算与变更（机制稿 §8.3、§8.4）。"""

from __future__ import annotations

import re

import datetime
import hashlib
import json
import os

from . import eligibility, paths as paths_mod
from . import records
from .paths import join

VALID_STATUS = ("template", "active", "disabled")
VALID_AUTHOR = ("human", "ai")


class SpecError(Exception):
    def __init__(self, code, facts=None):
        super().__init__(code)
        self.code = code
        self.facts = facts or {}


def parse_frontmatter(path):
    """受限 frontmatter：每行 `key: <JSON值>`；返回 (metadata, problems)。"""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return {}, [f"unreadable: {exc}"]
    return parse_frontmatter_text(text)


def parse_frontmatter_text(text):
    """同上，但作用在**文本**上（写入前校验用，避免为校验先落盘）。"""
    lines = (text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, ["frontmatter missing"]
    metadata = {}
    problems = []
    for line in lines[1:]:
        if line.strip() == "---":
            return metadata, problems
        if not line.strip() or line.strip().startswith("#"):
            continue
        if ":" not in line:
            problems.append(f"invalid frontmatter line: {line!r}")
            continue
        key, raw = line.split(":", 1)
        key = key.strip()
        if key in metadata:
            problems.append(f"duplicate key: {key}")
            continue
        try:
            metadata[key] = json.loads(raw.strip())
        except ValueError:
            problems.append(f"value is not JSON: {key}")
    problems.append("frontmatter not closed")
    return metadata, problems


def validate_metadata(metadata):
    problems = []
    if metadata.get("schema_version") != 1:
        problems.append("schema_version must be 1")
    status = metadata.get("status")
    if status not in VALID_STATUS:
        problems.append(f"status must be in {VALID_STATUS}")
    author = metadata.get("author")
    if author not in VALID_AUTHOR:
        problems.append(f"author must be in {VALID_AUTHOR}")
    verified = metadata.get("verified_at")
    if verified not in (None, "extracted"):
        if not isinstance(verified, str):
            problems.append("verified_at must be a date string, 'extracted' or null")
        else:
            try:
                datetime.date.fromisoformat(verified)
            except ValueError:
                problems.append("verified_at must be a valid ISO date")
    if status == "active":
        if verified is None:
            problems.append("active spec requires verified_at (date or extracted)")
        if not metadata.get("counterexample"):
            problems.append("active spec requires counterexample")
    check = metadata.get("check")
    if check is not None and (not isinstance(check, str) or not check.strip()):
        problems.append("check must be a non-empty string or null")
    clauses = metadata.get("clauses")
    if clauses is not None:
        if not isinstance(clauses, list):
            problems.append("clauses must be an array")
        else:
            seen = set()
            for index, clause in enumerate(clauses):
                if not isinstance(clause, dict):
                    problems.append(f"clauses[{index}] must be an object")
                    continue
                clause_id = clause.get("id")
                if not isinstance(clause_id, str) or not clause_id.strip():
                    problems.append(f"clauses[{index}] requires a non-empty id")
                    continue
                if clause_id in seen:
                    # 只增不改：语义变化必须新建 id 并把旧条置 deprecated，不得复用同一个 id
                    problems.append(f"clauses[{clause_id}] id 重复（只增不改）")
                seen.add(clause_id)
                status = clause.get("status")
                if status not in ("active", "deprecated"):
                    problems.append(f"clauses[{clause_id}] status must be active|deprecated")
                if status == "deprecated":
                    summary = clause.get("deprecated_summary")
                    if not isinstance(summary, str) or not summary.strip():
                        problems.append(f"clauses[{clause_id}] deprecated 条目必须带 deprecated_summary")
                    elif len(summary) > 80:
                        problems.append(f"clauses[{clause_id}] deprecated_summary 超过 80 字符")
    raw_paths = metadata.get("paths")
    valid_paths = []
    path_problems = []
    if raw_paths is not None:
        if not isinstance(raw_paths, list) or any(not isinstance(item, str) for item in raw_paths):
            problems.append("paths must be a string array")
        else:
            for item in raw_paths:
                try:
                    valid_paths.append(paths_mod.validate_glob(item))
                except paths_mod.InvalidPath as exc:
                    # 单条非法：只失效该条，其余条目继续可用（设计稿 §6.1）
                    path_problems.append(f"invalid path entry {item!r}: {exc}")
    return problems, valid_paths, path_problems


def path_violation(root, relative):
    """统一边界判定（项目包含性 + 字面/真实祖先的嵌套仓库）：读写入口共用。"""
    return paths_mod.boundary_violation(root, relative)


def rule_digest(metadata):
    """规则实质摘要：只算 `check` 与 active `clauses`（机制稿 §8.3、v42 K3b「排版不计」）。

    返回 `sha256:` 字符串；规则不可解释（无 check 且无 active clauses）时返回 None，
    由调用方决定是"无实质标准"还是阻断。
    """
    metadata = metadata or {}
    clauses = [{"id": clause.get("id"), "statement": clause.get("statement")}
               for clause in (metadata.get("clauses") or [])
               if isinstance(clause, dict) and clause.get("status") == "active"]
    payload = {"check": metadata.get("check"), "clauses": clauses}
    if not payload["check"] and not clauses:
        return None
    return records.H("wf-spec-rule-v1", payload)


def rule_status(root, path, *, matched=None, depends=None):
    """规则有效性的唯一判定（按问题分开回答，不合并成一个布尔）。

    回答：文件是否存在 / 是否可读 / 是否可解析 / 元数据是否合法 / 是否适用 /
    规则实质摘要 / 当前任务是否依赖该规则 / 是否仍可作为旧 Check 的依据。
    `matched` 由调用方按同一 `match` 计算（规则是否命中当前任务候选路径）；
    `depends` 表示当前任务是否依赖该规则（命中或已策展未解除）。
    """
    absolute = join(root, path)
    _raw_digest, cause, reason = records.file_digest_state(absolute)
    exists = cause != "missing"
    readable = cause is None
    if not exists or not readable:
        state = "missing" if not exists else "unreadable"
        problems = ["file missing"] if not exists else [f"unreadable: {reason}"]
        return {
            "path": path,
            "exists": exists,
            "readable": readable,
            "parseable": False,
            "metadata_valid": False,
            "routable": False,
            "state": state,
            "active": False,
            "applicable": matched,
            "depends": depends,
            "current_task_depends": depends,
            "digest": None,
            "usable_as_check_basis": False,
            "problems": problems,
            "parse_problems": problems,
            "metadata_problems": [],
            "path_problems": [],
            "status": None,
            "violation": None,
        }
    info = load_spec(root, path)
    violation = info.get("violation")
    parse_problems = list(info.get("parse_problems") or [])
    metadata_problems = list(info.get("metadata_problems") or [])
    path_problems = list(info.get("path_problems") or [])
    parseable = not violation and not parse_problems
    metadata_valid = parseable and not metadata_problems
    metadata = info.get("metadata") or {}
    status_value = metadata.get("status") if parseable else None
    if violation:
        state = "unroutable"
    elif parse_problems:
        state = "frontmatter_invalid"
    elif metadata_problems:
        state = "metadata_invalid"
    elif status_value != "active":
        state = "inactive"
    else:
        state = "ok"
    active = state == "ok"
    digest = rule_digest(metadata) if metadata_valid else None
    return {
        "path": path,
        "exists": True,
        "readable": True,
        "parseable": parseable,
        "metadata_valid": metadata_valid,
        "routable": bool(info.get("routable")),
        "state": state,
        "active": active,
        "applicable": matched,
        "depends": depends,
        "current_task_depends": depends,
        "digest": digest,
        "usable_as_check_basis": bool(active and depends is not False),
        "problems": parse_problems + metadata_problems,
        "parse_problems": parse_problems,
        "metadata_problems": metadata_problems,
        "path_problems": path_problems,
        "status": status_value,
        "violation": violation,
    }


def rule_content_problems(relative, content):
    """写入前对规则正文的同一判据（baseline-apply / spec-update 共用）。"""
    if not str(relative).startswith(".wf/spec/") or is_structure_file(relative):
        return []
    metadata, parse_problems = parse_frontmatter_text(content)
    if parse_problems:
        return list(parse_problems)
    metadata_problems, _valid_paths, _path_problems = validate_metadata(metadata)
    return list(metadata_problems)


def curation_digest_changed(entry, current_rule_digest):
    """策展记录与当前规则是否不同（唯一判定）。

    只认当前 schema 的规则实质摘要；缺 `substantive_digest` 的旧策展记录按旧记录处理，
    不再回退整文件摘要（D1 人裁 2026-12-17）。`None` 是纯文档规则（无 check 且无
    active clauses）的合法实质摘要，`None == None` 必须判未变化，不能把当前 schema
    的纯规则永久判成旧记录。同一规则只改排版时，实质摘要不变，因此不算“本任务改过”。
    """
    if not isinstance(entry, dict):
        return False
    if "substantive_digest" not in entry:
        return True
    return entry.get("substantive_digest") != current_rule_digest


def _path_list(change, key):
    """`old_paths` / `new_paths` 归一：接受数组，或按 `,;/空白` 分隔的字符串。

    AI 首用很容易写成单个字符串（"new_paths": ".wf/spec/x.md"）；以前会在
    `old_paths + new_paths` 处抛裸 TypeError（internal error，违反 K10），现在自动拆分并给类型错误出口。
    """
    from . import paths as paths_mod

    try:
        return paths_mod.path_list(change, key)
    except paths_mod.InvalidPath as exc:
        raise SpecError("WF_PATH_INVALID",
                        {"reason": str(exc), "key": key, "value": change.get(key),
                         "example": {"new_paths": [".wf/spec/rules/x.md"]}})


def load_spec(root, relative):
    absolute = join(root, relative)
    violation = path_violation(root, relative)
    if violation:
        return {"path": relative, "metadata": {}, "paths": [], "problems": [f"unroutable: {violation}"],
                "parse_problems": [f"unroutable: {violation}"], "metadata_problems": [],
                "path_problems": [], "routable": False, "violation": violation, "digest": None}
    metadata, parse_problems = parse_frontmatter(absolute)
    errors, valid_paths, path_problems = validate_metadata(metadata)
    problems = list(parse_problems) + list(errors)
    # 整段解析/元数据不可靠 → 整文件不可路由；单条路径非法只失效该条
    routable = not parse_problems and not errors
    return {"path": relative, "metadata": metadata, "paths": valid_paths,
            "problems": problems, "parse_problems": list(parse_problems),
            "metadata_problems": list(errors), "path_problems": path_problems,
            "routable": routable, "digest": records.file_digest_state(absolute)[0]}


# `.wf/spec/` 顶层由框架模板定义的结构文件（索引与两份 checklist），不是规则：
# 它们由 spec-update 的三段同步维护（机制稿 §8.5），从不参与按 paths 的规则匹配，
# 也不该被元数据校验当成"缺 frontmatter 的规则"。此前 `all_specs` 把它们当规则加载，
# 出厂模板因此自带 3 条元数据问题（dogfood 会话 1 收工前被迫手工补 frontmatter）。
# 只排除顶层的这三个框架定义名字；子目录里同名文件仍按规则校验。
SPEC_STRUCTURE_FILES = ("index.md", "pre-dev-checklist.md", "quality-checklist.md")


def is_structure_file(relative):
    """`.wf/spec/` 根下的索引/检查清单是框架结构文件，不是规则，不参与策展/元数据核验。"""
    return str(relative) in tuple(f".wf/spec/{name}" for name in SPEC_STRUCTURE_FILES)


def all_specs(root):
    directory = join(root, ".wf/spec")
    found = []
    if not os.path.isdir(directory):
        return found
    for base, _dirs, files in os.walk(directory):
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            absolute = os.path.join(base, name)
            relative = os.path.relpath(absolute, str(root)).replace(os.sep, "/")
            if os.path.dirname(relative) == ".wf/spec" and name in SPEC_STRUCTURE_FILES:
                continue
            found.append(load_spec(root, relative))
    return found


def sort_key(entry, matched_path):
    metadata = entry["metadata"]
    best = None
    for pattern in entry["paths"]:
        if not paths_mod.match_path(pattern, matched_path):
            continue
        literal = len(paths_mod.literal_prefix(pattern))
        wildcards = sum(segment.count("*") + segment.count("?") for segment in pattern.split("/"))
        exact = 0 if pattern == matched_path else 1
        candidate = (exact, -literal, wildcards, -len(pattern), entry["path"])
        if best is None or candidate < best:
            best = candidate
    return best


def match(root, candidate_paths):
    """按 paths 匹配并按固定排序键排序。

    不可解析条目仍回显；`matches` 表示该条目**合法路径**是否命中本次候选面。非法 glob
    按条失效（设计稿 §6.1）：路径类问题只作 warning，合法条目继续生效；元数据问题才可能
    让整条规则不可路由，由调用方按 `matches`/策展状态决定是否阻断。
    """
    hits = {}
    unparsed = []
    for entry in all_specs(root):
        routable = bool(entry.get("routable", not entry.get("problems")))
        matched_entry = False
        # 可路由规则只在 status=active 时参与命中；不可路由规则仍按合法 paths 计算
        # 是否命中当前候选面（用于区分“命中本任务的坏规则”与“无关坏规则”）。
        if entry["metadata"].get("status") == "active" or not routable:
            for candidate in candidate_paths:
                key = sort_key(entry, candidate)
                if key is None:
                    continue
                matched_entry = True
                if routable:
                    hits.setdefault(entry["path"], (key, entry))
        if not routable:
            # 元数据坏了但仍能算出合法 paths 是否命中：无关任务只 warning，
            # 命中本任务的才进入阻断（否则一条无关规则的 author 笔误会挡住批量读取）。
            unparsed.append({"path": entry["path"], "problems": entry["problems"],
                             "kind": "metadata", "matches": matched_entry})
        if entry.get("path_problems"):
            unparsed.append({"path": entry["path"], "problems": entry["path_problems"],
                             "kind": "path", "routable": routable,
                             "matches": matched_entry})
    ordered = sorted(hits.values(), key=lambda item: item[0])
    return [entry for _key, entry in ordered], unparsed


def load_one_with_budget(root, relative, budget):
    """单文件：超预算也完整输出并明示（机制稿 §8.4）。"""
    absolute = join(root, relative)
    with open(absolute, "rb") as handle:
        raw = handle.read()
    text = raw.decode("utf-8")
    codepoints = len(text)
    return {
        "path": relative,
        "text": text,
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "codepoints": codepoints,
        "complete": True,
        "over_budget": codepoints > budget,
    }


def _short_reminder(text):
    """预算降级时的索引/短提醒：首个标题 + 前 160 码点（可见、不算完整读取）。"""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = next((line for line in lines if line.startswith("#")), lines[0] if lines else "")
    head = text[:160].replace("\n", " ")
    return f"{title}｜{head}"


def batch_load_with_budget(root, relatives, budget):
    """多文件预算阶梯（设计稿 §6.2）：先减本批，余下的给索引/短提醒。

    - 单个文件大于预算：整文件完整输出并标 `over_budget`（不截断正文）；
    - 多文件总量超预算：能完整装下的按顺序输出，其余返回短提醒且 `complete=false`；
    - 截断对象在 `truncated` 列表中可见，AI 依赖前必须逐个 `--file` 读全。
    """
    budget = int(budget)
    remaining = budget
    files = []
    total = 0
    exceeded = False
    for relative in relatives:
        absolute = join(root, relative)
        with open(absolute, "rb") as handle:
            raw = handle.read()
        text = raw.decode("utf-8")
        file_digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        codepoints = len(text)
        total += codepoints
        single_over = codepoints > budget
        if not exceeded and (codepoints <= remaining or single_over):
            files.append({"path": relative, "text": text, "digest": file_digest,
                          "codepoints": codepoints,
                          "complete": True, "over_budget": single_over,
                          "truncated": False})
            remaining -= codepoints
            if remaining < 0:
                exceeded = True
        else:
            exceeded = True
            files.append({"path": relative, "text": None, "digest": file_digest,
                          "codepoints": codepoints,
                          "complete": False, "over_budget": False, "truncated": True,
                          "reason": "budget",
                          "reminder": _short_reminder(text)})
    return {"files": files, "total_codepoints": total, "budget": budget,
            "over_budget": total > budget,
            "truncated": [item["path"] for item in files if item["truncated"]],
            "loaded": [item["path"] for item in files if item["complete"]]}


def curation_stats(root, tasks=None):
    """策展引用统计（机制稿 §8.4/§8.5 的知识治理部分）：逐 spec 路径的任务引用数。

    - 按任务去重计数；**历史曾选用、当前已解除（`released` 非空）仍计入该次任务的引用**；
    - `tasks` 由调用方传入巡检的同一次遍历（`(path, record)`），不为统计再扫一遍；
      缺省时自行遍历活动与归档记录；
    - 非法记录/条目进 `problems`：未知不当零，不静默折成「零引用」。
    """
    entries = list(tasks) if tasks is not None else list(_iter_all_tasks(root))
    counts = {}
    problems = []
    for _path, task in entries:
        label = task.get("id")
        records = task.get("curation")
        if not isinstance(records, list):
            problems.append({"task": label,
                             "reason": "curation list missing or unparsable"})
            continue
        known = set()
        for entry in records:
            if not isinstance(entry, dict):
                problems.append({"task": label, "reason": "curation entry is not an object"})
                continue
            path = entry.get("path")
            if not isinstance(path, str) or not path:
                problems.append({"task": label, "reason": "curation entry lacks path"})
                continue
            known.add(path)
        for path in known:
            counts[path] = counts.get(path, 0) + 1
    return {"counts": dict(sorted(counts.items())), "tasks": len(entries),
            "problems": problems}


def _iter_all_tasks(root):
    from . import tasks as tasks_mod

    return list(tasks_mod.iter_tasks(root))


CHECKLISTS = (".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md")
POINTER_SECTION = "## spec 指针"


def _structure_text(root, relative):
    """读取结构文件文本；缺失返回 None，存在但读不出/不是文件则结构化拒绝。"""
    try:
        with open(join(root, relative), "r", encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SpecError("WF_PATH_INVALID",
                        {"reason": f"structure file unreadable: {exc}", "path": relative}) from exc


def _structure_digest(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _structure_state(relative, text):
    if text is None:
        return {"path": relative, "exists": False, "digest": None}
    return {"path": relative, "exists": True, "digest": _structure_digest(text)}


def _render_index_text(text, *, add=None, remove=None, rename=None):
    """索引同步的纯渲染：与落盘使用同一实现；写前预检也走这里。"""
    if text is None:
        text = "# spec 索引\n\n## 规则\n"
    if text.count("```") % 2 == 1:
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "spec index has an unclosed code fence",
                         "path": ".wf/spec/index.md",
                         "exits": ["先修好索引结构再重跑", "由人确认索引重建"]})
    lines = text.splitlines()
    lines = [line for line in lines if not (remove and f"]({remove})" in line)]
    replaced = False
    for index, line in enumerate(lines):
        if rename and f"]({rename[0]})" in line:
            lines[index] = f"- [{os.path.basename(rename[1])}]({rename[1]})"
            replaced = True
    if rename and not replaced:
        add = rename[1]
    if add:
        entry = f"- [{os.path.basename(add)}]({add})"
        seen = False
        deduped = []
        for line in lines:
            if f"]({add})" in line:
                if seen:
                    continue
                seen = True
            deduped.append(line)
        lines = deduped
        if not seen:
            lines.append(entry)
    return "\n".join(lines) + "\n"


def _render_checklist_text(text, *, add=None, remove=None, rename=None):
    """清单指针同步的纯渲染；缺失清单不创建（保持既有行为）。"""
    if text is None:
        return None
    lines = text.splitlines()
    if POINTER_SECTION not in lines:
        lines.extend(["", POINTER_SECTION, "",
                      "> 本节由 `spec-update` 自动维护，与 `index.md` 的规则条目一一对应。"])
    head = lines.index(POINTER_SECTION)
    tail = len(lines)
    for index in range(head + 1, len(lines)):
        if lines[index].startswith("## "):
            tail = index
            break
    body = lines[head + 1:tail]
    if remove:
        body = [line for line in body if f"]({remove})" not in line]
    if rename:
        replaced = False
        for index, line in enumerate(body):
            if f"]({rename[0]})" in line:
                body[index] = f"- [{os.path.basename(rename[1])}]({rename[1]})"
                replaced = True
        if not replaced:
            add = rename[1]
    if add and not any(f"]({add})" in line for line in body):
        body.append(f"- [{os.path.basename(add)}]({add})")
    lines[head + 1:tail] = body
    return "\n".join(lines).rstrip("\n") + "\n"


def _validate_structure_files(root):
    """首次实际业务写入前的结构预检：索引/清单可读、围栏闭合、指针段不重复。"""
    for relative in (".wf/spec/index.md",) + CHECKLISTS:
        text = _structure_text(root, relative)
        if text is None:
            continue
        if text.count("```") % 2 == 1:
            raise SpecError(
                "WF_RECORD_INVALID",
                {"reason": (f"{relative} has an unclosed code fence"
                            if relative != ".wf/spec/index.md"
                            else "spec index has an unclosed code fence"),
                 "path": relative,
                 "exits": ["先修好结构文件再重跑", "由人确认索引/清单重建"]})
        if relative in CHECKLISTS and sum(
                1 for line in text.splitlines() if line.strip() == POINTER_SECTION) > 1:
            raise SpecError(
                "WF_RECORD_INVALID",
                {"reason": f"{relative} has duplicate {POINTER_SECTION} sections",
                 "path": relative,
                 "exits": ["先合并为一个指针段再重跑", "由人确认清单结构后重试"]})


def _active_dependencies(root, path):
    from . import tasks as tasks_mod

    dependents = []
    for task_path, task in _iter_all_tasks(root):
        record_eligibility = eligibility.task_record(task)
        if not record_eligibility["indirect_write"]:
            continue
        for entry in task.get("curation") or []:
            if entry.get("path") == path and not entry.get("released"):
                dependents.append({"task": task.get("id"), "status": task.get("status")})
    return dependents




def _require_release_decision(released, task_id, path):
    """解除依赖的人判必须是有效决定：对象、结论非空、带理由（设计稿 §6.3、机制稿 §8.4）。"""
    decision = released.get("decision") if isinstance(released, dict) else None
    if not isinstance(decision, dict) or not decision:
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "release decision is missing or empty",
                         "task": task_id, "path": path})
    if not str(decision.get("choice") or "").strip():
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "release decision lacks a choice", "task": task_id, "path": path})
    # 只核结构：choice 表达什么由人决定（机制稿 §1.5 语义面）。脚本不自造取值白名单。
    if not str(decision.get("reason") or "").strip():
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "release decision lacks a reason", "task": task_id, "path": path})
    # 解除依赖是人的语义决定：source 必须是 human:*，不能由 AI 自写结构冒充
    # （2026-11-30 盲审 2）。disable 是试运行开关、不在设计 §6.3 的人签清单，不在此列。
    if not str(decision.get("source") or "").strip().startswith("human"):
        raise SpecError("WF_SEMANTIC_DECISION",
                        {"reason": "release decision source must be human:*", "task": task_id,
                         "path": path, "source": decision.get("source"),
                         "exits": ["由人在决定文件里给出 source=human:<来源> 后重新提交"]})


def _check_reference_conflicts(root, old_paths, current_task_id=None):
    """写入前检查真正引用这些路径的活动任务是否带未完成动作（机制稿 §8.4）。"""
    from . import actions as actions_mod
    from . import tasks as tasks_mod

    pending = []
    for directory, task in tasks_mod.iter_tasks(root):
        if not eligibility.task_record(task)["indirect_write"]:
            continue
        if current_task_id and task.get("id") == current_task_id:
            continue  # 本次变更自身的在途动作不算冲突
        action = actions_mod.pending(task)
        if action is None:
            continue
        for entry in task.get("curation") or []:
            if entry.get("path") in old_paths and not entry.get("released"):
                pending.append({"task": task.get("id"), "action": action.get("id"),
                                "state": action.get("state"), "path": entry.get("path")})
    if pending:
        raise SpecError("WF_ACTION_INCOMPLETE", {"reason": "关联任务存在未完成动作，先恢复再改名",
                                                 "pending": pending})




OUT_OF_SCOPE_PREFIX = ".wf/out-of-scope/"
OUT_OF_SCOPE_FIELDS = ("concept",)
HISTORY_HEADING = "## 既往请求"


def _history_lines(text):
    """取 `## 既往请求` 段内的行（不含标题本身）；没有该段返回 None。"""
    lines = (text or "").splitlines()
    for index, line in enumerate(lines):
        if line.strip() != HISTORY_HEADING:
            continue
        collected = []
        for item in lines[index + 1:]:
            if item.startswith("## "):
                break
            collected.append(item)
        return collected
    return None


def out_of_scope_problems(root, change):
    """`.wf/out-of-scope/` 拒绝项的机械核对（机制稿 §8.4）。

    硬问题只占三件：`concept` 非空唯一、文件名与 concept 一致、`add` 不覆盖已有文件、
    `update` 只追加不重写既有正文。`## 既往请求` 段与追加行格式、`reason` 只作
    **warning**（合法自由文本不再被格式执法拦住；2026-12-11）。
    **「什么算已拒绝、何时可重议」是人的判断**，不在这里。
    """
    operation = change.get("operation")
    problems = []
    if operation not in ("add", "update"):
        return [{"reason": f"{operation} is not a legal operation for a rejection item",
                 "exit": "新建用 add；重提用 update 追加 `## 既往请求` 一行"}]
    content = change.get("content")
    if not isinstance(content, str):
        return [{"reason": "rejection item requires content"}]
    metadata, fm_problems = parse_frontmatter_text(content)
    problems.extend([{"reason": f"frontmatter: {item}"} for item in fm_problems])
    for field in OUT_OF_SCOPE_FIELDS:
        value = metadata.get(field)
        if not isinstance(value, str) or not value.strip():
            problems.append({"reason": f"`{field}` 必须是非空字符串"})
    if not isinstance(metadata.get("reason"), str) or not str(metadata.get("reason")).strip():
        problems.append({"severity": "warning",
                         "reason": "`reason` 建议填写（为什么拒绝）；不阻断"})
    history = _history_lines(content)
    if operation == "update" and history is None:
        problems.append({"severity": "warning",
                         "reason": f"重提建议保留 `{HISTORY_HEADING}` 段；不阻断"})
    for relative in _path_list(change, "new_paths"):
        concept = metadata.get("concept")
        stem = os.path.basename(relative)[:-3] if relative.endswith(".md") else os.path.basename(relative)
        if isinstance(concept, str) and concept and stem != concept:
            problems.append({"reason": "文件名必须与 concept 一致", "path": relative,
                             "concept": concept, "filename": stem})
        absolute = join(root, paths_mod.normalize(relative))
        exists = os.path.exists(absolute)
        if operation == "add" and exists:
            problems.append({"reason": "同 concept 的拒绝项已存在：按重提追加处理，不新建文件",
                             "path": relative})
        if operation == "update":
            if not exists:
                problems.append({"reason": "update 的目标不存在；首次登记用 add", "path": relative})
                continue
            try:
                with open(absolute, "r", encoding="utf-8") as handle:
                    previous = handle.read()
            except OSError as exc:
                problems.append({"reason": f"unreadable: {exc}", "path": relative})
                continue
            old_lines, new_lines = previous.splitlines(), content.splitlines()
            if new_lines[:len(old_lines)] != old_lines:
                problems.append({"reason": "既往内容被改写：拒绝项只增不改", "path": relative})
                continue
            appended = new_lines[len(old_lines):]
            for line in appended:
                if not line.strip():
                    continue
                if not line.startswith("- ") or line.count("｜") < 2:
                    problems.append({"severity": "warning",
                                     "reason": "追加行建议形如 `- <YYYY-MM-DD> ｜ <摘要> ｜ <裁决引用>`；不阻断",
                                     "path": relative, "line": line})
    return problems


def out_of_scope_warnings(root, changes):
    """拒绝项的 warning 面（不阻断；由入口放进 facts 供人看）。"""
    warnings = []
    for change in changes or []:
        if not isinstance(change, dict):
            continue
        targets = _path_list(change, "old_paths") + _path_list(change, "new_paths")
        if not any(str(path).startswith(OUT_OF_SCOPE_PREFIX) for path in targets if isinstance(path, str)):
            continue
        warnings.extend(item for item in out_of_scope_problems(root, change)
                        if item.get("severity") == "warning")
    return warnings


def normalize_changes(changes):
    """把每条变更的路径字段归一成数组，作为**唯一事实**往下传。

    历史炸点：校验与执行入口各自 `change.get("new_paths") or []`，
    字符串形态下 `for path in "..."` 会逐字符迭代——轻则 normalize(".") 报空路径，
    重则把 12 个单字符当目标做冲突检查（静默垃圾校验）。归一必须在入口做一次。
    """
    if not isinstance(changes, list):
        return changes
    normalized = []
    for change in changes:
        if not isinstance(change, dict):
            normalized.append(change)
            continue
        item = dict(change)
        for key in ("old_paths", "new_paths"):
            if key in item:
                item[key] = _path_list(item, key)
        normalized.append(item)
    return normalized



def _state_of(root, relative):
    absolute = join(root, paths_mod.normalize(relative))
    digest, cause, _reason = records.file_digest_state(absolute)
    return {"path": relative, "exists": cause != "missing", "digest": digest}


def _same_state(left, right):
    return bool(left.get("exists") == right.get("exists")
                and left.get("digest") == right.get("digest"))


def _capture_one_before_image(root, change):
    operation = change.get("operation")
    old_paths = _path_list(change, "old_paths")
    new_paths = _path_list(change, "new_paths")
    sources = list(old_paths) if operation in ("delete", "disable", "rename", "merge") else []
    targets = [] if operation in ("delete", "disable") else list(new_paths)
    return {
        "operation": operation,
        "sources": [_state_of(root, relative) for relative in sources],
        "targets": [_state_of(root, relative) for relative in targets],
    }


def capture_before_images(root, changes):
    """机制取得前像（整批）：不依赖调用方填写的 `before_digests`。"""
    normalized = normalize_changes(changes)
    if not isinstance(normalized, list):
        return []
    return [_capture_one_before_image(root, change)
            if isinstance(change, dict) else {} for change in normalized]


def _draft_basis_paths(change):
    """起草依据覆盖的路径：会覆盖/移动/删除/改变已有对象的操作都必须绑定。"""
    operation = change.get("operation")
    old_paths = _path_list(change, "old_paths")
    new_paths = _path_list(change, "new_paths")
    if operation in ("delete", "disable", "rename"):
        return old_paths
    if operation == "update":
        return new_paths
    if operation == "merge":
        ordered = []
        for relative in list(old_paths) + list(new_paths):
            if relative not in ordered:
                ordered.append(relative)
        return ordered
    return []


def _check_draft_basis(root, change, before_image):
    """核对起草依据（before_digests）与执行前像；两者分开保存、分别核对。

    before_digests 是 AI 起草内容时读到的旧文件身份（来自 `wf spec --file <path>` 的
    facts.digest），before_images 是正式动作开始时机制从真实文件取得、用于中断恢复的
    执行前像。声明值永远不替代机制取得的前像。
    """
    operation = change.get("operation")
    paths = _draft_basis_paths(change)
    if not paths:
        return
    declared = change.get("before_digests")
    if not isinstance(declared, list) or len(declared) != len(paths):
        raise SpecError(
            "WF_RECORD_INVALID",
            {"reason": "draft basis is required for this operation",
             "operation": operation, "required_paths": paths,
             "before_digests": declared,
             "exits": [
                 "对每个既有目标运行 `wf spec --file <path>`，把 facts.digest 按路径顺序填入 before_digests",
                 "重新读取当前文件并合并其他任务已写入的内容后重新起草变更",
                 "不要用缺少起草依据的旧草稿覆盖当前文件",
             ]})
    lookup = {}
    for group in ("sources", "targets"):
        for item in (before_image or {}).get(group) or []:
            lookup[item.get("path")] = item
    for relative, expected in zip(paths, declared):
        item = lookup.get(relative) or {"path": relative, "exists": False, "digest": None}
        if not item.get("exists"):
            if operation == "merge":
                continue       # merge 允许创建尚不存在的目标；更新/删除由后续路径校验拒绝
            continue
        if not isinstance(expected, str) or not expected:
            raise SpecError(
                "WF_RECORD_INVALID",
                {"reason": "draft basis is missing for existing target",
                 "operation": operation, "path": relative,
                 "current": item.get("digest"),
                 "exits": [
                     f"运行 `wf spec --file {relative}` 取得当前 facts.digest 并填进 before_digests",
                     "重新读取当前内容、合并双方修改后重新起草变更",
                 ]})
        if expected != item.get("digest"):
            raise SpecError(
                "WF_RECORD_INVALID",
                {"reason": "target changed after drafting (draft basis mismatch)",
                 "operation": operation, "path": relative,
                 "expected_before": expected, "current": item.get("digest"),
                 "exits": [
                     f"重新运行 `wf spec --file {relative}` 读取当前内容与 digest",
                     "把对方已写入的内容与自己的修改合并后重新起草（更新 before_digests）",
                     "保留当前文件，不用旧草稿覆盖；需要时先提交/保存双方内容再重试",
                 ]})


def _expected_after_digest(content):
    return "sha256:" + hashlib.sha256(str(content).encode("utf-8")).hexdigest()


def _content_decision(root, relative, before_item, expected_after, resume):
    current = _state_of(root, relative)
    if resume and current["exists"] and current["digest"] == expected_after:
        return "skip"
    if _same_state(current, before_item):
        return "apply"
    if not resume:
        raise SpecError(
            "WF_RECORD_INVALID",
            {"reason": "target changed after approval (before-image mismatch)",
             "path": relative, "expected_before": before_item.get("digest"),
             "current": current.get("digest"), "expected_after": expected_after,
             "exits": ["按当前内容重新取前像并重新批准",
                       "先处置批准之后的改动，再用原前像重试"]},
        )
    raise SpecError(
        "WF_SEMANTIC_DECISION",
        {"reason": "resume target changed after the interruption",
         "path": relative, "expected_before": before_item.get("digest"),
         "current": current.get("digest"), "expected_after": expected_after,
         "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]},
    )


def _change_plan(root, change, before_image, resume, expected_after=None):
    """单条变更的整批判定（零写入）：返回每个源/目标的 apply/skip 决定。"""
    operation = change.get("operation")
    before_image = before_image or _capture_one_before_image(root, change)
    before_sources = {item.get("path"): item for item in before_image.get("sources") or []}
    before_targets = {item.get("path"): item for item in before_image.get("targets") or []}
    old_paths = _path_list(change, "old_paths")
    new_paths = _path_list(change, "new_paths")
    plan = {"operation": operation, "sources": {}, "targets": {}}
    expected_after = expected_after or {}

    if operation == "rename":
        source, target = old_paths[0], new_paths[0]
        before_source = before_sources.get(source) or {"path": source, "exists": False, "digest": None}
        before_target = before_targets.get(target) or {"path": target, "exists": False, "digest": None}
        current_source = _state_of(root, source)
        current_target = _state_of(root, target)
        if not resume:
            if not before_source.get("exists"):
                raise SpecError("WF_PATH_INVALID", {"path": source, "reason": "source missing"})
            if not _same_state(current_source, before_source):
                raise SpecError("WF_RECORD_INVALID",
                                {"reason": "target changed after approval (before-image mismatch)",
                                 "path": source, "expected_before": before_source.get("digest"),
                                 "current": current_source.get("digest")})
            if before_target.get("exists") or current_target.get("exists"):
                raise SpecError("WF_TARGET_COLLISION", {"path": target})
            plan["sources"][source] = "apply"
            plan["targets"][target] = "apply"
            return plan
        if current_source.get("exists") and _same_state(current_source, before_source):
            if current_target.get("exists"):
                raise SpecError("WF_SEMANTIC_DECISION",
                                {"reason": "resume target changed after the interruption",
                                 "source": source, "target": target,
                                 "expected_before": before_source.get("digest"),
                                 "source_now": current_source.get("digest"),
                                 "target_now": current_target.get("digest"),
                                 "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})
            plan["sources"][source] = "apply"
            plan["targets"][target] = "apply"
            return plan
        if not current_source.get("exists") and current_target.get("exists"):
            expected = before_source.get("digest")
            if expected is None or current_target.get("digest") == expected:
                plan["sources"][source] = "skip"
                plan["targets"][target] = "skip"
                return plan
        raise SpecError("WF_SEMANTIC_DECISION",
                        {"reason": "resume target changed after the interruption",
                         "source": source, "target": target,
                         "expected_before": before_source.get("digest"),
                         "source_now": current_source.get("digest"),
                         "target_now": current_target.get("digest"),
                         "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})

    if operation in ("delete", "disable"):
        for relative in old_paths:
            before_item = before_sources.get(relative) or {"path": relative,
                                                           "exists": False, "digest": None}
            current = _state_of(root, relative)
            if not resume:
                if not before_item.get("exists") or not current.get("exists"):
                    raise SpecError("WF_PATH_INVALID", {"path": relative, "reason": "target missing"})
                if not _same_state(current, before_item):
                    raise SpecError(
                        "WF_RECORD_INVALID",
                        {"reason": "target changed after approval (before-image mismatch)",
                         "path": relative, "expected_before": before_item.get("digest"),
                         "current": current.get("digest")})
                plan["sources"][relative] = "apply"
                continue
            if operation == "delete":
                if not current.get("exists"):
                    plan["sources"][relative] = "skip"
                elif _same_state(current, before_item):
                    plan["sources"][relative] = "apply"
                else:
                    raise SpecError(
                        "WF_SEMANTIC_DECISION",
                        {"reason": "resume target changed after the interruption",
                         "path": relative, "operation": operation,
                         "expected_before": before_item.get("digest"),
                         "current": current.get("digest"),
                         "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})
            else:
                if current.get("exists") and _same_state(current, before_item):
                    plan["sources"][relative] = "apply"
                elif (current.get("exists") and resume
                      and isinstance(expected_after.get(relative), dict)
                      and _same_state(current, expected_after[relative])):
                    # 已知完成步骤：当前字节就是本动作预期后像，允许跳过并继续补后置同步。
                    plan["sources"][relative] = "skip"
                elif current.get("exists"):
                    metadata, problems = parse_frontmatter(join(root, relative))
                    if not problems and metadata.get("status") == "disabled":
                        raise SpecError(
                            "WF_SEMANTIC_DECISION",
                            {"reason": "target already disabled but cannot be proven to be this action's result",
                             "path": relative, "looks_already_disabled": True,
                             "exits": ["确认该停用确由本动作完成，再补齐索引",
                                       "按外部改动处置后重跑"]})
                    raise SpecError(
                        "WF_SEMANTIC_DECISION",
                        {"reason": "resume target changed after the interruption",
                         "path": relative, "operation": operation,
                         "expected_before": before_item.get("digest"),
                         "current": current.get("digest"),
                         "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})
                else:
                    raise SpecError(
                        "WF_SEMANTIC_DECISION",
                        {"reason": "resume target changed after the interruption",
                         "path": relative, "operation": operation,
                         "expected_before": before_item.get("digest"),
                         "current": current.get("digest"),
                         "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})
        return plan

    content = change.get("content")
    expected_after = _expected_after_digest(content)
    if operation == "merge":
        for relative in old_paths:
            before_item = before_sources.get(relative) or {"path": relative,
                                                           "exists": False, "digest": None}
            current = _state_of(root, relative)
            if not before_item.get("exists") or not _same_state(current, before_item):
                raise SpecError(
                    "WF_SEMANTIC_DECISION" if resume else "WF_RECORD_INVALID",
                    {"reason": "merge source identity changed or missing",
                     "path": relative,
                     "expected_before": before_item.get("digest"),
                     "current": current.get("digest"),
                     "exits": ["重新取前像并核对参与合并的文件", "先处置外部改动再续做"]})
            plan["sources"][relative] = "apply"
    for relative in new_paths:
        before_item = before_targets.get(relative) or {"path": relative,
                                                       "exists": False, "digest": None}
        current = _state_of(root, relative)
        if operation == "add" and not resume and before_item.get("exists"):
            raise SpecError("WF_TARGET_COLLISION",
                            {"path": relative, "reason": "add target already exists"})
        if operation == "update" and not resume and not before_item.get("exists"):
            raise SpecError("WF_PATH_INVALID",
                            {"path": relative, "reason": "update target missing"})
        decision = _content_decision(root, relative, before_item, expected_after, resume)
        if decision == "apply" and operation == "add" and not resume:
            if current.get("exists"):
                raise SpecError("WF_TARGET_COLLISION",
                                {"path": relative, "reason": "add target already exists"})
        plan["targets"][relative] = decision
    return plan


def validate_changes(root, changes, resume=False, current_task_id=None, before_images=None,
                     expected_after_by_change=None):
    """整批预校验：结构、路径、重命名源目标、删除前的依赖解除目标、前像；不写任何文件。"""
    from . import tasks as tasks_mod

    if not isinstance(changes, list):
        raise SpecError("WF_RECORD_INVALID", {"reason": "changes must be an array"})
    changes = normalize_changes(changes)      # 唯一事实：下游不再碰原始字段
    expected_after_by_change = expected_after_by_change or [None] * len(changes)
    _validate_structure_files(root)
    if before_images is None:
        before_images = capture_before_images(root, changes)
    if not isinstance(before_images, list) or len(before_images) != len(changes):
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "before images must align with the change set"})
    for change in changes:
        if not isinstance(change, dict):
            raise SpecError("WF_RECORD_INVALID", {"reason": "change entry must be an object"})
        operation = change.get("operation")
        if operation not in ("add", "update", "merge", "rename", "delete", "disable"):
            raise SpecError("WF_DEFINITION_INVALID", {"reason": f"unknown spec operation: {operation}"})
        old_paths = _path_list(change, "old_paths")
        new_paths = _path_list(change, "new_paths")
        for relative in old_paths + new_paths:
            try:
                normalized = paths_mod.normalize(relative)
            except paths_mod.InvalidPath as exc:
                raise SpecError("WF_PATH_INVALID", {"path": relative, "reason": str(exc)})
            if not paths_mod.write_target_allowed(normalized):
                raise SpecError("WF_SCOPE_UNRESOLVED",
                                {"reason": "spec change target not in the writable class",
                                 "path": normalized, "allowed": paths_mod.write_target_allowed_list()})
            violation = paths_mod.boundary_violation(root, normalized)
            if violation:
                raise SpecError("WF_PATH_INVALID", {"reason": violation, "path": normalized})
        if operation in ("delete", "disable", "rename"):
            _check_reference_conflicts(root, old_paths, current_task_id)
        if operation in ("delete", "disable"):
            allowed_release_paths = sorted(set(old_paths))
            for entry in change.get("reference_dispositions") or []:
                if not isinstance(entry, dict):
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "reference disposition must be an object",
                                     "entry": entry})
                if "released" not in entry:
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "reference disposition requires a released decision",
                                     "entry": entry,
                                     "exits": ["按 {task_id, path, released} 形状提交；"
                                               "released 内含 decision 与可选 replacement"]})
                if (isinstance(entry, dict) and entry.get("path")
                        and entry.get("path") not in allowed_release_paths):
                    raise SpecError(
                        "WF_RECORD_INVALID",
                        {"reason": "reference disposition targets a rule outside this change",
                         "operation": operation,
                         "path": entry.get("path"),
                         "task": entry.get("task_id"),
                         "allowed_paths": allowed_release_paths,
                         "exits": [
                             "只解除本次停用/删除目标规则自身的活动依赖："
                             + (", ".join(allowed_release_paths) or "(无)"),
                             "无关规则 X 的依赖由针对 X 的独立变更处理",
                             "把这条 disposition 从当前 changes 中移出后重试",
                         ]})
                if not isinstance(entry, dict) or not entry.get("released"):
                    continue
                task_id = entry.get("task_id")
                path = entry.get("path")
                if not task_id or not path:
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "release requires task_id and path", "entry": entry})
                _require_release_decision(entry.get("released"), task_id, path)
                directory = tasks_mod.task_dir(root, task_id)
                if not directory:
                    raise SpecError("WF_HISTORY_UNRESOLVED", {"reason": "task not found", "task": task_id})
                task = records.load_json(os.path.join(directory, "task.json"))
                if not isinstance(task, dict):
                    raise SpecError("WF_RECORD_INVALID", {"task": task_id})
                record_eligibility = eligibility.task_record(task)
                if not record_eligibility["schema_current"]:
                    raise SpecError("WF_RECORD_INVALID", {
                        "task": task_id, "record_schema": task.get("schema_version"),
                        "current_schema": eligibility.TASK_SCHEMA_VERSION,
                        "reason": "unsupported task schema_version"})
                if not record_eligibility["indirect_write"]:
                    raise SpecError("WF_BINDING_MISMATCH", {
                        "reason": "task is archived or terminal; record writes are frozen",
                        "task": task_id, "status": task.get("status"),
                        "terminal": task.get("terminal")})
                if not any(item.get("path") == path for item in task.get("curation") or []):
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "curation entry not found", "task": task_id, "path": path})
            for relative in old_paths:
                if not os.path.exists(join(root, relative)):
                    if resume:
                        continue
                    raise SpecError("WF_PATH_INVALID", {"path": relative, "reason": "target missing"})
            pending_old = [relative for relative in old_paths if os.path.exists(join(root, relative))]
            released = {(item.get("task_id"), item.get("path"))
                        for item in change.get("reference_dispositions") or []
                        if isinstance(item, dict) and item.get("released")}
            for relative in pending_old:
                dependents = [item for item in _active_dependencies(root, relative)
                              if (item.get("task"), relative) not in released]
                if dependents:
                    raise SpecError(
                        "WF_SEMANTIC_DECISION",
                        {"reason": "active dependencies block deletion/disable", "path": relative,
                         "dependents": dependents,
                         "exits": ["先在该任务解除依赖", "推迟删除", "指定替代文件"]},
                    )
        elif operation == "rename":
            if len(old_paths) != 1 or len(new_paths) != 1:
                raise SpecError("WF_RECORD_INVALID", {"reason": "rename requires one old and one new path"})
        elif not new_paths or not isinstance(change.get("content"), str):
            raise SpecError("WF_RECORD_INVALID", {"reason": f"{operation} requires new_paths and content"})

    # 知识拒绝项（机制稿 §8.4）：结构与「只增不改」在写入前一次核完
    for change in changes:
        targets = _path_list(change, "old_paths") + _path_list(change, "new_paths")
        if not any(paths_mod.normalize(path).startswith(OUT_OF_SCOPE_PREFIX)
                   for path in targets if isinstance(path, str)):
            continue
        problems = [item for item in out_of_scope_problems(root, change)
                    if item.get("severity") != "warning"]
        if problems:
            raise SpecError("WF_RECORD_INVALID",
                            {"reason": "rejection item rejected by schema", "problems": problems})

    # 规则正文的元数据在写入前按同一判据校验（add/update/merge 写 spec 规则时）
    for change in changes:
        operation = change.get("operation")
        if operation in ("delete", "disable", "rename"):
            continue
        content = change.get("content")
        if not isinstance(content, str):
            continue
        for relative in _path_list(change, "new_paths"):
            problems = rule_content_problems(paths_mod.normalize(relative), content)
            if problems:
                raise SpecError("WF_RECORD_INVALID",
                                {"reason": "spec rule content has invalid metadata",
                                 "path": relative, "problems": problems,
                                 "exits": ["按 .wf/templates/spec/rule.md 修正 frontmatter 后重试"]})

    # 前像核对（机制取得，零写入）：整批逐条判定，全部通过才允许应用
    for index, change in enumerate(changes):
        before_image = before_images[index]
        _check_draft_basis(root, change, before_image)
        _change_plan(root, change, before_image, resume,
                     expected_after=expected_after_by_change[index])

    # R19：整批候选冲突（源唯一、目标唯一、目标不得是另一变更的源）
    sources, targets = [], []
    for index, change in enumerate(changes):
        for path in change.get("old_paths") or []:
            sources.append((index, paths_mod.normalize(path)))
        for path in change.get("new_paths") or []:
            targets.append((index, paths_mod.normalize(path)))
    seen_sources, seen_targets = {}, {}
    for index, path in sources:
        if path in seen_sources:
            raise SpecError("WF_TARGET_COLLISION",
                            {"reason": "同一个源在多条变更中被引用", "path": path,
                             "changes": [seen_sources[path], index]})
        seen_sources[path] = index
    for index, path in targets:
        if path in seen_targets:
            raise SpecError("WF_TARGET_COLLISION",
                            {"reason": "多条变更写同一个目标", "path": path,
                             "changes": [seen_targets[path], index]})
        seen_targets[path] = index
    for index, path in targets:
        owner = seen_sources.get(path)
        if owner is not None and owner != index:
            raise SpecError("WF_TARGET_COLLISION",
                            {"reason": "一条变更的目标是另一条变更的源（隐含链式依赖）", "path": path,
                             "changes": [owner, index]})
    return True


def _read_text_for_plan(root, relative):
    try:
        with open(join(root, relative), "r", encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SpecError("WF_PATH_INVALID",
                        {"reason": f"spec file unreadable: {exc}", "path": relative}) from exc


def _rewrite_frontmatter_text(text, metadata):
    lines = (text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        raise SpecError("WF_RECORD_INVALID", {"reason": "frontmatter missing"})
    output = ["---"]
    for key, value in metadata.items():
        output.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    output.append("---")
    index = 1
    while index < len(lines) and lines[index].strip() != "---":
        index += 1
    if index >= len(lines):
        raise SpecError("WF_RECORD_INVALID", {"reason": "frontmatter not closed"})
    output.extend(lines[index + 1:])
    return "\n".join(output) + "\n"


def _disabled_spec_text(text, relative):
    metadata, problems = parse_frontmatter_text(text)
    if problems:
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "disable target metadata is invalid",
                         "path": relative, "problems": problems})
    metadata["status"] = "disabled"
    rendered = _rewrite_frontmatter_text(text, metadata)
    after_metadata, after_problems = parse_frontmatter_text(rendered)
    if after_problems or after_metadata.get("status") != "disabled":
        raise SpecError("WF_RECORD_INVALID",
                        {"reason": "disabled spec would not be parseable after rewrite",
                         "path": relative, "problems": after_problems})
    return rendered


def _task_record_rel(root, directory):
    return os.path.relpath(os.path.join(directory, "task.json"), str(root)).replace(os.sep, "/")


def build_change_plan(root, changes, before_images, task=None, current_task_id=None):
    """在首次业务写入前生成可执行的固定计划（纯计算，零写入）。

    每步记录目标路径的执行前像与预期后像；修正外部原因后重入时，后像已成立的步骤
    可以跳过，前像/后像都不成立的现场交人处置。起草依据 (draft_basis) 与机制取得的
    执行前像 (before_images) 分字段保存。
    """
    from . import tasks as tasks_mod

    plans = normalize_changes(changes)
    current_task_id = current_task_id or (task or {}).get("id")
    texts = {relative: _structure_text(root, relative)
             for relative in (".wf/spec/index.md",) + CHECKLISTS}
    initial_texts = dict(texts)
    sync_ops = {relative: [] for relative in (".wf/spec/index.md",) + CHECKLISTS}
    steps = []
    draft_basis = []
    expected_after_by_change = []
    current_curation = []
    current_releases = []
    simulated = {}
    updated_at = records.now_str()

    def record_task_state(task_id):
        if task_id in simulated:
            return simulated[task_id]
        directory = tasks_mod.task_dir(root, task_id)
        if not directory:
            return None
        record_rel = _task_record_rel(root, directory)
        data = records.load_json(os.path.join(directory, "task.json"))
        if not isinstance(data, dict):
            return None
        state = {"task": data, "rel": record_rel, "before": _state_of(root, record_rel)}
        simulated[task_id] = state
        return state

    def after_for(relative, text):
        return _structure_state(relative, text)

    def append_sync(change_index, op_name, value):
        if op_name == "rename":
            kwargs = {"rename": tuple(value)}
        else:
            kwargs = {op_name: value}
        for relative in (".wf/spec/index.md",) + CHECKLISTS:
            old_text = texts.get(relative)
            if relative == ".wf/spec/index.md":
                new_text = _render_index_text(old_text, **kwargs)
            else:
                new_text = _render_checklist_text(old_text, **kwargs)
            if new_text is None:
                continue
            before = after_for(relative, old_text)
            after = after_for(relative, new_text)
            if _same_state(before, after):
                continue
            texts[relative] = new_text
            sync_ops[relative].append({"change_index": change_index,
                                       "op": {op_name: value}})

    def append_task_update(change_index, task_id, mutator, kind, extra):
        if task_id == current_task_id:
            if kind == "release":
                current_releases.append(extra)
            else:
                current_curation.append(extra)
            return
        state = record_task_state(task_id)
        if state is None:
            return
        updated = json.loads(json.dumps(state["task"], ensure_ascii=False))
        if not mutator(updated):
            return
        updated["revision"] = int(updated.get("revision") or 0) + 1
        updated["updated_at"] = updated_at
        after_text = records.dumps(updated)
        after = _structure_state(state["rel"], after_text)
        step = {"id": f"{kind}:{change_index}:{task_id}:{state['rel']}",
                "kind": kind, "change_index": change_index, "task_id": task_id,
                "record": state["rel"], "updated_at": updated_at,
                "targets": [{"path": state["rel"], "before": state["before"],
                             "after": after}]}
        if kind == "curation":
            step.update({"old_path": extra.get("old_path"),
                         "new_path": extra.get("new_path"),
                         "new_digest": extra.get("new_digest")})
        elif kind == "release":
            step.update({"release_path": extra.get("path"),
                         "released": extra.get("released")})
        steps.append(step)
        state["task"] = updated
        state["before"] = after

    for index, change in enumerate(plans):
        operation = change.get("operation")
        old_paths = _path_list(change, "old_paths")
        new_paths = _path_list(change, "new_paths")
        before_image = before_images[index] if index < len(before_images) else {}
        lookup = {}
        for group in ("sources", "targets"):
            for item in (before_image or {}).get(group) or []:
                lookup[item.get("path")] = item
        declared = change.get("before_digests") if isinstance(change.get("before_digests"), list) else []
        draft_basis.append({"operation": operation,
                            "paths": [{"path": relative,
                                       "digest": declared[pos] if pos < len(declared) else None}
                                      for pos, relative in enumerate(_draft_basis_paths(change))]})
        expected_map = {}

        if operation in ("delete", "disable"):
            for entry in change.get("reference_dispositions") or []:
                if not isinstance(entry, dict) or not entry.get("released"):
                    continue
                task_id = entry.get("task_id")
                path = entry.get("path")
                released = entry.get("released") if isinstance(entry.get("released"), dict) else {}
                extra = {"task_id": task_id, "path": path,
                         "released": {
                             "decision": released.get("decision"),
                             "old_path": path,
                             "old_digest": None,
                             "replacement": released.get("replacement", entry.get("replacement")),
                         }}
                def release_mutator(record, _path=path, _released=released,
                                    _entry=entry, _extra=extra):
                    done = False
                    for item in record.get("curation") or []:
                        if item.get("path") == _path:
                            item["released"] = {
                                "decision": _released.get("decision"),
                                "old_path": _path,
                                "old_digest": item.get("digest"),
                                "replacement": _released.get("replacement",
                                                             _entry.get("replacement")),
                            }
                            _extra["released"]["old_digest"] = item.get("digest")
                            done = True
                    return done
                # 只为仿真记录 old_digest：current task 在最终写回时按当前条目补齐。
                append_task_update(index, task_id, release_mutator, "release", extra)
            targets = []
            for relative in old_paths:
                before = _state_of(root, relative)
                if operation == "delete":
                    after = {"path": relative, "exists": False, "digest": None}
                else:
                    text = _read_text_for_plan(root, relative)
                    if text is None:
                        raise SpecError("WF_PATH_INVALID",
                                        {"path": relative, "reason": "target missing"})
                    after = {"path": relative, "exists": True,
                             "digest": _structure_digest(_disabled_spec_text(text, relative))}
                targets.append({"path": relative, "before": before, "after": after})
                expected_map[relative] = after
            steps.append({"id": f"change:{index}:{operation}", "kind": "change",
                          "change_index": index, "operation": operation,
                          "targets": targets})
            for relative in old_paths:
                append_sync(index, "remove", relative)
        elif operation == "rename":
            source, target = old_paths[0], new_paths[0]
            source_state = _state_of(root, source)
            target_state = _state_of(root, target)
            after_source = {"path": source, "exists": False, "digest": None}
            after_target = {"path": target, "exists": True, "digest": source_state.get("digest")}
            steps.append({"id": f"change:{index}:rename", "kind": "change",
                          "change_index": index, "operation": "rename",
                          "source": source, "target": target,
                          "targets": [{"path": source, "before": source_state, "after": after_source},
                                      {"path": target, "before": target_state, "after": after_target}]})
            expected_map[source] = after_source
            expected_map[target] = after_target
            append_sync(index, "rename", [source, target])
            source_digest = source_state.get("digest")
            for directory, other in tasks_mod.iter_tasks(root):
                if not isinstance(other, dict) or other.get("id") == current_task_id:
                    continue
                if not eligibility.task_record(other)["indirect_write"]:
                    continue
                if not any(item.get("path") == source for item in other.get("curation") or []):
                    continue
                old_curation_digest = next(
                    (item.get("digest") for item in other.get("curation") or []
                     if item.get("path") == source), None)
                extra = {"old_path": source, "new_path": target, "new_digest": source_digest,
                         "old_digest": old_curation_digest}

                def curation_mutator(record, _source=source, _target=target,
                                     _digest=source_digest):
                    done = False
                    for item in record.get("curation") or []:
                        if item.get("path") == _source:
                            item["path"] = _target
                            item["digest"] = _digest
                            done = True
                    return done
                append_task_update(index, other.get("id"), curation_mutator, "curation", extra)
            if isinstance(task, dict) and any(
                    item.get("path") == source for item in task.get("curation") or []):
                current_curation.append({"old_path": source, "new_path": target,
                                         "new_digest": source_digest})
        else:
            content = change.get("content")
            after = {"exists": True, "digest": _expected_after_digest(content)}
            targets = []
            for relative in new_paths:
                before = _state_of(root, relative)
                targets.append({"path": relative, "before": before, "after": dict(after, path=relative)})
                expected_map[relative] = dict(after, path=relative)
            steps.append({"id": f"change:{index}:{operation}", "kind": "change",
                          "change_index": index, "operation": operation,
                          "targets": targets})
            for relative in new_paths:
                append_sync(index, "add", relative)
        expected_after_by_change.append(expected_map)

    # 同一批次对同一共享结构文件的所有变化合并成一个同步步骤：最终内容一次算出，
    # 避免同一索引/清单按变更逐次落盘，也让恢复只需识别这一份最终状态。
    for relative in (".wf/spec/index.md",) + CHECKLISTS:
        pending_ops = sync_ops.get(relative) or []
        if not pending_ops:
            continue
        before = after_for(relative, initial_texts.get(relative))
        after = after_for(relative, texts.get(relative))
        if _same_state(before, after):
            continue
        path_lines = {}
        for item in pending_ops:
            op = item["op"]
            if "add" in op:
                paths = [op["add"]]
            elif "remove" in op:
                paths = [op["remove"]]
            elif "rename" in op:
                paths = list(op["rename"])
            else:
                paths = []
            for path_value in paths:
                if path_value in path_lines:
                    continue
                path_lines[path_value] = [
                    line for line in (initial_texts.get(relative) or "").splitlines()
                    if f"]({path_value})" in line]
        steps.append({"id": f"sync:{relative}", "kind": "sync",
                      "change_index": pending_ops[0]["change_index"],
                      "file": relative,
                      "ops": [item["op"] for item in pending_ops],
                      "path_lines": path_lines,
                      "targets": [{"path": relative, "before": before, "after": after}]})

    return {
        "schema": 1,
        "operation": "spec.update",
        "task": current_task_id,
        "draft_basis": draft_basis,
        "before_images": before_images,
        "expected_after_by_change": expected_after_by_change,
        "steps": steps,
        "current_curation": current_curation,
        "current_releases": current_releases,
    }


def _step_current_states(root, step):
    return {item["path"]: _state_of(root, item["path"]) for item in step.get("targets") or []}


def _render_structure_ops(relative, text, ops):
    rendered = text
    for op in ops or []:
        kwargs = {}
        if "rename" in op:
            kwargs["rename"] = tuple(op["rename"])
        else:
            kwargs.update(op)
        if relative == ".wf/spec/index.md":
            rendered = _render_index_text(rendered, **kwargs)
        else:
            rendered = _render_checklist_text(rendered, **kwargs)
        if rendered is None:
            return None
    return rendered


def _sync_postcondition(relative, text, op):
    lines = (text or "").splitlines()
    if "add" in op:
        return any(f"]({op['add']})" in line for line in lines)
    if "remove" in op:
        return not any(f"]({op['remove']})" in line for line in lines)
    if "rename" in op:
        old, new = op["rename"]
        return (any(f"]({new})" in line for line in lines)
                and not any(f"]({old})" in line for line in lines))
    return True


def _structure_conflict(relative, reason, **extra):
    raise SpecError(
        "WF_SEMANTIC_DECISION",
        {"reason": reason, "path": relative, **extra,
         "exits": ["由人核对现场后保留原文并处置未知内容",
                   "确认内容后按当前真实文件重新发起 spec-update",
                   "不要用旧计划覆盖未知内容"]})


def _merge_sync_text(relative, current_text, ops, step):
    """受控合并：当前结构文件已被其他任务合法推进时，只应用本计划的操作。

    独立性判据：当前文件结构有效；本计划的每个操作只触碰它自己的目标路径条目
    （add 已存在则跳过、remove 不存在则跳过、rename 新旧同时存在则拒绝），其余行原样保留。
    """
    if current_text is not None and current_text.count("```") % 2 == 1:
        _structure_conflict(relative, "structure file has an unclosed code fence",
                            step=step.get("id"))
    if relative in CHECKLISTS and current_text is not None and sum(
            1 for line in current_text.splitlines() if line.strip() == POINTER_SECTION) > 1:
        _structure_conflict(relative, f"structure file has duplicate {POINTER_SECTION} sections",
                            step=step.get("id"))
    rendered = current_text
    path_lines = step.get("path_lines") or {}

    def _lines_with(text, path_value):
        return [line for line in (text or "").splitlines() if f"]({path_value})" in line]

    def _canonical(path_value):
        return f"- [{os.path.basename(path_value)}]({path_value})"

    for op in ops or []:
        if "add" in op:
            path_value = op["add"]
            present = _lines_with(rendered, path_value)
            if present and present != [_canonical(path_value)]:
                _structure_conflict(
                    relative, "cannot merge add: target entry has unknown content",
                    step=step.get("id"), path=path_value, lines=present)
        elif "remove" in op:
            path_value = op["remove"]
            present = _lines_with(rendered, path_value)
            allowed = list(path_lines.get(path_value) or [])
            if any(line not in allowed for line in present):
                _structure_conflict(
                    relative, "cannot merge remove: target entry changed after the interruption",
                    step=step.get("id"), path=path_value, lines=present)
        if "rename" in op:
            old, new = op["rename"]
            lines = (rendered or "").splitlines()
            old_present = any(f"]({old})" in line for line in lines)
            new_present = any(f"]({new})" in line for line in lines)
            if old_present and new_present:
                _structure_conflict(
                    relative, "cannot merge rename: both old and new paths are present",
                    step=step.get("id"), old_path=old, new_path=new)
            allowed_old = list(path_lines.get(old) or [])
            current_old = _lines_with(rendered, old)
            if any(line not in allowed_old for line in current_old):
                _structure_conflict(
                    relative, "cannot merge rename: source entry changed after the interruption",
                    step=step.get("id"), old_path=old, lines=current_old)
            current_new = _lines_with(rendered, new)
            if current_new and current_new != [_canonical(new)]:
                _structure_conflict(
                    relative, "cannot merge rename: target entry has unknown content",
                    step=step.get("id"), new_path=new, lines=current_new)
            if new_present and not old_present:
                continue
        rendered = _render_structure_ops(relative, rendered, [op])
        if rendered is None:
            return None
        if not _sync_postcondition(relative, rendered, op):
            _structure_conflict(
                relative, "cannot merge structure sync: operation postcondition not satisfied",
                step=step.get("id"), operation=op)
    if not all(_sync_postcondition(relative, rendered, op) for op in ops or []):
        _structure_conflict(relative, "cannot merge structure sync: final postcondition not satisfied",
                            step=step.get("id"))
    return rendered


def _mutate_record_step(record, step, kind, *, merge):
    """把 curation/release 变更应用到记录；返回 "apply"/"already" 或拒绝冲突。"""
    if kind == "curation":
        old_path = step.get("old_path")
        new_path = step.get("new_path")
        new_digest = step.get("new_digest")
        old_digest = step.get("old_digest")
        items = record.get("curation") or []
        for item in items:
            if item.get("path") == old_path and (
                    old_digest is None or item.get("digest") == old_digest):
                item["path"] = new_path
                item["digest"] = new_digest
                return "apply"
        if any(item.get("path") == new_path and item.get("digest") == new_digest for item in items):
            return "already"
        raise SpecError(
            "WF_SEMANTIC_DECISION",
            {"reason": "associated task curation entry changed after the interruption",
             "task": step.get("task_id"), "record": step.get("record"),
             "old_path": old_path, "new_path": new_path,
             "exits": ["核对对方任务记录的实际内容后再恢复",
                       "不要覆盖其他任务刚写入的引用字段"]})
    release_path = step.get("release_path")
    released = step.get("released")
    items = record.get("curation") or []
    for item in items:
        if item.get("path") != release_path:
            continue
        if item.get("released") == released:
            return "already"
        if item.get("released") and item.get("released") != released:
            raise SpecError(
                "WF_SEMANTIC_DECISION",
                {"reason": "associated task already carries a different release decision",
                 "task": step.get("task_id"), "record": step.get("record"),
                 "path": release_path,
                 "exits": ["核对对方任务记录的实际内容后再恢复"]})
        if merge and isinstance(released, dict) and released.get("old_digest") is not None \
                and item.get("digest") != released.get("old_digest"):
            raise SpecError(
                "WF_SEMANTIC_DECISION",
                {"reason": "associated task rule digest changed after the interruption",
                 "task": step.get("task_id"), "record": step.get("record"),
                 "path": release_path,
                 "exits": ["核对对方任务记录的实际内容后再恢复"]})
        item["released"] = released
        return "apply"
    raise SpecError(
        "WF_SEMANTIC_DECISION",
        {"reason": "associated task curation entry missing during release",
         "task": step.get("task_id"), "record": step.get("record"),
         "path": release_path,
         "exits": ["核对对方任务记录的实际内容后再恢复"]})


def _apply_planned_step(root, step, change=None):
    """执行单个已固定步骤：逐目标判断前像/后像，未知状态保留现场并拒绝覆盖。"""
    targets = step.get("targets") or []
    kind = step.get("kind")
    if kind == "change":
        operation = step.get("operation")
        if operation == "rename":
            source, target = step.get("source"), step.get("target")
            lookup = {item.get("path"): item for item in targets}
            source_item = lookup.get(source) or {}
            target_item = lookup.get(target) or {}
            current_source = _state_of(root, source)
            current_target = _state_of(root, target)
            if (not current_source.get("exists")
                    and _same_state(current_target, target_item.get("after"))):
                return "skip"
            if (_same_state(current_source, source_item.get("before"))
                    and not current_target.get("exists")
                    and not (target_item.get("before") or {}).get("exists")):
                os.makedirs(os.path.dirname(join(root, target)), exist_ok=True)
                os.rename(join(root, source), join(root, target))
                return "apply"
            raise SpecError(
                "WF_SEMANTIC_DECISION",
                {"reason": "unfinished spec operation target is neither its before nor its expected after state",
                 "step": step.get("id"),
                 "targets": [
                     {"path": source,
                      "expected_before": (source_item.get("before") or {}).get("digest"),
                      "expected_after": (source_item.get("after") or {}).get("digest"),
                      "current": current_source.get("digest"),
                      "current_exists": current_source.get("exists")},
                     {"path": target,
                      "expected_before": (target_item.get("before") or {}).get("digest"),
                      "expected_after": (target_item.get("after") or {}).get("digest"),
                      "current": current_target.get("digest"),
                      "current_exists": current_target.get("exists")}],
                 "exits": ["由人核对现场后保留原文并处置未知内容",
                           "确认内容后按当前真实文件重新发起 spec-update",
                           "不要用旧计划覆盖未知内容"]})
        pending = []
        conflicts = []
        for target in targets:
            current = _state_of(root, target.get("path"))
            if _same_state(current, target.get("after")):
                continue
            if _same_state(current, target.get("before")):
                pending.append(target)
                continue
            conflicts.append({"path": target.get("path"),
                              "expected_before": (target.get("before") or {}).get("digest"),
                              "expected_after": (target.get("after") or {}).get("digest"),
                              "current": current.get("digest"),
                              "current_exists": current.get("exists")})
        if conflicts:
            raise SpecError(
                "WF_SEMANTIC_DECISION",
                {"reason": "unfinished spec operation target is neither its before nor its expected after state",
                 "step": step.get("id"), "targets": conflicts,
                 "exits": ["由人核对现场后保留原文并处置未知内容",
                           "确认内容后按当前真实文件重新发起 spec-update",
                           "不要用旧计划覆盖未知内容"]})
        if not pending:
            return "skip"
        content = (change or {}).get("content")
        for target in pending:
            path = target.get("path")
            absolute = join(root, path)
            if operation in ("add", "update", "merge"):
                records.atomic_write(absolute, content)
                actual = _state_of(root, path)
                if not _same_state(actual, target.get("after")):
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "written spec file does not match expected after image",
                                     "path": path})
            elif operation == "delete":
                if os.path.exists(absolute):
                    os.unlink(absolute)
            elif operation == "disable":
                text = _read_text_for_plan(root, path)
                if text is None:
                    raise SpecError("WF_PATH_INVALID",
                                    {"path": path, "reason": "target missing"})
                rendered = _disabled_spec_text(text, path)
                records.atomic_write(absolute, rendered)
                if not _same_state(_state_of(root, path), target.get("after")):
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "disabled spec does not match expected after image",
                                     "path": path})
        return "apply"
    if kind == "sync":
        target = targets[0]
        relative = step.get("file")
        current = _state_of(root, relative)
        if _same_state(current, target.get("after")):
            return "skip"
        current_text = _structure_text(root, relative)
        ops = step.get("ops") or []
        if _same_state(current, target.get("before")):
            rendered = _render_structure_ops(relative, current_text, ops)
            if rendered is None:
                return "skip"
            if not _same_state(_structure_state(relative, rendered), target.get("after")):
                raise SpecError("WF_RECORD_INVALID",
                                {"reason": "structure sync result does not match expected after image",
                                 "path": relative, "expected": target.get("after", {}).get("digest"),
                                 "current": _structure_state(relative, rendered).get("digest")})
            records.atomic_write(join(root, relative), rendered)
            return "apply"
        if current_text is None and (target.get("before") or {}).get("exists"):
            _structure_conflict(relative, "structure file disappeared after the interruption",
                                step=step.get("id"))
        rendered = _merge_sync_text(relative, current_text, ops, step)
        if rendered is None:
            return "skip"
        if _same_state(_structure_state(relative, rendered), current):
            return "skip"
        records.atomic_write(join(root, relative), rendered)
        return "apply"
    if kind in ("curation", "release"):
        target = targets[0]
        record_rel = step.get("record")
        record_path = join(root, record_rel)
        current_state = _state_of(root, record_rel)
        if _same_state(current_state, target.get("after")):
            return "skip"
        record = records.load_json(record_path)
        if not isinstance(record, dict):
            raise SpecError("WF_RECORD_INVALID", {"task": step.get("task_id")})
        merge = not _same_state(current_state, target.get("before"))
        outcome = _mutate_record_step(record, step, kind, merge=merge)
        if outcome == "already":
            return "skip"
        record["revision"] = int(record.get("revision") or 0) + 1
        record["updated_at"] = step.get("updated_at")
        text = records.dumps(record)
        records.atomic_write(record_path, text)
        if not merge and not _same_state(_structure_state(record_rel, text), target.get("after")):
            raise SpecError("WF_RECORD_INVALID",
                            {"reason": "associated task record does not match expected after image",
                             "task": step.get("task_id"), "record": record_rel})
        return "apply"
    raise SpecError("WF_RECORD_INVALID", {"reason": f"unknown spec plan step kind: {kind}"})


def apply_current_task_plan_updates(task, plan):
    """把固定计划里属于当前任务的关联字段并入即将保存的任务记录（不单独落盘）。"""
    if not isinstance(task, dict) or not isinstance(plan, dict):
        return task
    for item in plan.get("current_curation") or []:
        for entry in task.get("curation") or []:
            if entry.get("path") == item.get("old_path"):
                entry["path"] = item.get("new_path")
                entry["digest"] = item.get("new_digest")
    for item in plan.get("current_releases") or []:
        for entry in task.get("curation") or []:
            if entry.get("path") == item.get("path"):
                lease = entry.get("released") if isinstance(item.get("released"), dict) else {}
                entry["released"] = {
                    "decision": (lease or {}).get("decision"),
                    "old_path": item.get("path"),
                    "old_digest": entry.get("digest"),
                    "replacement": (lease or {}).get("replacement"),
                }
    return task


def apply_change_plan(root, changes, plan, task=None):
    """按固定计划执行；每个步骤按预期后像跳过/前像应用，失败保留未完成计划。"""
    normalized = normalize_changes(changes)
    applied_steps = []
    for step in (plan or {}).get("steps") or []:
        change_index = step.get("change_index")
        change = normalized[change_index] if (isinstance(change_index, int)
                                               and change_index < len(normalized)) else None
        try:
            outcome = _apply_planned_step(root, step, change=change)
        except OSError as exc:
            raise SpecError(
                "WF_PERSISTENCE_FAILED",
                {"reason": f"写入失败：{exc}", "step": step.get("id"),
                 "applied": applied_steps,
                 "exits": ["修正外部写入原因后用同一变更文件重入 spec-update",
                           "不要手工删除任务记录或覆盖尚未完成的规范文件"]}) from exc
        applied_steps.append({"step": step.get("id"), "outcome": outcome})
    applied = []
    for index, change in enumerate(normalized):
        operation = change.get("operation")
        old_paths = _path_list(change, "old_paths")
        new_paths = _path_list(change, "new_paths")
        if operation == "rename":
            after_digests = [_state_of(root, new_paths[0]).get("digest")]
        elif operation in ("add", "update", "merge"):
            after_digests = [_state_of(root, relative).get("digest") for relative in new_paths]
        else:
            after_digests = []
        applied.append({"operation": operation, "old_paths": old_paths, "new_paths": new_paths,
                        "before_digests": change.get("before_digests") or [],
                        "after_digests": after_digests,
                        "reference_dispositions":
                            change.get("reference_dispositions") if operation in ("delete", "disable")
                            else []})
    return applied


def applied_written_paths(plan, changes):
    """一次成功应用实际写过的路径：变更目标 + 本批确实同步的结构文件。

    结构文件不逐条出现在 changes 里；只有计划中生成的 sync 步骤才代表本批确实改写了
    它。没有 sync 步骤的共享结构文件（例如只更新已登记规则正文）不算本任务写过的路径。
    """
    paths = set()
    for change in changes or []:
        if not isinstance(change, dict):
            continue
        for key in ("old_paths", "new_paths"):
            for item in _path_list(change, key):
                if item:
                    paths.add(str(item))
    for step in (plan or {}).get("steps") or []:
        if not isinstance(step, dict) or step.get("kind") != "sync":
            continue
        relative = step.get("file")
        if isinstance(relative, str) and relative:
            paths.add(relative)
    return sorted(paths)


def apply_changes(root, changes, task, resume=False, current_task_id=None, before_images=None):
    """兼容入口：整批校验 + 固定计划 + 可恢复应用（零写入预检失败）。"""
    changes = normalize_changes(changes)
    if before_images is None:
        before_images = capture_before_images(root, changes)
    validate_changes(root, changes, resume=resume, current_task_id=current_task_id,
                     before_images=before_images)
    plan = build_change_plan(root, changes, before_images, task=task,
                             current_task_id=current_task_id or (task or {}).get("id"))
    return apply_change_plan(root, changes, plan, task=task)
