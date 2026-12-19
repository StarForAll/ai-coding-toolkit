#!/usr/bin/env python3
"""uninstall.py — 独立卸载入口（实现稿 §3.3、§4.5.1；机制稿 §10.5）。

单文件、仅标准库、**不导入 wflib**。默认卸载只移除精确登记的发行资产与托管段，
保留项目数据、安装记录与 `/.wf-lock` 忽略行；`--purge` 属第三轮。
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import os
import secrets
import sys
import uuid

LOCK_MARK = b"wf-lock-v1\n"

# --- 维护标记（.wf/.runtime/maintenance.json；install/uninstall 获取/释放块一致，repair 只读/清理） ---
MAINTENANCE_REL = ".wf/.runtime/maintenance.json"
MAINTENANCE_SCHEMA = 1


def maintenance_path(root):
    return os.path.join(os.path.abspath(root), ".wf", ".runtime", "maintenance.json")


def maintenance_read(root):
    path = maintenance_path(root)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"__invalid__": True}
    return data if isinstance(data, dict) else {"__invalid__": True}


def maintenance_boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id", "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return None


def maintenance_alive(marker):
    if not isinstance(marker, dict) or marker.get("__invalid__"):
        return False
    pid = marker.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    boot = marker.get("boot_id")
    current = maintenance_boot_id()
    if boot and current and boot != current:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def maintenance_write(root, marker):
    path = maintenance_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(marker, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return marker


def maintenance_clear(root):
    try:
        os.remove(maintenance_path(root))
        return True
    except FileNotFoundError:
        return False


def maintenance_projection(marker, alive):
    """维护标记状态分类的唯一纯函数（四个入口保持同一文本块）。

    独立脚本（install/uninstall/repair）必须能在运行时损坏时单文件运行、不能导入 wflib；
    分类逻辑因此以同一文本块存在，由测试逐字一致与跨入口等价断言；读写/存活探测是
    各入口环境的薄包装，不再各自维护状态分类。
    """
    path = MAINTENANCE_REL
    if marker is None:
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": None, "marker": None, "path": path, "alive": False,
                "exits": []}
    if not isinstance(marker, dict) or marker.get("__invalid__"):
        return {"state": "corrupt", "status": "corrupt", "blocks_writes": True,
                "operation": None, "marker": None, "path": path, "alive": False,
                "exits": ["维护标记不可解析：不能自动清理；保留原文，由人核对后移走，不要删标记绕过"]}
    status = str(marker.get("status") or "").lower()
    if status in ("done", "finished", "completed"):
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": marker.get("operation"), "marker": marker,
                "path": path, "alive": False, "exits": []}
    if not status:
        state = "unknown"
        exits = ["维护标记状态未知：不能自动清理；保留原文，由人核对后决定重跑原维护或移走，不要删标记绕过"]
    elif alive:
        state = "active"
        exits = ["等维护结束（人跑完 upgrade/repair/uninstall）后再重试；维护期间不排队、不接管"]
    else:
        state = "interrupted"
        exits = ["上一次维护中断：重跑原维护命令续做；或运行 .wf/bin/repair.py 清理标记并保留现场"]
    return {"state": state, "status": state, "blocks_writes": True,
            "operation": marker.get("operation"), "marker": marker, "path": path,
            "alive": bool(alive), "exits": exits}


def maintenance_state(root):
    """维护标记事实投影（I/O 薄包装）：状态分类统一走 maintenance_projection。"""
    marker = maintenance_read(root)
    return maintenance_projection(marker, maintenance_alive(marker))
def maintenance_acquire(root, *, kind, preview_digest, head_before, scope, operation=None,
                        allow_interrupted=False):
    """取得维护标记；返回 (marker, problem)。problem 为 None 表示取得。

    `allow_interrupted=True`：同一条命令重跑即续做——沿用原 operation，只刷新持有进程事实；
    这是显式的重入，不把"PID 消失"当空闲。repair 走另一条路（清理中断标记）。
    """
    state = maintenance_state(root)
    if state["state"] == "corrupt":
        return None, {"code": "WF_RECORD_INVALID",
                      "message": "维护标记不可解析：不能自动清理；保留原文，交人核对后移走",
                      "facts": {"path": maintenance_path(root), "state": "corrupt",
                                "exits": state["exits"]}}
    if state["state"] != "normal":
        marker = state["marker"]
        if state["state"] == "active":
            return None, {"code": "WF_WRITER_BUSY",
                          "message": "维护标记仍被活动进程持有：等待其结束或按 facts 核对",
                          "facts": {"maintenance": marker, "state": "active",
                                    "exits": state["exits"]}}
        if state["state"] == "interrupted" and allow_interrupted:
            resumed = dict(marker)
            resumed.update({"pid": os.getpid(), "boot_id": maintenance_boot_id(),
                            "started_at": now_str(), "status": "running",
                            "resumed_from": marker.get("started_at")})
            maintenance_write(root, resumed)
            return resumed, None
        return None, {"code": "WF_WRITER_BUSY",
                      "message": ("上一次维护中断：重跑同一条命令续做；或运行 .wf/bin/repair.py 清理标记并保留现场"
                                  if state["state"] == "interrupted" else
                                  "维护标记状态未知：不能自动清理；保留原文，由人核对后决定重跑原维护或移走"),
                      "facts": {"maintenance": marker, "state": state["state"],
                                "maintenance_pending": True, "exits": state["exits"]}}
    operation_id = operation or f"{kind}-{uuid.uuid4().hex}"
    new = {"schema_version": MAINTENANCE_SCHEMA, "operation": operation_id,
           "kind": kind, "preview_digest": preview_digest, "head_before": head_before,
           "scope": scope or {}, "started_at": now_str(), "pid": os.getpid(),
           "boot_id": maintenance_boot_id(), "status": "running"}
    maintenance_write(root, new)
    return new, None


def maintenance_release(root, marker):
    """释放：删除标记；删除失败返回 False（调用方报事实，不假装成功）。"""
    return maintenance_clear(root)


def maintenance_abort_marker(root, marker, *, code, message, facts=None):
    updated = dict(marker or {})
    updated.update({"status": "aborting",
                    "abort": {"code": code, "message": message,
                              "facts": facts or {}, "at": now_str()}})
    maintenance_write(root, updated)
    return updated


# --- 维护标记结束 ---


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest_of(obj):
    return "sha256:" + hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def file_digest(path):
    try:
        with open(path, "rb") as handle:
            return "sha256:" + hashlib.sha256(handle.read()).hexdigest()
    except FileNotFoundError:
        return None


def now_str():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# --- 预览短指纹（与 repair.py 行为一致；由 build-wf-release.py --verify-token-parity 比对） ---


class PreviewToken:
    """预览确认（E1/E2：短指纹，不再打印随机长串）。

    指纹 = 本次预览摘要的前 8 位十六进制：同一份预览得同一个指纹，预览一变指纹就变。
    它只绑「本次预览摘要 + 本次过程」，重新预览即销毁；跨会话不恢复许可。
    真正的漂移防护仍在应用路径：确认后**在同一把锁内**重算预览并比对摘要
    （指纹只回答"确认的是哪一版预览"，不冒充防伪）。
    """

    def __init__(self):
        self._fingerprint = None
        self._digest = None

    def issue(self, preview):
        self._digest = digest_of(preview)
        derived = self._digest.split(":", 1)[-1][:8]
        self._fingerprint = derived
        return self._fingerprint

    def confirm(self, supplied):
        if self._fingerprint is None or self._digest is None:
            return False
        return secrets.compare_digest(str(supplied).strip().lower(), self._fingerprint)

    def digest(self):
        return self._digest

    def invalidate(self):
        self._fingerprint = None
        self._digest = None

    def revalidate(self, supplied):
        return self.confirm(supplied)


def preview_confirmation(preview_digest=None, fingerprint=None):
    """`--preview-digest <8位>` 或终端输入二选一（2026-12-11，R10）。

    两者都必须等于**本次预览指纹**：绑定"所批即所应用"。非交互且未给旗标时返回 None，
    由调用方给带回旗标提示的出口——不再要求"必须在 TTY 里重跑"。TTY 下可输入 `y`/`yes`
    确认当前这一版预览（归一为当前指纹），或直接输入 8 位指纹；非交互不接受 `y`。
    与另外两份自含脚本的同名助手逐字一致（副本是单文件自含契约，不合并）。
    """
    supplied = str(preview_digest or "").strip()
    if supplied:
        return supplied
    if not sys.stdin or not sys.stdin.isatty():
        return None
    sys.stdout.write("请输入预览指纹确认（输入 y 确认当前预览，或输入 8 位指纹）：")
    sys.stdout.flush()
    answer = sys.stdin.readline().strip()
    if fingerprint and answer.lower() in ("y", "yes"):
        return str(fingerprint)
    return answer


def _proc_start(pid):
    """只读 /proc 取进程启动时刻（第 22 字段）。

    comm 可含空格与括号（`prctl(PR_SET_NAME)`），必须从最后一个 `)` 之后切分；整行按
    空白切分会把 starttime 错位、把活进程误判成 PID 复用（2026-12-01 r1 审查 R1-01 的
    同一根因，独立入口按自含约束各自修正）。
    """
    try:
        with open(f"/proc/{int(pid)}/stat", "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read()
        close = raw.rindex(")")
        fields = raw[close + 2:].split()
    except (OSError, ValueError):
        return None
    return fields[19] if len(fields) > 19 else None


def _live_holder(path):
    """锁文件里登记的持锁者是否仍是同一进程；无登记返回 None。"""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return None
    body = text.split("\n", 1)[1] if "\n" in text else ""
    if not body.startswith("holder "):
        return None
    fields = dict(token.split("=", 1) for token in body.strip().split() if "=" in token)
    pid = fields.get("pid")
    if not pid:
        return None
    actual = _proc_start(pid)
    if actual is None:
        return {"pid": pid, "alive": False, "reason": "holder process not running"}
    if fields.get("start") not in (None, "unknown", actual):
        return {"pid": pid, "alive": False, "reason": "pid reused by another process"}
    return {"pid": pid, "alive": True, "start": actual}


class Lock:
    """最小互斥：与 wf.py 同一锁对象语义（排他创建、未知内容不认领）。"""

    def __init__(self, root):
        self.path = os.path.join(os.path.abspath(root), ".wf-lock")
        self.fd = None

    def __enter__(self):
        created = False
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
            created = True
        except FileExistsError:
            try:
                self.fd = os.open(self.path, os.O_RDWR)
            except OSError as exc:
                raise RuntimeError(f"cannot open lock: {exc}") from exc
        except OSError as exc:
            raise RuntimeError(f"cannot open lock: {exc}") from exc
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(self.fd)
            self.fd = None
            raise RuntimeError(f"lock busy: {exc}") from exc
        content = os.pread(self.fd, len(LOCK_MARK) + 1, 0)
        if created:
            if content:
                self._abandon("lock object appeared during exclusive creation")
            os.pwrite(self.fd, LOCK_MARK, 0)
            os.fsync(self.fd)
        elif not content.startswith(LOCK_MARK):
            # 既有空锁文件属初始化未完成、未知内容属不可识别：交人核实，不认领
            self._abandon("lock mark empty or unknown (initialization unfinished)")
        return self

    def _abandon(self, reason):
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)
        self.fd = None
        raise ValueError(reason)

    def __exit__(self, exc_type, exc, tb):
        if self.fd is not None:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
        return False


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None
    except ValueError:
        return {"__invalid__": True}


def write_json(path, value):
    tmp = path + ".wf-tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_maintenance_journal(root, receipt):
    """提交层回执：`.wf/install/maintenance.jsonl`（append-only，与 install/repair 同形）。"""
    path = os.path.join(os.path.abspath(root), ".wf", "install", "maintenance.jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(receipt, ensure_ascii=False, sort_keys=True) + "\n")
    return receipt


def blocker(code, message, facts=None, json_mode=False):
    payload = {"ok": False, "code": code, "next": message, "facts": facts or {}}
    if json_mode:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    else:
        sys.stdout.write(f"BLOCKED  {code}\n{message}\n")
        if facts:
            sys.stdout.write("事实: " + json.dumps(facts, ensure_ascii=False, sort_keys=True) + "\n")
    return 1


def ok(message, facts=None, json_mode=False):
    if json_mode:
        sys.stdout.write(json.dumps({"ok": True, "code": "WF_OK", "message": message, "facts": facts or {}},
                                    ensure_ascii=False, sort_keys=True) + "\n")
    else:
        sys.stdout.write(message + "\n")
    return 0


def resolve(root, relative):
    return os.path.join(os.path.abspath(root), *relative.split("/"))


# release_only 只存在于发行树、不落目标项目：出现在待删集合里属清单异常之外的正常登记
ASSET_CLASSES = ("project_wf", "skill_root", "host_hook")

HOOK_SCRIPT_RELATIVE = ".codex/hooks/wf-session-identity.py"


def _hooks_entry_matches(entry, script_name):
    hooks = entry.get("hooks") if isinstance(entry, dict) else None
    if not isinstance(hooks, list):
        return False
    return any(isinstance(hook, dict) and script_name in str(hook.get("command") or "")
               for hook in hooks)


def remove_hooks_json_entry(project_root, script_name=HOOK_SCRIPT_RELATIVE):
    """W3-2：卸载对称移除——只删命令串引用本脚本的条目；空列表保留文件结构（用户文件不删）。

    返回移除的条目数；hooks.json 文件本身不删（还可能承载用户其他条目；空对象也留给宿主）。
    """
    path = os.path.join(os.path.abspath(project_root), ".codex", "hooks.json")
    if not os.path.isfile(path):
        return 0
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return 0
    if not isinstance(data, dict) or not isinstance(data.get("hooks"), dict):
        return 0
    removed = 0
    for event, entries in list(data["hooks"].items()):
        if not isinstance(entries, list):
            continue
        kept = []
        for entry in entries:
            members = (entry.get("hooks") if isinstance(entry, dict) else None)
            if not isinstance(members, list) or not any(
                    isinstance(member, dict) and script_name in str(member.get("command") or "")
                    for member in members):
                kept.append(entry)
                continue
            # 所有权边界是**具体成员**，不是整个 entry：一个 entry 里可能同时放着用户自己的
            # 命令（`{"hooks": [我们的, 用户的]}`），整组删除会把用户配置一起带走
            # （2026-11-23 九轮复审 b-3）。只摘掉引用本脚本的成员；摘空才丢弃该 entry。
            remaining = [member for member in members
                         if not (isinstance(member, dict)
                                 and script_name in str(member.get("command") or ""))]
            removed += len(members) - len(remaining)
            if remaining:
                updated = dict(entry)
                updated["hooks"] = remaining
                kept.append(updated)
        data["hooks"][event] = kept          # 空列表保留结构：用户文件不删
    if removed:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    return removed

NON_DEPLOYED_CLASSES = ("release_only",)


class AssetBoundary(Exception):
    """清单登记的资产越界或不可解释：整批拒绝（设计稿 §7.3）。"""

    def __init__(self, problems):
        super().__init__("asset boundary rejected")
        self.problems = problems


def _safe_relative(relative):
    """清单里的目标必须是仓库相对路径：无绝对、无 ..、无空段（设计稿 §7.3）。"""
    if not isinstance(relative, str) or not relative:
        return False
    if relative.startswith("/") or "\\" in relative or ":" in relative.split("/")[0]:
        return False
    for part in relative.split("/"):
        if part in ("", ".", ".."):
            return False
    return True


def _resolve_location(path):
    """规范落点：解析现有祖先符号链接与 `..`，尚不存在的末段按组件拼接。"""
    raw = os.path.abspath(str(path))
    current = os.sep
    for part in [item for item in raw.split(os.sep) if item]:
        if part == ".":
            continue
        if part == "..":
            current = os.path.dirname(current)
            continue
        nxt = os.path.join(current, part)
        if os.path.islink(nxt):
            if not os.path.exists(nxt):
                raise ValueError(f"path component is a broken symlink: {nxt}")
            current = os.path.realpath(nxt)
        else:
            current = nxt
    return os.path.normpath(current)


def _contains(base, path):
    return path == base or path.startswith(base + os.sep)


def collect_targets(root, installation, manifest):
    """按清单精确登记返回 (project 路径, skill 根路径) 两组；任一越界条目不解释直接拒绝。

    两层包含关系与 install.py 同构：项目→基址、基址/项目→资产实际落点。历史绝对
    root_ref 若仍在项目内则允许；项目外记录明确拒绝（不改历史记录、不删外部资产）。
    """
    project = []
    skills = []
    problems = []
    roots = installation.get("roots") or []
    project_root = os.path.abspath(root)
    try:
        project_real = _resolve_location(project_root)
    except ValueError as exc:
        raise AssetBoundary([{"reason": "project root has a broken symlink", "detail": str(exc)}]) from exc
    for asset in manifest.get("assets") or []:
        if not isinstance(asset, dict):
            problems.append({"reason": "asset entry is not an object"})
            continue
        target_class = asset.get("target_class")
        relative = asset.get("target_relative")
        if target_class in NON_DEPLOYED_CLASSES:
            continue  # 发行侧资产，目标项目无对应落点
        if target_class not in ASSET_CLASSES:
            problems.append({"reason": "unknown asset class", "target_class": target_class})
            continue
        if not _safe_relative(relative):
            problems.append({"reason": "asset path is not a safe relative path", "path": relative})
            continue
        if target_class in ("project_wf", "host_hook"):
            # W3-2（三轮）：host_hook 落点在项目内（.codex/hooks/…），与 project_wf 同判
            resolved = resolve(project_root, relative)
            try:
                resolved_real = _resolve_location(resolved)
            except ValueError as exc:
                problems.append({"reason": "asset has a broken symlink", "path": relative,
                                 "detail": str(exc)})
                continue
            if not _contains(project_real, resolved_real):
                problems.append({"reason": "asset resolves outside the project root", "path": relative,
                                 "resolved": resolved_real, "project": project_real})
                continue
            project.append(relative)
        elif target_class == "skill_root":
            for root_ref in roots:
                if not isinstance(root_ref, str) or not root_ref:
                    problems.append({"reason": "skill root reference invalid", "root": root_ref})
                    continue
                base = root_ref if os.path.isabs(root_ref) else os.path.join(project_root, root_ref)
                try:
                    base_real = _resolve_location(base)
                except ValueError as exc:
                    problems.append({"reason": "skill root has a broken symlink", "root": root_ref,
                                     "detail": str(exc)})
                    continue
                if not _contains(project_real, base_real):
                    problems.append({"reason": "skill root resolves outside the project root",
                                     "root": root_ref, "resolved": base_real,
                                     "project": project_real})
                    continue
                candidate = os.path.join(base, *relative.split("/"))
                try:
                    candidate_real = _resolve_location(candidate)
                except ValueError as exc:
                    problems.append({"reason": "asset has a broken symlink", "path": relative,
                                     "root": root_ref, "detail": str(exc)})
                    continue
                if not _contains(base_real, candidate_real) \
                        or not _contains(project_real, candidate_real):
                    problems.append({"reason": "asset resolves outside its skill root/project",
                                     "path": relative, "root": root_ref,
                                     "resolved": candidate_real})
                    continue
                skills.append(candidate)
    if problems:
        raise AssetBoundary(problems)
    return sorted(set(project)), sorted(set(skills))


def managed_bounds(manifest, text):
    managed = manifest.get("gitignore_managed") or {}
    begin = managed.get("begin_marker", "# wf-managed-v1")
    end = managed.get("end_marker", "# wf-managed-end")
    lines = text.splitlines()
    if begin not in lines or end not in lines:
        return None
    return lines.index(begin), lines.index(end)


def main(argv=None):
    parser = argparse.ArgumentParser(description="wf 独立卸载（默认保留数据；缺省取当前目录为项目根）")
    parser.add_argument("--project", required=False,
                        help="项目根绝对路径（可选）；缺省取 WF_PROJECT_ROOT，再缺省取当前目录")
    parser.add_argument("--purge", action="store_true")
    parser.add_argument("--preview-digest", default=None,
                        help="预览回显的指纹（8 位十六进制）：与终端输入二选一，绑定本次预览")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = args.project or os.environ.get("WF_PROJECT_ROOT") or os.getcwd()
    if not os.path.isabs(root) or not os.path.isdir(root):
        return blocker("WF_PATH_INVALID",
                       "项目根不可确认：--project 可选，缺省用当前目录；给定时须为已存在的绝对路径",
                       {"project": root, "cwd": os.getcwd()}, args.json)
    if args.purge:
        return blocker("WF_CAPABILITY_UNAVAILABLE",
                       "purge 属第三轮交付；当前只做开发态退出（保留数据）",
                       {"round": 3, "capability": "uninstall --purge (D37)"}, args.json)

    installation = read_json(os.path.join(root, ".wf/install/installation.json"))
    if not isinstance(installation, dict) or "__invalid__" in installation:
        return blocker("WF_ASSET_DECISION", "安装记录缺失或不可解析：不按目录形状猜删", {"target": root}, args.json)
    manifest_path = os.path.join(root, ".wf/install/release-manifest.json")
    manifest = read_json(manifest_path)
    if not isinstance(manifest, dict) or "__invalid__" in manifest:
        return blocker("WF_ASSET_DECISION", "运行期清单缺失或不可解析：不猜删", {"target": root}, args.json)
    # 清单须与安装登记一致：独立入口自带一次核对，不依赖运行时兜底（设计稿 §7.2）
    recorded = installation.get("manifest_digest")
    actual = file_digest(manifest_path)
    if not isinstance(recorded, str) or not recorded:
        # 缺少摘要就没有"该清单确为本机安装清单"的依据：不猜所有权，直接阻断
        return blocker("WF_ASSET_DECISION", "安装记录缺少清单摘要：无法确认清单归属，不删除任何资产",
                       {"recorded": recorded, "manifest": manifest_path}, args.json)
    if recorded != actual:
        return blocker("WF_ASSET_DECISION", "清单摘要与安装登记不一致：不按被改动的清单删",
                       {"recorded": recorded, "actual": actual}, args.json)

    try:
        project_targets, skill_targets = collect_targets(root, installation, manifest)
    except AssetBoundary as exc:
        return blocker("WF_ASSET_DECISION", "清单登记的资产越界或不可解释：整批拒绝，不删任何文件",
                       {"problems": exc.problems}, args.json)
    expected = {}
    for asset in manifest.get("assets") or []:
        target_class = asset.get("target_class")
        if target_class in ("project_wf", "host_hook"):
            expected[asset["target_relative"]] = asset.get("digest")
        elif target_class == "skill_root":
            for root_ref in installation.get("roots") or []:
                base = root_ref if os.path.isabs(root_ref) else os.path.join(os.path.abspath(root), root_ref)
                expected[os.path.join(base, *asset["target_relative"].split("/"))] = asset.get("digest")
    existing_project = [rel for rel in project_targets if os.path.exists(resolve(root, rel))]
    existing_skills = [path for path in skill_targets if os.path.exists(path)]
    deviations = []
    for rel in existing_project:
        path = resolve(root, rel)
        if expected.get(rel) and file_digest(path) != expected[rel]:
            deviations.append({"path": rel, "reason": "local content differs from release"})
    for path in existing_skills:
        if expected.get(path) and file_digest(path) != expected[path]:
            deviations.append({"path": path, "reason": "local content differs from release"})
    registered = set(existing_project) | set(existing_skills)
    unknown = []
    for directory in {os.path.dirname(item) for item in list(registered) if not os.path.isabs(item)}:
        absolute = resolve(root, directory) if directory else os.path.abspath(root)
        if not os.path.isdir(absolute):
            continue
        for name in sorted(os.listdir(absolute)):
            candidate = os.path.join(directory, name) if directory else name
            if candidate not in registered and os.path.isfile(resolve(root, candidate)):
                unknown.append(candidate)
    gitignore_path = os.path.join(os.path.abspath(root), ".gitignore")
    gitignore_text = ""
    if os.path.isfile(gitignore_path):
        with open(gitignore_path, "r", encoding="utf-8") as handle:
            gitignore_text = handle.read()
    bounds = managed_bounds(manifest, gitignore_text)

    preview_digests = {}
    for rel in existing_project:
        preview_digests[rel] = file_digest(resolve(root, rel))
    for path in existing_skills:
        preview_digests[path] = file_digest(path)

    preview = {
        "operation": "uninstall",
        "target_root": os.path.abspath(root),
        "release_identity": {"release_ref": installation.get("release_ref"),
                             "version": installation.get("version"),
                             "manifest_digest": installation.get("manifest_digest")},
        "selected_paths": existing_project + existing_skills,
        "deviations": deviations,
        "unknown_files": sorted(unknown),
        "intended_after": "移除与发行一致的登记资产与托管段；本地偏离与未知文件默认保留并逐项报告",
        "gitignore_segment": "present" if bounds else "absent",
        "lock_retained": os.path.exists(os.path.join(os.path.abspath(root), ".wf-lock")),
    }
    token = PreviewToken()
    issued = token.issue(preview)
    lines = [
        "wf 卸载预览（未写入任何文件）",
        f"目标：{os.path.abspath(root)}",
        f"发行：{installation.get('release_ref')} / {installation.get('version')}",
        f"将移除的 .wf/ 资产：{len(existing_project) - len([d for d in deviations if not os.path.isabs(d['path'])])} 个",
        f"将移除的 skill 副本：{len(existing_skills) - len([d for d in deviations if os.path.isabs(d['path'])])} 个",
        f"本地偏离（默认保留，不删除）：{len(deviations)} 项",
        *[f"  - {item['path']}（{item['reason']}）" for item in deviations[:20]],
        f"同目录未知文件（不认领、不删除）：{len(unknown)} 项",
        *[f"  - {item}" for item in sorted(unknown)[:20]],
        f"托管段：{'将移除（保留 /.wf-lock 裸行）' if bounds else '不存在'}",
        "保留：.wf/ 项目数据、.wf/install/、.wf-lock、/.wf-lock 忽略行",
    f"预览摘要：{token.digest()}",
    f"预览指纹：{issued}",    ]
    if not args.json:
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()
    if not args.apply:
        if not args.json:
            sys.stdout.write("确认无 wf 进程后，加 --apply 重跑并带上 --preview-digest <预览指纹>（人用终端也可交互输入）。\n")
            sys.stdout.flush()
        return ok("", {"preview": preview, "token_digest": token.digest(),
                       "preview_fingerprint": issued}, args.json)
    if args.json:
        supplied = str(getattr(args, "preview_digest", None) or "").strip() or None
    else:
        supplied = preview_confirmation(getattr(args, "preview_digest", None), issued)
    if supplied is None:
        return blocker("WF_SEMANTIC_DECISION",
                       "确认动作须由人给出：带 `--preview-digest <预览指纹>` 重跑，或在 TTY 交互输入",
                       {"reason": "no confirmation supplied", "preview_digest": token.digest()}, args.json)
    if not token.confirm(supplied):
        return blocker("WF_PREVIEW_STALE", "预览指纹不匹配或预览已失效（需在同一进程重新预览）", {}, args.json)

    try:
        with Lock(root):
            # 消费存活探测：登记的持锁者仍活着就不能清空写权（人工确认不能替代存活事实）
            live = _live_holder(os.path.join(root, ".wf-lock"))
            if live and live.get("alive"):
                return blocker("WF_WRITER_BUSY",
                               "旧写者进程仍存活：停止该会话后重新预览",
                               {"holder": live}, args.json)
            # 确认后在同一把锁内重新解析根并整批复核：根身份/选中集合变了即失效（机制稿 §10.3）
            try:
                relisted_project, relisted_skills = collect_targets(root, installation, manifest)
            except AssetBoundary as exc:
                return blocker("WF_PREVIEW_STALE",
                               "确认后重新解析根发现资产越界：预览失效，不删除任何文件",
                               {"problems": exc.problems[:20]}, args.json)
            if sorted(relisted_project + relisted_skills) != sorted(project_targets + skill_targets):
                return blocker("WF_PREVIEW_STALE",
                               "确认后技能根/资产落点与预览不一致：请重新预览",
                               {"preview": sorted(project_targets + skill_targets),
                                "current": sorted(relisted_project + relisted_skills)}, args.json)
            now_project = [rel for rel in relisted_project if os.path.exists(resolve(root, rel))]
            now_skills = [path for path in relisted_skills if os.path.exists(path)]
            if sorted(now_project + now_skills) != sorted(preview["selected_paths"]):
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后资产集合与预览不一致，请重新预览",
                               {"preview_selected": len(preview["selected_paths"]),
                                "current_selected": len(now_project + now_skills)},
                               args.json)
            # 内容也要重核：删除/保留的判断基于预览时的指纹，确认期间被改动就不能按旧计划删
            now_expected = {}
            for asset in manifest.get("assets") or []:
                target_class = asset.get("target_class")
                if target_class in ("project_wf", "host_hook"):
                    now_expected[asset["target_relative"]] = asset.get("digest")
                elif target_class == "skill_root":
                    for root_ref in installation.get("roots") or []:
                        base = root_ref if os.path.isabs(root_ref) else os.path.join(os.path.abspath(root), root_ref)
                        now_expected[os.path.join(base, *asset["target_relative"].split("/"))] = asset.get("digest")
            changed = []
            for rel in now_project + now_skills:
                path = resolve(root, rel) if not os.path.isabs(rel) else rel
                if not os.path.exists(path):
                    continue
                # 只判「确认期间是否变过」：拿预览时的指纹比，不拿发行摘要（否则既有偏离会被误判）
                if preview_digests.get(rel) != file_digest(path):
                    changed.append({"path": rel, "reason": "content changed after preview"})
            gitignore_now = ""
            gitignore_path = os.path.join(os.path.abspath(root), ".gitignore")
            if os.path.isfile(gitignore_path):
                with open(gitignore_path, "r", encoding="utf-8") as handle:
                    gitignore_now = handle.read()
            if changed or gitignore_now != gitignore_text:
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后文件内容或 .gitignore 与预览不一致，请重新预览",
                               {"changed_content": changed,
                                "gitignore_changed": gitignore_now != gitignore_text},
                               args.json)
            # 机制稿 §10.5：维护标记是唯一持有事实；卸载结束后释放并留下可核回执
            marker, marker_problem = maintenance_acquire(
                root, kind="uninstall", preview_digest=token.digest(),
                head_before=None, scope={"maintenance": "uninstall"},
                allow_interrupted=True)
            if marker_problem:
                return blocker(marker_problem["code"], marker_problem["message"],
                               marker_problem["facts"], args.json)
            operation_id = marker["operation"]
            removed = []
            preserved = []
            deviating = {item["path"] for item in deviations}
            for rel in existing_project:
                if rel in deviating:
                    preserved.append({"path": rel, "reason": "local deviation"})
                    continue
                path = resolve(root, rel)
                expected_digest = file_digest(path)
                os.remove(path)
                removed.append({"path": rel, "digest": expected_digest})
            for path in existing_skills:
                if path in deviating:
                    preserved.append({"path": path, "reason": "local deviation"})
                    continue
                digest = file_digest(path)
                os.remove(path)
                try:
                    os.rmdir(os.path.dirname(path))
                except OSError:
                    pass
                removed.append({"path": path, "digest": digest})
            # W3-2：host_hook 资产已删 ⇒ 对称移除 hooks.json 里引用本脚本的条目
            _hook_assets = [asset for asset in manifest.get("assets") or []
                            if isinstance(asset, dict)
                            and asset.get("target_class") == "host_hook"
                            and asset.get("platform") == "codex"]
            if _hook_assets:
                remove_hooks_json_entry(root)
            # 托管段：移除整段，保留 /.wf-lock 裸行
            if bounds:
                lines = gitignore_text.splitlines()
                start, end = bounds
                kept = lines[:start] + lines[end + 1:]
                has_bare = any(line.strip() == "/.wf-lock" for line in kept)
                if not has_bare:
                    kept.insert(start, "/.wf-lock")
                with open(gitignore_path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write("\n".join(kept).rstrip("\n") + "\n")
            # 空目录清理（只清空目录，不删数据）
            for rel in sorted({os.path.dirname(item) for item in existing_project}, key=len, reverse=True):
                directory = resolve(root, rel) if rel else None
                if directory and os.path.isdir(directory) and not os.listdir(directory):
                    try:
                        os.rmdir(directory)
                    except OSError:
                        pass
            note_path = os.path.join(root, ".wf/install/recovery.md")
            if os.path.isfile(note_path):
                with open(note_path, "a", encoding="utf-8") as handle:
                    handle.write(f"\n\n卸载记录：{now_str()} 已移除 {len(removed)} 个发行资产；"
                                 "数据、安装记录与锁保留。\n")
            # 释放维护标记并记录回执：changes 只列**真正被删掉**的路径（偏离项不算）
            lock_removed = False
            lock_path = os.path.join(os.path.abspath(root), ".wf-lock")
            try:
                os.remove(lock_path)
                lock_removed = True
            except FileNotFoundError:
                lock_removed = False
            except OSError:
                lock_removed = False
            receipt = {
                "operation": operation_id,
                "kind": "uninstall",
                "preview_digest": token.digest(),
                "head_before": None,
                "changes": [{"path": item["path"], "before": item.get("digest"), "after": None}
                            for item in removed],
                "receipt_git_state": {"head": None, "tracked_paths": len(removed)},
                "result": "applied_pending_commit",
                "disposition": {
                    "kind": "uninstall",
                    "decision": {"choice": "uninstall", "source": "human:terminal",
                                 "at": now_str()},
                    "evidence": {"removed": len(removed), "assets_absent": True},
                },
                "lock_removed": lock_removed,
            }
            append_maintenance_journal(root, receipt)
            maintenance_release(root, marker)
    except RuntimeError as exc:
        return blocker("WF_WRITER_BUSY", str(exc), {"target": root}, args.json)
    except ValueError as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}（按 facts 核对；不自动覆盖或删除锁文件）",
                       {"target": root, "lock": os.path.join(os.path.abspath(root), ".wf-lock")}, args.json)

    message = "\n".join([
        "OK  WF_OK",
        f"已移除发行资产：{len(removed)} 个",
        f"保留本地偏离：{len(preserved)} 项（逐项见报告；如需删除请先备份后手工处理）",
        "已保留：.wf/ 项目数据、.wf/install/、.wf-lock",
        "已保留 .gitignore 中的 /.wf-lock 裸行（段外）",
        "已列出但未认领：同目录未知文件（不删除、不改名）",
        "锁生命周期：确认无活动维护标记且无持锁进程后，uninstall 自动删除 .wf-lock；异常时按 facts 核对",
    ])
    return ok(message, {"removed": removed, "preserved": preserved,
                        "unknown_files": sorted(unknown), "lock_retained": True}, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
