"""writer.py — 项目写入权记录与维护回执派生（机制稿 §4.2、§4.5）。

所有函数假定调用方已在同一最小互斥（`lock.acquire`）内。
"""

from __future__ import annotations

import os
import uuid

from . import records
from .paths import join

WRITER_REL = ".wf/writer.json"
WRITER_FIELDS = (
    "schema_version",
    "id",
    "revision",
    "created_at",
    "updated_at",
    "write_mark",
    "action",
    "state",
    "generation",
    "holder",
    "handover",
    "checkpoint",
    "maintenance_results",
)


class WriterError(Exception):
    pass


def path_of(root):
    return join(root, WRITER_REL)


def initial_record():
    timestamp = records.now_str()
    return {
        "schema_version": 1,
        "id": "writer",
        "revision": 0,
        "created_at": timestamp,
        "updated_at": timestamp,
        "write_mark": None,
        "action": None,
        "state": "idle",
        "generation": 0,
        "holder": None,
        "handover": None,
        "checkpoint": None,
        "maintenance_results": [],
    }


SUPPORTED_SCHEMA = 1
WRITER_STATES = ("idle", "held", "recovering")


def require_supported(record, error_cls=Exception):
    """未知 schema 或状态组合矛盾时阻断依赖它的写入（机制稿 §1.2）。"""
    if not isinstance(record, dict):
        raise error_cls("WF_RECORD_INVALID", {"reason": "writer record is not an object"})
    schema = record.get("schema_version")
    if schema != SUPPORTED_SCHEMA:
        raise error_cls("WF_RECORD_INVALID",
                        {"reason": "unsupported writer schema", "schema_version": schema,
                         "supported": SUPPORTED_SCHEMA})
    state = record.get("state")
    if state not in WRITER_STATES:
        raise error_cls("WF_RECORD_INVALID", {"reason": "unknown writer state", "state": state})
    holder = record.get("holder")
    if state == "idle" and holder:
        raise error_cls("WF_RECORD_INVALID",
                        {"reason": "idle writer must not keep a holder", "holder": holder})
    if state == "held" and not isinstance(holder, dict):
        raise error_cls("WF_RECORD_INVALID", {"reason": "held writer requires a holder"})
    if isinstance(holder, dict):
        if not isinstance(holder.get("generation"), int):
            raise error_cls("WF_RECORD_INVALID",
                            {"reason": "holder generation missing", "holder": holder})
        if record.get("generation") != holder.get("generation"):
            # 所有权事实矛盾：任何读写入口都不得据此判断有效写入权
            raise error_cls("WF_RECORD_INVALID",
                            {"reason": "writer generation inconsistent",
                             "writer_generation": record.get("generation"),
                             "holder_generation": holder.get("generation")},
                            )
    return record


def load(root, default=None):
    return records.load_json(path_of(root), default)


def sync_session_generation(root, record):
    """把**本会话取得的写权代次**记进该会话运行态（`require_held` 的缺省来源）。

    只记 holder 为会话时的事实；维护写者不建立会话侧车。代次来源是"该会话取得写权时的值"，
    不是 writer 的当前值——侧车陈旧只作诊断提示，不拦写入。
    """
    holder = (record or {}).get("holder") or {}
    if (record or {}).get("state") != "held" or holder.get("kind") != "session":
        return None
    key, generation = holder.get("id"), holder.get("generation")
    if not key or not isinstance(generation, int) or isinstance(generation, bool):
        return None
    from . import session as session_mod

    return session_mod.update_runtime(root, key, writer_generation=generation,
                                      writer_synced_at=records.now_str())


def save(root, record):
    record = dict(record)
    record["updated_at"] = records.now_str()
    records.write_json(path_of(root), record)
    # 单一出口同步会话侧车：18 个调用点都经这里，不在各入口各写一遍。
    sync_session_generation(root, record)
    return record


def bump(record, **changes):
    updated = dict(record)
    updated.update(changes)
    updated["revision"] = int(record.get("revision", 0)) + 1
    return updated


