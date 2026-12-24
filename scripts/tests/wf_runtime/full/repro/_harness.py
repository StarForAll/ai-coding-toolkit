"""repro 用例共用脚手架。

契约（方案 A）：
- `--expect green`：在**当前树**上跑 check，必须成立；
- `--expect red`  ：把改动复制到临时目录、注入"退回修复前"的那一处，再跑同一 check，**必须失败**。

这样"断言有效"不靠声明，而是靠"注入原缺陷后必然变红"来证明；
空断言、弱断言在这里过不去（注入后它不会红）。
"""
from __future__ import annotations

import argparse
import os
import pty
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wfdrive as _wfdrive  # noqa: E402


def run_pty(argv, protocol=(), timeout=180, env=None):
    """PTY 交互运行：protocol=[(wait_for, reply[, before])]，reply 可为 callable(text)。"""
    master, slave = pty.openpty()
    proc = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave,
                            close_fds=True, env=env)
    os.close(slave)
    output = b""

    def read_until(needle):
        nonlocal output
        if isinstance(needle, str):
            needle = needle.encode()
        while needle not in output:
            try:
                chunk = os.read(master, 1)
            except OSError:
                return False
            if not chunk:
                return False
            output += chunk
        return True

    for item in protocol:
        wait_for, reply = item[0], item[1]
        before = item[2] if len(item) > 2 else None
        if not read_until(wait_for):
            break
        if before:
            before()
        if callable(reply):
            reply = reply(output.decode("utf-8", "replace"))
        os.write(master, reply.encode() if isinstance(reply, str) else reply)
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        output += chunk
    proc.wait(timeout=timeout)
    os.close(master)
    return proc.returncode, output.decode("utf-8", "replace")


def plan_artifacts(root, subject, complexity=None):
    """批准决定要绑的产物摘要（repro 的 project 是临时目录）。"""
    return _wfdrive.plan_artifacts_in(root, subject, complexity)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))
PAYLOAD = os.path.join(REPO, "docs", "workflows", "wf", "payload")

# ---- 发行身份：由 runner 通过环境注入（dev=测试发行副本；candidate=候选仓库根）----------
# 缺省值只为“直接手跑某个用例”保留开发态语义。
DEFAULT_RELEASE = os.path.join(REPO, "docs", "workflows", "wf-release")
RELEASE = os.environ.get("WF_RELEASE_TREE") or DEFAULT_RELEASE
RELEASE_VERSION = os.environ.get("WF_RELEASE_VERSION") or "0.1.0"
RELEASE_REF = os.environ.get("WF_RELEASE_REF") or f"refs/tags/wf-v{RELEASE_VERSION}"


def release_tag(ref=None):
    """`refs/tags/wf-vX.Y.Z` → `wf-vX.Y.Z`（install.py 需要 tag 名，记录要完整 ref）。"""
    ref = RELEASE_REF if ref is None else ref
    return ref.split("refs/tags/", 1)[-1]


def test_lib():
    """wflib 来源：夹具项目 `.wf/lib` → `WF_TEST_LIB` → 源码 payload/lib（仅 dev）。

    唯一 resolver 在 `full/library_source.py`：candidate 部署禁止源码回退；stage 注入类
    白盒用例的 `candidate_clean` 必须是 false（见 repro/groups.json）。
    """
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import library_source
    return library_source.resolve(env=os.environ)[0]


_STAGED = []


def stage():
    """把 payload 复制到临时目录，返回 (根, lib, payload)。注入与运行都在副本上做。"""
    root = tempfile.mkdtemp(prefix="wf-repro-")
    _STAGED.append(root)
    dest = os.path.join(root, "payload")
    shutil.copytree(PAYLOAD, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return root, os.path.join(dest, "lib"), dest


def patch(path, old, new):
    """把修复点退回缺陷形态；找不到就说明脚本已过期（要显式失败）。"""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if old not in text:
        raise SystemExit(f"repro stale: pattern not found in {path}: {old[:60]!r}")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text.replace(old, new, 1))


def load(lib):
    if lib not in sys.path:
        sys.path.insert(0, lib)


INTERNAL_CODES = {"WF_INTERNAL_ERROR"}


