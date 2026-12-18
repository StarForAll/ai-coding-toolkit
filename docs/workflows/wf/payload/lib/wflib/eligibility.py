"""eligibility.py — 任务/实例记录的资格与冻结判定（单一来源）。

所有读写入口、推荐入口与间接写入（规范依赖解除、规范改名同步、替换下游重连、
实例任务操作、创建请求续做、状态/就绪视图）共用这一判定，不再各自按
`status`/`terminal`/`schema_version` 重写。

回答六件事：
- `schema_current`：是否当前 schema（旧 schema 只读，不迁移）；
- `readable`：记录是否可读（不可读不冒充不存在，也不当可写）；
- `direct_write`：是否允许直接修改该记录；
- `indirect_write`：是否允许被其他对象间接修改（如依赖解除、改名同步、替换重连）；
- `recovery_target`：是否允许成为恢复对象（仅当前 schema 的已终态记录可作为原操作
  记录组续做的对象；调用方仍须核“确实待提交”）；
- `recommendable`：是否允许被状态/就绪/下一步推荐为正常可推进对象。
"""

from __future__ import annotations

TASK_SCHEMA_VERSION = 2
RUN_SCHEMA_VERSION = 2


def _unreadable(kind, reason):
    return {
        "kind": kind,
        "id": None,
        "readable": False,
        "schema_current": False,
        "frozen": True,
        "direct_write": False,
        "indirect_write": False,
        "recovery_target": False,
        "recommendable": False,
        "reason": reason or "record unreadable",
        "status": None,
        "terminal": None,
    }


def _task_or_run(kind, record, *, schema_version, frozen, readable):
    if not readable or not isinstance(record, dict):
        return _unreadable(kind, "record unreadable")
    schema_current = record.get("schema_version") == schema_version
    writable = bool(schema_current and not frozen)
    if not schema_current:
        reason = "legacy record schema is read-only"
    elif frozen:
        reason = "record is archived or terminal"
    else:
        reason = None
    return {
        "kind": kind,
        "id": record.get("id"),
        "readable": True,
        "schema_current": schema_current,
        "frozen": bool(frozen),
        "direct_write": writable,
        "indirect_write": writable,
        "recovery_target": bool(schema_current and frozen),
        "recommendable": writable,
        "reason": reason,
        "status": record.get("status"),
        "terminal": record.get("terminal"),
    }


def task_record(task, *, readable=True):
    """任务记录的资格判定（唯一实现）。"""
    if isinstance(task, dict):
        frozen = task.get("status") == "archived" or bool(task.get("terminal"))
    else:
        frozen = True
    return _task_or_run("task", task, schema_version=TASK_SCHEMA_VERSION,
                        frozen=frozen, readable=readable)


def run_record(run, *, readable=True):
    """实例记录的资格判定（唯一实现）。"""
    if isinstance(run, dict):
        frozen = run.get("terminal") is not None
    else:
        frozen = True
    return _task_or_run("run", run, schema_version=RUN_SCHEMA_VERSION,
                        frozen=frozen, readable=readable)


def task_legacy_problem(task):
    """旧任务记录的只读诊断事实；当前 schema 返回 None。"""
    schema = task.get("schema_version") if isinstance(task, dict) else None
    if schema == TASK_SCHEMA_VERSION:
        return None
    return {"legacy": True, "record_schema": schema,
            "current_schema": TASK_SCHEMA_VERSION}


def run_legacy_problem(run):
    """旧实例记录的只读诊断事实；当前 schema 返回 None。"""
    schema = run.get("schema_version") if isinstance(run, dict) else None
    if schema == RUN_SCHEMA_VERSION:
        return None
    return {"legacy": True, "record_schema": schema,
            "current_schema": RUN_SCHEMA_VERSION}