def holder_ref(kind, ident, scope, generation):
    return {"kind": kind, "id": ident, "scope": scope, "generation": generation}


def attach_probe(holder, process_fact):
    """把授予入口的存活线索落到 holder（唯一实现：`acquire` 与 `handover_accept` 共用）。

    process_fact：授予入口的存活线索（机制稿 §4.1「执行进程 pid/启动标识（可核实时）及时间」
    的落点；None=不可核实）。两种形态：`{sid, boot, sid_start}`（执行边界锚，2026-12-01 起优先）
    或 `{pid, start}`（无边界锚环境的回退）。仅作存活探测事实，不是所有权判据。
    交接接收同样是一次授予：不落这份事实，接收方崩溃后探测不可判、只能人工 repair
    （2026-12-01 r1 审查：`handover_accept` 曾漏这一步）。
    """
    if process_fact and isinstance(process_fact, dict):
        if process_fact.get("sid") is not None:
            holder["session_anchor"] = {"sid": process_fact.get("sid"),
                                        "boot": process_fact.get("boot"),
                                        "sid_start": process_fact.get("sid_start")}
        elif process_fact.get("pid"):
            holder["process"] = {"pid": process_fact.get("pid"), "start": process_fact.get("start")}
    return holder


def acquire(record, *, kind, ident, scope, checkpoint=None, process_fact=None):
    """idle → held，generation 严格递增；holder 带授予入口的存活线索（见 `attach_probe`）。"""
    if record.get("state") != "idle":
        raise WriterError(f"writer not idle: {record.get('state')}")
    generation = int(record.get("generation", 0)) + 1
    holder = attach_probe(holder_ref(kind, ident, scope, generation), process_fact)
    updated = bump(
        record,
        state="held",
        generation=generation,
        holder=holder,
        handover=None,
        checkpoint=checkpoint or record.get("checkpoint"),
    )
    return updated


def release(record):
    if record.get("state") != "held":
        raise WriterError(f"writer not held: {record.get('state')}")
    generation = int(record.get("generation", 0)) + 1
    return bump(record, state="idle", generation=generation, holder=None, handover=None)


def process_fact():
    """授予入口的存活线索（机制稿 §4.1；2026-12-01 修正：逐命令 execve 下 CLI 进程 pid 必然先于
    会话死亡，拿它判死会把活会话误判为已退出、任一 acquire 即机械夺权——出口链盲审 F1）。

    优先记录**执行边界锚**（l1 会话 leader 的 sid/sid_start/boot）：逐命令运行不影响它，
    终端关闭/宿主会话结束才判死，正是「持有者已消失」复位想覆盖的真实场景。
    无 l1 锚（无会话 leader 的环境）退回本进程 pid——此时该进程即调用者自身所在边界，
    判死语义与旧实现一致（acquire 侧调用进程与登记进程同源）。
    不可核实返回 None（探测维持人工 repair 出口）。
    """
    from . import lock as lock_mod
    from . import session as session_mod

    try:
        anchor = session_mod.l1_anchor()
    except Exception:
        anchor = None
    if anchor and isinstance(anchor.get("sid"), int) and anchor.get("sid_start") is not None:
        return {"sid": anchor["sid"], "boot": anchor.get("boot"),
                "sid_start": anchor["sid_start"]}
    pid = os.getpid()
    try:
        start = lock_mod.proc_start(pid)
    except Exception:
        start = None
    if start is None:
        return None
    return {"pid": pid, "start": start}


