#!/usr/bin/env python3
"""wf.py — 引导层（实现稿 §2.1、§3、机制稿 §8.2）。

固定顺序：定位目标 → 转交 repair/uninstall → 执行器解析 → 移交语义层。
仅使用标准库；**不导入** wflib。
"""

from __future__ import annotations

import datetime
import fcntl
import json
import os
import re
import shutil
import stat
import subprocess
import time
import sys

MIN_VERSION = (3, 11)
HOST_CONFIG_REL = (".wf", "config.json")


def fail(code, facts, exit_hint, json_mode=False, exit_code=1, tier="blocked"):
    payload = {
        "tier": tier,
        "code": code,
        "object": None,
        "position": {
            "scope": None,
            "phase": None,
            "step_id": None,
            "task_id": None,
            "action_id": None,
            "action_state": None,
        },
        "next": exit_hint,
        "facts": facts,
        "exit": exit_hint,
        "prohibited_repairs": "不自动回退到低优先级解释器；不猜项目根",
        "warnings": [],
    }
    if json_mode:
        sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(f"BLOCKED  {code}\n")
        sys.stdout.write(f"事实: {json.dumps(facts, ensure_ascii=False, sort_keys=True)}\n")
        sys.stdout.write(f"出口: {exit_hint}\n")
    sys.stdout.flush()
    return exit_code


_INVALID_CONFIG = object()


def _config_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"non-finite number: {value}")


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle, object_pairs_hook=_config_pairs, parse_constant=_invalid_constant)
            return payload if isinstance(payload, dict) else _INVALID_CONFIG
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return _INVALID_CONFIG


def user_dir():
    return os.path.join(os.path.expanduser("~"), ".wf")


def global_config_path():
    return os.path.join(user_dir(), HOST_CONFIG_REL[1])


def strip_project_flag(argv):
    """移除 `--project <abs>`，返回 (argv, project 或 None)。"""
    rest = []
    project = None
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--project":
            if index + 1 >= len(argv):
                return None, "missing value"
            project = argv[index + 1]
            index += 2
            continue
        if token.startswith("--project="):
            project = token.split("=", 1)[1]
            index += 1
            continue
        rest.append(token)
        index += 1
    return rest, project


def script_root():
    """脚本位于 `<root>/.wf/bin/wf.py` 时返回 `<root>`；其他位置返回 None。"""
    script = os.path.realpath(__file__)
    if os.path.basename(os.path.dirname(script)) != "bin" or os.path.basename(
        os.path.dirname(os.path.dirname(script))
    ) != ".wf":
        return None
    return os.path.dirname(os.path.dirname(os.path.dirname(script)))


def locate_project(argv):
    """返回 (root, rest, error)。

    `--project` 可选：缺省先按脚本自身安装位置解析项目根；脚本不在 `.wf/bin/` 布局里
    （重取/复制出来的入口）时用当前目录。两种缺省都要通过下面的 `.wf/` 布局核对。
    """
    rest, project = strip_project_flag(argv)
    if rest is None:
        return None, None, ("--project 缺路径值", "WF_PATH_INVALID")
    if project is not None:
        if not os.path.isabs(project) or not os.path.isdir(project):
            return None, None, ("--project 必须是已存在的绝对目录", "WF_PATH_INVALID")
        root = os.path.realpath(project)
    else:
        root = script_root() or os.path.realpath(os.getcwd())
    missing = []
    if not os.path.isdir(os.path.join(root, ".wf")):
        missing.append(".wf/")
    if not os.path.isfile(os.path.join(root, ".wf", "bin", "wf.py")):
        missing.append(".wf/bin/wf.py")
    if missing:
        return None, None, (f"layout or target unconfirmed: missing {missing}", "WF_CAPABILITY_UNAVAILABLE")
    return root, rest, None


def probe_version(candidate, retries=1):
    """探测解释器 `--version` 输出（非 Python → None）。

    瞬时 OSError（fork/资源不足）重试一次；仍失败时返回 None（调用方按
    "探测不可用"处理，不与"版本失配"混为一谈——2026-12-01 第四轮盲审 #5：
    此前 OSError 直接 None，executor_ready 把 None 当失配，瞬时故障被当成
    解释器失效误阻断）。
    """
    for attempt in range(retries + 1):
        try:
            result = subprocess.run([candidate, "--version"], capture_output=True, text=True, check=False)
        except OSError:
            if attempt < retries:
                continue
            return None
        if result.returncode:
            return None
        text = (result.stdout or "") + (result.stderr or "")
        match = re.search(r"Python\s+(\d+)\.(\d+)(?:\.(\d+))?", text)
        if not match:
            return None
        return text.strip()
    return None


