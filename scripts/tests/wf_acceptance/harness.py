#!/usr/bin/env python3
"""wf_acceptance.harness — 独立公开入口验收的驱动层（唯一基础设施）。

存在理由（与 `scripts/tests/wf_runtime/full/wfdrive.py` 的分工）：

- `wfdrive` 是**机制回归**夹具：它知道内部形状、`library_source`、模板槽位，
  并允许套件按需补齐步骤，因此它不能证明"普通 agent 只靠部署后的公开命令能走通"。
- 本模块只做**真实用户会做的三件事**：准备一个业务项目与 Git 环境、调用部署后的
  公开 CLI（`<项目>/.wf/bin/wf.py`）、写下人的答复（决定草稿里人该填的语义字段）。

禁止事项（验收脚本自身违反即为验收缺陷）：

1. 不 `import wflib`：业务判定只允许通过公开 CLI 的 JSON 输出取得。
2. 不直接读写 `.wf/tasks/**`、`.wf/run*/**` 等内部记录推进状态。
3. 不预先计算批准/归档摘要：摘要一律取 CLI `--draft` 回显的文件字段。
4. 不用 `wfdrive` 的自动补步骤；本模块不提供"补齐到某阶段"的跳步能力。

测试环境允许准备的内容（等价于现实中的人与宿主）：业务代码、Git 提交、
人的决定原话（`quote`/`source`/`reason`）。
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
PAYLOAD = os.path.join(REPO, "docs", "workflows", "wf", "payload")
# 默认仍是仓库冻结发行树；作者侧临时候选发行验收可用环境变量覆盖发行根，
# 使 `--deploy release` 经真实 install.py 安装指定候选（不影响默认行为与生产代码）。
RELEASE_ROOT = (os.environ.get("WF_ACCEPTANCE_RELEASE_ROOT")
                or os.path.join(REPO, "docs", "workflows", "wf-release"))
DEV_DEPLOY = os.path.join(REPO, "scripts", "wf-dev-deploy.py")

# 运行时来源只有三种，验收必须能**明确指定**是哪一种（0.0.80 轮的 T01）：
# - dev：当前源码候选（`docs/workflows/wf/payload`）；
# - release：当前发行树（`docs/workflows/wf-release`，可能已随版本 bump 前进）；
# - wf-vX.Y.Z：**指定历史基线**，按作者侧不可变来源清单（明确提交身份 + 发行树摘要）
#   在隔离 Git 副本里准备；不依赖本地 tag（tag 会随发行轮转/删除而失效），也不把当前
#   release 动态回退成旧版本。
# 历史来源不读写当前作者仓库的工作树或历史：只 `git clone` 已提交对象到系统临时目录。
HISTORICAL_TAG_PREFIX = "wf-v"
HISTORICAL_SOURCES_FILE = os.path.join(
    REPO, "scripts", "tests", "wf_acceptance", "historical_sources.json")
_TAG_SOURCES = {}


def is_historical_tag(value):
    """`wf-vX.Y.Z` 形式的历史基线标签（必须登记在不可变来源清单里，解析时核）。"""
    if not isinstance(value, str) or not value.startswith(HISTORICAL_TAG_PREFIX):
        return False
    version = value[len(HISTORICAL_TAG_PREFIX):]
    parts = version.split(".")
    return len(parts) == 3 and all(part.isdigit() for part in parts)


def _git_capture(args, cwd):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败（{cwd}）：{done.stderr.strip()}")
    return done.stdout.strip()


def release_tree_digest(source):
    """发行树的确定性内容摘要：`mode:相对路径:文件sha256` 逐行排序后求 sha256。"""
    import hashlib

    entries = []
    for base, dirs, names in os.walk(source):
        dirs.sort()
        names.sort()
        for name in names:
            full = os.path.join(base, name)
            relative = os.path.relpath(full, source).replace(os.sep, "/")
            if os.path.islink(full):
                mode = "120000"
                data = os.readlink(full).encode("utf-8")
            else:
                mode = "100755" if os.stat(full).st_mode & 0o111 else "100644"
                with open(full, "rb") as handle:
                    data = handle.read()
            entries.append(f"{mode}:{relative}:{hashlib.sha256(data).hexdigest()}")
    entries.sort()
    return "sha256:" + hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest()


def _historical_sources():
    path = HISTORICAL_SOURCES_FILE
    if not os.path.isfile(path):
        raise RuntimeError(
            f"历史来源清单缺失：{path}（不会静默跳过或拿当前 release 顶替旧版本）")
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    sources = payload.get("sources") if isinstance(payload, dict) else None
    if not isinstance(sources, dict):
        raise RuntimeError(f"历史来源清单格式无效：{path}")
    return sources


def historical_source(tag):
    """指定历史基线的**发行根**（隔离 clone + 提交/发行树摘要校验），带进程内缓存。

    只按不可变清单解析：必须登记明确的提交身份与发行树摘要；clone 的 HEAD 恰等于
    登记的提交；检出树等于登记的 Git 发行树对象；文件内容摘要等于登记摘要；发行清单
    的 version 与 tag 一致；发行根带 `install.py`。任一不成立即驱动错误，不静默降级，
    也不以缺失 tag 为由跳过或用当前发行树替身。
    """
    cached = _TAG_SOURCES.get(tag)
    if cached:
        return cached
    if not is_historical_tag(tag):
        raise RuntimeError(f"不是历史基线 tag：{tag!r}")
    sources = _historical_sources()
    entry = sources.get(tag)
    if not isinstance(entry, dict):
        raise RuntimeError(
            f"历史来源 {tag} 未登记在不可变清单中：不会用当前 release 或 tag 猜测替代")
    expected = str(entry.get("commit") or "").strip()
    expected_tree = str(entry.get("release_tree") or "").strip()
    expected_digest = str(entry.get("release_tree_digest") or "").strip()
    if not expected or not expected_digest:
        raise RuntimeError(f"历史来源 {tag} 的清单条目缺少提交身份或发行树摘要：{entry}")
    try:
        _git_capture(["cat-file", "-e", f"{expected}^{{commit}}"], REPO)
    except RuntimeError as exc:
        raise RuntimeError(
            f"历史来源 {tag} 的提交 {expected} 在当前仓库对象库中不可用："
            f"不会回退到本地 tag 或动态 release（{exc}）") from exc
    base = tempfile.mkdtemp(prefix=f"wf-accept-src-{tag}-")
    atexit.register(shutil.rmtree, base, True)
    _git_capture(["clone", "--quiet", "--no-hardlinks", REPO, base], REPO)
    _git_capture(["checkout", "--quiet", expected], base)
    actual = _git_capture(["rev-parse", "HEAD"], base)
    if actual != expected:
        raise RuntimeError(f"历史来源 clone 的 HEAD 不是 {tag} 的登记提交：{actual} != {expected}")
    # 只在隔离副本里按登记提交准备发行引用：作者仓库的 tag 可能已被删除/轮转，安装器
    # 仍需要本地 refs/tags/wf-vX.Y.Z；该 ref 从不可变清单的提交生成，不依赖作者 repo 的 tag。
    version_tag = f"{HISTORICAL_TAG_PREFIX}{entry.get('version') or tag[len(HISTORICAL_TAG_PREFIX):]}"
    if version_tag != tag:
        raise RuntimeError(f"历史来源清单 {tag} 的 version 字段不一致：{entry.get('version')!r}")
    _git_capture(["tag", "-f", tag, expected], base)
    if _git_capture(["rev-parse", f"refs/tags/{tag}^{{commit}}"], base) != expected:
        raise RuntimeError(f"历史来源 {tag} 的隔离副本 tag 未指向登记提交")
    actual_tree = _git_capture(["rev-parse", "HEAD:docs/workflows/wf-release"], base)
    if expected_tree and actual_tree != expected_tree:
        raise RuntimeError(
            f"历史来源 {tag} 的发行树对象不一致：{actual_tree} != {expected_tree}")
    source = os.path.join(base, "docs", "workflows", "wf-release")
    manifest = os.path.join(source, "wf-release.json")
    if not os.path.isfile(os.path.join(source, "install.py")) or not os.path.isfile(manifest):
        raise RuntimeError(f"历史来源 {tag} 没有完整发行根：{source}")
    actual_digest = release_tree_digest(source)
    if actual_digest != expected_digest:
        raise RuntimeError(
            f"历史来源 {tag} 的发行树摘要不一致：{actual_digest} != {expected_digest}")
    with open(manifest, "r", encoding="utf-8") as handle:
        version = json.load(handle).get("version")
    if f"{HISTORICAL_TAG_PREFIX}{version}" != tag:
        raise RuntimeError(
            f"历史来源 {tag} 的发行清单版本不一致：{version!r}（发行根 {source}）")
    _TAG_SOURCES[tag] = source
    return source

_CANDIDATE_RELEASE = {}


def candidate_release_source():
    """把当前源码候选按真实发行构建脚本打成临时发行根，并建本地提交与 tag。

    历史升级验收必须走真实安装器升级流程（`install.py --upgrade`），不能只替换运行时
    文件；候选源码没有登记发行树时，用作者侧 build-wf-release.py 构建临时发行根。
    """
    cached = _CANDIDATE_RELEASE.get("source")
    if cached:
        return cached
    import importlib.util

    script = os.path.join(REPO, "scripts", "build-wf-release.py")
    spec = importlib.util.spec_from_file_location("wf_accept_build_release", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    version = module.readme_target_version()
    root = tempfile.mkdtemp(prefix="wf-accept-candidate-release-")
    atexit.register(shutil.rmtree, root, True)
    module.build(version, root)
    for argv in (["init", "-q"], ["config", "user.email", "test@example.com"],
                 ["config", "user.name", "tester"], ["add", "-A"],
                 ["commit", "-qm", "candidate release"], ["tag", f"wf-v{version}"]):
        done = subprocess.run(["git", *argv], cwd=root, capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(f"candidate release git {argv[0]} 失败：{done.stderr.strip()}")
    result = (root, f"refs/tags/wf-v{version}")
    _CANDIDATE_RELEASE["source"] = result
    return result


def upgrade_project(project, deploy):
    """按指定来源走真实安装器升级流程（预览 → 指纹 → --apply）。"""
    if deploy == "dev":
        source, ref = candidate_release_source()
    elif deploy == "release":
        source = RELEASE_ROOT
        version = _release_version(source)
        ref = f"refs/tags/wf-v{version}"
    elif is_historical_tag(deploy):
        source = historical_source(deploy)
        version = _release_version(source)
        ref = f"refs/tags/wf-v{version}"
    else:
        raise RuntimeError(f"未知升级来源：{deploy}")
    install = os.path.join(source, "install.py")
    if not os.path.isfile(install):
        raise RuntimeError(f"升级来源缺少 install.py：{source}")
    base = [TOOL_PYTHON, install, "--target", project.root, "--source", source,
            "--release-ref", ref, "--upgrade"]
    preview = project.run_tool(base + ["--json"])
    preview_text = (preview.stdout or "").strip()
    try:
        preview_payload = json.loads(preview_text)
    except ValueError as exc:
        raise RuntimeError(f"升级预览 --json 不是单一 JSON：{exc}; stdout={preview_text[:600]!r}") from exc
    if preview.returncode != 0 or preview_payload.get("code") != "WF_OK":
        raise RuntimeError(
            f"升级预览失败：rc={preview.returncode} code={preview_payload.get('code')} "
            f"stdout={preview_text[:1200]} stderr={(preview.stderr or '')[:400]}")
    fingerprint = (preview_payload.get("facts") or {}).get("preview_fingerprint")
    if not fingerprint:
        raise RuntimeError(f"升级预览未回显预览指纹：{preview_text[:800]}")
    applied = project.run_tool(base + ["--apply", "--preview-digest", fingerprint, "--json"])
    applied_text = (applied.stdout or "").strip()
    try:
        applied_payload = json.loads(applied_text)
    except ValueError as exc:
        raise RuntimeError(f"升级应用 --json 不是单一 JSON：{exc}; stdout={applied_text[:600]!r}") from exc
    if applied.returncode != 0 or applied_payload.get("code") != "WF_OK":
        raise RuntimeError(
            f"升级应用失败：rc={applied.returncode} code={applied_payload.get('code')} "
            f"stdout={applied_text[:1200]} stderr={(applied.stderr or '')[:400]}")
    return project


# SUT（被测 wf.py）与工具（部署/构建）分解释器：与 wfdrive 同一既定决策。
# 同解释器会把 session l2 anchor 推出 harness 之外，改变被测语义。
SUT_PYTHON = os.environ.get("WF_SUT_PYTHON") or "/usr/bin/python3"
TOOL_PYTHON = sys.executable

DEFAULT_TIMEOUT = 300
TIER_EXIT = {"pass": 0, "blocked": 1, "needs_decision": 2}


class AcceptanceFailure(AssertionError):
    """验收断言失败（与被测系统无关的驱动失败用 RuntimeError）。"""


def fail(message):
    raise AcceptanceFailure(message)


def check(condition, message):
    if not condition:
        raise AcceptanceFailure(message)


def expect_equal(actual, expected, field):
    if actual != expected:
        raise AcceptanceFailure(f"{field}: 期望 {expected!r}，实际 {actual!r}")


# ---------------------------------------------------------------- CLI 调用


class Result:
    """一次公开 CLI 调用的结果（只来自进程输出）。"""

    def __init__(self, argv, returncode, stdout, stderr, payload):
        self.argv = argv
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.payload = payload or {}

    @property
    def code(self):
        return self.payload.get("code")

    @property
    def tier(self):
        return self.payload.get("tier")

    @property
    def next(self):
        return self.payload.get("next")

    @property
    def facts(self):
        return self.payload.get("facts") or {}

    @property
    def object(self):
        return self.payload.get("object") or {}

    @property
    def position(self):
        return self.payload.get("position") or {}

    @property
    def warnings(self):
        return self.payload.get("warnings") or []

    def fact(self, key, default=None):
        return self.facts.get(key, default)

    def text(self):
        return json.dumps(self.payload, ensure_ascii=False, sort_keys=True)

    def __repr__(self):
        return f"<Result {self.code} rc={self.returncode} argv={self.argv}>"


class Project:
    """一个真实目标项目：目录 + Git + 部署后的 `.wf/` 运行时。"""

    def __init__(self, root, deploy="dev"):
        self.root = os.path.abspath(root)
        self.deploy = deploy
        self.calls = []

    # -- 路径 ---------------------------------------------------------
    def path(self, *parts):
        return os.path.join(self.root, *parts)

    # -- 进程 ---------------------------------------------------------
    def run_tool(self, argv, cwd=None, env=None, timeout=DEFAULT_TIMEOUT):
        merged = dict(os.environ)
        for key in ("WF_TEST_SCOPE_ROOT", "WF_FIX", "WF_RESULTS_DIR"):
            merged.pop(key, None)
        if env:
            merged.update(env)
        return subprocess.run(argv, cwd=cwd or self.root, env=merged,
                              capture_output=True, text=True, timeout=timeout)

    def git(self, *args, check_ok=True):
        done = subprocess.run(["git", "-c", "user.email=test@example.com",
                               "-c", "user.name=tester", *args],
                              cwd=self.root, capture_output=True, text=True)
        if check_ok and done.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} 失败：{done.stderr.strip()}")
        return done

    def wf(self, *args, expect="pass", allow=(), cwd=None, timeout=DEFAULT_TIMEOUT, env=None):
        """调用公开 CLI（`--json` 恒开）。`expect` 是期望的 code 或 tier 档。"""
        argv = [SUT_PYTHON, self.wf_path(), *args, "--json"]
        done = self.run_tool(argv, cwd=cwd, timeout=timeout, env=env)
        payload = _parse_payload(done.stdout)
        result = Result(list(args), done.returncode, done.stdout, done.stderr, payload)
        self.calls.append(result)
        if expect is not None:
            accepted = [expect] if isinstance(expect, str) else list(expect)
            accepted = list(accepted) + list(allow)
            ok = result.code in accepted or result.tier in accepted
            if not ok:
                raise AcceptanceFailure(
                    "调用未达到期望档位：`wf.py %s`\n期望: %s\n实际: code=%s tier=%s rc=%s"
                    "\nnext: %s\nfacts: %s\nstderr: %s" % (
                        " ".join(args), accepted, result.code, result.tier,
                        result.returncode, result.next,
                        json.dumps(result.facts, ensure_ascii=False)[:2500],
                        (done.stderr or "").strip()[:800]))
        return result

    def wf_path(self):
        return os.path.join(self.root, ".wf", "bin", "wf.py")

    # -- 人的决定输入 -------------------------------------------------
    def fill_draft(self, rel_path, quote, source="human:tester", reason="接受该草案",
                   entries=None):
        """填写 CLI 自己落盘的决定草稿里"人该填的语义字段"（TODO → 明确答复）。

        摘要/路径/条目一律来自 CLI 的 `--draft --out`；本函数不计算任何摘要。
        """
        target = rel_path if os.path.isabs(rel_path) else self.path(rel_path)
        with open(target, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list) or not data:
            fail(f"决定草稿不是非空数组：{target}")
        for index, entry in enumerate(data):
            if not isinstance(entry, dict):
                fail(f"决定草稿第 {index} 项不是对象：{target}")
            entry_reason = reason
            if entries and index < len(entries):
                entry_reason = entries[index] or reason
            for key, value in list(entry.items()):
                if isinstance(value, str) and value.startswith("TODO"):
                    if key == "source":
                        entry[key] = source
                    elif key == "reason":
                        entry[key] = entry_reason
                    else:
                        fail(f"决定草稿里有未处理的 TODO 字段 {key}：{target}")
            if entry.get("source") in (None, "") or entry.get("source") == "human:<来源>":
                entry["source"] = source
            if entry.get("reason") in (None, ""):
                entry["reason"] = entry_reason
            entry.setdefault("quote", quote)
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        return target

    def assert_no_todo(self, rel_path):
        target = rel_path if os.path.isabs(rel_path) else self.path(rel_path)
        with open(target, "r", encoding="utf-8") as handle:
            text = handle.read()
        check("TODO" not in text, f"决定草稿仍有 TODO：{target}")


def _parse_payload(stdout):
    """严格解析整个 stdout（CLI 的 `--json` 输出必须是单一 JSON，不接受末行 JSON）。"""
    text = (stdout or "").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except ValueError as exc:
        raise AcceptanceFailure(f"CLI --json 输出不是单一可解析 JSON：{exc}; stdout={text[:400]!r}")
    if not isinstance(parsed, dict) or "code" not in parsed:
        raise AcceptanceFailure(f"CLI --json 输出不是含 code 的 JSON 对象：{text[:400]!r}")
    return parsed


# ---------------------------------------------------------------- 部署


def create_project(root, name="proj", files=None, deploy="dev", git=True):
    """新建业务项目：写业务文件 → git 提交 → 部署 wf 运行时（部署是宿主动作）。"""
    target = os.path.join(root, name)
    os.makedirs(target, exist_ok=True)
    for rel, content in (files or {}).items():
        full = os.path.join(target, rel)
        os.makedirs(os.path.dirname(full) or target, exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)
    project = Project(target, deploy=deploy)
    if git:
        project.git("init", "-q")
        os.makedirs(os.path.join(target, ".git", "info"), exist_ok=True)
        # 每个测试项目使用项目本地身份与空的 excludesfile：不继承宿主的全局
        # `core.excludesFile`（例如宿主可能 `*.log` 全忽略），让"默认安装"的 Git
        # 忽略环境可复现。需要验证忽略 check-logs 的场景在项目内显式配置。
        project.git("config", "user.email", "test@example.com")
        project.git("config", "user.name", "tester")
        empty_excludes = os.path.join(target, ".git", "info", "wf-empty-excludes")
        with open(empty_excludes, "w", encoding="utf-8"):
            pass
        project.git("config", "core.excludesFile", empty_excludes)
        # Python 业务测试运行产生的字节码缓存不属于交付面；这是测试夹具的业务环境，
        # 与 check-logs 的忽略口径无关（后者由具体场景显式设置并核实）。
        with open(os.path.join(target, ".git", "info", "exclude"), "a",
                  encoding="utf-8") as handle:
            handle.write("**/__pycache__/\n*.pyc\n")
        project.git("add", "-A")
        project.git("commit", "-qm", "initial import")
    _deploy(project)
    return project


def _deploy(project):
    if project.deploy == "dev":
        done = project.run_tool([TOOL_PYTHON, DEV_DEPLOY, "--target", project.root,
                                 "--confirm"])
        if done.returncode != 0:
            raise RuntimeError("开发态部署失败：\n%s\n%s" %
                               (done.stdout[-2000:], done.stderr[-2000:]))
        return
    if project.deploy == "release" or is_historical_tag(project.deploy):
        source = RELEASE_ROOT if project.deploy == "release" else historical_source(project.deploy)
        install = os.path.join(source, "install.py")
        if not os.path.isfile(install):
            raise RuntimeError(f"发行根缺少 install.py：{source}")
        version = _release_version(source)
        tag = f"refs/tags/wf-v{version}"
        if is_historical_tag(project.deploy) and tag != f"refs/tags/{project.deploy}":
            raise RuntimeError(
                f"部署来源 {project.deploy} 的清单版本推导出不一致的 tag：{tag}")
        done = project.run_tool([TOOL_PYTHON, install, "--target", project.root,
                                 "--release-ref", tag,
                                 "--source", source, "--confirm"])
        if done.returncode != 0:
            raise RuntimeError("发行安装失败：\n%s\n%s" %
                               (done.stdout[-2000:], done.stderr[-2000:]))
        return
    raise RuntimeError(f"未知部署方式：{project.deploy}")


def _release_version(source=None):
    manifest = os.path.join(source or RELEASE_ROOT, "wf-release.json")
    with open(manifest, "r", encoding="utf-8") as handle:
        return json.load(handle)["version"]


# ---------------------------------------------------------------- 业务步骤


def plan_block(touch_paths, acceptance, verifications):
    """PRD 机读块（普通 agent 写 PRD 的产物，不是内部记录）。"""
    payload = {
        "schema_version": 1,
        "touch_paths": list(touch_paths),
        "acceptance": list(acceptance),
        "verifications": list(verifications),
    }
    return ("<!-- wf-plan:v1 -->\n````json\n"
            + json.dumps(payload, ensure_ascii=False, indent=2)
            + "\n````\n")


def prd(title, goal, scope, approach, non_goals, block, questions=""):
    return f"""# {title}

