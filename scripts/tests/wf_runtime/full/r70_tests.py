#!/usr/bin/env python3
"""第三十四轮 R70：卸载既有偏离与确认期变化之分、真实审查失败必须落盘。"""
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
AT = "2026-11-10T09:00:00.000000Z"
REPORT = ("<!-- wf-review-agent:v1 status=done -->\n"
          "<!-- wf-review-report:v1 -->\n```json\n{body}\n```\n")
NOTES = wfdrive.temp("r70_notes.json")


def notes(sid="sess-W1"):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(
        NOTES,
        {"standard": {"conclusion": "pass", "basis": "b"},
         "requirement": {"conclusion": "pass", "basis": "b"}})


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-W1"):
    return wfdrive.run(args, inputs=inputs, show=False)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest, "choice": choice,
            "reason": "R70"}


def gen():
    return None


# ---------- 1. 卸载：既有偏离不被误判，确认期变化才失效 ----------
def _release_source():
    """本次已核发行根：托管 runner 必须提供 WF_RELEASE_REPO（缺失即失败，无固定旧目录回退）。"""
    path = wfdrive.release_root()
    if not (os.path.exists(os.path.join(path, "wf-release.json"))
            and os.path.isdir(os.path.join(path, "wf-release"))):
        raise SystemExit(f"r70: WF_RELEASE_REPO 不是有效的发行目录：{path}")
    return path


def _install_ref():
    ref = os.environ.get("WF_INSTALL_REF")
    if not ref:
        raise SystemExit("r70: 缺少 WF_INSTALL_REF（托管 runner 必须下发本次发行引用）")
    return ref


def make_project(name):
    target = os.path.join(wfdrive.legacy_root(), f"r70-{name}")
    subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "fixture_scope.py"),
                    "reset", target], check=True)
    subprocess.run(["git", "init", "-q"], cwd=target, capture_output=True)
    release = _release_source()
    proc = subprocess.run([wfdrive.TOOL_PYTHON,
                           os.path.join(release, "install.py"),
                           "--target", target, "--release-ref", _install_ref(),
                           "--source", release,
                           "--confirm", ],
                          capture_output=True, text=True)
    if not os.path.exists(os.path.join(target, ".wf/bin/uninstall.py")):
        # 安装没落地时后面全是连锁失败：把安装输出带出来，别让它静默
        print(f"make_project({name}) 安装未落地 rc={proc.returncode}:",
              ((proc.stdout or "") + (proc.stderr or ""))[-300:].replace("\n", " | "))
    return target


def run_uninstall(target, mutator=None):
    def reply(text):
        match = re.search(r"预览指纹：([0-9a-f]{8})", text)
        return (match.group(1) if match else "0" * 8) + "\n"
    return wfdrive.run_pty(
        [wfdrive.PYTHON, os.path.join(target, ".wf/bin/uninstall.py"), "--project", target, "--apply"],
        [("请输入预览指纹确认", reply, mutator)])

def first_asset(target):
    """取一个**可卸载的发行资产**：优先 .wf/bin/wf.py，避免命中 .wf/install 的保留记录。"""
    preferred = os.path.join(target, ".wf/bin/wf.py")
    if os.path.isfile(preferred):
        return preferred
    for base, _dirs, files in os.walk(os.path.join(target, ".wf/bin")):
        for name in sorted(files):
            return os.path.join(base, name)
    return None


# ① 干净资产：卸载成功
clean_target = make_project("clean")
_identity_problems = wfdrive.install_identity_problems(clean_target)
rec("1 安装来源为本次发行", "installation.json 的 version/ref/commit 与本发行一致",
    f"problems={_identity_problems or 'none'}",
    not _identity_problems)
rc, out = run_uninstall(clean_target)
if rc != 0:
    print("① 卸载输出:", out[-400:].replace("\n", " | "))
rec("1 干净资产可卸载", "WF_OK", f"rc={rc}", rc == 0 and "WF_OK" in out)

# ② 预览前已有本地偏离、确认期间未变：应成功（保留偏离）
deviated = make_project("deviated")
asset = first_asset(deviated)
with open(asset, "a", encoding="utf-8") as handle:
    handle.write("\n本地偏离行\n")
rc, out = run_uninstall(deviated)
survived = os.path.exists(asset)
rec("1b 既有偏离不被误判为预览失效", "卸载成功且偏离文件保留",
    f"rc={rc} survived={survived}",
    rc == 0 and "WF_OK" in out and survived)

