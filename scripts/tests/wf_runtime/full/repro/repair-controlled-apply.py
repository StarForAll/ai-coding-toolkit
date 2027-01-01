#!/usr/bin/env python3
"""654 受控修复：预览 → 短指纹 → 重核 → 应用 → 回执，指纹错则零写入。

obligation（设计稿 §5.5 / 机制稿 §10.3）：repair 的每一次应用都必须由**本次预览**签发的
短指纹许可；指纹不符时不得改动任何记录（维护标记保持原样）。
成功路径必须留下可核事实：标记清理 + 维护回执。
"""
import fcntl
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _snapshot as S

PY = H.WF_PYTHON
FROM = "                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
TO = "                pass  # 注入：跳过真实互斥\n"


def writer(project):
    path = os.path.join(project, ".wf/.runtime/maintenance.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def repair(project, *args, feed=""):
    return subprocess.run([PY, os.path.join(project, ".wf/bin/repair.py"), "--project", project, *args],
                          capture_output=True, text=True, input=feed)


def stale(project, task_id):
    path = os.path.join(project, ".wf/.runtime/maintenance.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    record = {"operation": "op-654", "kind": "install-repair", "status": "running",
              "task": task_id}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
    # 当前锁对象内容固定为 `wf-lock-v1\n`（lock.py LOCK_MARK / repair.py recognizable_mark
    # 只认固定标记或其前缀）。旧夹具写入的 `holder pid=...` 行是未知内容，repair 会先修锁
    # 而不是清理维护标记，导致成功路径不产生维护回执。
    with open(os.path.join(project, ".wf-lock"), "w", encoding="utf-8") as handle:
        handle.write("wf-lock-v1\n")


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    with open(os.path.join(project, "pkg/b.py"), "w", encoding="utf-8") as handle:
        handle.write("b\n")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/bin/repair.py"), FROM, TO)
    task_id, _task_dir = S.started_task(project, root, sid="sess-R654")
    stale(project, task_id)
    before = writer(project)
    problems = []

    lock_path = os.path.join(project, ".wf-lock")
    with open(lock_path, "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        preview = repair(project)
        token = re.search(r"预览指纹：([0-9a-f]{8})", preview.stdout or "")
        if not token:
            raise H.Precondition(f"预览未给出指纹：{(preview.stdout or '')[-200:]}")
        busy = repair(project, "--apply", "--preview-digest", token.group(1))
        if busy.returncode == 0:
            problems.append("实际持锁时仍应用成功")
        if writer(project) != before:
            problems.append("持锁阻断路径改动了维护标记")

    stale_token = repair(project, "--apply", "--preview-digest", "invalid")
    if stale_token.returncode == 0 or writer(project) != before:
        problems.append("错误指纹没有零写入拒绝")
    good = repair(project, "--apply", "--preview-digest", token.group(1))
    after_good = writer(project)
    if good.returncode != 0:
        problems.append(f"实际持锁结束后应用失败：{(good.stdout or good.stderr)[-160:]}")
    else:
        if after_good:
            problems.append(f"应用后维护标记仍在：{after_good}")
        journal_path = os.path.join(project, ".wf/install/maintenance.jsonl")
        with open(journal_path, encoding="utf-8") as handle:
            journal = [json.loads(line) for line in handle if line.strip()]
        if not any(row.get("changes", [{}])[0].get("path") == ".wf/.runtime/maintenance.json"
                   for row in journal if row.get("changes")):
            problems.append("应用后没有维护回执")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
