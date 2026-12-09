"""spec.py — 本地 spec 元数据、匹配排序、预算与变更（机制稿 §8.3、§8.4）。"""

from __future__ import annotations

import re

import datetime
import hashlib
import json
import os

from . import paths as paths_mod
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
                "path_problems": [], "routable": False, "violation": violation, "digest": None}
    metadata, problems = parse_frontmatter(absolute)
    errors, valid_paths, path_problems = validate_metadata(metadata)
    # 整段解析/元数据不可靠 → 整文件不可路由；单条路径非法只失效该条
    routable = not problems and not errors
    return {"path": relative, "metadata": metadata, "paths": valid_paths,
            "problems": problems + errors, "path_problems": path_problems,
            "routable": routable, "digest": records.file_digest(absolute)}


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
    """按 paths 匹配并按固定排序键排序。"""
    hits = {}
    unparsed = []
    for entry in all_specs(root):
        if entry.get("path_problems"):
            # 单条非法路径可见报告，但合法条目仍参与匹配
            unparsed.append({"path": entry["path"], "problems": entry["path_problems"],
                             "kind": "path", "routable": bool(entry.get("routable"))})
        if not entry.get("routable", not entry["problems"]):
            unparsed.append({"path": entry["path"], "problems": entry["problems"], "kind": "metadata"})
            continue
        if entry["metadata"].get("status") != "active":
            continue
        for candidate in candidate_paths:
            key = sort_key(entry, candidate)
            if key is None:
                continue
            hits.setdefault(entry["path"], (key, entry))
    ordered = sorted(hits.values(), key=lambda item: item[0])
    return [entry for _key, entry in ordered], unparsed


def sidecar_path(root, key):
    return join(root, f".wf/.runtime/spec-reads/{key}.json")


SIDEKAR_SCHEMA_VERSION = 1


def _sidecar_wellformed(data):
    """侧车形状校验：顶层对象、specs 数组、条目为对象、schema_version 可识别。

    侧车是可丢弃运行态：坏形状与坏 JSON 同等对待（按丢失处理、重读自愈），
    不让一个缓存文件把读取/开工/Check 炸穿。未知的 schema_version 属未来格式，
    同样按丢失处理——重读一次即按当前版本重建。
    """
    if not isinstance(data, dict):
        return False
    if data.get("schema_version") != SIDEKAR_SCHEMA_VERSION:
        return False
    specs = data.get("specs")
    if not isinstance(specs, list):
        return False
    return all(isinstance(entry, dict) for entry in specs)


def load_sidecar(root, key):
    """读读取留痕侧车；缺失/损坏（含坏形状）都返回 None。

    侧车是可丢弃运行态（设计稿 §6.2「丢失则重读」）：损坏按丢失处理，由调用方
    按"没有回执"走重读路径——重读会整份覆盖重建，即自愈；不得放大为读取/开工/Check
    的阻断。读取留痕的读入口只有这一个（`tasks.spec_read_receipts` 与写入共用）。
    """
    if not key:
        return None
    try:
        data = records.load_json(sidecar_path(root, key), None)
    except records.RecordInvalid:
        return None
    return data if _sidecar_wellformed(data) else None


def _merge_read(existing, read):
    """同路径回执合并：门禁问的是「这个版本有没有完整读过」，不是「最近一次读全没有」。

    - 同 digest 且已有 complete=true：后来的截断读取（同版本、只交付了提醒）不把
      完整事实降级——该版本此前已完整交付过，门禁凭据仍成立；
    - digest 变了：旧完整读取对应旧版本，不能继续背书新版本 → 用新条目。
    """
    if not (isinstance(existing, dict) and existing.get("complete")
            and existing.get("digest") == read.get("digest")
            and not read.get("complete")):
        return None                      # 常规覆盖
    merged = dict(read)
    merged["complete"] = True
    merged["codepoints"] = existing.get("codepoints")
    merged["read_at"] = existing.get("read_at")
    return merged


