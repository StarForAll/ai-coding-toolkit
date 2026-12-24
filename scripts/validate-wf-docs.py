#!/usr/bin/env python3
"""Read-only consistency checks for wf product docs vs the CLI/help surface.

This is a build-time check, not a runtime gate. It catches the specific drift
classes that already happened: a docs-only default, a retired lock statement,
a stale report-arrival rule, a "must read" claim the mechanism no longer
enforces, required steps without an enforcement line, historical tombstone
narratives on shipped surfaces, and missing key assertions in the five
registered parallel/explicit-object copies.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ROOT / "docs/workflows/wf/payload"
WORKFLOWS = PAYLOAD / "workflows"
SKILLS = ROOT / "docs/workflows/wf/skills"
DESIGN = ROOT / "docs/workflows/wf-framework-design.md"


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _cli():
    sys.path.insert(0, str(PAYLOAD / "lib"))
    from wflib import cli  # noqa: PLC0415

    return cli


def _check_required_enforcement(problems: list[dict]) -> None:
    for path in sorted(WORKFLOWS.glob("*.md")):
        lines = _text(path).splitlines()
        current = None
        has_enforcement = False
        for line in lines + ["### __end__"]:
            if line.startswith("### "):
                if current and has_enforcement is False:
                    problems.append({
                        "file": _rel(path),
                        "line": current[0],
                        "reason": "required step has no enforcement line",
                        "step": current[1],
                    })
                current = None
                has_enforcement = False
                if "[required" in line:
                    current = (line, line.strip())
                continue
            if current and line.lstrip().startswith("- enforcement:"):
                has_enforcement = True


def _check_commands(problems: list[dict], cli) -> None:
    commands = set(cli.COMMANDS) | {
        "install", "upgrade", "repair", "uninstall", "self-upgrade", "self-uninstall",
    }
    for path in sorted(WORKFLOWS.glob("*.md")):
        for number, line in enumerate(_text(path).splitlines(), 1):
            if "wf " not in line:
                continue
            for name in re.findall(r"`wf ([a-z][a-z0-9-]*)", line):
                if name not in commands:
                    problems.append({
                        "file": _rel(path),
                        "line": number,
                        "reason": "doc names a command not registered in cli.COMMANDS",
                        "command": name,
                    })


def _check_known_drift(problems: list[dict]) -> None:
    shipped = list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md"))
    docs = shipped + [DESIGN]
    patterns = [
        ("task-abandon lock", re.compile(r"task-abandon[^\n]{0,40}提交在项目锁内")),
        ("review default two", re.compile(r"(默认要两份|缺省 2)")),
        ("report arrival verdict", re.compile(r"报告未到齐时不得产出 verdict")),
        ("spec must read", re.compile(r"命中规则必须先读全")),
        ("retired spec batch read", re.compile(r"分批读取全文")),
        ("retired spec unread", re.compile(r"facts\.spec\.unread|spec\.unread")),
        ("retired read receipt", re.compile(r"facts\.receipt|读取留痕|读取回执|spec-reads")),
        ("retired debug ruling", re.compile(r"debug-ruling")),
        ("retired bind command", re.compile(r"wf bind")),
        ("old review-notes path", re.compile(r"--review-notes[^\n]{0,60}先按任务目录")),
    ]
    # 只有作者侧设计稿保留历史否定句豁免；投放面文档不豁免“退役/不再/不写”行。
    authoring_exempt = ("已退役", "已移除", "没有 `bind` 命令", "不再", "不写")
    for path in docs:
        for number, line in enumerate(_text(path).splitlines(), 1):
            if path == DESIGN and any(token in line for token in authoring_exempt):
                continue
            for reason, pattern in patterns:
                if pattern.search(line):
                    problems.append({
                        "file": _rel(path),
                        "line": number,
                        "reason": reason,
                        "text": line.strip()[:240],
                    })


# 投放面历史墓碑机检（P4）：
# - 只扫投放面文本资产（workflows、skills、protocol/templates 文本）与 COMMAND_HELP；
#   作者侧文档（设计稿/机制稿/README/analysis）与 .py 代码注释不在扫描范围。
# - 不使用“退役/已删除/不读/不再/历史”等整行豁免；当前规则的“只接受/拒绝/不存在”
#   不匹配以下模式（“不再存在”是过去有、现在无，“不存在”是当前不存在）。
SHIPPED_TOMBSTONE_PATTERNS = (
    ("retired wording 退役", re.compile(r"退役")),
    ("deleted/removed mechanism wording 已删除/已移除",
     re.compile(r"已(?:彻底|整体)?(?:删除|移除)")),
    ("ceased-to-exist wording 不再存在", re.compile(r"不再存在")),
    ("legacy residue left unread wording",
     re.compile(r"旧[^\n，。]{0,20}(?:残留|遗留)[^\n，。]{0,24}(?:不读|不巡检|不迁移)")),
    ("old-guideline replacement note",
     re.compile(r"取代[\"“][^\n]{1,40}[\"”](?:旧)?指引")),
)

# 只服务于已退役机制的标识，投放面无需出现（当前规则用正面接受面/拒绝条件表达）。
SHIPPED_TOMBSTONE_TOKENS = (
    "writer.maintenance_results", "writer.json", "session-bindings", "维护写者",
    "代次", "confirm-executor", "wf enable", "`enable`", "enable 是", "写权",
    "commit_draft", "repo_rules", "debug-ruling", "debug_declaration",
    "准备记录", "读取侧车", "facts.receipt", "读取留痕", "读取回执", "spec-reads",
    "last-object",
)


def _iter_string_leaves(obj, prefix: str = ""):
    if isinstance(obj, dict):
        for key, value in obj.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            yield from _iter_string_leaves(value, child)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from _iter_string_leaves(value, f"{prefix}[{index}]")
    elif isinstance(obj, str):
        yield prefix, obj


def _tombstone_tokens_in(text: str) -> list[str]:
    found = [label for label, pattern in SHIPPED_TOMBSTONE_PATTERNS if pattern.search(text)]
    found.extend(token for token in SHIPPED_TOMBSTONE_TOKENS if token in text)
    return found


def _check_help_text(problems: list[dict], cli) -> None:
    """COMMAND_HELP 用户可见文案不得含历史墓碑或退役专属标识（无“已退役/不再接受”豁免）。"""
    for name, entry in cli.COMMAND_HELP.items():
        for field, text in _iter_string_leaves(entry):
            for token in _tombstone_tokens_in(text):
                problems.append({"file": "cli.py", "line": 0,
                                 "reason": "shipped tombstone in command help",
                                 "command": name, "field": field, "token": token,
                                 "text": text.strip()[:200]})


def _check_skill_authoring_paths(problems: list[dict]) -> None:
    """skill 是投放给目标项目的运行面：不得把 authoring 路径当操作指针。"""
    tokens = ("payload/", "docs/workflows/")
    for path in sorted(SKILLS.glob("*/SKILL.md")):
        for number, line in enumerate(_text(path).splitlines(), 1):
            if any(token in line for token in tokens):
                problems.append({
                    "file": _rel(path), "line": number,
                    "reason": "skill points at an authoring path",
                    "text": line.strip()[:240],
                })


def _check_thresholds_retired(problems: list[dict]) -> None:
    """thresholds.json 的 consumer 文本不得保留已退役语义（它是发行协议面）。"""
    path = PAYLOAD / "protocol/thresholds.json"
    try:
        data = json.loads(_text(path))
    except json.JSONDecodeError as exc:
        problems.append({"file": _rel(path), "line": 0, "reason": f"invalid JSON: {exc}"})
        return
    retired = ("解释器确认", "确认记录", "generation", "project_id", "绑定")
    for name, entry in (data.get("keys") or {}).items():
        text = json.dumps(entry or {}, ensure_ascii=False)
        for token in retired:
            if token in text:
                problems.append({"file": _rel(path), "line": 0,
                                 "reason": "threshold consumer keeps a retired concept",
                                 "key": name, "token": token})


RETIRED_RELEASE_PHRASES = ("definition prepare", "预览令牌", "终端令牌", "旧令牌",
                           # 2026-12-12（阶段 B，R3/R4）：人工调试声明链与材料身份整体退役。
                           "debug_declaration", "dedupe_refs",
                           "materials-manifest", "materials.identity", "materials_identity_state",
                           # R10（2026-12-12）：验证范围是权衡，不是"只跑自己的"这条绝对化表述。
                           "只跑自己的测试文件")


def _check_retired_release_terms(problems: list[dict]) -> None:
    """发行面/运行时文案不得回流退役命令与退役确认物。

    覆盖 `payload/protocol/*.json`、流程文档、skill、`wflib`、安装/维护脚本——这些是 AI 与人在
    被阻断时直接读到的文案（2026-12-11 实测：`WF_WIP_UNRESOLVED` 的 exits 仍写“终端令牌”，
    `codes.json` 仍写“旧令牌”）。只有作者侧 `.py` 代码行按行内“退役/legacy/历史”豁免；
    投放文档、skill 与协议 JSON 不接受这类整行豁免，历史只留在作者侧材料。
    """
    targets = list((PAYLOAD / "protocol").glob("*.json"))
    targets += list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md"))
    targets += list((PAYLOAD / "lib" / "wflib").glob("*.py"))
    targets += [PAYLOAD / "install.py"] + list((PAYLOAD / "bin").glob("*.py"))
    for path in sorted(set(targets)):
        for lineno, line in enumerate(_text(path).splitlines(), 1):
            if path.suffix == ".py" and any(
                    marker in line for marker in ("退役", "legacy", "历史")):
                continue
            for phrase in RETIRED_RELEASE_PHRASES:
                if phrase in line:
                    problems.append({"file": _rel(path), "line": lineno,
                                     "reason": "retired command/token wording in release surface",
                                     "token": phrase})


def _check_states(problems: list[dict], cli=None) -> None:
    path = PAYLOAD / "protocol/states.json"
    try:
        data = json.loads(_text(path))
    except json.JSONDecodeError as exc:
        problems.append({"file": _rel(path), "line": 0,
                         "reason": f"invalid JSON: {exc}"})
        return
    for transition in data.get("transitions") or []:
        for code in transition.get("fail_codes") or []:
            if code == "WF_IDENTITY_UNRESOLVED":
                problems.append({
                    "file": _rel(path),
                    "line": 0,
                    "reason": "retired identity code still listed as a transition failure",
                    "transition": transition.get("id"),
                })
    text = json.dumps(data, ensure_ascii=False)
    for token in ("activation", "last-object", "spec-reads", "project_id"):
        if token in text:
            problems.append({"file": _rel(path), "line": 0,
                             "reason": "retired concept in states table", "token": token})
    # 状态表里的 next 是用户第一条可见指引：它点名的子命令必须真的存在
    # （2026-12-11：`definition prepare` 退役后这里仍指它，新会话第一条建议就是死路）。
    if cli is not None:
        known = set(cli.SUBACTIONS.get("definition") or ())
        for match in re.finditer(r"`definition ([a-z][a-z-]*)`", text):
            if match.group(1) not in known:
                problems.append({
                    "file": _rel(path), "line": 0,
                    "reason": "states next names an unknown definition subcommand",
                    "subaction": match.group(1), "known": sorted(known)})



# 实现方案是作者侧实现记录，保留其历史记录豁免；投放面走 SHIPPED_* 严格规则。
RETIRED_WORKFLOW_EXEMPT = ("退役", "删除", "不读", "不改", "不存在", "历史", "旧", "没有", "拒绝",
                           "不设", "不取", "不再", "不需要", "不要", "不是", "已删除")


def _check_workflow_retired_terms(problems: list[dict]) -> None:
    """投放面文本资产不得出现历史墓碑叙述或已退役专属标识（不做墓碑词豁免）。"""
    paths = list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md"))
    paths += list((PAYLOAD / "protocol").glob("*.json"))
    template_root = PAYLOAD / "templates"
    if template_root.is_dir():
        paths += [p for p in template_root.rglob("*")
                  if p.is_file() and p.suffix in (".md", ".json")]
    for path in sorted(set(paths)):
        for lineno, line in enumerate(_text(path).splitlines(), start=1):
            for token in _tombstone_tokens_in(line):
                problems.append({"file": _rel(path), "line": lineno,
                                 "reason": "shipped tombstone in workflow/skill/asset",
                                 "token": token, "text": line.strip()[:200]})


IMPLEMENTATION = ROOT / "docs/workflows/wf-framework-implementation.md"
RETIRED_IMPLEMENTATION_EXACT = (
    ("protocol` 取 `wf-review-v1", "old review protocol is retired"),
    ("`read-scope`/`excluded-scope`/`axes`", "report excluded-scope is retired"),
    ("信封有 `host_id`", "envelope host_id is retired"),
    ("为每个槽位在暂存目录写", "per-slot request is retired"),
    ("正文的 `reviewer-id`", "reviewer-id body field is retired"),
)
RETIRED_IMPLEMENTATION_TERMS = (
    ("wflib/writer.py", "writer module is deleted"),
    ("writer 主记录", "writer main record is retired"),
    ("handover_for_me", "handover field is retired"),
    ("writer,handover_for_me", "status --short no longer returns writer fields"),
    ("writer 记录未被", "writer record no longer exists"),
    ("writer 整文件", "writer file no longer exists"),
)


def _check_implementation_retired_terms(problems: list[dict]) -> None:
    """The implementation record must not present deleted surfaces as implemented."""
    body = _text(IMPLEMENTATION)
    for token, reason in RETIRED_IMPLEMENTATION_EXACT:
        if token in body:
            problems.append({"file": _rel(IMPLEMENTATION), "line": None,
                             "reason": reason, "text": token})
    for lineno, line in enumerate(body.splitlines(), start=1):
        if any(marker in line for marker in RETIRED_WORKFLOW_EXEMPT):
            continue
        for token, reason in RETIRED_IMPLEMENTATION_TERMS:
            if token in line:
                problems.append({"file": _rel(IMPLEMENTATION), "line": lineno,
                                 "reason": reason, "text": line.strip()[:160]})


def _check_current_usage_invariants(problems: list[dict]) -> None:
    """Current docs must not retain known stale conditions/flags/version/binding wording."""
    readme = ROOT / "docs" / "workflows" / "wf" / "README.md"
    readme_text = _text(readme)
    version = None
    match = re.search(r"\|\s*目标版本\s*\|\s*`(\d+\.\d+\.\d+)`", readme_text)
    if not match:
        problems.append({"file": _rel(readme), "line": 0,
                         "reason": "README target version row is missing"})
    else:
        version = match.group(1)
        try:
            manifest_version = json.loads(_text(
                ROOT / "docs" / "workflows" / "wf-release" / "wf-release.json")).get("version")
        except (OSError, ValueError, AttributeError):
            manifest_version = None
        if manifest_version and version != str(manifest_version):
            problems.append({"file": _rel(readme), "line": 0,
                             "reason": "README target version differs from release manifest",
                             "readme_version": version, "manifest_version": manifest_version})
    if "当前 0.0.59" in readme_text:
        problems.append({"file": _rel(readme), "line": 0,
                         "reason": "README keeps the retired current version 0.0.59"})

    shipped = list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md")) + [readme]
    retired_flags = ("`--full`", "`--host-id`", "`--verify-capability`", "`--platform`")
    # README 属作者侧模块源说明，可提及人裁移除旗标；投放流程/skill 不豁免。
    author_exempt = ("退役", "已退役", "不再", "已删除", "不要按旧", "不接受", "没有")
    for path in shipped:
        for lineno, line in enumerate(_text(path).splitlines(), 1):
            if "四条件" in line:
                problems.append({"file": _rel(path), "line": lineno,
                                 "reason": "condition count drifted: repair_scope is three conditions",
                                 "text": line.strip()[:200]})
            if any(flag in line for flag in retired_flags):
                if path == readme and any(m in line for m in author_exempt):
                    continue
                problems.append({"file": _rel(path), "line": lineno,
                                 "reason": "retired flag still presented as current usage",
                                 "text": line.strip()[:200]})

    runtime_surface = list((PAYLOAD / "lib" / "wflib").glob("*.py"))
    runtime_surface += list((PAYLOAD / "bin").glob("*.py"))
    runtime_surface += list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md"))
    binding_phrases = ("session is not bound", "当前绑定对象", "看当前绑定",
                       "绑定内定位", "保存当前绑定")
    for path in sorted(set(runtime_surface)):
        for lineno, line in enumerate(_text(path).splitlines(), 1):
            exempt = path.suffix == ".py" and any(
                marker in line for marker in ("退役", "不再", "不读", "旧"))
            if not exempt and any(token in line for token in binding_phrases):
                problems.append({"file": _rel(path), "line": lineno,
                                 "reason": "retired session-binding wording still presented as current",
                                 "text": line.strip()[:200]})


# P5：五处并行/显式对象口径副本的正向一致性（design §0.1 已登记例外）。
# 完整论述只在 wf-continue「工作习惯」；其余四处为一句判断 + 指针。
# 按语义关键断言检查（不要求整段逐字相同），规范化空白、markdown 强调符/反引号与弯引号。
PARALLEL_COPY_ASSERTIONS = (
    ("explicit_object", "对象由显式 --task/--run 给出",
     (re.compile(r"显式--task/--run|显式--task.{0,30}--run"),)),
    ("no_default_object", "不设默认对象/不共享默认指针",
     (re.compile(r"不设默认对象|不设默认指针|不共享默认指针|不补默认对象"),)),
    ("parallel_distinct_objects", "多会话并行各带各的对象 id",
     (re.compile(r"(?:多会话|多聊天)并行.{0,30}各带各的|不同聊天各带各的|各会话带各自的"),)),
    ("same_object_multi_session", "同一对象可由多个会话/聊天接续处理",
     (re.compile(r"同一对象.{0,8}多个(?:会话|聊天)"),)),
    ("layered_locks", "对象级锁串行化、不同对象并行、.wf-lock 维护/跨对象排他",
     (re.compile(r"对象级锁串行化"), re.compile(r"不同对象可并行"),
      re.compile(r"\.wf-lock.{0,10}排他"))),
)

PARALLEL_POINTER_PATTERN = re.compile(r"wf-continue.{0,15}工作习惯")
PARALLEL_OWNER_SECTION_PATTERN = re.compile(r"##工作习惯")


def _normalize_parallel_text(text: str) -> str:
    text = re.sub(r"\s+", "", text).replace("*", "").replace("`", "")
    for curly, straight in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'")):
        text = text.replace(curly, straight)
    return text.replace('"', "").replace("'", "")


def parallel_copy_specs() -> list[tuple[str, Path, bool]]:
    """按调用时 WORKFLOWS/SKILLS 解析五处路径（便于临时目录注入测试）。"""
    return [
        ("session-flow", WORKFLOWS / "session-flow.md", False),
        ("wf-continue", SKILLS / "wf-continue/SKILL.md", True),
        ("wf-start", SKILLS / "wf-start/SKILL.md", False),
        ("wf-finish", SKILLS / "wf-finish/SKILL.md", False),
        ("quick-reference", WORKFLOWS / "quick-reference.md", False),
    ]


def _parallel_region(name: str, text: str) -> str:
    """取出各副本承载并行摘要的段落/小节，避免全文别处的偶发同词掩盖摘要缺失。"""
    if name in ("wf-continue", "wf-start", "wf-finish"):
        match = re.search(r"(?ms)^## [^\n]*工作习惯[^\n]*\n(.*?)(?=^## |\Z)", text)
        return match.group(1) if match else ""
    if name == "session-flow":
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if re.match(r"^\d+\.\s+\*\*并行", line):
                block = [line]
                for cont in lines[index + 1:]:
                    if not cont.strip() or not cont.startswith(" "):
                        break
                    block.append(cont)
                return "\n".join(block)
        return ""
    # quick-reference：首张开头的时刻表之前的摘要区
    return re.split(r"(?m)^\|", text, maxsplit=1)[0]


def _check_parallel_copies(problems: list[dict]) -> None:
    for name, path, is_owner in parallel_copy_specs():
        text = _text(path)
        norm = _normalize_parallel_text(_parallel_region(name, text))
        for aid, label, patterns in PARALLEL_COPY_ASSERTIONS:
            if not norm or any(not pattern.search(norm) for pattern in patterns):
                problems.append({
                    "file": _rel(path), "line": 0,
                    "reason": "parallel copy missing key assertion",
                    "copy": name, "assertion": aid, "text": label,
                })
        if is_owner:
            if not PARALLEL_OWNER_SECTION_PATTERN.search(
                    _normalize_parallel_text(text)):
                problems.append({
                    "file": _rel(path), "line": 0,
                    "reason": "parallel copy missing owner section",
                    "copy": name, "assertion": "owner_section",
                    "text": "wf-continue 工作习惯完整论述定义节（## 工作习惯）",
                })
        elif not PARALLEL_POINTER_PATTERN.search(norm):
            problems.append({
                "file": _rel(path), "line": 0,
                "reason": "parallel copy missing owner pointer",
                "copy": name, "assertion": "owner_pointer",
                "text": "完整论述指针指向 wf-continue「工作习惯」",
            })


def run() -> dict:
    problems: list[dict] = []
    cli = _cli()
    _check_required_enforcement(problems)
    _check_commands(problems, cli)
    _check_known_drift(problems)
    _check_help_text(problems, cli)
    _check_states(problems, cli)
    _check_retired_release_terms(problems)
    _check_skill_authoring_paths(problems)
    _check_thresholds_retired(problems)
    _check_workflow_retired_terms(problems)
    _check_implementation_retired_terms(problems)
    _check_current_usage_invariants(problems)
    _check_parallel_copies(problems)
    return {"ok": not problems, "problems": problems,
            "checked": {
                "workflows": len(list(WORKFLOWS.glob("*.md"))),
                "skills": len(list(SKILLS.glob("*/SKILL.md"))),
                "commands": len(cli.COMMANDS),
                "parallel_copies": len(parallel_copy_specs()),
                "parallel_key_assertions": len(PARALLEL_COPY_ASSERTIONS) + 1,
                "tombstone_token_rules": len(SHIPPED_TOMBSTONE_TOKENS),
                "tombstone_pattern_rules": len(SHIPPED_TOMBSTONE_PATTERNS),
            }}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result["ok"]:
            print("OK: wf docs consistent with CLI/help surface")
        else:
            print(f"FAIL: {len(result['problems'])} problem(s)")
            for item in result["problems"]:
                print(f"- {item.get('file')}:{item.get('line')} {item.get('reason')}"
                      f" {item.get('text') or item.get('step') or item.get('command') or ''}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