# ③ 确认期间才改动：应拒绝
drifted = make_project("drifted")
asset2 = first_asset(drifted)


def mutate():
    with open(asset2, "a", encoding="utf-8") as handle:
        handle.write("\n确认期新增\n")


rc, out = run_uninstall(drifted, mutate)
rec("1c 确认期间改动 → 预览失效且保留", "WF_PREVIEW_STALE 且文件仍在",
    f"rc={rc} survived={os.path.exists(asset2)}",
    "WF_PREVIEW_STALE" in out and os.path.exists(asset2))

# ---------- 2. 真实审查失败必须落盘 ----------
os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "R70 审查失败",
                     "--template", f"{F}/.wf/templates/task", "--json"], None, "sess-W1")
facts = (payload or {}).get("facts", {})
task_id = facts.get("task_id")
directory = os.path.join(F, facts["directory"])
block = {"schema_version": 1, "touch_paths": ["pkg/**"],
         "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
         "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
prd = f"# R70\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
for name in ("design.md", "implement.md"):
    open(os.path.join(directory, name), "w").write(f"# {name}\n\n内容。\n")
_approve = dec(f"approve {task_id}", "approve", "sha256:" + hashlib.sha256(prd.encode()).hexdigest())
_approve["plan"] = {"complexity": "complex"}
json.dump([_approve], open(wfdrive.temp("r70_a.json"), "w"))
wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("r70_a.json"), "--json"],
   {"complexity": "complex"}, "sess-W1")
open(os.path.join(F, "pkg/a.py"), "w").write("a\n")
wf(["task-start", "--task", task_id, "--json"], {}, "sess-W1")


def launch(round_no):
    request = {"readable_scope": {"business_code": ["pkg/**"], "spec": [],
                                  "prd": os.path.relpath(os.path.join(directory, "prd.md"), F),
                                  "artifacts": []},
               "exclusions": []}
    path = wfdrive.temp(f"r70_launch_{round_no}.json")
    json.dump(request, open(path, "w"), ensure_ascii=False)
    # K6 第 3 类：外发以"确认入库"为准（请求里的 export_decision 只是声明）
    export_path = wfdrive.temp(f"r70_export_{round_no}.json")
    json.dump([{"choice": "export", "task": task_id, "materials": ["diff", "requirement", "test_results"], "paths": ["pkg/**"], "quote": "人同意把材料外发给审查 CLI",
                "by": "human:test", "at": "2026-11-10T00:00:00.000000Z",
                "source": "user-declared"}],
              open(export_path, "w"), ensure_ascii=False)
    wf(["authorize", "record", "--task", task_id, "--file", export_path, "--json"],
       {}, "sess-W1")
    rc, payload, out = wf(["review-launch", "--task", task_id, "--launch-request", path, "--json"],
                          {}, "sess-W1")
    if rc != 0:
        print("   launch failed:", (payload or {}).get("code"),
              json.dumps((payload or {}).get("facts"), ensure_ascii=False)[:300])
    return rc, payload, out


def import_report(staging, slot, round_no, check, anchor, **over):
    body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": round_no,
            "check-anchor": {"check_id": (check or {}).get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in ("range", "acceptance", "contract", "regression", "testability")},
            "findings": [], "verdict": "pass"}
    body.update(over)
    directory_slot = staging
    os.makedirs(directory_slot, exist_ok=True)
    path = os.path.join(directory_slot, f"review-{slot}.md")
    open(path, "w", encoding="utf-8").write(REPORT.format(body=json.dumps(body, ensure_ascii=False, indent=2)))
    from wflib import review as wf_review
    from wflib import records as _records

    class _Ctx:
        root = F

        def require_held(self, task=None):
            return {"id": "main"}, {"id": "main"}

        def rule_version(self):
            return (((task_now.get("check") or {}).get("anchor") or {})
                    .get("rule_version") or "")

    task_now = _records.load_json(os.path.join(directory, "task.json"))
    try:
        wf_review.import_report(_Ctx(), task_now, round_no, None, path,
                                _from_discovery=True, agent=slot)
        return 0, {"code": "WF_OK"}, None
    except wf_review.ReviewError as exc:
        print("   import failed:", slot, exc.code, json.dumps(exc.facts, ensure_ascii=False)[:160])
        return 1, {"code": exc.code, "facts": exc.facts}, None


def current_anchor():
    check = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8")).get("check") or {}
    return check, (check.get("anchor") or {}).get("check_anchor")


