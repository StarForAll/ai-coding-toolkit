#!/usr/bin/env python3
"""数据驱动的宿主会话标识通道：同一宿主会话跨命令保持同一 wf 会话。

obligation（设计稿 §1.3、机制稿 §1.4）：宿主适配层把安装记录里 `session_identity`
的 `env:<VAR>` 声明映射进请求信封；入口只读信封。逐命令新会话的宿主（如 DSH bash）
靠该稳定值跨命令保持同一会话，而不是每条命令换一个锚点。

注入形态：让 bootstrap 的 `host_session_envelope` 恒返回 None（退回纯锚点派生）→
第二条命令变成新会话，目标断言变红。
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

ENV_VAR = "DSH_SESSION_ID"
ENV_VALUE = "session-host-channel-repro"


def _run(project, args, env, stdin_text=None):
    proc = subprocess.run([H.WF_PYTHON, os.path.join(project, ".wf/bin/wf.py")] + list(args),
                          cwd=project, env=env, capture_output=True, text=True,
                          input=stdin_text, start_new_session=True)
    text = (proc.stdout or "").strip()
    payload = None
    if text.startswith("{"):
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
    return proc.returncode, payload


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    env = dict(os.environ)
    env[ENV_VAR] = ENV_VALUE
    env.pop("WF_HOST_ENVELOPE", None)

    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/bin/wf.py"),
                "    record = read_json(os.path.join(root, \".wf/install/installation.json\"))\n",
                "    return None  # 注入：不映射宿主会话标识\n")

    rc1, enable = _run(project, ["enable", "--json"], env)
    if rc1 != 0 or (enable or {}).get("code") != "WF_OK":
        raise H.Precondition(f"enable 失败：{(enable or {}).get('code')} {(enable or {}).get('facts')}")
    facts1 = (enable or {}).get("facts") or {}
    key1 = facts1.get("session_key")
    if not key1:
        raise H.TargetFailure("enable 未返回 session_key")

    # 第二条命令：独立进程、无显式信封；只有宿主环境变量稳定。
    rc2, created = _run(project, ["task-new", "--kind", "initialize", "--title", "宿主通道", "--json"], env)
    problems = []
    if rc2 != 0 or (created or {}).get("code") != "WF_OK":
        problems.append(f"跨命令未保持会话：{(created or {}).get('code')} {(created or {}).get('facts')}")
    else:
        facts2 = (created or {}).get("facts") or {}
        if not facts2.get("task_id"):
            problems.append(f"task-new 未返回 task_id：{facts2}")
        # 第二条命令能成功即证明跨命令仍是同一会话（否则 activation 不成立 → WF_NOT_ENABLED）。




    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