def record_reads(root, key, reads):
    """批量写读取留痕：一次读改写落盘本批全部条目（机制稿 §8.3「不把提醒/摘要标为 complete」）。

    - `reads` 每项 `{path, digest, complete, codepoints, budget}`；截断条目也入册
      （`complete=False`），否则"正文被预算截断"这一门禁事实无处可核，会退化成"没读"；
    - 摘要必须来自实际交付给 AI 的那份字节（2026-12-02 盲审 #1）：调用方把加载时算好的
      字节摘要传进来，侧车摘要与实际交付内容同源；截断条目的摘要是文件当前版本，仅作
      版本对账，不证明读全；
    - 既有侧车损坏（含坏形状）按丢失处理：整份覆盖重建，不阻断本次读取；
    - 写失败只降级可见（返回 `written=False` + 原因），由调用方如实回执并提示重读。
    """
    if not key:
        # 读取留痕按对象键归属（--task/--run → task:<id>/run:<id>）：没有对象键就不写侧车
        # （更不写 `None.json` 冒充已读）。
        return {"written": False, "reason": "no task key"}
    current = load_sidecar(root, key) or {}
    kept = [entry for entry in current.get("specs") or []]
    by_path = {entry.get("path"): entry for entry in kept if isinstance(entry, dict)}
    for read in reads:
        carried = _merge_read(by_path.get(read["path"]), read)
        if carried is not None:
            by_path[read["path"]] = carried
            continue
        by_path[read["path"]] = dict(read)
    # 以 by_path 的归一结果重建整份：先旧条目（保持原序），新路径追加在后；
    # 合并保留的条目沿用原 read_at，其余按本次读取时间。旧侧车可能含重复路径
    # （手工编辑等），按首见去重，不把同一条目写两份。
    ordered_paths = [entry.get("path") for entry in kept if entry.get("path")]
    for read in reads:
        if read["path"] not in ordered_paths:
            ordered_paths.append(read["path"])
    ordered_paths = list(dict.fromkeys(ordered_paths))
    specs = []
    for path in ordered_paths:
        entry = by_path.get(path)
        if entry is None:
            continue
        record = dict(entry)
        record.setdefault("read_at", records.now_str())
        specs.append(record)
    payload = {"schema_version": SIDEKAR_SCHEMA_VERSION, "specs": specs}
    try:
        records.write_json(sidecar_path(root, key), payload)
    except OSError as exc:
        return {"written": False, "reason": str(exc)}
    return {"written": True, "specs": specs}


def record_read(root, key, relative, *, complete, deliver_codepoints, budget, digest):
    """单条读取留痕（`record_reads` 的单条形态；语义与批量完全一致）。"""
    return record_reads(root, key, [{"path": relative, "complete": complete,
                                     "codepoints": deliver_codepoints, "budget": budget,
                                     "digest": digest}])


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




def _sync_curation_paths(root, old_path, new_path, current_task_id=None):
    """改名同步活动任务的策展引用（只改路径与哈希，机制稿 §8.4）。"""
    from . import tasks as tasks_mod
    import os

    from . import actions as actions_mod

    digest = records.file_digest(join(root, new_path))
    for directory, task in tasks_mod.iter_tasks(root):
        # 已归档任务的旧路径是历史证据，不强改（设计稿 §6.3）
        if task.get("status") == "archived" or task.get("terminal"):
            continue
        # 冲突已在 validate_changes 前置判定；此处只同步，不再中断

        changed = False
        for entry in task.get("curation") or []:
            if entry.get("path") == old_path:
                entry["path"] = new_path
                entry["digest"] = digest
                changed = True
        if changed:
            # 包络字段与常规写入一致（机制稿 §1.2）：窄写入也 bump 版本与时间
            task["revision"] = int(task.get("revision") or 0) + 1
            task["updated_at"] = records.now_str()
            records.write_json(os.path.join(directory, "task.json"), task)


