#!/usr/bin/env python3
"""定义校验不需要准备记录（2026-12-11，R14：准备记录已退役）。

obligation（设计稿 §5.7）：定义校验只读文件、不写准备记录，也不是 `run create` 的前置；
旧 `.wf/preparations/` 目录只读忽略。`definition prepare` 子动作已删除。

red：注入「校验前要求准备记录」→ `definition validate` 被拒，目标断言变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

SID = "sess-PREP"
MARKER = "<!-- wf-definition:v1 -->"

FROM = '''    workflow_id = _require_workflow_id(args)
    doc, problems, text, path = load_definition(ctx.root, workflow_id)'''
TO = '''    workflow_id = _require_workflow_id(args)
    raise DefinitionError("WF_SEMANTIC_DECISION", {"reason": "injected: preparation record required"})
    doc, problems, text, path = load_definition(ctx.root, workflow_id)'''


def _definition(workflow_id="prep-demo"):
    doc = {"format_version": 1, "workflow_id": workflow_id, "content_version": 1,
           "purpose": "准备记录已退役场景", "applicability": "已有基线", "inputs": {},
           "steps": [{"id": "confirm", "type": "human", "title": "确认", "required": True,
                      "skip": None, "inputs": [], "outputs": [], "question": "确认？",
                      "choices": ["yes", "no"], "human_points": []}],
           "completion": ["确认完成"]}
    body = json.dumps(doc, ensure_ascii=False, indent=2)
    return f"{MARKER}\n```json\n{body}\n```\n\n# 说明\n"


def _write_definition(project, workflow_id):
    directory = os.path.join(project, ".wf/user-workflows")
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, f"{workflow_id}.md"), "w", encoding="utf-8") as handle:
        handle.write(_definition(workflow_id))


def _cli(project, args, sid=SID):
    return H.cli(project, args + ["--json"], sid=sid,
                 inputs={"generation": H.generation(project)})


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), FROM, TO)

    _write_definition(project, "prep-demo")
    problems = []

    # ① 定义校验通过，且**不写**准备记录
    rc, payload = _cli(project, ["definition", "validate", "--id", "prep-demo"])
    if rc != 0 or (payload or {}).get("code") != "WF_OK":
        problems.append(f"定义校验未通过：{(payload or {}).get('code')} "
                        f"{((payload or {}).get('facts') or {}).get('problems')}")
    if os.path.isdir(os.path.join(project, ".wf/preparations")):
        if os.listdir(os.path.join(project, ".wf/preparations")):
            problems.append("定义校验仍写了准备记录")

    # ② `definition prepare` 子动作必须不存在（未知子动作 → WF_USAGE_INVALID）
    rc, payload = _cli(project, ["definition", "prepare", "--id", "prep-demo"])
    if (payload or {}).get("code") != "WF_USAGE_INVALID":
        problems.append(f"definition prepare 仍被接受：{(payload or {}).get('code')}")

    # ③ 旧准备记录只读：内容不变，也不影响校验
    legacy = os.path.join(project, ".wf/preparations/prep-demo.json")
    os.makedirs(os.path.dirname(legacy), exist_ok=True)
    old = {"schema_version": 1, "id": "prep-demo", "ended_at": None,
           "authorization": {"scope_paths": [".wf/user-workflows/prep-demo.md"]}}
    with open(legacy, "w", encoding="utf-8") as handle:
        json.dump(old, handle, ensure_ascii=False)
    before = open(legacy, "rb").read()
    rc, payload = _cli(project, ["definition", "validate", "--id", "prep-demo"])
    if rc != 0:
        problems.append(f"旧准备记录让校验失败：{(payload or {}).get('code')}")
    if open(legacy, "rb").read() != before:
        problems.append("旧准备记录被改写（应只读忽略）")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
