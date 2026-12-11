"""准备记录的生命周期（2026-12-11 收敛：准备不再是人签/范围/WIP 通道）。

- `definition prepare` 不需要 `--authorization`，只写可选准备记录；
- `--end` 只写 `ended_at`，不因未提交定义路径阻断，也不写 WIP 处置；
- 旧准备记录（含 `authorization`/`retained_wip`）只读：结束时不改写、不消费、不阻断；
- 准备记录不再是 `run create` 的前置。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, runs  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def key(self):
        return "sess-test"

    def writer(self):
        return records.load_json(str(Path(self.root) / ".wf" / "writer.json"), {}) or {}


class _Args:
    def __init__(self, flags=(), values=None):
        self._flags = set(flags)
        self._values = dict(values or {})

    def flag(self, name):
        return name in self._flags

    def value(self, name):
        return self._values.get(name)


def _preparation(root, workflow_id="alpha"):
    return records.load_json(runs.preparation_path(str(root), workflow_id), None)


class PrepareWithoutAuthorizationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-prep-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".wf" / "preparations").mkdir(parents=True)
        (self.root / ".wf" / "user-workflows").mkdir(parents=True)

    def test_prepare_without_authorization_writes_record(self):
        result = runs.prepare(_Ctx(self.root), _Args(values={"--id": "alpha"}))
        self.assertEqual((result or {}).get("code", "WF_OK"), "WF_OK")
        record = _preparation(self.root) or {}
        self.assertEqual(record.get("id"), "alpha")
        self.assertNotIn("authorization", record)
        self.assertNotIn("scope_paths", record)
        self.assertNotIn("retained_wip", record)
        self.assertFalse((result.get("facts") or {}).get("ok"), "定义缺失时应报草稿事实")

    def test_removed_flags_are_not_registered(self):
        """准备不再接受范围授权/`--disposition`：入口注册表直接按未知旗标拒绝。"""
        from wflib import cli

        registered = cli.COMMAND_FLAGS["definition"]
        self.assertNotIn("--authorization", registered)
        self.assertNotIn("--authorization-draft", registered)
        self.assertNotIn("--disposition", registered)
        self.assertEqual(registered, {"--id", "--end"})


class EndPreparationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-prep-end-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".wf" / "preparations").mkdir(parents=True)
        (self.root / ".wf" / "user-workflows").mkdir(parents=True)
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text("# alpha\n", encoding="utf-8")

    def test_end_does_not_block_on_uncommitted_definition(self):
        records.write_json(runs.preparation_path(str(self.root), "alpha"), {
            "schema_version": 1, "id": "alpha",
            "definition_refs": [{"path": ".wf/user-workflows/alpha.md", "digest": "sha256:" + "0" * 64}],
            "validation": {"ok": True, "problems": []}, "ended_at": None,
        })
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text("# alpha 改过\n", encoding="utf-8")
        result = runs.prepare(_Ctx(self.root), _Args(flags={"--end"}, values={"--id": "alpha"}))
        self.assertEqual((result or {}).get("code", "WF_OK"), "WF_OK")
        record = _preparation(self.root) or {}
        self.assertTrue(record.get("ended_at"))
        self.assertNotIn("retained_wip", record)

    def test_old_record_fields_are_preserved_read_only(self):
        old = {
            "schema_version": 1, "id": "alpha",
            "authorization": {"source": "decision", "scope_paths": [".wf/user-workflows/alpha.md"]},
            "retained_wip": [{"path": ".wf/user-workflows/alpha.md", "risk": "r", "pending": ["p"]}],
            "validation": {"ok": True, "problems": []}, "ended_at": None,
        }
        records.write_json(runs.preparation_path(str(self.root), "alpha"), old)
        runs.prepare(_Ctx(self.root), _Args(flags={"--end"}, values={"--id": "alpha"}))
        record = _preparation(self.root) or {}
        self.assertEqual(record.get("authorization"), old["authorization"])
        self.assertEqual(record.get("retained_wip"), old["retained_wip"])

    def test_end_without_record_is_incomplete(self):
        with self.assertRaises(runs.DefinitionError) as caught:
            runs.prepare(_Ctx(self.root), _Args(flags={"--end"}, values={"--id": "alpha"}))
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")

    def test_idempotent_end(self):
        records.write_json(runs.preparation_path(str(self.root), "alpha"), {
            "schema_version": 1, "id": "alpha", "validation": {"ok": True, "problems": []},
            "ended_at": records.now_str(),
        })
        before = _preparation(self.root)
        result = runs.prepare(_Ctx(self.root), _Args(flags={"--end"}, values={"--id": "alpha"}))
        self.assertEqual((result or {}).get("code", "WF_OK"), "WF_OK")
        self.assertEqual(_preparation(self.root), before)


class PreparationNoLongerPrerequisiteTest(unittest.TestCase):
    def test_run_create_has_no_preparation_gate(self):
        source = Path(runs.__file__).read_text(encoding="utf-8")
        self.assertNotIn("_preparation_problems", source)
        self.assertNotIn("retained_preparation_wip", source)

    def test_preparation_helper_not_exported(self):
        for name in ("prepare_scope_digest", "_prepare_authorization",
                     "_resolve_preparation_authorization", "retained_preparation_wip"):
            self.assertFalse(hasattr(runs, name), name)


if __name__ == "__main__":
    unittest.main()
