"""准备记录已退役（2026-12-11，R14）：`definition validate` 是唯一定义校验入口。

`definition prepare` 与 `.wf/preparations/<id>.json` 的写入已删除。旧目录按 **legacy** 忽略：
存在时不写、不迁移、不报外来、不参与任何门禁。校验只读定义文件本身。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, runs  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def key(self):
        return "sess-test"


class _Args:
    def __init__(self, values=None):
        self._values = dict(values or {})

    def flag(self, name):
        return False

    def value(self, name):
        return self._values.get(name)


class PrepareRetiredTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-prep-retired-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".wf" / "preparations").mkdir(parents=True)
        (self.root / ".wf" / "user-workflows").mkdir(parents=True)

    def test_prepare_command_is_gone(self):
        self.assertEqual(tuple(cli.SUBACTIONS["definition"]), ("validate",))
        self.assertFalse(hasattr(runs, "prepare"))
        self.assertFalse(hasattr(runs, "preparation_path"))
        self.assertNotIn("--end", cli.COMMAND_FLAGS["definition"])

    def test_validate_writes_no_preparation_record(self):
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text(
            "# alpha\n\n没有定义标记的草稿\n", encoding="utf-8")
        with self.assertRaises(runs.DefinitionError):
            runs.validate(_Ctx(self.root), _Args({"--id": "alpha"}))
        self.assertEqual(list((self.root / ".wf" / "preparations").iterdir()), [],
                         "定义校验不得写准备记录")

    def test_legacy_preparation_directory_is_ignored(self):
        legacy = self.root / ".wf" / "preparations" / "alpha.json"
        legacy_payload = {"schema_version": 1, "id": "alpha",
                          "authorization": {"scope_paths": [".wf/user-workflows/alpha.md"]},
                          "retained_wip": [{"path": ".wf/user-workflows/alpha.md"}],
                          "validation": {"ok": False, "problems": []}, "ended_at": None}
        records.write_json(legacy, legacy_payload)
        before = legacy.read_bytes()
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text(
            "# alpha\n\n没有定义标记的草稿\n", encoding="utf-8")
        with self.assertRaises(runs.DefinitionError):
            runs.validate(_Ctx(self.root), _Args({"--id": "alpha"}))
        self.assertEqual(legacy.read_bytes(), before, "旧准备记录只读：不改写、不收口")
        self.assertEqual(json.loads(legacy.read_text(encoding="utf-8")), legacy_payload)

    def test_run_finish_record_group_does_not_read_preparations(self):
        source = Path(runs.__file__).read_text(encoding="utf-8")
        self.assertNotIn("PREPARATIONS_REL", source)
        self.assertNotIn("_prep_rel", source)
        # 旧目录仍可作为 `--out` 之外的路径存在，但不再进记录组。
        self.assertNotIn('".wf/preparations/"', source)

    def test_draft_out_cannot_target_legacy_preparations(self):
        class _DraftArgs(_Args):
            def value(self, name):
                return ".wf/preparations/alpha.json" if name == "--out" else None

        path, problem = runs._write_draft_file(_Ctx(self.root), _DraftArgs(), {}, "x.json")
        self.assertIsNone(path)
        self.assertIn(".wf/.runtime/", (problem or {}).get("reason", ""))


if __name__ == "__main__":
    unittest.main()
