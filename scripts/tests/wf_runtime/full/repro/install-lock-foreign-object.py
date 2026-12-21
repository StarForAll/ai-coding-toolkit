#!/usr/bin/env python3
"""F5-5：空锁在 flock 下补写，标记后的未知字节必须保留。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H


def check():
    root, _lib, payload = H.stage()
    sys.path.insert(0, payload)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        # 只保留一个注入点：标记前缀。真实落点的独立用例见 install-lock-realpath.py
        H.patch(os.path.join(payload, "install.py"),
                "if not recognizable_mark(content):",
                "if False:  # 注入：不核标记内容")
    import install as wf_install

    project = os.path.join(root, "proj")
    os.makedirs(project, exist_ok=True)
    lock_path = os.path.join(project, ".wf-lock")
    problems = []

    with open(lock_path, "wb"):
        pass
    inode = os.stat(lock_path).st_ino
    with wf_install.Lock(lock_path, root=project):
        with open(lock_path, "rb") as handle:
            if handle.read() != wf_install.LOCK_MARK or os.stat(lock_path).st_ino != inode:
                problems.append("空锁补写后标记或 inode 不符")

    for unknown in (b"someone-else\n", wf_install.LOCK_MARK + b"foreign trailer"):
        with open(lock_path, "wb") as handle:
            handle.write(unknown)
        try:
            with wf_install.Lock(lock_path, root=project):
                problems.append("未知标记被认领")
        except (wf_install.LockRejected, wf_install.LockBusy):
            pass
        with open(lock_path, "rb") as handle:
            if handle.read() != unknown:
                problems.append("未知原文被改写")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
