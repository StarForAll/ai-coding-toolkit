"""速查页的机械一致性：命令名与错误码必须仍存在（给新增投放资产一个消费者）。"""
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli  # noqa: E402

QUICK = REPO / "docs" / "workflows" / "wf" / "payload" / "workflows" / "quick-reference.md"
MANIFEST = REPO / "docs" / "workflows" / "wf" / "dev-manifest.json"
CODES = REPO / "docs" / "workflows" / "wf" / "payload" / "protocol" / "codes.json"


class QuickReferenceContractTest(unittest.TestCase):
    def test_commands_still_exist(self):
        text = QUICK.read_text(encoding="utf-8")
        # 表里作为“入口”列出的 CLI 命令；wf install / wf-start / wf-finish 是系统命令或 skill，不在此列。
        self.assertNotIn("`enable", text)
        for name in ("task-new", "run", "task-approve", "task-start", "task-check",
                     "archive", "stop", "status", "task-pause", "task-resume",
                     "review-launch", "review-import", "review-decide",
                     "authorize"):
            self.assertIn(f"`{name}", text, f"速查页缺少入口 {name}")
            self.assertIn(name, cli.COMMAND_HELP, f"速查页引用了不存在的命令 {name}")

    def test_error_codes_still_exist(self):
        import re
        codes = json.loads(CODES.read_text(encoding="utf-8"))["codes"]
        for code in sorted(set(re.findall(r"WF_[A-Z0-9_]+", QUICK.read_text(encoding="utf-8")))):
            self.assertIn(code, codes, f"速查页引用了码表不存在的 {code}")

    def test_table_rows_keep_the_header_column_count(self):
        """2026-12-04 盲审（r50 P1）：表行必须与表头同列数。

        多格会把后段（第二种批准形态/plan-q/退出码）挤出渲染视图；少格会让
        “人工动作/阻断出口”两列消失——两种都让速查页失去“一眼定位”的作用。
        """
        rows = [line for line in QUICK.read_text(encoding="utf-8").splitlines()
                if line.strip().startswith("|")]
        header = next(row for row in rows if row.split("|")[1].strip() == "时刻")
        expected = len(header.split("|")) - 2
        for row in rows:
            if set(row.replace("|", "").strip()) <= set("-: "):
                continue          # 分隔行
            cells = len(row.split("|")) - 2
            self.assertEqual(cells, expected, f"速查页列数不一致（应为 {expected}）：{row[:60]}")

    def test_asset_is_registered(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        paths = {item.get("source_path") for item in manifest["assets"]}
        self.assertIn("payload/workflows/quick-reference.md", paths)
        item = next(i for i in manifest["assets"]
                    if i.get("source_path") == "payload/workflows/quick-reference.md")
        self.assertEqual(item.get("kind"), "workflow")
        self.assertTrue(item.get("required"))
        # 维护命令是系统级脚本，不在项目 CLI 的 COMMAND_HELP 里；确认脚本仍随发行树存在。
        for script in ("install.py", "bin/repair.py", "bin/uninstall.py"):
            self.assertTrue((REPO / "docs" / "workflows" / "wf" / "payload" / script).exists(),
                            f"速查页引用的维护入口 {script} 不存在")

    def test_table_moments_are_unique(self):
        text = QUICK.read_text(encoding="utf-8")
        moments = []
        for line in text.splitlines():
            if not line.startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not cells or set(cells[0]) <= set("-: "):
                continue
            if cells[0] == "时刻":
                continue
            moments.append(cells[0])
        self.assertTrue(moments)
        self.assertEqual(len(moments), len(set(moments)), f"速查时刻重复: {moments}")


if __name__ == "__main__":
    unittest.main()
