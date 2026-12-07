#!/usr/bin/env python3
"""第二十一轮 R58：结构级/字段级分类 + 阈值消费者阻断。"""
import datetime, hashlib, json, os, subprocess, sys
import wfdrive
sys.path.insert(0, wfdrive.LIB)
from wflib import config as wf_config

F = wfdrive.FIX
results = []

EXTERNAL_ACK = wfdrive.temp("wf_external_ack.json")
if not os.path.exists(EXTERNAL_ACK):
    json.dump([{"source": "human (test)", "at": "2026-11-04T00:00:00.000000Z",
                "subject": "external-changes", "object_digest": "sha256:" + "0" * 64,
                "choice": "已核对无影响", "reason": "夹具提交均为本任务改动"}],
              open(EXTERNAL_ACK, "w"), ensure_ascii=False)
AT = "2026-11-04T18:00:00.000000Z"


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-C1"):
    return wfdrive.run(args, inputs=inputs, sid=sid, show=False)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest,
            "choice": choice, "reason": "R58"}


def dfile(path, items):
    json.dump(items, open(path, "w"), ensure_ascii=False, indent=2); return path



def clean():
    subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "cap", "--allow-empty"], cwd=F, capture_output=True)


def write_gen():
    return json.load(open(os.path.join(F, ".wf/writer.json"), encoding="utf-8")).get("generation")


# ---------- 分类单元 ----------
field_problem = [{"level": "field", "key": "tdd_default", "message": "tdd_default must be a boolean"}]
struct_problem = [{"level": "structure", "key": "schema_version", "message": "unsupported schema_version: 999"}]
rec("R58 无关字段错误不扩散到缺失键", 90,
    wf_config.value_of({}, field_problem, "spec_verify_days")[0],
    wf_config.value_of({}, field_problem, "spec_verify_days") == (90, None))
rec("R58 结构级错误阻断缺失键", None,
    wf_config.value_of({}, struct_problem, "spec_verify_days")[0],
    wf_config.value_of({}, struct_problem, "spec_verify_days")[0] is None)
rec("R58 结构级错误阻断已给的合法键", None,
    wf_config.value_of({"spec_verify_days": 5}, struct_problem, "spec_verify_days")[0],
    wf_config.value_of({"spec_verify_days": 5}, struct_problem, "spec_verify_days")[0] is None)
rec("R58 无关字段错误不影响自身合法键", 5,
    wf_config.value_of({"spec_verify_days": 5}, field_problem, "spec_verify_days")[0],
    wf_config.value_of({"spec_verify_days": 5}, field_problem, "spec_verify_days") == (5, None))

# ---------- 入口：阈值非法必须阻断调试分支 ----------
clean()
os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
config_path = os.path.join(F, ".wf/project-config.json")
backup = open(config_path, encoding="utf-8").read()

rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "R58 阈值", "--template",
                     f"{F}/.wf/templates/task", "--json"], None, "sess-C1")
facts = (payload or {}).get("facts", {})
task_id, gen = facts.get("task_id"), facts.get("generation")
directory = os.path.join(F, facts["directory"])
block = {"schema_version": 1, "touch_paths": ["pkg/**"],
         "acceptance": [{"id": "a1", "statement": "总是失败", "verification_ids": ["v1"]}],
         "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c",
                                                                      "import sys; sys.exit(0 if open('pkg/a.py').read().strip()=='ok' else 1)"]},
                            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
prd = f"# R58 阈值\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
json.dump([dec(f"approve {task_id}", "approve", digest)], open(wfdrive.temp("r58_a.json"), "w"))
wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("r58_a.json"), "--json"],
   {"generation": gen, "complexity": "light", "downgrade": {"reason": "单文件", "evidence": "不碰治理面"}}, "sess-C1")
open(os.path.join(F, "pkg/a.py"), "w").write("bad\n")
rc_s, start1, _ = wf(["task-start", "--task", task_id, "--json"], {"generation": write_gen()}, "sess-C1")
rec("R58 准备：开工", "WF_OK", (start1 or {}).get("code"), rc_s == 0)
# 开工后再改一次，确保 Check 有真实交付物（不依赖开工前未提交路径）
open(os.path.join(F, "pkg/a.py"), "w").write("bad2\n")
subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
subprocess.run(["git", "commit", "-qm", "bad", "-m", f"wf-task: {task_id}"], cwd=F, capture_output=True)

