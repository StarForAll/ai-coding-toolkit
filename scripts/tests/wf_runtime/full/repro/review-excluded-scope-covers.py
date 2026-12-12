#!/usr/bin/env python3
"""665 审查读取范围：排除面由 launch 承载，报告的读取面不得与之交叠。

obligation（设计稿 §8.2「审查读取范围」）：提交材料与允许自主读取分列并留痕；
凭据、私密配置、项目外路径、其他任务目录排除；越界回报而非自行扩大。

历史：2026-11-07 审计（665）发现机制只核 `excluded-scope` 非空，于是补了"必须覆盖四类
敏感面"的**格式**门禁。2026-12-11（R7）人裁收回该自报字段：排除面的唯一来源是本轮
launch 记录，报告只写 `read-scope`。可核的那部分重写成"读取面不得与本轮排除面交叠"，
本用例钉住它。旧报告带 `excluded-scope` 仍可导入（内容忽略）。

注入形态：不核交叠（`read_scope_launch_problems` 直接返回空）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F
import _review_launch as L

SID = "sess-665"
FROM = ('    if not isinstance(launch, dict):\n'
        '        return []\n'
        '    from . import paths as paths_mod')
TO = ('    return []  # 注入：不核交叠\n'
      '    from . import paths as paths_mod')
EXCLUDED_READ = ".env"


AGENTS = ("pi", "zcode")


def import_report(project, root, task_id, round_no, agent, staging, read_scope, tag,
                  extra=None):
    # R12（2026-12-12）：报告文件名 `review-<agent>.md` 就是身份；同一轮同身份只有一份，
    # 标签进文件名前缀由调用方保证（`tag` 只用于本夹具内的先后顺序）。
    report = os.path.join(staging, f"review-{agent}.md")
    body = {"protocol": "wf-review-v1", "task-id": task_id, "round": round_no,
            "review-time": "2026-12-11T00:00:00.000000Z", "review-focus": "范围/验收",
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

    # ① 读取面落在本轮排除面里 → 导入处就拒绝，并点名交叠的排除模式。
    os.makedirs(staging[0], exist_ok=True)
    for agent in AGENTS:
        rc, payload = write_and_import(agent, staging[0], [EXCLUDED_READ], "excluded-read")
        # 被拒的报告不进记录，但文件仍在暂存目录里：按文件名发现的导入会再次看到它，
        # 因此逐份试完就清掉，下一份看到的是干净目录。
        staged = os.path.join(staging[0], f"review-{agent}.md")
        if os.path.isfile(staged):
            os.remove(staged)
        if rc == 0:
            problems.append("读取面命中本轮排除面仍被导入接受（read-scope 与 exclusions 的交叠没核）")
            continue
        facts_out = json.dumps((payload or {}).get("facts") or {}, ensure_ascii=False)
        if "launch exclusions" not in facts_out and "exclusions" not in facts_out:
            problems.append(f"拒绝但未点名交叠的排除面：{facts_out[:400]}")
    if problems:
        raise H.TargetFailure("；".join(problems))

    # ② 正对照：读取面不越界（且**不带** excluded-scope）的报告两份都能导入，判定可 pass；
    #    ③ 旧报告带 excluded-scope 也照常导入（内容忽略）。
    for index, agent in enumerate(AGENTS):
        legacy = {"excluded-scope": ["node_modules/**"]} if index == 1 else None
        rc, payload = write_and_import(agent, staging[0], ["pkg/**"], "readable", extra=legacy)
        if rc != 0:
            raise H.Precondition(f"不越界的读取面未被接受（{agent}）：{payload}")
    main_path = os.path.join(root, "main-review.json")
    json.dump(F.main_review(task_id, list(AGENTS)), open(main_path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", str(round_no),
                                  "--main-review", main_path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"读取面成立时的判定未成立：{payload}")
    return None


if __name__ == "__main__":
    raise SystemExit(H.main(check))
