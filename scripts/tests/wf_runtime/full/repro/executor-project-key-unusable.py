#!/usr/bin/env python3
"""648 Python 执行器：已获本机信任的项目路径失效后保持明确阻断。"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _executor_set as E

MISSING = "/nonexistent/python3"
GLOBAL_PY = "/softwares/python/bin/python3"
FROM = '    if suggested is not None and local_path == suggested:\n'
TO = ('    if suggested is not None and local_path == suggested and os.path.isfile(suggested):\n')


def status_code(project):
    proc = subprocess.run([H.WF_PYTHON, os.path.join(project, ".wf/bin/wf.py"), "status", "--json"],
                          cwd=project, capture_output=True, text=True, input="{}")
    try:
        return json.loads(proc.stdout.strip() or "{}") or {}
    except Exception:  # noqa: BLE001
        return {}


def check():
    root, _lib, _payload = H.stage()
    with E.isolated_home(root):
        project = H.deploy(root)
        H.ensure_project_config(project)
        if os.environ.get("WF_REPRO_INJECT") == "1":
            H.patch(os.path.join(project, ".wf/bin/wf.py"), FROM, TO)
        module = E.launcher(project)
        E.select_local_executor(module, project, MISSING, global_python=GLOBAL_PY)
        path = os.path.join(project, ".wf/project-config.json")
        with open(path, encoding="utf-8") as handle:
            config = json.load(handle)
        config["python_executable"] = MISSING
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2)
        problems = []
        scope, value, _warning, error = module.resolve_runtime_executor(os.path.realpath(project))
        if error:
            problems.append(f"解析直接报错：{error}")
        elif scope != "project" or value != MISSING:
            problems.append(f"解析降级到 {scope}：{value}")
        payload = status_code(project)
        if payload.get("code") != "WF_EXECUTOR_UNCONFIRMED":
            problems.append(f"CLI 未以 WF_EXECUTOR_UNCONFIRMED 拒绝：{payload.get('code')}")
        candidate = ((payload.get("facts") or {}).get("candidate"))
        if candidate and os.path.realpath(str(candidate)) != MISSING:
            problems.append(f"报错对象不是配置的项目键：{candidate}")
        if problems:
            raise H.TargetFailure("；".join(problems))
        return None


if __name__ == "__main__":
    sys.exit(H.main(check))
