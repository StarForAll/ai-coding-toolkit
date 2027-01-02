"""入口出口与参数切分必须指向真实成因（终审 P3-1/P3-2）。

- `definition`/`run` 缺子动作是用法错误，不是"非法路径条目"；
- 多值路径只按逗号/分号/换行切，空格属于路径（含空格路径因此可用）；
- `run finish --preview` 要给出指向 terminate 的明确出口，而不是"未知旗标"。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, runs  # noqa: E402


class UsageExitTest(unittest.TestCase):
    def test_definition_without_subaction_is_usage_error(self):
        handler = cli._runs_command("definition")
        with self.assertRaises(cli.CliError) as caught:
            handler(object(), cli.Args([]))
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        # 2026-12-11（R14）：`definition prepare` 已删除，合法子动作只剩 `validate`；
        # 未知子动作的 facts 必须列出当前集合，不能继续教育旧的 `prepare`。
        known = caught.exception.facts.get("known") or []
        self.assertIn("validate", known)
        self.assertNotIn("prepare", known)

    def test_run_without_subaction_is_usage_error(self):
        handler = cli._runs_command("run")
        with self.assertRaises(cli.CliError) as caught:
            handler(object(), cli.Args([]))
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_run_finish_rejects_preview_with_terminate_pointer(self):
        args = cli.Args(["finish", "--preview"])
        with self.assertRaises(cli.CliError) as caught:
            runs.finish(object(), args)
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIn("run terminate --run <id> --preview", caught.exception.facts.get("exits")[0])


class FilesArgSplitTest(unittest.TestCase):
    def test_space_stays_inside_path(self):
        self.assertEqual(cli._files_arg_entries(".wf/spec/space name.md"),
                         [".wf/spec/space name.md"])

    def test_comma_semicolon_newline_split(self):
        self.assertEqual(cli._files_arg_entries("a.md, b.md; c.md\nd.md"),
                         ["a.md", "b.md", "c.md", "d.md"])

    def test_empty_entries_ignored(self):
        self.assertEqual(cli._files_arg_entries(" , ;\n "), [])


if __name__ == "__main__":
    unittest.main()


class LintMaterialsTaskTest(unittest.TestCase):
    def test_retired_materials_report_is_rejected_without_task(self):
        """R4（2026-12-12）：材料身份退役——旧报告带该字段按格式拒绝，不要求 --task。"""
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            report = Path(root, "r.md")
            report.write_text(
                "```json\n{\"materials\": {\"identity\": \"sha256:" + "a" * 64 + "\"}}\n```\n",
                encoding="utf-8")

            class _Ctx:
                pass

            ctx = _Ctx()
            ctx.root = root
            result = cli.cmd_lint(ctx, cli.Args(["report", "--file", str(report)]))
            # 不再抛 "需要 --task"；该报告本身不合协议，按 WF_REVIEW_INVALID 报格式问题。
            self.assertEqual(result["code"], "WF_REVIEW_INVALID")

