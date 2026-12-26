#!/usr/bin/env python3
"""P1-5（替换）：`task-replace` 建继任者 S、登记继承、异常归档 T（机制稿 §6.3）。

断言链：
1. S 的 `attribution.inherited` 记下来源任务 T 与继承路径（它是 §3.3「最终触碰集合」的一部分）；
2. T 的 `successor_id` 指向 S；T 已异常归档（`terminal=abnormal`）；
3. S 只是**规划记录**（未批准、未开工、`run_id` 为空）——继承的触碰面不是开工许可；
4. 决定里 `touch_paths` 不覆盖继承路径 → 拒且零写入（§6.3「保留原态并回规划」）。

注入形态 = 候选继承来源返回空路径集合（模拟"漏登记继承、只建 S 不带历史触碰面"）→
目标断言（窄 touch_paths 未覆盖拒绝与 S 继承路径登记）变红。
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F
ARCHIVE_MONTH = "2026-12"  # 2026-12-01：归档目录按年月递增，不再写死月份

SID = "sess-RPL"

FROM = '''    return clean_paths, _replace_source_commits(ctx.root, task)'''
TO = '''    return [], _replace_source_commits(ctx.root, task)  # 注入：继承来源为空壳'''


def _decision(path, task_id, digest, choice, touch_paths, reason, disposition=None):
    payload = {"source": "human", "at": "2026-11-12T00:00:00.000000Z",
               "subject": [task_id, "替换"], "task": task_id, "object_digest": digest,
               "choice": choice, "reason": reason, "touch_paths": touch_paths}
    if disposition is not None:
        payload["disposition"] = disposition
    json.dump([payload], open(path, "w"), ensure_ascii=False)


def _preview_ready(project, task_id, rel):
    """用公开预览生成完整关系/内容身份的决定草稿，再只补人填字段。"""
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--decision", rel,
                                  "--preview", "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or facts.get("preview") is not True:
        raise H.TargetFailure(f"替换预览失败：rc={rc} code={(payload or {}).get('code')}")
    draft = dict(facts.get("decision_draft") or {})
    draft["source"] = "human"
    draft["reason"] = "换人重做"
    disposition = facts.get("disposition_draft")
    if isinstance(disposition, dict):
        changes = []
        for item in disposition.get("changes") or []:
            entry = dict(item)
            entry["action"] = "commit"
            entry["reason"] = "提交已展示成果"
            changes.append(entry)
        disposition = dict(disposition, changes=changes)
        draft["disposition"] = disposition
    json.dump([draft], open(rel, "w"), ensure_ascii=False)
    return draft


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), FROM, TO)
    task_id, task_dir = F.build_task(project, root, title="被替换的任务", sid=SID)
    import hashlib
    digest = "sha256:" + hashlib.sha256(
        open(os.path.join(task_dir, "prd.md"), "rb").read()).hexdigest()
    # 让 T 有归属路径：提交一次带 trailer 的业务提交
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"wf: deliver\n\nwf-task: {task_id}"],
                   cwd=project, check=True, capture_output=True)

    # 下游任务：直接落一条以 T 为前置的活动任务记录（夹具即可——本步只核"重连"这一行为本身）
    downstream = "2026-" + "d" * 32
    downstream_dir = os.path.join(project, ".wf/tasks", f"{downstream}-downstream")
    os.makedirs(downstream_dir, exist_ok=True)
    json.dump({"schema_version": 2, "id": downstream, "title": "下游任务",
               "status": "not_started", "phase": "plan", "prerequisites": [task_id],
               "action": None}, open(os.path.join(downstream_dir, "task.json"), "w"),
              ensure_ascii=False)

    problems = []
    # ① 不覆盖继承路径 → 拒且零写入
    narrow = os.path.join(root, "narrow.json")
    _decision(narrow, task_id, digest, "替换", ["other/**"], "换人重做")
    _preview_ready(project, task_id, narrow)
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--decision", narrow,
                                  "--json"], sid=SID, inputs={"generation": H.generation(project)})
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"不覆盖继承路径仍替换：rc={rc} code={(payload or {}).get('code')}")
    else:
        facts = (payload or {}).get("facts") or {}
        if not facts.get("uncovered"):
            problems.append(f"未列出未覆盖的继承路径：{facts}")

    # ② 覆盖后替换成功
    wide = os.path.join(root, "wide.json")
    _decision(wide, task_id, digest, "替换", ["pkg/**"], "换人重做")
    _preview_ready(project, task_id, wide)
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--decision", wide,
                                  "--json"], sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.TargetFailure(f"replace 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    facts = (payload or {}).get("facts") or {}
    successor_id = facts.get("successor")
    if not successor_id:
        raise H.TargetFailure("未返回继任者 id")
    successor = json.load(open(os.path.join(project, facts["directory"], "task.json"),
                               encoding="utf-8"))
    inherited = (successor.get("attribution") or {}).get("inherited") or []
    if not inherited or inherited[0].get("source_task") != task_id:
        problems.append(f"目标断言：S 未登记继承：{inherited}")
    elif not inherited[0].get("paths"):
        problems.append("继承路径为空")
    if successor.get("status") != "not_started" or successor.get("plan", {}).get("approval"):
        problems.append(f"S 不应已批准/已开工：{successor.get('status')}")
    if successor.get("run_id"):
        problems.append("普通任务替换时 S 不应加入实例")
    archived = [n for n in os.listdir(os.path.join(project, f".wf/tasks/archive/{ARCHIVE_MONTH}"))
                if n.startswith(task_id)]
    if not archived:
        problems.append("T 未移入归档")
    else:
        record = json.load(open(os.path.join(project, f".wf/tasks/archive/{ARCHIVE_MONTH}", archived[0],
                                            "task.json"), encoding="utf-8"))
        if record.get("terminal") != "abnormal":
            problems.append(f"T 终态不是 abnormal：{record.get('terminal')}")
        if record.get("successor_id") != successor_id:
            problems.append(f"T 未登记 successor_id：{record.get('successor_id')}")

    # 下游重连：原本以 T 为前置的任务改挂 S（死引用不留）
    if problems == []:
        downstream_dir = [n for n in os.listdir(os.path.join(project, ".wf/tasks"))
                          if n.startswith(downstream)]
        if not downstream_dir:
            problems.append("下游任务目录不见了")
        else:
            record = json.load(open(os.path.join(project, ".wf/tasks", downstream_dir[0], "task.json"),
                                    encoding="utf-8"))
            if record.get("prerequisites") != [successor_id]:
                problems.append(f"下游未重连到 S：{record.get('prerequisites')}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
