"""prefs 的人签必须绑定本次取值（final-audit F7）。

缺陷形态：`prefs set --decision` 只核决定文件六字段形状，`choice` 是自由文本，
任何旧的人签决定都能被复用来改本机偏好——人签因此不约束"改了什么"，
只剩一次无消费点的形式摩擦。判据：决定的 choice 就是偏好值域（ask_always/
ai_decides），必须与 `--value` 一致；值域/类名在写前校验，非法输入不落盘。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, judgments  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


def _decision(path, choice):
    Path(path).write_text(json.dumps({
        "source": "human:test",
        "at": "2026-11-29T10:00:00+08:00",
        "subject": "把某类判断的偏好设为 " + choice,
        "object_digest": "",
        "choice": choice,
        "reason": "测试",
    }, ensure_ascii=False), encoding="utf-8")


class PrefsDecisionBindingTest(unittest.TestCase):
    def test_missing_decision_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(cli.CliError) as caught:
                cli.cmd_prefs(_Ctx(root), cli.Args(["set", "--kind", "关闭", "--value", "ask_always"]))
            self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
            self.assertFalse(Path(judgments.prefs_path(root)).exists())

    def test_choice_must_match_value(self):
        with tempfile.TemporaryDirectory() as root:
            decision = Path(root, "d.json")
            _decision(decision, "ai_decides")
            with self.assertRaises(cli.CliError) as caught:
                cli.cmd_prefs(_Ctx(root), cli.Args([
                    "set", "--kind", "关闭", "--value", "ask_always",
                    "--decision", str(decision)]))
            self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
            self.assertEqual(judgments.load_prefs(root), {})

    def test_matching_choice_is_applied(self):
        with tempfile.TemporaryDirectory() as root:
            decision = Path(root, "d.json")
            _decision(decision, "ask_always")
            result = cli.cmd_prefs(_Ctx(root), cli.Args([
                "set", "--kind", "关闭", "--value", "ask_always",
                "--decision", str(decision)]))
            self.assertEqual(result["code"], "WF_OK")
            self.assertEqual(judgments.load_prefs(root), {"关闭": "ask_always"})

    def test_unknown_value_is_usage_error_without_writing(self):
        with tempfile.TemporaryDirectory() as root:
            decision = Path(root, "d.json")
            _decision(decision, "always")
            with self.assertRaises(cli.CliError) as caught:
                cli.cmd_prefs(_Ctx(root), cli.Args([
                    "set", "--kind", "关闭", "--value", "always",
                    "--decision", str(decision)]))
            self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
            self.assertFalse(Path(judgments.prefs_path(root)).exists())


if __name__ == "__main__":
    unittest.main()
