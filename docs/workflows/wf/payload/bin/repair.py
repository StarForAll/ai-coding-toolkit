#!/usr/bin/env python3
"""repair.py — 独立受控修复入口（实现稿 §3.3、§4.5.1；机制稿 §5.4）。

单文件、仅标准库、**不导入 wflib**：坏运行时下仍可达。
预览 → 终端短指纹 → 同锁重核 → 受控应用 → 回执。支持清理中断的维护标记
与按人指定来源恢复记录（--restore/--from）；不读、不改 writer 或旧会话绑定文件。
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess
import stat
import tempfile
import shutil
import sys

LOCK_MARK = b"wf-lock-v1\n"

# --- 维护标记（.wf/.runtime/maintenance.json；install/uninstall/repair 共用；wflib 同形） ---
MAINTENANCE_REL = ".wf/.runtime/maintenance.json"
MAINTENANCE_SCHEMA = 2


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


def maintenance_projection(marker, alive=False):
    """维护标记的简化投影：只有 normal / pending / corrupt。

    2026-12-21 产品裁决：删除 active/interrupted/unknown 四态与 boot_id/PID 存活探测；
    标记存在即表示上一次维护未完成，写入命令阻断并给出“重跑原命令/repair 清理”两个出口。
    旧 schema=1 的 done 标记兼容为 normal（避免升级后旧残留挡住业务）。
    """
    path = MAINTENANCE_REL
    if marker is None:
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": None, "marker": None, "path": path, "alive": False,
                "exits": []}
    if not isinstance(marker, dict) or marker.get("__invalid__"):
        return {"state": "corrupt", "status": "corrupt", "blocks_writes": True,
                "operation": None, "marker": None, "path": path, "alive": False,
                "exits": ["维护标记不可解析：不能自动清理；运行 .wf/bin/repair.py 预览，确认后备份并隔离"]}
    if marker.get("schema_version") == 1 and str(marker.get("status") or "").lower() in (
            "done", "finished", "completed"):
        return {"state": "normal", "status": "ok", "blocks_writes": False,
                "operation": marker.get("operation"), "marker": marker,
                "path": path, "alive": False, "exits": []}
    return {"state": "pending", "status": "pending", "blocks_writes": True,
            "operation": marker.get("operation"), "marker": marker, "path": path,
            "alive": False,
            "exits": ["上一维护未完成：重跑原维护命令续做（同一命令会沿用原操作）；"
                      "或运行 .wf/bin/repair.py 预览，确认后备份并清理标记"]}


def maintenance_state(root):
    """维护标记事实投影（I/O 薄包装）：状态分类统一走 maintenance_projection。"""
    return maintenance_projection(maintenance_read(root), False)


def maintenance_acquire(root, *, kind, preview_digest, head_before, scope, operation=None,
                        allow_interrupted=False):
    """取得维护标记；返回 (marker, problem)。标记存在且同 kind 的重跑可显式续做。

    不探测 PID/boot_id；同 kind 的重跑即视为原维护的显式续做，其他入口只能走 repair
    清理或明确重跑原命令。
    """
    marker = maintenance_read(root)
    if marker is not None and (not isinstance(marker, dict) or marker.get("__invalid__")):
        return None, {"code": "WF_RECORD_INVALID",
                      "message": "维护标记不可解析：运行 .wf/bin/repair.py 预览，确认后备份并隔离",
                      "facts": {"path": maintenance_path(root), "state": "corrupt",
                                "exits": maintenance_projection(marker)["exits"]}}
    if marker:
        if allow_interrupted and marker.get("kind") == kind:
            resumed = dict(marker)
            resumed.update({"schema_version": MAINTENANCE_SCHEMA,
                            "started_at": now_str(),
                            "resumed_from": marker.get("started_at")})
            maintenance_write(root, resumed)
            return resumed, None
        return None, {"code": "WF_WRITER_BUSY",
                      "message": "上一维护未完成：重跑原维护命令续做，或运行 repair 清理标记",
                      "facts": {"maintenance": marker, "state": "pending",
                                "maintenance_pending": True,
                                "kind": marker.get("kind"),
                                "exits": maintenance_projection(marker)["exits"]}}
    operation_id = operation or f"{kind}-{uuid.uuid4().hex}"
    new = {"schema_version": MAINTENANCE_SCHEMA, "operation": operation_id,
           "kind": kind, "preview_digest": preview_digest, "head_before": head_before,
           "scope": scope or {}, "started_at": now_str()}
    maintenance_write(root, new)
    return new, None


def maintenance_release(root, marker):
    """释放：删除标记；删除失败返回 False（调用方报事实，不假装成功）。"""
    return maintenance_clear(root)


def maintenance_abort_marker(root, marker, *, code, message, facts=None):
    updated = dict(marker or {})
    updated.update({"schema_version": MAINTENANCE_SCHEMA,
                    "last_error": {"code": code, "message": message,
                                   "facts": facts or {},
                                   "at": now_str()}})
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


# --- 预览短指纹（与 uninstall.py 行为一致；由 build-wf-release.py --verify-token-parity 比对） ---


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


# --- 最小互斥（与 wf.py 同一锁对象语义） ---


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


def recognizable_mark(content):
    """固定标记的前缀可补写；只有登记的 holder 行可以跟在完整标记后。"""
    if LOCK_MARK.startswith(content):
        return True
    return (content.startswith(LOCK_MARK)
            and re.fullmatch(rb"holder pid=[0-9]+ start=(?:[0-9]+|unknown)\n",
                             content[len(LOCK_MARK):]) is not None)


class Lock:
    """保留同一 inode，取得 flock 后才允许应用预览中的修复。"""

    def __init__(self, root, recover=False):
        self.path = os.path.join(root, ".wf-lock")
        self.recover = recover
        self.fd = None

    def _check_uninstall(self):
        # 旧版卸载会在关闭原锁 fd 前移除其路径，再写回执并清标记。
        # 新 inode 上的 flock 无法排除这段卸载，仍须尊重原维护进程线索。
        marker = maintenance_read(os.path.dirname(self.path))
        if marker and marker.get("kind") == "uninstall":
            raise RuntimeError("卸载维护标记未完成；等原卸载结束或明确清理标记后再试")

    def __enter__(self):
        if not os.path.exists(self.path):
            self._check_uninstall()
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
            info = os.fstat(self.fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("lock object is not a regular file")
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError(f"lock busy: {exc}") from exc
            current = os.stat(self.path, follow_symlinks=False)
            if (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino):
                raise ValueError("lock object replaced during acquire")
            self._check_uninstall()
            mark = os.pread(self.fd, 256, 0)
            if LOCK_MARK.startswith(mark):
                if not self.recover:
                    self.reset_mark()
            elif not self.recover and not recognizable_mark(mark):
                raise ValueError("unknown lock mark; run repair without --restore first")
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def reset_mark(self):
        os.pwrite(self.fd, LOCK_MARK, 0)
        os.ftruncate(self.fd, len(LOCK_MARK))
        os.fsync(self.fd)

    def __exit__(self, exc_type, exc, tb):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        return False


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=_restore_pairs, parse_constant=_restore_constant)
    except FileNotFoundError:
        return None
    except ValueError:
        return {"__invalid__": True}


def write_bytes(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".wf-repair-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(path, value):
    data = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    write_bytes(path, data.encode("utf-8"))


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


PROJECT_CONFIG = ".wf/project-config.json"
LOCK_REL = ".wf-lock"


def repair_file(root, relative):
    """修复对象只接受项目内普通文件，包括不存在的路径。"""
    path = os.path.join(root, relative)
    if os.path.realpath(path) != path:
        raise ValueError(f"{relative}: 不修复符号链接")
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return path
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"{relative}: 修复对象必须是普通文件且只有一个硬链接")
    return path


def lock_busy(root):
    """只读探测实际 flock，文件里的 PID 仅供定位。"""
    path = repair_file(root, LOCK_REL)
    try:
        with open(path, "rb") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except FileNotFoundError:
        pass
    return False


def build_preview(root, unset_python):
    lock_path = repair_file(root, LOCK_REL)
    try:
        with open(lock_path, "rb") as stream:
            mark = stream.read(256)
    except FileNotFoundError:
        mark = b""
    repair_file(root, MAINTENANCE_REL)
    marker = maintenance_read(root)
    # 应用时真实 flock 是互斥依据。预览单独回显即时持锁事实，不写入确认摘要。
    state = maintenance_projection(marker, False)
    relative = None
    intended = "没有待修复的锁或维护标记"
    if not recognizable_mark(mark):
        relative = LOCK_REL
        intended = "备份未知锁原文，在同一 inode 上重建标记"
    elif state["blocks_writes"]:
        relative = MAINTENANCE_REL
        intended = "维护标记不能自动清理；确认后备份原文并隔离，必要时先续做原维护"
    elif unset_python:
        config = read_json(repair_file(root, PROJECT_CONFIG))
        if (not isinstance(config, dict) or type(config.get("schema_version")) is not int
                or config["schema_version"] != 1):
            raise ValueError("项目配置无法单独移除 python_executable；"
                             "请用 --restore .wf/project-config.json --from <已核实的配置文件> 预览")
        if "python_executable" in config:
            relative = PROJECT_CONFIG
            intended = "备份项目配置并移除 python_executable；后续按已配置全局键或系统 python3 解析"
        else:
            intended = "项目 python_executable 已未设置"
    return {
        "operation": "repair-unset-python" if unset_python else "repair",
        "target_root": root,
        "maintenance_state": {key: state[key] for key in ("state", "operation", "blocks_writes")},
        "selected_paths": [relative] if relative else [],
        "before": file_digest(os.path.join(root, relative)) if relative else None,
        "intended_after": intended,
    }


def apply_recovery(root, preview, json_mode, held):
    paths = preview["selected_paths"]
    if not paths:
        held.reset_mark()
        return ok(f"OK  WF_OK\n{preview['intended_after']}", {"state": "normal"}, json_mode)
    relative = paths[0]
    target = repair_file(root, relative)
    with open(target, "rb") as stream:
        data = stream.read()
    if "sha256:" + hashlib.sha256(data).hexdigest() != preview["before"]:
        return blocker("WF_PREVIEW_STALE", "修复对象已变化，请重新预览", {"path": relative}, json_mode)
    operation = f"repair-{secrets.token_hex(8)}"
    backup_root = os.path.join(root, ".wf/.runtime/repair-backups")
    if os.path.realpath(backup_root) != backup_root:
        raise ValueError("修复备份目录不得经过符号链接")
    os.makedirs(backup_root, mode=0o700, exist_ok=True)
    backup_dir = tempfile.mkdtemp(prefix=operation + "-", dir=backup_root)
    backup = os.path.join(backup_dir, os.path.basename(relative))
    write_bytes(backup, data)
    # receipt 是本次确认的恢复材料。先持久化原文和确认内容，再变更任何目标。
    write_json(os.path.join(backup_dir, "preview.json"), preview)
    held.reset_mark()
    if relative == PROJECT_CONFIG:
        config = json.loads(data)
        del config["python_executable"]
        write_json(target, config)
    elif relative == MAINTENANCE_REL:
        os.unlink(target)
    problem = None
    if relative != LOCK_REL:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root,
                              capture_output=True, text=True, check=False)
        problem = _append_ledger(root, operation, [{
            "path": relative, "before": preview["before"], "after": file_digest(target)}],
            head_before=head.stdout.strip() if head.returncode == 0 else None)
    if problem:
        write_bytes(target, data)
        return blocker("WF_RECORD_INVALID", f"维护回执登记失败，已恢复原文：{problem}",
                       {"path": relative, "backup": backup}, json_mode)
    next_step = ("按全局键或系统 python3 重试原命令；新增项目键仍走 baseline-apply"
                 if relative == PROJECT_CONFIG else "重试原命令；如仍有维护阻断，请重新预览 repair")
    return ok(f"OK  WF_OK\n修复已应用，原文备份：{backup}\n{next_step}",
              {"operation": operation, "state": preview["maintenance_state"]["state"],
               "path": relative, "backup": backup, "next": next_step}, json_mode)


RECORD_SUFFIXES = (
    ".wf/workflow-runs/",
)


def _inside_root(root, relative):
    """目标必须是项目根内的真实路径，且落在允许的修复记录类别内。"""
    if not isinstance(relative, str) or not relative.strip():
        return None, "路径为空"
    norm = os.path.normpath(relative.strip()).replace(os.sep, "/")
    if norm.startswith("../") or norm.startswith("/") or norm in ("..", "."):
        return None, "路径必须相对项目根且不得越出"
    allowed = norm == PROJECT_CONFIG
    if norm.startswith(".wf/tasks/") and norm.endswith("/task.json"):
        allowed = True
    if any(norm.startswith(prefix) and norm.endswith(".json") and norm.count("/") >= 2
           for prefix in RECORD_SUFFIXES):
        allowed = True
    if not allowed:
        return None, "只接受任务/实例记录或 .wf/project-config.json"
    if norm == PROJECT_CONFIG:
        try:
            repair_file(root, norm)
        except (OSError, ValueError) as exc:
            return None, str(exc)
    absolute = os.path.realpath(os.path.join(root, *norm.split("/")))
    root_real = os.path.realpath(root)
    if absolute != root_real and not absolute.startswith(root_real + os.sep):
        return None, "目标越出项目根（符号链接）"
    return norm, None


def _record_id_problem(relative, payload):
    if not isinstance(payload, dict):
        return "来源必须是 JSON 对象"
    parts = relative.split("/")
    if relative == PROJECT_CONFIG:
        schema = payload.get("schema_version")
        if type(schema) is not int or schema != 1:
            return "项目配置来源的 schema_version 必须是整数 1"
    elif relative.startswith(".wf/tasks/"):
        source_id = payload.get("id")
        directory = parts[-2]
        if not isinstance(source_id, str) or not source_id:
            return "任务记录缺少 id"
        if directory != source_id and not directory.startswith(source_id + "-"):
            return f"来源 id {source_id!r} 与任务目录 {directory!r} 不一致"
    elif relative.startswith(".wf/workflow-runs/"):
        if payload.get("id") != parts[-1][:-5]:
            return "实例记录的 id 与文件名不一致"
    return None


def _append_ledger(root, operation, changes, head_before=None):
    path = os.path.join(root, ".wf/install")
    try:
        os.makedirs(path, exist_ok=True)
        entry = {"operation": operation, "at": now_str(), "head_before": head_before,
                 "changes": changes, "result": "applied_pending_commit", "disposition": None}
        with open(os.path.join(path, "maintenance.jsonl"), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        return None
    except OSError as exc:
        return str(exc)


def _preview_facts(preview):
    """预览输出 facts：剥掉仅供应用路径重算的内部钩子。"""
    return {key: value for key, value in (preview or {}).items() if not key.startswith("__")}


def _restore_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def _restore_constant(value):
    raise ValueError(f"non-finite number: {value}")


def _restore_bytes(path, *, missing_ok=False):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        if not missing_ok:
            raise
        return None


def _restore_digest(data):
    return None if data is None else "sha256:" + hashlib.sha256(data).hexdigest()


def restore_preview(root, relative, source, json_mode=False, *, quiet=False):
    def reject(code, message, facts):
        return None, True if quiet else blocker(code, message, facts, json_mode)

    relative, problem = _inside_root(root, relative)
    if problem:
        return reject("WF_PATH_INVALID", problem, {"path": relative})
    target = os.path.join(root, *relative.split("/"))
    try:
        if not os.path.isfile(source):
            return reject("WF_PATH_INVALID", "修复来源必须是可读的普通文件", {"source": source})
        source_bytes = _restore_bytes(source)
        current = file_digest(target)
    except OSError as exc:
        return reject("WF_PATH_INVALID", f"修复文件不可读：{exc}", {"source": source, "path": relative})
    try:
        payload = json.loads(source_bytes.decode("utf-8"),
                             object_pairs_hook=_restore_pairs, parse_constant=_restore_constant)
    except ValueError as exc:
        return reject("WF_RECORD_INVALID", f"来源不是合法 JSON：{exc}", {"source": source})
    problem = _record_id_problem(relative, payload)
    if problem:
        return reject("WF_RECORD_INVALID", problem, {"source": source, "path": relative})
    return {
        "operation": "repair-restore-record", "target_root": os.path.abspath(root),
        "path": relative, "target": target,
        "current": current, "new": _restore_digest(source_bytes),
        "source": os.path.abspath(source), "intended_after": "以来源文件原子替换目标记录",
        "maintenance": maintenance_read(root),
    }, None


def restore_apply(root, preview, json_mode=False):
    relative = preview["path"]
    target = preview["target"]
    if relative == PROJECT_CONFIG and maintenance_projection(preview["maintenance"], False)["blocks_writes"]:
        return blocker("WF_ACTION_INCOMPLETE", "请先用不带 --restore 的 repair 预览并处置未结维护",
                       {"maintenance": preview["maintenance"]}, json_mode)
    data = _restore_bytes(preview["source"], missing_ok=True)
    original = _restore_bytes(target, missing_ok=True)
    if _restore_digest(data) != preview["new"] or _restore_digest(original) != preview["current"]:
        return blocker("WF_PREVIEW_STALE", "来源或目标在确认后变化；请重新预览",
                       {"path": relative}, json_mode)
    backup_root = os.path.join(root, ".wf/.runtime/repair-backups")
    if os.path.realpath(backup_root) != backup_root:
        raise ValueError("修复备份目录不得经过符号链接")
    os.makedirs(backup_root, mode=0o700, exist_ok=True)
    backup_dir = tempfile.mkdtemp(dir=backup_root)
    backup = os.path.join(backup_dir, *relative.split("/"))
    os.makedirs(os.path.dirname(backup), exist_ok=True)
    if original is not None:
        write_bytes(backup, original)
    write_json(os.path.join(backup_dir, "preview.json"), preview)
    write_bytes(target, data)
    _head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"],
                           cwd=root, capture_output=True, text=True, check=False)
    problem = _append_ledger(root, f"repair-restore-{secrets.token_hex(6)}",
                             [{"path": relative, "before": preview["current"],
                               "after": preview["new"]}],
                             head_before=(_head.stdout.strip() or None
                                          if _head.returncode == 0 else None))
    if problem:
        # 回执写不进去就不能报成功：把目标恢复到操作前状态，交人重试。
        if original is not None:
            write_bytes(target, original)
        elif preview.get("current") is None:
            try:
                os.remove(target)
            except FileNotFoundError:
                pass
        return blocker("WF_RECORD_INVALID",
                       f"记录已替换，但维护回执登记失败：{problem}",
                       {"path": relative, "backup": backup}, json_mode)
    return ok("OK  WF_OK\n已按来源文件恢复记录（原文件备份在 .wf/.runtime/repair-backups）",
              {"path": relative, "backup": backup}, json_mode)


def _repair_token_flow(root, preview, apply_now, json_mode, title, apply_fn,
                       preview_digest=None, recover=False):
    base = {key: value for key, value in preview.items() if not key.startswith("__")}
    token = PreviewToken()
    issued = token.issue(base)
    lines = [f"wf {title}预览（未写入任何文件）",
             f"目标：{base['target_root']}"]
    for key, value in sorted(base.items()):
        if key in ("target_root",):
            continue
        lines.append(f"{key}：{json.dumps(value, ensure_ascii=False)}")
    lines.extend([f"预览摘要：{token.digest()}", f"预览指纹：{issued}"])
    if not json_mode:
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()
    if not apply_now:
        busy = lock_busy(root) if recover else None
        if not json_mode and busy:
            sys.stdout.write("当前有进程持有 .wf-lock，须等其结束后重新预览。\n")
        if not json_mode:
            sys.stdout.write("确认后加 --apply 重跑并带上 --preview-digest <预览指纹>（人用终端也可交互输入）。\n")
        return ok("", {"preview": _preview_facts(preview), "token_digest": token.digest(),
                       "preview_fingerprint": issued, "lock_busy": busy}, json_mode)
    if json_mode:
        supplied = str(preview_digest or "").strip() or None
    else:
        supplied = preview_confirmation(preview_digest, issued)
    if supplied is None:
        return blocker("WF_PREVIEW_STALE",
                       "未给预览确认：带 `--preview-digest <预览指纹>` 重跑，或在 TTY 交互输入",
                       {"preview_digest": token.digest()}, json_mode)
    if not token.confirm(supplied):
        return blocker("WF_PREVIEW_STALE", "预览指纹不匹配或预览已失效（需在同一进程重新预览）", {}, json_mode)
    try:
        with Lock(root, recover=recover) as held:
            fresh_fn = preview.get("__fresh__")
            fresh = fresh_fn() if callable(fresh_fn) else base
            if fresh is None or digest_of(fresh) != token.digest():
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后记录与预览不一致，请重新预览",
                               {"preview_digest": token.digest()}, json_mode)
            if recover:
                return apply_recovery(root, fresh, json_mode, held)
            return apply_fn(root, fresh, json_mode)
    except RuntimeError as exc:
        return blocker("WF_WRITER_BUSY", str(exc), {"target": root}, json_mode)
    except (OSError, ValueError) as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}", {"target": root}, json_mode)


def main(argv=None):
    parser = argparse.ArgumentParser(description="wf 受控修复（独立单文件入口；缺省取当前目录为项目根）")
    parser.add_argument("--project", required=False,
                        help="项目根绝对路径（可选）；缺省取 WF_PROJECT_ROOT，再缺省取当前目录")
    parser.add_argument("--preview-digest", default=None,
                        help="预览回显的指纹（8 位十六进制）：与终端输入二选一，绑定本次预览")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--restore", default=None, help="从已核实的来源恢复任务/实例记录或项目配置（相对路径）")
    parser.add_argument("--from", dest="source", default=None, help="--restore 的来源文件")
    parser.add_argument("--unset-python-executable", action="store_true",
                        help="预览并确认移除项目级解释器键，备份原配置")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = args.project or os.environ.get("WF_PROJECT_ROOT") or os.getcwd()
    if not os.path.isabs(root) or not os.path.isdir(root):
        return blocker("WF_PATH_INVALID",
                       "项目根不可确认：--project 可选，缺省用当前目录；给定时须为已存在的绝对路径",
                       {"project": root, "cwd": os.getcwd()}, args.json)
    if not os.path.isdir(os.path.join(root, ".wf")):
        return blocker("WF_CAPABILITY_UNAVAILABLE", "目标不是 wf 项目（缺 .wf/）", {"target": root}, args.json)

    root = os.path.realpath(root)
    if args.restore and args.unset_python_executable:
        return blocker("WF_USAGE_INVALID", "--restore 与 --unset-python-executable 不能同时使用",
                       json_mode=args.json)
    if args.source and not args.restore:
        return blocker("WF_USAGE_INVALID", "--from 需要 --restore <目标路径>", json_mode=args.json)
    if args.restore:
        if not args.source:
            return blocker("WF_USAGE_INVALID", "--restore 需要 --from <来源文件>", {}, args.json)
        preview, error = restore_preview(root, args.restore, args.source, json_mode=args.json)
        if error is not None:
            return error
        preview["__fresh__"] = lambda: restore_preview(
            root, args.restore, args.source, quiet=True)[0]
        return _repair_token_flow(root, preview, args.apply, args.json,
                                  "记录恢复", restore_apply,
                                  preview_digest=getattr(args, "preview_digest", None))

    try:
        preview = build_preview(root, args.unset_python_executable)
        preview["__fresh__"] = lambda: build_preview(root, args.unset_python_executable)
        return _repair_token_flow(root, preview, args.apply, args.json, "受控修复", None,
                                  preview_digest=args.preview_digest, recover=True)
    except (OSError, ValueError) as exc:
        return blocker("WF_RECORD_INVALID", str(exc), {"target": root}, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
