#!/usr/bin/env python3
"""准备记录按定义隔离，且不再需要授权（2026-12-11）。

场景一：B 无 `--authorization` 准备 b-def → WF_OK 并落记录。
场景二：A 准备 a-def；B 准备 b-def 不改写 A 的记录。
场景三：`--end` 且无准备记录 → WF_ACTION_INCOMPLETE，不创建记录。
red：注入「无记录时要求授权」→ 场景一变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

A = "sess-PA"
B = "sess-PB"
MARKER = "<!-- wf-definition:v1 -->"
OLD = '''        if args.flag("--end"):
            _require_preparation_record(previous, workflow_id)
            return _end_preparation(ctx, workflow_id, previous)
'''
NEW = '''        if not args.flag("--end") and not previous:
            raise DefinitionError("WF_SEMANTIC_DECISION", {"reason": "injected: authorization required"})
        if args.flag("--end"):
            _require_preparation_record(previous, workflow_id)
            return _end_preparation(ctx, workflow_id, previous)
'''


def _definition(workflow_id):
    doc = {"format_version": 1, "workflow_id": workflow_id, "content_version": 1,
           "purpose": "准备记录隔离场景", "applicability": "已有基线", "inputs": {},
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
    H.ensure_project_config(project)
    _write_definition(project, "a-def")
    _write_definition(project, "b-def")
    inputs = {"generation": H.generation(project)}

    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), OLD, NEW)
    problems = []

    # 场景一：B 无授权 → WF_OK 且落记录
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--json"],
                        sid=B, inputs=inputs)
    if rc != 0 or (payload or {}).get("code") != "WF_OK":
        problems.append(f"无授权 prepare 被拒：rc={rc} code={(payload or {}).get('code')}")
    if not os.path.exists(_prep_path(project, "b-def")):
        problems.append("无授权 prepare 未落记录")

    # 场景三：`--end` 且无记录 → WF_ACTION_INCOMPLETE
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "c-def", "--end", "--json"],
                        sid=B, inputs=inputs)
    if rc == 0 or (payload or {}).get("code") != "WF_ACTION_INCOMPLETE":
        problems.append(f"无记录 --end 未给 WF_ACTION_INCOMPLETE：rc={rc} code={(payload or {}).get('code')}")
    if os.path.exists(_prep_path(project, "c-def")):
        problems.append("无记录 --end 创建了准备记录")

    # 场景二：A 准备 a-def；B 准备 b-def 不改写 A 的记录
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "a-def", "--json"],
                        sid=A, inputs=inputs)
    if rc != 0:
        problems.append(f"A 准备 a-def 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    a_path = _prep_path(project, "a-def")
    before = open(a_path, "rb").read() if os.path.exists(a_path) else None
    rc, payload = H.cli(project, ["definition", "prepare", "--id", "b-def", "--json"],
                        sid=B, inputs=inputs)
    if rc != 0:
        problems.append(f"B 准备 b-def 失败：{(payload or {}).get('code')}")
    if before is not None and open(a_path, "rb").read() != before:
        problems.append("B 的准备请求改动了 A 的准备记录")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
