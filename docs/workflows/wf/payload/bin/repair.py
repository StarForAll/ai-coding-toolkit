#!/usr/bin/env python3
"""repair.py — 独立受控修复入口（实现稿 §3.3、§4.5.1；机制稿 §5.4）。

单文件、仅标准库、**不导入 wflib**：坏运行时下仍可达。
预览 → 终端短指纹 → 同锁重核 → 受控应用 → 回执。支持写权复位、维护组处置（--dispose）、
按人指定来源恢复记录（--restore/--from）与重建 project_id（--rebuild-project-id）。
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

# --- 维护标记（.wf/.runtime/maintenance.json；三入口逐字一致，parity 测试比对） ---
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


def maintenance_acquire(root, *, kind, preview_digest, head_before, scope, operation=None,
                        allow_interrupted=False):
    """取得维护标记；返回 (marker, problem)。problem 为 None 表示取得。

    `allow_interrupted=True`：同一条命令重跑即续做——沿用原 operation，只刷新持有进程事实；
    这是显式的重入，不把"PID 消失"当空闲。repair 走另一条路（清理中断标记）。
    """
    marker = maintenance_read(root)
    if marker is not None and marker.get("__invalid__"):
        return None, {"code": "WF_RECORD_INVALID",
                      "message": "维护标记不可解析：保留原文，交人核对后移走",
                      "facts": {"path": maintenance_path(root)}}
    if marker is not None:
        if maintenance_alive(marker):
            return None, {"code": "WF_WRITER_BUSY",
                          "message": "维护标记仍被活动进程持有：等待其结束或按 facts 核对",
                          "facts": {"maintenance": marker}}
        if allow_interrupted:
            resumed = dict(marker)
            resumed.update({"pid": os.getpid(), "boot_id": maintenance_boot_id(),
                            "started_at": now_str(), "status": "running",
                            "resumed_from": marker.get("started_at")})
            maintenance_write(root, resumed)
            return resumed, None
        return None, {"code": "WF_WRITER_BUSY",
                      "message": "上一次维护中断：重跑同一条命令续做；或运行 .wf/bin/repair.py 清理标记并保留现场",
                      "facts": {"maintenance": marker, "maintenance_pending": True}}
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
SELF_FIELDS = ("schema_version", "id", "revision", "created_at", "updated_at", "write_mark", "action",
               "state", "generation", "holder", "handover", "checkpoint", "maintenance_results")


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


# --- 预览短指纹（与 uninstall.py 逐字一致；由 build-wf-release.py --verify-token-parity 比对） ---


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

    def issue(self, preview, nonce=None):
        self._digest = digest_of(preview)
        derived = self._digest.split(":", 1)[-1][:8]
        self._fingerprint = str(nonce) if nonce else derived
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


PARITY_PREVIEW = {"operation": "token-parity-check", "target_root": "<parity>",
                  "selected_paths": ["a", "b"], "intended_after": "unchanged"}


def token_parity_check(nonce=None):
    token = PreviewToken()
    issued = token.issue(PARITY_PREVIEW, nonce=nonce)
    first = token.confirm(issued)
    token.invalidate()
    after = token.revalidate(issued)
    sys.stdout.write(f"fingerprint={issued}\n")
    sys.stdout.write(f"digest={digest_of(PARITY_PREVIEW)}\n")
    sys.stdout.write(f"first={'ok' if first else 'reject'}\n")
    sys.stdout.write(f"after={'expired' if not after else 'accepted'}\n")
    return 0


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


def build_preview(root, action):
    writer_path = os.path.join(root, ".wf/writer.json")
    writer = read_json(writer_path)
    bindings = []
    directory = os.path.join(root, ".wf/session-bindings")
    if os.path.isdir(directory):
        for name in sorted(os.listdir(directory)):
            if name.endswith(".json"):
                bindings.append({"path": f".wf/session-bindings/{name}",
                                 "digest": file_digest(os.path.join(directory, name))})
    marker = maintenance_read(root)
    return {
        "operation": action,
        "target_root": os.path.abspath(root),
        "writer": {"state": (writer or {}).get("state"),
                   "generation": (writer or {}).get("generation"),
                   "holder": (writer or {}).get("holder")},
        "maintenance": marker,
        "bindings": bindings,
        "selected_paths": [".wf/writer.json"],
        "intended_after": "清理中断的维护标记；旧 writer 置 idle（不改代次，保留维护回执）",
    }


def dispose_plan(root, plan_path):
    plan = read_json(plan_path)
    if not isinstance(plan, dict):
        return blocker("WF_PATH_INVALID", "处置计划不可解析", {"path": plan_path})
    operation = plan.get("operation")
    disposition = plan.get("disposition")
    if not operation or not isinstance(disposition, dict):
        return blocker("WF_SEMANTIC_DECISION", "处置计划需含 operation 与 disposition")
    writer_path = os.path.join(root, ".wf/writer.json")
    writer = read_json(writer_path)
    if not isinstance(writer, dict) or "__invalid__" in writer:
        return blocker("WF_RECORD_INVALID", "writer 记录不可解析，不能写回处置")
    receipts = writer.get("maintenance_results") or []
    targets = [entry for entry in receipts if entry.get("operation") == operation]
    if not targets:
        return blocker("WF_HISTORY_UNRESOLVED", "未找到对应维护回执", {"operation": operation})
    if len(targets) > 1:
        # 同一 operation 有多条回执时，预览只展示一条而写入全改会造成"改了没看见"：
        # 交人先明确处置哪一条（预览与写入面必须同一集合）
        return blocker("WF_SEMANTIC_DECISION", "同一 operation 存在多条维护回执，无法确定处置对象",
                       {"operation": operation, "count": len(targets),
                        "exits": ["按 operation 唯一化后重新预览", "人工核对重复回执"]})
    targets[0]["disposition"] = disposition
    writer["revision"] = int(writer.get("revision", 0)) + 1
    writer["updated_at"] = now_str()
    write_json(writer_path, writer)
    return ok("OK  WF_OK\n已写回维护组处置（不改业务内容）", {"operation": operation})




def dispose_preview(root, plan_path):
    """处置回写的只读预览：核计划形状、writer 状态与目标回执。"""
    plan = read_json(plan_path)
    if not isinstance(plan, dict) or "__invalid__" in plan:
        return None, blocker("WF_PATH_INVALID", "处置计划不可解析", {"path": plan_path})
    operation = plan.get("operation")
    disposition = plan.get("disposition")
    if not operation or not isinstance(disposition, dict):
        return None, blocker("WF_SEMANTIC_DECISION", "处置计划需含 operation 与 disposition")
    writer = read_json(os.path.join(root, ".wf/writer.json"))
    if not isinstance(writer, dict) or "__invalid__" in writer:
        return None, blocker("WF_RECORD_INVALID", "writer 记录不可解析，不能写回处置")
    # 处置回写只改该回执的 disposition 字段：互斥由同一最小锁保证，不要求写权空闲
    target = [entry for entry in writer.get("maintenance_results") or []
              if entry.get("operation") == operation]
    if not target:
        return None, blocker("WF_HISTORY_UNRESOLVED", "未找到对应维护回执", {"operation": operation})
    entry = target[0]
    return {
        "operation": "dispose",
        "target_root": os.path.abspath(root),
        "receipt_operation": operation,
        "receipt_result": entry.get("result"),
        "writer_state": writer.get("state"),
        "writer_holder": writer.get("holder"),
        "receipt_paths": [change.get("path") for change in entry.get("changes") or []],
        "disposition": disposition,
        "intended_after": "只写该维护回执的 disposition 字段；不改资产、不改业务记录",
    }, None


def dispose_flow(root, plan_path, apply_now, nonce, json_mode):
    preview, error = dispose_preview(root, plan_path)
    if error is not None:
        return error
    token = PreviewToken()
    issued = token.issue(preview, nonce=nonce)
    lines = [
        "wf 维护组处置预览（未写入任何文件）",
        f"目标：{preview['target_root']}",
        f"回执：{preview['receipt_operation']}（result={preview['receipt_result']}）",
        f"当前维护持有：state={preview['writer_state']}（回写只改 disposition，不动 holder/代次）",
        f"回执路径：{len(preview['receipt_paths'])} 项",
        f"处置：{json.dumps(preview['disposition'], ensure_ascii=False, sort_keys=True)}",
        "写入范围：仅该回执的 disposition 字段",
        f"预览摘要：{token.digest()}",
        f"预览指纹：{issued}",
    ]
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()
    if not apply_now:
        sys.stdout.write("确认后在同一个终端加 --apply 重跑并输入预览指纹。\n")
        sys.stdout.flush()
        return ok("", {"preview": base, "token_digest": token.digest()}, json_mode)
    if not sys.stdin.isatty():
        return blocker("WF_SEMANTIC_DECISION",
                       "确认动作须由人在终端执行（当前 stdin 不是 TTY）",
                       {"reason": "non-tty stdin", "preview_digest": token.digest()}, json_mode)
    sys.stdout.write("请输入预览指纹确认：")
    sys.stdout.flush()
    supplied = sys.stdin.readline().strip() if sys.stdin else ""
    if not token.confirm(supplied):
        return blocker("WF_PREVIEW_STALE", "预览指纹不匹配或预览已失效（需在同一进程重新预览）", {}, json_mode)
    try:
        with Lock(root):
            # 确认后在同一把锁内重算处置预览：计划文件被改动即失效（机制稿 §10.3）
            fresh, fresh_error = dispose_preview(root, plan_path)
            if fresh_error is not None:
                return fresh_error
            if digest_of(fresh) != token.digest():
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后处置计划与预览不一致，请重新预览",
                               {"preview_digest": token.digest(), "current_digest": digest_of(fresh)},
                               json_mode)
            return dispose_plan(root, plan_path)
    except RuntimeError as exc:
        # dispose 不要求写权空闲，只需要互斥：出口要写清"稍后重试即可"，别让人按写权抢占去处置
        return blocker("WF_WRITER_BUSY",
                       f"{exc}；该动作不要求写权空闲、只需互斥，稍后重试即可（无需交接/抢占写权）",
                       {"target": root, "lock": os.path.join(os.path.abspath(root), ".wf-lock"),
                        "guidance": "dispose 只回写维护回执的 disposition；等当前持有者释放后重试即可"},
                       json_mode)
    except ValueError as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}（按 facts 核对；不自动覆盖或删除锁文件）",
                       {"target": root, "lock": os.path.join(os.path.abspath(root), ".wf-lock")}, json_mode)


RECORD_SUFFIXES = (
    ".wf/session-bindings/",
    ".wf/workflow-runs/",
    ".wf/preparations/",
)


def _inside_root(root, relative):
    """目标必须是项目根内的真实路径，且落在允许的修复记录类别内。"""
    if not isinstance(relative, str) or not relative.strip():
        return None, "路径为空"
    norm = os.path.normpath(relative.strip()).replace(os.sep, "/")
    if norm.startswith("../") or norm.startswith("/") or norm in ("..", "."):
        return None, "路径必须相对项目根且不得越出"
    allowed = False
    if norm.startswith(".wf/tasks/") and norm.endswith("/task.json"):
        allowed = True
    if any(norm.startswith(prefix) and norm.endswith(".json") and norm.count("/") >= 2
           for prefix in RECORD_SUFFIXES):
        allowed = True
    if not allowed:
        return None, "只接受任务/实例/绑定/准备记录（task.json、session-bindings/*.json、workflow-runs/*.json、preparations/*.json）"
    absolute = os.path.realpath(os.path.join(root, *norm.split("/")))
    root_real = os.path.realpath(root)
    if absolute != root_real and not absolute.startswith(root_real + os.sep):
        return None, "目标越出项目根（符号链接）"
    return norm, None


def _record_id_problem(relative, payload):
    if not isinstance(payload, dict):
        return "来源必须是 JSON 对象"
    parts = relative.split("/")
    if relative.startswith(".wf/tasks/"):
        source_id = payload.get("id")
        directory = parts[-2]
        if not isinstance(source_id, str) or not source_id:
            return "任务记录缺少 id"
        if directory != source_id and not directory.startswith(source_id + "-"):
            return f"来源 id {source_id!r} 与任务目录 {directory!r} 不一致"
    elif relative.startswith(".wf/session-bindings/"):
        if payload.get("id") != parts[-1][:-5]:
            return "绑定记录的 id 与文件名不一致"
    elif relative.startswith(".wf/workflow-runs/"):
        if payload.get("id") != parts[-1][:-5]:
            return "实例记录的 id 与文件名不一致"
    return None


def _append_ledger(root, operation, changes):
    path = os.path.join(root, ".wf/install")
    try:
        os.makedirs(path, exist_ok=True)
        entry = {"operation": operation, "at": now_str(), "changes": changes,
                 "result": "applied_pending_commit", "disposition": None}
        with open(os.path.join(path, "maintenance.jsonl"), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        return None
    except OSError as exc:
        return str(exc)


def restore_preview(root, relative, source):
    relative, problem = _inside_root(root, relative)
    if problem:
        return None, blocker("WF_PATH_INVALID", problem, {"path": relative}, False)
    try:
        with open(source, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return None, blocker("WF_PATH_INVALID", f"来源文件不可读：{exc}", {"source": source}, False)
    try:
        payload = json.loads(text)
    except ValueError as exc:
        return None, blocker("WF_RECORD_INVALID", f"来源不是合法 JSON：{exc}", {"source": source}, False)
    problem = _record_id_problem(relative, payload)
    if problem:
        return None, blocker("WF_RECORD_INVALID", problem, {"source": source, "path": relative}, False)
    target = os.path.join(root, *relative.split("/"))
    return {
        "operation": "repair-restore-record", "target_root": os.path.abspath(root),
        "path": relative, "target": target,
        "current": file_digest(target), "new": file_digest(source),
        "source": os.path.abspath(source), "intended_after": "以来源文件原子替换目标记录",
        "writer_state": (read_json(os.path.join(root, ".wf/writer.json")) or {}).get("state")
        if isinstance(read_json(os.path.join(root, ".wf/writer.json")), dict) else None,
    }, None


def restore_apply(root, preview):
    relative = preview["path"]
    target = preview["target"]
    backup_dir = os.path.join(root, ".wf/.runtime/repair-backups", now_str().replace(":", "-"))
    os.makedirs(backup_dir, exist_ok=True)
    backup = os.path.join(backup_dir, *relative.split("/"))
    os.makedirs(os.path.dirname(backup), exist_ok=True)
    if os.path.exists(target):
        with open(target, "rb") as src, open(backup, "wb") as dst:
            dst.write(src.read())
    with open(preview["source"], "rb") as src:
        data = src.read()
    tmp = target + ".repair-tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, target)
    problem = _append_ledger(root, f"repair-restore-{secrets.token_hex(6)}",
                             [{"path": relative, "before": preview["current"],
                               "after": file_digest(target)}])
    return ok("OK  WF_OK\n已按来源文件恢复记录（原文件备份在 .wf/.runtime/repair-backups）",
              {"path": relative, "backup": backup, "ledger": problem}, False)


def rebuild_project_id_preview(root, new_id=None):
    config_path = os.path.join(root, ".wf/project-config.json")
    raw = read_json(config_path)
    config = raw if isinstance(raw, dict) and "__invalid__" not in raw else {}
    old_id = config.get("project_id")
    new_id = new_id or uuid.uuid4().hex
    return {
        "operation": "repair-rebuild-project-id", "target_root": os.path.abspath(root),
        "config": config_path, "config_digest": file_digest(config_path),
        "old_project_id": old_id, "new_project_id": new_id,
        "intended_after": "写入新 project_id（执行器确认记录已于 2026-12-05 退役，无需失效处理）",
        "writer_state": (read_json(os.path.join(root, ".wf/writer.json")) or {}).get("state")
        if isinstance(read_json(os.path.join(root, ".wf/writer.json")), dict) else None,
    }, None


def rebuild_project_id_apply(root, preview):
    config_path = preview["config"]
    raw = read_json(config_path)
    config = raw if isinstance(raw, dict) and "__invalid__" not in raw else {}
    if not config:
        skeleton = read_json(os.path.join(root, ".wf/templates/project-config.skeleton.json"))
        config = skeleton if isinstance(skeleton, dict) else {"schema_version": 1}
    backup_dir = os.path.join(root, ".wf/.runtime/repair-backups", now_str().replace(":", "-"))
    os.makedirs(backup_dir, exist_ok=True)
    if os.path.exists(config_path):
        with open(config_path, "rb") as src, open(os.path.join(backup_dir, "project-config.json"), "wb") as dst:
            dst.write(src.read())
    config["project_id"] = preview["new_project_id"]
    write_json(config_path, config)
    problem = _append_ledger(root, f"repair-project-id-{secrets.token_hex(6)}",
                             [{"path": ".wf/project-config.json",
                               "before": preview["config_digest"],
                               "after": file_digest(config_path)}])
    return ok("OK  WF_OK\n已重建 project_id",
              {"project_id": preview["new_project_id"], "ledger": problem}, False)


def _repair_token_flow(root, preview, apply_now, nonce, json_mode, title, apply_fn):
    base = {key: value for key, value in preview.items() if not key.startswith("__")}
    token = PreviewToken()
    issued = token.issue(base, nonce=nonce)
    lines = [f"wf {title}预览（未写入任何文件）",
             f"目标：{base['target_root']}"]
    for key, value in sorted(base.items()):
        if key in ("target_root",):
            continue
        lines.append(f"{key}：{json.dumps(value, ensure_ascii=False)}")
    lines.extend([f"预览摘要：{token.digest()}", f"预览指纹：{issued}"])
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()
    if not apply_now:
        sys.stdout.write("确认后在同一个终端加 --apply 重跑并输入预览指纹。\n")
        return ok("", {"preview": preview, "token_digest": token.digest()}, json_mode)
    sys.stdout.write("请输入预览指纹确认：")
    sys.stdout.flush()
    supplied = sys.stdin.readline().strip() if sys.stdin else ""
    if not token.confirm(supplied):
        return blocker("WF_PREVIEW_STALE", "预览指纹不匹配或预览已失效（需在同一进程重新预览）", {}, json_mode)
    try:
        with Lock(root):
            fresh_fn = preview.get("__fresh__")
            fresh = fresh_fn() if callable(fresh_fn) else base
            if digest_of({k: v for k, v in fresh.items() if not k.startswith("__")}) != token.digest():
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后记录与预览不一致，请重新预览",
                               {"preview_digest": token.digest()}, json_mode)
            return apply_fn(root, fresh)
    except RuntimeError as exc:
        return blocker("WF_WRITER_BUSY", str(exc), {"target": root}, json_mode)
    except ValueError as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}", {"target": root}, json_mode)


def main(argv=None):
    parser = argparse.ArgumentParser(description="wf 受控修复（独立单文件入口；缺省取当前目录为项目根）")
    parser.add_argument("--project", required=False,
                        help="项目根绝对路径（可选）；缺省取 WF_PROJECT_ROOT，再缺省取当前目录")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--nonce", default=None, help="仅测试形态：注入固定预览指纹")
    parser.add_argument("--dispose", default=None, help="维护组处置计划（预览 → 短指纹 → 回写）")
    parser.add_argument("--restore", default=None, help="按人指定来源恢复一条项目记录（相对路径）")
    parser.add_argument("--from", dest="source", default=None, help="--restore 的来源文件")
    parser.add_argument("--rebuild-project-id", action="store_true",
                        help="重建 project_id 并失效旧解释器确认记录")
    parser.add_argument("--token-parity-check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.token_parity_check:
        return token_parity_check(args.nonce)
    root = args.project or os.environ.get("WF_PROJECT_ROOT") or os.getcwd()
    if not os.path.isabs(root) or not os.path.isdir(root):
        return blocker("WF_PATH_INVALID",
                       "项目根不可确认：--project 可选，缺省用当前目录；给定时须为已存在的绝对路径",
                       {"project": root, "cwd": os.getcwd()}, args.json)
    if not os.path.isdir(os.path.join(root, ".wf")):
        return blocker("WF_CAPABILITY_UNAVAILABLE", "目标不是 wf 项目（缺 .wf/）", {"target": root}, args.json)

    if args.dispose:
        return dispose_flow(root, args.dispose, args.apply, args.nonce, args.json)

    if args.restore:
        if not args.source:
            return blocker("WF_USAGE_INVALID", "--restore 需要 --from <来源文件>", {}, args.json)
        preview, error = restore_preview(root, args.restore, args.source)
        if error is not None:
            return error
        preview["__fresh__"] = lambda: restore_preview(root, args.restore, args.source)[0]
        return _repair_token_flow(root, preview, args.apply, args.nonce, args.json,
                                  "记录恢复", restore_apply)

    if args.rebuild_project_id:
        preview, error = rebuild_project_id_preview(root)
        if error is not None:
            return error
        _new_id = preview["new_project_id"]
        preview["__fresh__"] = lambda: rebuild_project_id_preview(root, new_id=_new_id)[0]
        return _repair_token_flow(root, preview, args.apply, args.nonce, args.json,
                                  "项目标识重建", rebuild_project_id_apply)

    preview = build_preview(root, "repair")
    token = PreviewToken()
    issued = token.issue(preview, nonce=args.nonce)
    lines = [
        "wf 受控修复预览（未写入任何文件）",
        f"目标：{os.path.abspath(root)}",
        f"writer: state={preview['writer']['state']} generation={preview['writer']['generation']}",
        f"维护标记：{json.dumps(preview.get('maintenance'), ensure_ascii=False)}",
        f"持有者：{json.dumps(preview['writer']['holder'], ensure_ascii=False)}",
        f"绑定记录：{len(preview['bindings'])} 条",
        "候选修复：清理中断的维护标记；旧 writer 置 idle（不改代次，保留 maintenance_results），"
        "不删绑定、不改业务记录。",
        f"预览摘要：{token.digest()}",
        f"预览指纹：{issued}",
    ]
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()
    if not args.apply:
        sys.stdout.write("确认旧写者已停止后，在同一终端加 --apply 重跑并输入预览指纹。\n")
        sys.stdout.flush()
        return ok("", {"preview": preview, "token_digest": token.digest()}, args.json)
    sys.stdout.write("请输入预览指纹确认：")
    sys.stdout.flush()
    supplied = sys.stdin.readline().strip() if sys.stdin else ""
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
            # 确认后在同一把锁内重算预览：任何差异都使预览失效（机制稿 §10.3）
            fresh = build_preview(root, "repair")
            if digest_of(fresh) != token.digest():
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后写者/文件与预览不一致，请重新预览",
                               {"preview_digest": token.digest(), "current_digest": digest_of(fresh)},
                               args.json)
            writer_path = os.path.join(root, ".wf/writer.json")
            writer = read_json(writer_path)
            if not isinstance(writer, dict) or "__invalid__" in writer:
                return blocker("WF_RECORD_INVALID", "writer 记录不可解析：保留原文，按人指定事实重建",
                               {"path": writer_path}, args.json)
            marker = maintenance_read(root)
            if marker is not None:
                if marker.get("__invalid__"):
                    return blocker("WF_RECORD_INVALID",
                                   "维护标记不可解析：保留原文，交人核对后移走",
                                   {"path": maintenance_path(root)}, args.json)
                if maintenance_alive(marker):
                    return blocker("WF_WRITER_BUSY",
                                   "维护标记仍被活动进程持有：停止该进程后重新预览",
                                   {"maintenance": marker}, args.json)
                maintenance_clear(root)
                operation = f"repair-{secrets.token_hex(8)}"
                _append_ledger(root, operation, [{
                    "path": ".wf/.runtime/maintenance.json",
                    "before": digest_of(marker), "after": None}])
                return ok("OK  WF_OK\n已清理中断的维护标记（回执已登记）",
                          {"maintenance": marker, "operation": operation}, args.json)
            if writer.get("state") in (None, "idle"):
                return ok("OK  WF_OK\nwriter 无维护状态，无需修复", {"writer": writer}, args.json)
            before = dict(writer)
            # 代次已退役：复位只清状态，不改 generation（与 install/uninstall 同一口径）。
            writer["state"] = "idle"
            writer["holder"] = None
            writer["handover"] = None
            writer["checkpoint"] = {"phase": "repaired", "at": now_str()}
            writer["revision"] = int(writer.get("revision", 0)) + 1
            writer["updated_at"] = now_str()
            write_json(writer_path, writer)
            operation = f"repair-{secrets.token_hex(8)}"
            _append_ledger(root, operation, [{"path": ".wf/writer.json",
                                              "before": digest_of(before),
                                              "after": digest_of(writer)}])
    except RuntimeError as exc:
        return blocker("WF_WRITER_BUSY", str(exc), {"target": root}, args.json)
    except ValueError as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}（按 facts 核对；不自动覆盖或删除锁文件）",
                       {"target": root, "lock": os.path.join(os.path.abspath(root), ".wf-lock")}, args.json)
    return ok("OK  WF_OK\n已恢复 writer 为空闲（代次不变，回执写 journal）",
              {"generation": writer.get("generation"), "operation": operation},
              args.json)


if __name__ == "__main__":
    raise SystemExit(main())
