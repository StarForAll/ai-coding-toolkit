#!/usr/bin/env python3
"""CP1（A5/A10/A11/A12/A15/A18/A21/A22/A23）回归用例。"""
import hashlib, json, os, sys

import wfdrive
F = wfdrive.FIX
results = []
AT = "2026-11-03T09:00:00.000000Z"


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")



def clean():
    import subprocess
    subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "test cleanup", "--allow-empty"], cwd=F, capture_output=True)


def wf(args, inputs=None, sid="sess-M1"):
    return wfdrive.run(args, inputs=inputs, show=False)


def decision_file(path, items):
    json.dump(items, open(path, "w"), ensure_ascii=False, indent=2)
    return path


def dec(subject, choice, digest="sha256:" + "0" * 64, source="human (test)", **extra):
    base = {"source": source, "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest,
            "choice": choice, "reason": "CP1 用例"}
    base.update(extra)
    return base


def content_digest(task_id, generation, sid):
    """人判决定必须绑定"人看到的交付内容"（`content_digest`）；这里按公开面取当前值。"""
    rc, payload, _out = wf(["status", "--task", task_id, "--json"], {}, sid)
    return ((payload or {}).get("facts") or {}).get("delivery", {}).get("content_digest")


def new_task(title, touch, verifications, acceptance, sid, prd_extra=""):
    rc, payload, out = wf(["task-new", "--kind", "ordinary", "--title", title,
                           "--template", f"{F}/.wf/templates/task", "--json"], sid=sid)
    facts = (payload or {}).get("facts", {})
    task_id = facts.get("task_id")
    if not task_id:
        print("task-new failed:", out[:400]); raise SystemExit(1)
    directory = os.path.join(F, facts["directory"])
    prd = f"""# {title}

## 机读块

<!-- wf-plan:v1 -->
```json
{json.dumps({"schema_version": 1, "touch_paths": touch, "acceptance": acceptance,
             "verifications": verifications}, ensure_ascii=False, indent=2)}
```
{prd_extra}
"""
    open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
    return task_id, None, directory, "sha256:" + hashlib.sha256(prd.encode()).hexdigest()


def approve(task_id, digest, gen, sid, complexity="light", downgrade=True):
    path = decision_file(wfdrive.temp(f"cp1_{task_id}_approve.json"), [dec(f"approve plan {task_id}", "approve", digest)])
    inputs = {"complexity": complexity}
    if downgrade and complexity == "light":
        inputs["downgrade"] = {"reason": "仅新增一个纯函数", "evidence": "触碰面单文件、不碰治理面"}
    return wf(["task-approve", "--task", task_id, "--decision", path, "--json"], inputs, sid)


def start(task_id, gen, sid):
    return wf(["task-start", "--task", task_id, "--json"], {}, sid)


def check(task_id, gen, sid, notes=None, decision=None):
    args = ["task-check", "--task", task_id, "--json"]
    if notes:
        args += ["--review-notes", notes]
    if decision:
        args += ["--decision", decision]
    return wf(args, {}, sid)


def release(task_id, gen, sid):
    # 会话写权已退役：收尾只需暂停对象，没有 release 动作。
    wf(["task-pause", "--task", task_id, "--reason", "CP1 收尾", "--json"], {}, sid)


PASS_NOTES = wfdrive.temp("cp1_notes_pass.json")


def pass_notes(sid, task_id=None):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(PASS_NOTES,
                               {"standard": {"conclusion": "pass", "basis": "单文件"},
                                "requirement": {"conclusion": "pass", "basis": "验收覆盖"}}, task_id=task_id)

