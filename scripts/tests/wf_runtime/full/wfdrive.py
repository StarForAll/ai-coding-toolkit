#!/usr/bin/env python3
import json, os, pty, subprocess, sys, tempfile

FIX = os.environ.get("WF_FIX") or os.path.join(tempfile.gettempdir(),
                                               "wf-fixtures", "f1")
WF = os.path.join(FIX, ".wf/bin/wf.py")
# SUT 驱动解释器（启动被测 wf.py）：默认保持异解释器是既定决策——wflib/session.py 的
# l2_anchor 会跳过与自身同解释器的祖先，SUT 与驱动同解释器会把锚点推出 harness 之外
# （探针证据见任务 11-13-wf-runner-speed-quality 的 evidence/anchor-probe.txt）。
# WF_TEST_PYTHON 是可覆盖口；全库 SUT 驱动点（full/repro/单元层/manual）一律引本常量。
PYTHON = os.environ.get("WF_TEST_PYTHON") or "/usr/bin/python3"
# 工具侧解释器（启动 install.py / wf-dev-deploy.py）：与运行器同解释器，与 SUT 驱动面
# 不共用默认——install.py::runtime_support 用 sys.executable 自检，不受锚点耦合影响。
TOOL_PYTHON = sys.executable
# 仓库根与 wflib 路径（替代散落各套件的硬编码绝对路径）。
# wfdrive.py 位于 <repo>/scripts/tests/wf_runtime/full/，故上溯 5 层 dirname。
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))))
# 库来源的唯一 resolver（candidate 禁止回退源码）：本模块只消费结果。
sys.path.insert(0, os.path.join(REPO, "scripts", "tests", "wf_runtime", "full"))
import library_source  # noqa: E402

LIB, LIB_SOURCE = library_source.resolve(env=os.environ)
TS = "2026-11-03T00:00:00.000000Z"

# ---- 每次运行的材料根（R3） ----------------------------------------------
# 托管套件由 execution.py 为每个命令下发私有 TMPDIR（结果 logs 下的唯一子根）；
# 手工直跑没有 TMPDIR 时回落到宿主临时目录（tempfile 自身也遵循 TMPDIR）。
def temp_root():
    return os.path.abspath(os.environ.get("TMPDIR") or tempfile.gettempdir())


def temp(*parts):
    """本命令私有临时根下的绝对路径（跨命令不共享、不覆盖宿主旧文件）。"""
    return os.path.join(temp_root(), *parts)


def temp_dir(prefix="wf-"):
    return tempfile.mkdtemp(prefix=prefix, dir=temp_root())


def legacy_root():
    """runner 提供的历史夹具根；单跑时退化到宿主临时目录（不读写固定旧发行）。"""
    return os.path.abspath(os.environ.get("WF_LEGACY_FIXTURE_ROOT")
                           or os.path.join(tempfile.gettempdir(), "wf-fixtures"))


# ---- 发行来源（R1：候选断言必须消费本次已核发行） -------------------------
# 托管 runner 只下发这两个变量；缺失时明确失败，绝不回退固定旧目录（如
# 固定旧目录），否则候选审计可能实际测试作者库。


def deploy_mode():
    return os.environ.get("WF_FIXTURE_DEPLOY", "dev")


def release_root(required=True):
    root = os.environ.get("WF_RELEASE_REPO") or ""
    if required and not root:
        raise RuntimeError("WF_RELEASE_REPO 未提供：托管运行器必须下发本次发行根")
    return root


def install_source_path():
    """测试断言的安装器来源：候选=已核发行；dev=作者 payload（作者侧行为）。"""
    if deploy_mode() == "candidate":
        root = release_root()
        return os.path.join(root, "install.py")
    return os.path.join(REPO, "docs/workflows/wf/payload", "install.py")


def asset_source(*parts):
    """产品资产来源：候选=发行树内副本；dev=作者源树（作者侧覆盖）。

    发行映射（build-wf-release.release_source_path）：`payload/<x>` → `wf-release/<x>`，
    `skills/<x>` → `wf-release/skills/<x>`。
    """
    if deploy_mode() == "candidate":
        tail = list(parts[1:]) if parts[:1] == ("payload",) else list(parts)
        return os.path.join(release_root(), "wf-release", *tail)
    return os.path.join(REPO, "docs", "workflows", "wf", *parts)


