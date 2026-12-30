"""trellis.py — 目标项目的 Trellis 只读线索（不迁移、不清理、不阻断）。

`detect` 只读扫描 `.trellis/`、托管块、宿主配置/已知 hook 等可加载结构，返回
`{present, artifacts, clues, count}`。它只作为 `status` 的只读线索；不设硬门禁，
不迁移/清理/改写任何 Trellis 文件，也不阻断普通任务。迁移记录、吸收范围与迁移清单
已无运行时消费者，随本轮收口删除。
"""

from __future__ import annotations

import json
import os
import re

from .paths import join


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
DOC_FILES = (".dsh/DSH.md", ".snow/SNOW.md")
# 共享宿主配置：可能被其他 agent/工具使用，作为宿主面检测清单。
SHARED_STRIP_FILES = frozenset({
    "AGENTS.md", "CLAUDE.md", "CONTEXT.md", ".github/copilot-instructions.md",
    ".claude/settings.json", ".claude/settings.local.json", ".cursor/hooks.json",
    ".codex/hooks.json", ".trae/hooks.json", ".github/copilot/hooks.json",
    ".dsh/hooks.json", ".dsh/settings.json", ".codebuddy/settings.json",
    ".factory/settings.json", ".gemini/settings.json", ".qoder/settings.json",
    ".pi/settings.json", ".zcode/config.json", ".codex/config.toml",
    ".gitattributes", ".gitignore",
})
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
# 轻量检测的宿主配置文件（只读、有界）：来自共享宿主配置清单的 JSON 文件。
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
    r"^[ \t]*<!--[ \t]*TRELLIS:(?:COPILOT-GUIDANCE:)?(?:START|END)[ \t]*-->[ \t]*$",
    re.MULTILINE)

STALE_PATTERNS = (
    re.compile(r"\.trellis/"),
    re.compile(r"TRELLIS:[A-Z0-9-]*"),
    re.compile(r"\btrellis\s+(?:init|update|uninstall|upgrade|workflow|platforms|channel|mem)\b"),
    re.compile(r"\btrellis-(?:check|implement|research|continue|finish-work|start|before-dev|"
               r"brainstorm|break-loop|channel|meta|session-insight|spec-bootstrap|update-spec|"
               r"agent-[a-z-]+|workflow-state)\b"),
)

def _text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def _add(artifacts, path, kind):
    artifacts.append({"path": path, "kind": kind})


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
        hits.append(path)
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
                _add(clues, relative, "host-config")
            continue
        if not isinstance(data, dict):
            continue
        hits = []
        for key in JSON_SCAN_KEYS:
            if key in data:
                hits.extend(_json_trellis_hits(data[key], key))
        if hits:
            _add(artifacts, relative, "host-config")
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
                     "platform")


def _detect_base(root, artifacts, clues):
    """轻量检查：不遍历平台目录，日常命令只跑这一层。"""
    if os.path.exists(join(root, ".trellis")):
        _add(artifacts, ".trellis/", "data")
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
            # 共享宿主文档里的历史说明/旧命令示例：只进只读线索，不阻断业务。
            _add(clues, relative, "doc-mention")
    # 轻量只读线索面覆盖已知宿主配置的 hook 条目与已知 hook 文件内容。
    _detect_host_surface(root, artifacts, clues)


def _stale_hits(text):
    hits = []
    for pattern in STALE_PATTERNS:
        for match in pattern.finditer(text or ""):
            hits.append(match.group(0))
    return sorted(set(hits))


def detect(root):
    """返回目标项目的 Trellis 只读线索（轻量扫描，不阻断任何业务写）。"""
    artifacts = []
    clues = []
    try:
        _detect_base(root, artifacts, clues)
    except Exception as exc:      # noqa: BLE001 — 扫描异常只作线索，不抬成仓库级阻断
        _add(clues, ".", "scan-error")
    unique = _dedupe(artifacts)
    return {"present": bool(unique), "artifacts": unique, "clues": _dedupe(clues),
            "count": len(unique)}