def probe_holder(record):
    """读 writer 记录里的持有者存活事实，判定其是否仍是同一执行边界。

    优先核 `holder.session_anchor`（l1 会话 leader：sid 存在且 sid_start 匹配 → 持有会话
    的执行边界仍在——逐命令 execve 不影响 sid；sid 消失或 sid_start 失配（会话 leader 被复用）
    → 判死。boot 与当前不一致 → 机器已重启，同样判死）。
    无会话锚时回退 `holder.process`（授予进程 pid）：此时登记进程即授予边界本身，
    判定语义与旧实现一致。

    返回 (alive, facts)：alive=False 且 reason ∈ {process gone, pid reused} 时，
    `dead_holder_reset` 可机械复位；无登记/不可判 → (None, reason)——维持人工 repair。
    只读 /proc 与记录本身，不碰锁文件（锁 holder 行会随每次取锁被覆写，不能作依据）。
    """
    holder = (record or {}).get("holder") or {}
    from . import lock as lock_mod

    anchor = holder.get("session_anchor")
    if isinstance(anchor, dict) and anchor.get("sid") is not None:
        sid = anchor.get("sid")
        recorded_start = anchor.get("sid_start")
        from . import session as _session_mod

        current_boot = _session_mod.boot_id()
        if anchor.get("boot") and current_boot and anchor.get("boot") != current_boot:
            return False, {"reason": "holder process not running", "sid": sid,
                           "kind": "session-anchor", "start": recorded_start,
                           "cause": "machine rebooted"}
        state, actual_start = lock_mod.proc_state(sid)
        if state == "gone":
            return False, {"reason": "holder process not running", "sid": sid,
                           "kind": "session-anchor", "start": recorded_start}
        if state == "unknown":
            return None, {"reason": "holder process unreadable", "sid": sid,
                          "kind": "session-anchor", "start": recorded_start}
        if recorded_start and actual_start != recorded_start:
            return False, {"reason": "pid reused by another process", "sid": sid,
                           "kind": "session-anchor",
                           "recorded_start": recorded_start, "actual_start": actual_start}
        return True, {"sid": sid, "kind": "session-anchor", "start": actual_start}
    fact = holder.get("process")
    if not isinstance(fact, dict) or not fact.get("pid"):
        return None, {"reason": "no process fact recorded"}
    pid = fact.get("pid")
    recorded_start = fact.get("start")
    state, actual_start = lock_mod.proc_state(pid)
    if state == "gone":
        return False, {"reason": "holder process not running", "pid": pid, "start": recorded_start}
    if state == "unknown":
        # 读不到 /proc 不等于进程已死：不可判一律走人工 repair，不做机械复位。
        return None, {"reason": "holder process unreadable", "pid": pid, "start": recorded_start}
    if recorded_start and actual_start != recorded_start:
        return False, {"reason": "pid reused by another process", "pid": pid,
                       "recorded_start": recorded_start, "actual_start": actual_start}
    return True, {"pid": pid, "start": actual_start}


def dead_holder_reset(record, probe_facts):
    """机械复位：锁内存活探测判「登记持锁者进程已死」时，把写权回 idle（代次+1）。

    前置由调用方在**同一把锁内**用 lock.verify_holder 核实（alive=False 且 reason
    为进程不在/PID 复用——不可判 reason 一律不走这里，维持人工 repair）。
    与 repair 复位同型：不删绑定、不改业务记录，maintenance_results 追加一条
    程序化复位回执（区别于人跑 repair 的回执：origin=auto-probe，附探测事实）。
    """
    if record.get("state") != "held":
        raise WriterError(f"writer not held: {record.get('state')}")
    before = dict(record)
    generation = int(record.get("generation", 0)) + 1
    updated = bump(record, state="idle", generation=generation, holder=None, handover=None,
                   checkpoint={"phase": "auto-reset", "at": records.now_str()})
    receipts = list(updated.get("maintenance_results") or [])
    receipts.append({
        "operation": "writer.dead-holder-reset",
        "origin": "auto-probe",
        "at": records.now_str(),
        "probe": probe_facts,
        "before": {"state": before.get("state"), "generation": before.get("generation"),
                   "holder": before.get("holder")},
        "after": {"state": "idle", "generation": generation, "holder": None},
    })
    updated["maintenance_results"] = receipts
    return updated


def checkpoint(record, detail):
    if record.get("state") != "held":
        raise WriterError("writer not held")
    return bump(record, checkpoint=detail)


