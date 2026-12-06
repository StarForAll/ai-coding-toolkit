#!/usr/bin/env python3
"""F5-6／R50-04（2026-12-06 收敛）：实例标识只作会话事实，不再阻断写入。

缺陷形态：把实例标识重新当成写权限，导致同一会话的不同实例/压缩后恢复被误拒。
green 面：实例标识不符仍可推进；red 面：注入后写入口重新阻断即失败。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        # 注入形态要模拟**旧缺陷**：实例标识不符时按 WF_BINDING_MISMATCH 拒绝写入，
        # 而不是让整个写入口崩溃（内部错误会被判成前置失败，证不到目标断言）。
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"),
                "def write_scope(ctx, task_id):",
                "def write_scope(ctx, task_id):\n"
                "    from . import session as _session_mod\n"
                "    _bound = _session_mod.load_binding(ctx.root, ctx.key()) or {}\n"
                "    _given = (ctx.session() or {}).get(\"instance_id\")\n"
                "    if _given and _bound.get(\"instance_id\") and _given != _bound.get(\"instance_id\"):\n"
                "        raise TaskError(\"WF_BINDING_MISMATCH\", {\"reason\": \"injected instance mismatch\"})\n")
    task_id, _task_dir = F.build_task(project, root)
    before = H.generation(project)
    rc, payload = H.cli(project, ["task-resume", "--task", task_id, "--json"],
                        sid="sess-R", inputs={"generation": before},
                        instance_id="f" * 32)
    H.require_business_code(payload, rc)
    after = H.generation(project)

    problems = []
    if rc != 0:
        problems.append(f"实例标识不符被拒：rc={rc} code={(payload or {}).get('code')}")
    if (payload or {}).get("code") != "WF_OK":
        problems.append(f"原因码不是 WF_OK：{(payload or {}).get('code')}")
    if after != before:
        problems.append(f"写入路径改写了写权代次：{before} -> {after}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
