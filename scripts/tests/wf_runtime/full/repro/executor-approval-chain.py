#!/usr/bin/env python3
"""执行器判定已无确认链：只核配置路径可执行 + Python>=3.11，不写确认记录。

obligation（设计稿 §8.2「执行器首次写入」行 / §1.1）：项目键不再有
`confirm-executor`/确认集合/批准链；不可执行路径必须判未就绪。

注入形态：让 `executor_ready` 恒为 True（不可执行路径也被接受）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _executor_set as E

FROM = 'def executor_ready(root, scope, config_value, candidate):\n'
TO = 'def executor_ready(root, scope, config_value, candidate):\n    return True  # 注入：不核可执行性\n'


def set_config_only(project, value):
    path = os.path.join(project, ".wf/project-config.json")
    with open(path, encoding="utf-8") as handle:
        config = json.load(handle)
    config["python_executable"] = value
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)


def check():
    root, _lib, _payload = H.stage()
    with E.isolated_home(root):
        project = H.deploy(root)
        H.ensure_project_config(project)
        executable = E.make_venv_python(project)
        if os.environ.get("WF_REPRO_INJECT") == "1":
            H.patch(os.path.join(project, ".wf/bin/wf.py"), FROM, TO)
        module = E.launcher(project)
        problems = []
        if hasattr(module, "cmd_confirm_executor"):
            problems.append("confirm-executor 仍存在")
        set_config_only(project, ".venv/bin/python")
        E.select_local_executor(module, project, executable)
        scope, value, _warning, error = module.resolve_runtime_executor(os.path.realpath(project))
        if error:
            raise H.Precondition(f"resolve_runtime_executor 失败：{error}")
        candidate, path_error = module.candidate_path(project, value)
        if path_error:
            problems.append(f"有效配置解析失败：{path_error}")
        elif not module.executor_ready(project, scope, value, candidate):
            problems.append("有效 venv 解释器被判未就绪")
        set_config_only(project, "/nonexistent/python3")
        E.select_local_executor(module, project, "/nonexistent/python3")
        scope2, value2, _warning, error2 = module.resolve_runtime_executor(os.path.realpath(project))
        candidate2, path_error2 = module.candidate_path(project, value2) if not error2 else (None, error2)
        ready_bad = bool(candidate2) and module.executor_ready(project, scope2, value2, candidate2)
        if ready_bad:
            problems.append("不可执行路径被判就绪")
        confirmations = os.path.join(os.path.expanduser("~"), ".wf/interpreters.json")
        if os.path.exists(confirmations):
            problems.append("仍写了确认记录（interpreters.json）")
        if problems:
            raise H.TargetFailure("；".join(problems))
        return None


if __name__ == "__main__":
    sys.exit(H.main(check))