def handover_begin(record, *, to_session_key, object_ref, decision):
    if record.get("state") != "held":
        raise WriterError("handover requires held writer")
    generation = int(record.get("generation", 0)) + 1
    return bump(
        record,
        state="recovering",
        generation=generation,
        handover={
            "from": (record.get("holder") or {}).get("id"),
            "receiver_session_key": to_session_key,
            "object_or_preparation": object_ref,
            "decision": decision,
            "invalidated_generation": record.get("generation"),
        },
        holder=None,
    )


def handover_accept(record, *, session_key, scope, checkpoint=None, process_fact=None):
    if record.get("state") != "recovering":
        raise WriterError("writer not recovering")
    handover = record.get("handover") or {}
    if handover.get("receiver_session_key") != session_key:
        raise WriterError("receiver does not match handover")
    generation = int(record.get("generation", 0)) + 1
    holder = attach_probe(holder_ref("session", session_key, scope, generation), process_fact)
    return bump(
        record,
        state="held",
        generation=generation,
        holder=holder,
        handover=None,
        checkpoint=checkpoint,
    )


def handover_cancel(record, *, from_session_key, checkpoint=None):
    """发起方在接收前取消交接：回空闲、清 waiting handover、代次递增（唯一实现）。"""
    if record.get("state") != "recovering":
        raise WriterError("writer not recovering")
    handover = record.get("handover") or {}
    if handover.get("from") != from_session_key:
        raise WriterError("only the initiating session can cancel")
    return bump(
        record,
        state="idle",
        generation=int(record.get("generation", 0)) + 1,
        holder=None,
        handover=None,
        checkpoint=checkpoint or {"step": "handover-cancelled", "at": records.now_str()},
    )


def maintenance_acquire(record, *, operation_id, scope, preview_digest):
    if record.get("state") != "idle":
        raise WriterError(f"writer not idle: {record.get('state')}")
    generation = int(record.get("generation", 0)) + 1
    return bump(
        record,
        state="held",
        generation=generation,
        holder=holder_ref("maintenance", operation_id, scope, generation),
        checkpoint={"operation": operation_id, "preview_digest": preview_digest},
    )


def owner_ref(kind, ident, scope_ref):
    return {"kind": kind, "id": ident, "scope_ref": scope_ref}


# --------------------------------------------------------------------------
# 维护回执派生（只读；首个写者读取时不回写 writer）
# --------------------------------------------------------------------------

DISPOSED_KINDS = ("commit", "reverse", "transfer", "uninstall")


def _disposition_complete(entry):
    disposition = entry.get("disposition") or {}
    decision = disposition.get("decision")
    evidence = disposition.get("evidence")
    kind = disposition.get("kind")
    if not isinstance(decision, dict) or not decision.get("choice"):
        return False
    if not evidence:
        return False
    if kind not in DISPOSED_KINDS:
        return False
    if decision.get("choice") != kind:
        # 处置决定必须明确授权这一种去向；reject 之类的答复不能当结案依据
        return False
    if kind == "transfer" and not disposition.get("target_task"):
        return False
    return True


