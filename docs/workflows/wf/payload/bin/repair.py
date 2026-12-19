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
import secrets
import subprocess
import shutil
import sys

LOCK_MARK = b"wf-lock-v1\n"

# --- 维护标记（.wf/.runtime/maintenance.json；repair 只读/清理，install/uninstall 另含获取/释放） ---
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
    marker = maintenance_read(root)
    state = maintenance_state(root)
    unsupported = state.get("state") in ("corrupt", "unknown")
    return {
        "operation": action,
        "target_root": os.path.abspath(root),
        "maintenance": marker,
        "maintenance_state": state,
        "selected_paths": [".wf/.runtime/maintenance.json"],
        "intended_after": (
            "维护标记损坏或状态未知：不能自动清理；保留原文，由人核对后移走；本入口只诊断"
            if unsupported else
            "清理中断的维护标记；不读、不改 writer 或旧会话绑定文件"),
    }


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
    allowed = False
    if norm.startswith(".wf/tasks/") and norm.endswith("/task.json"):
        allowed = True
    if any(norm.startswith(prefix) and norm.endswith(".json") and norm.count("/") >= 2
           for prefix in RECORD_SUFFIXES):
        allowed = True
    if not allowed:
        return None, "只接受任务/实例记录（task.json、workflow-runs/*.json）"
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


def restore_preview(root, relative, source, json_mode=False):
    relative, problem = _inside_root(root, relative)
    if problem:
        return None, blocker("WF_PATH_INVALID", problem, {"path": relative}, json_mode)
    try:
        with open(source, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return None, blocker("WF_PATH_INVALID", f"来源文件不可读：{exc}", {"source": source}, json_mode)
    try:
        payload = json.loads(text)
    except ValueError as exc:
        return None, blocker("WF_RECORD_INVALID", f"来源不是合法 JSON：{exc}", {"source": source}, json_mode)
    problem = _record_id_problem(relative, payload)
    if problem:
        return None, blocker("WF_RECORD_INVALID", problem, {"source": source, "path": relative}, json_mode)
    target = os.path.join(root, *relative.split("/"))
    return {
        "operation": "repair-restore-record", "target_root": os.path.abspath(root),
        "path": relative, "target": target,
        "current": file_digest(target), "new": file_digest(source),
        "source": os.path.abspath(source), "intended_after": "以来源文件原子替换目标记录",
        "maintenance": maintenance_read(root),
    }, None


def restore_apply(root, preview, json_mode=False):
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
    _head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"],
                           cwd=root, capture_output=True, text=True, check=False)
    problem = _append_ledger(root, f"repair-restore-{secrets.token_hex(6)}",
                             [{"path": relative, "before": preview["current"],
                               "after": file_digest(target)}],
                             head_before=(_head.stdout.strip() or None
                                          if _head.returncode == 0 else None))
    if problem:
        # 回执写不进去就不能报成功：把目标恢复到操作前状态，交人重试。
        if os.path.exists(backup):
            shutil.copyfile(backup, target)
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
                       preview_digest=None):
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
        if not json_mode:
            sys.stdout.write("确认后加 --apply 重跑并带上 --preview-digest <预览指纹>（人用终端也可交互输入）。\n")
        return ok("", {"preview": _preview_facts(preview), "token_digest": token.digest(),
                       "preview_fingerprint": issued}, json_mode)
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
        with Lock(root):
            fresh_fn = preview.get("__fresh__")
            fresh = fresh_fn() if callable(fresh_fn) else base
            if digest_of({k: v for k, v in fresh.items() if not k.startswith("__")}) != token.digest():
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后记录与预览不一致，请重新预览",
                               {"preview_digest": token.digest()}, json_mode)
            return apply_fn(root, fresh, json_mode)
    except RuntimeError as exc:
        return blocker("WF_WRITER_BUSY", str(exc), {"target": root}, json_mode)
    except ValueError as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}", {"target": root}, json_mode)


