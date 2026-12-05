#!/usr/bin/env python3
"""缺准备授权不得先动别人的写权（2026-11-30 复核 10；2026-12-01 F1 后重写场景）。

场景一（缺授权·writer 空闲）：B 运行 `definition prepare`（无 --authorization），
       writer 空闲时返回结构化拒绝（WF_SEMANTIC_DECISION），writer 字节不变。
场景二（他人写权·边界存活）：A 持有写权且其执行边界锚存活（F1 修复：逐命令 execve
       不再把活会话误判为已退出）→ B 的 prepare 报 WF_WRITER_BUSY，writer 字节、
       持有者不变——不再借"探针判死"复位别人的写权。
场景三（`--end` 且无准备记录）：也必须在碰 writer 之前拒绝。
red：注入「先跳过授权核验」→ 场景一下 writer 被写入 → 目标断言变红。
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
    # ── 场景一：writer 空闲，B 无授权 → WF_SEMANTIC_DECISION、零写入 ──
    project = H.deploy(root)
    F.build_task(project, root, sid=A)
    path = os.path.join(project, WRITER)
    # A 收工释放写权（stop --decision keep），让 writer 回空闲
    stop_decision = os.path.join(root, "r6_stop.json")
    json.dump([F.decision(["pkg/a.py"], "keep")], open(stop_decision, "w", encoding="utf-8"),
              ensure_ascii=False)
    rc, payload = H.cli(project, ["stop", "--decision", stop_decision, "--json"], sid=A,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"场景一前置失败：stop 失败：{(payload or {}).get('code')}")
    idle_record = json.loads(open(path, "rb").read())
    if idle_record.get("state") != "idle":
        raise H.Precondition(f"场景一前置失败：writer 未空闲：{idle_record.get('state')}")
    before = open(path, "rb").read()
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), OLD, NEW)
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--json"],
                        sid=B, inputs={"generation": H.generation(project)})
    problems = []
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"缺授权未给 WF_SEMANTIC_DECISION：rc={rc} code={(payload or {}).get('code')}")
    if open(path, "rb").read() != before:
        problems.append("缺授权请求改动了 writer 记录")
    # ── 场景三：`--end` 且无准备记录 → 碰 writer 前拒绝 ──
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--end", "--json"],
                        sid=B, inputs={"generation": H.generation(project)})
    if rc == 0 or (payload or {}).get("code") != "WF_ACTION_INCOMPLETE":
        problems.append(f"无记录 --end 未给 WF_ACTION_INCOMPLETE：rc={rc} code={(payload or {}).get('code')}")
    if open(path, "rb").read() != before:
        problems.append("无记录 --end 改动了 writer 记录")
    # ── 场景二：A 重新取得写权、边界锚存活 → busy 而非复位 ──
    rc, payload = H.cli(project, ["writer", "acquire", "--json"], sid=A,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"A 重新取写权失败：{payload}")
    before = open(path, "rb").read()
    before_record = json.loads(before)
    before_holder = (before_record.get("holder") or {}).get("id")
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "c-def", "--json"],
                        sid=B, inputs={"generation": H.generation(project)})
    # 2026-12-04 撤单写者互斥：他人持有写权不再阻断准备；准备记录（本会话侧事实）不得被改写
    if (payload or {}).get("code") == "WF_WRITER_BUSY":
        problems.append(f"他人持有写权仍在阻断准备：{(payload or {}).get('code')}")
    after = open(path, "rb").read()
    if after != before:
        problems.append("busy 请求改动了 writer 记录")
    record = json.loads(after)
    holder = record.get("holder") or {}
    if record.get("state") != "held" or holder.get("id") != before_holder:
        problems.append(f"writer 持有者被改：{record.get('state')} {holder.get('id')}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
