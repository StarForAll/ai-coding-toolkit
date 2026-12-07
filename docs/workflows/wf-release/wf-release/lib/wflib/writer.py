"""writer.py — 项目写入权记录与维护回执派生（机制稿 §4.2、§4.5）。

所有函数假定调用方已在同一最小互斥（`lock.acquire`）内。
"""

from __future__ import annotations

import os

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
    "maintenance_results",
)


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
        "maintenance_results": [],
    }


SUPPORTED_SCHEMA = 1


def require_supported(record, error_cls=Exception):
    """Only schema and receipt shape are live facts.

    The old writer state machine (idle/held/recovering, generation, holder,
    handover, checkpoint) was retired on 2026-12-05. Old records may still carry
    those keys; they are ignored here so legacy data does not block writes.
    """
    if not isinstance(record, dict):
        raise error_cls("WF_RECORD_INVALID", {"reason": "writer record is not an object"})
    schema = record.get("schema_version")
    if schema != SUPPORTED_SCHEMA:
        raise error_cls("WF_RECORD_INVALID",
                        {"reason": "unsupported writer schema", "schema_version": schema,
                         "supported": SUPPORTED_SCHEMA})
    receipts = record.get("maintenance_results")
    if receipts is not None and not isinstance(receipts, list):
        raise error_cls("WF_RECORD_INVALID",
                        {"reason": "maintenance_results must be an array"})
    return record


def load(root, default=None):
    """读 writer 记录；维护回执按 operation 合并 journal（新回执只写 journal）。

    旧记录里的 `maintenance_results` 仍是读取面；journal 里同 operation 的条目优先
    （新维护路径不再写 writer）。缺失/损坏的 journal 只跳过，不阻断读取。
    """
    record = records.load_json(path_of(root), default)
    if not isinstance(record, dict):
        return record
    try:
        from . import maintenance as maintenance_mod

        entries, _problems = maintenance_mod.load(root)
    except Exception:  # noqa: BLE001 — 读端不因账本异常丢掉 writer 事实
        entries = []
    if not entries:
        return record
    merged = {}
    order = []
    for entry in list(record.get("maintenance_results") or []) + list(entries):
        if not isinstance(entry, dict):
            continue
        operation = entry.get("operation")
        if operation not in merged:
            order.append(operation)
        merged[operation] = entry
    record = dict(record)
    record["maintenance_results"] = [merged[key] for key in order]
    return record


def bump(record, **changes):
    """Compatibility helper for maintenance scripts (not a session write gate)."""
    updated = dict(record)
    updated.update(changes)
    updated["revision"] = int(record.get("revision", 0)) + 1
    return updated


def holder_ref(kind, ident, scope, generation):
    return {"kind": kind, "id": ident, "scope": scope, "generation": generation}


def maintenance_acquire(record, *, operation_id, scope, preview_digest):
    """Maintenance-only compatibility state.

    Runtime write gating no longer reads state/generation/holder; this helper keeps
    authoring install/upgrade scripts and their receipts working while they still
    record the legacy maintenance hold for their own preview/apply protocol.
    """
    generation = int(record.get("generation", 0)) + 1
    return bump(
        record,
        state="held",
        generation=generation,
        holder=holder_ref("maintenance", operation_id, scope, generation),
        checkpoint={"operation": operation_id, "preview_digest": preview_digest},
    )


def release(record):
    """Maintenance-only compatibility release; not used as a runtime write gate."""
    generation = int(record.get("generation", 0)) + 1
    return bump(record, state="idle", generation=generation, holder=None, handover=None)




def save(root, record):
    record = dict(record)
    record["updated_at"] = records.now_str()
    records.write_json(path_of(root), record)
    # 2026-12-05：代次只作诊断，不再同步会话侧车（无判定消费点）。
    return record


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


def exists(root):
    return os.path.exists(path_of(root))
