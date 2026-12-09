"""trellis.py — 目标项目 Trellis 工件检测与 spec 迁移门禁（设计稿 §3、机制稿 §2.1）。

2026-12-08 人裁：wf 不再考虑与 Trellis 共存。目标项目里只要还有 Trellis 安装
产物或残留，业务写命令一律阻断；`install` 允许先装 `.wf/` 资产（否则没有模板
与 `spec` 校验可用），`upgrade` 阻断，`repair`/`uninstall` 放行，`enable`/`status`
只读报告。解除条件有两个：

1. 目标项目不再有本模块识别的 Trellis 工件/残留；
2. `.wf/install/trellis-migration.json` 覆盖 `.trellis/spec/**/*.md` 的每一条，
   `migrated` 目标必须是可用的 wf spec，且每条都带 stale review 证据。

本模块只做检测、校验与门禁；不删除、不改写任何 Trellis 文件，也不自动转换 spec。
"""

from __future__ import annotations

import datetime
import json
import os
import re

from . import codes, records, spec as spec_mod
from .paths import join

RECORD_REL = ".wf/install/trellis-migration.json"
SOURCE_ROOT = ".trellis/spec"

# 探针（/tmp 空项目 + trellis init 全平台）确认的平台根。只扫这些根，避免全仓
# 字符串搜索把普通文档里的 “Trellis” 误判成工件。
PLATFORM_ROOTS = (
    ".agent", ".agents", ".claude", ".codebuddy", ".codex", ".cursor",
    ".devin", ".dsh", ".factory", ".gemini", ".github", ".grok",
    ".kilocode", ".kimi-code", ".kiro", ".omp", ".opencode", ".pi",
    ".qoder", ".reasonix", ".snow", ".trae", ".zcode",
)
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "CONTEXT.md")
COPILOT_FILE = ".github/copilot-instructions.md"
CODEX_CONFIG = ".codex/config.toml"
GITATTRIBUTES = ".gitattributes"
GITIGNORE = ".gitignore"
ROOT_FILES = ("trellis.json", ".trellisrc")
DOC_FILES = (".dsh/DSH.md", ".snow/SNOW.md")
# 共享文件：可能被其他 agent/工具使用，删除时只剥 Trellis 内容，不整文件删。
SHARED_STRIP_FILES = frozenset({
    "AGENTS.md", "CLAUDE.md", "CONTEXT.md", ".github/copilot-instructions.md",
    ".claude/settings.json", ".claude/settings.local.json", ".cursor/hooks.json",
    ".codex/hooks.json", ".trae/hooks.json", ".github/copilot/hooks.json",
    ".dsh/hooks.json", ".dsh/settings.json", ".codebuddy/settings.json",
    ".factory/settings.json", ".gemini/settings.json", ".qoder/settings.json",
    ".pi/settings.json", ".zcode/config.json", ".codex/config.toml",
    ".gitattributes", ".gitignore",
})
# 归属不明/可能被其他 agent 使用的文件：先备份/迁移/核对引用，不直接删。
REVIEW_FILES = frozenset({".dsh/DSH.md", ".snow/SNOW.md", "trellis.json", ".trellisrc"})
JSON_SCAN_KEYS = ("hooks", "extensions", "plugins", "agents", "commands", "skills", "mcpServers")
HOOK_BASENAMES = (
    "session-start.py", "inject-spec-context.py", "inject-subagent-context.py",
    "inject-workflow-state.py", "inject-shell-session-context.py",
    "session-start.js", "inject-spec-context.js", "inject-subagent-context.js",
    "inject-workflow-state.js", "write-trellis-context.py",
)

# 只认 Trellis 工件标记，不认裸 `trellis`：`trellis-library/` 是项目资产名，
# 迁移后的 wf spec 合法引用它，不能被当成过时内容。
TRELLIS_COMPONENT_RE = re.compile(r"(^|[/\\])trellis([/\\]|$)")

