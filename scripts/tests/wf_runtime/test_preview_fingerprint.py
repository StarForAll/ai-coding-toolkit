"""E1+E2：维护入口的预览确认改为 8 位短指纹，且不再打印 32 位随机串。

历史缺陷（backlog E1/E2 · 人裁乙）：
- E1：`repair --dispose` 与 `uninstall --purge` 要求人抄 32 位随机令牌，正常路径没有免抄通道；
- E2：这串随机令牌被打印到 stdout，进日志/滚动缓冲，等于把"确认"变成一个可复制粘贴的字符串。

现在：指纹 = **本次预览摘要的前 8 位**，预览一变指纹就变；漂移防护仍在应用路径——
确认后在同一把锁内重算预览并比对摘要（指纹只回答"确认的是哪一版预览"）。
"""

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BIN = REPO / "docs" / "workflows" / "wf" / "payload" / "bin"


def load(name):
    spec = importlib.util.spec_from_file_location(f"wf_{name}", BIN / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PreviewFingerprintTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repair = load("repair")

    def test_fingerprint_is_the_first_8_hex_of_the_preview_digest(self):
        preview = {"operation": "x", "paths": ["a"]}
        token = self.repair.PreviewToken()
        issued = token.issue(preview)
        self.assertRegex(issued, r"^[0-9a-f]{8}$")
        self.assertTrue(token.digest().startswith("sha256:"))
        self.assertEqual(issued, token.digest().split(":", 1)[1][:8])
        self.assertTrue(token.confirm(issued))
        self.assertFalse(token.confirm("00000000"))

    def test_same_preview_same_fingerprint_and_different_preview_differs(self):
        first = self.repair.PreviewToken().issue({"paths": ["a"]})
        second = self.repair.PreviewToken().issue({"paths": ["a"]})
        other = self.repair.PreviewToken().issue({"paths": ["b"]})
        self.assertEqual(first, second)          # 派生值，不是随机串
        self.assertNotEqual(first, other)

    def test_invalidated_preview_no_longer_accepts_the_fingerprint(self):
        token = self.repair.PreviewToken()
        issued = token.issue({"paths": ["a"]})
        token.invalidate()
        self.assertFalse(token.confirm(issued))
        self.assertFalse(token.revalidate(issued))

    def test_no_random_long_token_is_printed_or_generated(self):
        for name in ("repair.py", "uninstall.py"):
            source = (BIN / name).read_text(encoding="utf-8")
            self.assertNotIn("令牌", source, f"{name} 仍在打印令牌")
            self.assertNotIn("secrets.token_hex(16)", source,
                             f"{name} 仍在生成 32 位随机令牌")
        # 也不允许在 issue() 里留随机源：指纹必须是预览摘要的派生值
        source = (BIN / "repair.py").read_text(encoding="utf-8")
        issue_body = source[source.index("    def issue(self, preview):"):]
        issue_body = issue_body[:issue_body.index("    def confirm(self")]
        self.assertNotIn("token_hex", issue_body)

    def test_preview_digest_flag_is_accepted_instead_of_stdin(self):
        """R10（2026-12-11）：`--preview-digest` 与终端输入二选一；非交互给旗标即可应用。"""
        self.assertEqual(self.repair.preview_confirmation("0123abcd"), "0123abcd")
        self.assertEqual(self.repair.preview_confirmation("  0123abcd  "), "0123abcd")

    def test_missing_confirmation_in_non_tty_returns_none(self):
        """没有旗标、stdin 又不是 TTY：返回 None，由调用方给带回旗标提示的出口。"""
        import io
        from unittest import mock

        class _NoTty(io.StringIO):
            def isatty(self):
                return False

        with mock.patch.object(self.repair.sys, "stdin", _NoTty("")):
            self.assertIsNone(self.repair.preview_confirmation(None))

    def test_tty_accepts_y_as_confirmation_of_the_current_fingerprint(self):
        import io
        from unittest import mock

        class _Tty(io.StringIO):
            def isatty(self):
                return True

        with mock.patch.object(self.repair.sys, "stdin", _Tty("y\n")):
            self.assertEqual(self.repair.preview_confirmation(None, "abcd1234"), "abcd1234")

    def test_non_tty_y_is_not_treated_as_confirmation(self):
        token = self.repair.PreviewToken()
        issued = token.issue({"paths": ["a"]})
        supplied = self.repair.preview_confirmation("y", issued)
        self.assertEqual(supplied, "y")
        self.assertFalse(token.confirm(supplied))

    def test_three_scripts_expose_the_flag_and_the_shared_helper(self):
        payload = REPO / "docs" / "workflows" / "wf" / "payload"
        for path in (payload / "install.py", BIN / "repair.py", BIN / "uninstall.py"):
            source = path.read_text(encoding="utf-8")
            self.assertIn('"--preview-digest"', source, f"{path.name} 未暴露 --preview-digest")
            self.assertIn("def preview_confirmation(preview_digest=None, fingerprint=None):", source,
                          f"{path.name} 缺唯一确认助手")
            self.assertNotIn('sys.stdin.readline().strip() if sys.stdin else ""', source,
                             f"{path.name} 仍在直接读 stdin 确认")

    def test_payload_scripts_do_not_expose_test_only_flags(self):
        payload = REPO / "docs" / "workflows" / "wf" / "payload"
        for path in (payload / "install.py", BIN / "repair.py", BIN / "uninstall.py"):
            source = path.read_text(encoding="utf-8")
            for token in ("--nonce", "--token-parity-check",
                          "PARITY_PREVIEW", "token_parity_check"):
                self.assertNotIn(token, source, f"{path.name} 仍暴露测试专用符号 {token}")

    def test_uninstall_json_preview_is_single_json(self):
        with tempfile.TemporaryDirectory() as root:
            install_dir = Path(root) / ".wf/install"
            install_dir.mkdir(parents=True)
            manifest = {"version": "0.1.0", "assets": [], "gitignore_managed": {
                "begin_marker": "# wf-managed-v1", "end_marker": "# wf-managed-end",
                "lines": []}}
            manifest_path = install_dir / "release-manifest.json"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
            digest = "sha256:" + hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            (install_dir / "installation.json").write_text(json.dumps({
                "version": "0.1.0", "release_ref": "refs/tags/wf-v0.1.0",
                "manifest_digest": digest, "roots": [], "assets": [],
            }), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(BIN / "uninstall.py"), "--project", root, "--json"],
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["facts"].get("preview_fingerprint"))
            self.assertIn("preview", payload["facts"])

    def test_real_preview_prints_an_8_hex_fingerprint(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            result = subprocess.run(
                [sys.executable, str(BIN / "repair.py"), "--project", root],
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            match = re.search(r"^预览指纹：([0-9a-f]{8})$", result.stdout, re.M)
            self.assertIsNotNone(match, result.stdout)


if __name__ == "__main__":
    unittest.main()
