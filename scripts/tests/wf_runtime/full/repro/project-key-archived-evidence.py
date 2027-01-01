#!/usr/bin/env python3
"""项目键不再需要批准证据：执行器只核配置路径，归档 PRD 不参与判定。

obligation（§2.3.11 ③ 的历史缺口已随确认链退役）：`project_key_approved` 与
confirm-executor 已删除；配置键只作路径可执行性事实。

当前契约（session-flow「执行器」）：只要求 `.wf/project-config.json` 的
`python_executable` 是项目内绝对路径、可执行且 Python >= 3.11；归档 PRD 里的
历史证据面与 `project_executors` 信任层都不参与判定。

注入形态：让有效 venv 解释器被判未就绪。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _executor_set as E

FROM = 'def executor_ready(root, scope, config_value, candidate):\n'
TO = 'def executor_ready(root, scope, config_value, candidate):\n    return False  # 注入\n'


def seed_archived_task(project, value):
    task_id = "2026-" + "a" * 32
    directory = os.path.join(project, ".wf/tasks/archive/2026-11", f"{task_id}-初始化基线")
    os.makedirs(directory, exist_ok=True)
    prd = (f"# 初始化基线\n\n<!-- wf-plan:v1 -->\n```json\n"
           f"{json.dumps({'schema_version': 1, 'touch_paths': ['pkg/**']}, ensure_ascii=False)}\n```\n\n"
           f"python_executable = {value}\n")
    open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
    record = {"schema_version": 1, "id": task_id, "kind": "initialize", "status": "archived",
              "phase": "finish", "title": "初始化基线", "terminal": "normal",
              "archived_at": "2026-11-06T00:00:00.000000Z"}
    json.dump(record, open(os.path.join(directory, "task.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return directory


def check():
    root, _lib, _payload = H.stage()
    with E.isolated_home(root):
        project = os.path.realpath(H.deploy(root))
        H.ensure_project_config(project)
        executable = E.make_venv_python(project)
        seed_archived_task(project, executable)
        if os.environ.get("WF_REPRO_INJECT") == "1":
            H.patch(os.path.join(project, ".wf/bin/wf.py"), FROM, TO)
        module = E.launcher(project)
        config_path = os.path.join(project, ".wf/project-config.json")
        with open(config_path, encoding="utf-8") as handle:
            config = json.load(handle)
        config["python_executable"] = executable
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2)
        problems = []
        if hasattr(module, "cmd_confirm_executor") or hasattr(module, "project_key_approved"):
            problems.append("确认链/批准链仍存在")
        scope, value, _warning, error = module.resolve_runtime_executor(project)
        if error:
            raise H.Precondition(f"resolve_runtime_executor 失败：{error}")
        candidate, path_error = module.candidate_path(project, value)
        if path_error:
            raise H.Precondition(f"candidate_path 失败：{path_error}")
        if not module.executor_ready(project, scope, value, candidate):
            problems.append("有效 venv 解释器被判未就绪")
        if problems:
            raise H.TargetFailure("；".join(problems))
        return None


if __name__ == "__main__":
    sys.exit(H.main(check))