CHECKLISTS = (".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md")
POINTER_SECTION = "## spec 指针"


def _sync_one_checklist(path, *, add=None, remove=None, rename=None):
    """把 per-spec 指针同步进 checklist 的固定段（设计稿 §6.1 的三段之一）。"""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        return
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
    records.atomic_write(path, "\n".join(lines).rstrip("\n") + "\n")


def _sync_checklists(root, *, add=None, remove=None, rename=None):
    for rel in CHECKLISTS:
        _sync_one_checklist(join(root, rel), add=add, remove=remove, rename=rename)


def _sync_all(root, *, add=None, remove=None, rename=None):
    """三段同批同步：索引表 + 两份 checklist（设计稿 §6.1）。"""
    _sync_index(root, add=add, remove=remove, rename=rename)
    _sync_checklists(root, add=add, remove=remove, rename=rename)


def _index_path(root):
    return join(root, ".wf/spec/index.md")


def _sync_index(root, *, add=None, remove=None, rename=None):
    path = _index_path(root)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        lines = text.splitlines()
    except FileNotFoundError:
        text = "# spec 索引\n\n## 规则\n"
        lines = ["# spec 索引", "", "## 规则", ""]
    if text.count("```") % 2 == 1:
        # 结构损坏（未闭合围栏）时追加进去只会跑到代码块里：明确要求先修索引
        raise SpecError("WF_SEMANTIC_DECISION",
                        {"reason": "spec index has an unclosed code fence", "path": _index_path_rel(root),
                         "exits": ["先修好索引结构再重跑", "由人确认索引重建"]})
    lines = [line for line in lines if not (remove and f"]({remove})" in line)]
    replaced = False
    for index, line in enumerate(lines):
        if rename and f"]({rename[0]})" in line:
            lines[index] = f"- [{os.path.basename(rename[1])}]({rename[1]})"
            replaced = True
    if rename and not replaced:
        # 索引里本来就没有旧条目（初始化骨架/被手工改乱/上次同步失败）：
        # 只做替换等于什么也没补，改为把新路径追加进去（设计稿 §6.1 索引必须能定位）
        add = rename[1]
    if add:
        entry = f"- [{os.path.basename(add)}]({add})"
        seen = False
        deduped = []
        for line in lines:
            if f"]({add})" in line:
                if seen:
                    continue      # 同一目标只留一条
                seen = True
            deduped.append(line)
        lines = deduped
        if not seen:
            lines.append(entry)
    records.atomic_write(path, "\n".join(lines) + "\n")
    return os.path.relpath(path, str(root)).replace(os.sep, "/")


def _index_path_rel(root):
    return os.path.relpath(_index_path(root), str(root)).replace(os.sep, "/")


def _active_dependencies(root, path):
    dependents = []
    for task_path, task in _iter_all_tasks(root):
        if task.get("status") == "archived" and task.get("terminal") == "normal":
            continue
        for entry in task.get("curation") or []:
            if entry.get("path") == path and not entry.get("released"):
                dependents.append({"task": task.get("id"), "status": task.get("status")})
    return dependents




