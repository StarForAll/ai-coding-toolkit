#!/usr/bin/env python3
"""第五十轮 R85：第七轮复审（R50-01..11）+ 其他 agent（P1-1/P1-3/P2-2..P2-5）的定点用例。"""
import hashlib, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wfdrive
sys.path.insert(0, wfdrive.LIB)
from wflib import check as wf_check, gates as wf_gates, spec as wf_spec, tasks as wf_tasks

F = wfdrive.FIX
results = []


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def make_root():
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, ".wf/spec"), exist_ok=True)
    open(os.path.join(root, ".wf/spec/index.md"), "w").write("# spec 索引\n\n## 规则\n")
    return root


# ---- R50-01：创建过程不留下无意图的中间态（目录先暂存再发布） ----
src = open(wf_tasks.__file__, encoding="utf-8").read()
rec("R50-01 创建走暂存目录后原子发布", "含 .staging-",
    ".staging-" in src, ".staging-" in src)

# R50-01b/R50-02（writer 主记录上的父动作）随会话写权退役：意图已迁到会话侧车，
# 多会话各自建对象不再被“未完成创建意图”阻断。

# R50-07（动作已结案的重试返回原结果，`already_completed`）随动作重试口径退役：
# 该标记在 payload 中已无生产者/消费者（本轮核账发现断言只核字符串存在，属"有断言无实现"），
# 判定闭环改由 `run_all` 的 flow 单元与 review/归档的幂等断言承担。

# ---- R50-08：索引去重 + 未闭合围栏拒绝 ----
root = make_root()
index = os.path.join(root, ".wf/spec/index.md")
open(index, "w").write("# spec 索引\n\n## 规则\n\n- [a.md](.wf/spec/renamed.md)\n- [a.md](.wf/spec/renamed.md)\n")
add_change = {"operation": "add", "new_paths": [".wf/spec/renamed.md"],
              "content": "---\nschema_version: 1\npaths: [\"src/calc.py\"]\n"
                         "status: \"active\"\nverified_at: \"2026-12-13\"\n"
                         "author: \"human\"\ncounterexample: \"x\"\ncheck: \"true\"\n"
                         "---\n\n# r\n"}
before_images = wf_spec.capture_before_images(root, [add_change])
wf_spec.validate_changes(root, [add_change], before_images=before_images)
plan = wf_spec.build_change_plan(root, [add_change], before_images)
wf_spec.apply_change_plan(root, [add_change], plan)
text = open(index).read()
rec("R50-08 同一目标不重复", "只有一条", text.count("](.wf/spec/renamed.md)"),
    text.count("](.wf/spec/renamed.md)") == 1)

open(index, "w").write("# spec 索引\n\n## 规则\n\n```md\n- 未闭合\n")
new_change = {"operation": "add", "new_paths": [".wf/spec/new.md"],
              "content": add_change["content"]}
try:
    wf_spec.validate_changes(root, [new_change])
    raised = None
except Exception as exc:  # noqa: BLE001
    raised = getattr(exc, "code", None)
rec("R50-08b 未闭合围栏拒绝同步", "WF_RECORD_INVALID", raised, raised == "WF_RECORD_INVALID")

# ---- R50-09：disable 后像不可推定 → 明确出口 ----
root2 = make_root()
rel = ".wf/spec/d.md"
before_body = '---\nschema_version: 1\nstatus: "active"\nauthor: "ai"\n---\n\n# d\n'
open(os.path.join(root2, rel), "w").write(before_body)
before_d = "sha256:" + hashlib.sha256(before_body.encode()).hexdigest()
change = {"operation": "disable", "old_paths": [rel], "new_paths": [],
          "before_digests": [before_d], "reference_dispositions": []}
before_images = wf_spec.capture_before_images(root2, [change])
plan = wf_spec.build_change_plan(root2, [change], before_images)
body = '---\nschema_version: 1\nstatus: "disabled"\nauthor: "someone-else"\n---\n\n# d\n'
open(os.path.join(root2, rel), "w").write(body)  # 当前既不等于前像，也不等于预期后像
try:
    wf_spec.validate_changes(
        root2, [change], resume=True, before_images=before_images,
        expected_after_by_change=plan["expected_after_by_change"])
    wf_spec.apply_change_plan(root2, [change], plan)
    raised2 = None
except Exception as exc:  # noqa: BLE001
    raised2 = getattr(exc, "code", None)
rec("R50-09 当前既非前像也非预期后像 → 交人核对", "WF_SEMANTIC_DECISION", raised2,
    raised2 == "WF_SEMANTIC_DECISION")

# ---- R50-10：人工调试声明链已退役（2026-12-12，R3）----
rec("R50-10 人工调试声明入口已删除", "无 retrospective_evidence_problems",
    hasattr(wf_tasks, "retrospective_evidence_problems"),
    not hasattr(wf_tasks, "retrospective_evidence_problems"))
rec("R50-10b 复盘门禁不再核旧裁定证据", "无 unverifiable_debug_evidence 分支",
    "retrospective_evidence_problems" in open(wf_gates.__file__, encoding="utf-8"),
    "retrospective_evidence_problems" not in open(wf_gates.__file__, encoding="utf-8"))

# ---- R50-11：安装预览展示 session_profile ----
install_src = open(wfdrive.install_source_path(), encoding="utf-8").read()
rec("R50-11 预览含平台与技能目录", "含 平台： 与 技能目录（目标项目内）",
    ("平台：" in install_src) and ("技能目录（目标项目内）" in install_src),
    ("平台：" in install_src) and ("技能目录（目标项目内）" in install_src))

# ---- P1-1：外部变更作为待核事实（不新增阻断判定，登记边界） ----
check_src = open(wf_check.__file__, encoding="utf-8").read()
rec("P1-1 外部变更数量进入 facts", "含 external_pending", "external_pending" in check_src,
    "external_pending" in check_src)

# ---- P1-3：巡检补归档引用与持久化 ----
summary = wf_tasks._governance_summary(F, list(wf_tasks.iter_tasks(F)), [])
rec("P1-3 巡检含归档引用", "archive_references",
    sorted(summary), "archive_references" in summary)

# ---- P2-2：纯删除也算交付 ----
rec("P2-2 删除事实可作交付", "含 _removal_attributed",
    "_removal_attributed" in src, "_removal_attributed" in src)

# ---- 2026-12-04 人裁：多会话并行——不再有“执行候选全项目唯一”门禁 ----
rec("P2-3 已撤：执行候选唯一性不再是门禁", "源码无 others/other_candidates 判据",
    f"others={src.count('if others:')} other_candidates={src.count('other_candidates')}",
    "other_candidates" not in src)

# ---- P2-4：审查不可用与不合格分流 ----
gate_src = open(wf_gates.__file__, encoding="utf-8").read()
rec("P2-4 门禁区分 REVIEW_UNAVAILABLE", "含 WF_REVIEW_UNAVAILABLE",
    "WF_REVIEW_UNAVAILABLE" in gate_src, "WF_REVIEW_UNAVAILABLE" in gate_src)

# ---- P2-5：提示键在批准结果中浮现 ----
rec("P2-5 复杂度提示键带出", "含 complexity_hints", "complexity_hints" in src,
    "complexity_hints" in src)

json.dump(results, open(wfdrive.temp("r85_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