def require_business_code(payload, rc):
    """目标调用必须返回**已知业务原因码**，否则按前置失败处理。

    - 没有载荷/没有 code（解析失败、未捕获异常、脚本崩溃）→ 前置失败；
    - code 是内部错误或不在码表 → 前置失败（第十一轮复审 N11-3：`WF_BOGUS` 也曾被放过）。
    """
    code = (payload or {}).get("code")
    if code in INTERNAL_CODES:
        raise Precondition(f"目标调用内部错误：code={code}")
    if not isinstance(code, str) or not code.startswith("WF_"):
        raise Precondition(f"目标调用未返回业务原因码：rc={rc} code={code}")
    lib = test_lib()
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        from wflib import codes as _codes
        known = set(_codes.CODES)
    except Exception:  # noqa: BLE001 — 码表不可读时不放过任何未知码
        known = set()
    if code not in known:
        raise Precondition(f"未知原因码（不在码表）：code={code}")


def require_success(payload, rc, context=""):
    """目标调用必须**成功**；非成功即前置失败（不能拿来当"目标断言被击中"）。"""
    code = (payload or {}).get("code")
    if code != "WF_OK":
        raise Precondition(f"{context} 未成功：rc={rc} code={code}")


def only_two_outcomes(code, expected_code, context=""):
    """用例只承认两种结局：命中期望码（修复成立），或缺陷复现（成功）。

    其它任何原因码（含内部码、未知码、无关业务码）都属前置问题，不能让 red 通过
    （第十四轮复审 F14-2）。
    """
    if code == expected_code:
        return "expected"
    if code == "WF_OK":
        return "defect"
    raise Precondition(f"{context} 出现第三种结果：code={code}")


def code_problem(payload, expected_codes):
    """把一次调用的结果归类：命中期望码 → None；内部/未知码 → Precondition；其它业务码 → 目标失败原因。"""
    code = (payload or {}).get("code")
    if code in expected_codes:
        return None
    if code in INTERNAL_CODES or not isinstance(code, str) or not code.startswith("WF_"):
        raise Precondition(f"目标调用非业务失败：code={code}")
    lib = test_lib()
    if lib not in sys.path:
        sys.path.insert(0, lib)
    from wflib import codes as _codes
    if code not in set(_codes.CODES):
        raise Precondition(f"未知原因码：code={code}")
    raise TargetFailure(f"原因码不是期望值 {sorted(expected_codes)}：{code}")


def git_repo(path):
    os.makedirs(path, exist_ok=True)
    for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "r@example.com"],
                ["git", "config", "user.name", "r"]):
        subprocess.run(cmd, cwd=path, check=True, capture_output=True)
    return path