def _release_dependencies(root, dispositions):
    """人已解除活动依赖的写入（只改策展条目的 released 字段，机制稿 §8.4）。"""
    from . import tasks as tasks_mod

    for entry in dispositions:
        if not isinstance(entry, dict):
            continue
        if not entry.get("released"):
            # 只有外层 decision/replacement 的旧形态：人已给决定却没落盘，必须可见而不是静默跳过
            if entry.get("decision") or entry.get("replacement"):
                raise SpecError("WF_RECORD_INVALID",
                                {"reason": "release must be declared under released.{decision,replacement}",
                                 "task": entry.get("task_id"), "path": entry.get("path")})
            continue
        task_id = entry.get("task_id")
        path = entry.get("path")
        if not task_id or not path:
            raise SpecError("WF_RECORD_INVALID", {"reason": "release requires task_id and path", "entry": entry})
        # 「人在该任务策展清单记下已解除依赖」：决定本身要有内容，空值不能算人已同意
        _require_release_decision(entry.get("released"), task_id, path)
        directory = tasks_mod.task_dir(root, task_id)
        if not directory:
            raise SpecError("WF_HISTORY_UNRESOLVED", {"reason": "task not found", "task": task_id})
        import os

        task = records.load_json(os.path.join(directory, "task.json"))
        if not isinstance(task, dict):
            raise SpecError("WF_RECORD_INVALID", {"task": task_id})
        found = False
        released = entry.get("released") if isinstance(entry.get("released"), dict) else {}
        for item in task.get("curation") or []:
            if item.get("path") == path:
                item["released"] = {
                    # 决定与替代路径都在 released 里（机制稿 §1.3 curation.released 定义）；
                    # 外层的同名字段只是兼容写法，不能盖掉校验过的那一份
                    "decision": released.get("decision"),
                    "old_path": path,
                    "old_digest": item.get("digest"),
                    "replacement": released.get("replacement", entry.get("replacement")),
                }
                found = True
        if not found:
            raise SpecError("WF_RECORD_INVALID", {"reason": "curation entry not found", "task": task_id,
                                                     "path": path})
        # 与常规写入一致地 bump 包络（机制稿 §1.2）
        task["revision"] = int(task.get("revision") or 0) + 1
        task["updated_at"] = records.now_str()
        records.write_json(os.path.join(directory, "task.json"), task)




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
        if task.get("status") == "archived" or task.get("terminal"):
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
OUT_OF_SCOPE_FIELDS = ("concept", "reason", "reconsider_when")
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
    """`.wf/out-of-scope/` 拒绝项的结构与「只增不改」核对（机制稿 §8.4）。

    只做**可机械判定**的部分：字段齐全、文件名与 concept 一致、`## 既往请求` 段存在、
    重提只追加不重写。**「什么算已拒绝、何时可重议」是人的判断**，不在这里。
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
    history = _history_lines(content)
    if history is None:
        problems.append({"reason": f"缺少 `{HISTORY_HEADING}` 段"})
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
                    problems.append({"reason": "追加行必须形如 `- <YYYY-MM-DD> ｜ <摘要> ｜ <裁决引用>`",
                                     "path": relative, "line": line})
    return problems


def normalize_changes(changes):
    """把每条变更的路径字段归一成数组，作为**唯一事实**往下传。

    历史炸点：`validate_changes` 与 `_apply_change` 各自 `change.get("new_paths") or []`，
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