wf(["task-check", "--task", task_id, "--review-notes", notes("sess-W1"),
                    "--decision", EXTERNAL_ACK, "--json"], {}, "sess-W1")
check, anchor = current_anchor()
rc, payload, _ = launch(1)
import glob as _glob

review_root = os.path.join(tempfile.gettempdir(), "wf-review")
found = _glob.glob(os.path.join(review_root, "*", task_id, "round-1"))
staging1 = found[0] if found else os.path.join(review_root, "unknown", task_id, "round-1")
for slot in ("slot-a", "slot-b"):
    import_report(staging1, slot, 1, check, anchor,
                  # v42 B1：blocking finding 必须落在具体轴上，否则"输入不成立"而非"判定 fail"
                  **({"findings": [{"id": "F1", "severity": "blocking", "axis": "acceptance",
                                    "assertion_ref": "a1", "statement": "真失败",
                                    "evidence": "pkg/a.py:1"}], "verdict": "fail"}
                     if slot == "slot-a" else {}))
# 当前协议：主会话 verdict 必须与未关闭 blocking 一致——复核里的 finding 要带 severity
# （blocking），helper 才会据此写 fail，而不是与 open blocking 矛盾的 pass。
main1 = wfdrive.write_main_review(wfdrive.temp("r70_main_1.json"), task_id, ["slot-a", "slot-b"],
                                  findings=[{"id": "F1", "slot": "slot-a",
                                             "severity": "blocking"}])
rc, payload, _ = wf(["review-decide", "--task", task_id, "--round", "1",
                     "--main-review", main1, "--json"],
                    {}, "sess-W1")
record = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
first = (record.get("reviews") or {}).get("result") or {}
rounds = (record.get("reviews") or {}).get("rounds") or []
round_verdicts = {int(item.get("round") or 0): item.get("verdict") for item in rounds if isinstance(item, dict)}
if (payload or {}).get("code") != "WF_OK":
    print("② decide 原文:", json.dumps(payload or {}, ensure_ascii=False)[:4000])
rec("2 首轮真失败被记录", "result.verdict=fail 且 rounds[1].verdict=fail",
    f"code={(payload or {}).get('code')} verdict={first.get('verdict')} rounds={round_verdicts}",
    first.get("verdict") == "fail" and round_verdicts.get(1) == "fail")

# 修复后次轮通过
open(os.path.join(F, "pkg/b.py"), "w").write("b\n")
wf(["task-check", "--task", task_id, "--review-notes", notes("sess-W1"),
                    "--decision", EXTERNAL_ACK, "--json"], {}, "sess-W1")
check, anchor = current_anchor()
rc, payload, _ = launch(2)
found = _glob.glob(os.path.join(review_root, "*", task_id, "round-2"))
staging2 = found[0] if found else os.path.join(review_root, "unknown", task_id, "round-2")
for slot in ("slot-a", "slot-b"):
    import_report(staging2, slot, 2, check, anchor)
main2 = wfdrive.write_main_review(wfdrive.temp("r70_main_2.json"), task_id, ["slot-a", "slot-b"],
                                  round_no=2)
# 次轮要真的 pass，必须把上一轮的 blocking 关掉（pass 判定的任务级校验；无 plan 时它永远开着）
close1 = wfdrive.temp("r70_close_1.json")
json.dump([{"finding_id": "F1", "decision": "resolved", "round": 1, "slot": "slot-a",
            "recheck_by": "zcode", "at": AT, "evidence_refs": ["v:v1"],
            "reason": "空指针已修"}], open(close1, "w"), ensure_ascii=False)
rc, payload, _ = wf(["review-decide", "--task", task_id, "--round", "2",
                     "--main-review", main2, "--plan", close1, "--json"],
                    {}, "sess-W1")
record = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
reviews = record.get("reviews") or {}
round_verdicts = {int(item.get("round") or 0): item.get("verdict")
                  for item in (reviews.get("rounds") or []) if isinstance(item, dict)}
from wflib import gates as wf_gates

triggers = [t["kind"] for t in wf_gates.retrospective_triggers(F, record)]
rec("2b 次轮通过仍保留历史失败", "rounds 保留 1=fail、2=pass；审查 fail 不单独触发复盘",
    f"verdict={(reviews.get('result') or {}).get('verdict')} rounds={round_verdicts} triggers={triggers}",
    (reviews.get("result") or {}).get("verdict") == "pass"
    and round_verdicts.get(1) == "fail" and round_verdicts.get(2) == "pass"
    and "review_fail" not in triggers)

json.dump(results, open(wfdrive.temp("r70_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
