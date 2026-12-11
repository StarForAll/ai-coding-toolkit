#!/usr/bin/env python3
"""旧准备记录只读忽略，定义校验按定义各自独立（2026-12-11，R14）。

场景一：A、B 各校验自己的定义 → 都通过，且不创建/改写 `.wf/preparations/`。
场景二：预先存在的旧准备记录（含退役字段）在两次校验后字节不变。
red：注入「校验前要求准备记录」→ 校验被拒，场景一变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

A = "sess-PA"
B = "sess-PB"
MARKER = "<!-- wf-definition:v1 -->"
FROM = '''    workflow_id = _require_workflow_id(args)
    doc, problems, text, path = load_definition(ctx.root, workflow_id)'''
NEW = '''    workflow_id = _require_workflow_id(args)
    raise DefinitionError("WF_SEMANTIC_DECISION", {"reason": "injected: preparation record required"})
    doc, problems, text, path = load_definition(ctx.root, workflow_id)'''


def _definition(workflow_id):
    doc = {"format_version": 1, "workflow_id": workflow_id, "content_version": 1,
           "purpose": "准备记录隔离场景", "applicability": "已有基线", "inputs": {},
           "steps": [{"id": "confirm", "type": "human", "title": "确认", "required": True,
                      "skip": None, "inputs": [], "outputs": [], "question": "确认？",
                      "choices": ["yes", "no"], "human_points": []}],
           "completion": ["确认完成"]}
    return f"{MARKER}\n```json\n{json.dumps(doc, ensure_ascii=False, indent=2)}\n```\n\n# 说明\n"


def _write(project, workflow_id):
    directory = os.path.join(project, ".wf/user-workflows")
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, f"{workflow_id}.md"), "w", encoding="utf-8") as handle:
        handle.write(_definition(workflow_id))


def _validate(project, workflow_id, sid):
    return H.cli(project, ["definition", "validate", "--id", workflow_id, "--json"],
                 sid=sid, inputs={"generation": H.generation(project)})


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), FROM, NEW)

    _write(project, "a-def")
    _write(project, "b-def")
    legacy = os.path.join(project, ".wf/preparations/a-def.json")
    os.makedirs(os.path.dirname(legacy), exist_ok=True)
    with open(legacy, "w", encoding="utf-8") as handle:
        json.dump({"schema_version": 1, "id": "a-def", "ended_at": None,
                   "retained_wip": [{"path": ".wf/user-workflows/a-def.md"}]}, handle)
    before = open(legacy, "rb").read()
    problems = []

    for sid, workflow_id in ((A, "a-def"), (B, "b-def"), (A, "a-def")):
        rc, payload = _validate(project, workflow_id, sid)
        if rc != 0 or (payload or {}).get("code") != "WF_OK":
            problems.append(f"{workflow_id} 校验失败：{(payload or {}).get('code')} "
                            f"{((payload or {}).get('facts') or {}).get('problems')}")

    if open(legacy, "rb").read() != before:
        problems.append("旧准备记录被改写（应只读忽略）")
    if not os.path.isfile(legacy):
        problems.append("旧准备记录被删除（应只读忽略，不迁移）")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
