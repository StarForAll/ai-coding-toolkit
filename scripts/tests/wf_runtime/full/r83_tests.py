#!/usr/bin/env python3
"""第四十八轮 R83：第五轮独立复审（A1/A2/A3/A5、B1/B2/B3）+ 其他 agent（1/2/3）的定点用例。"""
import contextlib, hashlib, io, json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wfdrive
sys.path.insert(0, wfdrive.LIB)
# 候选模式断言已安装发行器的行为；dev 模式保留作者 payload（作者侧覆盖）。
if wfdrive.deploy_mode() == "candidate":
    sys.path.insert(0, wfdrive.release_root())
else:
    sys.path.insert(0, wfdrive.REPO + "/docs/workflows/wf/payload")
from wflib import session as wf_session, spec as wf_spec, tasks as wf_tasks
import install as wf_install

F = wfdrive.FIX
results = []
AT = "2026-11-04T15:30:00.000000Z"


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def digest(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def rule_text(body):
    return ('---\nschema_version: 1\npaths: ["src/calc.py"]\nstatus: "active"\n'
            'verified_at: "2026-12-13"\nauthor: "ai"\ncounterexample: "x"\n'
            'check: "true"\n---\n\n# ' + body + '\n')


def plan_for(root, change):
    before_images = wf_spec.capture_before_images(root, [change])
    wf_spec.validate_changes(root, [change], resume=False, before_images=before_images)
    plan = wf_spec.build_change_plan(root, [change], before_images)
    return before_images, plan


def resume_apply(root, change, before_images, plan):
    wf_spec.validate_changes(
        root, [change], resume=True, before_images=before_images,
        expected_after_by_change=plan["expected_after_by_change"])
    return wf_spec.apply_change_plan(root, [change], plan)


# ---- A1：不自造 choice 词表 ----
decision = {"source": "human", "at": AT, "subject": "x", "choice": "已解除", "reason": "合并规范"}
rec("A1 任意非空 choice 只做结构核验", "放行",
    wf_spec._require_release_decision({"decision": decision}, "t", "p"),
    wf_spec._require_release_decision({"decision": decision}, "t", "p") is None)
try:
    wf_spec._require_release_decision({"decision": {"choice": "解除", "reason": ""}}, "t", "p")
    raised = None
except Exception as exc:  # noqa: BLE001
    raised = getattr(exc, "code", None)
rec("A1b 无理由仍被拒", "WF_RECORD_INVALID", raised, raised == "WF_RECORD_INVALID")

# ---- A2：平台判定已退役（2026-12-12） ----
rec("A2 check_platforms 已删除", "无该函数",
    hasattr(wf_session, "check_platforms"), not hasattr(wf_session, "check_platforms"))
rec("A2d 能力证据常量已删除", "无 SUPPORTED_TRANSPORTS/OBSERVATION_KINDS",
    hasattr(wf_session, "SUPPORTED_TRANSPORTS"),
    not hasattr(wf_session, "SUPPORTED_TRANSPORTS") and not hasattr(wf_session, "OBSERVATION_KINDS"))
rec("A2e 安装器不再写 session_profile", "无 session_profile",
    "session_profile" in open(wf_install.__file__, encoding="utf-8").read(),
    "session_profile" not in open(wf_install.__file__, encoding="utf-8").read())

# ---- A5：delete / disable / rename 的续做三态 ----
root = tempfile.mkdtemp()
os.makedirs(os.path.join(root, ".wf/spec"), exist_ok=True)
target_rel = ".wf/spec/x.md"


def write(text):
    open(os.path.join(root, target_rel), "w").write(text)


def read():
    return open(os.path.join(root, target_rel)).read()


# delete：外部恢复成新内容 → 冲突
write("original\n")
before = digest("original\n")
change_delete = {"operation": "delete", "old_paths": [target_rel], "new_paths": [],
                 "before_digests": [before], "reference_dispositions": []}
before_delete_image, delete_plan = plan_for(root, change_delete)
write("restored by someone\n")
try:
    resume_apply(root, change_delete, before_delete_image, delete_plan)
    raised = None
except Exception as exc:  # noqa: BLE001
    raised = getattr(exc, "code", None)
rec("A5 delete 续做遇外部改动被拒", "WF_SEMANTIC_DECISION", raised, raised == "WF_SEMANTIC_DECISION")
rec("A5b 冲突时保留现场", "内容仍在", read(), read() == "restored by someone\n")
write("original\n")
resume_apply(root, change_delete, before_delete_image, delete_plan)
rec("A5c 符合前像才删除", "文件不存在", os.path.exists(os.path.join(root, target_rel)),
    not os.path.exists(os.path.join(root, target_rel)))
_absent_before = os.path.exists(os.path.join(root, target_rel))
resume_apply(root, change_delete, before_delete_image, delete_plan)
# 幂等必须核后置状态：文件仍不存在（不是"没抛异常"就算过，第二十三轮复审 N23-3）
rec("A5d 已删除再次续做保持删除态", "文件仍不存在",
    f"before={_absent_before} after={os.path.exists(os.path.join(root, target_rel))}",
    not _absent_before and not os.path.exists(os.path.join(root, target_rel)))

# disable：外部改动 frontmatter → 冲突
write(rule_text("x"))
before_disable = digest(read())
change_disable = {"operation": "disable", "old_paths": [target_rel], "new_paths": [],
                  "before_digests": [before_disable], "reference_dispositions": []}
disable_body_original = read()
before_disable_image, disable_plan = plan_for(root, change_disable)
write(rule_text("x").replace('author: "ai"', 'author: "someone-else"'))
try:
    resume_apply(root, change_disable, before_disable_image, disable_plan)
    raised2 = None
except Exception as exc:  # noqa: BLE001
    raised2 = getattr(exc, "code", None)
rec("A5e disable 续做遇外部改动被拒", "WF_SEMANTIC_DECISION", raised2, raised2 == "WF_SEMANTIC_DECISION")

# rename：源被改 → 冲突
write("source content\n")
before_rename = digest("source content\n")
change_rename = {"operation": "rename", "old_paths": [target_rel], "new_paths": [".wf/spec/y.md"],
                 "before_digests": [before_rename], "reference_dispositions": []}
before_rename_image, rename_plan = plan_for(root, change_rename)
write("changed by someone\n")
try:
    resume_apply(root, change_rename, before_rename_image, rename_plan)
    raised3 = None
except Exception as exc:  # noqa: BLE001
    raised3 = getattr(exc, "code", None)
rec("A5f rename 续做遇外部改动被拒", "WF_SEMANTIC_DECISION", raised3, raised3 == "WF_SEMANTIC_DECISION")

# ---- 其他 agent 3：正文已是后像时仍要补索引 ----
write(rule_text("original"))
before_update = digest(read())
modify_content = rule_text("mine")
change_modify = {"operation": "update", "old_paths": [], "new_paths": [target_rel],
                 "content": modify_content, "before_digests": [before_update]}
before_modify_image, modify_plan = plan_for(root, change_modify)
write(modify_content)  # 模拟"正文写入成功、索引同步失败"后的中断态
index_path = os.path.join(root, ".wf/spec/index.md")
open(index_path, "w").write("# spec 索引\n\n## 规则\n")
resume_apply(root, change_modify, before_modify_image, modify_plan)
index_text = open(index_path).read()
rec("A3-agent 跳过正文时补索引", "索引含该文件", "x.md" in index_text, "x.md" in index_text)

# ---- B1：外层 decision 不静默跳过 ----
_b1_root = tempfile.mkdtemp()
os.makedirs(os.path.join(_b1_root, ".wf/spec"), exist_ok=True)
open(os.path.join(_b1_root, ".wf/spec/z.md"), "w").write("z\n")
try:
    wf_spec.validate_changes(_b1_root, [{
        "operation": "delete", "old_paths": [".wf/spec/z.md"], "new_paths": [],
        "before_digests": [digest("z\n")],
        "reference_dispositions": [{"task_id": "t", "path": ".wf/spec/z.md",
                                    "decision": decision}]}])
    raised4 = None
except Exception as exc:  # noqa: BLE001
    raised4 = getattr(exc, "code", None)
rec("B1 外层 decision 被可见拒绝", "WF_RECORD_INVALID", raised4, raised4 == "WF_RECORD_INVALID")

# ---- B2：task-new 中断恢复（意图已迁到会话侧车） ----
# 写者父动作不再承载创建意图；同会话重入按侧车意图续做由 r84 的 bind 恢复用例覆盖。

# ---- B3：报告缺失/不可读给结构化拒绝 ----
src = open(__import__("wflib.review", fromlist=["x"]).__file__, encoding="utf-8").read()
rec("B3 decide 对缺失 report_path 有出口", "含 imported entry lacks report_path",
    "imported entry lacks report_path" in src, "imported entry lacks report_path" in src)
rec("B3b decide 对不可读报告有出口", "含 report file unreadable",
    "report file unreadable" in src, "report file unreadable" in src)

# ---- B2（2026-11-05）：安装期分支来源核对（当前分支缺失、其他分支存在） ----
branch_repo = tempfile.mkdtemp(prefix="r83-branch-")
subprocess.run(["git", "init", "-q"], cwd=branch_repo, check=False)
subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=branch_repo, check=False)
subprocess.run(["git", "config", "user.name", "t"], cwd=branch_repo, check=False)
open(os.path.join(branch_repo, "README.md"), "w").write("base\n")
subprocess.run(["git", "add", "README.md"], cwd=branch_repo, check=False)
subprocess.run(["git", "commit", "-qm", "base"], cwd=branch_repo, check=False)
default_branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=branch_repo,
                                capture_output=True, text=True).stdout.strip()
