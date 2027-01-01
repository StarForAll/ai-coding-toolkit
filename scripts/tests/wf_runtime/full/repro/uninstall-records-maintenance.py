#!/usr/bin/env python3
"""619 卸载登记维护回执（kind=uninstall）。

obligation（机制稿 §10.5、设计稿 §4.4/§7.3）：
- 卸载结束后留下**可核回执**：顶层 `kind=uninstall`、`disposition.kind=uninstall`，
  证据记「登记的资产已不存在」；维护标记必须已清除。
- 回执状态由持久化事实派生（`applied_pending_commit`/`pending_check` 等），不是旧
  `disposed` 口径。

注入形态：把回执顶层 kind 写成 `commit`（卸载不是提交语义，回执分类失真）。
"""
import json
import os
import re
import subprocess
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

FROM = '                    "kind": "uninstall",\n'
TO = '                    "kind": "commit",  # 注入：用提交语义记卸载\n'


def uninstall(project, *args, feed=""):
    if "--apply" in args:
        def reply(text):
            match = re.search(r"预览指纹：([0-9a-f]{8})", text)
            return (match.group(1) if match else "0" * 8) + "\n"
        rc, out = H.run_pty([H.WF_PYTHON, os.path.join(project, ".wf/bin/uninstall.py"),
                             "--project", project, *args],
                            [("请输入预览指纹确认", reply)])
        return types.SimpleNamespace(returncode=rc, stdout=out, stderr="")
    return subprocess.run([H.WF_PYTHON, os.path.join(project, ".wf/bin/uninstall.py"),
                           "--project", project, *args],
                          capture_output=True, text=True, input=feed)


def check():
    root, lib, _payload = H.stage()
    H.load(lib)
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/bin/uninstall.py"), FROM, TO)

    preview = uninstall(project)
    token = re.search(r"预览指纹：([0-9a-f]{8})", preview.stdout or "")
    if not token:
        raise H.Precondition(f"预览未给指纹：{(preview.stdout or '')[-160:]}")
    applied = uninstall(project, "--apply", "--preview-digest", token.group(1), feed=token.group(1) + "\n")
    if applied.returncode != 0:
        raise H.Precondition(f"卸载应用失败：{(applied.stdout or applied.stderr)[-200:]}")

    problems = []
    if os.path.exists(os.path.join(project, ".wf/.runtime/maintenance.json")):
        problems.append("卸载后维护标记仍在")

    # 卸载已删掉项目内的 .wf/lib，导入必须走**暂存 payload**，不能被项目的残路径抢先
    sys.path[:] = [item for item in sys.path if "/proj/.wf/lib" not in item]
    # 项目 lib 可能已被 H.ensure_project_config 先导入并缓存，必须清掉缓存再按暂存 payload 导入
    for name in [item for item in sys.modules if item == "wflib" or item.startswith("wflib.")]:
        del sys.modules[name]
    if lib not in sys.path:
        sys.path.insert(0, lib)
    from wflib import tasks as wf_tasks

    states = [item for item in wf_tasks.task_receipts(project)
              if str(item.get("operation") or "").startswith("uninstall")]
    if not states:
        problems.append("没有卸载回执")
    else:
        state = states[-1].get("state")
        if state not in ("applied_pending_commit", "pending_check"):
            problems.append(f"卸载回执未登记：{state}（{states[-1].get('facts')}）")
    from wflib import maintenance as wf_maintenance
    entries, _problems = wf_maintenance.load(project)
    uninstall_entries = [entry for entry in entries
                         if str(entry.get("operation") or "").startswith("uninstall")]
    if not uninstall_entries:
        problems.append("维护账本没有卸载条目")
    else:
        entry = uninstall_entries[-1]
        disposition = entry.get("disposition") if isinstance(entry.get("disposition"), dict) else {}
        evidence = disposition.get("evidence") if isinstance(disposition.get("evidence"), dict) else {}
        if entry.get("kind") != "uninstall":
            problems.append(f"回执顶层 kind 不是 uninstall：{entry.get('kind')}")
        if disposition.get("kind") != "uninstall":
            problems.append(f"回执 disposition.kind 不是 uninstall：{disposition.get('kind')}")
        if evidence.get("assets_absent") is not True:
            problems.append(f"回执未记资产已不存在：{evidence}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
