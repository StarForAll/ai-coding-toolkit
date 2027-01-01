#!/usr/bin/env python3
"""替换决定的绑定核验（当前契约 `tasks.py::cmd_task_replace`，2026-12 复核）。

green：
- 决定必须绑定当前任务：缺结构化 `task` 或 `task` 指向别的任务，即使 `subject` 提到当前
  任务 id 也拒；`choice` 不在 `replace/替换` → 拒；拒绝路径零写入。
- 决定的对象摘要必须等于当前规划/PRD 的对象摘要（草稿预填同一判据）；摘要漂移 → 拒。
- 正确决定（`task=T`、`choice=替换`、当前对象摘要）→ 建继任者 S 并写 T 的
  successor/replaced_by 链接。
- 重复调用（换一份同绑定的决定）→ 复用同一 S（`resumed=true`），不建第二个。
red：注入「不核决定绑定」→ 未绑定决定也放行，目标断言变红。
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RPB"
AT = "2026-11-30T00:00:00.000000Z"
ZERO_DIGEST = "sha256:" + "0" * 64
OTHER_TASK = "2026-" + "f" * 32

# 注入：跳过 replace 决定的任务绑定核（第一处即 cmd_task_replace）。
OLD = '    if not decisions_mod.decision_binds_task(decision, task_id):\n'
NEW = '    if False:  # 注入：不核决定绑定\n'


def _write(path, task_id, choice="替换", subject=None, at=AT, reason="换人重做",
           digest=ZERO_DIGEST):
    entry = {"source": "human", "at": at,
             "subject": subject if subject is not None else [task_id, "替换"],
             "object_digest": digest, "choice": choice, "reason": reason}
    if task_id is not None:
        entry["task"] = task_id
    json.dump([entry], open(path, "w"), ensure_ascii=False)
    return path


def _draft_digest(project, task_id, sid=SID):
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--draft", "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-replace --draft 失败：{(payload or {}).get('code')}")
    draft = ((payload or {}).get("facts") or {}).get("draft") or []
    digest = draft[0].get("object_digest") if draft else None
    if not digest:
        raise H.Precondition(f"task-replace --draft 未回显 object_digest：{payload}")
    return digest


def _task_dirs(project):
    base = os.path.join(project, ".wf/tasks")
    return {name for name in os.listdir(base)
            if name != "archive" and not name.startswith(".staging-")}


def _successors(project, task_id):
    out = []
    base = os.path.join(project, ".wf/tasks")
    for path, _dirs, files in os.walk(base):
        if "task.json" not in files:
            continue
        with open(os.path.join(path, "task.json"), encoding="utf-8") as handle:
            record = json.load(handle)
        if record.get("replaces") == task_id:
            out.append(record)
    return out


def _unapproved_task(project, title, sid):
    """建一个未批准任务并写 PRD；替换对象摘要取当前 PRD 字节摘要。"""
    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", title,
                                  "--template", os.path.join(project, ".wf/templates/task"),
                                  "--json"], sid=sid)
    if rc != 0:
        raise H.Precondition(f"task-new 失败：{payload}")
    task_id = (payload or {}).get("facts", {}).get("task_id")
    directory = os.path.join(project, (payload or {}).get("facts", {}).get("directory", ""))
    if not task_id or not directory:
        raise H.Precondition(f"task-new 未回显任务/目录：{payload}")
    prd = ("# 摘要漂移\n\n<!-- wf-plan:v1 -->\n```json\n"
           "{\"schema_version\": 1, \"touch_paths\": [\"pkg/**\"], "
           "\"acceptance\": [], \"verifications\": []}\n```\n")
    with open(os.path.join(directory, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(prd)
    return task_id, directory


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), OLD, NEW)
    task_id, task_dir = F.build_task(project, root, title="被替换的任务", sid=SID)
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"wf: deliver\n\nwf-task: {task_id}"],
                   cwd=project, check=True, capture_output=True)

    record_path = os.path.join(task_dir, "task.json")
    before_record = open(record_path, "rb").read()
    before_dirs = _task_dirs(project)
    digest = _draft_digest(project, task_id)
    problems = []

    def run(decision, target=task_id):
        return H.cli(project, ["task-replace", "--task", target, "--decision", decision,
                               "--json"], sid=SID, inputs={"generation": H.generation(project)})

    # ① 缺结构化 task，但 subject 提到当前任务 id → 不得用文本兜底
    path = _write(os.path.join(root, "unbound.json"), None,
                  subject=[task_id, "替换"], digest=digest)
    rc, payload = run(path)
    if rc == 0 or (payload or {}).get("code") != "WF_RECORD_INVALID":
        problems.append(f"缺结构化 task 未被拒（subject 提及任务 id）：rc={rc} "
                        f"code={(payload or {}).get('code')}")
    # ② task 指向别的任务，但 subject 仍提到当前任务 id → 不得用文本兜底
    path = _write(os.path.join(root, "wrong-task.json"), OTHER_TASK,
                  subject=[OTHER_TASK, task_id], digest=digest)
    rc, payload = run(path)
    if rc == 0 or (payload or {}).get("code") != "WF_RECORD_INVALID":
        problems.append(f"绑定别的任务仍放行（subject 提及任务 id）：rc={rc} "
                        f"code={(payload or {}).get('code')}")
    # ③ choice 不在取值域 → 拒
    path = _write(os.path.join(root, "wrong-choice.json"), task_id, choice="finish",
                  digest=digest)
    rc, payload = run(path)
    if rc == 0 or (payload or {}).get("code") != "WF_RECORD_INVALID":
        problems.append(f"错误 choice 仍放行：rc={rc} code={(payload or {}).get('code')}")
    # ④ 对象摘要与当前规划/PRD 不一致 → 拒
    wrong_digest = ("sha256:" + "f" * 64
                    if digest != "sha256:" + "f" * 64 else "sha256:" + "e" * 64)
    path = _write(os.path.join(root, "wrong-digest.json"), task_id, digest=wrong_digest)
    rc, payload = run(path)
    if rc == 0 or (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"摘要漂移未被拒：rc={rc} code={(payload or {}).get('code')}")
    # 拒绝路径零写入
    if open(record_path, "rb").read() != before_record:
        problems.append("拒绝路径改写了 T 的记录（应零写入）")
    if _task_dirs(project) != before_dirs:
        problems.append(f"拒绝路径仍建了任务目录：{sorted(_task_dirs(project) - before_dirs)}")

    # ⑤ 正确决定：建 S 并写链接
    good = _write(os.path.join(root, "good.json"), task_id, digest=digest)
    rc, payload = run(good)
    if rc != 0:
        problems.append(f"正确决定的替换失败：{(payload or {}).get('code')}")
    else:
        successor_id = ((payload or {}).get("facts") or {}).get("successor")
        if not successor_id:
            problems.append("未返回继任者 id")
        record = json.load(open(record_path, encoding="utf-8"))
        if record.get("successor_id") != successor_id or record.get("replaced_by") != successor_id:
            problems.append(f"T 未写继任链接：{record.get('successor_id')}/{record.get('replaced_by')}")
        # ⑥ 重复调用（换一份同绑定的决定）→ 复用同一 S
        again = _write(os.path.join(root, "again.json"), task_id,
                       at="2026-11-30T00:01:00.000000Z", reason="同一次替换的重试",
                       digest=digest)
        rc, payload = run(again)
        if rc != 0:
            problems.append(f"重复调用失败：{(payload or {}).get('code')}")
        else:
            facts = (payload or {}).get("facts") or {}
            if facts.get("successor") != successor_id:
                problems.append(f"重复调用换了继任者：{successor_id} -> {facts.get('successor')}")
            if facts.get("resumed") is not True:
                problems.append(f"重复调用未报 resumed：{facts.get('resumed')}")
        successors = _successors(project, task_id)
        if [item.get("id") for item in successors] != [successor_id]:
            problems.append(f"继任者不唯一：{[item.get('id') for item in successors]}")

    # ⑦ 未批准任务：草稿后 PRD 变化 → 旧摘要不再覆盖当前对象
    drift_id, drift_dir = _unapproved_task(project, "摘要漂移任务", SID)
    drift_before = open(os.path.join(drift_dir, "task.json"), "rb").read()
    drift_dirs = _task_dirs(project)
    old_digest = _draft_digest(project, drift_id)
    with open(os.path.join(drift_dir, "prd.md"), "a", encoding="utf-8") as handle:
        handle.write("\n# 已变更\n")
    drift_decision = _write(os.path.join(root, "drift.json"), drift_id, digest=old_digest)
    rc, payload = run(drift_decision, target=drift_id)
    if rc == 0 or (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"PRD 漂移后旧替换决定未被拒：rc={rc} "
                        f"code={(payload or {}).get('code')}")
    if open(os.path.join(drift_dir, "task.json"), "rb").read() != drift_before:
        problems.append("摘要漂移拒绝路径改写了任务记录")
    if _task_dirs(project) != drift_dirs:
        problems.append(f"摘要漂移拒绝路径仍建了任务目录：{sorted(_task_dirs(project) - drift_dirs)}")
    if _successors(project, drift_id):
        problems.append("摘要漂移拒绝路径仍建了继任者")

    # ⑧ 已批准任务：PRD 在草稿后变化 → 旧决定按当前规划重算失配，不得建继任者
    approved_id, approved_dir = F.build_task(project, root, title="已批准摘要漂移", sid=SID)
    approved_record = os.path.join(approved_dir, "task.json")
    approved_before = open(approved_record, "rb").read()
    approved_dirs = _task_dirs(project)
    approved_old_digest = _draft_digest(project, approved_id)
    with open(os.path.join(approved_dir, "prd.md"), "a", encoding="utf-8") as handle:
        handle.write("\n# 已批准后漂移\n")
    approved_new_digest = _draft_digest(project, approved_id)
    if approved_new_digest == approved_old_digest:
        problems.append("已批准任务 PRD 变化后 --draft 仍给出旧对象摘要")
    approved_decision = _write(os.path.join(root, "approved-drift.json"), approved_id,
                               digest=approved_old_digest)
    rc, payload = run(approved_decision, target=approved_id)
    if rc == 0 or (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"已批准任务 PRD 漂移后旧替换决定未被拒：rc={rc} "
                        f"code={(payload or {}).get('code')}")
    if open(approved_record, "rb").read() != approved_before:
        problems.append("已批准任务摘要漂移拒绝路径改写了任务记录")
    if _task_dirs(project) != approved_dirs:
        problems.append(f"已批准任务摘要漂移拒绝路径仍建了任务目录："
                        f"{sorted(_task_dirs(project) - approved_dirs)}")
    if _successors(project, approved_id):
        problems.append("已批准任务摘要漂移拒绝路径仍建了继任者")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