def validate_changes(root, changes, resume=False, current_task_id=None):
    """整批预校验：结构、路径、重命名源目标、删除前的依赖解除目标；不写任何文件。

    resume=True 时按「已落盘事实」识别已完成步骤：改名源已不存在但目标存在、删除目标已不存在，
    均视为该步已完成而跳过前置校验（其余检查不放松）。
    """
    from . import tasks as tasks_mod

    if not isinstance(changes, list):
        raise SpecError("WF_RECORD_INVALID", {"reason": "changes must be an array"})
    changes = normalize_changes(changes)      # 唯一事实：下游不再碰原始字段
    for change in changes:
        if not isinstance(change, dict):
            raise SpecError("WF_RECORD_INVALID", {"reason": "change entry must be an object"})
        operation = change.get("operation")
        if operation not in ("add", "update", "merge", "rename", "delete", "disable"):
            raise SpecError("WF_DEFINITION_INVALID", {"reason": f"unknown spec operation: {operation}"})
        old_paths = _path_list(change, "old_paths")
        new_paths = _path_list(change, "new_paths")
        root_real = os.path.realpath(str(root))
        for relative in old_paths + new_paths:
            try:
                normalized = paths_mod.normalize(relative)
            except paths_mod.InvalidPath as exc:
                raise SpecError("WF_PATH_INVALID", {"path": relative, "reason": str(exc)})
            if not paths_mod.write_target_allowed(normalized):
                # 与 baseline-apply 共用同一白名单：控制记录一律拒绝（设计稿 §7.3）
                raise SpecError("WF_SCOPE_UNRESOLVED",
                                {"reason": "spec change target not in the writable class",
                                 "path": normalized, "allowed": paths_mod.write_target_allowed_list()})
            violation = paths_mod.boundary_violation(root, normalized)
            if violation:
                raise SpecError("WF_PATH_INVALID", {"reason": violation, "path": normalized})
        if operation in ("delete", "disable", "rename"):
            _check_reference_conflicts(root, old_paths, current_task_id)
        if operation in ("delete", "disable"):
            for entry in change.get("reference_dispositions") or []:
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
            continue
        if operation == "rename":
            if len(old_paths) != 1 or len(new_paths) != 1:
                raise SpecError("WF_RECORD_INVALID", {"reason": "rename requires one old and one new path"})
            source_exists = os.path.exists(join(root, old_paths[0]))
            target_exists = os.path.exists(join(root, new_paths[0]))
            if resume and not source_exists and target_exists:
                continue
            if not source_exists:
                raise SpecError("WF_PATH_INVALID", {"path": old_paths[0], "reason": "source missing"})
            if target_exists:
                raise SpecError("WF_TARGET_COLLISION", {"path": new_paths[0]})
            continue
        if not new_paths or not isinstance(change.get("content"), str):
            raise SpecError("WF_SEMANTIC_DECISION", {"reason": f"{operation} requires new_paths and content"})

    # 知识拒绝项（机制稿 §8.4）：结构与「只增不改」在写入前一次核完
    for change in changes:
        targets = _path_list(change, "old_paths") + _path_list(change, "new_paths")
        if not any(paths_mod.normalize(path).startswith(OUT_OF_SCOPE_PREFIX)
                   for path in targets if isinstance(path, str)):
            continue
        problems = out_of_scope_problems(root, change)
        if problems:
            raise SpecError("WF_SEMANTIC_DECISION",
                            {"reason": "rejection item rejected by schema", "problems": problems})

    # 首跑也要核前像（实现稿 §2.3.11「spec-update 的 update 首跑不核前像」）：
    # 批准与写入之间文件被改过，`_apply_change` 会静默覆盖；续做分支的三态判定只在 resume=True 生效，
    # 因此这里对**登记过前像**的条目做同一比对。零写入（整批校验段）。
    if not resume:
        for change in changes:
            before = change.get("before_digests") or []
            if not before:
                continue
            operation = change.get("operation")
            # rename 的前像语义与续做分支（_resume_decision_rename：核 source）一致——
            # 批准与改名之间被改的是源文件；核 target（改名前还不存在）必然误拒。
            targets = (_path_list(change, "old_paths")
                       if operation in ("delete", "disable", "rename")
                       else _path_list(change, "new_paths"))
            for index, relative in enumerate(targets):
                expected = before[index] if index < len(before) else None
                if expected is None:
                    continue
                absolute = join(root, paths_mod.normalize(relative))
                current = records.file_digest(absolute) if os.path.exists(absolute) else None
                if current == expected:
                    continue
                raise SpecError(
                    "WF_RECORD_INVALID",
                    {"reason": "target changed after approval (before-image mismatch)",
                     "path": relative, "expected_before": expected, "current": current,
                     "exits": ["按当前内容重新取前像并重新批准",
                               "先处置批准之后的改动，再用原前像重试"]},
                )

    # R19：整批候选冲突（源唯一、目标唯一、目标不得是另一变更的源）
    sources, targets = [], []
    for index, change in enumerate(changes):     # change 已在入口归一为数组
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


def apply_changes(root, changes, task, resume=False, current_task_id=None):
    """按变更集应用；先整批校验（零写入），再逐条应用，写失败映射为结构化退出码。"""
    validate_changes(root, changes, resume=resume, current_task_id=current_task_id)
    applied = []
    for change in changes:
        try:
            _apply_change(root, change, task, applied, resume=resume)
        except OSError as exc:
            raise SpecError("WF_PERSISTENCE_FAILED",
                            {"reason": f"写入失败：{exc}", "operation": change.get("operation"),
                             "applied": applied}) from exc
    return applied