subprocess.run(["git", "checkout", "-qb", "side"], cwd=branch_repo, check=False)
os.makedirs(os.path.join(branch_repo, ".agents/skills/wf-start"), exist_ok=True)
open(os.path.join(branch_repo, ".agents/skills/wf-start/SKILL.md"), "w").write("side\n")
subprocess.run(["git", "add", "."], cwd=branch_repo, check=False)
subprocess.run(["git", "commit", "-qm", "side"], cwd=branch_repo, check=False)
subprocess.run(["git", "checkout", "-q", default_branch], cwd=branch_repo, check=False)
current_branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=branch_repo,
                                capture_output=True, text=True).stdout.strip()
rec("B2 前置：回到默认分支且该文件不在工作树", f"HEAD={default_branch} 且文件缺失",
    f"HEAD={current_branch} exists={os.path.exists(os.path.join(branch_repo, '.agents/skills/wf-start/SKILL.md'))}",
    current_branch == default_branch
    and not os.path.exists(os.path.join(branch_repo, ".agents/skills/wf-start/SKILL.md")))

findings = wf_install.branch_source_findings(branch_repo, [".agents/skills/wf-start/SKILL.md"])
rec("B2 其他分支存在而同分支缺失 → 报分支来源",
    "发现 1 条并给出分支名",
    json.dumps(findings, ensure_ascii=False),
    len(findings) == 1 and findings[0].get("branch") == "side")