def receipt_state(record, *, probe=None, disposition_probe=None):
    """把每一项 maintenance_results 派生为 persisted/applied_pending_commit/disposed/pending_check。

    disposed 需要同时满足「字段齐」与「事实可核」：`disposition_probe` 不给就按待核对处理，
    不允许只凭非空字段结案（机制稿 §4.5、D27）。
    """
    results = []
    for entry in record.get("maintenance_results") or []:
        operation = entry.get("operation")
        if not isinstance(entry, dict) or not operation:
            results.append({"operation": operation, "state": "pending_check",
                            "facts": {"reason": "unparseable receipt", "paths": _receipt_paths(entry)}})
            continue
        if _disposition_complete(entry):
            if disposition_probe is None:
                results.append({"operation": operation, "state": "pending_check",
                                "facts": {"reason": "disposition cannot be verified without a fact probe",
                                          "paths": _receipt_paths(entry)}})
                continue
            try:
                verified = disposition_probe(entry)
            except Exception as exc:  # 只读探测失败按待核对
                results.append({"operation": operation, "state": "pending_check",
                                "facts": {"reason": f"disposition probe failed: {exc}",
                                          "paths": _receipt_paths(entry)}})
                continue
            if not verified:
                results.append({"operation": operation, "state": "pending_check",
                                "facts": {"reason": "disposition facts cannot be verified",
                                          "disposition": entry.get("disposition"),
                                          "paths": _receipt_paths(entry)}})
                continue
            results.append(
                {
                    "operation": operation,
                    "state": "disposed",
                    "facts": {"disposition": entry.get("disposition")},
                }
            )
            continue
        if probe is not None:
            try:
                persisted = bool(probe(entry))
            except Exception as exc:  # 只读探测失败按待核对
                results.append(
                    {"operation": operation, "state": "pending_check",
                     "facts": {"reason": f"probe failed: {exc}", "paths": _receipt_paths(entry)}}
                )
                continue
            if persisted:
                results.append(
                    {
                        "operation": operation,
                        "state": "persisted",
                        "facts": {"head_before": entry.get("head_before")},
                    }
                )
                continue
        if entry.get("result") == "applied_pending_commit":
            results.append(
                {
                    "operation": operation,
                    "state": "applied_pending_commit",
                    "facts": {"paths": _receipt_paths(entry)},
                }
            )
        else:
            results.append(
                {"operation": operation, "state": "pending_check",
                 "facts": {"result": entry.get("result"), "paths": _receipt_paths(entry)}}
            )
    for result in results:
        # 期望摘要供分类器区分"已装未提交"与"装完又被改"（2026-12-04 盲审 F3）
        result.setdefault("facts", {})["expected"] = receipt_expected_digests(
            record, result.get("operation"))
    return results


def _receipt_paths(entry):
    paths = []
    for change in entry.get("changes") or []:
        if isinstance(change, dict) and change.get("path"):
            paths.append(change["path"])
    return sorted(set(paths))


def receipt_expected_digests(record, operation):
    """该操作登记的各路径期望内容摘要（`changes[].after.digest`）；无登记摘要的路径不列。

    2026-12-04 盲审 F3：安装/升级回执 pending 期间，登记路径本来就该是"已装未提交"的脏文件；
    只有**内容与登记不一致**才说明它被任务改过，需要按框架资产/环境规则处理。
    """
    expected = {}
    for entry in record.get("maintenance_results") or []:
        if not isinstance(entry, dict):
            continue
        # 2026-12-05 盲审（r59 P5）：安装器写入的 operation 是 `install-<uuid>` /
        # `upgrade-<uuid>` / `install-repair-<uuid>`，精确相等匹配永远命中不了 →
        # `status.vendor_dirty` 恒空。改为“同名或以 `<名>-` 开头”。
        _op = str(entry.get("operation") or "")
        if not (_op == operation or _op.startswith(operation + "-")
                or (operation == "repair" and _op.endswith("-repair"))):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or not change.get("path"):
                continue
            after = change.get("after")
            digest = after.get("digest") if isinstance(after, dict) else after
            if isinstance(digest, str) and digest:
                expected[str(change["path"])] = digest
    return expected


def blocking_receipts(receipts, requested_paths):
    """与请求对象/路径重叠的未处置回执（WF_WIP_UNRESOLVED 的事实面）。"""
    overlaps = []
    for receipt in receipts:
        if receipt["state"] != "applied_pending_commit":
            continue
        paths = receipt["facts"].get("paths") or []
        if not paths or not requested_paths:
            overlaps.append(receipt)
            continue
        for path in requested_paths:
            if any(path == item or path.startswith(item.rstrip("/") + "/") for item in paths):
                overlaps.append(receipt)
                break
    return overlaps


def new_holder_id():
    return uuid.uuid4().hex


def exists(root):
    return os.path.exists(path_of(root))