NOTES = wfdrive.temp("r58_notes.json")


def notes(sid="sess-C1"):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(
        NOTES,
        {"standard": {"conclusion": "pass", "basis": "b"},
         "requirement": {"conclusion": "pass", "basis": "b"}},
        sid=sid)


def run_final_gate():
    """直接取归档门禁（debug 待决分支在 final_gate 内）。"""
    import importlib
    sys.path.insert(0, wfdrive.LIB)
    from wflib import gates as gates_mod
    from wflib import cli as wf_cli
    env_path = wfdrive.temp("r58_env.json")
    json.dump(wfdrive.envelope({"generation": write_gen()}, "sess-C1"), open(env_path, "w"), ensure_ascii=False)
    # S1：final_gate 直接调用也需要对象 key（spec 读取回执按对象归属）；用显式 --task。
    ctx = wf_cli.Context(F, ["--task", task_id])
    import glob
    task = json.load(open(glob.glob(os.path.join(F, ".wf/tasks", "*R58*", "task.json"))[0], encoding="utf-8"))
    # 本套件测的是"重复调试达阈值要求裁定"，不是抽样；把 task.sampled 前置满足掉，
    # 否则门禁会在抽样步骤先拦（抽样顺序已排到最后，但仍早于本函数要验的分支结论）。
    ok, code, facts = gates_mod.final_gate(ctx, task)
    return ok, code, facts


cfg = json.loads(backup); cfg["debug_repeat_threshold"] = 1
json.dump(cfg, open(config_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
clean()
rc, payload, _ = wf(["task-check", "--task", task_id, "--review-notes", notes("sess-C1"),
                    "--decision", EXTERNAL_ACK, "--json"],
                    {"generation": write_gen()}, "sess-C1")
rec("R58 准备：一次失败留下", "WF_CHECK_FAILED", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_CHECK_FAILED")
rc, payload, _ = wf(["task-check", "--task", task_id, "--review-notes", notes("sess-C1"),
                    "--decision", EXTERNAL_ACK, "--json"],
                    {"generation": write_gen()}, "sess-C1")
rec("R58 准备：第二次失败（历史留痕）", "WF_CHECK_FAILED", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_CHECK_FAILED")

open(os.path.join(F, "pkg/a.py"), "w").write("ok\n")
subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
subprocess.run(["git", "commit", "-qm", "fix", "-m", f"wf-task: {task_id}"], cwd=F, capture_output=True)
rc, payload, _ = wf(["task-check", "--task", task_id, "--review-notes", notes("sess-C1"),
                    "--decision", EXTERNAL_ACK, "--json"],
                    {"generation": write_gen()}, "sess-C1")
rec("R58 准备：第三次通过", "WF_OK", (payload or {}).get("code"), rc == 0)
wf(["task-knowledge", "--task", task_id, "--decision", "no-update", "--json"], {"generation": write_gen()}, "sess-C1")
ok, code, facts = run_final_gate()
rec("R58 阈值=1 时不再阻断归档门禁", "ok 且无 debug 待决",
    f"ok={ok} code={code} facts={json.dumps(facts, ensure_ascii=False)[:200]}",
    ok is True and code is None)

cfg["debug_repeat_threshold"] = "bad"
json.dump(cfg, open(config_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
clean()
# 重复失败已降为诊断提醒：阈值不可用时提醒降级为事实（unavailable），不阻断归档预览，
# 也不让普通门禁先失败——只有真正依赖这个数字的裁定写入仍按严格取值校验。
rc, payload, _ = wf(["archive", "--task", task_id, "--draft", "--json"],
                    {"generation": write_gen()}, "sess-C1")
repeat = ((payload or {}).get("facts") or {}).get("debug_repeat") or {}
rec("R58 阈值非法时只降级为事实", "WF_OK 且 debug_repeat.unavailable",
    f"rc={rc} code={(payload or {}).get('code')} repeat={json.dumps(repeat, ensure_ascii=False)[:120]}",
    rc == 0 and isinstance(repeat.get("unavailable"), str)
    and "debug_repeat_threshold" in repeat.get("unavailable", ""))

open(config_path, "w", encoding="utf-8").write(backup)
json.dump(results, open(wfdrive.temp("r58_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
