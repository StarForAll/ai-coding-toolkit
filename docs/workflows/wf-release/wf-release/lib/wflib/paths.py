"""paths.py — RepoPath 校验、glob 段匹配与可证包含（机制稿 §3.1、§3.4）。

只做结构与形状判定；不判断人的范围意图。
"""

from __future__ import annotations

import fnmatch
import hashlib
import os

WILDCARD_CHARS = ("*", "?", "[")


class InvalidPath(Exception):
    """非法 RepoPath / glob 条目（对应 WF_PATH_INVALID 的事实面）。"""


def _has_control(text: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text)


def _reject_shape(raw: str) -> None:
    if raw is None or raw == "":
        raise InvalidPath("empty path")
    if "\\" in raw:
        raise InvalidPath(f"backslash separator: {raw}")
    if _has_control(raw):
        raise InvalidPath(f"control character: {raw!r}")
    if raw.startswith("/") or (len(raw) > 1 and raw[1] == ":"):
        raise InvalidPath(f"absolute path: {raw}")
    if raw.split("/")[0] == "~":
        raise InvalidPath(f"home-relative path: {raw}")



def path_list(mapping, key, *, separator=r"[,;\s]+"):
    """把 `old_paths`/`new_paths` 这类"路径清单"字段归一成字符串数组。

    **唯一实现**：调用链上任何一处自己写 `(a or []) + (b or [])` 都会在字符串形态下抛裸
    TypeError（internal error，违反 K10）。已出现三处，故收敛到这里，谁都不许再手动拼。
    接受：None → []；字符串 → 按 `,;/空白` 拆分；list/tuple → 逐项 strip。
    """
    import re as _re

    value = (mapping or {}).get(key)
    if value is None:
        return []
    if isinstance(value, str):
        return [token for token in _re.split(separator, value) if token]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    raise InvalidPath(f"{key} 须为数组或按逗号/分号/空白分隔的字符串（例：{key}: [\"a.md\"]）")


def normalize(raw: str) -> str:
    """仓库相对路径规范化：消去 `.` 与重复分隔符，不改大小写/Unicode。"""
    _reject_shape(raw)
    parts = []
    for segment in raw.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            raise InvalidPath(f"parent segment: {raw}")
        parts.append(segment)
    if not parts:
        raise InvalidPath(f"empty path: {raw}")
    return "/".join(parts)


def validate_glob(pattern: str) -> str:
    """touch_paths / spec.paths 的条目校验与规范化。"""
    normalized = normalize(pattern)
    for segment in normalized.split("/"):
        if segment == ".":
            raise InvalidPath(f"dot segment: {pattern}")
    return normalized


def has_wild(segment: str) -> bool:
    return any(ch in segment for ch in WILDCARD_CHARS)


def is_literal_path(root, path: str, candidates=()) -> bool:
    """该路径是否应按字面处理（真实存在或属于当前候选集合）。"""
    try:
        return path in candidates or os.path.lexists(os.path.join(str(root), path))
    except (OSError, TypeError, ValueError):
        return False


def seg_match(pattern: str, name: str) -> bool:
    """段内匹配：标准库 fnmatch 语义；`**` 未单独成段时按普通 `*` 处理。"""
    if pattern == "**":
        return True
    if not has_wild(pattern):
        return pattern == name
    return fnmatch.fnmatchcase(name, pattern)


def match_path(pattern: str, path: str) -> bool:
    """pattern 是否匹配仓库相对 path；返回 bool。"""
    psegs = pattern.split("/")
    nsegs = path.split("/")
    return _match(psegs, nsegs)


def _match(psegs, nsegs) -> bool:
    if not psegs:
        return not nsegs
    head = psegs[0]
    if head == "**":
        for index in range(len(nsegs) + 1):
            if _match(psegs[1:], nsegs[index:]):
                return True
        return False
    if not nsegs:
        return False
    if not seg_match(head, nsegs[0]):
        return False
    return _match(psegs[1:], nsegs[1:])


def match_declared(root, pattern: str, item: str, *, candidates=()) -> bool:
    """声明路径的**字面优先**匹配（唯一实现）。

    - 声明等于实际条目：真；
    - 声明本身是真实路径（存在，或属于调用方给的当前候选集合）：只按相等匹配；
    - 否则按既有 glob 语义。

    真实文件名可能含 `[`（动态路由）。若不这样判，`app/items/[id]/page.tsx` 会被当字符类
    命中 `app/items/i/page.tsx`，把并行会话的改动算进本任务（2026-12-10 复核）。
    """
    pattern, item = str(pattern), str(item)
    if pattern == item:
        return True
    if is_literal_path(root, pattern, candidates):
        return False
    return match_path(pattern, item)


def match_repo(root, pattern: str, path: str, known=()) -> bool:
    """批准触碰面匹配：历史命名，转发 `match_declared`（同一判定一处实现）。"""
    return match_declared(root, pattern, path, candidates=known)


def git_literal(path: str) -> str:
    """Git pathspec：把实际路径按字面处理（`[id]`/`*`/`?` 不被当通配）。"""
    return ":(literal)" + str(path)


