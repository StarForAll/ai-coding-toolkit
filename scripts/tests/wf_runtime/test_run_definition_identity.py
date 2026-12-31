"""run 记录组必须带当前定义身份（definition.workflow_id）。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..",
                                "docs", "workflows", "wf", "payload", "lib"))

from wflib import runs  # noqa: E402


class RunDefinitionIdentityTest(unittest.TestCase):
    def test_record_group_requires_definition_workflow_id(self):
        ctx = type("Ctx", (), {"root": "/tmp/wf-definition-identity"})()
        run = {
            "id": "2026-" + "a" * 32,
            "definition": {
                "digest": "sha256:" + "b" * 64,
                "snapshot_path": ".wf/workflow-runs/2026-" + "a" * 32 + "/definition.md",
            },
        }
        with self.assertRaises(runs.DefinitionError) as caught:
            runs.record_group(ctx, run, run["id"])
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertIn("definition.workflow_id", caught.exception.facts.get("reason", ""))


if __name__ == "__main__":
    unittest.main()
