#!/usr/bin/env python3
"""第三十一轮 R68：审查判定输入、repair 预览漂移与锁、基线批准与前像、续做分类。"""
import hashlib, json, os, re, subprocess, sys, tempfile
import wfdrive
sys.path.insert(0, wfdrive.LIB)

F = wfdrive.FIX
results = []

EXTERNAL_ACK = wfdrive.temp("wf_external_ack.json")
if not os.path.exists(EXTERNAL_ACK):
    json.dump([{"source": "human (test)", "at": "2026-11-04T00:00:00.000000Z",
                "subject": "external-changes", "object_digest": "sha256:" + "0" * 64,
                "choice": "已核对无影响", "reason": "夹具提交均为本任务改动"}],
              open(EXTERNAL_ACK, "w"), ensure_ascii=False)
AT = "2026-11-08T09:00:00.000000Z"
REPORT = ("<!-- wf-review-agent:v1 status=done -->\n"
          "<!-- wf-review-report:v1 -->\n```json\n{body}\n```\n")
NOTES = wfdrive.temp("r68_notes.json")


def notes(sid):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(NOTES,
                               {"standard": {"conclusion": "pass", "basis": "b"},
                                "requirement": {"conclusion": "pass", "basis": "b"}}, sid=sid)


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-N1"):
    return wfdrive.run(args, inputs=inputs, sid=sid, show=False)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest, "choice": choice,
            "reason": "R68"}



def clean():
    subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "cap", "--allow-empty"], cwd=F, capture_output=True)


def gen():
    return None


def proposal_digest(files):
    from wflib import records as _r

    return _r.plain_digest({"files": files})


def run_repair(mutator=None):
    """两段式：先预览取指纹，再带 --preview-digest 应用；可模拟确认窗口内的变化。"""
    base = [wfdrive.PYTHON, os.path.join(F, ".wf/bin/repair.py"), "--project", F]
    preview = subprocess.run(base, capture_output=True, text=True)
    token = re.search(r"预览指纹：([0-9a-f]{8})", preview.stdout)
    if mutator:
        mutator(os.path.join(F, ".wf/.runtime/maintenance.json"))
    rc = 1
    out = preview.stdout + preview.stderr
    if token:
        applied = subprocess.run(base + ["--apply", "--preview-digest", token.group(1)],
                                 capture_output=True, text=True)
        rc, out = applied.returncode, preview.stdout + applied.stdout + applied.stderr
    return token, rc, out


def reset_writer():
    """writer 退役后：只清理残留维护标记，让后续任务操作可开工。"""
    marker = os.path.join(F, ".wf/.runtime/maintenance.json")
    if os.path.exists(marker):
        os.remove(marker)


