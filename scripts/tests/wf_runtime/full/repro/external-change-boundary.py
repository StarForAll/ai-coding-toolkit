#!/usr/bin/env python3
"""632 紧急变更边界：外部提交「是否触及批准面」决定它要不要人判。

obligation（设计稿 §8.2「紧急变更边界」、实现稿 §2.3.11 P1-1）：
- 与批准面**不相交**的外部提交：只记事实，不阻断；
- 与批准面**相交**的外部提交：必须有人签或 AI 证据的「已核对无影响」，否则 `WF_SEMANTIC_DECISION`；
- 人签（source=human）直接生效；AI 结论须附 `diff_digest` 且 `evidence_refs` 含提交之后、
  当前内容上通过的验证（`v:<id>`）——2026-12-02 人裁。

注入形态：把「是否触及」判成恒假——相交的提交被当成无关，静默放行。
"""
import hashlib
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

    # ① 面外外部提交：不阻断
    os.makedirs(os.path.join(project, "docs"), exist_ok=True)
    open(os.path.join(project, "docs/x.md"), "w").write("x\n")
    git(project, "add", "docs/x.md")
    git(project, "commit", "-qm", "外部：文档更新")
    rc, payload = run_check()
    if rc != 0 or (payload or {}).get("code") != "WF_OK":
        problems.append(f"面外外部提交被阻断：{(payload or {}).get('code')}")

    # ② 面内外部提交：必须人判
    open(os.path.join(project, "pkg/a.py"), "w").write("a-changed\n")
    git(project, "add", "pkg/a.py")
    git(project, "commit", "-qm", "外部：紧急改了任务文件")
    touched = git(project, "rev-parse", "HEAD")
    rc, payload = run_check()
    H.require_business_code(payload, rc)
    H.only_two_outcomes((payload or {}).get("code") if rc != 0 else "WF_OK",
                        "WF_SEMANTIC_DECISION", "632 面内外部提交")
    if rc == 0:
        problems.append("面内外部提交被静默放行")

    # ③ 补人判后放行
    if not problems:
        _rc_s, _status = H.cli(project, ["status", "--task", task_id, "--json", "--short"], sid=SID)
        _plan_version = (((_status or {}).get("facts") or {}).get("task") or {}).get("plan_version")
        human_entry = {"source": "human (test)", "at": "2026-11-06T00:00:00.000000Z",
                       "subject": [f"已核对无影响 {touched}"], "plan_version": _plan_version,
                       "object_digest": "sha256:" + "0" * 64,
                       "choice": "checked", "reason": "632"}
        json.dump([human_entry], open(decision, "w", encoding="utf-8"), ensure_ascii=False)
        rc, payload = run_check(("--decision", decision))
        if rc != 0 or (payload or {}).get("code") != "WF_OK":
            problems.append(f"补人判后仍未放行：{(payload or {}).get('code')}")

    # ④ 再来一个面内外部提交：AI 附 diff 摘要 + 提交后通过的验证即可放行（2026-12-02 人裁）
    if not problems:
        open(os.path.join(project, "pkg/a.py"), "w").write("a-changed-again\n")
        git(project, "add", "pkg/a.py")
        git(project, "commit", "-qm", "外部：再次改任务文件")
        touched2 = git(project, "rev-parse", "HEAD")
        rc, payload = H.cli(project, ["task-check", "--task", task_id,
                                      "--run-verification", "v1", "--json"],
                            sid=SID, inputs={"generation": H.generation(project)})
        run = ((payload or {}).get("facts") or {}).get("run") or {}
        if rc != 0 or run.get("status") != "passed":
            problems.append(f"提交后取证运行未通过：{rc} {(payload or {}).get('code')} {run.get('status')}")
        diff = subprocess.run(
            ["git", "-C", project, "show", "--format=", "--no-color", "--patch",
             "--no-ext-diff", "--no-textconv", "--root", touched2],
            capture_output=True).stdout
        _rc_s, _status = H.cli(project, ["status", "--task", task_id, "--json", "--short"], sid=SID)
        _plan_version = (((_status or {}).get("facts") or {}).get("task") or {}).get("plan_version")
        ai_entry = {"source": "ai:repro", "at": "2026-11-06T00:00:01.000000Z",
                    "subject": f"external {touched2}", "plan_version": _plan_version,
                    "object_digest": "sha256:" + "0" * 64,
                    "choice": "已核对无影响", "commit": touched2,
                    "diff_digest": "sha256:" + hashlib.sha256(diff).hexdigest(),
                    "evidence_refs": ["v:v1"], "reason": "632：diff 未改验收，验证在提交后通过"}
        # 第一笔外部提交仍由人签覆盖；第二笔由 AI 证据覆盖（同一次 Check 的完整决定文件）
        json.dump([human_entry, ai_entry], open(decision, "w", encoding="utf-8"), ensure_ascii=False)
        rc, payload = run_check(("--decision", decision))
        if rc != 0 or (payload or {}).get("code") != "WF_OK":
            _facts = (payload or {}).get("facts") or {}
            problems.append(f"AI 证据后仍未放行：{(payload or {}).get('code')} "
                            + json.dumps(_facts.get("ai_evidence_problems"), ensure_ascii=False)[:600])
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