clean()
# ---------------- T1 / A5：开工回执类型 ----------------
sid = "sess-M1"
task1, gen1, dir1, d1 = new_task("CP1 A5 回执类型", ["src/a5.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], sid)
approve(task1, d1, gen1, sid)
open(os.path.join(F, "src/a5.txt"), "w").write("a5\n")
rc, payload, out = start(task1, gen1, sid)
record = json.load(open(os.path.join(dir1, "task.json")))
steps = record["execution"]["required_steps"]
loaded = [s for s in steps if s["id"] == "task.spec-loaded"]
rec("A5 spec-loaded 写 completed", "result=completed", f"{loaded[-1]['result'] if loaded else None}",
    bool(loaded) and loaded[-1]["result"] == "completed")
release(task1, gen1, sid)

clean()
# ---------------- T2 / A15：plan-q 只作提问记录，不阻断开工（当前契约） ----------------
sid = "sess-M2"
task2, gen2, dir2, d2 = new_task("CP1 A15 plan-q", ["src/a15.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], sid,
                                 prd_extra="\n## 待决问题\n\nplan-q-1：是否按轻量处理？推荐答案：是。\n")
# 批准时带上答复：当前契约下 plan-q 答复只是记录，不是批准/开工阻断
rc, payload, out = wf(["task-approve", "--task", task2, "--decision",
                       decision_file(wfdrive.temp("cp1_a15_q.json"), [dec(f"approve plan {task2}", "approve", d2),
                                                             dec("plan-q-1：是否按轻量处理", "是", d2)]),
                       "--json"], {"complexity": "light",
                                   "downgrade": {"reason": "单文件", "evidence": "不碰治理面"}}, sid)
approve_facts = (payload or {}).get("facts") or {}
rec("A15 批准（含答复）", "pass 且 facts.plan_q 含 plan-q-1",
    f"{(payload or {}).get('code')} plan_q={approve_facts.get('plan_q')}",
    rc == 0 and "plan-q-1" in (approve_facts.get("plan_q") or []))
# 构造：删掉 plan-q 答复，PRD 里的待决问题仍未答
path2 = os.path.join(dir2, "task.json")
record = json.load(open(path2))
record["execution"]["human_decisions"] = [x for x in record["execution"]["human_decisions"]
                                         if "plan-q-1" not in str(x.get("subject", ""))]
json.dump(record, open(path2, "w"), ensure_ascii=False)
record = json.load(open(path2))
still_answered = any("plan-q-1" in str(x.get("subject", ""))
                     for x in (record.get("execution") or {}).get("human_decisions") or [])
prd_text = open(os.path.join(dir2, "prd.md"), encoding="utf-8").read()
rc, payload, out = start(task2, gen2, sid)
record = json.load(open(path2))
gate_rc, gate_payload, _gate_out = wf(["gate", "--task", task2, "--due", "before_execute", "--json"], {}, sid)
gate_findings = ((gate_payload or {}).get("facts") or {}).get("steps") or []
plan_step = next((item for item in gate_findings if item.get("id") == "task.plan-approved"), {})
rec("A15 未答 plan-q 不阻断开工（当前契约）",
    "WF_OK；记录进入 execute，未答 plan-q 只作事实",
    f"{(payload or {}).get('code')} status={record.get('status')} phase={record.get('phase')} "
    f"answered={still_answered} prd_has_plan_q={'plan-q-1' in prd_text} "
    f"gate={(gate_payload or {}).get('code')} plan_step={plan_step.get('status')}",
    (payload or {}).get("code") == "WF_OK"
    and record.get("status") == "in_progress" and record.get("phase") == "execute"
    and not still_answered and "plan-q-1" in prd_text
    and (gate_payload or {}).get("code") == "WF_OK"
    and plan_step.get("status") in ("completed", "satisfied"))
release(task2, gen2, sid)

clean()
# ---------------- T3 / A10：manual 与空验收的锚点绑定 ----------------
sid = "sess-M3"
task3, gen3, dir3, d3 = new_task("CP1 A10 锚点绑定", ["src/a10.txt"],
                                 [{"id": "m1", "invocation": {"kind": "manual", "criterion": "人工确认文件存在"},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "人判确认", "verification_ids": []}], sid)
approve(task3, d3, gen3, sid)
open(os.path.join(F, "src/a10.txt"), "w").write("a10\n")
start(task3, gen3, sid)
rc, payload, out = check(task3, gen3, sid, pass_notes(sid, task3))
rec("A10 无 Decision 的 manual", "WF_CHECK_FAILED", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_CHECK_FAILED")
wrong = decision_file(wfdrive.temp("cp1_a10_wrong.json"), [dec("m1", "approve", d3), dec("a1", "passed", d3)])
rc, payload, out = check(task3, gen3, sid, pass_notes(sid, task3), wrong)
rec("A10 choice 非枚举不得通过", "WF_CHECK_FAILED", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_CHECK_FAILED")
cd10 = content_digest(task3, gen3, sid)
right = decision_file(wfdrive.temp("cp1_a10_right.json"),
                      [dec("m1", "passed", d3, content_digest=cd10),
                       dec("a1", "passed", d3, content_digest=cd10)])
rc, payload, out = check(task3, gen3, sid, pass_notes(sid, task3), right)
ok = rc == 0
record = json.load(open(os.path.join(dir3, "task.json")))
cmds = record["check"]["commands"] if record.get("check") else []
acc = record["check"]["acceptance_results"] if record.get("check") else []
bound = bool(cmds and cmds[0].get("anchor", {}).get("check_anchor")) and \
        bool(acc and acc[0].get("anchor", {}).get("plan_version"))
rec("A10 显式 passed 通过", "pass", (payload or {}).get("code"), ok)
rec("A10 记录绑定锚点与 plan.version", "command/acceptance 均带锚点", f"bound={bound}", bound)
release(task3, gen3, sid)

clean()
# ---------------- T4 / A11：检查期间对象变化 ----------------
sid = "sess-M4"
task4, gen4, dir4, d4 = new_task("CP1 A11 扫描前后", ["src/a11.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv",
                                   "argv": ["/usr/bin/python3", "-c", "open('src/a11.txt','a').write('x')"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "文件可写", "verification_ids": ["v1"]}], sid)
approve(task4, d4, gen4, sid)
open(os.path.join(F, "src/a11.txt"), "w").write("a11\n")
start(task4, gen4, sid)
rc, payload, out = check(task4, gen4, sid, pass_notes(sid, task4))
rec("A11 检查期间对象变化", "WF_CHECK_STALE", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_CHECK_STALE")
release(task4, gen4, sid)

clean()
# ---------------- T5 / A12：finish 时点解析 ----------------
sid = "sess-M5"
task5, gen5, dir5, d5 = new_task("CP1 A12 finish 解析", ["src/a12.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
                                  {"id": "f1", "invocation": {"kind": "argv", "argv": ["/nonexistent/wf-tool"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "finish"}],
                                 [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], sid)
approve(task5, d5, gen5, sid)
open(os.path.join(F, "src/a12.txt"), "w").write("a12\n")
start(task5, gen5, sid)
rc, payload, out = check(task5, gen5, sid, pass_notes(sid, task5))
rec("A12 finish 必需项在 Check 即执行（R11）", "WF_CHECK_FAILED（命令不可执行）",
    (payload or {}).get("code"), (payload or {}).get("code") == "WF_CHECK_FAILED")
rec("A12 归档前不得以未执行项通过", "非 WF_OK",
    (payload or {}).get("code"), (payload or {}).get("code") != "WF_OK")
release(task5, gen5, sid)

clean()
# ---------------- T6 / A18：降级证据复核 ----------------
sid = "sess-M6"
task6, gen6, dir6, d6 = new_task("CP1 A18 降级复核", ["src/a18.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], sid)
rc, payload, out = approve(task6, d6, gen6, sid)
rec("A18 批准", "pass", (payload or {}).get("code"), rc == 0)
record = json.load(open(os.path.join(dir6, "task.json")))
record["plan"]["complexity_reasons"] = [{"downgrade": True, "reason": "缩范围"}]
json.dump(record, open(os.path.join(dir6, "task.json"), "w"), ensure_ascii=False)
open(os.path.join(F, "src/a18.txt"), "w").write("a18\n")
start(task6, gen6, sid)
check(task6, gen6, sid, pass_notes(sid, task6))
wf(["task-knowledge", "--task", task6, "--decision", "no-update", "--json"], {}, sid)
rc, payload, out = wf(["archive", "--task", task6, "--decision",
                       wfdrive.bind_archive_fixture(task6, decision_file(wfdrive.temp("cp1_a18_archive.json"), [dec(f"finish {task6}", "finish", d6),
                                                                   dec("src/a18.txt", "commit", d6)])),
                       "--json"], {}, sid)
rec("A18 降级缺证据阻断", "WF_SEMANTIC_DECISION", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_SEMANTIC_DECISION")
release(task6, gen6, sid)

clean()
# ---------------- T7 / A21：交接前置 ----------------
sid = "sess-M7"
task7, gen7, dir7, d7 = new_task("CP1 A21 交接前置", ["src/a21.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], sid)
approve(task7, d7, gen7, sid)
open(os.path.join(F, "src/a21.txt"), "w").write("a21\n")
start(task7, gen7, sid)
# A21 随会话交接协议退役。接续直接指定 --task，进度保存在任务记录中。

# ---------------- T8 / A22：收工判定 ----------------
rc, payload, out = wf(["stop", "--task", task7, "--decision",
                       decision_file(wfdrive.temp("cp1_a22_keep.json"), [dec("src/a21.txt,docs/other.txt", "keep", d7)]),
                       "--json"], {}, sid)
rec("A22 keep 含范围外路径", "WF_WORKSPACE_UNRESOLVED", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_WORKSPACE_UNRESOLVED")
release(task7, gen7, sid)

clean()
task7b, gen7b, dir7b, d7b = new_task("CP1 A22 commit 覆盖", ["src/a22.txt"],
                                    [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                    [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], "sess-M7b")
approve(task7b, d7b, gen7b, "sess-M7b")
open(os.path.join(F, "src/a22.txt"), "w").write("a22\n")
start(task7b, gen7b, "sess-M7b")
rc, payload, out = wf(["stop", "--task", task7b, "--decision",
                       decision_file(wfdrive.temp("cp1_a22_commit.json"), [dec("src/a22.txt,src/a22-extra.txt", "commit", d7b),
                                                                  dec("src/a22.txt", "commit", d7b)]),
                       "--json"], {}, "sess-M7b")
rec("A22 commit subject 含非本任务路径", "WF_WORKSPACE_UNRESOLVED", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_WORKSPACE_UNRESOLVED")
release(task7b, gen7b, "sess-M7b")

clean()
task7c, gen7c, dir7c, d7c = new_task("CP1 A22 transfer", ["src/a22b.txt"],
                                    [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                    [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], "sess-M7c")
approve(task7c, d7c, gen7c, "sess-M7c")
open(os.path.join(F, "src/a22b.txt"), "w").write("a22b\n")
start(task7c, gen7c, "sess-M7c")
rc, payload, out = wf(["stop", "--task", task7c, "--decision",
                       decision_file(wfdrive.temp("cp1_a22_transfer.json"), [dec("src/a22b.txt", "transfer", d7c)]),
                       "--json"], {}, "sess-M7c")
rec("A22 transfer 承接对象不存在", "WF_RECORD_INVALID", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_RECORD_INVALID")
release(task7c, gen7c, "sess-M7c")

# ---------------- T9 / A23：放弃预览与去向覆盖 ----------------
clean()
sid = "sess-M8"
task9, gen9, dir9, d9 = new_task("CP1 A23 放弃预览", ["src/a23.txt", "tests/a23.txt"],
                                 [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                   "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
                                 [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}], sid)
approve(task9, d9, gen9, sid)
open(os.path.join(F, "src/a23.txt"), "w").write("a23\n")
open(os.path.join(F, "tests/a23.txt"), "w").write("a23\n")
start(task9, gen9, sid)
# 当前契约：放弃决定必须结构化绑定 task；去向是带预览内容身份的
# `{preview_digest, contents, changes}` 对象（原样取自公开 `--draft`，只填 action/reason）
stop_dec = decision_file(wfdrive.temp("cp1_a23_stop.json"),
                         [dec(f"stop {task9}", "abandon", d9, task=task9)])
rc_draft, draft_payload, _draft_out = wf(["task-abandon", "--task", task9, "--draft", "--json"], {}, sid)
draft_facts = (draft_payload or {}).get("facts") or {}
disposition_draft = draft_facts.get("disposition_draft") or {}
draft_paths = sorted(item.get("object") for item in disposition_draft.get("changes") or []
                     if item.get("object"))
draft_ok = ((draft_payload or {}).get("code") == "WF_OK"
            and draft_paths == ["src/a23.txt", "tests/a23.txt"]
            and bool(disposition_draft.get("preview_digest"))
            and sorted(disposition_draft.get("contents") or {}) == ["src/a23.txt", "tests/a23.txt"])
rc, payload, out = wf(["task-abandon", "--task", task9, "--decision", stop_dec, "--json"],
                      {}, sid)
facts = (payload or {}).get("facts", {})
uncommitted = (facts.get("preview") or {}).get("uncommitted") or []
rec("A23 无 disposition 出预览（--draft 带预览身份）",
    "WF_SEMANTIC_DECISION 且 preview.uncommitted 覆盖两条路径；--draft 给出 preview_digest/contents/changes",
    f"draft={(draft_payload or {}).get('code')} paths={draft_paths} "
    f"contents={sorted(disposition_draft.get('contents') or {})} "
    f"{(payload or {}).get('code')} uncommitted={uncommitted}",
    draft_ok and (payload or {}).get("code") == "WF_SEMANTIC_DECISION"
    and sorted(uncommitted) == ["src/a23.txt", "tests/a23.txt"])


def abandon_disposition(keep, action="retain", reason="保留现状"):
    """按公开草稿的形状构造去向对象：身份字段原样保留，只改 action/reason。"""
    data = json.loads(json.dumps(disposition_draft))
    changes = [item for item in data.get("changes") or [] if item.get("object") in set(keep)]
    for item in changes:
        item["action"] = action
        item["reason"] = reason
    data["changes"] = changes
    return data


partial = abandon_disposition(["src/a23.txt"])
partial_path = wfdrive.temp("cp1_a23_partial.json")
json.dump(partial, open(partial_path, "w"), ensure_ascii=False)
rc, payload, out = wf(["task-abandon", "--task", task9, "--decision", stop_dec,
                       "--disposition", partial_path, "--json"], {}, sid)
uncovered = ((payload or {}).get("facts") or {}).get("uncovered") or []
rec("A23 去向未覆盖全部未提交路径", "WF_WORKSPACE_UNRESOLVED 且 uncovered 列出 tests/a23.txt",
    f"{(payload or {}).get('code')} uncovered={uncovered}",
    (payload or {}).get("code") == "WF_WORKSPACE_UNRESOLVED"
    and uncovered == ["tests/a23.txt"])
full = abandon_disposition(["src/a23.txt", "tests/a23.txt"])
full_path = wfdrive.temp("cp1_a23_full.json")
json.dump(full, open(full_path, "w"), ensure_ascii=False)
rc, payload, out = wf(["task-abandon", "--task", task9, "--decision", stop_dec,
                       "--disposition", full_path, "--json"], {}, sid)
facts = (payload or {}).get("facts", {})
rec("A23 覆盖全部后异常归档", "WF_OK 且 terminal=abnormal",
    f"{(payload or {}).get('code')} terminal={facts.get('terminal')}",
    rc == 0 and (payload or {}).get("code") == "WF_OK"
    and facts.get("terminal") == "abnormal")

json.dump(results, open(wfdrive.temp("cp1_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", len(results), "cases;", sum(1 for r in results if r["pass"]), "passed")
