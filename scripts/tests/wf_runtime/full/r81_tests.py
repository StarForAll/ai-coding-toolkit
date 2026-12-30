#!/usr/bin/env python3
"""第四十六轮 R81：第三轮独立复审 + 其他 agent 反例的定点用例。"""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wfdrive
sys.path.insert(0, wfdrive.LIB)
# 候选模式断言发行安装器；dev 模式保留作者 payload（作者侧覆盖）。
sys.path.insert(0, wfdrive.release_root() if wfdrive.deploy_mode() == "candidate"
                else wfdrive.REPO + "/docs/workflows/wf/payload")
from wflib import check as wf_check, session as wf_session, spec as wf_spec, assets as wf_assets
import install as wf_install

F = wfdrive.FIX
results = []
AT = "2026-11-04T13:00:00.000000Z"


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


# ---- D-B4-1：install 的写入计划必须整批核验 ----
manifest = {"assets": [
    {"target_class": "project_wf", "target_relative": "../escape.txt", "source_path": "x"},
    {"target_class": "project_wf", "target_relative": ".wf/bin/wf.py", "source_path": "x"},
]}
root = tempfile.mkdtemp()
writes, problems = wf_install.plan_writes(root, [root], manifest)
rec("D-B4-1 清单含 ../ 即整批拒绝", "problems 非空且写入为空",
    f"problems={len(problems)} writes={len(writes)}",
    bool(problems) and not writes)

unknown_class = {"assets": [{"target_class": "elsewhere", "target_relative": "a.py"}]}
writes2, problems2 = wf_install.plan_writes(root, [root], unknown_class)
rec("D-B4-1b 未知 target_class 被拒", "problems 非空", len(problems2), bool(problems2))

release_only = {"assets": [{"target_class": "release_only", "target_relative": "install.py"}]}
writes3, problems3 = wf_install.plan_writes(root, [root], release_only)
rec("D-B4-1c release_only 跳过且不报错", "无写入无问题",
    f"writes={len(writes3)} problems={len(problems3)}", not writes3 and not problems3)

# engine 侧 symlink 逃逸
outside = tempfile.mkdtemp()
link_root = tempfile.mkdtemp()
os.symlink(outside, os.path.join(link_root, "linked"))
escape = {"assets": [{"target_class": "project_wf", "target_relative": "linked/x.py"}]}
writes4, problems4 = wf_install.plan_writes(link_root, [link_root], escape)
rec("D-B4-1d 符号链接逃逸被拒", "problems 非空", len(problems4), bool(problems4))

# ---- D-A1-5：manual 验证必须有可核的人判 ----
def manual_task():
    digest = "sha256:" + "a" * 64
    return {"plan": {"version": digest, "approval": {"object_digest": digest},
                     "verifications": [{"id": "v1", "invocation": {"kind": "manual"}}],
                     "acceptance": [{"id": "a1"}]}}


def manual_check(decision):
    return {"result": "pass", "anchor": {"rule_version": "sha256:" + "d" * 64},
            "commands": [{"verification_id": "v1", "status": "passed", "exit_code": None,
                          "invocation": {"kind": "manual"}, "decision": decision}],
            "acceptance_results": [{"acceptance_id": "a1", "conclusion": "passed"}],
            "internal_review": {"standard": {"conclusion": "pass", "basis": "b"},
                                "requirement": {"conclusion": "pass", "basis": "b"}}}


good_decision = {"source": "human", "at": AT, "subject": "v1", "choice": "passed",
                 "object_digest": "sha256:" + "a" * 64, "reason": "人判通过"}  # 绑定批准对象摘要
rec("D-A1-5 有可核人判 → 通过", "[]",
    wf_check.validate_check_result(manual_task(), manual_check(good_decision)),
    wf_check.validate_check_result(manual_task(), manual_check(good_decision)) == [])
for label, decision in (("无 decision", None),
                        ("choice=reject", dict(good_decision, choice="reject")),
                        ("subject 不覆盖", dict(good_decision, subject="别的"))):
    problems = wf_check.validate_check_result(manual_task(), manual_check(decision))
    rec(f"D-A1-5 {label} → 阻断", "非空", [p["reason"] for p in problems][:2], bool(problems))

# ---- D-B1-1：解除依赖必须有有效决定 ----
release_root = tempfile.mkdtemp()
os.makedirs(os.path.join(release_root, ".wf/spec/rules"), exist_ok=True)
open(os.path.join(release_root, ".wf/spec/rules/g.md"), "w").write("# g\n")
try:
    wf_spec._require_release_decision({"decision": None}, "t2", ".wf/spec/rules/g.md")
    raised = None
except Exception as exc:  # noqa: BLE001
    raised = getattr(exc, "code", None)
rec("D-B1-1 空决定被拒", "WF_RECORD_INVALID", raised, raised == "WF_RECORD_INVALID")
try:
    wf_spec._require_release_decision({"decision": {"choice": "解除依赖"}}, "t2", ".wf/spec/rules/g.md")
    raised2 = None