STALE_PATTERNS = (
    re.compile(r"\.trellis/"),
    re.compile(r"TRELLIS:[A-Z0-9-]*"),
    re.compile(r"\btrellis\s+(?:init|update|uninstall|upgrade|workflow|platforms|channel|mem)\b"),
    re.compile(r"\btrellis-(?:check|implement|research|continue|finish-work|start|before-dev|"
               r"brainstorm|break-loop|channel|meta|session-insight|spec-bootstrap|update-spec|"
               r"agent-[a-z-]+|workflow-state)\b"),
)

# 只读/诊断/退出命令：Trellis 残留时仍可用。`spec` 用于吸收后的正文读取与校验；
# `status`/`enable` 用于看事实；`repair`/`uninstall` 在引导层直接转交，不经过本门禁。
ALLOWED_COMMANDS = frozenset({
    "status", "ready", "inspect", "gate", "review-status", "spec",
    "help", "version", "lint", "project", "enable", "confirm-executor",
    "repair", "uninstall",
})


def _text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def _is_trellis_name(name):
    lower = str(name).lower()
    if lower == "trellis-library":      # 项目资产名，不是 Trellis 框架工件
        return False
    return lower == "trellis" or lower.startswith("trellis-")


def _cleanup_for(path, kind):
    """删除动作分类：strip=只剥 Trellis 内容；review=先核对引用/备份；delete=Trellis 专属文件。"""
    if path in SHARED_STRIP_FILES:
        return "strip"
    if path in REVIEW_FILES or path == ".trellis/" or path.startswith(".trellis/"):
        return "review"
    if kind in ("managed-block", "host-config", "config", "gitattributes", "gitignore"):
        return "strip"
    if kind == "platform":
        return "delete"
    return "review"


def _add(artifacts, path, kind, detail=None):
    item = {"path": path, "kind": kind, "cleanup": _cleanup_for(path, kind)}
    if detail:
        item["detail"] = detail
    artifacts.append(item)


def _scan_platform_root(root, relative, artifacts):
    base = join(root, relative)
    if not os.path.isdir(base):
        return
    for current, dirs, files in os.walk(base):
        keep = []
        for name in dirs:
            rel = os.path.relpath(os.path.join(current, name), str(root)).replace(os.sep, "/")
            if _is_trellis_name(name):
                _add(artifacts, rel, "platform", "directory")
            else:
                keep.append(name)
        dirs[:] = keep
        for name in files:
            absolute = os.path.join(current, name)
            rel = os.path.relpath(absolute, str(root)).replace(os.sep, "/")
            if _is_trellis_name(name) or name in HOOK_BASENAMES:
                _add(artifacts, rel, "platform", "file")
                continue
            text = None
            hook_path = "/hooks/" in f"/{rel}/" or "/plugins/" in f"/{rel}/" \
                or rel.startswith(".opencode/lib/")
            if hook_path:
                text = _text(absolute)
                if text and _mentions_trellis_text(text):
                    _add(artifacts, rel, "platform", "hook")
                    continue
            if name.endswith(".json"):
                try:
                    with open(absolute, "r", encoding="utf-8") as handle:
                        data = json.load(handle)
                except (OSError, ValueError):
                    if text is None:
                        text = _text(absolute)
                    if text and _mentions_trellis_text(text):
                        _add(artifacts, rel, "host-config", "unparsed")
                    continue
                hits = []
                for key in JSON_SCAN_KEYS:
                    if key in data:
                        hits.extend(_json_trellis_hits(data[key], key))
                if hits:
                    _add(artifacts, rel, "host-config", hits[:10])


def _mentions_trellis_text(text):
    """文本里是否有 Trellis 工件线索；不认裸小写 `trellis`，避免误伤 `trellis-library`。"""
    if not isinstance(text, str):
        return False
    if "Trellis" in text or "project_doc_fallback_filenames" in text:
        return True
    if TRELLIS_COMPONENT_RE.search(text):
        return True
    if re.search(r"\btrellis-(?!library\b)[a-z0-9][a-z0-9-]*", text):
        return True
    if _stale_hits(text):
        return True
    return any(name in text for name in HOOK_BASENAMES)


