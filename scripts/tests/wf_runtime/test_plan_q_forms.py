"""plan-q 起始行的近格式：列表/编号/标题前缀应被识别（2026-11-30 盲审 4）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class PlanQFormsTest(unittest.TestCase):
    def test_list_numbered_heading_are_recognized(self):
        text = "\n".join([
            "plan-q-1：plain",
            "- plan-q-2：bullet",
            "1. plan-q-3：numbered",
            "### plan-q-4：heading",
        ])
        self.assertEqual(tasks.extract_plan_questions(text),
                         ["plan-q-1", "plan-q-2", "plan-q-3", "plan-q-4"])

    def test_blockquote_and_fence_are_excluded(self):
        text = "\n".join(["> plan-q-1：quoted", "```", "plan-q-2：fenced", "```", "plan-q-3：plain"])
        self.assertEqual(tasks.extract_plan_questions(text), ["plan-q-3"])

    def test_html_comments_are_not_near_format_noise(self):
        # 模板 prd.md 的注释里就写着 `plan-q-<n>：`；注释是格式说明，不是使用位点。
        text = "\n".join([
            "<!-- 需要人裁决的问题按 `plan-q-<n>：` 起始行编号 -->",
            "<!--",
            "plan-q-1：示例（多行注释内）",
            "-->",
            "plan-q-2：真正的问题",
        ])
        self.assertEqual(tasks.near_plan_q_lines(text), [])

    def test_near_format_lines_are_still_reported(self):
        text = "详见 plan-q-1：句中的引用不会被提取，但必须作为近似格式上报"
        self.assertEqual(len(tasks.near_plan_q_lines(text)), 1)

    def test_default_prd_template_has_no_near_format_warning(self):
        template = (REPO / "docs" / "workflows" / "wf" / "payload" / "templates"
                    / "task" / "prd.md")
        self.assertEqual(tasks.near_plan_q_lines(template.read_text(encoding="utf-8")), [])

    def test_html_comments_are_not_extracted(self):
        # 多行注释里的 plan-q 行不是使用位点：既不能进问题全集，也不能触发编号连续性阻断。
        text = "<!--\nplan-q-2：说明\n-->\nplan-q-1：真问题"
        self.assertEqual(tasks.extract_plan_questions(text), ["plan-q-1"])
        self.assertEqual(tasks.near_plan_q_lines(text), [])

    def test_unterminated_markup_is_reported(self):
        # 未闭合的注释/围栏会让提取静默变空（fail-open）：必须当输入不合法报出来。
        self.assertTrue(tasks.plan_q_markup_problems("<!-- 漏收尾\nplan-q-1：真问题"))
        self.assertTrue(tasks.plan_q_markup_problems("```\nplan-q-1：真问题"))
        self.assertEqual(tasks.plan_q_markup_problems("<!-- ok -->\n```\n```\nplan-q-1：x"), [])

    def test_plan_q_inside_comment_is_a_warning_not_a_block(self):
        # 注释/引用块里的 plan-q 不参与提取（机制稿 §1.3），但必须提示作者，不硬阻断。
        self.assertEqual(tasks.plan_q_markup_problems("<!-- plan-q-1：要不要拆任务？ -->"), [])
        self.assertEqual(tasks.plan_q_hidden_lines("<!-- plan-q-1：要不要拆任务？ -->"), [1])
        self.assertEqual(tasks.plan_q_hidden_lines("<!-- 格式：plan-q-<n>： -->"), [])


if __name__ == "__main__":
    unittest.main()