rec("B2 工作树已存在 → 不算发现", "空列表",
    wf_install.branch_source_findings(branch_repo, ["README.md"]),
    wf_install.branch_source_findings(branch_repo, ["README.md"]) == [])
rec("B2 任何分支都没有 → 不算发现", "空列表",
    wf_install.branch_source_findings(branch_repo, [".agents/skills/absent/SKILL.md"]),
    wf_install.branch_source_findings(branch_repo, [".agents/skills/absent/SKILL.md"]) == [])
shutil.rmtree(branch_repo, ignore_errors=True)

# ---- A1/A2（2026-11-05 第二轮复审 → 2026-11-23 改写）：重复安装的补齐/核对语义 ----
# 旧的 `add_platforms`（已删）负责"追加平台"；安装改为面向全部平台后，同一条命令的
# 重复执行落到 `verify_installed`：缺的补、改过的不覆盖、什么都没缺就只读核对。

import argparse as _argparse


_RULES_DIGEST = "sha256:" + "a" * 64
_MANIFEST = {"version": "0.1.7",
             "compatibility": {"rules_digest": _RULES_DIGEST},
             "gitignore_managed": {"begin_marker": "# wf-managed-v1",
                                   "end_marker": "# wf-managed-end",
                                   "lines": ["/.wf-lock"]},
             "assets": [{"target_class": "skill_root",
                         "target_relative": "wf-start/SKILL.md",
                         "source_path": "wf-release/skills/wf-start/SKILL.md",
                         "digest": "sha256:placeholder", "executable": False}]}


