#!/usr/bin/env python3
"""Migrated r68/r71 field variants retain rejection and no-false-verdict checks."""
import json

from scripts.tests.wf_review.test_report_input_single_source import ImportHarness, payload, review
from scripts.tests.wf_review.test_review_coverage import DecideHarness, AXES, records


class ReportVariantTest(ImportHarness):
    def assert_rejected_without_verdict(self, body):
        path = self.write(body)
        with self.assertRaises(review.ReviewError) as caught:
            self.import_report(path)
        self.assertEqual(caught.exception.code, 'WF_REVIEW_INVALID')
        task = json.loads((self.task_dir / 'task.json').read_text())
        reviews = task.get('reviews') or {}
        self.assertIsNone(reviews.get('result'))
        # `attempts[]` 已退役（2026-12-10）：不再写、也不再读。断言它**没有被写出来**，
        # 比"里面没有 fail 条目"更有区分力（后者对空集合恒真，等于没有断言）。
        self.assertFalse(reviews.get('attempts'))

    def test_r71_axis_variants_are_gaps_or_rejected(self):
        """未声明/空轴按缺口处理（不拒判）；未知轴/非法结论才是输入不成立。"""
        valid = dict(payload()['axes'])
        missing = dict(valid)
        missing.pop('testability')
        for label, axes in (('empty', {}), ('only', {'range': 'pass'}),
                            ('missing', missing)):
            with self.subTest(variant=label):
                shared = review.report_input_problems(payload(axes=axes))
                self.assertEqual(shared["checks"]["axes"], [])
                self.assertTrue(shared["gaps"])
                self.assertEqual(shared["verdict"], "pass")
        for label, axes in (('unknown', dict(valid, extra='pass')),
                            ('bad-conclusion', dict(valid, range='maybe'))):
            with self.subTest(variant=label):
                shared = review.report_input_problems(payload(axes=axes))
                self.assertTrue(shared["checks"]["axes"])
                self.assertIsNone(shared["verdict"])

    def test_r68_invalid_report_inputs_are_rejected_before_verdict(self):
        axes = dict(payload()['axes'], testability={'conclusion': 'fail', 'basis': 'missing'})
        for label, body in (
                ('blocking', payload(findings=[{'id': 'F1', 'severity': 'blocker', 'summary': 'blocking'}])),
                ('empty-scope', payload(**{'read-scope': []})),
                ('fail-without-evidence', payload(axes=axes))):
            with self.subTest(variant=label):
                self.assert_rejected_without_verdict(body)


class LegacyScopeExceptionTest(DecideHarness):
    def test_r68_legacy_scope_exceptions_do_not_block_valid_review(self):
        self.stage(AXES)
        task_path = self.task_dir / 'task.json'
        task = json.loads(task_path.read_text())
        for imported in task['reviews']['imported']:
            path = self.root / imported['report_path']
            text = path.read_text()
            text = text.replace('"findings": []', '"scope-exceptions": ["legacy note"], "findings": []')
            path.write_text(text)
            imported['report_digest'] = records.file_digest(path)
        records.write_json(task_path, task)
        self.decide()
        saved = json.loads(task_path.read_text())
        self.assertEqual(saved['reviews']['result']['verdict'], 'pass')


class ReportRevisionTest(ImportHarness):
    """判定前的报告修正：接受并留 revision；判定后不可替换。"""

    def _record(self):
        return json.loads((self.task_dir / "task.json").read_text())

    def test_pre_verdict_revision_is_accepted_with_history(self):
        self.import_report(self.write(payload()))
        first = self._record()["reviews"]["imported"][0]
        changed = payload()
        changed["axes"]["range"] = "uncovered"
        result = self.import_report(self.write(changed))
        self.assertEqual(result["code"], "WF_OK")
        entry = self._record()["reviews"]["imported"][0]
        self.assertTrue(entry.get("revisions"), entry)
        self.assertEqual(entry["revisions"][0]["digest"], first["report_digest"])
        self.assertNotEqual(entry["report_digest"], first["report_digest"])

    def test_same_content_reimport_keeps_existing_revisions(self):
        """2026-12-22（复核 P7）：A → B → B 与判定后同内容重复导入都不得清空 revisions。"""
        self.import_report(self.write(payload()))
        changed = payload()
        changed["axes"]["range"] = "uncovered"
        self.import_report(self.write(changed))
        entry = self._record()["reviews"]["imported"][0]
        self.assertEqual(len(entry.get("revisions") or []), 1, entry)
        # 判定前后同内容重复导入：导入记录重建，但历史必须原样保留。
        self.import_report(self.write(changed))
        self.assertEqual(self._record()["reviews"]["imported"][0].get("revisions"),
                         entry["revisions"])
        task = self._record()
        task.setdefault("reviews", {})["result"] = {"verdict": "pass", "round": 1}
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "pass",
                                      "slots": ["pi"], "image": {}}]
        records.write_json(self.task_dir / "task.json", task)
        self.import_report(self.write(changed))
        self.assertEqual(self._record()["reviews"]["imported"][0].get("revisions"),
                         entry["revisions"])

    def test_post_verdict_revision_is_rejected(self):
        self.import_report(self.write(payload()))
        task = self._record()
        task.setdefault("reviews", {})["result"] = {"verdict": "pass", "round": 1}
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "pass",
                                      "slots": ["pi"], "image": {}}]
        records.write_json(self.task_dir / "task.json", task)
        changed = payload()
        changed["axes"]["range"] = "uncovered"
        with self.assertRaises(review.ReviewError) as caught:
            self.import_report(self.write(changed))
        self.assertEqual(caught.exception.code, "WF_REVIEW_INVALID")