def make_marker():
    """模拟中断的维护动作，供 repair 清理。"""
    runtime = os.path.join(F, ".wf/.runtime")
    os.makedirs(runtime, exist_ok=True)
    json.dump({"operation": "op-r68", "kind": "install-repair", "status": "running"},
              open(os.path.join(runtime, "maintenance.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)


_BUILD_SEQ = [0]


def build_task(title, sid):
    reset_writer()
    clean()
    # 每个任务用唯一的交付子目录（2026-12-04）：暂停中的前序任务会把自己的批准面内
    # 新出现的脏文件认成保留 WIP，共用 `pkg/**` 会让后续任务的 task-start 被
    # `WF_WORKSPACE_UNRESOLVED` 挡掉（机制稿 §4.4 的 fail-closed 口径）。
    _BUILD_SEQ[0] += 1
    slug = f"r68-{_BUILD_SEQ[0]}"
    globals()["LAST_SLUG"] = slug
    rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", title,
                         "--template", f"{F}/.wf/templates/task", "--json"], None, sid)
    facts = (payload or {}).get("facts", {})
    if "directory" not in facts:
        raise SystemExit(f"build_task failed: {(payload or {}).get('code')} {facts}")
    task_id = facts.get("task_id")
    directory = os.path.join(F, facts["directory"])
    block = {"schema_version": 1, "touch_paths": [f"pkg/{slug}/**", ".wf/spec/**"],
             "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1", "invocation": {"kind": "argv",
                                                          "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
    prd = f"# {title}\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(directory, name), "w").write(f"# {name}\n\n内容。\n")
    _approve = dec(f"approve {task_id}", "approve", "sha256:" + hashlib.sha256(prd.encode()).hexdigest())
    _approve["plan"] = {"complexity": "complex"}
    json.dump([_approve], open(wfdrive.temp("r68_a.json"), "w"))
    wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("r68_a.json"), "--json"],
       {"complexity": "complex"}, sid)
    os.makedirs(os.path.join(F, "pkg", slug), exist_ok=True)
    open(os.path.join(F, "pkg", slug, "a.py"), "w").write(f"a\n{title}\n")
    wf(["task-start", "--task", task_id, "--json"], {}, sid)
    wf(["task-check", "--task", task_id, "--review-notes", notes(sid),
                    "--decision", EXTERNAL_ACK, "--json"], {}, sid)
    return task_id, directory, sid


def finish(task_id, sid):
    wf(["task-pause", "--task", task_id, "--reason", "R68 收尾", "--json"], {}, sid)


def write_report(staging, slot, task_id, check, anchor, **over):
    directory = staging
    os.makedirs(directory, exist_ok=True)
    body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": 1,
            "check-anchor": {"check_id": (check or {}).get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in ("range", "acceptance", "contract", "regression", "testability")},
            "findings": [], "verdict": "pass"}
    body.update(over)
    findings = []
    for item in body.get("findings") or []:
        item = dict(item)
        if item.get("severity") in ("blocker", "blocking", "critical", "high"):
            item["severity"] = "blocking"
            item.setdefault("assertion_ref", "a1")
            item.setdefault("evidence", "pkg/a.py:1")
        item.setdefault("statement", item.get("summary", "finding"))
        item.pop("summary", None)
        findings.append(item)
    body["findings"] = findings
    path = os.path.join(directory, f"review-{slot}.md")
    open(path, "w", encoding="utf-8").write(REPORT.format(body=json.dumps(body, ensure_ascii=False, indent=2)))
    return path


def scenario(title, sid, mutate=None):
    task_id, directory, sid = build_task(title, sid)
    request = {"readable_scope": {"business_code": ["pkg/**"], "spec": [],
                                  "prd": os.path.relpath(os.path.join(directory, "prd.md"), F),
                                  "artifacts": []},
               "exclusions": []}
    json.dump(request, open(wfdrive.temp("r68_launch.json"), "w"), ensure_ascii=False)
    # K6 第 3 类：外发以"确认入库"为准，请求里的 export_decision 只是声明
    json.dump([{"choice": "export", "task": task_id, "materials": ["diff", "requirement", "test_results"], "paths": ["pkg/**"], "quote": "人同意把材料外发给审查 CLI",
                "by": "human:test", "at": "2026-11-10T00:00:00.000000Z",
                "source": "user-declared"}],
              open(wfdrive.temp("r68_export.json"), "w"), ensure_ascii=False)
    wf(["authorize", "record", "--task", task_id, "--file", wfdrive.temp("r68_export.json"), "--json"],
       {}, sid)
    rc, payload, _ = wf(["review-launch", "--task", task_id, "--launch-request", wfdrive.temp("r68_launch.json"),
                         "--json"], {}, sid)
    if rc != 0:
        return f"launch failed {(payload or {}).get('code')}"
    import glob as _glob

    text = json.dumps(payload or {})
    review_root = os.path.join(tempfile.gettempdir(), "wf-review")
    found = re.search(r'"(' + re.escape(review_root) + r'/[^"]*/' + re.escape(task_id) + r'/round-1)"', text)
    if found:
        staging = found.group(1)
    else:
        candidates = _glob.glob(os.path.join(review_root, "*", task_id, "round-1"))
        staging = candidates[0] if candidates else os.path.join(review_root, "unknown",
                                                                task_id, "round-1")
    check = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8")).get("check") or {}
    anchor = (check.get("anchor") or {}).get("check_anchor")
    for slot in ("slot-a", "slot-b"):
        path = write_report(staging, slot, task_id, check, anchor, **((mutate or {}).get(slot, {})))
        from wflib import review as _review
        from wflib import records as _records

        class _Ctx:
            root = F

            def require_held(self, task=None):
                return {"id": "main"}, {"id": "main"}

            def rule_version(self):
                return (((_records.load_json(os.path.join(directory, "task.json")).get("check")
                          or {}).get("anchor") or {}).get("rule_version") or "")

        task_now = _records.load_json(os.path.join(directory, "task.json"))
        try:
            _review.import_report(_Ctx(), task_now, 1, None, path,
                                  _from_discovery=True, agent=slot)
        except _review.ReviewError as exc:
            print("   import failed:", slot, exc.code,
                  json.dumps(exc.facts, ensure_ascii=False)[:160])
    if mutate and mutate.get("__after__"):
        mutate["__after__"](task_id, sid)
    findings = []
    for slot in ("slot-a", "slot-b"):
        for item in (mutate or {}).get(slot, {}).get("findings") or []:
            findings.append(dict(item, slot=slot))
    main_path = wfdrive.write_main_review(wfdrive.temp("r68_main.json"), task_id,
                                          ["slot-a", "slot-b"], findings=findings)
    rc, payload, _ = wf(["review-decide", "--task", task_id, "--round", "1",
                         "--main-review", main_path, "--json"],
                        {}, sid)
    if os.environ.get("R68_DEBUG"):
        print("   decide:", (payload or {}).get("code"),
              json.dumps((payload or {}).get("facts"), ensure_ascii=False)[:300])
    finish(task_id, sid)
    return (payload or {}).get("code")