def _apply_change(root, change, task, applied, resume=False):
    change = dict(change or {})
    for key in ("old_paths", "new_paths"):
        if key in change:
            change[key] = _path_list(change, key)   # 应用前再归一一次（本函数也可能被单独调用）
    operation = change.get("operation")
    old_paths = change.get("old_paths") or []
    new_paths = change.get("new_paths") or []
    if operation in ("delete", "disable"):
        _release_dependencies(root, change.get("reference_dispositions") or [])
        for relative in old_paths:
            dependents = _active_dependencies(root, relative)
            if dependents:
                raise SpecError(
                    "WF_SEMANTIC_DECISION",
                    {"reason": "active dependencies block deletion/disable", "path": relative,
                     "dependents": dependents,
                     "exits": ["先在该任务解除依赖", "推迟删除", "指定替代文件"]},
                )
        for index, relative in enumerate(old_paths):
            absolute = join(root, relative)
            if resume:
                action = _resume_decision_removal(root, change, relative, index, operation)
                if action == "skip":
                    _sync_all(root, remove=relative)
                    continue
            if operation == "delete" and os.path.exists(absolute):
                os.unlink(absolute)
            elif operation == "disable" and os.path.exists(absolute):
                metadata, _problems = parse_frontmatter(absolute)
                metadata["status"] = "disabled"
                records.atomic_write(absolute, _rewrite_frontmatter(absolute, metadata))
                metadata_after, problems_after = parse_frontmatter(absolute)
                if problems_after or metadata_after.get("status") != "disabled":
                    raise SpecError("WF_RECORD_INVALID",
                                    {"reason": "disabled spec is not parseable after rewrite",
                                     "path": relative, "problems": problems_after})
            _sync_all(root, remove=relative)
        applied.append({"operation": operation, "old_paths": old_paths, "new_paths": [],
                        "before_digests": change.get("before_digests") or [],
                        "after_digests": [], "reference_dispositions": []})
        return
    if operation == "rename":
        source, target = old_paths[0], new_paths[0]
        if resume:
            action = _resume_decision_rename(root, change, source, target)
            if action == "skip":
                _sync_all(root, rename=(source, target))
                _sync_curation_paths(root, source, target, (task or {}).get("id"))
                applied.append({"operation": operation, "old_paths": old_paths, "new_paths": new_paths,
                                "before_digests": [records.file_digest(join(root, target))],
                                "after_digests": [records.file_digest(join(root, target))],
                                "reference_dispositions": []})
                return
        if os.path.exists(join(root, source)):
            os.makedirs(os.path.dirname(join(root, target)), exist_ok=True)
            os.rename(join(root, source), join(root, target))
        _sync_all(root, rename=(source, target))
        _sync_curation_paths(root, source, target, (task or {}).get("id"))
        applied.append({"operation": operation, "old_paths": old_paths, "new_paths": new_paths,
                        "before_digests": [records.file_digest(join(root, target))],
                        "after_digests": [records.file_digest(join(root, target))],
                        "reference_dispositions": []})
        return
    content = change.get("content")
    for index, relative in enumerate(new_paths):
        if resume:
            action = _resume_decision(root, change, relative, content, index)
            if action == "skip":
                # 正文已是本动作后像，但索引可能还没补：后置条件要分别核实，不能一起跳过
                _sync_all(root, add=relative)
                continue
        records.atomic_write(join(root, relative), content)
        _sync_all(root, add=relative)
    applied.append({"operation": operation, "old_paths": old_paths, "new_paths": new_paths,
                    "before_digests": change.get("before_digests") or [],
                    "after_digests": [records.file_digest(join(root, relative)) for relative in new_paths],
                    "reference_dispositions": change.get("reference_dispositions") or []})


