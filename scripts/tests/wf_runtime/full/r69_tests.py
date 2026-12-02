#!/usr/bin/env python3
"""第三十三轮 R69：前像结构与整批预检、审查导入冲突、卸载内容重核。"""
import hashlib, json, os, pty, re, subprocess, sys, tempfile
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
AT = "2026-11-09T09:00:00.000000Z"
REPORT = ("<!-- wf-review-agent:v1 status=done -->\n"
          "<!-- wf-review-report:v1 -->\n```json\n{body}\n```\n")
NOTES = wfdrive.temp("r69_notes.json")


def notes(sid="sess-V1"):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(
        NOTES,
        {"standard": {"conclusion": "pass", "basis": "b"},
         "requirement": {"conclusion": "pass", "basis": "b"}},
        sid=sid)


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-V1"):
    return wfdrive.run(args, inputs=inputs, sid=sid, show=False)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest, "choice": choice,
            "reason": "R69"}



def external_ack():
    """把夹具的未归属提交逐条写进『已核对无影响』决定（逐条具名，不用整体别名）。"""
    oids = subprocess.run(["git", "rev-list", f"{BASE}..HEAD"], cwd=F,
                          capture_output=True, text=True).stdout.split()
    _rc, _status, _ = wf(["status", "--json"])
    plan_version = (((_status or {}).get("facts") or {}).get("task") or {}).get("plan_version")
    items = [{"source": "human (test)", "at": "2026-11-04T00:00:00.000000Z",
              "subject": f"外部提交 {oid} 已核对无影响",
              "plan_version": plan_version,
              "object_digest": "sha256:" + "0" * 64,
              "choice": "已核对无影响", "reason": "夹具提交均为本任务改动"} for oid in oids]
    json.dump(items, open(EXTERNAL_ACK, "w"), ensure_ascii=False)
    return EXTERNAL_ACK


def clean():
    subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "cap", "--allow-empty"], cwd=F, capture_output=True)


def gen():
    return json.load(open(os.path.join(F, ".wf/writer.json"), encoding="utf-8")).get("generation")


def proposal_digest(files):
    from wflib import records as _r

    return _r.plain_digest({"files": files})


os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
clean()
rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "R69 前像",
                     "--template", f"{F}/.wf/templates/task", "--json"], None, "sess-V1")
facts = (payload or {}).get("facts", {})
task_id, genv = facts.get("task_id"), facts.get("generation")
BASE = subprocess.run(["git", "rev-parse", "HEAD"], cwd=F, capture_output=True, text=True).stdout.strip()
directory = os.path.join(F, facts["directory"])
block = {"schema_version": 1, "touch_paths": ["pkg/**", ".wf/spec/**"],
         "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
         "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
prd = f"# R69\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
for name in ("design.md", "implement.md"):
    open(os.path.join(directory, name), "w").write(f"# {name}\n\n内容。\n")
_approve = dec(f"approve {task_id}", "approve", "sha256:" + hashlib.sha256(prd.encode()).hexdigest())
# 分级是人的决定内容（机制稿 §2.3：请求 inputs 只作提议；0.0.2 起复杂分级缺决定即拒）
_approve["plan"] = {"complexity": "complex"}
json.dump([_approve], open(wfdrive.temp("r69_a.json"), "w"))
wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("r69_a.json"), "--json"],
   {"generation": genv, "complexity": "complex"}, "sess-V1")
open(os.path.join(F, "pkg/a.py"), "w").write("a\n")
wf(["task-start", "--task", task_id, "--json"], {"generation": gen()}, "sess-V1")
clean()
os.makedirs(os.path.join(F, ".wf/spec/rules"), exist_ok=True)


def apply(name, files):
    body = {"files": files,
            "approval": {"source": "human", "at": AT, "subject": f"r69 {name}", "choice": "approve",
                         "object_digest": proposal_digest(files)}}
    path = wfdrive.temp(f"r69_{name}.json")
    json.dump(body, open(path, "w"), ensure_ascii=False)
    return wf(["baseline-apply", "--task", task_id, "--proposal", path, "--json"], {"generation": gen()}, "sess-V1")


