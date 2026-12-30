#!/usr/bin/env python3
"""665 审查读取范围：排除面由 launch 承载，报告的读取面不得与之交叠。

obligation（设计稿 §8.2「审查读取范围」）：提交材料与允许自主读取分列并留痕；
凭据、私密配置、项目外路径、其他任务目录排除；越界回报而非自行扩大。

当前契约：`read-scope` 是可选信息字段，不再与 launch 排除面做交叠判定；
报告里的旧 `excluded-scope`/`scope-exceptions`/`material-gaps` 字段出现即拒绝。
本用例验证读取面命中排除面不再阻断导入/判定，同时旧自报字段仍被拒绝。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F
import _review_launch as L

SID = "sess-665"
FROM = "    read_problems = []\n"
TO = ("    read_problems = ([{\"reason\": \"injected read-scope gate\"}]\n"
      "                     if payload.get(\"read-scope\") else [])\n")
EXCLUDED_READ = ".env"


AGENTS = ("pi", "zcode")


def import_report(project, root, task_id, round_no, agent, staging, read_scope, tag,
                  extra=None):
    # R12（2026-12-12）：报告文件名 `review-<agent>.md` 就是身份；同一轮同身份只有一份，
    # 标签进文件名前缀由调用方保证（`tag` 只用于本夹具内的先后顺序）。
    report = os.path.join(staging, f"review-{agent}.md")
    body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": round_no,
            "check-anchor": None, "read-scope": list(read_scope),
            "axes": {name: {"conclusion": "pass", "basis": "夹具"}
                     for name in ("range", "acceptance", "contract", "regression", "testability")},
            "findings": [], "verdict": "pass"}
    body.update(extra or {})
    open(report, "w", encoding="utf-8").write(
        "<!-- wf-review-agent:v1 status=done -->\n<!-- wf-review-report:v1 -->\n```json\n"
        + json.dumps(body, ensure_ascii=False, indent=2) + "\n```\n")
    return report


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/review.py"), FROM, TO)
    task_id, _dir = L.prepare(project, root, SID)
    rc, payload = L.launch(project, root, SID, task_id)
    if rc != 0:
        raise H.Precondition(f"review-launch 失败：{payload}")
    facts = (payload or {}).get("facts") or {}
    round_no = facts.get("round") or 1
    staging = facts.get("temp_paths") or []
    anchor = facts.get("anchor") or {}
    problems = []

    def write_and_import(agent, path, read_scope, tag, extra=None):
        report = import_report(project, root, task_id, round_no, agent, path, read_scope,
                               tag, extra=extra)
        body = json.loads(open(report, encoding="utf-8").read().split("```json")[1].split("```")[0])
        body["check-anchor"] = anchor
        open(report, "w", encoding="utf-8").write(
            "<!-- wf-review-agent:v1 status=done -->\n<!-- wf-review-report:v1 -->\n```json\n"
            + json.dumps(body, ensure_ascii=False, indent=2) + "\n```\n")
        return H.cli(project, ["review-import", "--task", task_id, "--round", str(round_no),
                               "--json"], sid=SID,
                     inputs={"generation": H.generation(project)})

    os.makedirs(staging[0], exist_ok=True)
    # ① 旧自报排除字段仍被输入校验拒绝（不再静默忽略）
    old_report = import_report(project, root, task_id, round_no, AGENTS[0], staging[0],
                               [EXCLUDED_READ], "old-fields", extra={"excluded-scope": ["x"]})
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", str(round_no),
                                  "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    if os.path.isfile(old_report):
        os.remove(old_report)
    if rc == 0:
        problems.append("旧 excluded-scope 字段仍被导入接受")
    # ② read-scope 命中 launch 排除面不再阻断导入；两份报告都可判 pass
    for index, agent in enumerate(AGENTS):
        rc, payload = write_and_import(agent, staging[0], [EXCLUDED_READ], f"excluded-read-{index}")
        if rc != 0:
            problems.append(f"可选 read-scope 被当作门禁拒绝（{agent}）：{payload}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    main_path = os.path.join(root, "main-review.json")
    json.dump(F.main_review(task_id, list(AGENTS)), open(main_path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", str(round_no),
                                  "--main-review", main_path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"可选 read-scope 下判定未成立：{payload}")
    return None


if __name__ == "__main__":
    raise SystemExit(H.main(check))