def _mk_platform_env(name):
    base = tempfile.mkdtemp(prefix=f"r83-{name}-")
    target = os.path.join(base, "proj")
    source = os.path.join(base, "rel")
    root = os.path.join(target, ".agents/skills")
    os.makedirs(os.path.join(source, "skills/wf-start"), exist_ok=True)
    os.makedirs(os.path.join(target, ".wf/install"), exist_ok=True)
    os.makedirs(os.path.join(source, "wf-release/skills/wf-start"), exist_ok=True)
    open(os.path.join(source, "wf-release/skills/wf-start/SKILL.md"), "w").write("v1\n")
    import hashlib
    digest = "sha256:" + hashlib.sha256(b"v1\n").hexdigest()
    manifest = json.loads(json.dumps(_MANIFEST))
    manifest["assets"][0]["digest"] = digest
    json.dump(manifest, open(os.path.join(source, "wf-release.json"), "w"), ensure_ascii=False)
    installation = {"schema_version": 1, "release_ref": "refs/tags/wf-v0.1.7", "source_commit": "c0",
                    "version": "0.1.7", "rules_digest": _RULES_DIGEST,
                    "platforms": ["dsh"], "roots": [".agents/skills"], "assets": [],
                    "decisions": [], "installed_at": "2026-11-05T00:00:00.000000Z", "tool": "install.py"}
    json.dump(installation, open(os.path.join(target, ".wf/install/installation.json"), "w"),
              ensure_ascii=False, indent=2)
    args = _argparse.Namespace(target=target, source=source, confirm=True, json=True)
    return base, target, root, args