# ---- 1. before: {} 不构成约束 ----
rc, payload, _ = apply("emptybefore", [{"path": ".wf/spec/rules/a.md", "content": wfdrive.spec_doc("# a\n"), "before": {}}])
rec("1 空对象前像被拒", "WF_SEMANTIC_DECISION", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_SEMANTIC_DECISION")
rc, payload, _ = apply("existsfalse", [{"path": ".wf/spec/rules/b.md", "content": wfdrive.spec_doc("# b\n"),
                                        "before": {"exists": False}}])
rec("1b exists=false 前像可用", "WF_OK", (payload or {}).get("code"), rc == 0)

# ---- 2. 整批预检：后一件冲突时前一件不得已写 ----
open(os.path.join(F, ".wf/spec/rules/c.md"), "w").write(wfdrive.spec_doc("# 外来改动\n"))
files = [{"path": ".wf/spec/rules/d.md", "content": wfdrive.spec_doc("# d\n"), "before": None},
         {"path": ".wf/spec/rules/c.md", "content": wfdrive.spec_doc("# c\n"), "before": "sha256:" + "9" * 64}]
rc, payload, _ = apply("batchconflict", files)
conflicts = ((payload or {}).get("facts") or {}).get("conflicts")
rec("2 整批冲突在写入前拦下", "WF_WORKSPACE_UNRESOLVED 且列冲突",
    f"{(payload or {}).get('code')} conflicts={bool(conflicts)}",
    (payload or {}).get("code") == "WF_WORKSPACE_UNRESOLVED" and conflicts)
rec("2b 前一件未产生写入", "d.md 不存在", os.path.exists(os.path.join(F, ".wf/spec/rules/d.md")),
    not os.path.exists(os.path.join(F, ".wf/spec/rules/d.md")))

# ---- 3. 审查导入冲突与门禁引用 ----
external_ack()
rc, payload, _ = wf(["task-check", "--task", task_id, "--review-notes", notes("sess-V1"),
                    "--decision", EXTERNAL_ACK, "--json"],
                    {"generation": gen()}, "sess-V1")
check = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8")).get("check") or {}
anchor = (check.get("anchor") or {}).get("check_anchor")


def launch():
    request = {"implementation_clis": ["dsh"],
               "slots": [{"slot": "slot-a", "reviewer_cli": "codex"},
                         {"slot": "slot-b", "reviewer_cli": "pi"}],
               "export_decision": dec("export", "approve"), "submitted_scope": {"diff": "git diff", "requirement": ["prd"], "test_results": ["v1"]},
               "readable_scope": {"paths": ["pkg/**"]}, "exclusions": []}
    json.dump(request, open(wfdrive.temp("r69_launch.json"), "w"), ensure_ascii=False)
    # K6 第 3 类：外发以"确认入库"为准，请求里的 export_decision 只是声明
    json.dump([{"choice": "export", "task": task_id, "materials": ["diff", "requirement", "test_results"], "paths": ["pkg/**"], "quote": "人同意把材料外发给审查 CLI",
                "by": "human:test", "at": "2026-11-10T00:00:00.000000Z",
                "source": "user-declared"}],
              open(wfdrive.temp("r69_export.json"), "w"), ensure_ascii=False)
    wf(["authorize", "record", "--task", task_id, "--file", wfdrive.temp("r69_export.json"), "--json"],
       {"generation": gen()}, "sess-V1")
    return wf(["review-launch", "--task", task_id, "--launch-request", wfdrive.temp("r69_launch.json"), "--json"],
              {"generation": gen()}, "sess-V1")


def report_body(slot, **over):
    body = {"protocol": "wf-review-v1", "task-id": task_id, "round": 1, "reviewer-id": slot,
            "source-cli": {"slot-a": "codex", "slot-b": "pi"}[slot], "review-time": AT, "review-focus": "x",
            "check-anchor": {"check_id": check.get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"], "excluded-scope": ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"], "scope-exceptions": [],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in ("range", "acceptance", "contract", "regression", "testability")},
            "findings": [], "verdict": "pass"}
    body.update(over)
    return REPORT.format(body=json.dumps(body, ensure_ascii=False, indent=2))


rc, payload, _ = launch()
import glob

review_root = os.path.join(tempfile.gettempdir(), "wf-review")
found = re.search(r'"(' + re.escape(review_root) + r'/[^"]*/' + re.escape(task_id) + r'/round-1)"', json.dumps(payload or {}))
if not found:
    _cand = glob.glob(os.path.join(review_root, "*", task_id, "round-1"))
    if not _cand:
        print("r69 launch 原文:", json.dumps(payload or {}, ensure_ascii=False)[:400])
        raise SystemExit("r69: review-launch 未产出暂存目录（先看上一行原文）")
    staging = _cand[0]
else:
    staging = found.group(1)
for slot in ("slot-a", "slot-b"):
    os.makedirs(os.path.join(staging, slot), exist_ok=True)
    open(os.path.join(staging, slot, "report.md"), "w", encoding="utf-8").write(report_body(slot))
    wf(["review-import", "--task", task_id, "--round", "1", "--slot", slot,
        "--report", os.path.join(staging, slot, "report.md"), "--json"], {"generation": gen()}, "sess-V1")
main_path = wfdrive.write_main_review(wfdrive.temp("r69_main.json"), task_id, ["slot-a", "slot-b"])
rc, payload, _ = wf(["review-decide", "--task", task_id, "--round", "1",
                     "--main-review", main_path, "--json"],
                    {"generation": gen()}, "sess-V1")
rec("3 准备：审查 pass", "WF_OK", (payload or {}).get("code"), rc == 0)

open(os.path.join(staging, "slot-a", "report.md"), "w", encoding="utf-8").write(
    report_body("slot-a", findings=[{"id": "F9", "severity": "blocker", "summary": "新问题"}]))
