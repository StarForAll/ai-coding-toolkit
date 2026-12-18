"""归档回执与 `--include-check-logs` 的实际行为同源（2026-12-05，批 3 / C2，人裁 E-2）。

防的失败：预览与成功回显**无条件**宣称"最后一轮 Check 日志已强制入库"，而实际是否强制
取决于 `--include-check-logs`（`_direct_archive` 组装的 argv 从不带它）。直收工是速查页
推荐的路径，于是推荐路径上系统在说假话。

人裁 E-2（2026-12-05）：保留可选语义——默认尊重 `.gitignore`，只有显式旗标才 `git add -f`。
因此本文件锁两侧：给旗标→"已强制入库"；不给→"未入库"。文案与行为必须同源。
"""

import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TASKS = REPO / "docs" / "workflows" / "wf" / "payload" / "lib" / "wflib" / "tasks.py"


class ArchiveCheckLogHonestyTest(unittest.TestCase):
    def setUp(self):
        self.source = TASKS.read_text(encoding="utf-8")

    def test_no_unconditional_forced_claim(self):
        """`已强制入库` 只能在"给了旗标"的分支里出现。"""
        for match in re.finditer(r"最后一轮 Check 日志已强制入库", self.source):
            window = self.source[max(0, match.start() - 900):match.start()]
            self.assertIn("_forced", window,
                          "无条件宣称已强制入库：文案必须按 --include-check-logs 的实际结果分叉")

    def test_docstring_matches_opt_in_semantics(self):
        i = self.source.index("def _commit_paths(")
        doc = self.source[i:i + 2600]
        self.assertIn("--include-check-logs", doc)
        self.assertIn("可选", doc)
        self.assertNotIn("人裁 2026-12-04：最后一轮 Check 日志强制入库", doc,
                         "docstring 仍是已被 E-2 取代的旧人裁")

    def test_flag_actually_reaches_force_paths(self):
        """`--include-check-logs` 必须真的接到 `force_paths`，否则文案说"已入库"也是假的。"""
        self.assertIn('if args.flag("--include-check-logs") else None', self.source)
        self.assertEqual(self.source.count("_last_check_log_paths("), 2,
                         "`_last_check_log_paths` 只服务首次归档的 --include-check-logs；续做按固定清单")


if __name__ == "__main__":
    unittest.main()