def _json_trellis_hits(value, path=""):
    hits = []
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            hits.extend(_json_trellis_hits(item, child))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            hits.extend(_json_trellis_hits(item, f"{path}[{index}]"))
    elif isinstance(value, str) and _mentions_trellis_text(value):
        hits.append({"key": path, "value": value[:200]})
    return hits


def detect(root):
    """返回目标项目里的 Trellis 工件/残留；只读、不抛异常。"""
    artifacts = []
    try:
        if os.path.exists(join(root, ".trellis")):
            _add(artifacts, ".trellis/", "data", "directory" if os.path.isdir(join(root, ".trellis")) else "file")
        for name in INSTRUCTION_FILES:
            text = _text(join(root, name))
            if text and "TRELLIS:" in text:
                _add(artifacts, name, "managed-block")
        text = _text(join(root, COPILOT_FILE))
        if text and "TRELLIS:" in text:
            _add(artifacts, COPILOT_FILE, "managed-block")
        for name in ROOT_FILES:
            if os.path.exists(join(root, name)):
                _add(artifacts, name, "root-file")
        for relative in PLATFORM_ROOTS:
            _scan_platform_root(root, relative, artifacts)
        text = _text(join(root, CODEX_CONFIG))
        if text and _mentions_trellis_text(text):
            _add(artifacts, CODEX_CONFIG, "config")
        for relative in DOC_FILES:
            text = _text(join(root, relative))
            if text and _mentions_trellis_text(text):
                _add(artifacts, relative, "doc")
        text = _text(join(root, GITATTRIBUTES))
        if text:
            for line in text.splitlines():
                if _stale_hits(line):
                    _add(artifacts, GITATTRIBUTES, "gitattributes", line.strip()[:200])
                    break
        text = _text(join(root, GITIGNORE))
        if text:
            for line in text.splitlines():
                if _stale_hits(line):
                    _add(artifacts, GITIGNORE, "gitignore", line.strip()[:200])
                    break
    except Exception as exc:      # noqa: BLE001 — 检测失败按 fail-closed 报工件，不静默放行
        _add(artifacts, ".", "detect-error", str(exc)[:300])
    # 同一路径可能被多个规则命中：按 (path, kind) 去重，保留首条 detail。
    seen = set()
    unique = []
    for item in sorted(artifacts, key=lambda entry: (entry["path"], entry["kind"])):
        key = (item["path"], item["kind"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return {"present": bool(unique), "artifacts": unique,
            "count": len(unique)}


def _non_empty(value):
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return any(isinstance(item, str) and item.strip() for item in value)
    return False


def _valid_review_time(value):
    if not isinstance(value, str) or len(value.strip()) < 10:
        return False
    try:
        datetime.date.fromisoformat(value.strip()[:10])
        return True
    except ValueError:
        return False


def _stale_hits(text):
    hits = []
    for pattern in STALE_PATTERNS:
        for match in pattern.finditer(text or ""):
            hits.append(match.group(0))
    return sorted(set(hits))


def _target_problems(root, target):
    """校验一个 migrated 目标是否是“可用”的 wf spec。"""
    problems = []
    if not isinstance(target, str) or not target.strip():
        return ["target missing"]
    target = target.strip()
    if not target.startswith(".wf/spec/"):
        problems.append("target must live under .wf/spec/")
    if spec_mod.is_structure_file(target):
        problems.append("target must be a rule file, not index/checklist")
    entry = spec_mod.load_spec(root, target)
    if entry.get("violation"):
        problems.append(f"target unroutable: {entry['violation']}")
    if entry.get("digest") is None:
        problems.append("target missing")
    problems.extend(entry.get("problems") or [])
    problems.extend(entry.get("path_problems") or [])
    if not entry.get("routable") and not problems:
        problems.append("target is not routable")
    if not entry.get("paths"):
        problems.append("target paths must be non-empty")
    metadata = entry.get("metadata") or {}
    if metadata.get("status") != "active":
        problems.append("target status must be active")
    if metadata.get("verified_at") is None:
        problems.append("target verified_at must be set")
    if not metadata.get("counterexample"):
        problems.append("target counterexample must be non-empty")
    text = _text(join(root, target)) or ""
    if "{{WF_REQUIRED:" in text:
        problems.append("target still contains template placeholders")
    stale = _stale_hits(text)
    if stale:
        problems.append("target still contains Trellis/outdated markers: " + ", ".join(stale[:5]))
    return problems


def _actual_sources(root):
    directory = join(root, SOURCE_ROOT)
    if not os.path.isdir(directory):
        return None
    found = []
    for current, _dirs, files in os.walk(directory):
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            absolute = os.path.join(current, name)
            relative = os.path.relpath(absolute, str(root)).replace(os.sep, "/")
            found.append({"path": relative, "digest": records.file_digest(absolute)})
    return sorted(found, key=lambda item: item["path"])


def _migration_record(root):
    try:
        return records.load_json(join(root, RECORD_REL), None)
    except records.RecordInvalid as exc:
        return {"__invalid__": str(exc)}


def _source_map(record, problems):
    sources = record.get("sources")
    if not isinstance(sources, list):
        problems.append("sources inventory missing")
        return {}
    if not sources:
        return {}
    mapped = {}
    for index, item in enumerate(sources):
        if not isinstance(item, dict):
            problems.append(f"sources[{index}] must be an object")
            continue
        path = item.get("path")
        if not isinstance(path, str) or not path.startswith(SOURCE_ROOT + "/") or not path.endswith(".md"):
            problems.append(f"sources[{index}] path must be a .md under {SOURCE_ROOT}/")
            continue
        if path in mapped:
            problems.append(f"duplicate source: {path}")
            continue
        digest = item.get("digest")
        if digest is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", str(digest)):
            problems.append(f"sources[{index}] digest must be sha256:<64 hex>")
        mapped[path] = digest
    return mapped


def _entry_problems(entry, source, root, target_cache):
    problems = []
    disposition = entry.get("disposition")
    if disposition not in ("migrated", "dropped"):
        problems.append(f"{source}: disposition must be migrated|dropped")
    if not _non_empty(entry.get("reason")) and disposition == "dropped":
        problems.append(f"{source}: dropped requires a non-empty reason")
    if not _valid_review_time(entry.get("reviewed_at")):
        problems.append(f"{source}: reviewed_at must be an ISO date/time")
    if not _non_empty(entry.get("by")):
        problems.append(f"{source}: by must be non-empty")
    if disposition == "migrated":
        target = entry.get("target")
        if not isinstance(target, str) or not target.strip():
            problems.append(f"{source}: migrated requires target")
        else:
            target = target.strip()
            if target not in target_cache:
                target_cache[target] = _target_problems(root, target)
            problems.extend(f"{source}: {item}" for item in target_cache[target])
        if not _non_empty(entry.get("stale_removed")):
            problems.append(f"{source}: migrated requires stale_removed")
        if not _non_empty(entry.get("evidence")):
            problems.append(f"{source}: migrated requires evidence")
    return problems


def migration_state(root):
    """校验迁移记录与目标 spec；返回可序列化事实，不抛异常。"""
    record = _migration_record(root)
    actual = _actual_sources(root)
    facts = {"record": RECORD_REL, "available": record is not None,
             "source_root": SOURCE_ROOT, "sources": 0, "migrated": 0,
             "dropped": 0, "missing": [], "problems": [], "ok": True}
    if record is None:
        if actual:
            facts["ok"] = False
            facts["problems"] = ["migration record missing"]
            facts["missing"] = [item["path"] for item in actual]
        return facts
    if not isinstance(record, dict) or record.get("__invalid__"):
        facts["ok"] = False
        facts["problems"] = [record.get("__invalid__") if isinstance(record, dict) else "record must be an object"]
        return facts
    problems = []
    if record.get("schema_version") != 1:
        problems.append("schema_version must be 1")
    if record.get("source_root") != SOURCE_ROOT:
        problems.append(f"source_root must be {SOURCE_ROOT}")
    sources = _source_map(record, problems)
    if actual is not None:
        actual_map = {item["path"]: item["digest"] for item in actual}
        missing = sorted(set(actual_map) - set(sources))
        extra = sorted(set(sources) - set(actual_map))
        if missing:
            facts["missing"] = sorted(set(facts["missing"]) | set(missing))
            problems.append("sources inventory missing actual files: " + ", ".join(missing[:5]))
        if extra:
            problems.append("sources inventory lists files that no longer exist: " + ", ".join(extra[:5]))
        for path, digest in sources.items():
            if digest and actual_map.get(path) and digest != actual_map[path]:
                problems.append(f"source digest changed: {path}")
    entries = record.get("entries")
    if not isinstance(entries, list):
        problems.append("entries must be an array")
        entries = []
    by_source = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            problems.append(f"entries[{index}] must be an object")
            continue
        source = entry.get("source")
        if not isinstance(source, str) or not source:
            problems.append(f"entries[{index}] source missing")
            continue
        if source in by_source:
            problems.append(f"duplicate entry for source: {source}")
            continue
        by_source[source] = entry
        if source not in sources:
            problems.append(f"entry source not in inventory: {source}")
        if entry.get("disposition") == "migrated":
            facts["migrated"] += 1
        elif entry.get("disposition") == "dropped":
            facts["dropped"] += 1
    missing_entries = sorted(set(sources) - set(by_source))
    if missing_entries:
        facts["missing"] = missing_entries
        problems.append("sources without disposition: " + ", ".join(missing_entries[:5]))
    target_cache = {}
    for source, entry in by_source.items():
        problems.extend(_entry_problems(entry, source, root, target_cache))
    facts["sources"] = len(sources)
    facts["problems"] = problems
    facts["ok"] = not problems
    return facts


def checklist():
    """首次与之后每次命中都给同一份清单；机制不自动执行。"""
    return [
        "先吸收 spec：盘点 `.trellis/spec/**/*.md`，逐条写 `.wf/spec/*.md`"
        "（模板 `.wf/templates/spec/rule.md`），frontmatter 至少含 schema_version=1、paths、"
        "status=active、verified_at、author、counterexample；正文写「约定/为什么/正例/反例」。",
        "删除迁移内容里的 Trellis 与过时内容：`.trellis/`、`TRELLIS:`、`trellis-*` 命令、"
        "旧流程/旧路径/旧平台行为；保留项目资产名（如 `trellis-library/`）。",
        f"写 `{RECORD_REL}`：`sources` 覆盖全部 `.trellis/spec/**/*.md`；每条 migrated/dropped + "
        "reason；migrated 另带 target、reviewed_at、by、stale_removed、evidence；dropped 带 "
        "reviewed_at、by。",
        "删除前逐项核 `cleanup`：`strip` 只删托管块/hook 条目/keys/行，保留用户内容；"
        "`review` 先备份/迁移/确认无其他 agent 引用；`delete` 只对 `trellis-*`/hook 等 Trellis 专属文件，"
        "且确认无其他 agent 使用。",
        "卸载 Trellis：优先 `trellis uninstall --dry-run` 核对后执行（内容感知，保留用户字段）；"
        "`.dsh/DSH.md`/`.snow/SNOW.md` 若被其他 agent 使用，保留文件并只剥 Trellis 内容；"
        "`.gitattributes` 的 `.trellis/` 规则要手动清；不要整目录删除平台目录，只删 Trellis 条目。",
        "重跑 wf 命令：门禁会校验迁移记录与目标 spec；每次命中都会阻断，直到无残留且记录通过。",
    ]


def status_facts(root):
    return {"trellis": detect(root), "migration": migration_state(root),
            "checklist": checklist()}


def gate(ctx, command):
    """业务命令前置门禁；只读/诊断命令放行。返回结果 dict 或 None。"""
    if not command or command in ALLOWED_COMMANDS:
        return None
    state = detect(ctx.root)
    migration = migration_state(ctx.root)
    if not state["present"] and not (migration["available"] and not migration["ok"]):
        return None
    return codes.result(
        "WF_FLOW_CONFLICT",
        next_=("先按 facts.checklist 完成 spec 吸收并卸载 Trellis；"
               "每次命中都会阻断，直到无残留且迁移记录通过"),
        facts={
            "trellis": state,
            "migration": migration,
            "record": RECORD_REL,
            "checklist": checklist(),
        },
    )
