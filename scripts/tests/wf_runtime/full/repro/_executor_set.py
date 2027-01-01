"""执行器类用例（`executor-*.py`、`project-key-*.py`）共用脚手架。

当前契约（`docs/workflows/wf/payload/workflows/session-flow.md`「执行器」）：
项目 `.wf/project-config.json` 的 `python_executable` 直接采用，但必须是**项目内
绝对路径**、可执行且 Python >= 3.11；未设置才回落全局键/系统 `python3`；
`project_executors` 手工信任层与 `confirm-executor`/确认记录均已删除。
宿主全局配置只消费 `python_executable` 一个键，因此每条用例都把 `HOME` 隔离到
本次夹具的临时目录，避免与真实用户配置互相污染，跑完恢复。
"""
import importlib.util
import json
import os
import shutil


def launcher(project):
    spec = importlib.util.spec_from_file_location("wfmod", os.path.join(project, ".wf/bin/wf.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def set_executor(project, value):
    """写入项目键 python_executable（当前契约只认配置里的项目内绝对路径）。"""
    config_path = os.path.join(project, ".wf/project-config.json")
    config = json.load(open(config_path, encoding="utf-8"))
    config["python_executable"] = value
    json.dump(config, open(config_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def set_global_python(module, value):
    """写宿主全局键 `python_executable`（`project_executors` 信任层已不参与解析）。"""
    directory = os.path.dirname(module.global_config_path())
    os.makedirs(directory, exist_ok=True)
    config = {"schema_version": 1, "python_executable": value}
    with open(module.global_config_path(), "w", encoding="utf-8") as handle:
        json.dump(config, handle)


def set_project_id(project, value):
    config_path = os.path.join(project, ".wf/project-config.json")
    config = json.load(open(config_path, encoding="utf-8"))
    config["project_id"] = value
    json.dump(config, open(config_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def make_venv_python(project, relative=".venv/bin/python", mtime=None):
    """在项目内造一个可探测的『venv 解释器』：复制系统 python 并固定 mtime（可确定性重建）。"""
    path = os.path.join(project, relative)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copy2("/usr/bin/python3", path)
    os.chmod(path, 0o755)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def ready(module, project):
    scope, value, _warning, error = module.resolve_runtime_executor(os.path.realpath(project))
    if error:
        raise RuntimeError(f"resolve_runtime_executor 失败：{error}")
    candidate, path_error = module.candidate_path(project, value)
    if path_error:
        raise RuntimeError(f"candidate_path 失败：{path_error}")
    return module.executor_ready(project, scope, value, candidate)


class isolated_home:
    """把 HOME 指到临时目录（宿主配置互不污染），退出时恢复。"""

    def __init__(self, root):
        self.home = os.path.join(root, "home")
        os.makedirs(self.home, exist_ok=True)
        self.previous = None

    def __enter__(self):
        self.previous = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        return self.home

    def __exit__(self, *_exc):
        if self.previous is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.previous
        return False