except Exception as exc:  # noqa: BLE001
    raised2 = getattr(exc, "code", None)
rec("D-B1-1b 缺理由被拒", "WF_RECORD_INVALID", raised2, raised2 == "WF_RECORD_INVALID")
ok_release = wf_spec._require_release_decision(
    {"decision": {"source": "human (test)", "choice": "解除依赖", "reason": "合并为通用约定"}},
    "t2", ".wf/spec/rules/g.md")
rec("D-B1-1c 有效决定放行", "None", ok_release, ok_release is None)

# ---- 其他 agent 1：json 模式必须交付正文 ----
env = wfdrive.envelope({})
rc, payload, _ = wfdrive.run(["spec", "--file", ".wf/spec/index.md", "--json"], {}, )
facts = (payload or {}).get("facts") or {}
rec("A1 json 模式带正文", "content 非空", (facts.get("content") or "")[:10], bool(facts.get("content")))
rec("A1b json 模式 complete 与正文一致", "complete=True 且 content 非空",
    f"{facts.get('complete')}/{bool(facts.get('content'))}",
    facts.get("complete") is True and bool(facts.get("content")))

# ---- 其他 agent 2：task-new 先落恢复意图（意图已迁到会话侧车，writer.action 不再存在） ----
# A2/A2b/A2c（writer 主记录上的 task.create 父动作）随会话写权退役；创建意图的恢复由
# 会话侧车承担（见 r83/r84 的中断恢复用例）。

# ---- 其他 agent 5：项目键批准证据须对应已批准规划 ----
draft = tempfile.mkdtemp()
os.makedirs(os.path.join(draft, ".wf/tasks/2026-x-draft"), exist_ok=True)
open(os.path.join(draft, ".wf/baseline.md"), "w").write("# baseline\n")
open(os.path.join(draft, ".wf/tasks/2026-x-draft/prd.md"), "w").write("python_executable: /usr/bin/python3\n")
json.dump({"id": "2026-x", "status": "plan", "plan": {"version": None, "approval": None}},
          open(os.path.join(draft, ".wf/tasks/2026-x-draft/task.json"), "w"))
evidence = wf_install.__dict__.get("project_key_approved")
import importlib.util
spec_file = wfdrive.asset_source("payload", "bin", "wf.py")
module_spec = importlib.util.spec_from_file_location("wf_boot", spec_file)
boot = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(boot)
rec("A5 项目键批准链已删除", "wf.py 无 project_key_approved",
    hasattr(boot, "project_key_approved"), not hasattr(boot, "project_key_approved"))

# ---- 其他 agent 4：相对解释器身份按项目根解析 ----
project = tempfile.mkdtemp()
os.makedirs(os.path.join(project, "venv/bin"), exist_ok=True)
open(os.path.join(project, "venv/bin/python"), "w").write("#!/bin/sh\n")
candidate, candidate_error = boot.candidate_path(project, "venv/bin/python")
rec("A4 相对候选按项目根解析", "项目内绝对路径",
    f"{candidate}/{candidate_error}",
    candidate == os.path.join(os.path.realpath(project), "venv/bin/python") and candidate_error is None)

# ---- 本机用户配置与项目建议分别核对 ----
os.makedirs(os.path.join(project, ".wf"), exist_ok=True)
project_config = os.path.join(project, ".wf/project-config.json")
host_fixture = os.path.join(tempfile.mkdtemp(), "config.json")
from unittest import mock

with open(project_config, "w", encoding="utf-8") as stream:
    json.dump({"python_executable": "venv/bin/python"}, stream)
with open(host_fixture, "w", encoding="utf-8") as stream:
    stream.write("{invalid")
with mock.patch.object(boot, "global_config_path", return_value=host_fixture):
    scope, value, _warning, error = boot.resolve_runtime_executor(os.path.realpath(project))
    rec("A5c 损坏本机配置不能授权项目建议", "WF_EXECUTOR_UNCONFIRMED", f"{scope}/{error}",
        (error or (None, None))[1] == "WF_EXECUTOR_UNCONFIRMED")
    with open(host_fixture, "w", encoding="utf-8") as stream:
        json.dump({"schema_version": 1, "python_executable": "/usr/bin/python3"}, stream)
    with open(project_config, "w", encoding="utf-8") as stream:
        json.dump({"python_executable": 123}, stream)
    scope, value, warning, error = boot.resolve_runtime_executor(os.path.realpath(project))
    rec("A5d 非字符串项目建议给结构化提示", "global + warning", f"{scope}/{warning}",
        scope == "global" and error is None and bool((warning or {}).get("reason")))

# ---- 其他 agent 7：wf-start 说明与运行时一致（R12：绑定/activation 事实已退役） ----
skill = open(wfdrive.asset_source("skills", "wf-start", "SKILL.md"),
             encoding="utf-8").read()
rec("A7 wf-start 写明绑定/activation 已退役、对象由显式 --task 给出", "含退役说明",
    "已退役" in skill and "显式" in skill,
    "已退役" in skill and "显式" in skill)

json.dump(results, open(wfdrive.temp("r81_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
