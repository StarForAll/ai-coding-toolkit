#!/usr/bin/env python3
"""P1-5（替换）：`task-replace` 只新建继任者 S 并写 successor/replaced_by 链接。

当前契约（`tasks.py::cmd_task_replace`，2026-12 复核）：
1. 只新建继任任务并写 T 的 `successor_id`/`replaced_by` 链接；**不自动改依赖图、不自动
   放弃/归档旧任务、不改实例映射**；旧任务由人另行 `task-abandon`/`archive` 收掉。
2. 重复调用返回已存在的继任者（`resumed=true`），不建第二个。
3. 决定需结构化 `task`（等于 `--task`）且 `choice=replace/替换`；否则 `WF_RECORD_INVALID`
   且零写入。

注入形态 = 不写 T 的 `successor_id`/`replaced_by` 链接（模拟"建了 S 却没登记继任关系"）→
目标断言（T 的继任链接、重复调用复用同一 S、继任者唯一）变红。
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RPL"
AT = "2026-11-12T00:00:00.000000Z"
ZERO_DIGEST = "sha256:" + "0" * 64

FROM = '''        task["successor_id"] = successor["id"]
        task["replaced_by"] = successor["id"]
        save_task(ctx.root, path, task)'''
TO = '''        pass  # 注入：不写继任链接
        save_task(ctx.root, path, task)'''


def _write(path, task_id, choice="替换", reason="换人重做", subject=None,
           digest=ZERO_DIGEST):
    entry = {"source": "human", "at": AT,
             "subject": subject if subject is not None else [task_id, "替换"],
             "object_digest": digest, "choice": choice, "reason": reason}
    if task_id is not None:
        entry["task"] = task_id
    json.dump([entry], open(path, "w"), ensure_ascii=False)
    return path


def _draft_digest(project, task_id):
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--draft", "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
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


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), FROM, TO)
    task_id, task_dir = F.build_task(project, root, title="被替换的任务", sid=SID)
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"wf: deliver\n\nwf-task: {task_id}"],
                   cwd=project, check=True, capture_output=True)

    # 下游任务：直接落一条以 T 为前置的活动任务记录（夹具即可——本步只核"不改依赖图"）
    downstream = "2026-" + "d" * 32
    downstream_dir = os.path.join(project, ".wf/tasks", f"{downstream}-downstream")
    os.makedirs(downstream_dir, exist_ok=True)
    json.dump({"schema_version": 2, "id": downstream, "title": "下游任务",
               "status": "not_started", "phase": "plan", "prerequisites": [task_id],
               "action": None}, open(os.path.join(downstream_dir, "task.json"), "w"),
              ensure_ascii=False)

    record_path = os.path.join(task_dir, "task.json")
    before_record = open(record_path, "rb").read()
    before_dirs = _task_dirs(project)
    digest = _draft_digest(project, task_id)
    problems = []

    def run(decision):
        return H.cli(project, ["task-replace", "--task", task_id, "--decision", decision, "--json"],
                     sid=SID, inputs={"generation": H.generation(project)})

    # ① 未绑定决定（缺结构化 task，subject 也不含任务 id）→ 拒且零写入
    unbound = _write(os.path.join(root, "unbound.json"), None, subject=["替换"],
                     digest=digest)
    rc, payload = run(unbound)
    if rc == 0 or (payload or {}).get("code") != "WF_RECORD_INVALID":
        problems.append(f"未绑定决定仍替换：rc={rc} code={(payload or {}).get('code')}")
    # ② choice 不在取值域 → 拒
    wrong_choice = _write(os.path.join(root, "wrong-choice.json"), task_id, choice="finish",
                          digest=digest)
    rc, payload = run(wrong_choice)
    if rc == 0 or (payload or {}).get("code") != "WF_RECORD_INVALID":
        problems.append(f"错误 choice 仍替换：rc={rc} code={(payload or {}).get('code')}")
    # 拒绝路径零写入：T 记录未变、没有新任务目录
    if open(record_path, "rb").read() != before_record:
        problems.append("拒绝路径改写了 T 的记录（应零写入）")
    if _task_dirs(project) != before_dirs:
        problems.append(f"拒绝路径仍建了任务目录：{sorted(_task_dirs(project) - before_dirs)}")

    # ③ 正确决定（task=T、choice=替换）→ 只建 S 并写链接
    good = _write(os.path.join(root, "good.json"), task_id, digest=digest)
    rc, payload = run(good)
    if rc != 0:
        raise H.TargetFailure(f"replace 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    facts = (payload or {}).get("facts") or {}
    successor_id = facts.get("successor")
    if not successor_id:
        raise H.TargetFailure("未返回继任者 id")
    if facts.get("resumed") is not False:
        problems.append(f"首次替换不应报 resumed：{facts.get('resumed')}")
    successor = json.load(open(os.path.join(project, facts["directory"], "task.json"),
                               encoding="utf-8"))
    if successor.get("replaces") != task_id:
        problems.append(f"S 未记 replaces：{successor.get('replaces')}")
    if successor.get("status") != "not_started" or (successor.get("plan") or {}).get("approval"):
        problems.append(f"S 不应已批准/已开工：{successor.get('status')}")
    if successor.get("run_id"):
        problems.append("普通任务替换时 S 不应加入实例")

    record = json.load(open(record_path, encoding="utf-8"))
    if record.get("successor_id") != successor_id:
        problems.append(f"T 未登记 successor_id：{record.get('successor_id')}")
    if record.get("replaced_by") != successor_id:
        problems.append(f"T 未登记 replaced_by：{record.get('replaced_by')}")
    if record.get("status") == "archived" or record.get("terminal"):
        problems.append(f"replace 不应自动放弃/归档旧任务：{record.get('status')}/{record.get('terminal')}")
    if not [n for n in os.listdir(os.path.join(project, ".wf/tasks")) if n.startswith(task_id)]:
        problems.append("T 不应被移出活动区")

    # 下游依赖图不被自动重连（死引用留给人用 dep add/rm 处理）
    down = json.load(open(os.path.join(downstream_dir, "task.json"), encoding="utf-8"))
    if down.get("prerequisites") != [task_id]:
        problems.append(f"replace 不应自动改依赖图：{down.get('prerequisites')}")

    # ④ 重复调用 → 复用同一 S（不建第二个）
    rc, payload = run(good)
    if rc != 0:
        problems.append(f"重复 replace 失败：{(payload or {}).get('code')}")
    else:
        facts2 = (payload or {}).get("facts") or {}
        if facts2.get("successor") != successor_id:
            problems.append(f"重复调用换了继任者：{successor_id} -> {facts2.get('successor')}")
        if facts2.get("resumed") is not True:
            problems.append(f"重复调用未报 resumed：{facts2.get('resumed')}")
    successors = _successors(project, task_id)
    if [item.get("id") for item in successors] != [successor_id]:
        problems.append(f"继任者不唯一：{[item.get('id') for item in successors]}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