def commit_all(path, message="init"):
    subprocess.run(["git", "add", "-A"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", message, "--allow-empty"],
                   cwd=path, check=True, capture_output=True)


class TargetFailure(Exception):
    """目标断言被击中：red 模式下的"通过"，green 模式下的"失败"。

    只有它能在 red 模式里算通过——运行期内部错误、夹具错误都不得冒充目标失败
    （第十轮复审 N10-2）。
    """


class Precondition(Exception):
    """夹具/环境前置不成立：既不算"通过"，也不算"目标断言被击中"。

    red 模式只接受"目标断言失败"（返回字符串），前置失败必须显式失败，
    否则无关的运行错误会让 red 假通过（第九轮复审 N9-4）。
    """


def _cleanup():
    """staged 目录的回收许可来自真实监督结论：
    - WF_REPRO_KEEP=1：显式保留并报告路径；
    - WF_REPRO_DEFER_CLEANUP=1：托管 worker 在 supervision 核验后统一回收相位目录；
    - 两者都没有（手工直接 case）：不假装清理成功，保留并报告 staged 路径。"""
    if os.environ.get("WF_REPRO_KEEP") == "1":
        for path in _STAGED:
            print(f"STAGED-KEPT: {path}", file=__import__("sys").stderr)
        _STAGED.clear()
        return
    if os.environ.get("WF_REPRO_DEFER_CLEANUP") == "1":
        for path in _STAGED:
            print(f"STAGED-DEFERRED: {path}", file=__import__("sys").stderr)
        _STAGED.clear()
        return
    kept = []
    for path in _STAGED:
        shutil.rmtree(path, ignore_errors=True)
        if os.path.exists(path):
            kept.append(path)
    if kept:
        print("STAGED-RETAINED: " + " ".join(kept), file=__import__("sys").stderr)
    _STAGED.clear()


def main(check):
    """argparse + 结论输出：check() 返回 None 表示成立，返回字符串表示不成立的原因。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect", choices=("green", "red"), required=True)
    args = parser.parse_args()
    if args.expect == "red":
        os.environ["WF_REPRO_INJECT"] = "1"   # check() 内的 patch 分支据此生效
    try:
        return _run(args, check)
    finally:
        _cleanup()


def _run(args, check):
    target = False
    try:
        problem = check()
    except Precondition as exc:
        print(f"FAIL {args.expect}: 前置失败：{exc}")
        return 1
    except TargetFailure as exc:
        problem, target = str(exc), True
    if problem is not None and not target:
        # 返回字符串但没标成目标失败：按前置/未归类失败处理，两种模式都不算通过
        print(f"FAIL {args.expect}: 未归类的失败（应以 TargetFailure 抛出）：{problem}")
        return 1
    if args.expect == "green":
        if target:
            print(f"FAIL green: 目标断言在未注入时也失败：{problem}")
            return 1
        print("PASS green: check holds on current tree")
        return 0
    if target:
        print(f"PASS red: 注入缺陷后目标断言变红：{problem}")
        return 0
    print("FAIL red: 注入缺陷后目标断言仍未变红（断言无效）")
    return 1

RULES_DIGEST = "sha256:" + "a" * 64


def install_fixture(root, *, source_commit="c0", generation=2, platform="claudecode",
                    installed_platforms=("dsh",), roots=(".agents/skills",),
                    rules_digest=RULES_DIGEST, release_ref=None, version=None):
    """最小可用的"已安装项目"：安装记录 + 一份技能源。

    返回 dict：target / source / skill_root / args / writes / installation / manifest。
    """
    import argparse
    import json

    target = os.path.join(root, "proj")
    source = os.path.join(root, "release")
    skill_root = os.path.join(target, f".{platform}/skills")
    os.makedirs(os.path.join(source, "skills/wf-start"), exist_ok=True)
    open(os.path.join(source, "skills/wf-start/SKILL.md"), "w").write("v1\n")
    os.makedirs(os.path.join(target, ".wf/install"), exist_ok=True)
    release_ref = release_ref or RELEASE_REF
    version = version or RELEASE_VERSION
    installation = {"schema_version": 1, "release_ref": release_ref,
                    "source_commit": source_commit, "version": version,
                    "rules_digest": rules_digest,
                    "platforms": list(installed_platforms), "roots": list(roots),
                    "assets": [{"target": ".wf/bin/wf.py", "root_ref": "project",
                                "digest": "sha256:x", "source_path": "bin/wf.py"}],
                    "decisions": [], "installed_at": "2026-11-05T00:00:00.000000Z",
                    "tool": "install.py"}
    with open(os.path.join(target, ".wf/install/installation.json"), "w") as handle:
        json.dump(installation, handle, ensure_ascii=False, indent=2)
    args = argparse.Namespace(target=target, source=source, platform=[platform], confirm=True,
                              json=True, release_ref=release_ref)
    writes = [(skill_root, {"target_class": "skill_root", "source_path": "skills/wf-start/SKILL.md",
                            "digest": "sha256:y", "executable": False}, "wf-start/SKILL.md")]
    manifest = {"compatibility": {"rules_digest": rules_digest}, "assets": []}
    return {"target": target, "source": source, "skill_root": skill_root, "args": args,
            "writes": writes, "installation": installation,
            "manifest": manifest}


def run_quietly(func, *args, **kwargs):
    """捕获 stdout，返回 (rc, 输出)。"""
    import contextlib
    import io

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        rc = func(*args, **kwargs)
    return rc, buffer.getvalue()

# SUT 驱动解释器：默认保持异解释器（与 full/wfdrive.PYTHON 同式同默认——两处字面量
# 必须一致，test_wfdrive_readonly 的常量断言守卫）。理由同 wfdrive.PYTHON 的注释：
# wflib/session.py 的 l2_anchor 跳过同解释器祖先，统一会把锚点推出 harness 之外。
WF_PYTHON = os.environ.get("WF_TEST_PYTHON") or "/usr/bin/python3"


_RELEASE_SRC = {}


def release_source(root):
    """把发行树复制成**自带 tag 的独立仓库**（2026-11-06：安装器改为按提交树核内容，
    因此源必须是一个包含这些路径的仓库根，不能用仓库内的子目录当前工作树冒充）。"""
    if root in _RELEASE_SRC:
        return _RELEASE_SRC[root]
    dest = os.path.join(root, "release-src")
    shutil.copytree(RELEASE, dest,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
    for cmd in (["git", "init", "-q"],
                ["git", "config", "user.email", "r@example.com"],
                ["git", "config", "user.name", "r"],
                ["git", "add", "-A"],
                ["git", "commit", "-qm", "release snapshot"],
                ["git", "tag", release_tag()]):
        subprocess.run(cmd, cwd=dest, check=True, capture_output=True)
    _RELEASE_SRC[root] = dest
    return dest


def deploy(root, platforms=("dsh",)):
    """用**真实发行树**部署一个最小项目，返回项目根（CLI 级用例需要真实部署）。

    直跑守卫：`RELEASE` 缺省指向仓库里的 `docs/workflows/wf-release`（上一次发行的字节）。
    工作树改了 payload 而发行树没重建时，从这里部署出来的是**旧实现**——green 可能因为
    "旧实现本来就没有这个缺陷"而空洞通过，red 则找不到注入点。两种结论都不成立，
    所以没有 `WF_RELEASE_TREE`（由 run.sh / run_all.sh 注入本次测试发行）时直接拒绝。
    """
    if not os.environ.get("WF_RELEASE_TREE"):
        raise Precondition(
            "未提供 WF_RELEASE_TREE：直接手跑会部署仓库内的发行树（可能落后于当前 payload），"
            "green/red 结论都不成立；请用 repro/run.sh 或 run_all.sh 跑（它们会从当前源码构建测试发行）")
    project = os.path.join(root, "proj")
    os.makedirs(project, exist_ok=True)
    source = release_source(root)
    cmd = [sys.executable, os.path.join(source, "install.py"), "--target", project,
           "--release-ref", RELEASE_REF, "--source", source,
           "--confirm"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"deploy failed: {(proc.stdout or proc.stderr)[-400:]}")
    for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "r@example.com"],
                ["git", "config", "user.name", "r"], ["git", "add", "-A"],
                ["git", "commit", "-qm", "install", "--allow-empty"]):
        subprocess.run(cmd, cwd=project, check=True, capture_output=True)
    return project


def binding_instance(project, sid):
    """扮演宿主适配层：把持久绑定里的 instance_id 随会话携带（机制稿 §1.4）。"""
    import glob
    import json

    pattern = os.path.join(project, ".wf/session-bindings", "*.json")
    for path in glob.glob(pattern):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        value = (data.get("identity") or {}).get("value") or {}
        if value.get("session_id") == sid and data.get("instance_id"):
            return data["instance_id"]
    return None


def cli(project, args, sid="sess-R", inputs=None, instance_id=None, host_id="dsh",
        use_envelope=True):
    """跑项目内的 wf.py（真实 CLI），返回 (rc, 载荷)。"""
    import json

    if instance_id is None:
        instance_id = binding_instance(project, sid)

    # S1：显式 --task/--run/task-new 的夹具调用不重放旧会话身份——展示/绑定断言看到的是
    # 本对象，而不是被旧绑定抢占的 identity（定义/实例等无对象命令仍按宿主通道）。
    # `run` 推进阶段需要宿主/信封身份（游标/步骤结果归属）；只有 `run create` 与显式任务对象
    # 不重放旧会话身份。
    _run_advance = (args[:2] == ["run", "advance"] or (args and args[0] == "run"
                                                       and "--run" in args
                                                       and args[1:2] != ["create"]))
    has_object = (((("--task" in args) and args[0] != "review-context")
                   or (args and args[0] == "task-new")))
    if use_envelope and has_object and not _run_advance:
        use_envelope = False

    envelope = {"session": {"provider": "host",
                            "identity": {"host_id": host_id, "session_id": sid},
                            "instance_id": instance_id,
                            "activation": {"enabled": True, "start_source": "human:repro",
                                           "enabled_at": "2026-11-05T00:00:00.000000Z"}},
                "inputs": inputs or {}}
    proc = subprocess.run([WF_PYTHON, os.path.join(project, ".wf/bin/wf.py")] + list(args),
                          input=(json.dumps(envelope, ensure_ascii=False) if use_envelope else ""),
                          capture_output=True, text=True)
    out = (proc.stdout or "").strip()
    try:
        payload = json.loads(out) if out.startswith("{") else None
    except ValueError:
        payload = None
    if payload is None:
        # 解析失败时不要把原因丢掉：调用方的 "failed: None" 无法归因（第十二轮复审 M-2）
        tail = (proc.stderr or "").strip()[-400:]
        raise Precondition(f"命令未返回 JSON：rc={proc.returncode} stdout={out[:120]!r} stderr={tail!r}")
    return proc.returncode, payload


def generation(project):
    """writer/代次已退役：保留调用点，返回 None。"""
    return None


def content_digest(project, sid="sess-R", inputs=None):
    """当前任务交付内容摘要（双轴 notes 的 `content_digest` 绑定用；2026-12-02 盲审 #4）。"""
    import json

    rc, payload = cli(project, ["status", "--json"], sid=sid, inputs=inputs)
    facts = (payload or {}).get("facts") or {}
    return ((facts.get("delivery") or {}).get("content_digest"))


AXES_PASS = {"standard": {"conclusion": "pass", "basis": "b"},
             "requirement": {"conclusion": "pass", "basis": "b"}}


def write_notes(project, path, body=None, sid="sess-R", inputs=None, exclusion=None,
                task_id=None):
    """按**当前检查锚点**写双轴结论文件并返回路径（每次 Check 前重写）。

    结论绑定整份检查锚点（内容 + 规划版本 + 验收 + spec 版本 + 基线/配置）：骨架由
    `--review-notes-draft` 现算；沿用旧文件会被摘要/锚点不符拒掉（2026-12-02 盲审 #4/#5）。
    """
    import json

    import _harness as H  # 自身模块别名，便于复用 cli

    _rc, status = H.cli(project, ["status", "--json", "--short"], sid=sid, inputs=inputs)
    facts = (status or {}).get("facts") or {}
    semantic = facts.get("binding") or {}
    task_id = (task_id
               or (facts.get("task") or {}).get("id")
               or ((semantic.get("object") or {}).get("id")
                   if (semantic.get("object") or {}).get("kind") == "task" else None))
    if not task_id:
        # S1：没有默认指针时，只有“唯一活动任务”才可无歧义推断；多任务必须显式传。
        active = facts.get("active_tasks") or []
        if len(active) == 1:
            task_id = active[0].get("id")
    if not task_id:
        raise Precondition(f"write_notes: {sid} 未绑定任务且无法唯一推断（{path}）")
    draft_args = ["task-check", "--task", task_id, "--review-notes-draft", "--json"]
    if exclusion:
        draft_args += ["--workspace-exclusion", exclusion]
    _rc2, draft = H.cli(project, draft_args, sid=sid, inputs=inputs)
    skeleton = ((draft or {}).get("facts") or {}).get("draft") or {}
    if not skeleton.get("check_anchor"):
        raise Precondition(f"write_notes: {sid} 的 draft 缺少 check_anchor（{path}）")
    data = dict(skeleton)
    data.update(body if body is not None else AXES_PASS)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    return path

def ensure_project_config(project):
    """普通任务开工要求有效配置：经公开入口完成一次 bootstrap 基线批准并归档。

    0.0.95 起普通任务只消费“已批准且当前文件仍一致”的基线/配置（首次接入必须有一份
    同时覆盖 `.wf/baseline.md` 与 `.wf/project-config.json` 的 `baseline-apply` 批准）。
    旧夹具只写文件并提交，不产生批准记录；这里改走真实 CLI：task-new(bootstrap) →
    写 PRD → task-approve（草稿+正式）→ task-start → baseline-apply（预览+正式）→
    task-check → archive，使后续用例与真实项目一样获得有效配置。
    """
    import json
    import uuid

    lib = os.path.join(project, ".wf/lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    from wflib import config as wf_config

    payload = wf_config.skeleton()
    payload.setdefault("schema_version", 1)
    payload["project_id"] = uuid.uuid4().hex
    path = os.path.join(project, ".wf/project-config.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    # 开工前置：活基线必须存在（由 initialize 任务生成；这里给最小可用内容）
    baseline = ("# 活基线\n\n- 建立时间：2026-11-05\n- 范围：repro 夹具\n\n"
                "<!-- wf-governance:v1 -->\n```json\n"
                + json.dumps({"paths": [], "reason": "repro 夹具保持空治理面",
                              "decided_by": "human (repro)",
                              "decided_at": "2026-11-05T00:00:00.000000Z"},
                             ensure_ascii=False, indent=2)
                + "\n```\n")
    with open(os.path.join(project, ".wf/baseline.md"), "w", encoding="utf-8") as handle:
        handle.write(baseline)
    spec_dir = os.path.join(project, ".wf/spec")
    os.makedirs(spec_dir, exist_ok=True)
    for name in ("index.md", "pre-dev-checklist.md", "quality-checklist.md"):
        source = os.path.join(project, ".wf/templates/spec", name)
        target = os.path.join(spec_dir, name)
        if os.path.isfile(source) and not os.path.isfile(target):
            shutil.copyfile(source, target)
    sid = "sess-REPRO-BOOT"
    _bootstrap_baseline_approval(project, sid)
    # 基线/配置/spec 骨架在 bootstrap 开工前已写入工作树（夹具内容），归档默认不把
    # 开工前既有文件纳入提交；按真实项目做法把它们提交后再供后续普通任务使用。
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "project config", "--allow-empty"],
                   cwd=project, check=True, capture_output=True)


def _repro_decision_file(path, quote, source, reason):
    import json

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else [data]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if "source" in entry or entry.get("choice") in ("approve", "finish"):
            entry["source"] = source
        if "reason" in entry:
            entry["reason"] = reason
        if "quote" in entry:
            entry["quote"] = quote
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)