def _run_verify(args):
    """调用 verify_installed 并返回 (rc, JSON 载荷或 None)。

    合成夹具：发行侧校验（tag/资产/工作树/分支/线索/自检）与本用例关注点无关，
    只在这些调用期间按单测同口径屏蔽，不污染前面的 B2 分支来源用例。
    """
    import install as _install
    saved = {name: getattr(_install, name) for name in
             ("verify_assets", "resolve_tag", "_worktree_clean", "branch_source_findings",
              "trellis_clues", "self_check")}
    _install.verify_assets = lambda *a, **k: []
    _install.resolve_tag = lambda *a, **k: "c0"
    _install._worktree_clean = lambda *a, **k: (True, [])
    _install.branch_source_findings = lambda *a, **k: []
    _install.trellis_clues = lambda *a, **k: []
    _install.self_check = lambda *a, **k: []
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            rc = _install.main(["--target", args.target, "--release-ref", "refs/tags/wf-v0.1.7",
                                "--source", args.source, "--confirm", "--json"])
    finally:
        for name, value in saved.items():
            setattr(_install, name, value)
    payload = None
    for line in reversed(buffer.getvalue().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
            except ValueError:
                payload = None
            break
    return rc, payload


import install as wf_install

base, target, root, args = _mk_platform_env("repair")
_rc = [_run_verify(args)][0][0]
inst = json.load(open(os.path.join(target, ".wf/install/installation.json"), encoding="utf-8"))
_journal = [line for line in open(os.path.join(target, ".wf/install/maintenance.jsonl"),
                                  encoding="utf-8").read().splitlines() if line.strip()]
receipt = json.loads(_journal[-1])
changes = receipt.get("changes") or []
rec("A1 重复安装补齐缺失落点并登记资产", "assets 含两个平台根的同名技能",
    json.dumps(inst.get("assets"), ensure_ascii=False)[:160],
    len(inst.get("assets") or []) == 2
    and sorted(a.get("root_ref") for a in inst.get("assets") or []) ==
    sorted([os.path.join(target, ".agents/skills"), os.path.join(target, ".claude/skills")]))
rec("A1 回执路径为项目相对", "changes 含 .agents/skills/... 与 .claude/skills/...",
    [item.get("path") for item in changes],
    {item.get("path") for item in changes} >= {".agents/skills/wf-start/SKILL.md",
                                               ".claude/skills/wf-start/SKILL.md"})
rec("A1 不创建 writer 记录", "writer.json 不存在",
    os.path.exists(os.path.join(target, ".wf/writer.json")),
    not os.path.exists(os.path.join(target, ".wf/writer.json")))
rec("A1 安装记录提升为全部平台", "platforms = 全部支持平台",
    f"{len(inst.get('platforms') or [])}", len(inst.get("platforms") or []) == 8)
inst_before_idem = open(os.path.join(target, ".wf/install/installation.json"), encoding="utf-8").read()
idem_rc, idem_payload = _run_verify(args)
inst_after_idem = open(os.path.join(target, ".wf/install/installation.json"), encoding="utf-8").read()
rec("A1 重复同内容幂等（不取写权、不产生空回执）", "安装记录逐字段不变且回显 noop",
    f"rc={idem_rc} same={inst_before_idem == inst_after_idem} noop={(idem_payload or {}).get('facts', {}).get('noop')}",
    idem_rc == 0 and inst_before_idem == inst_after_idem
    and (idem_payload or {}).get("facts", {}).get("noop") is True)
shutil.rmtree(base, ignore_errors=True)

base, target, root, args = _mk_platform_env("conflict")
# 一个落点被本地改过，另一个缺失：冲突时必须**整批**不写，连缺失的那份也不能落地
os.makedirs(os.path.join(target, ".agents/skills/wf-start"), exist_ok=True)
open(os.path.join(target, ".agents/skills/wf-start/SKILL.md"), "w").write("local-edit\n")
inst_path = os.path.join(target, ".wf/install/installation.json")
before_inst = open(inst_path, encoding="utf-8").read()
code, payload_c = _run_verify(args)
rec("A1 内容冲突整批不写", "WF_ASSET_DECISION 且安装记录/两份目标都未变",
    f"rc={code} code={(payload_c or {}).get('code')} batch_written="
    f"{os.path.exists(os.path.join(target, '.claude/skills/wf-start/SKILL.md'))}",
    code == 1 and (payload_c or {}).get("code") == "WF_ASSET_DECISION"
    and open(inst_path, encoding="utf-8").read() == before_inst
    and open(os.path.join(target, ".agents/skills/wf-start/SKILL.md")).read().strip() == "local-edit"
    and not os.path.exists(os.path.join(target, ".claude/skills/wf-start/SKILL.md")))
shutil.rmtree(base, ignore_errors=True)

base, target, root, args = _mk_platform_env("badwriter")
wp = os.path.join(target, ".wf/writer.json")
open(wp, "w", encoding="utf-8").write("{not json")
code, payload_s = _run_verify(args)
rec("A2 残留 writer 不参与判定", "verify 成功且旧文件原样保留",
    f"rc={code} code={(payload_s or {}).get('code')} kept={open(wp, encoding='utf-8').read()}",
    code == 0 and (payload_s or {}).get("code") == "WF_OK"
    and open(wp, encoding="utf-8").read() == "{not json")
shutil.rmtree(base, ignore_errors=True)

json.dump(results, open(wfdrive.temp("r83_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
