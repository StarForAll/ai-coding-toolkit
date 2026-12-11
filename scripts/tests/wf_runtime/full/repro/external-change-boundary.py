#!/usr/bin/env python3
"""632 外部变更边界：机制给事实，AI 在 Check 判断影响（2026-12-11 收敛）。

obligation（设计稿 §4.2、实现稿 §2.3.11 P1-1）：
- 与批准面**不相交**的外部提交：只记事实，不阻断；
- 与批准面**相交**的未归属提交：Check facts 逐条给 `commit`/`paths`/`subject`/`diff_digest`，
  由 AI 在 standard/regression 轴判断影响；**不再要求逐提交的人签/AI 证据文件**；
- 人签或 AI 证据仍可选留痕：给出时进 `external_checked`，不再作为前置；
- 归属不明、验收/契约变化或证据冲突才交人。

注入形态：把「是否触及」判成恒假——相交的提交不再出现在 `external_unreviewed` facts，
AI 看不到需要判断的外部变更，目标断言变红。
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _snapshot as S

SID = "sess-C632"
FROM = '    touch = tasks_module.approved_touch_paths(task)\n'
TO = ('    return False  # 注入：一律当作未触及\n'
      '    touch = tasks_module.approved_touch_paths(task)\n')


def git(project, *args):
    return subprocess.run(["git", *args], cwd=project, capture_output=True, text=True,
                          check=False).stdout.strip()


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/a.py"), "w").write("a\n")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "基线")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/check.py"), FROM, TO)
    task_id, _task_dir = S.started_task(project, root, sid=SID)
    # 任务自己的交付物：否则 work-satisfied 会先于外部边界失败（夹具补齐，不测空交付）
    open(os.path.join(project, "pkg/task.py"), "w").write("task\n")
    notes_path = os.path.join(root, "notes-632.json")
    notes_body = {"standard": {"conclusion": "pass", "basis": "单函数"},
                  "requirement": {"conclusion": "pass", "basis": "a1 覆盖"}}
    decision = os.path.join(root, "ext-632.json")
    problems = []

    def run_check(extra=()):
        # 结论绑定本次交付摘要（2026-12-02 盲审 #4）：多次 Check 每次按当前内容重写
        return H.cli(project, ["task-check", "--task", task_id, "--review-notes",
                               H.write_notes(project, notes_path, notes_body, sid=SID),
                               "--json", *extra], sid=SID,
                     inputs={"generation": H.generation(project)})

    def plan_version():
        _rc, status = H.cli(project, ["status", "--task", task_id, "--json", "--short"], sid=SID)
        return (((status or {}).get("facts") or {}).get("task") or {}).get("plan_version")

    # ① 面外外部提交：不阻断，也不进待判断面
    os.makedirs(os.path.join(project, "docs"), exist_ok=True)
    open(os.path.join(project, "docs/x.md"), "w").write("x\n")
    git(project, "add", "docs/x.md")
    git(project, "commit", "-qm", "外部：文档更新")
    rc, payload = run_check()
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or (payload or {}).get("code") != "WF_OK":
        problems.append(f"面外外部提交被阻断：{(payload or {}).get('code')}")
    if facts.get("external_unreviewed"):
        problems.append(f"面外提交进了待判断面：{facts.get('external_unreviewed')}")

    # ② 面内外部提交：不阻断；facts 给 commit/paths/subject/diff_digest，由 AI 判断
    open(os.path.join(project, "pkg/a.py"), "w").write("a-changed\n")
    git(project, "add", "pkg/a.py")
    git(project, "commit", "-qm", "外部：紧急改了任务文件")
    touched = git(project, "rev-parse", "HEAD")
    rc, payload = run_check()
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or (payload or {}).get("code") != "WF_OK":
        problems.append(f"面内外部提交被阻断（应只给事实）：{(payload or {}).get('code')}")
    pending = facts.get("external_unreviewed") or []
    entry = next((item for item in pending if item.get("commit") == touched), None)
    if entry is None:
        problems.append(f"面内外部提交未进入 external_unreviewed：{pending}")
    else:
        if not str(entry.get("diff_digest") or "").startswith("sha256:"):
            problems.append(f"外部提交缺 diff_digest：{entry}")
        if not entry.get("subject"):
            problems.append(f"外部提交缺 subject：{entry}")

    # ③ 可选留痕：人签后同一提交进 external_checked，不再阻断
    if not problems:
        human_entry = {"source": "human (test)", "at": "2026-11-06T00:00:00.000000Z",
                       "subject": f"已核对无影响 {touched}", "plan_version": plan_version(),
                       "object_digest": "sha256:" + "0" * 64,
                       "choice": "checked", "reason": "632"}
        json.dump([human_entry], open(decision, "w", encoding="utf-8"), ensure_ascii=False)
        rc, payload = run_check(("--decision", decision))
        facts = (payload or {}).get("facts") or {}
        if rc != 0 or (payload or {}).get("code") != "WF_OK":
            problems.append(f"可选人签后未放行：{(payload or {}).get('code')} "
                            f"{facts.get('external_decision_problems')}")
        checked = facts.get("external_checked") or []
        if not any(item.get("commit") == touched for item in checked):
            problems.append(f"人签未进 external_checked：{checked}")
        if any(item.get("commit") == touched for item in (facts.get("external_unreviewed") or [])):
            problems.append("人签后同一提交仍在 external_unreviewed")

    # ④ 同路径再来一次外部提交：内容域包含该路径，旧 Check 的锚点必须对不上
    if not problems:
        import sys as _sys
        from types import SimpleNamespace
        _sys.path.insert(0, os.path.join(project, ".wf/lib"))
        from wflib import tasks as wf_tasks

        open(os.path.join(project, "pkg/a.py"), "w").write("a-changed-again\n")
        git(project, "add", "pkg/a.py")
        git(project, "commit", "-qm", "外部：再次改任务文件")
        record = json.load(open(os.path.join(_task_dir, "task.json"), encoding="utf-8"))
        old_anchor = ((record.get("check") or {}).get("anchor") or {}).get("check_anchor")
        now = wf_tasks.current_check_anchor(SimpleNamespace(root=project), record)
        if now.get("error") or now.get("anchor") == old_anchor:
            problems.append(f"同路径外部变更后旧 Check 锚点仍成立：{now.get('anchor')}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