## 目标

{goal}

## 范围与触碰面

{scope}

## 方案说明

{approach}

## 不做项

{non_goals}

## 机读块

{block}
## 待决问题

{questions}
"""


def task_dir(project, created):
    directory = created.fact("directory")
    check(directory, "task-new 未回显 facts.directory")
    return directory


def write_prd(project, created, text):
    directory = task_dir(project, created)
    target = os.path.join(directory, "prd.md")
    with open(project.path(target), "w", encoding="utf-8") as handle:
        handle.write(text)
    return target


def approve(project, task_id, quote="批准该规划", source="human:tester",
            reason="接受该方案", draft_name="approve.json", extra_args=()):
    """人的批准：`--draft --out`（CLI 算摘要）→ 填语义字段 → `--from-draft`。"""
    rel = f".wf/.runtime/drafts/{task_id}/{draft_name}"
    draft = project.wf("task-approve", "--task", task_id, "--draft", "--out", rel,
                       *extra_args)
    path = project.fill_draft(draft.fact("written") or rel, quote, source=source,
                              reason=reason)
    return project.wf("task-approve", "--task", task_id, "--from-draft", path,
                      "--quote", quote, "--source", source)


def archive(project, task_id, quote="确认收工", source="human:tester",
            reason="按草稿处置", draft_name="finish.json", extra_args=()):
    rel = f".wf/.runtime/drafts/{task_id}/{draft_name}"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel,
                       *extra_args)
    path = project.fill_draft(draft.fact("written") or rel, quote, source=source,
                              reason=reason)
    return project.wf("archive", "--task", task_id, "--from-draft", path,
                      "--quote", quote, "--source", source)


def baseline_apply(project, task_id, files, quote="批准基线内容", source="human:tester",
                   reason="按提案写入基线/配置/spec"):
    joined = ",".join(files)
    rel = f".wf/.runtime/drafts/{task_id}/baseline.json"
    preview = project.wf("baseline-apply", "--task", task_id, "--files", joined,
                         "--preview", "--out", rel)
    path = project.fill_draft(preview.fact("written") or rel, quote, source=source,
                              reason=reason)
    return project.wf("baseline-apply", "--task", task_id, "--files", joined,
                      "--decision", path)


# ------------------------------------------------- 双轴内部审查 / 审查轮次


def review_notes(project, task_id, standard, requirement, name="notes.json"):
    """双轴内部审查结论：骨架由入口生成（锚点/摘要预填），只填两轴结论。"""
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    project.wf("task-check", "--task", task_id, "--review-notes-draft",
               "--out", rel, "--force")
    path = project.path(rel)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["standard"] = {"conclusion": "pass", "basis": standard}
    data["requirement"] = {"conclusion": "pass", "basis": requirement}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return path


def observation_decision(project, task_id, observed_paths,
                        reason="实现复核：金额只走同一计价入口，没有第二套算术",
                        name="decision.json"):
    """直接验收项（observation_allowed）的决定：骨架由入口生成，只填人的声明面。

    观察证据的摘要由 Check 按路径机械算出（AI 只给 paths）；这里不预算任何摘要。
    """
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    project.wf("task-check", "--task", task_id, "--decision-draft", "--out", rel, "--force")
    path = project.path(rel)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else [data]
    if not entries:
        fail("task-check --decision-draft 没有给出任何条目")
    for entry in entries:
        if not isinstance(entry, dict):
            fail(f"决定骨架条目不是对象：{entry!r}")
        entry["choice"] = "passed"
        entry["source"] = "ai:observation"
        entry["reason"] = reason
        if isinstance(entry.get("observation"), dict):
            entry["observation"]["paths"] = list(observed_paths)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2, sort_keys=True)
    return rel


def authorize_export(project, task_id, quote="同意把本轮 diff/需求/测试结果交给审查会话",
                     by="human:tester"):
    """人对外发范围的确认（K6）：复杂任务发起审查前的前置。"""
    rel = f".wf/.runtime/drafts/{task_id}/export.json"
    path = project.path(rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"choice": "export", "task": task_id, "paths": [], "quote": quote,
                    "by": by, "at": "2026-12-13T00:00:00Z", "source": "user-declared",
                    "reason": "复杂任务需要独立审查",
                    "materials": ["diff", "requirement", "test_results"]}],
                  handle, ensure_ascii=False, indent=2)
    return project.wf("authorize", "record", "--task", task_id, "--file", rel)


def review_context(project, task_id, agent="reviewer-a", round_no=None):
    args = ["review-context", "--task", task_id, "--as", agent]
    if round_no is not None:
        args += ["--round", str(round_no)]
    context = project.wf(*args)
    return context.fact("round"), context.fact("report_path")


def write_review_report(report_path, task_id, round_no, verdict="pass",
                        findings=None, axes=None):
    """reviewer 会话的产物：按 `review-context` 给的骨架填结论（不另造头/字段）。"""
    with open(report_path, "r", encoding="utf-8") as handle:
        text = handle.read()
    start = text.index("```json") + len("```json")
    end = text.index("```", start)
    data = json.loads(text[start:end])
    data["verdict"] = verdict
    data["findings"] = list(findings or [])
    if axes is not None:
        data["axes"] = axes
    else:
        for key in list(data.get("axes") or {}):
            data["axes"][key] = {"conclusion": "pass", "basis": "按材料包与 PRD 核对",
                                 "sources": ["materials"]}
    body = (text[:text.index("<!-- wf-review-agent")]
            + "<!-- wf-review-agent:v1 status=done -->\n"
            + text[text.index("<!-- wf-review-report"):start]
            + json.dumps(data, ensure_ascii=False, indent=1)
            + text[end:])
    with open(report_path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return report_path


def review_round(project, task_id, agent="reviewer-a", verdict="pass", findings=None,
                 main_verdict="pass", main_findings=None, adopt=None,
                 implementation_cli="dsh"):
    """完整一轮：launch → reviewer 报告 → import → 主会话复核 → decide。

    人/agent 的分工在现实中是三个会话；这里用同一个驱动，但每一步都走公开入口。
    """
    launch = project.wf("review-launch", "--task", task_id,
                        "--implementation-cli", implementation_cli)
    round_no = launch.fact("round")
    _, report_path = review_context(project, task_id, agent=agent, round_no=round_no)
    write_review_report(report_path, task_id, round_no, verdict=verdict,
                        findings=findings)
    project.wf("lint", "report", "--file", report_path, "--task", task_id)
    project.wf("review-import", "--task", task_id, "--round", str(round_no))

    rel = f".wf/.runtime/drafts/{task_id}/main-review-{round_no}.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review-draft", rel, "--force")
    path = project.path(rel)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["adopt"] = adopt if adopt is not None else "all"
    data["verdict"] = main_verdict
    for key in list(data.get("axes") or {}):
        data["axes"][key] = {"conclusion": "pass", "basis": "主会话按材料与仓库复核",
                             "sources": ["main", agent]}
    if main_findings:
        data["findings"] = list(main_findings)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                      "--main-review", rel)



# ---------------------------------------------------------------- 场景框架


class Scenario:
    def __init__(self, name, title, fn):
        self.name = name
        self.title = title
        self.fn = fn

    def __call__(self, env):
        return self.fn(env)


class Environment:
    """一次运行的环境：独占临时根，场景之间不共享项目。"""

    def __init__(self, root=None, deploy="dev", keep=False):
        self.root = os.path.abspath(root or tempfile.mkdtemp(prefix="wf-accept-"))
        self.deploy = deploy
        self.keep = keep
        self._counter = 0

    def project(self, files=None, name=None):
        self._counter += 1
        name = name or f"p{self._counter}"
        return create_project(self.root, name=name, files=files, deploy=self.deploy)

    def cleanup(self):
        if not self.keep and os.path.isdir(self.root):
            shutil.rmtree(self.root, ignore_errors=True)


def run_scenario(scenario, env):
    try:
        detail = scenario(env)
        return {"name": scenario.name, "title": scenario.title, "status": "pass",
                "detail": detail or ""}
    except AcceptanceFailure as exc:
        return {"name": scenario.name, "title": scenario.title, "status": "fail",
                "detail": str(exc)}
    except Exception as exc:  # noqa: BLE001 — 驱动缺陷与被测缺陷分开报告
        return {"name": scenario.name, "title": scenario.title, "status": "error",
                "detail": f"{exc}\n{traceback.format_exc()}"}


def run_scenario_process(payload):
    """并行运行器的工作进程入口：每个场景独占自己的临时根。

    场景之间不共享项目目录；单独进程同时隔离 `os.environ`（例如 N05 需要临时移除
    Git 身份变量）和进程级缓存，避免串行/并发语义漂移。
    """
    import importlib

    name, base_root, deploy, keep = payload
    scenarios_mod = importlib.import_module("wf_acceptance.scenarios")
    scenario = next((item for item in scenarios_mod.REGISTRY if item.name == name), None)
    if scenario is None:
        return {"name": name, "title": name, "status": "error",
                "detail": f"unknown scenario: {name}"}
    env = Environment(root=os.path.join(base_root, name), deploy=deploy, keep=keep)
    try:
        return run_scenario(scenario, env)
    finally:
        env.cleanup()
