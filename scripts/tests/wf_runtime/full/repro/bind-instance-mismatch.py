#!/usr/bin/env python3
"""F5-6／R50-04（2026-12-06 收敛，2026-12-08 对齐）：对象标识只作定位事实，不是写入许可。

缺陷形态：把「绑定/实例标识」重新当成写权限——没有持久绑定、或标识与记录不符时就拒绝写入，
导致同一会话换个入口（或压缩后恢复）被误拒。
green 面：显式对象的写入不需要持久绑定；red 面：注入「写入必须先有绑定文件」后目标断言变红。

（2026-12-08：原注入点 `write_scope` 的实例标识分支已随「实例标识不作写权限」退役，
注入改为模拟同一缺陷族的当前可复现形态：写入口要求持久绑定文件存在。）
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
        # 注入形态要模拟**旧缺陷**：写入要求「本会话已有持久绑定文件」，否则按
        # WF_BINDING_MISMATCH 拒绝——而不是让整个写入口崩溃（内部错误会被判成前置失败，
        # 证不到目标断言）。
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"),
                "def cmd_task_resume(ctx, args):",
                "def cmd_task_resume(ctx, args):\n"
                "    import os as _os\n"
                "    from . import session as _session_mod\n"
                "    if not _os.path.isfile(_session_mod.binding_path(ctx.root, ctx.key())):\n"
                "        raise TaskError(\"WF_BINDING_MISMATCH\",\n"
                "                        {\"reason\": \"injected: write requires a persisted binding\"})\n")
    task_id, _task_dir = F.build_task(project, root)
    before = H.generation(project)
    rc, payload = H.cli(project, ["task-resume", "--task", task_id, "--json"],
                        sid="sess-R", inputs={"generation": before})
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
