"""trellis.py — 目标项目 Trellis 迁移的一次性验收与活跃集成门禁（设计稿 §3、机制稿 §2.1）。

2026-12-09 收敛：Trellis 迁移是**切换项目时的一次性操作**，不是每次写入的长期前置。
2026-12-17（D4 B）：日常运行期只做最小冲突判断（`.trellis/` 是否存在）；
完整阻断面检测只在安装、升级与 `status --deep` 的一次性维护面执行。

- 完整检测阻断会实际加载/执行 Trellis 的结构面：`.trellis/`（未迁移的资料）、
  指令文件里的 `TRELLIS:` 托管块、平台集成目录中的 `trellis-*`/已知 hook 文件、
  host hook 配置里的 Trellis 条目、`.dsh/DSH.md`/`.snow/SNOW.md` 的 Trellis 内容。
- 只读/诊断命令与 `--draft`/`--preview` 调用一律放行；`install` 允许投放 `.wf/`
  资产并打印迁移线索；`repair`/`uninstall` 放行；`status` 只读报告。
  `upgrade` 不设 Trellis 专用前置（迁移验收属于项目切换那次操作）。
- 迁移记录 `.wf/install/trellis-migration.json` 只在 `.trellis/spec/**/*.md`
  仍存在（证据窗口）时校验并逐条报告缺项；源资料删除后记录只留作历史，不再重验。
- 迁移窗口内另提供只读 `absorption` facts（研究记录、workspace journal、jsonl 上下文
  清单、未完成任务）：只报位置与数量，蒸馏/采纳由 AI/人判断；未做完的 Trellis 任务
  直接忽略（不迁移、不重建、不新建 Trellis 任务），其 research 不计入可吸收来源。
- 不加载的残留（`.gitattributes`/`.gitignore` 的 `.trellis` 行、`.codex/config.toml`
  的注释/键、`trellis.json`/`.trellisrc`、扫描异常）只作一次性盘点线索，不阻断业务写。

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
TASKS_ROOT = ".trellis/tasks"
WORKSPACE_ROOT = ".trellis/workspace"
SHARED_RESEARCH = ("research", "_research")
ABSORB_SAMPLE_LIMIT = 12
ABSORB_LIST_LIMIT = 20

# 平台集成目录。只扫会加载 skill/agent/command/hook 的根；`.github` 只取
# `.github/copilot`（`.github/workflows` 等用户 CI 不属于 Trellis 集成面，
# 同名 `trellis-*` 文件不应被误判）。
PLATFORM_ROOTS = (
    ".agent", ".agents", ".claude", ".codebuddy", ".codex", ".cursor",
    ".devin", ".dsh", ".factory", ".gemini", ".github/copilot", ".grok",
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
# 配置串里只认 Trellis 专属 hook 名；`session-start.*` 是通用名，仅内容命中才算。
TRELLIS_HOOK_MARKERS = tuple(name for name in HOOK_BASENAMES
                             if not name.startswith("session-start"))
# 轻量检测的宿主配置文件（只读、有界）：来自共享 strip 清单里的 JSON 宿主配置。
# `.codex/config.toml` 不定义 hook，仍只作盘点线索（与深度扫描同口径）。
HOST_CONFIG_FILES = tuple(sorted(path for path in SHARED_STRIP_FILES
                                 if path.endswith(".json")))

# 只认 Trellis 工件标记，不认裸 `trellis`：`trellis-library/` 是项目资产名，
# 迁移后的 wf spec 合法引用它，不能被当成过时内容。
TRELLIS_COMPONENT_RE = re.compile(r"(^|[/\\])trellis([/\\]|$)")
TRELLIS_CONTENT_RE = re.compile(r"\btrellis-(?!library\b)[a-z0-9][a-z0-9-]*")
# 托管块只认 Trellis 实际写入的 HTML 注释标记；AGENTS.md 等文件里一句
# “我们删掉了 TRELLIS:START”之类的历史说明不构成仍在加载的指令。
TRELLIS_BLOCK_RE = re.compile(
    r"^\s*<!--\s*TRELLIS:(?:COPILOT-GUIDANCE:)?(?:START|END)\s*-->\s*$",
    re.MULTILINE)

STALE_PATTERNS = (
    re.compile(r"\.trellis/"),
    re.compile(r"TRELLIS:[A-Z0-9-]*"),
    re.compile(r"\btrellis\s+(?:init|update|uninstall|upgrade|workflow|platforms|channel|mem)\b"),
    re.compile(r"\btrellis-(?:check|implement|research|continue|finish-work|start|before-dev|"
               r"brainstorm|break-loop|channel|meta|session-insight|spec-bootstrap|update-spec|"
               r"agent-[a-z-]+|workflow-state)\b"),
)

# 只读/诊断/退出命令：Trellis 迁移期间仍可用。`spec` 用于吸收后的正文读取与校验；
# `status` 用于看事实；`repair`/`uninstall` 在引导层直接转交，不经过本门禁。
# 任何带 `--draft`/`--preview` 的调用同样只读（草稿文件不是业务进度）。
ALLOWED_COMMANDS = frozenset({
    "status", "ready", "inspect", "gate", "review-status", "spec",
    "help", "version", "lint", "project",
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


def _scan_platform_root(root, relative, artifacts, clues):
    """扫描一个平台集成根：可加载/执行的工件进 artifacts，解析异常只进 clues。"""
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
            if _is_trellis_name(name):
                _add(artifacts, rel, "platform", "file")
                continue
            if name in HOOK_BASENAMES:
                # 通用 hook 文件名本身不足以证明 Trellis 仍在运行：内容没有
                # Trellis 引用时按用户自己的 hook 处理，不阻断也不打扰。
                text = _text(absolute)
                if text and _mentions_trellis_text(text):
                    _add(artifacts, rel, "platform", "hook")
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
                    # 解析不了的宿主配置不构成“Trellis 仍在加载”的证据：只作盘点线索。
                    if text is None:
                        text = _text(absolute)
                    if text and _mentions_trellis_text(text):
                        _add(clues, rel, "host-config", "unparsed")
                    continue
                if not isinstance(data, dict):
                    # 顶层 null/数组/标量没有 hook/plugin 条目可查，不再触发仓库级检测错误。
                    continue
                hits = []
                for key in JSON_SCAN_KEYS:
                    if key in data:
                        hits.extend(_json_trellis_hits(data[key], key))
                if hits:
                    _add(artifacts, rel, "host-config", hits[:10])


def _mentions_trellis_text(text):
    """文本里是否有 Trellis 工件线索；`trellis-library` 是项目资产名，不按工件处理。"""
    if not isinstance(text, str):
        return False
    if "Trellis" in text:
        return True
    if TRELLIS_COMPONENT_RE.search(text):
        return True
    if TRELLIS_CONTENT_RE.search(text):
        return True
    if _stale_hits(text):
        return True
    return any(name in text for name in TRELLIS_HOOK_MARKERS)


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


def _stale_lines(text):
    """`.gitattributes`/`.gitignore` 里的 Trellis 行；只作线索，不区分具体写法。"""
    hits = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped and (".trellis" in stripped.lower() or _stale_hits(stripped)):
            hits.append(stripped[:200])
    return hits


def _dedupe(items):
    seen = set()
    unique = []
    for item in sorted(items, key=lambda entry: (entry["path"], entry["kind"])):
        key = (item["path"], item["kind"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _detect_host_surface(root, artifacts, clues):
    """轻量宿主面：已知配置文件的 hook 条目 + 已知 hook 文件名（有界，不遍历平台树）。

    只把**可加载的 hook/plugin 引用**算作仍在运行的 Trellis；历史注释、文档提及、
    解析不了的配置只进 clues。文件名本身是通用名（`session-start.*`），因此必须看内容。
    """
    for relative in HOST_CONFIG_FILES:
        absolute = join(root, relative)
        if not os.path.isfile(absolute):
            continue
        try:
            with open(absolute, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            text = _text(absolute)
            if text and _mentions_trellis_text(text):
                _add(clues, relative, "host-config", "unparsed")
            continue
        if not isinstance(data, dict):
            continue
        hits = []
        for key in JSON_SCAN_KEYS:
            if key in data:
                hits.extend(_json_trellis_hits(data[key], key))
        if hits:
            _add(artifacts, relative, "host-config", hits[:10])
    for platform in PLATFORM_ROOTS:
        hooks_dir = join(root, f"{platform}/hooks")
        if not os.path.isdir(hooks_dir):
            continue
        for name in HOOK_BASENAMES:
            absolute = os.path.join(hooks_dir, name)
            if not os.path.isfile(absolute):
                continue
            text = _text(absolute)
            if text and _mentions_trellis_text(text):
                _add(artifacts, os.path.relpath(absolute, str(root)).replace(os.sep, "/"),
                     "platform", "hook")


def _detect_base(root, artifacts, clues):
    """轻量检查：不遍历平台目录，日常命令只跑这一层。"""
    if os.path.exists(join(root, ".trellis")):
        _add(artifacts, ".trellis/", "data",
             "directory" if os.path.isdir(join(root, ".trellis")) else "file")
    for name in INSTRUCTION_FILES:
        text = _text(join(root, name))
        if text and TRELLIS_BLOCK_RE.search(text):
            _add(artifacts, name, "managed-block")
    text = _text(join(root, COPILOT_FILE))
    if text and TRELLIS_BLOCK_RE.search(text):
        _add(artifacts, COPILOT_FILE, "managed-block")
    for relative in DOC_FILES:
        text = _text(join(root, relative))
        if not text:
            continue
        if TRELLIS_BLOCK_RE.search(text):
            _add(artifacts, relative, "managed-block")
        elif _mentions_trellis_text(text):
            # 共享宿主文档里的历史说明/旧命令示例：进盘点线索；是否仍在生效
            # 由迁移当次的 AI/人判断，不由日常门禁按字样猜。
            _add(clues, relative, "doc-mention")
    # 2026-12-11：`.trellis/` 被删但宿主 hook 仍在加载时必须继续阻断：
    # 轻量面覆盖已知宿主配置的 hook 条目与已知 hook 文件内容。
    _detect_host_surface(root, artifacts, clues)


def _detect_deep(root, artifacts, clues):
    """迁移期盘点：平台集成目录、host 配置、Git 行等；窗口关闭后日常不再调用。"""
    for name in ROOT_FILES:
        if os.path.exists(join(root, name)):
            _add(clues, name, "root-file")
    for relative in PLATFORM_ROOTS:
        try:
            _scan_platform_root(root, relative, artifacts, clues)
        except Exception as exc:      # noqa: BLE001 — 单个平台根不可读不拖垮其余根
            _add(clues, relative, "scan-error", str(exc)[:300])
    text = _text(join(root, CODEX_CONFIG))
    if text and _mentions_trellis_text(text):
        # `.codex/config.toml` 不定义 hook，只可能是模板注释/fallback 键；作盘点线索。
        _add(clues, CODEX_CONFIG, "config")
    text = _text(join(root, GITATTRIBUTES))
    if text:
        lines = _stale_lines(text)
        if lines:
            _add(clues, GITATTRIBUTES, "gitattributes", lines[0])
    text = _text(join(root, GITIGNORE))
    if text:
        lines = _stale_lines(text)
        if lines:
            _add(clues, GITIGNORE, "gitignore", lines[0])


def detect(root, deep=None):
    """返回目标项目里**会阻断业务写**的 Trellis 集成面与一次性盘点线索。

    `deep=None` 时按当前状态自动选择：`.trellis/` 或轻量阻断面存在（迁移窗口
    仍开）才遍历平台目录；迁移窗口关闭后的日常命令只跑轻量检查，不再扫平台
    残留。需要完整盘点（安装预览/迁移诊断）时显式传 `deep=True`。
    """
    artifacts = []
    clues = []
    try:
        _detect_base(root, artifacts, clues)
        if deep is None:
            deep = bool(artifacts) or os.path.exists(join(root, ".trellis"))
        if deep:
            _detect_deep(root, artifacts, clues)
    except Exception as exc:      # noqa: BLE001 — 扫描异常只作线索，不把无关文件抬成仓库级阻断
        _add(clues, ".", "scan-error", str(exc)[:300])
    unique = _dedupe(artifacts)
    return {"present": bool(unique), "artifacts": unique, "clues": _dedupe(clues),
            "count": len(unique), "deep": bool(deep)}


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
    """校验一个 migrated 目标是否是“wf 能正常读取”的规则文件。

    只核迁移当时可判定的事实（位置、可解析、可路由、paths 非空、无占位符与
    Trellis 过时标记）；规则的 status/verified_at/counterexample 由 wf 自己的
    spec-update/Check 维护，不在每次迁移复查里重新立法。
    """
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
            try:
                digest = records.file_digest(absolute)
            except OSError:
                digest = None      # 扫描瞬间消失/不可读：保留清单项，不中断整个迁移核对
            found.append({"path": relative, "digest": digest})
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
                try:
                    target_cache[target] = _target_problems(root, target)
                except Exception as exc:      # noqa: BLE001 — 目标读不了只报该项，不中断整张记录
                    target_cache[target] = [f"target unreadable: {exc}"]
            problems.extend(f"{source}: {item}" for item in target_cache[target])
        if not _non_empty(entry.get("stale_removed")):
            problems.append(f"{source}: migrated requires stale_removed")
        if not _non_empty(entry.get("evidence")):
            problems.append(f"{source}: migrated requires evidence")
    return problems


def migration_state(root):
    """校验迁移记录与目标 spec；返回可序列化事实，不抛异常。

    `phase=open` 只在 `.trellis/spec` 仍有源资料时出现；那时记录缺项会逐条报告，
    供 AI 在删除旧资料前补齐。源资料删除后 `phase=closed`、`ok=true`，记录只作历史，
    不再参与任何判定，也不再因目标规则后来改名/合并/停用而阻断无关业务。
    `acceptance_evidence` 只在 `phase=open` 且记录通过时为 true；窗口关闭后的
    `ok=true` 只表示不再校验，不能当作“迁移已验收”的证据。
    """
    record_exists = os.path.isfile(join(root, RECORD_REL))
    try:
        actual = _actual_sources(root)
    except Exception as exc:      # noqa: BLE001 — 证据窗口内扫描失败按 fail-closed 报告
        return {"record": RECORD_REL, "available": record_exists,
                "source_root": SOURCE_ROOT, "phase": "open",
                "sources": 0, "migrated": 0, "dropped": 0,
                "missing": [], "obsolete_sources": [],
                "problems": [f"migration source scan failed: {exc}"], "ok": False,
                "acceptance_evidence": False}
    facts = {"record": RECORD_REL, "available": record_exists,
             "source_root": SOURCE_ROOT,
             "phase": "open" if actual else "closed",
             "sources": 0, "migrated": 0, "dropped": 0,
             "missing": [], "obsolete_sources": [], "problems": [], "ok": True,
             "acceptance_evidence": False}
    if not actual:
        # 窗口已关闭：ok=true 只表示“不再校验”，不是验收通过；验收证据只看
        # 源资料仍在时的 open + ok。
        return facts
    if not record_exists:
        facts["ok"] = False
        facts["problems"] = ["migration record missing"]
        facts["missing"] = [item["path"] for item in actual]
        return facts
    record = _migration_record(root)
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
    actual_map = {item["path"]: item["digest"] for item in actual}
    missing = sorted(set(actual_map) - set(sources))
    extra = sorted(set(sources) - set(actual_map))
    if missing:
        facts["missing"] = sorted(set(facts["missing"]) | set(missing))
        problems.append("sources inventory missing actual files: " + ", ".join(missing[:5]))
    if extra:
        # 已处置的源文件被先行删除是迁移的正常中间态：记录仍保留它的去向，
        # 不因清单比当前目录多就阻断；真正要核的是当前文件是否都有 disposition。
        facts["obsolete_sources"] = extra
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
        facts["missing"] = sorted(set(facts["missing"]) | set(missing_entries))
        problems.append("sources without disposition: " + ", ".join(missing_entries[:5]))
    target_cache = {}
    for source, entry in by_source.items():
        problems.extend(_entry_problems(entry, source, root, target_cache))
    facts["sources"] = len(sources)
    facts["problems"] = problems
    facts["ok"] = not problems
    facts["acceptance_evidence"] = bool(facts["ok"] and facts["phase"] == "open")
    return facts


def _relative(root, path):
    return os.path.relpath(path, str(root)).replace(os.sep, "/")


def _walk_files(directory):
    for current, dirs, files in os.walk(directory):
        dirs.sort()
        for name in sorted(files):
            yield os.path.join(current, name)


def _collect_markdown(directory, markdown):
    for absolute in _walk_files(directory):
        if absolute.endswith(".md"):
            markdown.append(absolute)


def _count_jsonl(directory):
    return sum(1 for absolute in _walk_files(directory) if absolute.endswith(".jsonl"))


def _task_status(directory):
    """读取 Trellis 任务的 `status`；缺失/不可解析返回 None（按未完成处理）。"""
    try:
        with open(join(directory, "task.json"), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    status = data.get("status")
    return status if isinstance(status, str) else None


def _workspace_files(root, limit=ABSORB_LIST_LIMIT):
    directory = join(root, WORKSPACE_ROOT)
    if not os.path.isdir(directory):
        return [], []
    paths = [absolute for absolute in _walk_files(directory)
             if absolute.endswith(".md")]
    journals = []
    for absolute in paths[:limit]:
        try:
            with open(absolute, "r", encoding="utf-8", errors="replace") as handle:
                lines = sum(1 for _ in handle)
        except OSError:
            lines = None
        journals.append({"path": _relative(root, absolute), "lines": lines})
    return paths, journals


def absorption_facts(root):
    """列出迁移窗口内可承接的 Trellis 资料来源；只报事实，不判断有效性。

    - 可吸收：共享 `tasks/research`/`tasks/_research`、已归档任务
      （`tasks/archive/**/research`）与 `task.json status=completed` 的未归档任务的 `.md`；
    - 只报数量、不吸收：`tasks/**` 下的 `.jsonl`（Trellis sub-agent 上下文清单）；
    - 忽略：`task.json status != completed`（含缺失/不可解析）的任务及其 research；
    - workspace：`.md` 文件与行数（journal 为主），供 AI/人翻阅，不整册搬运。
    """
    facts = {
        "research": {"roots": [f"{TASKS_ROOT}/research/", f"{TASKS_ROOT}/_research/",
                               f"{TASKS_ROOT}/archive/**/research/"],
                     "files": 0, "sample": [], "truncated": False},
        "workspace": {"root": f"{WORKSPACE_ROOT}/", "files": 0,
                      "sample": [], "truncated": False},
        "context_lists": {"files": 0, "absorb": False,
                          "note": "Trellis sub-agent context lists; wf has no counterpart"},
        "unfinished_tasks": {"count": 0, "names": [], "research_files": 0,
                             "ignored": True,
                             "note": "未做完的 Trellis 任务直接忽略（status 缺失/不可解析"
                                     "按未完成）：不补做、不迁移、不重建、不新建 Trellis 任务"},
        "problems": [],
    }
    try:
        tasks = join(root, TASKS_ROOT)
        if os.path.isdir(tasks):
            markdown, ignored_markdown = [], []
            for name in SHARED_RESEARCH:
                directory = join(tasks, name)
                if os.path.isdir(directory):
                    _collect_markdown(directory, markdown)
            archive = join(tasks, "archive")
            if os.path.isdir(archive):
                for current, dirs, _files in os.walk(archive):
                    dirs.sort()
                    if os.path.basename(current) != "research":
                        continue
                    _collect_markdown(current, markdown)
                    dirs[:] = []      # 已递归收集，避免嵌套 research 重复计数
            for name in sorted(os.listdir(tasks)):
                directory = join(tasks, name)
                if not os.path.isdir(directory):
                    continue
                if name in ("archive",) + SHARED_RESEARCH or name.startswith("."):
                    continue
                research = join(directory, "research")
                if _task_status(directory) == "completed":
                    if os.path.isdir(research):
                        _collect_markdown(research, markdown)
                    continue
                facts["unfinished_tasks"]["names"].append(f"{TASKS_ROOT}/{name}")
                if os.path.isdir(research):
                    _collect_markdown(research, ignored_markdown)
            sample = [_relative(root, path) for path in markdown]
            facts["research"]["files"] = len(sample)
            facts["research"]["sample"] = sample[:ABSORB_SAMPLE_LIMIT]
            facts["research"]["truncated"] = len(sample) > ABSORB_SAMPLE_LIMIT
            facts["context_lists"]["files"] = _count_jsonl(tasks)
            facts["unfinished_tasks"]["count"] = len(facts["unfinished_tasks"]["names"])
            facts["unfinished_tasks"]["research_files"] = len(ignored_markdown)
        workspace, sample = _workspace_files(root)
        facts["workspace"]["files"] = len(workspace)
        facts["workspace"]["sample"] = sample
        facts["workspace"]["truncated"] = len(workspace) > ABSORB_LIST_LIMIT
    except OSError as exc:
        facts["problems"].append(f"absorption scan failed: {exc}")
    return facts


def checklist():
    """迁移期的一次性清单；源资料删除后不再要求复核。"""
    return [
        "先盘点再删除：运行 `status`（非 `--short`）看 `facts.absorption`"
        "（research/workspace/jsonl/未完成任务）与 `facts.trellis.migration`（spec 清单）——"
        "`.trellis/spec/**/*.md`（规则）、已完成任务（`tasks/archive/**` 或 `task.json` 的 "
        "`status=completed`）与共享 research 目录（`tasks/research/**`、`tasks/_research/**`）"
        "中的研究记录（路径形如 `tasks/**/research/**`）、`.trellis/workspace/**`（开发者 journal）。"
        "**未做完的 Trellis 任务直接忽略**（`status` 缺失/不可解析按未完成处理）："
        "不补做、不迁移、不重建、不新建 Trellis 任务，也不写成迁移缺项；其 research 不计入"
        "可吸收来源。任务目录下的 jsonl（如 `implement/check/debug.jsonl`）是 Trellis 的 "
        "sub-agent 上下文清单，wf 无对应物，不吸收。",
        "吸收 spec：在 `.trellis/spec/**/*.md` 仍在时逐条盘点，写 `.wf/spec/*.md`"
        "（模板 `.wf/templates/spec/rule.md`）；正文写「约定/为什么/正例/反例」，"
        "并删掉 Trellis 与过时内容（`.trellis/`、`TRELLIS:`、`trellis-*` 命令、旧流程/旧路径），"
        "保留项目资产名（如 `trellis-library/`）。",
        "顺带吸收经验（判断，不是文件搬运）：research 里仍有效的调查结论（技术事实、方案对比）"
        "蒸馏进 `.wf/spec/` 规则；暂无落点或属于后续任务的，留给新任务 Plan 期调查。"
        "journal 是自由文本线索，翻阅仍有效的项目约定/踩坑教训，写成 `.wf/spec/` 规则或并入"
        "`.wf/baseline.md`，不整册搬运。拿不准的先对照当前代码/基线核验，不把过期经验当事实。",
        f"写 `{RECORD_REL}`：`sources` 覆盖全部 `.trellis/spec/**/*.md`；每条 migrated/dropped + "
        "reason；migrated 另带 target、reviewed_at、by、stale_removed、evidence；dropped 带 "
        "reviewed_at、by。写完后用 `status` 核 `facts.trellis.migration.acceptance_evidence=true`；"
        "源资料删除后该值必为 false（窗口关闭不等于验收通过）。研究记录/journal 不要求逐文件登记"
        "（蒸馏是判断，落点可能是后续 Plan），但吸收结果应已在 spec/baseline 可见。",
        "删除前逐项核 `cleanup`：`strip` 只删托管块/hook 条目/keys/行，保留用户内容；"
        "`review` 先备份/迁移/确认无其他 agent 引用；`delete` 只对 `trellis-*`/hook 等 Trellis 专属文件，"
        "且确认无其他 agent 使用。`.gitattributes`/`.gitignore` 的 `.trellis` 行与 `.codex/config.toml`"
        " 的注释/键属一次性盘点线索，不阻断业务写。",
        "卸载 Trellis：优先 `trellis uninstall --dry-run` 核对后执行（内容感知，保留用户字段）；"
        "`.dsh/DSH.md`/`.snow/SNOW.md` 若被其他 agent 使用，保留文件并只剥 Trellis 内容；"
        "不要整目录删除平台目录，只删 Trellis 条目。",
        "验收：源资料仍在时先用 `status` 核 `migration.acceptance_evidence=true`；清理后用 "
        "`status --deep` 核 `trellis.present=false`，并检查 `clues` 中 DSH/SNOW、平台残留与 "
        "`.gitattributes`/`.gitignore`/config 项是否只是历史/惰性残留。日常 `status` 只跑轻量结果，"
        "这次深度确认覆盖平台与宿主配置；迁移记录留作历史，不参与后续命令。",
    ]


def status_facts(root, deep=None, absorption=None):
    """Trellis 迁移的只读事实；`absorption=False` 时省略来源清单（`status --short`）。"""
    state = detect(root, deep=deep)
    migration = migration_state(root)
    facts = {"trellis": state, "migration": migration}
    if state["present"] or migration["phase"] == "open":
        if absorption is not False:
            facts["absorption"] = absorption_facts(root)
        facts["checklist"] = checklist()
    return facts


def minimal_gate(root, command, read_only=False):
    """日常运行期最小冲突判断：只看 `.trellis/` 是否存在，不做迁移扫描。

    完整迁移检测（平台集成、托管块、迁移记录、absorption）只在安装/升级与
    `status --deep` 的一次性维护面执行（D4 B 人裁 2026-12-17）。
    """
    if read_only or not command or command in ALLOWED_COMMANDS:
        return None
    if not os.path.exists(join(root, ".trellis")):
        return None
    return codes.result(
        "WF_FLOW_CONFLICT",
        next_="Trellis 残留存在：在一次性维护中完成迁移/卸载（status --deep / install / upgrade）后重跑；日常运行期不做完整迁移扫描",
        facts={"trellis": {"present": True}, "minimal": True, "record": RECORD_REL},
    )


def gate(ctx, command, read_only=False):
    """完整业务写门禁（安装/升级/`status --deep` 与一次性维护核对用）。

    日常运行期由 `minimal_gate` 只判断 `.trellis/` 是否存在，不调用本函数。
    只读/诊断/入口声明的草稿/预览分支放行。

    `read_only` 由 `cli` 按命令的布尔旗标注册表判定（`--draft`/`--preview`/
    `--*-draft` 被取值旗标吃掉时不算），本模块不复制第二份旗标清单。
    """
    if read_only:
        return None
    if not command or command in ALLOWED_COMMANDS:
        return None
    state = detect(ctx.root)
    if not state["present"]:
        return None
    migration = migration_state(ctx.root)
    if migration["phase"] == "open" and not migration["ok"]:
        next_ = ("先按 facts.checklist 吸收 spec/研究记录/经验（jsonl 不吸收；未做完的 "
                 "Trellis 任务忽略，不新建 Trellis 任务），补齐迁移记录（sources/去向/"
                 "目标可读），再卸载 Trellis；业务写阻断到 `.trellis/` 与仍在加载 "
                 "Trellis 的集成清除")
    else:
        next_ = ("按 facts.checklist 完成 Trellis 迁移与卸载（吸收 spec/研究记录/经验；"
                 "未做完的 Trellis 任务忽略，不新建 Trellis 任务）；业务写阻断到 "
                 "`.trellis/` 与仍在加载 Trellis 的集成清除")
    return codes.result(
        "WF_FLOW_CONFLICT",
        next_=next_,
        facts={
            "trellis": state,
            "migration": migration,
            "record": RECORD_REL,
            "checklist": checklist(),
        },
    )
