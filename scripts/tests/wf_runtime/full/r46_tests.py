#!/usr/bin/env python3
"""第十一轮 R46：单条非法路径只失效该条，整份规则仍参与门禁。"""
import hashlib, json, os, subprocess, sys
import wfdrive
# 本用例验证“开工后新增规则由 Check 自动登记”，不要夹具自动写显式 --none。
os.environ["WF_NO_AUTO_SPEC_NONE"] = "1"
sys.path.insert(0, wfdrive.LIB)
from wflib import spec as wf_spec

F = wfdrive.FIX
results = []
AT = "2026-11-04T08:00:00.000000Z"


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-S1"):
    return wfdrive.run(args, inputs=inputs, sid=sid, show=False)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human (test)", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest,
            "choice": choice, "reason": "R46 用例"}


def dfile(path, items):
    json.dump(items, open(path, "w"), ensure_ascii=False, indent=2)
    return path



def clean():
    subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "test cleanup", "--allow-empty"], cwd=F, capture_output=True)


def write_gen():
    return json.load(open(os.path.join(F, ".wf/writer.json"), encoding="utf-8")).get("generation")


RULE = '''---
schema_version: 1
paths: {paths}
status: "active"
verified_at: "extracted"
author: "ai"
counterexample: "未核实用例"
---

# 规则

正文。
'''

NOTES = wfdrive.temp("r46_notes.json")


def notes(sid="sess-S1"):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(
        NOTES,
        {"standard": {"conclusion": "pass", "basis": "单文件"},
         "requirement": {"conclusion": "pass", "basis": "验收覆盖"}},
        sid=sid)


def make_task(title, touch, sid="sess-S1"):
    rc, payload, out = wf(["task-new", "--kind", "ordinary", "--title", title,
                           "--template", f"{F}/.wf/templates/task", "--json"], None, sid)
    facts = (payload or {}).get("facts", {})
    task_id, gen = facts.get("task_id"), facts.get("generation")
    directory = os.path.join(F, facts["directory"])
    block = {"schema_version": 1, "touch_paths": touch,
             "acceptance": [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
    prd = f"# {title}\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
    return task_id, gen, directory, "sha256:" + hashlib.sha256(prd.encode()).hexdigest()


# ---------------- 对照：只改一个路径项 ----------------
clean()
os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
os.makedirs(os.path.join(F, ".wf/spec/rules"), exist_ok=True)
task1, gen1, dir1, d1 = make_task("R46 对照", ["pkg/**", ".wf/spec/**"], "sess-S1")
json.dump([dec(f"approve {task1}", "approve", d1)], open(wfdrive.temp("r46_a.json"), "w"))
wf(["task-approve", "--task", task1, "--decision", wfdrive.temp("r46_a.json"), "--json"],
   {"generation": gen1, "complexity": "light", "downgrade": {"reason": "单文件", "evidence": "不碰治理面"}},
   "sess-S1")
rc_s, start1, _ = wf(["task-start", "--task", task1, "--json"], {"generation": write_gen()}, "sess-S1")
rec("R46 准备：开工", "WF_OK", (start1 or {}).get("code"), rc_s == 0)
open(os.path.join(F, "pkg/a.py"), "w").write("a = 1\n")

valid_rule = RULE.replace("{paths}", '["pkg/**"]')
rule_with_bad_entry = RULE.replace("{paths}", '["pkg/**", "../invalid/**"]')
# 先用「只有合法条目」建立对照：应阻断
open(os.path.join(F, ".wf/spec/rules/only-valid.md"), "w").write(valid_rule)
index_path = os.path.join(F, ".wf/spec/index.md")
text = open(index_path, encoding="utf-8").read()
if "only-valid.md" not in text:
    open(index_path, "w", encoding="utf-8").write(text + "- [only-valid.md](.wf/spec/rules/only-valid.md)\n")
rc, payload, _ = wf(["task-check", "--task", task1, "--review-notes", notes("sess-S1"), "--json"],
                    {"generation": write_gen()}, "sess-S1")
# 2026-12-10：命中未策展由 Check 自动登记策展，不再要求先 task-curate。
_spec_ok = (((payload or {}).get("facts") or {}).get("spec") or {})
rec("R46 对照：合法条目命中自动登记策展",
    "WF_OK 且 auto_curated 含该规则",
    f"{(payload or {}).get('code')} auto_curated={_spec_ok.get('auto_curated')}",
    (payload or {}).get("code") == "WF_OK"
    and ".wf/spec/rules/only-valid.md" in (_spec_ok.get("auto_curated") or []))

# 只改一个路径项：非法条目按条失效；合法路径仍生效，坏条目录入 path_warnings。
# 保留已策展的 only-valid，避免把“已策展文件被删除”混进本用例；新增坏条目规则。
open(os.path.join(F, ".wf/spec/rules/with-bad-entry.md"), "w").write(rule_with_bad_entry)
text = open(index_path, encoding="utf-8").read()
if "with-bad-entry.md" not in text:
    open(index_path, "w", encoding="utf-8").write(text + "- [with-bad-entry.md](.wf/spec/rules/with-bad-entry.md)\n")
rc, payload, _ = wf(["task-check", "--task", task1, "--review-notes", notes("sess-S1"), "--json"],
                    {"generation": write_gen()}, "sess-S1")
spec_facts = (((payload or {}).get("facts") or {}).get("spec") or {})
# 2026-12-10：非法 glob 按条失效（设计稿 §6.1），合法路径仍进 matched；
# 坏条目录入 path_warnings，不作为 Check 门禁。
rec("R46 单条非法只失效该条", "WF_OK 且 matched 含该规则",
    f"{(payload or {}).get('code')} matched={spec_facts.get('matched')}",
    (payload or {}).get("code") == "WF_OK"
    and ".wf/spec/rules/with-bad-entry.md" in (spec_facts.get("matched") or []))
rec("R46 非法条目作为可见报告", "path_warnings 列出该条",
    json.dumps(spec_facts.get("path_warnings"), ensure_ascii=False)[:140],
    bool(spec_facts.get("path_warnings"))
    and "invalid path entry" in (spec_facts["path_warnings"][0].get("problems") or [""])[0])

# 元数据整体不可解析 → 整文件不可路由
broken = open(os.path.join(F, ".wf/spec/rules/with-bad-entry.md"), encoding="utf-8").read()
open(os.path.join(F, ".wf/spec/rules/with-bad-entry.md"), "w").write(broken.replace('status: "active"', 'status: "bogus"'))
matched, unparsed = wf_spec.match(F, ["pkg/a.py"])
rec("R46 元数据不可靠时整文件不可路由", "不进入 matched、列入 unparsed",
    f"matched={[item['path'] for item in matched]} unparsed={[item['path'] for item in unparsed]}",
    ".wf/spec/rules/with-bad-entry.md" not in [item["path"] for item in matched]
    and ".wf/spec/rules/with-bad-entry.md" in [item["path"] for item in unparsed])

json.dump(results, open(wfdrive.temp("r46_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