def release_version():
    root = release_root(required=False)
    if not root:
        return os.environ.get("WF_RELEASE_VERSION") or None
    try:
        with open(os.path.join(root, "wf-release.json"), encoding="utf-8") as handle:
            return (json.load(handle) or {}).get("version")
    except (OSError, ValueError):
        return os.environ.get("WF_RELEASE_VERSION") or None


def release_commit(ref=None):
    root = release_root()
    ref = ref or os.environ.get("WF_INSTALL_REF") or ""
    if not ref:
        raise RuntimeError("WF_INSTALL_REF 未提供：无法核验实际安装身份")
    proc = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", f"{ref}^{{commit}}"],
                          cwd=root, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"发行引用不可解析：{ref}（{proc.stderr.strip()[:200]}）")
    return proc.stdout.strip()


def installed_identity(project):
    try:
        with open(os.path.join(project, ".wf", "install", "installation.json"),
                  encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def install_identity_problems(project, version=None):
    """实际安装记录与本次发行身份的差异列表（空 = 可核验）。"""
    record = installed_identity(project) or {}
    problems = []
    expected_version = version if version is not None else release_version()
    expected_ref = os.environ.get("WF_INSTALL_REF")
    expected_commit = release_commit() if expected_ref else None
    if not record:
        return ["installation record is missing"]
    if expected_version and record.get("version") != expected_version:
        problems.append(f"version={record.get('version')!r} expected={expected_version!r}")
    if expected_ref and record.get("release_ref") != expected_ref:
        problems.append(f"release_ref={record.get('release_ref')!r} expected={expected_ref!r}")
    if expected_commit and record.get("source_commit") != expected_commit:
        problems.append(f"source_commit={record.get('source_commit')!r} expected={expected_commit!r}")
    return problems


def deployment_identity_problems(project):
    """夹具实际部署身份：候选=本次发行安装；dev=作者开发态部署（0.0.0-dev）。"""
    if deploy_mode() == "candidate":
        return install_identity_problems(project)
    record = installed_identity(project) or {}
    if not record:
        return ["installation record is missing"]
    if record.get("version") != "0.0.0-dev":
        return [f"version={record.get('version')!r} expected='0.0.0-dev'（dev 部署）"]
    return []


def deny_writes(path):
    """让 path 暂时满足 deny 契约，返回恢复令牌；契约建立不了即抛异常（fail-closed）。

    deny 契约（按行为定义，不按机制）：对 path 内**新建条目**、**改写已存在文件**、
    **删除已存在条目**都必须失败。两环境按同一契约对拍，不比较机制细节。

    双机制按探针结果选择（不按环境猜测）：
    - chmod 层：目录 0o555、文件 0o444——普通用户路径即成立；
    - root 场景 chmod 不约束（探针仍通过）→ 升级 ro bind mount
      （mount --bind + remount,bind,ro；user namespace 内可用，namespace.py 同机制）。
    任一探针在两层后仍通过 → 抛异常：注入未建立，测试不得继续，
    杜绝"注入失效但套件绿灯"。失败路径自动恢复原状，不留半拒绝状态。
    """
    path = os.path.abspath(str(path))
    if not os.path.isdir(path):
        raise RuntimeError(f"deny_writes: 不是目录：{path}")
    sentinel = os.path.join(path, ".wf-deny-sentinel")
    if not os.path.exists(sentinel):
        with open(sentinel, "w", encoding="utf-8") as handle:
            handle.write("sentinel\n")
        sentinel_created = True
    else:
        sentinel_created = False
    targets = [path]
    for base, dirs, names in os.walk(path):
        targets.extend(os.path.join(base, name) for name in names + dirs)
    original = {target: (os.stat(target).st_mode & 0o7777) for target in targets}
    token = {"path": path, "modes": original, "sentinel_created": sentinel_created,
             "mounted": False}
    try:
        for target in targets:
            os.chmod(target, 0o555 if os.path.isdir(target) else 0o444)
        problems = _probe_denied(path)
        if problems:
            # 探测残留必须在进入 mount 层前删除干净（ro 下删不掉，且会污染后续
            # fixture 空态/模板校验）：先恢复模式，兜底清理，再挂载。
            for target, mode in original.items():
                os.chmod(target, mode)
            check = os.path.join(path, ".wf-deny-check")
            if os.path.exists(check):
                os.unlink(check)
            subprocess.run(["mount", "--bind", path, path], check=True)
            subprocess.run(["mount", "-o", "remount,bind,ro", path], check=True)
            token["mounted"] = True
            problems = _probe_denied(path)
        if problems:
            raise RuntimeError(f"deny_writes: 契约未建立（探针通过：{', '.join(problems)}）")
    except Exception:
        allow_writes(token)
        raise
    return token


def allow_writes(token):
    """按 deny_writes 的令牌恢复：先 umount（若挂载），再恢复原模式，最后删助手哨兵。"""
    path = token["path"]
    if token.get("mounted"):
        subprocess.run(["umount", path], check=True)
        token["mounted"] = False
    for target, mode in token["modes"].items():
        os.chmod(target, mode)
    if token.get("sentinel_created"):
        sentinel = os.path.join(path, ".wf-deny-sentinel")
        if os.path.exists(sentinel):
            os.unlink(sentinel)
    return True


def _probe_denied(path):
    """三探针：新建/改写/删除都必须失败。返回未成立的探针名列表（空 = 契约成立）。"""
    problems = []
    check = os.path.join(path, ".wf-deny-check")
    try:
        fd = os.open(check, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        os.close(fd)
        os.unlink(check)
        problems.append("create")
    except OSError:
        pass
    sentinel = os.path.join(path, ".wf-deny-sentinel")
    try:
        with open(sentinel, "r+b"):
            pass
        problems.append("modify")
    except OSError:
        pass
    try:
        os.unlink(sentinel)
        # unlink 成功 = 删除未被拒；重建哨兵让后续探针仍有目标（此刻目录必可写）。
        with open(sentinel, "w", encoding="utf-8") as handle:
            handle.write("sentinel\n")
        problems.append("unlink")
    except OSError:
        pass
    return problems


def envelope(inputs=None):
    """请求信封：**只承载 `inputs`**。

    会话身份 / `activation` / `instance_id` 的产品语义已于 2026-12-05 退役（`--envelope`/stdin
    只承载 inputs，不参与对象判定）。夹具此前仍在写这些字段，等于让历史套件继续模拟一套不存在
    的协议——读代码的人会以为它们还被消费（2026-12-13 收敛）。
    """
    return {"inputs": inputs or {}}


def freeze_sampling(task_id, generation):
    """归档前置：冻结事件集并落盘选样（`task.sampled` 门禁要求）。

    **只在套件没有自己的 wrapper 时用**：套件通常有自己的 `wf(...)`/`wfk(...)` 封装（带该套件的
    session id 与绑定）。若绕过它直接走本函数，写权会落在 sess-A 上，把套件真正的会话挡在
    `WF_WRITER_BUSY` 外面——第一次迁移就是这样踩的。优先用套件自己的 wrapper：

    """


AXES = ("range", "acceptance", "contract", "regression", "testability")


def main_review(task_id, slots, findings=(), axes=None, round_no=1):
    """主会话最小复核夹具：采信全部报告、五轴 pass、finding 处置沿用旧字段。"""
    axes = axes or {axis: "pass" for axis in AXES}
    # 当前协议：主会话 verdict 必须与未关闭 blocking 一致（带 blocking 还写 pass 属输入矛盾）。
    blocking = any(isinstance(item, dict)
                   and str(item.get("severity") or "").lower()
                   in ("blocker", "blocking", "critical", "high")
                   for item in findings)
    payload = {"protocol": "wf-main-min-v1", "task": task_id, "round": int(round_no),
               "adopt": list(slots) if slots else "all",
               "axes": {axis: {"conclusion": axes.get(axis, "pass"), "basis": "b",
                               "sources": ["main"], "finding_refs": []} for axis in AXES},
               "findings": list(findings), "verdict": "fail" if blocking else "pass"}
    if findings:
        payload["finding_review"] = [{"finding_id": item.get("id"), "slot": slot,
                                      "check": "verified", "basis": "本地复核"}
                                     for slot in slots for item in findings
                                     if not item.get("slot") or item.get("slot") == slot]
    return payload


def plan_artifacts_in(root, subject, complexity=None):
    """按显式项目根算批准要绑的产物摘要（repro 的项目是临时目录，不用夹具根）。"""
    import glob as _glob
    import hashlib as _hashlib

    task_id = str(subject).strip().split()[-1]
    found = _glob.glob(os.path.join(str(root), ".wf", "tasks", f"{task_id}-*"))
    base = found[0] if found else os.path.join(str(root), ".wf", "tasks", task_id)
    out = {}
    names = ("prd.md",) if complexity == "light" else ("prd.md", "design.md", "implement.md")
    for name in names:
        path = os.path.join(base, name)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as handle:
            digest = "sha256:" + _hashlib.sha256(handle.read()).hexdigest()
        out[f".wf/tasks/{os.path.basename(base)}/{name}"] = digest
    return out


def plan_artifacts(subject, complexity=None):
    """批准决定要绑定的规划产物 `{路径: 摘要}`；light 只 PRD，complex 三件。"""
    return plan_artifacts_in(FIX, subject, complexity)

def write_main_review(path, task_id, slots, findings=(), axes=None, round_no=1):
    import json as _json
    payload = main_review(task_id, slots, findings=findings, axes=axes, round_no=round_no)
    _json.dump(payload, open(path, "w"), ensure_ascii=False)
    return path


def spec_doc(text, paths=("src/**",), status="active", author="ai"):
    """测试夹具：生成带合法 frontmatter 的规则文档。"""
    import json as _json

    return ("---\n"
            "schema_version: 1\n"
            f"paths: {_json.dumps(list(paths), ensure_ascii=False)}\n"
            f"status: {_json.dumps(status)}\n"
            'verified_at: "2026-11-03"\n'
            f"author: {_json.dumps(author)}\n"
            "counterexample: \"不适用\"\n"
            "---\n" + text)


def _ensure_fixture_governance():
    """测试夹具：旧夹具基线没有治理块时补一个空治理面（产品门禁本身由单测覆盖）。"""
    path = os.path.join(FIX, ".wf/baseline.md")
    if not os.path.isfile(path):
        return
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        return
    if "<!-- wf-governance:v1 -->" in text:
        return
    block = ("\n<!-- wf-governance:v1 -->\n```json\n"
             '{"paths": [], "reason": "测试夹具无额外治理面",'
             ' "decided_by": "human:test", "decided_at": "2026-01-01T00:00:00Z"}\n```\n')
    open(path, "a", encoding="utf-8").write(block)


_LAST_AUTO_TASK = None

TASK_TAKING_COMMANDS = frozenset({
    "archive", "stop", "task-abandon", "task-approve", "task-attribute", "task-check",
    "task-curate", "task-knowledge", "task-pause", "task-reassess", "task-replace",
    "task-replan", "task-resume", "task-rework", "spec", "spec-update",
    "review-import", "review-launch", "review-status", "status", "gate",
})


def _active_task_ids():
    import glob as _glob
    ids = []
    for path in _glob.glob(os.path.join(FIX, ".wf/tasks", "*", "task.json")):
        try:
            record = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if record.get("status") == "archived" or record.get("terminal"):
            continue
        ids.append(record.get("id"))
    return [item for item in ids if item]


def _auto_task(args):
    """S1 夹具兼容：老套件省略 `--task`；驱动只把**唯一活动任务**补成显式对象。

    产品不再从绑定补默认（S1 显式对象契约）；这里只为旧套件保留“选对象”这一步，
    不改变产品的拒绝语义，也不把绑定当授权。
    """
    if not args or "--task" in args or "--run" in args:
        return
    if args[0] not in TASK_TAKING_COMMANDS:
        return
    if args[0] in ("spec", "spec-update") and len(args) > 1 and args[1] in ("update",):
        return
    ids = _active_task_ids()
    if len(ids) == 1:
        args.insert(1, "--task")
        args.insert(2, ids[0])
        global _LAST_AUTO_TASK
        _LAST_AUTO_TASK = ids[0]


def _auto_declare_no_specs(args, inputs):
    """测试夹具：未策展且项目有规则时，按产品要求显式声明 --none，避免空交付假绿。

    该 shim 只服务于测试夹具的稳定；产品门禁本身由 test_spec_budget 的单测覆盖。
    """
    if (os.environ.get("WF_NO_AUTO_SPEC_NONE") or not args
            or args[0] not in ("task-start", "task-check", "archive")):
        return
    if "--task" not in args or not os.path.isdir(os.path.join(FIX, ".wf/spec")):
        return
    task_id = args[args.index("--task") + 1] if args.index("--task") + 1 < len(args) else None
    if not task_id:
        return
    import glob as _glob
    found = _glob.glob(os.path.join(FIX, ".wf/tasks", f"*{task_id}*", "task.json"))
    if not found:
        return
    try:
        record = json.load(open(found[0], encoding="utf-8"))
    except (OSError, ValueError):
        return
    _action = record.get("action") or {}
    if _action and _action.get("state") not in (None, "done"):
        return
    if record.get("curation"):
        for entry in record.get("curation") or []:
            path = entry.get("path")
            if path and not entry.get("released") and path.startswith(".wf/spec/"):
                _rc, _p, _o = run(["spec", "--file", path, "--task", task_id, "--json"], inputs=inputs, show=False)
        return
    if record.get("curation_declared_none"):
        return
    # 只把命中本任务触碰面的规则纳入策展；不要把无关/过期规则塞给任务。
    import glob as _glob
    try:
        sys.path.insert(0, os.path.join(FIX, ".wf/lib"))
        from wflib import spec as _spec_mod
        touch = ((record.get("entry_snapshot") or {}).get("touch_paths")
                 or (record.get("plan") or {}).get("touch_paths") or [])
        matched, _unparsed = _spec_mod.match(FIX, touch)
        rules = [entry.get("path") for entry in matched if entry.get("path")]
    except Exception:
        rules = []
    finally:
        try:
            sys.path.remove(os.path.join(FIX, ".wf/lib"))
        except ValueError:
            pass
    if rules:
        for relative in sorted(set(rules)):
            run(["task-curate", "--task", task_id, "--spec", relative, "--purpose",
                 "测试夹具：命中本任务规则", "--json"],
                inputs=inputs, show=False)
            run(["spec", "--file", relative, "--task", task_id, "--json"], inputs=inputs, show=False)
    else:
        run(["task-curate", "--task", task_id, "--none", "--purpose",
             "测试夹具：无命中本任务的规则", "--json"],
            inputs=inputs, show=False)


def run_pty(argv, protocol=(), timeout=180, env=None):
    """在真实 PTY 下运行需要交互终端确认的入口。

    protocol: [(wait_for, reply[, before])]；先读到 wait_for 子串再写 reply，before 在写前调用。
    返回 (returncode, 合并输出文本)。repair/uninstall 的预览指纹确认在非 TTY 下现在会被拒。
    """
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


def content_digest(inputs=None):
    """当前任务交付内容摘要（双轴 notes 的 `content_digest` 绑定用；2026-12-02 盲审 #4）。"""
    _rc, parsed, _combined = run(["status", "--json"], inputs=inputs, show=False)
    facts = (parsed or {}).get("facts") or {}
    return ((facts.get("delivery") or {}).get("content_digest"))


AXES_PASS = {"standard": {"conclusion": "pass", "basis": "b"},
             "requirement": {"conclusion": "pass", "basis": "b"}}


def review_notes_skeleton(inputs=None, task_id=None):
    """取 `task-check --review-notes-draft` 的骨架（含 check_anchor/content_digest 预填）。"""
    _rc, status, _ = run(["status", "--json", "--short"], inputs=inputs, show=False)
    facts = (status or {}).get("facts") or {}
    semantic = (facts.get("binding") or {}).get("object") or {}
    # 实例绑定的会话：当前任务在 facts.task（binding 指向 run）；普通任务用 binding.object。
    task_id = (task_id or _LAST_AUTO_TASK
               or (facts.get("task") or {}).get("id")
               or (semantic.get("id") if semantic.get("kind") == "task" else None))
    if not task_id:
        # S1：没有默认指针时，夹具只有一个活动任务才可无歧义推断；多任务必须显式给。
        active = facts.get("active_tasks") or []
        if len(active) == 1:
            task_id = active[0].get("id")
    if not task_id:
        raise SystemExit("review_notes_skeleton: 未显式给 task_id 且无法唯一推断；请传 task_id")
    _rc2, draft, _ = run(["task-check", "--task", task_id, "--review-notes-draft", "--json"], inputs=inputs, show=False)
    skeleton = ((draft or {}).get("facts") or {}).get("draft") or {}
    if not skeleton.get("check_anchor"):
        raise SystemExit("review_notes_skeleton: draft 缺少 check_anchor")
    return skeleton


def write_notes(path, body=None, inputs=None, task_id=None):
    """按**当前检查锚点**写双轴结论文件并返回路径。

    双轴结论绑定整份检查锚点（内容 + 规划版本 + 验收 + spec 版本 + 基线/配置）：
    骨架由 `--review-notes-draft` 现算，夹具每次 Check 前重写；沿用旧文件会被
    摘要/锚点不符拒掉（2026-12-02 盲审 #4/#5）。
    """
    data = dict(review_notes_skeleton(inputs=inputs, task_id=task_id))
    data.update(body if body is not None else AXES_PASS)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return path


def bind_archive_fixture(task_id, decision_path, inputs=None, *, preview=None):
    """在用例展示/确认时取公开草稿的**预览身份**，保留用例自己的授权范围。

    草稿给出人确认时的逐路径内容身份（`commit_contents`）与集合级摘要；夹具只把自己的
    `choice=commit` 子集当作确认集合，用草稿里的预览身份重算该子集的摘要并写入 finish
    条目（并补结构化 `task`）。这样夹具既保持原来的授权范围，也不再依赖"执行时按工作树
    重新推导集合"的旧语义（2026-12-22 起正式入口要求新决定携带 `commit_contents`）。
    """
    sys.path.insert(0, LIB)
    from wflib import paths as _paths  # noqa: E402 — 夹具侧授权子集展开
    from wflib import tasks as _tasks  # noqa: E402 — 夹具侧预览身份

    argv = ["archive", "--task", task_id, "--draft", "--json"]
    if preview is None:
        rc, payload, output = run(argv, inputs=inputs, show=False)
    else:
        rc, payload = preview(argv)
        output = payload
    if rc:
        raise RuntimeError(f"archive fixture preview failed: {output}")
    finish = next(item for item in payload["facts"]["draft"] if item["choice"] == "finish")
    draft_contents = finish.get("commit_contents") or {}
    with open(decision_path, encoding="utf-8") as handle:
        entries = json.load(handle)
    authorized = []
    for entry in entries:
        if entry.get("choice") == "commit":
            for token in _tasks.subject_paths(entry.get("subject")):
                if not token:
                    continue
                if any(char in token for char in "*?["):
                    # 旧夹具用 glob 表达授权子集：按草稿确认集合展开成实际路径。
                    for path in sorted(draft_contents):
                        if _paths.match_path(token, path) and path not in authorized:
                            authorized.append(path)
                elif token not in authorized:
                    authorized.append(token)
    # 没有 commit 条目 = 用例没有收窄授权：沿用"提交全部待交付"的原意（草稿集合）。
    if not authorized:
        authorized = sorted(draft_contents)
    confirmed = {path: draft_contents[path] for path in authorized if path in draft_contents}
    task = _tasks.load_task(FIX, task_id)
    digest = _tasks._archive_confirmation(task or {"id": task_id, "check": {}}, confirmed)
    # 归档决定只接受 finish 条目（`choice=commit` 已被正式入口拒绝）：夹具的 commit
    # 条目只用于表达它自己的授权子集，上面的 confirmed 已把它翻译成确认集合，写文件时移除。
    kept = [entry for entry in entries if entry.get("choice") != "commit"]
    for entry in kept:
        if entry.get("choice") == "finish":
            entry["task"] = task_id
            entry["commit_contents"] = confirmed
            entry["object_digest"] = digest if digest is not None else finish["object_digest"]
    with open(decision_path, "w", encoding="utf-8") as handle:
        json.dump(kept, handle, ensure_ascii=False, indent=2)
    return decision_path


def run(args, inputs=None, show=True):
    """跑一次公开 CLI：`inputs` 走信封；会话身份参数已随机制退役。"""
    args = [str(item) for item in args]
    if args and args[0] == "task-new":
        _ensure_fixture_governance()
    _auto_task(args)
    global _LAST_AUTO_TASK
    if "--task" in args:
        _idx = args.index("--task")
        if _idx + 1 < len(args):
            _LAST_AUTO_TASK = args[_idx + 1]
    _auto_declare_no_specs(args, inputs)
    merged = {}
    if os.environ.get("WF_INPUTS"):
        merged.update(json.loads(os.environ["WF_INPUTS"]))
    merged.update(inputs or {})
    payload = json.dumps(envelope(merged), ensure_ascii=False)
    proc = subprocess.run([PYTHON, WF] + args, input=payload, capture_output=True, text=True)
    out = proc.stdout.strip()
    parsed = None
    try:
        parsed = json.loads(out) if out.startswith("{") else None
    except ValueError:
        parsed = None
    if show:
        print(f"$ wf.py {' '.join(args)}  -> exit={proc.returncode}")
        if parsed:
            print(json.dumps(parsed, ensure_ascii=False, indent=2)[:2400])
        else:
            print(out[:2000])
        if proc.stderr.strip() and (proc.returncode != 0 or os.environ.get("WF_DEBUG")):
            print("STDERR:", proc.stderr.strip()[-3000:])
    combined = out + (("\nSTDERR:\n" + proc.stderr.strip()) if proc.stderr.strip() else "")
    return proc.returncode, parsed, combined


if __name__ == "__main__":
    run(sys.argv[1:])