rc, payload, _ = wf(["review-import", "--task", task_id, "--round", "1", "--slot", "slot-a",
                     "--report", os.path.join(staging, "slot-a", "report.md"), "--json"],
                    {"generation": gen()}, "sess-V1")
rec("3b 同槽位不同摘要 → 导入冲突", "WF_REVIEW_INVALID", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_REVIEW_INVALID")
from wflib import gates as wf_gates, cli as wf_cli
json.dump(wfdrive.envelope({"generation": gen()}, "sess-V1"), open(wfdrive.temp("r69_env.json"), "w"), ensure_ascii=False)
ctx = wf_cli.Context(F, ["--envelope", wfdrive.temp("r69_env.json")])
record_now = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
satisfied, code, facts = wf_gates.verify_step(ctx, record_now, "task.review-passed")
rec("3c 旧 pass 引用的就是当前导入 → 门禁通过", "满足", f"{satisfied} {code}", satisfied is True)

# 让旧结论引用的摘要与当前导入不一致（模拟被替换）
record_path = os.path.join(directory, "task.json")
record = json.load(open(record_path, encoding="utf-8"))
record["reviews"]["result"]["imported"][0]["report_digest"] = "sha256:" + "0" * 64
json.dump(record, open(record_path, "w", encoding="utf-8"), ensure_ascii=False)
record_now = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
satisfied, code, facts = wf_gates.verify_step(ctx, record_now, "task.review-passed")
rec("3d 结论引用的报告已变 → 门禁不通过", "WF_REVIEW_INVALID",
    f"{satisfied} {code}", satisfied is False and code == "WF_REVIEW_INVALID")

json.dump(results, open(wfdrive.temp("r69_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))

# ---- 4. 卸载：确认期间内容变化必须使预览失效 ----
UN = os.path.join(wfdrive.legacy_root(), "r69-uninstall")
subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "fixture_scope.py"),
                "reset", UN], check=True)
subprocess.run(["git", "init", "-q"], cwd=UN, capture_output=True)
_release = wfdrive.release_root()
_install_ref = os.environ.get("WF_INSTALL_REF")
if not _install_ref:
    raise SystemExit("r69: 缺少 WF_INSTALL_REF（托管 runner 必须下发本次发行引用）")
_install = subprocess.run([wfdrive.TOOL_PYTHON,
                           os.path.join(_release, "install.py"),
                           "--target", UN, "--release-ref", _install_ref,
                           "--source", _release,
                           "--confirm", ],
                          capture_output=True, text=True)
_identity_problems = wfdrive.install_identity_problems(UN)
rec("4 安装来源为本次发行", "installation.json 的 version/ref/commit 与本发行一致",
    f"rc={_install.returncode} problems={_identity_problems or 'none'}",
    _install.returncode == 0 and not _identity_problems)


def run_uninstall(mutator=None):
    # 2026-11-30 盲审 r4-7-6：repair/uninstall 的确认令牌要求真实终端；用 PTY 提供 stdin/stdout。
    master, slave = pty.openpty()
    proc = subprocess.Popen([wfdrive.PYTHON, os.path.join(UN, ".wf/bin/uninstall.py"),
                             "--project", UN, "--apply"],
                            stdin=slave, stdout=slave, stderr=slave, close_fds=True)
    os.close(slave)
    chunks = []
    while b"\xe8\xaf\xb7\xe8\xbe\x93\xe5\x85\xa5\xe9\xa2\x84\xe8\xa7\x88\xe6\x8c\x87\xe7\xba\xb9\xe7\xa1\xae\xe8\xae\xa4" not in b"".join(chunks):
        try:
            char = os.read(master, 1)
        except OSError:
            break
        if not char:
            break
        chunks.append(char)
    buffer = b"".join(chunks).decode("utf-8", "replace")
    token = re.search(r"预览指纹：([0-9a-f]{8})", buffer)
    if mutator:
        mutator()
    os.write(master, ((token.group(1) if token else "0" * 8) + "\n").encode())
    rest = b""
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        rest += chunk
    proc.wait(timeout=120)
    os.close(master)
    return token, proc.returncode, buffer + rest.decode("utf-8", "replace")


target = os.path.join(UN, ".wf/templates/spec/index.md")
if not os.path.exists(target):
    target = None
    for base, _dirs, files in os.walk(os.path.join(UN, ".wf")):
        for name in files:
            if name == "index.md":
                target = os.path.join(base, name)
                break
        if target:
            break


def edit_asset():
    with open(target, "a", encoding="utf-8") as handle:
        handle.write("\n本地新增一行\n")


token, rc_u, out_u = run_uninstall(edit_asset)
survived = os.path.exists(target)
rec("4 确认期间资产被改 → 预览失效且不删除", "WF_PREVIEW_STALE 且文件仍在",
    f"rc={rc_u} survived={survived}",
    "WF_PREVIEW_STALE" in out_u and survived)

json.dump(results, open(wfdrive.temp("r69_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
