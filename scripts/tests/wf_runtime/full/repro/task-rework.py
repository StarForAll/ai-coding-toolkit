#!/usr/bin/env python3
"""P1-5：`task-rework` 只新建 `rework_of` 子任务，暂停仅在显式 `--pause` 时发生。

当前契约（`tasks.py::cmd_task_rework`，2026-12 复核）：
1. R 的 `rework_of=T`、`run_id` 为空（R 是独立任务，不自动加入实例）；
2. **不自动改 T 的 prerequisites / suspended / paused，也不改实例游标与 sequence_changes**；
3. 暂停只在显式 `--pause` 时发生；实例任务不允许 `--pause`（用 `run pause`，入口报
   `WF_BINDING_MISMATCH`）；
4. 重复调用复用已存在的未归档返工（`resumed=true`），不建第二个；
5. 决定需结构化 `task`（等于 `--task`）且 `choice=rework/返工`。

注入形态 = 不把 `rework_of` 写进 R（模拟"只建普通子任务、不登记返工来源"）→ 目标断言 1 变红。
"""

import hashlib
import json
import os
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RWK"
AT = "2026-11-12T00:00:00.000000Z"
ZERO_DIGEST = "sha256:" + "0" * 64
MARKER = "<!-- wf-definition:v1 -->"

FROM = '''    record["rework_of"] = task_id
    return record'''
TO = '''    return record  # 注入：不登记返工来源'''

STEP = {
    "id": "change", "type": "task", "title": "实施变更", "task_kind": "ordinary",
    "inputs": [], "outputs": [], "required": True, "skip": None,
    "human_points": [{"id": "approve-plan", "question": "是否批准？"}],
    "goal": "完成变更", "acceptance": ["验收通过"],
    "actions": [{"id": "work", "text": "实现", "inputs": [], "outputs": [],
                 "required": True, "skip": None, "human_points": []}],
    "verifications": [{"id": "task-check", "source": "current_plan",
                       "established_by": {"kind": "current_task"},
                       "stored_in": {"kind": "task_plan", "verification_id": "task-check"},
                       "consume_at": "check"}],
}


def _definition():
    doc = {"format_version": 1, "workflow_id": "one-step", "content_version": 1,
           "purpose": "一步流程", "applicability": "已有基线", "inputs": {},
           "steps": [STEP], "completion": ["change 正常归档"]}
    body = json.dumps(doc, ensure_ascii=False, indent=2)
    return f"{MARKER}\n```json\n{body}\n```\n\n# 说明\n"


def _decision(path, task_id, choice="返工", reason="实施方向错，需要重做"):
    json.dump([{"source": "human", "at": AT, "subject": [task_id, "改动方案写错了"],
                "task": task_id, "object_digest": ZERO_DIGEST,
                "choice": choice, "reason": reason}],
              open(path, "w"), ensure_ascii=False)
    return path


