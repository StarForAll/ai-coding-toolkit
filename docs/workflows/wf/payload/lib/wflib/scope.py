"""scope.py — 治理面、候选路径分类与外部变更核对（机制稿 §3.3–§3.5、§4.4）。

只做结构判定与事实列举；范围语义存疑输出需人裁决。
"""

from __future__ import annotations

import json
import os
import re
import subprocess

from . import paths as paths_mod
from . import records
from .paths import join

GOVERNANCE_MARKER = "<!-- wf-governance:v1 -->"


# --------------------------------------------------------------------------
# git（只读查询；不改变仓库状态）
# --------------------------------------------------------------------------


def git(root, *args):
    try:
        result = subprocess.run(
            ["git", "-c", "core.quotePath=false", *args], cwd=str(root), capture_output=True, text=True,
            check=False
        )
    except OSError:
        return None, ""
    if result.returncode != 0:
        return result.returncode, result.stdout
    return 0, result.stdout


def has_git(root) -> bool:
    if not os.path.isdir(join(root, ".git")) and not os.path.isfile(join(root, ".git")):
        return False
    code, out = git(root, "rev-parse", "--show-toplevel")
    return code == 0


def head(root):
    code, out = git(root, "rev-parse", "HEAD")
    if code != 0:
        return None
    value = out.strip()
    return value or None


def is_ancestor(root, ancestor, descendant="HEAD"):
    """祖先判定**不缓存**：同进程调用方可能在进程内改 HEAD（多个套件直接 import 本模块后自行提交），
    缓存会给出陈旧事实。可缓存的只有按提交 sha 定位的不可变对象（见 tasks._tree_entries）。"""
    code, _ = git(root, "merge-base", "--is-ancestor", ancestor, descendant)
    return code == 0


def uncommitted_paths(root):
    """工作树与索引相对 HEAD 的并集（含未跟踪拟交付文件）。"""
    if not has_git(root):
        return []
    code, out = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if code != 0:
        raise records.RecordInvalid("git status failed; cannot enumerate workspace")
    entries = out.split("\0")
    found = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry:
            continue
        status = entry[:2]
        path = entry[3:] if len(entry) > 3 else ""
        if path:
            found.append(path)
        if status[:1] in ("R", "C") or status[1:2] in ("R", "C"):
            if index < len(entries) and entries[index]:
                found.append(entries[index])
                index += 1
    return sorted(set(item for item in found if item))


def commit_message(root, sha):
    code, out = git(root, "log", "-1", "--format=%B", sha)
    return out if code == 0 else ""


def commit_trailer_task(message):
    for line in (message or "").splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("wf-task:"):
            return stripped.split(":", 1)[1].strip()
    return None


