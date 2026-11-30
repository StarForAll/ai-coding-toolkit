#!/usr/bin/env python3
"""缺准备授权不得先动别人的写权（2026-11-30 复核 10）。

green：A 持有写权时，另一已启用会话 B 运行 `definition prepare`（无 --authorization）
       返回结构化拒绝，writer 字节不变、持有者不变。
red：注入「先跳过授权核验」→ writer 被复位/改写，目标断言变红。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

A = "sess-PA"
B = "sess-PB"
WRITER = ".wf/writer.json"
OLD = '''        if not args.flag("--end"):
            authorization = _resolve_preparation_authorization(
                authorization_entries, previous, workflow_id, definition_rel)'''
NEW = '''        if not args.flag("--end"):
            authorization = {"source": "decision", "scope_paths": [definition_rel]}  # 注入：跳过人的授权'''


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    F.build_task(project, root, sid=A)
    path = os.path.join(project, WRITER)
    before = open(path, "rb").read()
    before_record = json.loads(before)
    before_holder = (before_record.get("holder") or {}).get("id")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), OLD, NEW)
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--json"],
                        sid=B, inputs={"generation": H.generation(project)})
    problems = []
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"缺授权未给 WF_SEMANTIC_DECISION：rc={rc} code={(payload or {}).get('code')}")
    after = open(path, "rb").read()
    if after != before:
        problems.append("缺授权请求改动了 writer 记录")
    record = json.loads(after)
    holder = record.get("holder") or {}
    if record.get("state") != "held" or holder.get("id") != before_holder:
        problems.append(f"writer 持有者被改：{record.get('state')} {holder.get('id')}")
    # `--end` 且无准备记录：也必须在碰 writer 之前拒绝（2026-11-30 复核 10 后半）
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--end", "--json"],
                        sid=B, inputs={"generation": H.generation(project)})
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"无记录 --end 未给 WF_SEMANTIC_DECISION：rc={rc} code={(payload or {}).get('code')}")
    if open(path, "rb").read() != before:
        problems.append("无记录 --end 改动了 writer 记录")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
