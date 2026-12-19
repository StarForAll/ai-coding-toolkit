#!/usr/bin/env python3
"""Read-only consistency checks for wf product docs vs the CLI/help surface.

This is a build-time check, not a runtime gate. It catches the specific drift
classes that already happened: a docs-only default, a retired lock statement,
a stale report-arrival rule, a "must read" claim the mechanism no longer
enforces, and required steps without an enforcement line.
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
    docs = list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md")) + [DESIGN]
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
    for path in docs:
        for number, line in enumerate(_text(path).splitlines(), 1):
            if any(token in line for token in ("已退役", "已移除", "没有 `bind` 命令", "不再", "不写")):
                continue
            for reason, pattern in patterns:
                if pattern.search(line):
                    problems.append({
                        "file": _rel(path),
                        "line": number,
                        "reason": reason,
                        "text": line.strip()[:240],
                    })


def _check_help_text(problems: list[dict], cli) -> None:
    retired = [
        ("facts.receipt", "retired read receipt key in help"),
        ("读取留痕", "retired read receipt in help"),
        ("debug-ruling", "retired debug ruling in help"),
        ("last-object", "retired last-object hint in help"),
    ]
    for name, entry in cli.COMMAND_HELP.items():
        text = json.dumps(entry, ensure_ascii=False)
        for token, reason in retired:
            if token in text and "已退役" not in text and "不再接受" not in text:
                problems.append({"file": "cli.py", "line": 0, "reason": reason,
                                 "command": name, "token": token})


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
    `codes.json` 仍写“旧令牌”）。历史注释按行内“退役/legacy/历史”豁免，历史只留在机制稿 §13。
    """
    targets = list((PAYLOAD / "protocol").glob("*.json"))
    targets += list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md"))
    targets += list((PAYLOAD / "lib" / "wflib").glob("*.py"))
    targets += [PAYLOAD / "install.py"] + list((PAYLOAD / "bin").glob("*.py"))
    for path in sorted(set(targets)):
        for lineno, line in enumerate(_text(path).splitlines(), 1):
            if any(marker in line for marker in ("退役", "legacy", "历史")):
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



RETIRED_WORKFLOW_TERMS = (
    ("writer.maintenance_results", "writer record is retired; receipts live in maintenance.jsonl"),
    ("writer.json", "writer record is retired"),
    ("session-bindings", "session bindings are retired"),
    ("维护写者", "maintenance writer concept is retired"),
    ("代次", "generation is retired"),
    ("confirm-executor", "confirm-executor is retired"),
    ("wf enable", "enable command is retired"),
    ("`enable`", "enable command is retired"),
    ("enable 是", "enable command is retired"),
    ("写权", "write ownership is retired"),
)
RETIRED_WORKFLOW_EXEMPT = ("退役", "删除", "不读", "不改", "不存在", "历史", "旧", "没有", "拒绝",
                           "不设", "不取", "不再", "不需要", "不要", "不是", "已删除")


def _check_workflow_retired_terms(problems: list[dict]) -> None:
    """Shipped workflow docs must not describe retired concepts as current behavior."""
    paths = list(WORKFLOWS.glob("*.md")) + list(SKILLS.glob("*/SKILL.md"))
    for path in sorted(paths):
        for lineno, line in enumerate(_text(path).splitlines(), start=1):
            if any(marker in line for marker in RETIRED_WORKFLOW_EXEMPT):
                continue
            for token, reason in RETIRED_WORKFLOW_TERMS:
                if token in line:
                    problems.append({"file": _rel(path), "line": lineno,
                                     "reason": reason, "text": line.strip()[:160]})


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
    exempt = ("退役", "已退役", "不再", "已删除", "不要按旧", "不接受", "没有")
    for path in shipped:
        for lineno, line in enumerate(_text(path).splitlines(), 1):
            if "四条件" in line:
                problems.append({"file": _rel(path), "line": lineno,
                                 "reason": "condition count drifted: repair_scope is three conditions",
                                 "text": line.strip()[:200]})
            if any(flag in line for flag in retired_flags) and not any(
                    marker in line for marker in exempt):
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
            if any(token in line for token in binding_phrases) and not any(
                    marker in line for marker in ("退役", "不再", "不读", "旧")):
                problems.append({"file": _rel(path), "line": lineno,
                                 "reason": "retired session-binding wording still presented as current",
                                 "text": line.strip()[:200]})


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
    return {"ok": not problems, "problems": problems,
            "checked": {
                "workflows": len(list(WORKFLOWS.glob("*.md"))),
                "skills": len(list(SKILLS.glob("*/SKILL.md"))),
                "commands": len(cli.COMMANDS),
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
