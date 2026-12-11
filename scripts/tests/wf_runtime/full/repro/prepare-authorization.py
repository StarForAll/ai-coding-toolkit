#!/usr/bin/env python3
"""2026-12-11：`definition prepare` 不再需要准备范围授权，`--end` 不处置工作区。

obligation（设计稿 §5.7）：准备记录只用于中断接续/审计，不是创建前置，也不承载范围授权；
`--end` 只写 `ended_at`，未提交定义由人按普通 Git 决定。旧记录只读兼容。

red：注入「无准备记录时要求授权」→ 无授权 prepare 被拒，目标断言变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

SID = "sess-PREP"
MARKER = "<!-- wf-definition:v1 -->"

FROM = '''        if args.flag("--end"):
            _require_preparation_record(previous, workflow_id)
            return _end_preparation(ctx, workflow_id, previous)
'''
TO = '''        if not args.flag("--end") and not previous:
            raise DefinitionError("WF_SEMANTIC_DECISION", {"reason": "injected: authorization required"})
        if args.flag("--end"):
            _require_preparation_record(previous, workflow_id)
            return _end_preparation(ctx, workflow_id, previous)
'''


def _definition(workflow_id="prep-demo"):
    doc = {"format_version": 1, "workflow_id": workflow_id, "content_version": 1,
           "purpose": "准备记录场景", "applicability": "已有基线", "inputs": {},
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


def _prepare(project, workflow_id, extra=(), sid=SID):
    return H.cli(project, ["definition", "prepare", "--id", workflow_id, *extra, "--json"],
                 sid=sid, inputs={"generation": H.generation(project)})


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/runs.py"), FROM, TO)

    _write_definition(project, "prep-demo")
    record_path = os.path.join(project, ".wf/preparations/prep-demo.json")
    problems = []

    # ① 无授权 prepare 成功并落记录；记录不含 authorization/scope_paths
    _, payload = _prepare(project, "prep-demo")
    if (payload or {}).get("code") != "WF_OK":
        problems.append(f"无授权 prepare 被拒：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    if not os.path.isfile(record_path):
        problems.append("无授权 prepare 未落准备记录")
    else:
        record = json.load(open(record_path, encoding="utf-8"))
        for key in ("authorization", "scope_paths", "retained_wip"):
            if key in record:
                problems.append(f"新记录仍写退役字段 {key}")

    # ② 同定义重跑幂等
    _, payload = _prepare(project, "prep-demo")
    if (payload or {}).get("code") != "WF_OK":
        problems.append(f"重跑 prepare 失败：{(payload or {}).get('code')}")

    # ③ 未提交定义不再阻断 `--end`；只写 ended_at
    with open(os.path.join(project, ".wf/user-workflows/prep-demo.md"), "a",
              encoding="utf-8") as handle:
        handle.write("\n<!-- 未提交备注 -->\n")
    _, payload = _prepare(project, "prep-demo", extra=("--end",))
    if (payload or {}).get("code") != "WF_OK":
        problems.append(f"未提交定义仍阻断结束：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    if os.path.isfile(record_path):
        ended = json.load(open(record_path, encoding="utf-8"))
        if not ended.get("ended_at"):
            problems.append("结束准备未记 ended_at")
    else:
        problems.append("结束准备未落记录")

    # ④ 退役旗标必须按未知参数拒绝
    for flag in ("--authorization", "--authorization-draft", "--disposition"):
        _, payload = _prepare(project, "prep-demo", extra=(flag, "x"))
        if (payload or {}).get("code") != "WF_USAGE_INVALID":
            problems.append(f"{flag} 未被拒：{(payload or {}).get('code')}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
