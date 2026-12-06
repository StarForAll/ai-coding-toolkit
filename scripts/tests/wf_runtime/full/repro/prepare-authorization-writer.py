#!/usr/bin/env python3
"""缺准备授权不得先落准备记录（会话写权退役后重写）。

场景一（缺授权）：B 运行 `definition prepare`（无 --authorization）→ 结构化拒绝
       （WF_SEMANTIC_DECISION），且不创建 `.wf/preparations/b-def.json`。
场景二（他人已有准备记录）：A 按人授权准备 a-def；B 无授权准备 b-def 仍被拒，
       A 的准备记录字节不变（准备记录是会话侧事实，不被无授权请求改写）。
场景三（`--end` 且无准备记录）：拒绝为 WF_ACTION_INCOMPLETE，不创建记录。
red：注入「先跳过授权核验」→ 场景一落下 b-def 记录 → 目标断言变红。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

A = "sess-PA"
B = "sess-PB"
MARKER = "<!-- wf-definition:v1 -->"
OLD = '''        if not args.flag("--end"):
            authorization = _resolve_preparation_authorization(
                authorization_entries, previous, workflow_id, definition_rel)'''
NEW = '''        if not args.flag("--end"):
            authorization = {"source": "decision", "scope_paths": [definition_rel]}  # 注入：跳过人的授权'''


def _definition(workflow_id):
    doc = {"format_version": 1, "workflow_id": workflow_id, "content_version": 1,
           "purpose": "准备授权零写入场景", "applicability": "已有基线", "inputs": {},
           "steps": [{"id": "confirm", "type": "human", "title": "确认", "required": True,
                      "skip": None, "inputs": [], "outputs": [], "question": "确认？",
                      "choices": ["yes", "no"], "human_points": []}],
           "completion": ["确认完成"]}
    return f"{MARKER}\n```json\n{json.dumps(doc, ensure_ascii=False, indent=2)}\n```\n\n# 说明\n"


def _write_definition(project, workflow_id):
    directory = os.path.join(project, ".wf/user-workflows")
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, f"{workflow_id}.md"), "w", encoding="utf-8") as handle:
        handle.write(_definition(workflow_id))


def _prep_path(project, workflow_id):
    return os.path.join(project, ".wf/preparations", f"{workflow_id}.json")


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    _write_definition(project, "a-def")
    _write_definition(project, "b-def")
    inputs = {"generation": H.generation(project)}

    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), OLD, NEW)

    # ── 场景一：B 无授权 → WF_SEMANTIC_DECISION，且不落准备记录 ──
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--json"],
                        sid=B, inputs=inputs)
    problems = []
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"缺授权未给 WF_SEMANTIC_DECISION：rc={rc} code={(payload or {}).get('code')}")
    if os.path.exists(_prep_path(project, "b-def")):
        problems.append("缺授权请求落下了准备记录")

    # ── 场景三：`--end` 且无准备记录 → 拒绝且不创建记录 ──
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--end", "--json"],
                        sid=B, inputs=inputs)
    if rc == 0 or (payload or {}).get("code") != "WF_ACTION_INCOMPLETE":
        problems.append(f"无记录 --end 未给 WF_ACTION_INCOMPLETE：rc={rc} code={(payload or {}).get('code')}")
    if os.path.exists(_prep_path(project, "b-def")):
        problems.append("无记录 --end 创建了准备记录")

    # ── 场景二：A 按授权准备 a-def；B 的无授权请求不得改写 A 的记录 ──
    auth = H.prepare_authorization(project, root, "a-def", sid=A, inputs=inputs)
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "a-def",
                                  "--authorization", auth, "--json"], sid=A, inputs=inputs)
    if rc != 0:
        raise H.Precondition(f"A 准备 a-def 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    a_path = _prep_path(project, "a-def")
    before = open(a_path, "rb").read()
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--json"],
                        sid=B, inputs=inputs)
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"他人已有准备记录时仍放行无授权准备：rc={rc} code={(payload or {}).get('code')}")
    if open(a_path, "rb").read() != before:
        problems.append("无授权请求改动了他人准备记录")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