def commit_diff_digest(root, commit):
    """提交补丁的摘要（`--format=` 去掉提交头；只覆盖补丁本身，不随颜色/外部 diff 驱动变化）。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "show", "--format=", "--no-color", "--patch",
             "--no-ext-diff", "--no-textconv", "--root", str(commit)],
            capture_output=True)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return "sha256:" + records.sha256_hex(proc.stdout)


def commit_paths(root, sha):
    # `-z`：普通按行读取会把带引号/制表符/换行的路径转义，归属与外部变更都会漏核（第十八轮复审 N18-4）
    code, out = git(root, "diff-tree", "-r", "--no-commit-id", "--name-only", "-z", "--no-renames", sha)
    if code != 0:
        return None
    return [item for item in out.split("\0") if item]


def commits_since(root, start):
    if not start:
        return []
    if not is_ancestor(root, start):
        return None
    code, out = git(root, "rev-list", "--reverse", f"{start}..HEAD")
    if code != 0:
        # 读取失败不是“没有提交”：调用方必须能区分历史不可读与空历史。
        return None
    return [line.strip() for line in out.splitlines() if line.strip()]


def _differs_from_baseline(root, task, path):
    """当前工作树内容相对任务基线是否仍有差异（已完全恢复的旧触碰不算交付）。"""
    baseline = task.get("baseline_head") if isinstance(task, dict) else None
    if not baseline:
        return True
    code, _out = git(root, "diff", "--quiet", str(baseline), "--", path)
    if code in (0, 1):
        return code == 1
    return True


def attributed_paths(root, task_id, start):
    """标记提交 + 归属裁决所得路径（本任务）。"""
    found = set()
    for sha in commits_since(root, start) or []:
        message = commit_message(root, sha)
        if commit_trailer_task(message) == task_id:
            found.update(commit_paths(root, sha) or [])
    return sorted(found)


def attribution_commits(root, task):
    commits = []
    for entry in (task.get("attribution") or {}).get("decisions") or []:
        if entry.get("commit"):
            commits.append(entry["commit"])
    return commits


def attributed_by_decision(root, task):
    found = set()
    for sha in attribution_commits(root, task):
        found.update(commit_paths(root, sha) or [])
    for entry in (task.get("attribution") or {}).get("inherited") or []:
        for path in entry.get("paths") or []:
            found.add(path)
    return sorted(found)


def human_attributed_paths(root, task):
    """人通过 task-attribute 显式接受归属的提交路径（已提交越界的定向范围确认）。"""
    found = set()
    for entry in (task.get("attribution") or {}).get("decisions") or []:
        if not isinstance(entry, dict) or entry.get("decision") != "attributed":
            continue
        if not str(entry.get("source") or "").startswith("human"):
            continue
        sha = str(entry.get("commit") or "")
        if sha:
            found.update(commit_paths(root, sha) or [])
    return sorted(found)


# --------------------------------------------------------------------------
# 治理面
# --------------------------------------------------------------------------


def baseline_path(root):
    return join(root, ".wf/baseline.md")


def parse_governance(root):
    """返回 (block, problems)；块缺失/不可解析/全部条目失效即不可用。"""
    path = baseline_path(root)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        return None, ["baseline missing"]
    return parse_governance_text(text)


def parse_governance_text(text):
    """解析已读入的基线文本中的治理块；baseline-apply 批准前校验与开工共用。"""
    marker_index = text.find(GOVERNANCE_MARKER)
    if marker_index < 0:
        return None, ["governance block missing"]
    tail = text[marker_index + len(GOVERNANCE_MARKER):]
    fence_start = tail.find("```json")
    if fence_start < 0:
        return None, ["governance block has no json fence"]
    fence_start += len("```json")
    fence_end = tail.find("```", fence_start)
    if fence_end < 0:
        return None, ["governance json fence not closed"]
    try:
        block = json.loads(tail[fence_start:fence_end])
    except ValueError as exc:
        return None, [f"governance block invalid json: {exc}"]
    if not isinstance(block, dict) or not isinstance(block.get("paths"), list):
        return None, ["governance block shape invalid"]
    valid = []
    problems = []
    for pattern in block["paths"]:
        try:
            valid.append(paths_mod.validate_glob(pattern))
        except paths_mod.InvalidPath as exc:
            problems.append(f"invalid governance entry {pattern!r}: {exc}")
    if not valid and block.get("paths"):
        return None, problems or ["all governance entries invalid"]
    return {"paths": valid, "reason": block.get("reason"), "decided_by": block.get("decided_by"),
            "decided_at": block.get("decided_at")}, problems


TREE_EXCLUDES = (".git", ".wf", "__pycache__", "node_modules")


def _enumerate_tree(root):
    """只读枚举工作树路径：优先 `git ls-files`（与 Git 同源、快），不可用时退回 os.walk。"""
    tracked = _git_ls_files(root)
    if tracked is not None:
        return tracked
    found = []
    for base, dirs, files in os.walk(str(root)):
        dirs[:] = [name for name in dirs if name not in TREE_EXCLUDES]
        for name in files:
            absolute = os.path.join(base, name)
            found.append(os.path.relpath(absolute, str(root)).replace(os.sep, "/"))
    return found


def _git_ls_files(root):
    """仓库内用 `git ls-files -z --cached --others --exclude-standard`；非仓库返回 None。"""
    import subprocess

    try:
        inside = subprocess.run(["git", "-c", "core.quotePath=false", "rev-parse", "--is-inside-work-tree"],
                                cwd=str(root), capture_output=True, text=True, check=False)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None
        listing = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", "-z",
                                  "--cached", "--others", "--exclude-standard"],
                                 cwd=str(root), capture_output=True, text=True, check=False)
        if listing.returncode != 0:
            return None
    except OSError:
        return None
    paths = [entry for entry in (listing.stdout or "").split("\0") if entry]
    return [path for path in paths if not any(part in TREE_EXCLUDES for part in path.split("/"))]


def governance_condition(root, touch_paths):
    """条件①：witnessed / disjoint / prefix-unexcluded（hint）/ governance-unavailable。

    2026-12-21 产品裁决：治理面命中只作提示（`witnessed` 返回 `hint`），是否按复杂
    处理由 AI 判断并在批准决定中说明；范围覆盖仍机检（declaration_violations）。
    `prefix-unexcluded` 同样只是提示；治理块本身不可读才是 unknown。
    """
    block, problems = parse_governance(root)
    if block is None:
        return "unknown", {"fact": "governance-unavailable", "problems": problems}
    tree = _enumerate_tree(root)
    # 两种写法（字面/通配）走同一枚举：判据是"治理 pattern 命中的真实文件也被触碰面命中"，
    # 分支差异不改变行为，故合并为一条路径（2026-11-05 第九轮复审：去掉冗余分支）。
    for pattern in block["paths"]:
        for actual in tree:
            if not paths_mod.match_path(pattern, actual):
                continue
            for touch in touch_paths or []:
                if paths_mod.match_repo(root, touch, actual):
                    return "hint", {"fact": "witnessed", "path": actual, "governance": pattern}
    for governance_pattern in block["paths"]:
        for touch in touch_paths or []:
            if not paths_mod.provably_disjoint(governance_pattern, touch):
                return "hint", {"fact": "prefix-unexcluded", "governance": governance_pattern, "touch": touch}
    return "false", {"fact": "disjoint"}


# 契约面（复杂度条件②）：改这些文件就改变框架对外行为（设计稿 §4.3 ②）
CONTRACT_SURFACE = (".wf/bin/**", ".wf/lib/**", ".wf/templates/**", ".wf/workflows/**")
# 目标项目的契约面提示（2026-11-30 盲审 5）：这些路径形态无法在框架内证明是否“对外契约”，
# 但足以把条件②从 false 提到 unknown（→ 复杂提议，由人确认），避免目标项目的 API/DB
# 变更被默认判 light。命中只给 unknown 事实，不替人下语义结论。
CONTRACT_HINTS = ("**/openapi*.yaml", "**/openapi*.json", "**/swagger*.yaml",
                  "db/migrations/**", "migrations/**", "**/schema.sql", "**/*.proto")
# 验收口径来源（复杂度条件③）：这些是"验收口径/回退方案/审查面"的载体
# 只收「验收口径的载体」：改 spec 正文属知识更新，不等于验收口径变化（设计稿 §4.3 ③说的是"变化"）；
# 验收 id 集合变化另由调用方作为事实传入（tasks._complexity_proposal）。
ACCEPTANCE_SURFACE = (".wf/baseline.md", ".wf/project-config.json")
def _overlaps(pattern, touch):
    return not paths_mod.provably_disjoint(pattern, touch)


def _agents_block(text):
    """`AGENTS.md` 的真实安装器托管块文本；缺配对或仅在代码围栏示例中返回 None。"""
    if not isinstance(text, str):
        return None
    from . import trellis as trellis_mod

    start = end = None
    start_kind = None
    fence_char = None
    fence_length = 0
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        fence = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})(.*)$", stripped)
        if fence:
            chars, rest = fence.group(1), fence.group(2)
            if fence_char is None:
                fence_char, fence_length = chars[0], len(chars)
            elif (chars[0] == fence_char and len(chars) >= fence_length
                  and not rest.strip()):
                fence_char, fence_length = None, 0
            offset += len(line)
            continue
        if fence_char is not None:
            offset += len(line)
            continue
        if trellis_mod.TRELLIS_BLOCK_RE.fullmatch(stripped):
            kind = "COPILOT-GUIDANCE" if "COPILOT-GUIDANCE" in stripped else "TRELLIS"
            if "START" in stripped:
                if start is None:
                    start, start_kind = offset, kind
            elif "END" in stripped and start is not None and kind == start_kind:
                end = offset + len(line)
                break
        offset += len(line)
    return text[start:end] if start is not None and end is not None else None


def _agents_block_state(root, relative="AGENTS.md"):
    """托管块与 HEAD 的差异：`("changed"|"unchanged"|"unknown", reason)`（唯一判据）。

    三态而不是布尔，"证据不可读"与"确实变了"是两件事（2026-12-11 复杂度提示降级）：
    - 工作树读不到 / HEAD 不可用（还没有 HEAD、git 失败）→ `unknown`：既不能证明变了、
      也不能证明没变，**不判"变"**（那会把环境/初始化问题变成复杂任务义务）；作提示交 AI 判。
    - HEAD 里没有这个文件、而工作树里有托管块 → `changed`（块是新增的，属于契约面）。
    - 两侧都读到 → 比块内容；两侧都无块（纯 wf 项目）判 `unchanged`，改块外文字不升复杂。
    """
    import subprocess

    try:
        with open(os.path.join(root, relative), "r", encoding="utf-8") as handle:
            current = _agents_block(handle.read())
    except OSError as exc:
        return "unknown", f"工作树 {relative} 读不到：{exc}"
    head_available = git(root, "rev-parse", "--verify", "HEAD")[0] == 0
    if not head_available:
        return "unknown", "仓库还没有 HEAD：无法与已提交内容比对托管块"
    try:
        proc = subprocess.run(["git", "-c", "core.quotePath=false", "show", f"HEAD:{relative}"],
                              cwd=str(root), capture_output=True, text=True, check=False)
    except OSError as exc:
        return "unknown", f"读取 HEAD:{relative} 失败：{exc}"
    if proc.returncode != 0:
        # HEAD 里没有该文件：工作树里有托管块＝块是新增的（changed）；两侧都没有＝未变
        return ("changed", f"HEAD 里的 {relative} 不存在，工作树新增了托管块") if current is not None \
            else ("unchanged", f"{relative} 两侧都没有托管块")
    return ("changed" if _agents_block(proc.stdout) != current else "unchanged", f"托管块与 HEAD 比对")



def declared_contract_changes(declared):
    """把 Plan 的 `contract_changes` 声明归一到 `list[str]`；未声明返回 None。

    PRD 机读块写 `contract_changes: true` 是合法声明（设计稿 §4.3 条件②"声明优先"），
    但此前直接把布尔值传进来，`list(True)` 抛 `TypeError` 被调用方吞成
    `contract-surface-unavailable`——分级侥幸仍是 complex，facts 却把"类型不匹配"
    说成"证据不可读"（2026-12-10 dogfood 复核）。声明形态在此收口：
    `true` / 非空字符串 / 字符串数组都算已声明；其余类型抛 `ValueError`，由调用方
    转成记录错误（不冒充证据不可读）。
    """
    if declared is None or declared is False:
        return None
    if declared is True:
        return ["<prd-plan-block>"]
    if isinstance(declared, str):
        text = declared.strip()
        return [text] if text else ["<prd-plan-block>"]
    if isinstance(declared, (list, tuple)):
        items = [str(item) for item in declared if str(item).strip()]
        return items or ["<prd-plan-block>"]
    raise ValueError(f"contract_changes must be bool, str or list; got {type(declared).__name__}")


def contract_surface_condition(root, touch_paths, declared=None):
    """条件②：触碰面命中契约面，或 Plan 显式声明 contract_changes。

    `AGENTS.md` 单列：安装器托管块（流程路由）属于契约面，块外项目文字不属于——
    只要路径命中就算，会把"改一句项目说明"也提成复杂（六轮复核 a.4 的误升）。
    """
    declared_items = declared_contract_changes(declared)
    if declared_items:
        return "true", {"fact": "declared", "contract_changes": declared_items,
                        "declared_type": type(declared).__name__}
    # AGENTS.md 单列，但**必须最后判**：早退会让"结果取决于 touch_paths 顺序"
    # （`AGENTS.md` 排在契约路径之前就把整条条件判成 false，六轮审查 b-5）。
    # 路径形态提示同理**只收集、不早退**：同一个计划可能既有 `x.proto` 又有真正契约面，
    # 早退会让"提示"盖掉后面更强的证据（2026-12-11 降级为 hint 时一并修正）。
    agents_hit = None
    hint = None
    for touch in touch_paths or []:
        for pattern in CONTRACT_SURFACE:
            if _overlaps(pattern, touch):
                return "true", {"fact": "contract-surface", "pattern": pattern, "touch": touch}
        if _overlaps("AGENTS.md", touch):
            agents_hit = touch
        if hint is not None:
            continue
        for pattern in CONTRACT_HINTS:
            # 2026-12-01（第十轮盲审 P1）：hint 目录条目为**根前缀形态**（api/**、public/**——
            # 设计稿 §4.3 原文），与宽 glob 触碰面（src/**）可证不相交、match_path 字面语义
            # 即正确；此前实现把目录条目写成任意深度（**/api/**、**/public/**），既造成宽 glob
            # 下的假阴性争议，也把无关子目录（任何叫 api/public 的目录）误提复杂（第二轮 P4 的
            # 过宽根因）。目录条目回归根前缀；文件名形态（openapi*/swagger/schema/proto）保留 **。
            #
            # 2026-12-11：命中只作 **hint**（此前是 unknown ⇒ 直接提出 complex）。文件名不区分
            # "改注释"与"改调用方契约"，把它当复杂证据会让低风险文档性改动承担整套复杂手续；
            # 判定交给 AI 看实际 diff，人在同一份批准决定里看到提示。
            if paths_mod.match_path(pattern, touch):
                hint = {"fact": "contract-surface-hint", "pattern": pattern, "touch": touch,
                        "note": ("路径形态提示：看实际 diff 判断是否改变调用方契约（改注释/内部字段"
                                 "不算）；要按契约面推进就在 Plan 声明 contract_changes")}
                break
    if agents_hit is not None:
        state, reason = _agents_block_state(root)
        if state == "changed":
            return "true", {"fact": "agents-managed-block", "touch": agents_hit, "reason": reason}
        if state == "unknown":
            # 证据不可读（无 HEAD / 文件读不到）不等于"块变了"：作提示交 AI 判断，
            # 不把环境/初始化问题变成复杂任务义务（2026-12-11 降级）。
            return "hint", {"fact": "agents-block-unavailable", "touch": agents_hit,
                            "reason": reason,
                            "note": ("无法核对 AGENTS.md 托管块是否改动；要改托管块就在 Plan 声明 "
                                     "contract_changes，否则按块外文字处理")}
        # 托管块此刻未变只说明"还没改"，不能证明计划只改块外文字——机制给事实，
        # 语义由方案/人给：计划确实要改托管块时在 Plan 声明 `contract_changes`（声明优先）。
        return "false", {"fact": "agents-outside-block", "touch": agents_hit,
                         "basis": "managed-block-unchanged-at-approval",
                         "note": ("托管块与 HEAD 一致：按块外文字处理；若本计划会改托管块"
                                  "（流程路由/指令注入），在 Plan 里声明 contract_changes 即按契约面判")}
    if hint is not None:
        return "hint", hint
    return "false", {"fact": "no-contract-surface"}


def acceptance_surface_condition(root, touch_paths, acceptance_changed=None):
    """条件③：触碰验收口径来源，或（再次批准时）验收声明发生变化。

    全部可算变化都只作提示 `hint`（与设计稿 §0.1「检测到变化 ≠ 改变承诺」一致）：
    `detail` 区分三类——`structural`（验收 id 集合或同一 id 的 verification_ids 映射变了；
    改名并同步引用与新增条目都可算）、`acceptance_changed`（正文/措辞）、
    `verifications_changed`（验证定义）。三者都可能只是重命名/纠错，也可能是放宽检查，
    由 AI 判断并在同一份批准决定里由人确认；机制不把结构差异直接当成风险变化。
    三项一起比较：只改验证命令也进提示，不因验收正文未变而漏报。
    """
    if acceptance_changed:
        if acceptance_changed.get("structural"):
            fact = "acceptance-structure"
        elif acceptance_changed.get("acceptance_changed"):
            fact = "acceptance-wording"
        else:
            fact = "verification-definition-changed"
        return "hint", {"fact": fact, "detail": acceptance_changed,
                        "note": ("验收声明/验证定义有可算变化：只作提示。是重命名与引用同步、"
                                 "命令纠错、排版，还是实质放宽/扩大承诺，由 AI 判断并在"
                                 "批准决定里留依据")}
    for touch in touch_paths or []:
        for pattern in ACCEPTANCE_SURFACE:
            if _overlaps(pattern, touch):
                return "hint", {
                    "fact": "acceptance-surface",
                    "pattern": pattern,
                    "touch": touch,
                    "note": ("触碰验收口径载体只作提示：由 AI 按具体字段/内容判断是否实质改变"
                             "验收承诺，并在批准决定里说明；不由路径命中直接判复杂"),
                }
    return "false", {"fact": "no-acceptance-surface"}


def expansion_condition(previous_touch_paths, touch_paths):
    """条件④：再次批准时触碰面**可证超出**上一版批准面。

    判据是包含关系（`paths.subsumes(new, old)` = 新条目 ⊆ 某条旧批准），不是"是否相交"：
    相交只说明两面有交集，`src/a.py → src/**` 恰好相交却扩大了面（六轮复核 a.4 的漏判）。
    """
    previous = list(previous_touch_paths or [])
    if not previous:
        return "false", {"fact": "no-previous-approval"}
    expanded = []
    for touch in touch_paths or []:
        covering = [old for old in previous if paths_mod.subsumes(touch, old)]
        if not covering:
            expanded.append(touch)
    if not expanded:
        return "false", {"fact": "within-previous"}
    # 2026-12-06 盲审 F2 / 2026-12-07：设计稿 §4.3 的条件④是"范围在 Plan 后**明显**扩张"。
    # 通配/目录形态无法证明是单文件小改——它改变的是 Check 将放行的面（风险变化）→ `true`；
    # 具体路径的条数只说明"改了几处"，不是承诺变化 → `hint`（≥3 条与 1-2 条同档提示，
    # 是否按复杂处理由 AI 判断并在批准决定里留依据）。
    wildcard = [item for item in expanded
                if any(paths_mod.has_wild(segment) for segment in str(item).split("/"))]
    if wildcard:
        return "true", {"fact": "scope-expanded", "touch": expanded[0],
                        "expanded": expanded, "previous": previous}
    return "hint", {"fact": "scope-expanded-paths", "expanded": expanded,
                    "previous": previous,
                    "note": ("新增具体路径不改变批准面的形态：只作提示，是否按复杂处理"
                             "由 AI 判断并在批准决定里留依据")}


def _entry_covers_governance(root, entry, actual, governance_pattern):
    """批准条目 p 是否覆盖实际路径 r 且可证 p ⊆ 治理面 g。

    当 p 就是 r 的**字面书写**（字符串相等）时，p 声明的是这个文件本身：包含成立当且
    仅当 g 命中 r（r 按字面参与匹配）。不能再拿 `subsumes` 把 `[id]` 当 glob 段去和
    `*` 比较——那会把已精确批准的文件判成未声明（2026-12-10 复核：治理面写成
    `app/governed/*/page.tsx` 时复现）。其余形状仍走 `subsumes` 的逐段包含。
    """
    if not paths_mod.match_repo(root, entry, actual):
        return False
    if str(entry) == str(actual):
        return paths_mod.match_path(governance_pattern, actual)
    return paths_mod.subsumes(entry, governance_pattern)


def governance_witnessed(actual_paths, root):
    """实际交付路径里命中治理面的条目（只读事实；用于 Check 复核实际发生的治理面改动）。"""
    block, problems = parse_governance(root)
    if block is None:
        return [], {"unavailable": True, "problems": problems}
    known = [str(path) for path in (actual_paths or [])]
    witnessed = []
    for actual in known:
        for governance_pattern in block["paths"]:
            if paths_mod.match_repo(root, governance_pattern, actual, known=known):
                witnessed.append({"path": actual, "governance": governance_pattern})
                break
    return witnessed, {"unavailable": False}


def declaration_violations(actual_paths, touch_paths, root, fixed_duty=()):
    """声明判定：每条实际落入治理面的路径须有可证包含的批准条目。

    `fixed_duty`：**固定职责写入面**（本任务经知识通道实际写过的 `.wf/spec/**`、
    `.wf/out-of-scope/**`，见 `_spec_update_paths`）。它们由 spec-update 自己的校验把关
    （可写类别/边界/引用冲突/结构/三段同步），不需要在批准触碰面里预先声明——否则
    "Plan 期把 `.wf/spec/**` 写进 touch_paths"会重新变成前置条件，知识沉淀又被卡住
    （设计稿 §6.1「知识写入口径」、2026-12-11 R8）。所以它们不构成"未声明的治理面改动"。
    """
    block, problems = parse_governance(root)
    if block is None:
        return [], {"unavailable": True, "problems": problems}
    exempt = {str(item) for item in (fixed_duty or [])}
    violations = []
    for actual in actual_paths:
        if str(actual) in exempt:
            continue
        for governance_pattern in block["paths"]:
            if not paths_mod.match_path(governance_pattern, actual):
                continue
            declared = any(
                _entry_covers_governance(root, entry, actual, governance_pattern)
                for entry in touch_paths or []
            )
            if not declared:
                violations.append(
                    {
                        "path": actual,
                        "governance": governance_pattern,
                        "declared": list(touch_paths or []),
                    }
                )
    return violations, {"unavailable": False}


# --------------------------------------------------------------------------
# 候选路径分类（§3.5）
# --------------------------------------------------------------------------


GITIGNORE_BEGIN = "# wf-managed-v1"
GITIGNORE_END = "# wf-managed-end"


def _gitignore_is_framework_only(root):
    """`.gitignore` 若只含安装器托管段（未被人改动），属框架控制面。

    背景（2026-11-08 R1 回归）：全新安装会新建 `.gitignore`，它是未跟踪文件；
    若按普通业务文件归类，第一次 Check 就会把它报成"未归属改动"。
    唯一判据是**内容**：去掉托管段后必须没有其它行——用户自行加过内容时不隐藏。
    """
    if not root:
        return False
    try:
        with open(os.path.join(str(root), ".gitignore"), "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return False
    if GITIGNORE_BEGIN not in text or GITIGNORE_END not in text:
        return False
    rest = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == GITIGNORE_BEGIN:
            inside = True
            continue
        if stripped == GITIGNORE_END:
            inside = False
            continue
        if not inside and stripped:
            rest.append(stripped)
    return not rest


def _is_control_record(path, task_id, installed=None, root=None):
    """框架自身的控制面与**安装器投放的框架资产**不算任务交付物。

    技能副本现在装在目标项目内（如 `.agents/skills/wf-start/SKILL.md`），它们是安装产物、
    不是本任务改的业务文件；按 installation.json 登记的投放清单识别，不按目录名猜。
    """
    if path.startswith(".wf/tasks/"):
        if f"/{task_id}-" in path:
            return True
        # 其他在途任务的记录目录也是框架控制面：归档/收工才提交它们（设计稿 §4.2）。
        # 判据是可核事实——该目录下的 task.json 能解析出任务 id；不是按目录名猜。
        parts = path.split("/")
        if len(parts) >= 3 and parts[2] and root:
            try:
                sibling = records.load_json(join(root, f".wf/tasks/{parts[2]}/task.json"))
            except Exception:  # noqa: BLE001 — 损坏/缺失按非控制面处理，交正常分类
                return False
            return isinstance(sibling, dict) and bool(sibling.get("id"))
    # R12（2026-12-12）：`.wf/preparations/` 不再是项目数据——准备记录已整体退役，旧目录
    # 按外来路径报告（不做声明、不迁移、不进任何门禁）。
    if path.startswith(
        (".wf/.runtime/", ".wf/workflow-runs/", ".wf/install/")
    ):
        return True
    if path == ".gitignore" and _gitignore_is_framework_only(root):
        return True
    return path in (installed or ())


def installed_asset_paths(root):
    """安装记录里登记的投放路径（项目内相对路径）——框架资产，不是任务交付物。"""
    from . import records as records_mod

    installation = records_mod.load_json(os.path.join(str(root), ".wf/install/installation.json"), None)
    if not isinstance(installation, dict):
        return set()
    found = set()
    base_root = os.path.realpath(str(root))
    for asset in installation.get("assets") or []:
        target = (asset or {}).get("target")
        if not isinstance(target, str) or not target:
            continue
        root_ref = (asset or {}).get("root_ref") or "project"
        if root_ref == "project":
            found.add(target.replace(os.sep, "/"))
            continue
        # 技能副本：root_ref 是投放根（可能在项目内），换算成项目内相对路径
        absolute = os.path.join(str(root_ref), *target.split("/"))
        relative = os.path.relpath(os.path.realpath(absolute), base_root).replace(os.sep, "/")
        if not relative.startswith(".."):
            found.add(relative)
    return found


# K5：框架自有资产（`vendor`）。它不进交付面、不进审查材料、不进业务提交；
# 它的改动只作为 `vendor_dirty` 事实记录，不参与归属/范围/检查结论。
VENDOR_PREFIX = ".wf/"


def is_vendor(path):
    return str(path).startswith(VENDOR_PREFIX)


def is_vendor_asset(path, root=None):
    """框架自有资产：`.wf/**` 里**不属项目数据**的部分。

    只按 `.wf/` 前缀判会把 `.wf/spec/**`、`.wf/tasks/**`、`.wf/baseline.md` 等项目数据
    一起打成 vendor；分类器与交付集合必须用同一个口径，否则"归属正确但交付集合为空"。
    """
    return is_vendor(path) and not is_project_data(path, root)


def vendor_paths(paths):
    return sorted(path for path in paths or [] if is_vendor(path))


def _exclusion_records(task):
    """任务记录里的外来改动排除（`execution.workspace_exclusions`，append-only）。"""
    entries = ((task.get("execution") or {}).get("workspace_exclusions") or [])
    return [item for item in entries if isinstance(item, dict) and item.get("path")]


def _fingerprint_item(root, path):
    from . import fingerprint

    try:
        item = fingerprint.item(root, path)
    except OSError:
        return None
    return item


def load_exclusion_declarations(path, root=None):
    """读排除声明文件（对象或数组）并校验：`(entries, problems)`。"""
    if not path:
        return [], []
    try:
        payload = records.load_json(path)
    except (OSError, records.RecordInvalid) as exc:
        return [], [{"reason": f"workspace exclusion file unreadable: {exc}", "path": str(path)}]
    if payload is None:
        return [], [{"reason": "workspace exclusion file missing", "path": str(path)}]
    items = payload if isinstance(payload, list) else [payload]
    return exclusion_entries(items, root=root)


def exclusion_entries(decisions, root=None):
    """从决定文件里取外来改动排除声明：`(entries, problems)`。

    形状：`{choice: <workspace_exclusion 域>, paths: [路径…], reason, by, at, quote, source}`。
    路径必须是**具体路径**（不接受 glob）：摘要在记录时按当时内容固定，glob 无法绑定内容。
    人的确认按乙口径校验（`by=human:<来源>` + `source=user-declared`）：AI 自述不被接受。
    """
    from . import attestation as attestation_mod
    from . import decisions as decisions_mod

    entries, problems = [], []
    for index, decision in enumerate(decisions or []):
        if not isinstance(decision, dict):
            problems.append({"reason": "排除声明必须是对象（数组元素逐个校验）", "index": index})
            continue
        if not decisions_mod.accepts("workspace_exclusion", decision.get("choice")):
            # 文件是以 `--workspace-exclusion` 显式传入的：不能把"认不出的 choice"当成"没有声明"，
            # 否则排除被静默忽略、阻断却仍复现，人只能猜哪里写错了。
            problems.append({"reason": "排除声明的 choice 不在登记域内",
                             "choice": decision.get("choice"),
                             "known": list(decisions_mod.domain("workspace_exclusion"))})
            continue
        paths = decision.get("paths")
        if not isinstance(paths, list) or not paths:
            problems.append({"reason": "排除声明需要 paths 列表", "choice": decision.get("choice")})
            continue
        for path in paths:
            if not isinstance(path, str) or not path.strip():
                problems.append({"reason": "排除声明的 paths 只接受非空字符串"})
                continue
            if any(mark in path for mark in ("*", "?", "[")) and not (
                    root is not None and paths_mod.is_literal_path(root, path)):
                problems.append({"reason": "排除声明只接受具体路径（不接受 glob）", "path": path})
                continue
            owner = decision.get("owner_task")
            if owner is not None and (not isinstance(owner, str) or not owner.strip()):
                problems.append({"reason": "owner_task 只接受非空任务 id", "path": path.strip()})
                continue
            action = decision.get("action") or "exclude"
            if action not in ("exclude", "release"):
                problems.append({"reason": "排除声明的 action 只接受 exclude|release",
                                 "action": action, "path": path.strip()})
                continue
            entries.append({"path": path.strip(), "reason": decision.get("reason"),
                            "by": decision.get("by"), "at": decision.get("at"),
                            "action": action,
                            "owner_task": (owner.strip() if isinstance(owner, str) else None),
                            "quote": decision.get("quote"), "source": decision.get("source")})
        for problem in attestation_mod.problems_of(
                {key: decision.get(key) for key in ("by", "at", "quote", "source")},
                action="workspace.exclude"):
            problems.append(problem)
    return entries, problems


def _owner_covers(root, owner_id, path):
    """归属证据：`owner_task` 未归档/未终态，且其批准触碰面覆盖该路径。

    只用于**延长**摘要绑定排除的有效期（对方还在写同一文件），不重新判定归属本身。
    """
    from . import tasks as _tasks_mod

    owner = _tasks_mod.load_task(str(root), str(owner_id))
    if not isinstance(owner, dict) or owner.get("status") == "archived" or owner.get("terminal"):
        return False
    try:
        patterns = _tasks_mod.approved_touch_paths(owner) or []
    except Exception:      # noqa: BLE001 — 归属记录坏了就没有归属证据，按失效处理（不拖垮本任务分类）
        return False
    for pattern in patterns:
        if path == pattern or path.startswith(str(pattern).rstrip("/") + "/") \
                or paths_mod.match_path(str(pattern), path):
            return True
    return False


def exclusion_records(root, classified, entries, *, now=None):
    """把排除声明落成**摘要绑定**的记录：路径必须未提交，且不属本任务已提交的交付。

    可排除三类：
    - c 桶（未归属、面外）：人明确要求处置外来改动；
    - e 桶里的**未提交且本任务未提交过**的路径：并行会话在批准面内的同面改动。
      文件粒度上无法把"对方的字节"从"本任务的字节"拆开，所以只接本人确认过、
      且当前字节未变的那份内容；A 自己提交过的路径不接受排除（走归属裁决）。
    - d 桶（他任务已登记 WIP）里的路径：**只在声明写明 `owner_task` 且等于登记方时**接受——
      "A 在 B 暂停后才发现归属"与"先排除再登记"是同一份归属证据，必须得出同一结论。

    幂等：同一路径已按**相同摘要**排除时不再重复写入（重跑同一声明照常成功）。
    """
    c_paths = set(classified["buckets"].get("c") or [])
    _uncommitted = set(uncommitted_paths(root))
    _attributed = set(classified.get("attributed") or [])
    c_paths |= {path for path in (classified["buckets"].get("e") or [])
                if path in _uncommitted and path not in _attributed}
    claimed = {item["path"]: item.get("claimed_by")
               for item in (classified.get("conflicts") or [])
               if isinstance(item, dict) and item.get("path")}
    already = {item["path"]: item
               for item in (classified.get("exclusions") or {}).get("applied") or []}
    # 同一路径在声明里出现多次：后者覆盖前者（按路径收敛），不写重复记录
    from . import check as check_mod

    deduped = {}
    for entry in entries:
        deduped[entry["path"]] = entry
    records_out, problems = [], []
    entries = list(deduped.values())
    for entry in entries:
        path = entry["path"]
        if entry.get("action") == "release":
            # 撤回：人明确改判该路径归本任务（或不再视为外来）。不需要 bucket/摘要校验——
            # 路径此刻正因排除而落在 x，重新声明不可能通过"在 c/e 桶"的判断。
            # 保留人签与理由，记录成 released（不进 applied；再次排除会以新记录替换它）。
            raw_quote = str(entry.get("quote") or "")
            records_out.append({
                "path": path,
                "released": {"by": entry.get("by"), "at": entry.get("at"),
                             "reason": entry.get("reason"),
                             "quote": check_mod.redact_text(raw_quote)[:300],
                             "attestation_digest": records.H(
                                 "wf-exclusion-attestation-v1",
                                 {"by": entry.get("by"), "at": entry.get("at"),
                                  "quote": raw_quote, "source": entry.get("source")}),
                             "at_recorded": now or records.now_str()},
            })
            continue
        item = _fingerprint_item(root, path)
        if not item:
            problems.append({"reason": "无法读取该路径的当前内容摘要", "path": path})
            continue
        current = {"exists": item.get("exists"), "digest": item.get("digest")}
        claimed_owner = claimed.get(path)
        confirmed_claim = bool(claimed_owner) and entry.get("owner_task") == claimed_owner
        if claimed_owner and not confirmed_claim:
            problems.append({
                "reason": "该路径被其他任务登记为未处置 WIP：排除须写明 owner_task=<登记方>",
                "path": path, "claimed_by": claimed_owner,
                "owner_task": entry.get("owner_task"),
                "exits": [f"在声明里写 `owner_task: {claimed_owner}` 后重试（人确认归属）",
                          "或让登记方先处置它的 WIP（提交/移交/撤回）后重试"]})
            continue
        if path not in c_paths and not confirmed_claim:
            existing = already.get(path)
            if existing and existing.get("saved") == current:
                continue
            problems.append({
                "reason": "排除只适用于未提交、且本任务未提交过的路径",
                "path": path,
                "exits": ["核对路径拼写与真实状态",
                          "该路径若属本任务：已提交的用 task-attribute --commit <sha> 裁决归属",
                          "面内的并行会话改动：先与对方确认归属，再由人签 `--workspace-exclusion`"
                          "（摘要绑定；内容再变即失效回到交付面）",
                          "若属其他任务且在面外：先按其他任务收工/交接处置",
                          "该路径被其他任务登记为 WIP：在声明里写 `owner_task: <登记方>` "
                          "即可按归属证据排除（与先后顺序无关）"]})
            continue
        owner = entry.get("owner_task")
        in_scope = path in set(classified["buckets"].get("e") or []) or confirmed_claim
        if owner and in_scope and not _owner_covers(root, owner, path):
            problems.append({
                "reason": "owner_task 不可作为归属证据：任务不存在/已结束，或其批准触碰面不覆盖该路径",
                "path": path, "owner_task": owner,
                "exits": ["核对并行任务的 id 与其批准触碰面",
                          "不指定 owner 也可排除：该记录按当时内容摘要绑定，内容一变即失效"]})
            continue
        # 人的确认原话按脱敏协议只留**摘要**：入库的是遮罩+截断后的文本，
        # `attestation_digest` 固定原文，事后可核对但不把潜在敏感值带进 committed。
        raw_quote = str(entry.get("quote") or "")
        records_out.append({
            "path": path,
            "exists": current["exists"],
            "digest": current["digest"],
            "reason": entry.get("reason"),
            "by": entry.get("by"),
            "at": entry.get("at"),
            "owner_task": owner if (owner and in_scope) else None,
            "source": entry.get("source"),
            "quote": check_mod.redact_text(raw_quote)[:300],
            "attestation_digest": records.H("wf-exclusion-attestation-v1",
                                            {"by": entry.get("by"), "at": entry.get("at"),
                                             "quote": raw_quote, "source": entry.get("source")}),
            "recorded_at": now or records.now_str(),
        })
    return records_out, problems


def persist_exclusions(task, new_records):
    """写入任务记录（同路径以最新记录替换，其余保留；append-only 语义按路径收敛）。"""
    execution = task.setdefault("execution", {})
    existing = list(execution.get("workspace_exclusions") or [])
    replaced = {item["path"] for item in new_records}
    kept = [item for item in existing
            if isinstance(item, dict) and item.get("path") not in replaced]
    execution["workspace_exclusions"] = kept + list(new_records)
    return task


def exclusion_states(root, task):
    """逐条重算排除事实：`applied`（摘要仍匹配）/`lapsed`（内容已变，排除失效）。"""
    applied, lapsed, released = [], [], []
    for record in _exclusion_records(task):
        if record.get("released"):
            released.append({"path": record["path"],
                             "released": record.get("released")})
            continue
        item = _fingerprint_item(root, record["path"])
        current = {"exists": item.get("exists"), "digest": item.get("digest")} if item else {}
        saved = {"exists": record.get("exists"), "digest": record.get("digest")}
        entry = {"path": record["path"], "saved": saved, "current": current,
                 "reason": record.get("reason"),
                 "owner_task": record.get("owner_task")}
        if item and current == saved:
            applied.append(entry)
            continue
        owner = record.get("owner_task")
        if owner and item and _owner_covers(root, owner, record["path"]):
            # 归属证据仍成立（对方任务在进行、其批准面仍覆盖该路径）：内容变化只作提示，
            # 不把文件重新归回本任务（否则并行开发变成反复排除与重跑）。
            entry["content_changed"] = True
            entry["note"] = ("当前字节已变，但归属任务仍进行且其批准触碰面覆盖该路径："
                             "保持排除；内容变化见此处，不重新判定归属")
            applied.append(entry)
            continue
        lapsed.append(entry)
    return {"applied": applied, "lapsed": lapsed, "released": released}


def _expand_authorization_patterns(root, task):
    """已入库 expand 确认里声明的路径模式（唯一来源 authorize.declared_patterns）。"""
    from . import authorize as _authorize_mod
    from . import tasks as _tasks_mod

    directory = _tasks_mod.task_dir(str(root), task.get("id"))
    if not directory:
        return []
    payload = _authorize_mod.require(directory, "expand")
    if not payload:
        return []
    return _authorize_mod.declared_patterns(payload)


def expansion_patterns(root, task):
    """已入库 `expand` 确认声明的路径模式（公开入口；分类与收工覆盖共用同一实现）。

    2026-12-01 盲审 #6：单点扩面授权的文件会被分类进交付桶 `e`，但收工的覆盖核对
    只看批准触碰面时会把它们判成 unlisted——授权进得了交付、却保留不了。
    """
    return _expand_authorization_patterns(root, task)


def working_state(root, relative):
    """未提交路径在开工时刻的**内容状态**：摘要或缺失/不可读归因（供开工快照比对）。

    路径在开工前后都存在不等于内容没变；只比路径存在性会把"本任务改写了开工前就脏的
    文件"当成无关外来。摘要读取走 `records.file_digest_state`，读不到时返回归因字符串。
    """
    digest, cause, _reason = records.file_digest_state(join(root, relative))
    if digest:
        return digest
    return cause or "unknown"


def _spec_update_paths(task, root=None):
    """本任务**实际写过**的知识面路径（固定职责窄写入的归属面，唯一实现）。

    成功活动只认 `knowledge_activity` 的 `written_paths`（本次实际写入的变更目标与确实
    同步过的三段结构文件）；记录缺该字段时返回空集，不凭 `changes` 反推归属，也不认领
    共享结构文件。进行中的计划按目标当前是否等于预期后像判断实际写入。

    没有该记录时返回空集：知识面路径仍按普通未提交路径归类，不凭空认领（并行会话各自
    改不同规则时不会互相抢）。
    """
    written = set()
    for entry in task.get("knowledge_activity") or []:
        if not isinstance(entry, dict) or entry.get("operation") != "spec.update":
            continue
        recorded = entry.get("written_paths")
        if isinstance(recorded, list):
            written.update(str(item) for item in recorded if item)
    pending = task.get("spec_update_pending")
    if (isinstance(pending, dict) and pending.get("operation") == "spec.update"
            and isinstance(pending.get("plan"), dict)):
        from . import spec as spec_mod

        plan = pending["plan"]
        own_record_prefix = f".wf/tasks/{task.get('id')}"

        def _actually_written(target):
            path = target.get("path")
            if not isinstance(path, str) or not path:
                return False
            if path.startswith(".wf/tasks/") and not path.startswith(own_record_prefix):
                return False
            before = target.get("before") or {}
            after = target.get("after") or {}
            if spec_mod._same_state(before, after):
                return False
            if root is None:
                return False
            current = spec_mod._state_of(root, path)
            return spec_mod._same_state(current, after)

        for step in plan.get("steps") or []:
            if not isinstance(step, dict):
                continue
            for target in step.get("targets") or []:
                if isinstance(target, dict) and _actually_written(target):
                    written.add(str(target["path"]))
    return written


def classify_candidates(root, task, receipts=None):
    """返回 {a: [...], b: [...], c: [...], d: [...], e: [...], f: [...], facts...}。"""
    task_id = task.get("id")
    # 与写入口同一判定（2026-11-05 第七轮复审 F7-3）：未开工回退 plan，已开工一律以快照为准，
    # 快照缺失/类型不符抛 WF_RECORD_INVALID，不在本函数里另写一套回退口径。
    from . import tasks as tasks_mod
    touch_paths = tasks_mod.approved_touch_paths(task)
    entry = task.get("entry_snapshot") or {}
    uncommitted = uncommitted_paths(root)
    attributed = set(attributed_paths(root, task_id, task.get("baseline_head")))
    attributed |= set(attributed_by_decision(root, task))
    # 已完全恢复到基线内容的旧触碰不再构成当前交付/越界（人已恢复原字节）。
    attributed = {path for path in attributed
                  if _differs_from_baseline(root, task, path)}
    human_accepted = set(human_attributed_paths(root, task))
    candidates = sorted(set(uncommitted) | attributed)
    # Check 自己的证据日志（task_dir/check-logs/**）不是交付/面外工作：它随 Check 写入，
    # 若参与范围比较会在每次检查后制造新的 b 桶路径 → WF_CHECK_STALE 死循环
    # （盲12 P1：宿主未忽略 *.log 时必现）。从候选面整体剔除，日志仍按原路径落盘/归档忽略。
    _task_dir = tasks_mod.task_dir(root, task_id)
    if _task_dir:
        _rel = os.path.relpath(_task_dir, str(root)).replace(os.sep, "/")
        _log_prefix = _rel.rstrip("/") + "/check-logs/"
        candidates = [path for path in candidates if not path.startswith(_log_prefix)]
    installed = installed_asset_paths(root)
    # 归属语义存疑（机制稿 §3.5 d 档）：命中批准触碰面、却被**另一个任务**显式登记为未处置 WIP。
    # 判定只有一处实现（本函数调 `cross_task_conflicts`），不在这里另写一套争抢判定。
    conflicts = cross_task_conflicts(root, task, touch_paths)
    claimed_by = {}
    for item in conflicts:
        claimed_by.setdefault(item["path"], []).append(item.get("claimed_by"))
    # 排除事实先算：他任务登记 WIP 的路径要在归类时先与"人签归属证据"比对——归属任务
    # 恰是登记方时，该路径是**已确认的外来改动**，不能反过来推成本任务的冲突（2026-12-07）。
    exclusions = exclusion_states(root, task)
    applied_paths = {item["path"] for item in exclusions["applied"]}
    excluded_owner = {item["path"]: item.get("owner_task")
                      for item in exclusions["applied"] if item.get("owner_task")}
    excluded_owner_claim = []
    # 九轮审查 b-3：已生效的 expand 单点确认把面外路径纳入本次范围——
    # 按指引"先授权再创建"的文件不能仍落进外来桶（c）。
    expand_patterns = _expand_authorization_patterns(root, task)
    # spec-update 的写入是框架固定职责窄写入（机制稿 §8.4）：知识面路径 + 三段同步
    # （索引/两份 checklist）不在批准触碰面里也会被 spec.update 改写。归属按**本任务实际
    # 写过的路径**判（`knowledge_activity`），不能落 c 外来桶、也不能把别的任务的知识改动
    # 算成自己的交付（2026-11-30 盲审 1/5；2026-12-11 固定职责授权）。
    _spec_owned_paths = _spec_update_paths(task, root)
    expand_covered = {}
    if expand_patterns:
        from . import paths as _p

        def _expand_hit(path):
            return any(path == pat or path.startswith(pat + "/")
                       or _p.match_path(pat, path) for pat in expand_patterns)

        expand_covered = {"hit": _expand_hit}

    buckets = {"a": [], "b": [], "c": [], "d": [], "e": [], "f": [], "v": [], "x": []}
    # 回执待提交的路径：登记内容与工作树一致 = 安装留下的"已装未提交"（a 桶，正常等待提交）；
    # 内容与登记不一致 = 安装后又被改过——框架资产进 v 桶（让 control_plane_digest 变化、Check
    # 失效、vendor_dirty 可见），非框架资产（如 `.gitignore` 这类环境规则）进 d 桶交人处置
    # （2026-12-04 盲审 F3：此前一律进 a 桶，任务改 `.wf/lib/**`/`.gitignore` 没有任何信号）。
    receipt_paths = {}
    for receipt in receipts or []:
        if receipt["state"] in ("applied_pending_commit", "pending_check"):
            facts = receipt.get("facts") or {}
            expected = facts.get("expected") or {}
            for path in facts.get("paths") or []:
                receipt_paths[path] = expected.get(path)
    for path in candidates:
        # 顺序要紧：记录/维护组（a/b）先判——`.wf/tasks/**`、`.wf/baseline.md` 是项目数据，
        # 不是框架自有资产；先判 vendor 会把记录一起打成 vendor（演练实测：归档提交被自己挡住）。
        if path in receipt_paths:
            expected_digest = receipt_paths.get(path)
            modified = False
            if expected_digest:
                from . import fingerprint as _fp
                try:
                    modified = (_fp.item(root, path).get("digest") != expected_digest)
                except Exception:      # 读不到就按"被改过"处理（fail-closed 交人）
                    modified = True
            if modified:
                # 2026-12-04 盲审（r35 问题 5）：已批准触碰面内的改动属于本任务交付，
                # 不因“安装回执登记不同”就被推成“归属存疑”（那会压过人已批准的范围）。
                from . import tasks as _tasks_mod
                _approved = []
                if isinstance(task, dict):
                    _approved = (_tasks_mod.approved_touch_paths(task) or [])
                _in_scope = any(path == pat or path.startswith(pat.rstrip("/") + "/")
                                or paths_mod.match_path(pat, path) for pat in _approved)
                if _in_scope:
                    buckets["e"].append(path)
                else:
                    buckets["v" if is_vendor_asset(path, root) else "d"].append(path)
            else:
                buckets["a"].append(path)
            continue
        if _is_control_record(path, task_id, installed, root):
            buckets["b"].append(path)
            continue
        if is_vendor(path) and not is_project_data(path):
            # K5：框架自有资产不进交付面/审查/业务提交；**项目数据**（`.wf/spec/**` 等）照常参与分类
            buckets["v"].append(path)
            continue
        if path in claimed_by:
            owner = excluded_owner.get(path)
            if owner and owner in claimed_by[path]:
                # 人签排除指向的归属任务正是登记 WIP 的一方：归属证据一致，按已确认的
                # 外来改动处理（x），不再要求本任务去处置对方的 WIP（2026-12-07）。
                buckets["x"].append(path)
                excluded_owner_claim.append(path)
                continue
            # 先判存疑再判归属：宽 glob 命中不能覆盖他任务已显式登记的归属（机制稿 §3.3）
            buckets["d"].append(path)
            continue
        _expand_ok = bool(expand_covered) and expand_covered["hit"](path)
        _human_ok = path in human_accepted
        _sync_owned = path in _spec_owned_paths
        owned = (path in attributed
                 or any(paths_mod.match_repo(root, entry_pattern, path, known=candidates)
                        for entry_pattern in touch_paths)
                 or _expand_ok or _human_ok or _sync_owned)
        in_scope = (any(paths_mod.match_repo(root, entry_pattern, path, known=candidates)
                    for entry_pattern in touch_paths)
                    or _expand_ok or _human_ok or _sync_owned)
        # 九轮审查 b-1（收敛为事实+指引，不阻断）：开工前已存在的未提交路径命中触碰面，
        # 只证明"允许改"、不证明"是本任务改的"——仍进交付（"把在途工作补进任务"是合法主流程），
        # 但在 preexisting_in_scope 里如实上抛，收工/检查面提示人/AI 确认归属，
        # 外来路径走排除声明；与 vendor_dirty 同型（可见、不设门禁）。
        if owned and in_scope:
            buckets["e"].append(path)
            continue
        if owned and not in_scope:
            buckets["f"].append(path)
            continue
        if path in uncommitted:
            buckets["c"].append(path)
            continue
        buckets["d"].append(path)
    # 人确认「这些外来改动不属于本任务、保持原样」的记录：只把**摘要仍匹配**的路径从 c 移到 x。
    # 内容一变即失配 → 路径回到 c（排除不是永久豁免），x 不进交付/指纹/材料/提交面。
    _pre_set = set(entry.get("preexisting_uncommitted") or [])
    preexisting_in_scope = sorted(
        path for path in buckets["e"] if path in uncommitted and path in _pre_set)
    granted_preexisting = sorted(
        path for path in preexisting_in_scope
        if expand_patterns and expand_covered["hit"](path))
    excluded_in_scope = []
    if applied_paths:
        buckets["x"] = sorted(set(buckets["x"]) | {path for path in buckets["c"]
                                                   if path in applied_paths})
        buckets["c"] = [path for path in buckets["c"] if path not in applied_paths]
        # 人确认"当前字节不属本任务"的面内未提交路径同样移出交付（e→x）：
        # 并行会话的同面改动不是本任务交付；内容一变即失配、回到 e。
        # 本任务提交过的路径不接受排除（已提交交付不能被声明挪出）。
        excluded_in_scope = sorted(path for path in buckets["e"]
                                   if path in applied_paths and path in uncommitted
                                   and path not in attributed)
        if excluded_in_scope:
            buckets["x"] = sorted(set(buckets["x"]) | set(excluded_in_scope))
            buckets["e"] = [path for path in buckets["e"] if path not in excluded_in_scope]
        preexisting_in_scope = [path for path in preexisting_in_scope
                                if path not in applied_paths]
    # 开工后新出现、且不在批准触碰面内的未提交路径：不能证明"与任务无关"——
    # `entry_snapshot.preexisting_uncommitted` 是开工时刻的未提交全集，开工后才出现的
    # 只能由任务执行产生或任务期间被写入。它是可计算事实，交 Check 决定处置
    # （2026-12-02 二次审查 a1/b-P1：此前一律按"无关外来"忽略，会漏掉本任务的面外交付）。
    snapshot = task.get("entry_snapshot")
    if isinstance(snapshot, dict):
        preexisting = snapshot.get("preexisting_uncommitted")
    else:
        preexisting = None
    if isinstance(preexisting, list):
        known = set(preexisting)
        digests = snapshot.get("preexisting_digests") if isinstance(snapshot, dict) else None
        new_since_start = []
        for path in buckets["c"]:
            if path not in known:
                new_since_start.append(path)
                continue
            # 只有可比较的开工内容身份才能证明面外既有路径未变。
            if not isinstance(digests, dict) or digests.get(path) != working_state(root, path):
                new_since_start.append(path)
        new_since_start = sorted(new_since_start)
    elif isinstance(snapshot, dict):
        # 旧记录缺该字段：不能静默当作"开工前已存在"（那会把漏交付放行）。
        # fail-closed：全部 c 路径按"开工后新出现"处理，处置后即可继续。
        new_since_start = sorted(buckets["c"])
    else:
        # 未开工：此刻没有 Check 消费，开工入口随后会写下开工快照
        new_since_start = []
    return {
        "buckets": buckets,
        "candidates": candidates,
        "new_since_start": new_since_start,
        "touch_paths": touch_paths,
        "entry_snapshot": entry,
        # 开工前就在的未提交交付路径：归属需要人/AI 确认（指引见 wf-continue），不是门禁
        "preexisting_in_scope": preexisting_in_scope,
        # 被人排除的面内未提交路径（移出交付面；内容再变即回到 e）
        "excluded_in_scope": excluded_in_scope,
        "excluded_content_changed": sorted(item["path"] for item in exclusions["applied"]
                                           if item.get("content_changed")),
        # 他任务登记 WIP、且人签排除的归属任务正是该登记方：按已确认外来处理
        "excluded_owner_claim": sorted(excluded_owner_claim),
        # 本任务已提交的触碰路径（排除声明对它不生效；归属裁决走 task-attribute）
        "attributed": sorted(attributed),
        "vendor_dirty": buckets["v"],
        "exclusions": exclusions,
        # d 档的展开事实（谁在争抢）：交人裁决时要看到双方，不能只给一个裸路径
        "conflicts": conflicts,
        # 预存在面内路径里被 expand 授权覆盖的集合（事实回显；授权不能替代人工归属判断）
        "granted_preexisting": granted_preexisting,
    }


def delivery_set(root, task, receipts=None, classified=None):
    """本任务**交付集合**的唯一实现：内容域（指纹、审查材料、待提交面共用）。

    构成（机制稿 §3.5 的真实触碰路径口径）：
    - `e` 桶：归属本任务且命中批准触碰面；
    - 已由 `expand` 确认覆盖的 `f` 桶路径（先确认后改，K6 第 4 类）；
    - 未释放的策展路径（任务声明要读/改的 spec）。

    `.wf/baseline.md` / `.wf/project-config.json` **不是无条件交付**：它们是锚点输入
    （check anchor 的 baseline_digest/config_digest 单独核），只有任务实际改动/批准触碰时才进 e 桶。

    `uncovered_f` 原样返回，由 Check 继续按 `WF_SCOPE_VIOLATION` 阻断；本函数不改判定，
    只保证"哪些路径算本任务交付"只有一处口径（此前 object_paths 取 e、材料取 e∪f，
    扩面路径因此可能进材料却不进内容指纹）。
    """
    from . import authorize as authorize_mod
    from . import tasks as tasks_mod

    if classified is None:
        if receipts is None:
            receipts = tasks_mod.task_receipts(root)
        classified = classify_candidates(root, task, receipts=receipts)
    buckets = classified["buckets"]
    in_scope = sorted(path for path in (buckets.get("e") or []) if not is_vendor_asset(path, root))
    out_of_scope = sorted(path for path in (buckets.get("f") or []) if not is_vendor_asset(path, root))
    covered, uncovered = [], list(out_of_scope)
    if out_of_scope:
        # 人签 task-attribute 接受已提交额外路径是对这些路径的定向范围确认；未确认的
        # 面外路径仍只能走 expand/回 Plan。Check/gate/archive 共用本交付集合。
        accepted = set(human_attributed_paths(root, task))
        covered = sorted(path for path in out_of_scope if path in accepted)
        uncovered = sorted(path for path in out_of_scope if path not in accepted)
        if uncovered:
            directory = tasks_mod.task_dir(root, task.get("id"))
            if directory:
                _ok, still = authorize_mod.covers(directory, "expand", uncovered, root=root)
                covered = sorted(set(covered) | (set(uncovered) - set(still)))
                uncovered = sorted(still)
    paths = set(in_scope) | set(covered)
    # 2026-12-04 盲审（r47 P1）：读过的 spec ≠ 本任务交付。策展路径只有落在批准触碰面内
    # （in_scope/covered 或 e 桶）时才进交付集合；否则它与“无关外来”同档——不能因为
    # “任务读过它”就把别人的在途 spec 捎带提交。
    _deliverable = set(in_scope) | set(covered) | set(buckets.get("e") or [])
    for entry in task.get("curation") or []:
        if entry.get("released") or not entry.get("path"):
            continue
        if is_vendor_asset(entry["path"], root):
            continue
        if entry["path"] in _deliverable:
            paths.add(entry["path"])
    return {
        "paths": sorted(paths),
        "buckets": {
            "e": in_scope,
            "f": out_of_scope,
            "covered_f": covered,
            "uncovered_f": sorted(uncovered),
            "v": list(buckets.get("v") or []),
        },
        "candidates": classified.get("candidates") or [],
    }


def _wip_path_strings(items):
    """把 `handoff.wip.paths` 的当前格式指纹对象取成路径字符串。"""
    return [str(item["path"]) for item in items
            if isinstance(item, dict) and item.get("path")]


def cross_task_conflicts(root, task, touch_paths=None):
    """活冲突：当前未提交的路径被**另一个任务显式记为 WIP**（停/交接时保存的指纹）。

    历史提交曾改过同一文件不等于永久拥有它（机制稿 §3.3）：只有另一任务明确留下
    `handoff.wip.paths` 声明"这些改动我还没处置"时，才算当前争抢。

    `touch_paths` 由调用方传入时**直接使用**，不再自行重算：批准触碰面只推导一次，
    否则同一判定在两处各算一遍，注入点也会被第二处掩盖（`f7-3` 的双模探针因此失效）。
    """
    task_id = task.get("id")
    from . import tasks as tasks_mod

    if touch_paths is None:
        touch_paths = tasks_mod.approved_touch_paths(task)
    live = set(uncommitted_paths(root))
    conflicts = []
    for _path, other in _iter_task_records(root):
        other_id = other.get("id")
        if not other_id or other_id == task_id:
            continue
        if other.get("status") == "archived" or other.get("terminal"):
            continue
        # 返工谱系闭包（机制稿 §3.5/§6.2，2026-11-27 方案① + 2026-11-28 人裁 §45）：沿 rework_of
        # 上溯全部祖先，其未处置登记由当前任务承接，不算争抢。
        ancestor = task.get("rework_of")
        seen = set()
        claimed = False
        while ancestor and ancestor not in seen:
            if ancestor == other_id:
                claimed = True
                break
            seen.add(ancestor)
            try:
                from . import tasks as tasks_mod2
                parent = tasks_mod2.load_task(root, ancestor)
            except Exception:
                break
            ancestor = (parent or {}).get("rework_of")
        if claimed:
            continue
        wip = ((other.get("handoff") or {}).get("wip") or {})
        if wip.get("resolved"):
            continue
        # `handoff.wip.paths` 只接受 fingerprint.item() 的对象形态（stop 写入）。
        for path in _wip_path_strings(wip.get("paths") or []):
            if path not in live:
                continue
            if any(paths_mod.match_repo(root, pattern, path, known=live) for pattern in touch_paths):
                conflicts.append({"path": path, "claimed_by": other_id})
    return conflicts


def _iter_task_records(root):
    from . import tasks as tasks_mod

    # 日常冲突检查只看活动区；被引用的归档祖先由 rework_of 链按需 load_task。
    return tasks_mod.iter_tasks(root, include_archived=False)


def external_changes(root, task, *, include_diff=True):
    """从任务基线到 HEAD 中触及批准触碰面却无本任务归属的提交。

    `include_diff=False` 供只需要路径的内容域调用：补丁摘要要逐提交跑 `git show`，
    status/锚点重算不应为它付成本；Check facts 需要摘要时取默认 True。
    """
    baseline = task.get("baseline_head")
    if not baseline:
        return {"baseline": None, "commits": []}, []
    commits = commits_since(root, baseline)
    if commits is None:
        return {"baseline": baseline, "commits": [], "unreachable": True}, []
    from . import tasks as tasks_mod

    touch_paths = tasks_mod.approved_touch_paths(task)
    findings = []
    controlled = []
    for sha in commits:
        message = commit_message(root, sha)
        owner = commit_trailer_task(message)
        if owner == task.get("id"):
            continue
        changed = commit_paths(root, sha) or []
        relevant = [path for path in changed
                if any(paths_mod.match_repo(root, pattern, path, known=changed)
                       for pattern in touch_paths)]
        if not relevant:
            continue
        subject = (message or "").splitlines()[0][:200] if message else ""
        detail = {"commit": sha, "paths": relevant, "task_trailer": owner,
                  "subject": subject}
        if include_diff:
            detail["diff_digest"] = commit_diff_digest(root, sha)
        if owner:
            # 另一个受控 wf 任务的提交：属并行会话的正常推进，不是"外部提交"。
            # 只作事实（谁在相交路径上提交了什么），不要求本任务逐条取证/人签。
            controlled.append(detail)
            continue
        findings.append(dict(detail, task_trailer=None))
    return {"baseline": baseline, "commits": findings,
            "controlled": controlled}, findings


def is_project_data(path, root=None):
    """该路径属**项目数据**（任务记录/项目自己的 spec/安装记录/基线/配置），不是框架自有资产。

    集合来自 `protocol.project_data()`，代码里不另写前缀清单——前缀清单一度漏了 `.wf/spec/`，
    那类洞只能靠"声明表"堵住。
    """
    from . import protocol as protocol_mod

    data = protocol_mod.project_data()      # protocol 目录由加载器自己定位，不传项目根
    text = str(path)
    return text.startswith(tuple(data["prefixes"])) or text in tuple(data["files"])


def vendor_assets(root, task, paths):
    """提交面里的**框架自有资产**：`.wf/**` 且不属于本任务控制记录/维护组。

    归档提交要带上 `.wf/tasks/**`、`.wf/baseline.md` 等项目数据，它们不是 vendor；
    只看前缀会把记录一起挡住。
    """
    # 项目数据（不是框架自有资产）的集合由 `protocol.project_data()` 唯一声明
    # （任务记录、基线、项目配置、项目自己的 `.wf/spec/**`、安装记录）；这里不另写前缀清单。
    task_id = (task or {}).get("id")
    installed = installed_asset_paths(root)
    found = []
    for path in paths or []:
        if not is_vendor_asset(path, root):    # 项目数据不算框架自有资产
            continue
        if _is_control_record(path, task_id, installed, root):
            continue
        found.append(path)
    return sorted(found)