os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
clean()

# ---- 1. 审查判定输入 ----
rec("1 正常审查可 pass", "WF_OK", code := scenario("R68 审查正例", "sess-T1"), code == "WF_OK")


def rerun_check(task_id, sid):
    # 改写必须落在本任务批准面内（每个任务用自己的 pkg/<slug>/**），否则 check 会按
    # 越界拒绝、锚点不变，"导入后锚点失效"这条就测不到。
    open(os.path.join(F, "pkg", globals().get("LAST_SLUG", "r68-1"), "b.py"), "w").write("b\n")
    wf(["task-check", "--task", task_id, "--review-notes", notes(sid),
                    "--decision", EXTERNAL_ACK, "--json"], {}, sid)


code = scenario("R68 旧锚点", "sess-T2", {"__after__": rerun_check})
rec("2 导入后锚点失效 → 判定拒绝", "WF_REVIEW_INVALID", code, code == "WF_REVIEW_INVALID")
# Field variants 3–7 live in wf_review/test_report_variants.py.

# ---- 8. repair：确认等待窗口内写者变化 ----
def bump(path):
    data = json.load(open(path, encoding="utf-8"))
    data["operation"] = "op-r68-changed"
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


make_marker()
token, rc_ok, out_ok = run_repair()
rec("8 预览后无变化时可应用", "WF_OK", f"rc={rc_ok} token={'yes' if token else 'no'}",
    rc_ok == 0 and "WF_OK" in out_ok)
make_marker()
token2, rc_stale, out_stale = run_repair(bump)
rec("8b 等待窗口内维护标记变化 → 预览失效", "WF_PREVIEW_STALE",
    f"rc={rc_stale} tail={out_stale.strip().splitlines()[-1][:50] if out_stale.strip() else ''}",
    "WF_PREVIEW_STALE" in out_stale)

# ---- 9. 空锁文件不被认领 ----
lock_path = os.path.join(F, ".wf-lock")
if os.path.exists(lock_path):
    os.remove(lock_path)
open(lock_path, "w").close()
make_marker()
token3, rc_lock, out_lock = run_repair()
rec("9 空锁文件不被 repair 认领", "报锁问题",
    f"rc={rc_lock} tail={out_lock.strip().splitlines()[-1][:60] if out_lock.strip() else ''}",
    "lock" in out_lock.lower() or "wf-lock" in out_lock)