def main(argv=None):
    parser = argparse.ArgumentParser(description="wf 受控修复（独立单文件入口；缺省取当前目录为项目根）")
    parser.add_argument("--project", required=False,
                        help="项目根绝对路径（可选）；缺省取 WF_PROJECT_ROOT，再缺省取当前目录")
    parser.add_argument("--preview-digest", default=None,
                        help="预览回显的指纹（8 位十六进制）：与终端输入二选一，绑定本次预览")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--restore", default=None, help="按人指定来源恢复一条项目记录（相对路径）")
    parser.add_argument("--from", dest="source", default=None, help="--restore 的来源文件")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = args.project or os.environ.get("WF_PROJECT_ROOT") or os.getcwd()
    if not os.path.isabs(root) or not os.path.isdir(root):
        return blocker("WF_PATH_INVALID",
                       "项目根不可确认：--project 可选，缺省用当前目录；给定时须为已存在的绝对路径",
                       {"project": root, "cwd": os.getcwd()}, args.json)
    if not os.path.isdir(os.path.join(root, ".wf")):
        return blocker("WF_CAPABILITY_UNAVAILABLE", "目标不是 wf 项目（缺 .wf/）", {"target": root}, args.json)

    if args.restore:
        if not args.source:
            return blocker("WF_USAGE_INVALID", "--restore 需要 --from <来源文件>", {}, args.json)
        preview, error = restore_preview(root, args.restore, args.source, json_mode=args.json)
        if error is not None:
            return error
        preview["__fresh__"] = lambda: restore_preview(
            root, args.restore, args.source, json_mode=args.json)[0]
        return _repair_token_flow(root, preview, args.apply, args.json,
                                  "记录恢复", restore_apply,
                                  preview_digest=getattr(args, "preview_digest", None))

    preview = build_preview(root, "repair")
    token = PreviewToken()
    issued = token.issue(preview)
    lines = [
        "wf 受控修复预览（未写入任何文件）",
        f"目标：{os.path.abspath(root)}",
        f"维护标记：{json.dumps(preview.get('maintenance'), ensure_ascii=False)}",
        ("候选修复：维护标记损坏或状态未知，不能自动清理；保留原文，仅由人核对后移走。"
         if (preview.get("maintenance_state") or {}).get("state") in ("corrupt", "unknown") else
         "候选修复：清理中断的维护标记；不读、不改 writer 或旧会话绑定文件，不改业务记录。"),
        f"预览摘要：{token.digest()}",
        f"预览指纹：{issued}",
    ]
    if not args.json:
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()
    if not args.apply:
        if not args.json:
            sys.stdout.write("确认无其他维护进程后，加 --apply 重跑并带上 --preview-digest <预览指纹>（人用终端也可交互输入）。\n")
            sys.stdout.flush()
        return ok("", {"preview": _preview_facts(preview), "token_digest": token.digest(),
                       "preview_fingerprint": issued}, args.json)
    if args.json:
        supplied = str(getattr(args, "preview_digest", None) or "").strip() or None
    else:
        supplied = preview_confirmation(getattr(args, "preview_digest", None), issued)
    if supplied is None:
        return blocker("WF_PREVIEW_STALE",
                       "未给预览确认：带 `--preview-digest <预览指纹>` 重跑，或在 TTY 交互输入",
                       {"preview_digest": token.digest()}, args.json)
    if not token.confirm(supplied):
        return blocker("WF_PREVIEW_STALE", "预览指纹不匹配或预览已失效（需在同一进程重新预览）", {}, args.json)
    try:
        with Lock(root):
            # 消费存活探测：登记的持锁者仍活着就不能清理（人工确认不能替代存活事实）
            live = _live_holder(os.path.join(root, ".wf-lock"))
            if live and live.get("alive"):
                return blocker("WF_WRITER_BUSY",
                               "持锁者进程仍存活：停止该进程后重新预览",
                               {"holder": live}, args.json)
            # 确认后在同一把锁内重算预览：任何差异都使预览失效（机制稿 §10.3）
            fresh = build_preview(root, "repair")
            if digest_of(fresh) != token.digest():
                return blocker("WF_PREVIEW_STALE",
                               "预览已失效：确认后维护标记与预览不一致，请重新预览",
                               {"preview_digest": token.digest(), "current_digest": digest_of(fresh)},
                               args.json)
            state = maintenance_state(root)
            marker = state.get("marker")
            if state["state"] == "normal":
                return ok("OK  WF_OK\n没有中断的维护标记，无需修复", {"maintenance": None,
                                                                 "state": "normal"}, args.json)
            if state["state"] in ("corrupt", "unknown"):
                return blocker(
                    "WF_RECORD_INVALID",
                    ("维护标记不可解析：不能自动清理；保留原文，交人核对后移走"
                     if state["state"] == "corrupt" else
                     "维护标记状态未知：不能自动清理；保留原文，交人核对后决定重跑原维护或移走"),
                    {"path": maintenance_path(root), "state": state["state"],
                     "exits": state["exits"]}, args.json)
            if state["state"] == "active":
                return blocker("WF_WRITER_BUSY",
                               "维护标记仍被活动进程持有：停止该进程后重新预览",
                               {"maintenance": marker, "state": "active",
                                "exits": state["exits"]}, args.json)
            operation = f"repair-{secrets.token_hex(8)}"
            _head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"],
                                   cwd=root, capture_output=True, text=True, check=False)
            _head_before = (_head.stdout.strip() or None
                            if _head.returncode == 0 else None)
            try:
                maintenance_clear(root)
            except OSError as exc:
                return blocker("WF_RECORD_INVALID",
                               f"维护标记无法清理：{exc}", {"path": maintenance_path(root)}, args.json)
            problem = _append_ledger(root, operation, [{
                "path": ".wf/.runtime/maintenance.json",
                "before": digest_of(marker), "after": None}], head_before=_head_before)
            if problem:
                # 回执写不进去就不能说“已登记”：把标记放回，交人重试。
                maintenance_write(root, marker)
                return blocker("WF_RECORD_INVALID",
                               f"维护标记已清理，但回执登记失败：{problem}",
                               {"maintenance": marker, "operation": operation}, args.json)
            return ok("OK  WF_OK\n已清理中断的维护标记（回执已登记）",
                      {"maintenance": marker, "operation": operation,
                       "state": state["state"]}, args.json)
    except RuntimeError as exc:
        return blocker("WF_WRITER_BUSY", str(exc), {"target": root}, args.json)
    except ValueError as exc:
        return blocker("WF_CAPABILITY_UNAVAILABLE", f"锁对象异常：{exc}（按 facts 核对；不自动覆盖或删除锁文件）",
                       {"target": root, "lock": os.path.join(os.path.abspath(root), ".wf-lock")}, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