def version_tuple(text):
    match = re.search(r"Python\s+(\d+)\.(\d+)", text or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def project_config_path(root):
    return os.path.join(root, ".wf", "project-config.json")


def candidate_path(root, config_value):
    """项目配置的绝对启动路径；必须在项目根内（仅标准 venv 链接可指向项目外）。"""
    if not isinstance(config_value, str) or not config_value or "\0" in config_value:
        return None, ("python_executable must be a non-empty absolute path",
                      "WF_EXECUTOR_UNCONFIRMED")
    if not os.path.isabs(config_value):
        return None, ("project python_executable must be an absolute path",
                      "WF_EXECUTOR_UNCONFIRMED")
    joined = os.path.abspath(config_value)
    root_abs = os.path.abspath(str(root))
    try:
        inside = os.path.commonpath((root_abs, joined)) == root_abs
    except ValueError:
        inside = False
    if not inside:
        return None, ("project python_executable escapes project root", "WF_PATH_INVALID")
    real = os.path.realpath(joined)
    try:
        real_inside = os.path.commonpath((root_abs, real)) == root_abs
    except ValueError:
        real_inside = False
    if not real_inside:
        bin_dir = os.path.dirname(joined)
        venv_dir = os.path.dirname(bin_dir)
        if not (os.path.basename(bin_dir) == "bin"
                and os.path.isfile(os.path.join(bin_dir, "activate"))
                and _standard_venv_config(venv_dir, real)):
            return None, ("project python_executable leaves the project and is not a venv link",
                          "WF_PATH_INVALID")
    return joined, None


def _standard_venv_config(venv_dir, target):
    """标准 venv 的 pyvenv.cfg 需与真实解释器相符；空文件/普通目录不算 venv。"""
    path = os.path.join(venv_dir, "pyvenv.cfg")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as stream:
            lines = stream.read().splitlines()
    except OSError:
        return False
    values = {}
    for line in lines:
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().lower(), value.strip()
        if key and value:
            values[key] = value
    if not {"home", "version", "include-system-site-packages"} <= set(values):
        return False
    home = os.path.realpath(values["home"])
    if not os.path.isdir(home):
        return False
    real = os.path.realpath(target)
    if os.path.dirname(real) != home:
        return False
    match = re.match(r"^python(\d+)\.(\d+)", os.path.basename(real))
    if match and not values["version"].startswith(f"{match.group(1)}.{match.group(2)}"):
        return False
    return True


def executor_ready(root, scope, config_value, candidate):
    """只核“配置路径可执行 + Python >= 3.11”；不再维护确认记录/五元组。"""
    version_text = probe_version(candidate)
    parsed = version_tuple(version_text)
    return bool(parsed and parsed[0] == 3 and parsed[1] >= MIN_VERSION[1])


MIN_PYTHON = (3, 11)


EXECUTOR_RECOVERY = (
    "项目键失效时，修正 .wf/project-config.json 的 python_executable（绝对路径、位于项目内、"
    "可执行且 Python >= 3.11），或用 .wf/bin/repair.py --unset-python-executable 预览，"
    "确认后加 --apply --preview-digest <指纹> 移除该键；全局键失效由人修正 ~/.wf/config.json；"
    "系统 Python 缺失则先安装。不自动回退到低优先级解释器。"
)


PROJECT_CONFIG_DAMAGED_REASON = (
    "project config is not a readable JSON object or is structurally damaged; "
    "bootstrap falls back to host config / system python3")
PROJECT_CONFIG_DAMAGED_WARNING = {
    "area": "project_config",
    "reason": PROJECT_CONFIG_DAMAGED_REASON,
    "problem": PROJECT_CONFIG_DAMAGED_REASON,
    "recovery": "repair --restore .wf/project-config.json --from <已核实的配置文件>",
}


def resolve_runtime_executor(root):
    """按项目配置 → 全局配置 → 系统 Python 的顺序选解释器；项目键直接信任但先核路径。

    项目 `python_executable` 必须是项目内绝对路径；选择后由 `main` 核可执行与版本，
    失效即明确报错，不静默换低优先级解释器。

    项目配置不可解析（无效 JSON、非对象、重复键、非有限数等）或结构损坏（如
    schema_version 不是整数 1）时，引导层不据此选解释器：按本机配置 → 系统 Python
    的正常顺序启动运行期（机制稿 §8.2）。运行期会通过 config.load_project_config 报出
    project_config 结构问题，依赖该配置的动作由运行期继续阻断。
    """
    host_path = os.path.realpath(global_config_path())
    if os.path.commonpath((root, host_path)) == root:
        return None, None, None, ("user executor configuration must be outside the project",
                                    "WF_EXECUTOR_UNCONFIRMED")
    host_config = read_json(host_path)
    project_config = read_json(project_config_path(root))
    warning = None
    if project_config is _INVALID_CONFIG:
        warning = dict(PROJECT_CONFIG_DAMAGED_WARNING)
        project_config = None
    elif isinstance(project_config, dict):
        schema = project_config.get("schema_version")
        if type(schema) is not int or schema != 1:
            warning = dict(PROJECT_CONFIG_DAMAGED_WARNING)
            project_config = None
    declared = isinstance(project_config, dict) and "python_executable" in project_config
    if declared:
        candidate, problem = candidate_path(root, project_config.get("python_executable"))
        if problem:
            return None, None, None, problem
        return "project", candidate, None, None

    if host_config is _INVALID_CONFIG:
        return None, None, None, ("global config is not a readable JSON object",
                                    "WF_EXECUTOR_UNCONFIRMED")
    global_value = (host_config or {}).get("python_executable")
    if global_value is not None:
        if not isinstance(global_value, str) or not os.path.isabs(global_value) or "\0" in global_value:
            return None, None, None, ("global python_executable must be an absolute path",
                                        "WF_EXECUTOR_UNCONFIRMED")
        scope, selected = "global", global_value
    else:
        scope, selected = "system", None
        for path in os.get_exec_path():
            if not os.path.isabs(path) or os.path.commonpath((root, os.path.realpath(path))) == root:
                continue
            found = shutil.which("python3", path=path)
            if found and os.path.commonpath((root, os.path.realpath(found))) != root:
                selected = found
                break
        if not selected:
            return None, None, None, ("system python3 missing and no local executor is configured",
                                        "WF_CAPABILITY_UNAVAILABLE")
    return scope, selected, warning, None

def hold_project_read_lock(root, json_mode=False):
    """在加载 .wf/lib 前取得项目共享锁；维护替换期间不加载半旧资产。

    空/不完整/未知锁交给运行时 repair 路径处理；这里只拦“有效锁被维护排他持有”。
    """
    path = os.path.join(str(root), ".wf-lock")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            os.close(fd)
            return None
        os.lseek(fd, 0, os.SEEK_SET)
        mark = os.read(fd, 256)
        if mark != b"wf-lock-v1\n":
            os.close(fd)
            return None
        deadline = time.monotonic() + 5.0
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    fail("WF_WRITER_BUSY", {
                        "path": path,
                        "reason": "maintenance or another exclusive writer holds the project lock",
                    }, "维护/资产替换进行中：等当前维护结束或重跑原维护命令续做；"
                       "只读诊断可在维护结束后重试，不要删除锁文件", json_mode)
                    return False
                time.sleep(0.05)
        os.set_inheritable(fd, True)
        return fd
    except OSError:
        try: os.close(fd)
        except OSError: pass
        return None



def main(argv):
    json_mode = "--json" in argv
    if sys.version_info < MIN_PYTHON:
        return fail("WF_CAPABILITY_UNAVAILABLE",
                    {"need": "python>=%d.%d" % MIN_PYTHON,
                     "found": "%d.%d" % sys.version_info[:2]},
                    "换一个 Python >= 3.11 的解释器启动本脚本后重入；引导层不能降级运行",
                    json_mode)
    root, rest, error = locate_project(argv)
    if error:
        return fail(error[1], {"detail": error[0]},
                    "在项目根运行、或用 --project <绝对路径> 指定目标（缺省取脚本安装位置、"
                    "再缺省取当前目录）；布局缺失时按恢复说明重取入口", json_mode)
    if rest and rest[0] == "upgrade":
        # 升级由系统级 wf 命令承接：本层不再接受发行检出根/发行引用，也不转交安装器。
        # 保留这条显式出口而不是让未知子命令落到运行时，避免旧调用者误把本地路径当入口。
        return fail(
            "WF_USAGE_INVALID",
            {"detail": "升级不由项目内引导层承接",
             "replacement": "wf upgrade",
             "retired": ["--release", "--release-ref", "--source"]},
            "升级属维护面、由系统命令承接：先按发行说明装回系统命令（发行附带的 bootstrap），"
            "再在项目内运行 `wf upgrade`（不在项目根时用 `wf --project <绝对路径> upgrade`）；"
            "日常控制流不需要系统命令——直接用 `.wf/bin/wf.py`。"
            "升级到登记源默认分支的最新发行，不再接受发行路径/引用参数",
            json_mode,
        )
    if rest and rest[0] in ("repair", "uninstall"):
        script = os.path.join(root, ".wf", "bin", f"{rest[0]}.py")
        if not os.path.isfile(script):
            return fail(
                "WF_CAPABILITY_UNAVAILABLE",
                {"missing": f".wf/bin/{rest[0]}.py"},
                "按恢复说明从对应发行重取该单文件入口",
                json_mode,
            )
        # 转交必须把已解析的 root 交给目标脚本：目标脚本缺省用当前目录，转交时不论
        # 调用方 cwd 在哪都要拿到同一个已解析的项目根（第十九轮复审外部 N-1）。
        env = dict(os.environ)
        env["WF_PROJECT_ROOT"] = root
        os.execve(sys.executable, [sys.executable, script] + rest[1:], env)
    # 加载 .wf/lib 前先取共享项目锁：维护替换期间不读取半旧运行时。
    _bootstrap_lock_fd = hold_project_read_lock(root, json_mode)
    if _bootstrap_lock_fd is False:
        return 1
    # 帮助/版本不依赖项目配置的执行器：即使执行器未确认也放行，保证诊断与出口
    # 始终可达（2026-11-30 盲走：非 TTY 下全量锁死含 help）。
    # 常见 CLI 别名归一，避免 `--version` 被当未知子命令（2026-11-30 主链盲走观察）。
    if rest and rest[0] in ("--help", "-h", "--version", "-V"):
        rest = [{"--help": "help", "-h": "help", "--version": "version", "-V": "version"}[rest[0]]] + rest[1:]
    # `wf <cmd> --help` 归一到 `wf help <cmd>`（2026-11-30 盲审 16-①-4）
    if rest and len(rest) >= 2 and rest[-1] in ("--help", "-h") and rest[0] not in ("help", "version"):
        rest = ["help", rest[0]]
    if rest and rest[0] in ("help", "version"):
        lib_dir = os.path.join(root, ".wf", "lib")
        entry = os.path.join(lib_dir, "wflib", "module_main.py")
        if not os.path.isfile(entry):
            return fail("WF_CAPABILITY_UNAVAILABLE", {"missing": ".wf/lib/wflib/module_main.py"},
                        "按恢复说明重取运行时包", json_mode)
        env = dict(os.environ)
        # 不写 PYTHONPATH：lib 的导入由 module_main 的 sys.path 负责；调用者的
        # PYTHONPATH 必须原样传给业务验证、开工验证与 Git hook（A1）。
        env["WF_PROJECT_ROOT"] = root
        env["WF_BOOTSTRAP"] = "1"
        env.pop("WF_EXECUTOR_WARNING", None)
        os.execve(sys.executable, [sys.executable, entry] + rest, env)
    scope, candidate, warning, error = resolve_runtime_executor(root)
    if error:
        return fail(error[1], {"detail": error[0]}, EXECUTOR_RECOVERY, json_mode)
    if not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
        return fail(
            "WF_EXECUTOR_UNCONFIRMED",
            {"candidate": candidate, "scope": scope, "reason": "configured interpreter unusable"},
            EXECUTOR_RECOVERY,
            json_mode,
        )
    if not executor_ready(root, scope, candidate, candidate):
        return fail(
            "WF_EXECUTOR_UNCONFIRMED",
            {
                "candidate": candidate,
                "scope": scope,
                "reason": "interpreter --version probe failed",
            },
            EXECUTOR_RECOVERY,
            json_mode,
        )
    lib_dir = os.path.join(root, ".wf", "lib")
    entry = os.path.join(lib_dir, "wflib", "module_main.py")
    if not os.path.isfile(entry):
        return fail(
            "WF_CAPABILITY_UNAVAILABLE",
            {"missing": ".wf/lib/wflib/module_main.py"},
            "按恢复说明重取运行时包",
            json_mode,
        )
    env = dict(os.environ)
    # 不写 PYTHONPATH：lib 的导入由 module_main 的 sys.path 负责；调用者的 PYTHONPATH
    # 必须原样传给业务验证、开工验证与 Git hook（A1）。
    env["WF_PROJECT_ROOT"] = root
    env["WF_BOOTSTRAP"] = "1"
    env.pop("WF_EXECUTOR_WARNING", None)
    if warning:
        env["WF_EXECUTOR_WARNING"] = json.dumps(warning, ensure_ascii=False)
    argv_out = [candidate, entry] + rest
    try:
        os.execve(candidate, argv_out, env)
    except OSError as exc:
        return fail("WF_EXECUTOR_UNCONFIRMED",
                    {"candidate": candidate, "scope": scope, "reason": str(exc)},
                    EXECUTOR_RECOVERY, json_mode)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