if os.path.exists(lock_path):
    os.remove(lock_path)

# ---- 10. 基线：批准语义与前像 ----
reset_writer()
task_id, directory, sid = build_task("R68 基线", "sess-U1")
os.makedirs(os.path.join(F, ".wf/spec/rules"), exist_ok=True)


def baseline(name, choice="approve", bind=True, before="__omit__", content=None):
    files = [{"path": ".wf/spec/rules/r68b.md", "content": content or wfdrive.spec_doc(f"# {name}\n")}]
    if before != "__omit__":
        files[0]["before"] = before
    body = {"files": files,
            "approval": {"source": "human", "at": AT, "subject": f"r68 {name}", "choice": choice,
                         "reason": "用例批准",
                         "object_digest": proposal_digest(files) if bind else "sha256:" + "0" * 64}}
    path = wfdrive.temp(f"r68_{name}.json")
    json.dump(body, open(path, "w"), ensure_ascii=False)
    return path


for label, kwargs, expect in (
    ("reject", {"choice": "reject"}, "WF_SEMANTIC_DECISION"),
    ("unbound", {"bind": False}, "WF_APPROVAL_MISSING"),
    ("nobefore", {}, "WF_RECORD_INVALID"),
):
    rc, payload, _ = wf(["baseline-apply", "--task", task_id, "--proposal", baseline(label, **kwargs),
                         "--json"], {}, sid)
    code = (payload or {}).get("code")
    if label == "reject":
        rec("10 拒绝决定不得执行基线写入", expect, code, code == expect)
    elif label == "unbound":
        rec("10b 批准未绑定本提案 → 拒绝", expect, code, code == expect)
    else:
        rec("10c 缺前像指纹 → 拒绝", expect, code, code == expect)
rc, payload, _ = wf(["baseline-apply", "--task", task_id, "--proposal", baseline("ok", before=None),
                     "--json"], {}, sid)
rec("10d 绑定批准 + 前像齐全 → 通过", "WF_OK", (payload or {}).get("code"), rc == 0)

# ---- 11. 部分成功后同提案重入续做 ----
locked = os.path.join(F, ".wf/spec/locked")
os.makedirs(locked, exist_ok=True)
blocked = os.path.join(locked, "r68d.md")
open(blocked, "w").write("# 占位\n")
deny = wfdrive.deny_writes(locked)  # 三探针等价契约（chmod 层/ro bind mount 按探针选择）
try:
    files = [{"path": ".wf/spec/rules/r68c.md", "content": wfdrive.spec_doc("# c\n"), "before": None},
             {"path": ".wf/spec/locked/r68d.md", "content": wfdrive.spec_doc("# d\n"),
              "before": "sha256:" + hashlib.sha256(open(blocked, "rb").read()).hexdigest()}]
    body = {"files": files,
            "approval": {"source": "human", "at": AT, "subject": "r68 resume", "choice": "approve",
                         "reason": "用例批准", "object_digest": proposal_digest(files)}}
    path = wfdrive.temp("r68_resume.json")
    json.dump(body, open(path, "w"), ensure_ascii=False)
    rc, payload, _ = wf(["baseline-apply", "--task", task_id, "--proposal", path, "--json"],
                        {}, sid)
    rec("11 部分写入失败给结构化退出", "WF_PERSISTENCE_FAILED", (payload or {}).get("code"),
        (payload or {}).get("code") == "WF_PERSISTENCE_FAILED")
finally:
    wfdrive.allow_writes(deny)
rc, payload, _ = wf(["baseline-apply", "--task", task_id, "--proposal", path, "--json"],
                    {}, sid)
facts = (payload or {}).get("facts") or {}
rec("11b 同提案重入续做（已写文件不挡）", "WF_OK 且 skipped 含已写文件",
    f"{(payload or {}).get('code')} skipped={facts.get('skipped')}",
    rc == 0 and facts.get("skipped") == [".wf/spec/rules/r68c.md"])
finish(task_id, sid)

json.dump(results, open(wfdrive.temp("r68_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