def _bootstrap_baseline_approval(project, sid):
    """通过公开 CLI 建立并归档一个有效 baseline-apply 批准（作者侧夹具）。"""
    import hashlib
    import json

    def run(args, why):
        rc, payload = cli(project, args, sid=sid)
        if rc != 0:
            raise Precondition(f"{why} 失败：{payload}")
        return payload

    created = run(["task-new", "--kind", "bootstrap", "--title", "repro 基线",
                   "--template", os.path.join(project, ".wf/templates/task"), "--json"],
                  "repro bootstrap task-new")
    task_id = ((created or {}).get("facts") or {}).get("task_id")
    directory = ((created or {}).get("facts") or {}).get("directory")
    if not task_id or not directory:
        raise Precondition(f"repro bootstrap task-new 缺 facts：{created}")
    task_dir = os.path.join(project, directory)
    block = {
        "schema_version": 1,
        "touch_paths": [".wf/baseline.md", ".wf/project-config.json",
                        ".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
                        ".wf/spec/quality-checklist.md"],
        "acceptance": [{"id": "a1", "statement": "基线与项目配置已建立且可解析",
                        "verification_ids": ["v1"]}],
        "verifications": [{
            "id": "v1",
            "invocation": {"kind": "argv",
                           "argv": [WF_PYTHON, "-c",
                                    "import json; json.load(open('.wf/project-config.json'))"]},
            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check",
        }],
    }
    prd = ("# repro 基线\n\n<!-- wf-plan:v1 -->\n```json\n"
           + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n")
    with open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(prd)
    for name in ("design.md", "implement.md"):
        with open(os.path.join(task_dir, name), "w", encoding="utf-8") as handle:
            handle.write(f"# {name}\n\nrepro 夹具基线建立。\n")
    draft_dir = os.path.join(project, ".wf/.runtime/drafts", task_id)
    os.makedirs(draft_dir, exist_ok=True)
    approve_draft = os.path.join(draft_dir, "approve.json")
    run(["task-approve", "--task", task_id, "--draft", "--out", approve_draft, "--json"],
        "repro bootstrap task-approve --draft")
    _repro_decision_file(approve_draft, "repro 基线", "human:repro", "repro 夹具建立基线")
    run(["task-approve", "--task", task_id, "--from-draft", approve_draft,
         "--quote", "repro 基线", "--source", "human:repro", "--json"],
        "repro bootstrap task-approve")
    run(["task-start", "--task", task_id, "--json"], "repro bootstrap task-start")
    files = (".wf/baseline.md,.wf/project-config.json,.wf/spec/index.md,"
             ".wf/spec/pre-dev-checklist.md,.wf/spec/quality-checklist.md")
    baseline_draft = os.path.join(draft_dir, "baseline.json")
    run(["baseline-apply", "--task", task_id, "--files", files, "--preview",
         "--out", baseline_draft, "--json"], "repro bootstrap baseline-apply --preview")
    _repro_decision_file(baseline_draft, "repro 基线", "human:repro", "repro 夹具批准基线")
    run(["baseline-apply", "--task", task_id, "--files", files,
         "--decision", baseline_draft, "--json"], "repro bootstrap baseline-apply")
    run(["task-check", "--task", task_id, "--self-review", "repro 基线已建立", "--json"],
        "repro bootstrap task-check")
    finish_draft = os.path.join(draft_dir, "finish.json")
    run(["archive", "--task", task_id, "--draft", "--out", finish_draft, "--json"],
        "repro bootstrap archive --draft")
    _repro_decision_file(finish_draft, "repro 收工", "human:repro", "repro 夹具收工")
    run(["archive", "--task", task_id, "--from-draft", finish_draft,
         "--quote", "repro 收工", "--source", "human:repro", "--json"],
        "repro bootstrap archive")


def prepare_definition(project, workflow_id, sid="sess-R", inputs=None):
    """兼容名：准备记录已退役（2026-12-11），改为跑 `definition validate`。

    旧 repro 仍按 `prepare_authorization` 名字调用；它只做定义静态校验（只读、不落记录），
    定义文件必须已由调用方写好。校验失败按 Precondition 报出（不是目标断言）。
    """
    rc, payload = cli(project, ["definition", "validate", "--id", workflow_id, "--json"],
                      sid=sid, inputs=inputs or {"generation": generation(project)})
    if rc != 0:
        raise Precondition(f"definition validate 失败：{(payload or {}).get('code')} "
                           f"{(payload or {}).get('facts')}")
    return None


def prepare_authorization(project, root, workflow_id, sid="sess-R", inputs=None,
                          scope_paths=None):
    """兼容名：准备记录已退役，只做定义静态校验。"""
    return prepare_definition(project, workflow_id, sid=sid, inputs=inputs)


def creation_authorization(project, root, creation_path, sid="sess-R", inputs=None):
    """写一份「创建实例」的人授权文件并按它跑（实例流程用例的公共入口）。

    走产品自己的 `run create --authorization-draft --creation <文件>` 取骨架——摘要由机制按
    当前 creation 内容预填，测试不手抄；只把 TODO 换成人的答复。
    """
    import json

    rc, payload = cli(project, ["run", "create", "--authorization-draft",
                                "--creation", creation_path, "--json"],
                      sid=sid, inputs=inputs or {"generation": generation(project)})
    if rc != 0:
        raise Precondition(f"run create --authorization-draft 失败：{(payload or {}).get('code')} "
                           f"{(payload or {}).get('facts')}")
    draft = dict(((payload or {}).get("facts") or {}).get("draft") or {})
    if not draft.get("object_digest"):
        raise Precondition("创建授权草稿缺 object_digest")
    draft["source"] = "human terminal (repro)"
    draft["reason"] = "repro：人确认按这份创建输入建实例"
    path = os.path.join(str(root), f"create-auth-{os.path.basename(creation_path)}")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([draft], handle, ensure_ascii=False)
    return path