def _reworks(project, task_id):
    out = []
    base = os.path.join(project, ".wf/tasks")
    for path, _dirs, files in os.walk(base):
        if "task.json" not in files:
            continue
        with open(os.path.join(path, "task.json"), encoding="utf-8") as handle:
            record = json.load(handle)
        if record.get("rework_of") == task_id:
            out.append(record)
    return out


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _next_command(payload, prefix):
    text = (payload or {}).get("next") or ""
    for segment in text.split("`"):
        if segment.strip().startswith(prefix):
            return shlex.split(segment.strip())
    raise H.TargetFailure(f"next 中没有可执行的 {prefix}命令：{text!r}")


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), FROM, TO)

    text = _definition()
    os.makedirs(os.path.join(project, ".wf/user-workflows"), exist_ok=True)
    with open(os.path.join(project, ".wf/user-workflows/one-step.md"), "w", encoding="utf-8") as h:
        h.write(text)
    digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
    creation = {"definition_id": "one-step", "definition_digest": digest, "inputs": {},
                "steps": {"change": "applicable"}}
    creation_path = os.path.join(root, "creation.json")
    json.dump(creation, open(creation_path, "w"), ensure_ascii=False)

    def run(args):
        return H.cli(project, args + ["--json"], sid=SID,
                     inputs={"generation": H.generation(project)})

    prepare_auth = H.prepare_authorization(project, root, "one-step", sid=SID)
    create_auth = H.creation_authorization(project, root, creation_path, sid=SID)
    rc, payload = run(["run", "create", "--creation", creation_path,
                       "--authorization", create_auth])
    if rc != 0:
        raise H.Precondition(f"run create 失败：{(payload or {}).get('code')}")
    run_id = ((payload or {}).get("facts") or {})["run"]["id"]
    rc, payload = run(["run", "advance", "--run", run_id])
    parent = ((payload or {}).get("facts") or {}).get("task")
    if rc != 0 or not parent:
        raise H.Precondition(f"advance 未建任务：{(payload or {}).get('code')}")

    problems = []
    run_path = os.path.join(project, ".wf/workflow-runs", f"{run_id}.json")
    parent_dir = [n for n in os.listdir(os.path.join(project, ".wf/tasks"))
                  if n.startswith(parent)][0]
    parent_path = os.path.join(project, ".wf/tasks", parent_dir, "task.json")
    parent_before = _load(parent_path)
    run_before = _load(run_path)

    # ⓪ 对象绑定只认结构化 task：缺字段或指向别的任务，即使 subject 提到当前 id 也拒
    for label, wrong_task in (("missing", None), ("wrong", "2026-" + "f" * 32)):
        wrong = _decision(os.path.join(root, f"wrong-{label}.json"), parent)
        data = _load(wrong)
        if wrong_task is None:
            data[0].pop("task", None)
        else:
            data[0]["task"] = wrong_task
        data[0]["subject"] = [parent, "错对象"]
        json.dump(data, open(wrong, "w"), ensure_ascii=False)
        rc, payload = run(["task-rework", "--task", parent, "--decision", wrong])
        if rc == 0 or (payload or {}).get("code") != "WF_RECORD_INVALID":
            problems.append(f"{label} 结构化 task 未被拒（subject 提及任务 id）：rc={rc} "
                            f"code={(payload or {}).get('code')}")
        if _reworks(project, parent):
            problems.append(f"{label} 结构化 task 被拒后仍建了返工任务")

    # ① 实例任务不允许 --pause（用 run pause）
    paused_decision = _decision(os.path.join(root, "parent-pause.json"), parent)
    rc, payload = run(["task-rework", "--task", parent, "--decision", paused_decision, "--pause"])
    if rc == 0 or (payload or {}).get("code") != "WF_BINDING_MISMATCH":
        problems.append(f"实例任务 --pause 未被拒：rc={rc} code={(payload or {}).get('code')}")
    elif "run pause" not in json.dumps((payload or {}).get("facts") or {}, ensure_ascii=False):
        problems.append(f"实例任务 --pause 未指向 run pause：{(payload or {}).get('facts')}")
    elif "--reason" not in str((payload or {}).get("next") or ""):
        problems.append(f"实例任务 --pause 出口缺少 --reason：{(payload or {}).get('next')!r}")
    if _reworks(project, parent):
        problems.append("被拒的 --pause 路径仍建了返工任务")

    # ② 正确决定（不带 --pause）→ 只建 R，T/实例原样
    decision = _decision(os.path.join(root, "parent-rework.json"), parent)
    rc, payload = run(["task-rework", "--task", parent, "--decision", decision])
    facts = (payload or {}).get("facts") or {}
    if rc != 0:
        raise H.TargetFailure(f"rework 失败：{(payload or {}).get('code')} {facts}")
    rework_id = facts.get("rework")
    if not rework_id:
        raise H.TargetFailure("未返回返工任务 id")
    if facts.get("resumed") is not False:
        problems.append(f"首次返工不应报 resumed：{facts.get('resumed')}")
    if facts.get("paused") is not False:
        problems.append(f"未带 --pause 时不应暂停 T：{facts.get('paused')}")
    rework = _load(os.path.join(project, facts["directory"], "task.json"))
    if rework.get("rework_of") != parent:
        problems.append(f"目标断言：R 未记 rework_of：{rework.get('rework_of')}")
    if rework.get("run_id") is not None:
        problems.append("R 不应自动加入实例（须独立批准与开工）")

    parent_after = _load(parent_path)
    if parent_after.get("prerequisites") != parent_before.get("prerequisites"):
        problems.append(f"rework 不应改 T 的 prerequisites：{parent_after.get('prerequisites')}")
    if parent_after.get("suspended"):
        problems.append("rework 不应自动挂起 T")
    if parent_after.get("paused"):
        problems.append("未带 --pause 时 T 不应暂停")
    run_after = _load(run_path)
    if run_after.get("cursor") != run_before.get("cursor"):
        problems.append(f"rework 不应改实例游标：{run_before.get('cursor')} -> {run_after.get('cursor')}")
    if run_after.get("sequence_changes") != run_before.get("sequence_changes"):
        problems.append(f"rework 不应登记 sequence_changes：{run_after.get('sequence_changes')}")

    # ③ 重复调用 → 复用同一 R（不建第二个）
    rc, payload = run(["task-rework", "--task", parent, "--decision", decision])
    if rc != 0:
        problems.append(f"重复 rework 失败：{(payload or {}).get('code')}")
    else:
        facts2 = (payload or {}).get("facts") or {}
        if facts2.get("rework") != rework_id:
            problems.append(f"重复调用换了返工 id：{rework_id} -> {facts2.get('rework')}")
        if facts2.get("resumed") is not True:
            problems.append(f"重复调用未报 resumed：{facts2.get('resumed')}")
    reworks = _reworks(project, parent)
    if [item.get("id") for item in reworks] != [rework_id]:
        problems.append(f"返工任务不唯一：{[item.get('id') for item in reworks]}")

    # ④ 普通任务：默认不暂停；显式 --pause 才暂停并登记返工 id
    plain, plain_dir = F.build_task(project, root, title="普通返工", sid=SID + "-P")
    plain_decision = _decision(os.path.join(root, "plain.json"), plain)
    rc, payload = run(["task-rework", "--task", plain, "--decision", plain_decision])
    facts_plain = (payload or {}).get("facts") or {}
    if rc != 0:
        problems.append(f"普通任务返工失败：{(payload or {}).get('code')}")
    elif facts_plain.get("paused") is not False:
        problems.append(f"普通任务默认不应暂停：{facts_plain.get('paused')}")
    plain_record = _load(os.path.join(plain_dir, "task.json"))
    if plain_record.get("paused"):
        problems.append("普通任务默认返工不应写 paused")

    pausing, pausing_dir = F.build_task(project, root, title="显式暂停返工", sid=SID + "-Q")
    pausing_decision = _decision(os.path.join(root, "pausing.json"), pausing)
    rc, payload = run(["task-rework", "--task", pausing, "--decision", pausing_decision, "--pause"])
    facts_pausing = (payload or {}).get("facts") or {}
    if rc != 0:
        problems.append(f"普通任务 --pause 返工失败：{(payload or {}).get('code')}")
    else:
        pausing_id = facts_pausing.get("rework")
        pausing_record = _load(os.path.join(pausing_dir, "task.json"))
        if pausing_record.get("paused") is not True:
            problems.append("显式 --pause 未暂停 T")
        if ((pausing_record.get("pause_reason") or {}).get("rework")) != pausing_id:
            problems.append(f"暂停原因未登记返工 id：{pausing_record.get('pause_reason')}")
        if facts_pausing.get("paused") is not True:
            problems.append(f"facts.paused 未反映暂停：{facts_pausing.get('paused')}")

    # ⑤ 草稿导航：普通任务保留 --pause；实例任务给出带 --reason 的 run pause 出口
    instance_draft = os.path.join(os.path.dirname(parent_path), "rework-pause-draft.json")
    rc, payload = run(["task-rework", "--task", parent, "--pause", "--draft",
                       "--out", instance_draft])
    instance_pause_tokens = None
    if rc != 0:
        problems.append(f"实例任务草稿生成失败：{(payload or {}).get('code')}")
    else:
        instance_next = (payload or {}).get("next") or ""
        expected_pause = f"run pause --run {run_id} --reason <暂停原因>"
        if expected_pause not in instance_next:
            problems.append(f"实例任务草稿 next 未给出带 --reason 的 run pause 出口："
                            f"{instance_next!r}")
        try:
            instance_tokens = _next_command(payload, "task-rework ")
            instance_pause_tokens = _next_command(payload, "run pause ")
        except H.TargetFailure as exc:
            problems.append(str(exc))
        else:
            if "--pause" in instance_tokens:
                problems.append(f"实例任务草稿正式命令不应带 --pause：{instance_tokens}")
        pause_fact = ((payload or {}).get("facts") or {}).get("pause") or {}
        if pause_fact.get("command") != expected_pause:
            problems.append(f"实例任务草稿未回显带 --reason 的 run pause 出口：{pause_fact}")

    drafting, drafting_dir = F.build_task(project, root, title="草稿暂停返工", sid=SID + "-D")
    draft_path = os.path.join(drafting_dir, "rework-pause-draft.json")
    rc, payload = run(["task-rework", "--task", drafting, "--pause", "--draft",
                       "--out", draft_path])
    if rc != 0:
        problems.append(f"普通任务草稿生成失败：{(payload or {}).get('code')}")
    else:
        try:
            tokens = _next_command(payload, "task-rework ")
        except H.TargetFailure as exc:
            problems.append(str(exc))
        else:
            if "--pause" not in tokens:
                problems.append(f"普通任务草稿回显未保留 --pause：{tokens}")
            _decision(draft_path, drafting)
            rc2, payload2 = run(tokens)
            if rc2 != 0:
                problems.append(f"按草稿 next 执行失败：{(payload2 or {}).get('code')}")
            else:
                facts_draft = (payload2 or {}).get("facts") or {}
                if facts_draft.get("paused") is not True:
                    problems.append(f"按草稿 next 执行未暂停原任务：{facts_draft.get('paused')}")
                drafting_record = _load(os.path.join(drafting_dir, "task.json"))
                if drafting_record.get("paused") is not True:
                    problems.append("按草稿 next 执行后原任务记录未暂停")
                if ((drafting_record.get("pause_reason") or {}).get("rework")
                        != facts_draft.get("rework")):
                    problems.append(f"草稿暂停未登记返工 id：{drafting_record.get('pause_reason')}")

    # ⑥ 按实例草稿回显填入原因并执行 run pause：实例和当前任务都暂停
    if instance_pause_tokens:
        pause_reason = "实例返工前暂停"
        filled = [pause_reason if token == "<暂停原因>" else token
                  for token in instance_pause_tokens]
        if "<暂停原因>" in filled:
            problems.append(f"实例暂停命令仍含未填占位符：{filled}")
        else:
            rc_pause, payload_pause = run(filled)
            if rc_pause != 0:
                problems.append(f"按实例草稿 next 执行 run pause 失败："
                                f"{(payload_pause or {}).get('code')}")
            else:
                pause_facts = (payload_pause or {}).get("facts") or {}
                if pause_facts.get("paused") is not True:
                    problems.append(f"run pause 后实例未暂停：{pause_facts.get('paused')}")
                if pause_facts.get("paused_task") != parent:
                    problems.append(f"run pause 未暂停当前任务：{pause_facts.get('paused_task')}")
                if ((pause_facts.get("paused_reason") or {}).get("reason")) != pause_reason:
                    problems.append(f"run pause 未记录原因：{pause_facts.get('paused_reason')}")
                run_after_pause = _load(run_path)
                if run_after_pause.get("paused") is not True:
                    problems.append("实例记录未写入暂停态")
                if ((run_after_pause.get("paused_reason") or {}).get("reason")) != pause_reason:
                    problems.append(f"实例记录未记录暂停原因：{run_after_pause.get('paused_reason')}")
                parent_after_pause = _load(parent_path)
                if parent_after_pause.get("paused") is not True:
                    problems.append("run pause 后当前任务记录未暂停")
                if ((parent_after_pause.get("pause_reason") or {}).get("by")) != "run.pause":
                    problems.append(f"当前任务暂停来源不是 run.pause："
                                    f"{parent_after_pause.get('pause_reason')}")
                if ((parent_after_pause.get("pause_reason") or {}).get("reason")) != pause_reason:
                    problems.append(f"当前任务未记录暂停原因："
                                    f"{parent_after_pause.get('pause_reason')}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