def _resume_decision(root, change, relative, content, index):
    """续做时的三态判定（机制稿 §5.2）：符合前像→应用；已是本动作后像→跳过；都不符合→冲突。

    中断后文件可能被别的动作改过；此时按原变更集续做会覆盖新内容，必须停下来报冲突。
    """
    absolute = join(root, relative)
    expected_after = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
    before = change.get("before_digests") or []
    expected_before = before[index] if index < len(before) else None
    current = records.file_digest(absolute) if os.path.exists(absolute) else None
    if current == expected_after:
        return "skip"  # 本动作已经写下预期后像
    if expected_before is None:
        if current is None:
            return "apply"
    elif current == expected_before:
        return "apply"
    raise SpecError("WF_SEMANTIC_DECISION",
                    {"reason": "resume target changed after the interruption",
                     "path": relative, "expected_before": expected_before,
                     "current": current, "expected_after": expected_after,
                     "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})


def _resume_decision_removal(root, change, relative, index, operation):
    """删除/停用的续做三态：仍符合前像→执行；本动作后像（已删除）→跳过；都不符→冲突。"""
    absolute = join(root, relative)
    before = change.get("before_digests") or []
    expected_before = before[index] if index < len(before) else None
    current = records.file_digest(absolute) if os.path.exists(absolute) else None
    if operation == "delete":
        if current is None:
            return "skip"           # 已经删掉了：本动作后像
        if current == expected_before:
            return "apply"
    else:  # disable：前像未变→执行；已是本动作后像（status=disabled）→跳过
        if current is not None and current == expected_before:
            return "apply"
        if current is not None:
            metadata, problems = parse_frontmatter(absolute)
            if not problems and metadata.get("status") == "disabled":
                # 后像是"改写后的新内容"，无法从前后像推定；只能给人核对出口，不能静默认作本动作成果
                raise SpecError("WF_SEMANTIC_DECISION",
                                {"reason": "target already disabled but cannot be proven to be this action's result",
                                 "path": relative, "looks_already_disabled": True,
                                 "exits": ["确认该停用确由本动作完成，再补齐索引", "按外部改动处置后重跑"]})
    raise SpecError("WF_SEMANTIC_DECISION",
                    {"reason": "resume target changed after the interruption",
                     "path": relative, "operation": operation,
                     "expected_before": expected_before, "current": current,
                     "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})


def _resume_decision_rename(root, change, source, target):
    """改名的续做三态：源仍是前像→执行；源已不在且目标在→已完成后像；其余→冲突。"""
    before = (change.get("before_digests") or [None])[0]
    source_abs, target_abs = join(root, source), join(root, target)
    source_now = records.file_digest(source_abs) if os.path.exists(source_abs) else None
    target_now = records.file_digest(target_abs) if os.path.exists(target_abs) else None
    if source_now is not None and source_now == before:
        return "apply"
    if source_now is None and target_now is not None:
        # 有前像就必须核内容仍是同一份；没有前像（旧登记/未给摘要）只能按"已完成"处理
        if before is None or target_now == before:
            return "skip"

    raise SpecError("WF_SEMANTIC_DECISION",
                    {"reason": "resume target changed after the interruption",
                     "source": source, "target": target,
                     "expected_before": before, "source_now": source_now, "target_now": target_now,
                     "exits": ["放弃续做并重新取前像", "先处置中断后的新内容再续做"]})


def _rewrite_frontmatter(path, metadata):
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SpecError("WF_RECORD_INVALID", {"reason": "frontmatter missing"})
    output = ["---"]
    for key, value in metadata.items():
        output.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    output.append("---")  # 结束分隔符必须补回，否则正文被当成 frontmatter（frontmatter not closed）
    index = 1
    while index < len(lines) and lines[index].strip() != "---":
        index += 1
    output.extend(lines[index + 1:])
    return "\n".join(output) + "\n"