def subsumes(p: str, g: str) -> bool:
    """可证包含 p ⊆ g（机制稿 §3.4 第 2 项唯一定义）。"""
    return _subsumes(p.split("/"), g.split("/"))


def _subsumes(psegs, gsegs) -> bool:
    if not gsegs:
        return not psegs
    g_head = gsegs[0]
    if g_head == "**":
        for count in range(len(psegs) + 1):
            if _subsumes(psegs[count:], gsegs[1:]):
                return True
        return False
    if not psegs:
        return False
    p_head = psegs[0]
    if p_head == "**":
        return g_head == "**" and _subsumes(psegs[1:], gsegs[1:])
    if has_wild(p_head):
        if not has_wild(g_head):
            return False
        return p_head == g_head and _subsumes(psegs[1:], gsegs[1:])
    if not seg_match(g_head, p_head):
        return False
    return _subsumes(psegs[1:], gsegs[1:])


def literal_prefix(pattern: str) -> list:
    """完整字面前缀段：遇首个含通配符的段（含整段 `**`）即停止。"""
    prefix = []
    for segment in pattern.split("/"):
        if segment == "**" or has_wild(segment):
            break
        prefix.append(segment)
    return prefix


def _is_literal(pattern: str) -> bool:
    return not any(has_wild(segment) or segment == "**" for segment in str(pattern).split("/"))


def provably_disjoint(a: str, b: str) -> bool:
    """§8.5 的前缀规则：共有位置上出现不同字面段即可证明不相交。

    2026-12-10：任一侧是**纯字面路径**时直接按 `match_path` 判定——字面路径能否被
    另一个模式命中是可精确计算的，不应用前缀保守规则。此前 `src/*-schema.py` 对
    `src/date-utils.py` 只因共享 `src/` 就无法排除相交，导致精确列出的文件仍被治理面
    提为复杂任务（复核实测）。
    """
    a, b = str(a), str(b)
    if _is_literal(a) or _is_literal(b):
        if _is_literal(a) and _is_literal(b):
            return a != b
        if _is_literal(a):
            return not match_path(b, a)
        return not match_path(a, b)
    pa = literal_prefix(a)
    pb = literal_prefix(b)
    for left, right in zip(pa, pb):
        if left != right:
            return True
    return False


def join(root, rel: str):
    return os.path.join(str(root), *rel.split("/"))


def nested_repo_boundary(root, rel: str):
    """返回越界祖先（含 `.git` 的目录）路径；无越界返回 None。"""
    parts = rel.split("/")
    current = str(root)
    for segment in parts[:-1] if parts else []:
        current = os.path.join(current, segment)
        if not os.path.isdir(current):
            continue
        git_dir = os.path.join(current, ".git")
        if os.path.isdir(git_dir) or os.path.isfile(git_dir):
            return current
    return None


def nested_repo_boundary_real(root, rel: str):
    """按真实落点核对嵌套仓库边界：链接可能把目标带进项目内的嵌套仓库（设计稿 §6.1）。"""
    root_real = os.path.realpath(str(root))
    target_real = os.path.realpath(os.path.join(root_real, *rel.split("/")))
    if not (target_real == root_real or target_real.startswith(root_real + os.sep)):
        return None  # 越界由 realpath 包含性判定负责
    current = root_real
    for segment in os.path.relpath(target_real, root_real).split(os.sep)[:-1]:
        if segment in ("", "."):
            continue
        current = os.path.join(current, segment)
        if not os.path.isdir(current):
            continue
        git_dir = os.path.join(current, ".git")
        if os.path.isdir(git_dir) or os.path.isfile(git_dir):
            return current
    return None


def boundary_violation(root, rel: str):
    """统一边界判定：项目包含性 + 字面祖先 + 真实祖先的嵌套仓库检查（设计稿 §6.1）。

    返回 None 表示可用；否则返回原因字符串。读写入口共用这一份判据。
    """
    root_real = os.path.realpath(str(root))
    target_real = os.path.realpath(os.path.join(root_real, *rel.split("/")))
    if not (target_real == root_real or target_real.startswith(root_real + os.sep)):
        return "real path escapes the project root"
    nested = nested_repo_boundary(root, rel) or nested_repo_boundary_real(root, rel)
    if nested:
        return f"nested repository root: {nested}"
    return None


def real_root(root) -> str:
    return os.path.realpath(str(root))


def project_key(root) -> str:
    """项目根哈希：审查暂存目录等的稳定分组键（不再有项目谱系 `project_id`）。

    同一根得到同一键；不同工作树得到不同键。只作本机临时目录分组，不入项目记录。
    """
    digest = hashlib.sha256(real_root(root).encode("utf-8")).hexdigest()
    return digest[:16]


def safe_write_target(root, rel: str) -> str:
    """核项目边界：目标或其最近存在祖先的真实位置必须仍在项目根内。"""
    root_real = real_root(root)
    target = join(root_real, normalize(rel))
    probe = target
    while not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    probe_real = os.path.realpath(probe)
    if probe_real != root_real and not probe_real.startswith(root_real + os.sep):
        raise InvalidPath(f"escapes project root: {rel}")
    return target


