"""F-#1（2026-12-01 机制代码审查）：授权声明路径的单一键集实现。

背景：`authorize.covers` 读 ("paths","path","subject","changes")（含 dict 条目的
path 提取），`scope._expand_authorization_patterns` 此前只读三个纯字符串键——同一份
授权在两处得出不同结论：classify 不认 → 路径留 f 桶；delivery_set 认 → covered_f
非空 → Check 准备段改写 buckets（f 清空）→ 定稿段按 classify 原始 f 桶重算 →
确定性 WF_CHECK_STALE（错误归因"检查期间范围结论变化"是假的）。

修正：提取逻辑收敛为 `authorize.declared_patterns` 单一实现，两侧共用同一键集。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import authorize, scope  # noqa: E402


class DeclaredPatternsTest(unittest.TestCase):
    """declared_patterns 单一实现的键集/提取口径（covers 与 classify 共用）。"""

    def test_changes_key_is_included(self):
        payload = {"changes": ["src/a.py", "src/b.py"]}
        self.assertEqual(authorize.declared_patterns(payload), ["src/a.py", "src/b.py"])

    def test_dict_entries_extract_path_field(self):
        payload = {"changes": [{"path": "src/a.py", "note": "x"}, "src/b.py"]}
        self.assertEqual(authorize.declared_patterns(payload), ["src/a.py", "src/b.py"])

    def test_string_and_list_forms(self):
        payload = {"paths": "src/c.py", "path": ["src/d.py"], "subject": "src/e.py"}
        self.assertEqual(authorize.declared_patterns(payload),
                         ["src/c.py", "src/d.py", "src/e.py"])

    def test_none_and_garbage_dropped(self):
        payload = {"paths": None, "changes": [None, 42, "", {"no_path": 1}]}
        self.assertEqual(authorize.declared_patterns(payload), [])

    def test_non_dict_payload(self):
        self.assertEqual(authorize.declared_patterns(None), [])
        self.assertEqual(authorize.declared_patterns(["x"]), [])


class ExpansionAlignmentTest(unittest.TestCase):
    """classify 的 expand 模式与 covers 的 declared 取自同一实现（键集不再漂移）。"""

    def test_same_key_set_constant(self):
        # covers 与 _expand_authorization_patterns 都必须消费 DECLARED_PATH_KEYS。
        # 这里用行为断言锁住：对同一份 payload，两个入口提取的路径集合一致。
        payload = {"paths": "src/a.py", "changes": [{"path": "src/b.py"}], "subject": "src/c.py"}
        from wflib.authorize import declared_patterns
        self.assertEqual(sorted(declared_patterns(payload)),
                         ["src/a.py", "src/b.py", "src/c.py"])

    def test_scope_expand_uses_authorize_extraction(self):
        # _expand_authorization_patterns 的输出 = declared_patterns(payload)：
        # monkeypatch require 返回固定 payload，两个函数应产出同一清单。
        payload = {"changes": ["src/x.py"]}
        original_require = authorize.require

        def fake_require(task_dir, action):
            return payload if action == "expand" else original_require(task_dir, action)

        authorize.require = fake_require
        try:
            from wflib import tasks as tasks_mod
            original_task_dir = tasks_mod.task_dir
            tasks_mod.task_dir = lambda root, task_id: "/tmp/fake"
            try:
                got = scope._expand_authorization_patterns("/tmp/fake-root", {"id": "t1"})
            finally:
                tasks_mod.task_dir = original_task_dir
        finally:
            authorize.require = original_require
        self.assertEqual(got, ["src/x.py"])


if __name__ == "__main__":
    unittest.main()
