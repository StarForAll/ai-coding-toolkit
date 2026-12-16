"""L03：只读入口不得把用户工作树草稿写进项目 Git 对象库（2026-12-15，作者侧）。

反例（0.0.81）：`runs._repo_form_digest` 为了读"仓库形态字节"，对尚未入库的工作树内容
执行 `git hash-object -w`。`status` / `status --run` / `gate` / `run locate` /
`finish --draft` 都会走到它：一次查询就把用户未暂存的定义源草稿写成仓库对象
（`git cat-file -e <blob>` 从失败变成成功，`.git/objects` 多出松散对象）。

修复：对象已在库里就只读；否则把过滤后的对象写进**进程私有**的临时对象目录，读完即删。
保持 git 自己的过滤器与内容身份语义（CRLF / clean filter 结论不变）。
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, runs  # noqa: E402

SOURCE_REL = ".wf/user-workflows/demo-flow.md"


def git(root, *args, env=None):
    merged = dict(os.environ)
    if env:
        merged.update(env)
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False,
                          env=merged)


def blob_id(root, relative):
    """工作树内容的 git 对象 id（**不写对象**；filters 按路径应用）。"""
    return git(root, "hash-object", f"--path={relative}", "--", relative).stdout.strip()


def object_exists(root, blob):
    return git(root, "cat-file", "-e", blob).returncode == 0


def loose_objects(root):
    count = 0
    base = Path(root) / ".git" / "objects"
    if base.is_dir():
        for path in base.rglob("*"):
            if path.is_file():
                count += 1
    return count


class ReadOnlyObjectDbTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / ".gitattributes").write_text("*.md text eol=crlf\n", encoding="utf-8")
        source = self.root / SOURCE_REL
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes("# demo\r\n\r\nv1\r\n".encode("utf-8"))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "definition")
        # 用户未暂存的草稿（CRLF 检出）
        self.draft = "# demo\r\n\r\nuser draft\r\n"
        source.write_bytes(self.draft.encode("utf-8"))
        self.blob = blob_id(self.root, SOURCE_REL)
        self.assertTrue(self.blob)
        self.assertFalse(object_exists(self.root, self.blob),
                         "夹具前提：草稿对象必须还不在项目对象库")
        self.ctx = mock.Mock(root=str(self.root))

    def test_repo_form_digest_does_not_write_the_draft_blob(self):
        before = loose_objects(self.root)
        content_id = runs._worktree_content_id(self.root, SOURCE_REL)
        self.assertEqual(content_id, f"100644:{self.blob}")
        digest = runs._repo_form_digest(self.root, SOURCE_REL,
                                        lambda *args: git(self.root, *args))
        self.assertIsNotNone(digest)
        # CRLF 检出的仓库形态是 LF 字节：内容身份按 git 过滤器算，不按原始字节
        self.assertEqual(digest, "sha256:" + records.sha256_hex(
            self.draft.replace("\r\n", "\n").encode("utf-8")))
        self.assertFalse(object_exists(self.root, self.blob),
                         "只读核对把用户草稿写进了项目对象库")
        self.assertEqual(loose_objects(self.root), before)

    def test_content_identity_digest_keeps_both_paths_read_only(self):
        raw_digest = "sha256:" + hashlib.sha256(self.draft.encode("utf-8")).hexdigest()
        repo_digest = "sha256:" + hashlib.sha256(
            self.draft.replace("\r\n", "\n").encode("utf-8")).hexdigest()
        before = loose_objects(self.root)
        # 快路径：expected 等于工作树原始字节摘要 → 直接返回，不碰 git 对象
        self.assertEqual(runs._content_identity_digest(self.root, SOURCE_REL, raw_digest),
                         raw_digest)
        self.assertEqual(runs._content_identity_digest(self.root, SOURCE_REL, repo_digest),
                         repo_digest)
        self.assertEqual(runs._content_identity_digest(self.root, SOURCE_REL), repo_digest)
        self.assertFalse(object_exists(self.root, self.blob))
        self.assertEqual(loose_objects(self.root), before)

    def test_definition_source_drift_is_a_read_only_check(self):
        other_digest = "sha256:" + hashlib.sha256(b"another definition\n").hexdigest()
        repo_digest = "sha256:" + hashlib.sha256(
            self.draft.replace("\r\n", "\n").encode("utf-8")).hexdigest()
        before = loose_objects(self.root)
        drifted = {"definition": {"digest": other_digest, "snapshot_path": "x"}}
        # 记录摘要与当前仓库内容不同 → 判定为漂移（结论仍按仓库内容给出）
        self.assertIn("definition source changed", runs._definition_source_drift(
            self.ctx, drifted, SOURCE_REL))
        same = {"definition": {"digest": repo_digest, "snapshot_path": "x"}}
        self.assertIsNone(runs._definition_source_drift(self.ctx, same, SOURCE_REL))
        self.assertFalse(object_exists(self.root, self.blob))
        self.assertEqual(loose_objects(self.root), before)

    def test_existing_object_is_only_read(self):
        """对象已在库里（例如用户已暂存过）时只读，不重复写。"""
        git(self.root, "add", SOURCE_REL)
        self.assertTrue(object_exists(self.root, self.blob))
        before = loose_objects(self.root)
        digest = runs._repo_form_digest(self.root, SOURCE_REL,
                                        lambda *args: git(self.root, *args))
        self.assertIsNotNone(digest)
        self.assertEqual(loose_objects(self.root), before)


if __name__ == "__main__":
    unittest.main()