def _prefix_within(prefix, base):
    """`prefix` 是否落在 `base` 之内（按段边界比较）。"""
    base = base.rstrip("/")
    return prefix == base or prefix.startswith(base + "/")


def framework_asset_touch_errors(patterns, root=None):
    """交付面不得含框架自有资产（设计稿 §7.1、机制稿 K5）。

    `.wf/` 下只有 `protocol/project_data.json` 声明的项目数据可以作为交付路径；
    安装记录登记的投放目标（含各平台 skill 副本）同样不是任务交付面。两者都可从
    登记表稳定判断，因此在批准/开工入口拦截——而不是让计划改一份按 K5 永远不会被
    Check 覆盖、不会进提交的安装副本（2026-12-02 四轮审查）。

    纯通配起始的模式没有字面前缀，不在此判定；其 vendor 命中仍由 Check 的交付集合排除。
    """
    from . import protocol as protocol_mod

    data = protocol_mod.project_data()
    project_prefixes = tuple(data.get("prefixes") or ())
    project_files = tuple(data.get("files") or ())
    errors = []
    installed = ()
    if root is not None:
        from . import scope as scope_mod
        try:
            installed = tuple(scope_mod.installed_asset_paths(root))
        except Exception as exc:  # noqa: BLE001 — 失败要可见，不能静默降级（设计稿 §1.5）
            errors.append((None, f"install record unreadable ({exc}); asset guard degraded — run wf repair"))
        if not installed and os.path.exists(os.path.join(str(root), ".wf/install/installation.json")):
            errors.append((None, "install record has no readable assets; asset guard degraded — run wf repair"))
    for pattern in patterns or []:
        try:
            normalized = validate_glob(pattern)
        except InvalidPath:
            continue          # 非法 glob 由 touch_path_errors 归因
        prefix = "/".join(literal_prefix(normalized)) or "."
        # 纯通配起始（`**/*.py`、`**`）没有字面前缀：不能因为"恰好匹配到某个安装资产"
        # 就拒绝整份业务计划；其 vendor 命中仍由 Check 的交付集合排除（机制稿 §3.1）。
        if prefix in ("", "."):
            continue
        if prefix == ".wf" or prefix.startswith(".wf/"):
            allowed = prefix in project_files or any(
                _prefix_within(prefix, base) for base in project_prefixes)
            if not allowed:
                errors.append((pattern, "framework asset under .wf/ is not a task deliverable; "
                                         "project data is allowed (protocol/project_data.json)"))
                continue
        if installed and any(match_path(normalized, target) for target in installed):
            errors.append((pattern, "installed framework asset (skill/hook target) is not a "
                                     "task deliverable"))
    return errors


def touch_path_errors(patterns, root=None):
    """批准/开工前的 touch_paths 检查；返回 [(pattern, reason)]。"""
    errors = list(framework_asset_touch_errors(patterns, root))
    for pattern in patterns:
        try:
            normalized = validate_glob(pattern)
        except InvalidPath as exc:
            errors.append((pattern, str(exc)))
            continue
        if root is not None:
            # 字面前缀先按真实落点核（符号链接/嵌套仓库）；通配段之后的真实目标由
            # 具体写入口按 boundary_violation 再核，批准面不把链接目标当项目内路径。
            prefix = "/".join(literal_prefix(normalized)) or "."
            violation = boundary_violation(root, prefix)
            if violation:
                errors.append((pattern, violation))
                continue
            violation = nested_repo_boundary(root, normalized)
            if violation:
                errors.append((pattern, f"nested repository root: {violation}"))
    return errors


# 允许经「基线/配置/spec」通道写入的路径白名单；控制记录一律不在其中（设计稿 §7.3）
WRITE_TARGET_CLASSES = (".wf/baseline.md", ".wf/project-config.json")
# 知识面（项目规则 + 知识拒绝项）：`spec-update` 的**固定职责**目标类（机制稿 §8.4）。
# 它不是实现触碰面的一部分——"这次学到了什么"无法在 Plan 期预告，因此不需要写进
# `touch_paths`；范围由知识通道自己的校验（可写类别、边界、引用冲突、结构）承担。
KNOWLEDGE_TARGET_PREFIXES = (".wf/spec/", ".wf/out-of-scope/")
# 可写目标类别（`baseline-apply` 与 `spec-update` 共用）：知识拒绝项与 spec 同级。
WRITE_TARGET_PREFIXES = KNOWLEDGE_TARGET_PREFIXES


def knowledge_target_allowed(normalized):
    """该目标是否属**知识面**（`spec-update` 的固定职责，不需要在批准触碰面里声明）。"""
    return str(normalized).startswith(KNOWLEDGE_TARGET_PREFIXES)


def write_target_allowed(normalized):
    """spec-update 与 baseline-apply 共用的目标类别判定，不各自另写判据。"""
    return normalized in WRITE_TARGET_CLASSES or knowledge_target_allowed(normalized)


def write_target_allowed_list():
    return list(WRITE_TARGET_CLASSES) + [f"{prefix}**" for prefix in WRITE_TARGET_PREFIXES]
