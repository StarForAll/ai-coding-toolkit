"""T02：历史验收来源独立于发行 tag 轮转（作者侧）。

不可变清单登记明确的提交身份与发行树摘要；解析时：
- 不读取/依赖作者仓库的本地 tag；
- 在隔离 Git 副本中检出登记提交，校验提交、发行树对象与文件内容摘要；
- 缺少历史来源时显式报错，不静默跳过、不用当前 release 顶替。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / "tests"))

from wf_acceptance import harness as H  # noqa: E402


class HistoricalSourceTest(unittest.TestCase):
    def setUp(self):
        H._TAG_SOURCES.clear()
        self._saved = (H.REPO, H.HISTORICAL_SOURCES_FILE)

    def tearDown(self):
        H.REPO, H.HISTORICAL_SOURCES_FILE = self._saved
        H._TAG_SOURCES.clear()

    def test_manifest_has_fixed_identities_and_digests(self):
        with open(H.HISTORICAL_SOURCES_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        sources = data.get("sources") or {}
        for tag in ("wf-v0.0.79", "wf-v0.0.80", "wf-v0.0.81", "wf-v0.0.82", "wf-v0.0.83"):
            self.assertIn(tag, sources, tag)
            entry = sources[tag]
            self.assertRegex(entry.get("commit", ""), r"^[0-9a-f]{40}$")
            self.assertRegex(entry.get("release_tree", ""), r"^[0-9a-f]{40}$")
            self.assertTrue(str(entry.get("release_tree_digest", "")).startswith("sha256:"))
            self.assertEqual(entry.get("version"), tag[len("wf-v"):])

    def test_missing_tag_in_author_repo_does_not_break_resolution(self):
        # wf-v0.0.79 当前没有本地 tag，但登记提交仍在历史里，必须可解析且不依赖 tag。
        if subprocess.run(["git", "rev-parse", "refs/tags/wf-v0.0.79^{commit}"],
                          cwd=str(REPO), capture_output=True).returncode == 0:
            self.skipTest("wf-v0.0.79 tag 当前存在；本用例只验证缺 tag 场景")
        source = H.historical_source("wf-v0.0.79")
        self.assertNotIn(str(REPO), source)
        with open(os.path.join(source, "wf-release.json"), "r", encoding="utf-8") as handle:
            self.assertEqual(json.load(handle).get("version"), "0.0.79")
        self.assertTrue(os.path.isfile(os.path.join(source, "install.py")))

    def test_resolution_survives_tag_rotation_in_isolated_clone(self):
        tmp = Path(tempfile.mkdtemp(prefix="wf-t02-clone-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        clone = tmp / "repo"
        done = subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(REPO), str(clone)],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        # 模拟后续发行轮转：删掉所有发行 tag 并移动一个 tag 到别的提交
        for line in subprocess.run(["git", "tag", "--list", "wf-v*"], cwd=str(clone),
                                   capture_output=True, text=True).stdout.splitlines():
            subprocess.run(["git", "tag", "-d", line], cwd=str(clone),
                           capture_output=True, check=True)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(clone),
                              capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "tag", "wf-v0.0.79", head], cwd=str(clone), check=True)
        manifest_rel = Path("scripts") / "tests" / "wf_acceptance" / "historical_sources.json"
        (clone / manifest_rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(str(H.HISTORICAL_SOURCES_FILE), str(clone / manifest_rel))
        H.REPO = str(clone)
        H.HISTORICAL_SOURCES_FILE = str(clone / manifest_rel)
        H._TAG_SOURCES.clear()
        source = H.historical_source("wf-v0.0.79")
        self.assertNotEqual(Path(source).resolve(), (REPO / "docs" / "workflows" / "wf-release").resolve())
        with open(os.path.join(source, "wf-release.json"), "r", encoding="utf-8") as handle:
            self.assertEqual(json.load(handle).get("version"), "0.0.79")
        # 隔离副本里的 tag 是解析器按登记提交新建的，不是把当前 release 当旧版本
        actual = subprocess.run(["git", "rev-parse", "refs/tags/wf-v0.0.79^{commit}"],
                                cwd=source, capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(actual, "372cc063d996effdeedbdfcded4d07780db70b29")

    def _write_manifest(self, payload):
        path = Path(tempfile.mkstemp(prefix="wf-t02-manifest-", suffix=".json")[1])
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        H.HISTORICAL_SOURCES_FILE = str(path)
        H._TAG_SOURCES.clear()
        return path

    def test_unregistered_source_fails_explicitly(self):
        self._write_manifest({"schema_version": 1, "sources": {}})
        with self.assertRaises(RuntimeError) as caught:
            H.historical_source("wf-v0.0.79")
        self.assertIn("未登记", str(caught.exception))

    def test_missing_commit_object_fails_explicitly(self):
        self._write_manifest({"schema_version": 1, "sources": {
            "wf-v0.0.79": {"version": "0.0.79", "commit": "0" * 40,
                           "release_tree": "0" * 40,
                           "release_tree_digest": "sha256:" + "0" * 64}}})
        with self.assertRaises(RuntimeError) as caught:
            H.historical_source("wf-v0.0.79")
        self.assertIn("不可用", str(caught.exception))

    def test_wrong_tree_digest_fails_explicitly(self):
        with open(H.HISTORICAL_SOURCES_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data["sources"]["wf-v0.0.79"]["release_tree_digest"] = "sha256:" + "0" * 64
        self._write_manifest(data)
        with self.assertRaises(RuntimeError) as caught:
            H.historical_source("wf-v0.0.79")
        self.assertIn("摘要不一致", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
