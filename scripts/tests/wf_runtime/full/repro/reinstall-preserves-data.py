#!/usr/bin/env python3
"""630 共存与重装：重装幂等、补齐缺失落点且保留项目数据。

obligation（设计稿 §7.2「升级前置」、§7.3「保留数据重装」）：
- 会话写权已退役：重装不再按“会话持有写权”拒绝；只按维护互斥/发行身份判定。
- 重装对缺失落点只补不改；无变化时声明「无任何变化」，任务数据原样保留。

注入形态：跳过缺失落点补齐（`if pending or ...` 恒假）→ 第一次重装不能恢复资产，
目标断言变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _release as R
import _review_flow as F
import _snapshot as S

SID = "sess-R630"
FROM = '    if pending or hook_repairs or stale_metadata:\n'
TO = '    if False:  # 注入：不补齐缺失落点\n'


def check():
    root, _lib, _payload = H.stage()
    source = R.source_repo(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        R.patch_asset(source, "install.py", FROM, TO)
    project = os.path.join(root, "proj")
    os.makedirs(project, exist_ok=True)
    first = R.installer(source, project)
    if first.returncode != 0:
        raise H.Precondition(f"首次安装失败：{(first.stdout or first.stderr)[-200:]}")
    for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "r@example.com"],
                ["git", "config", "user.name", "r"], ["git", "add", "-A"],
                ["git", "commit", "-qm", "init", "--allow-empty"]):
        import subprocess
        subprocess.run(cmd, cwd=project, check=True, capture_output=True)
    H.ensure_project_config(project)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/a.py"), "w").write("a\n")
    task_id, task_dir = S.started_task(project, root, sid=SID)     # 在途任务（写权已退役，不再阻断重装）
    before_task = open(os.path.join(task_dir, "task.json"), "rb").read()
    problems = []

    # 无缺失 ⇒ 只读核对成功（幂等，不动任务数据）
    held = R.installer(source, project)
    held_text = (held.stdout or "") + (held.stderr or "")
    if held.returncode != 0 or "无任何变化" not in held_text:
        problems.append(f"在途任务下重装不是只读核对：rc={held.returncode} {held_text.strip()[:160]}")
    if open(os.path.join(task_dir, "task.json"), "rb").read() != before_task:
        problems.append("只读核对改动了任务记录")

    # 有缺失 ⇒ 只补不改，任务数据原样保留
    victim = os.path.join(project, ".agents/skills/wf-start/SKILL.md")
    if os.path.exists(victim):
        os.remove(victim)
    repair = R.installer(source, project)
    repair_text = (repair.stdout or "") + (repair.stderr or "")
    if repair.returncode != 0:
        problems.append(f"补齐缺失失败：{repair_text.strip()[-160:]}")
    elif not os.path.exists(victim):
        problems.append("补齐没有恢复被删的落点")
    if open(os.path.join(task_dir, "task.json"), "rb").read() != before_task:
        problems.append("补齐缺失改动了任务记录（应保留项目数据）")

    # 再跑一次 ⇒ 幂等
    again = R.installer(source, project)
    again_text = (again.stdout or "") + (again.stderr or "")
    if again.returncode != 0:
        problems.append(f"补齐后重装失败：{again_text.strip()[-160:]}")
    elif "无任何变化" not in again_text:
        problems.append(f"补齐后重装不是幂等（未声明「无任何变化」）：{again_text.strip()[:120]}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
