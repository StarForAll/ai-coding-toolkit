#!/usr/bin/env python3
"""648 Python 执行器：项目键失效后保持明确阻断，不静默回退到全局/系统解释器。

当前契约（session-flow「执行器」）：项目 `python_executable` 必须是项目内绝对路径；
失效（不存在/不可执行/版本不符）即明确报错，不静默换低优先级解释器；
`project_executors` 手工信任层已删除，项目键未设置时才回落全局键/系统 python3。

注入形态：把“项目键失效”退回“回落全局配置”的行为（项目键不可用时继续读宿主键）。
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _executor_set as E

GLOBAL_PY = "/softwares/python/bin/python3"
FROM = '        return "project", candidate, None, None\n'
TO = ('        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):\n'
      '            return "project", candidate, None, None\n')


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
        project = os.path.realpath(H.deploy(root))
        H.ensure_project_config(project)
        missing = os.path.join(project, ".venv/bin/missing-python")
        if os.environ.get("WF_REPRO_INJECT") == "1":
            H.patch(os.path.join(project, ".wf/bin/wf.py"), FROM, TO)
        module = E.launcher(project)
        # 全局键指向有效解释器：项目键失效时不得回落到它。
        E.set_global_python(module, GLOBAL_PY)
        path = os.path.join(project, ".wf/project-config.json")
        with open(path, encoding="utf-8") as handle:
            config = json.load(handle)
        config["python_executable"] = missing
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2)
        problems = []
        scope, value, _warning, error = module.resolve_runtime_executor(project)
        if error:
            problems.append(f"解析直接报错：{error}")
        elif scope != "project" or value != missing:
            problems.append(f"解析降级到 {scope}：{value}")
        payload = status_code(project)
        if payload.get("code") != "WF_EXECUTOR_UNCONFIRMED":
            problems.append(f"CLI 未以 WF_EXECUTOR_UNCONFIRMED 拒绝：{payload.get('code')}")
        candidate = ((payload.get("facts") or {}).get("candidate"))
        if candidate and os.path.realpath(str(candidate)) != os.path.realpath(missing):
            problems.append(f"报错对象不是配置的项目键：{candidate}")
        if problems:
            raise H.TargetFailure("；".join(problems))
        return None


if __name__ == "__main__":
    sys.exit(H.main(check))
