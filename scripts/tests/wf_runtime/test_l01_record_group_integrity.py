"""L01：归档记录组提交的固定清单与内容身份（2026-12-15，作者侧）。

反例（0.0.81）：记录组提交只把归档目录当 pathspec，`_commit_paths` 没有 expected_ids。
pre-commit hook 在目录里改写并重新暂存 `prd.md`、追加文件或删除必需记录时，错误内容仍
进入 HEAD；原目录因为工作树/索引不干净报 `persisted=false`，干净克隆只看 task.json 就
宣称完成。

判据（三个入口共用同一实现）：
- 提交前固定归档目录的**实际文件清单 + 每个文件的 git 内容身份**；
- 提交前按固定清单核工作树（缺失/改写/新增都拒绝，索引不动）；
- 提交后按**真实提交树**再核一次（hook 在 `git commit` 内部改写时退回提交、恢复索引）；
- 目录授权不因"在授权目录里"而扩展到提交期间新增的未确认文件。
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, gates, records, tasks  # noqa: E402

TASK_ID = "t-l01"
PRD = """# t

<!-- wf-plan:v1 -->
````json
{"schema_version": 1, "touch_paths": ["a.txt"],
 "acceptance": [{"id": "a1", "statement": "ok", "verification_ids": []}],
 "verifications": []}
````
"""


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False)



def _legacy_group_identity(root, directory):
    """作者侧旧格式夹具：工作树原始字节摘要（不投放进运行时）。"""
    projected, files = tasks._record_group_files(root, directory)
    mapping = {relative: records.file_digest(full)
               for relative, _absolute_rel, full in files}
    payload = {"task": projected, "files": mapping}
    return "sha256:" + records.sha256_hex(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8"))


class _Args:
    def __init__(self, argv):
        self.argv = list(argv)

    def value(self, name):
        if name in self.argv:
            at = self.argv.index(name)
            return self.argv[at + 1] if at + 1 < len(self.argv) else None
        return None

    def flag(self, name):
        return name in self.argv


class RecordGroupCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.directory = self.root / ".wf" / "tasks" / TASK_ID
        self.directory.mkdir(parents=True)
        (self.directory / "prd.md").write_text(PRD, encoding="utf-8")
        (self.directory / "notes.md").write_text("notes v1\n", encoding="utf-8")
        records.write_json(self.directory / "task.json", {
            "schema_version": 2, "id": TASK_ID, "title": "L01", "status": "in_progress", "phase": "finish",
            "baseline_head": self.head(),
            "plan": {"version": "v1", "complexity": "light", "tdd": False},
            "entry_snapshot": {"touch_paths": ["a.txt"]},
            "execution": {"required_steps": [], "actions": [],
                          "human_decisions": [], "debug_declarations": []},
            "check": {"result": "pass", "anchor": {"check_anchor": "fixture-check"}},
        })
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        confirmation = tasks._archive_confirmation(
            {"id": TASK_ID, "check": {"result": "pass", "anchor": {"check_anchor": "fixture-check"}}},
            tasks.delivery_blob_ids(self.root, ["a.txt"]))
        self.decision = self.root / "finish.json"
        self.decision.write_text(json.dumps([
            {"source": "human:test", "at": "2026-12-15T00:00:00Z",
             "subject": f"finish {TASK_ID}", "choice": "finish", "object_digest": confirmation, "reason": "ok",
             "task": TASK_ID},
            {"source": "human:test", "at": "2026-12-15T00:00:00Z",
             "subject": ["a.txt"], "choice": "commit", "reason": "ok",
             "object_digest": ""},
        ], ensure_ascii=False), encoding="utf-8")
        self.prd_bytes = (self.directory / "prd.md").read_bytes()

    def head(self):
        return git(self.root, "rev-parse", "HEAD").stdout.strip()

    def archive(self):
        ctx = mock.Mock(root=str(self.root))
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(tasks, "write_scope"))
            stack.enter_context(mock.patch.object(tasks, "action_holder",
                                                 return_value=(None, {})))
            stack.enter_context(mock.patch.object(gates, "final_gate_nonstep",
                                                 return_value=(True, None, {})))
            stack.enter_context(mock.patch.object(gates, "evaluate", return_value=[]))
            stack.enter_context(mock.patch.object(check, "resolve_verifications",
                                                 return_value=[]))
            return tasks.cmd_archive(ctx, _Args(["--task", TASK_ID,
                                                 "--decision", str(self.decision)]))

    def hook(self, body):
        path = self.root / ".git" / "hooks" / "pre-commit"
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(0o755)
        return path

    def remove_hook(self):
        (self.root / ".git" / "hooks" / "pre-commit").unlink(missing_ok=True)

    def archive_head(self):
        return [line for line in git(self.root, "ls-tree", "-r", "--name-only", "HEAD")
                .stdout.splitlines() if line.startswith(".wf/tasks/archive/")]

    def staged_archive(self):
        return [line for line in git(self.root, "diff", "--cached", "--name-only")
                .stdout.splitlines() if line.startswith(".wf/tasks/archive/")]

    def clone(self):
        target = Path(tempfile.mkdtemp(prefix="wf-l01-clone-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(target, ignore_errors=True))
        done = git(self.root, "clone", "-q", f"file://{self.root}", str(target))
        self.assertEqual(done.returncode, 0, done.stderr)
        return target

    def archive_bodies(self):
        """归档目录里的文件清单（每次从工作树读，hook 会改它）。"""
        base = self.root / ".wf" / "tasks" / "archive"
        found = []
        if base.is_dir():
            for path in sorted(base.rglob("*")):
                if path.is_file():
                    found.append(path.relative_to(self.root).as_posix())
        return found

    def test_normal_archive_records_the_fixed_group(self):
        payload = self.archive()
        self.assertEqual(payload["code"], "WF_OK")
        self.assertTrue(payload["facts"]["archive_persisted"]["persisted"])
        head = self.archive_head()
        self.assertTrue(any(item.endswith("/task.json") for item in head), head)
        self.assertEqual(self.staged_archive(), [])
        clone = self.clone()
        cloned = tasks.load_task(clone, TASK_ID)
        self.assertIsInstance(cloned, dict)
        self.assertTrue(tasks.settlement_facts(clone, cloned)["settled"])
        self.assertEqual(payload["facts"]["stages"][1]["result"]["committed_now"],
                         sorted(head))

    def test_hook_rewrite_is_rolled_back_and_never_claims_complete(self):
        self.hook("if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; "
                  "then exit 0; fi\n"
                  "f=$(ls .wf/tasks/archive/*/*/prd.md | head -1)\n"
                  "sed -i 's/ok/OKHACK/' \"$f\"\n"
                  "git add -A -- .wf/tasks/archive\n")
        with self.assertRaises(tasks.TaskError) as caught:
            self.archive()
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(facts["stage"], "archive.record")
        self.assertEqual(facts["reason"], "commit content does not match the precheck content")
        self.assertTrue(facts["rolled_back"])
        self.assertFalse(facts["head_moved"])
        self.assertEqual(facts["changed"][0].split("/")[-1], "prd.md")
        self.assertEqual(self.archive_head(), [])          # HEAD 没有归档记录组
        self.assertEqual(self.staged_archive(), [])        # 索引按提交前恢复
        self.assertTrue(self.archive_bodies())             # 工作树记录仍在（可续做）
        # 干净克隆里没有记录：不可能宣称完成
        clone = self.clone()
        self.assertNotIn(".wf/tasks/archive", " ".join(
            git(clone, "ls-tree", "-r", "--name-only", "HEAD").stdout.split()))

    def test_hook_extra_file_is_not_swept_in_by_the_directory_authorization(self):
        self.hook("if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; "
                  "then exit 0; fi\n"
                  "d=$(dirname $(ls .wf/tasks/archive/*/*/prd.md | head -1))\n"
                  "printf 'smuggled\\n' > \"$d/extra.md\"\n"
                  "git add -A -- .wf/tasks/archive\n")
        with self.assertRaises(tasks.TaskError) as caught:
            self.archive()
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(facts["stage"], "archive.record")
        self.assertTrue(facts["rolled_back"])
        self.assertTrue(any(item.endswith("/extra.md") for item in facts["extra"]), facts)
        self.assertEqual(self.archive_head(), [])
        self.assertEqual(self.staged_archive(), [])

    def test_hook_deleting_a_required_record_is_detected(self):
        self.hook("if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; "
                  "then exit 0; fi\n"
                  "rm \"$(ls .wf/tasks/archive/*/*/prd.md | head -1)\"\n"
                  "git add -A -- .wf/tasks/archive\n")
        with self.assertRaises(tasks.TaskError) as caught:
            self.archive()
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertTrue(facts["rolled_back"])
        self.assertTrue(any(item.endswith("/prd.md") for item in facts["changed"]), facts)
        self.assertEqual(self.archive_head(), [])
        self.assertEqual(self.staged_archive(), [])

    def test_rollback_refused_bad_record_is_never_reported_persisted(self):
        """分支策略保留坏提交：读取侧按固定文件映射拒绝，干净克隆也不认完成。"""
        info = self.root / ".git" / "info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "exclude").write_text("check-logs/\n", encoding="utf-8")
        self.hook("if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; "
                  "then exit 0; fi\n"
                  "dir=$(ls -d .wf/tasks/archive/*/*" + TASK_ID + "* | head -1)\n"
                  "mkdir -p \"$dir/check-logs/manual\"\n"
                  "printf 'injected\\n' > \"$dir/check-logs/manual/injected.log\"\n"
                  "git add -f \"$dir/check-logs/manual/injected.log\"\n")
        ref_hook = self.root / ".git" / "hooks" / "reference-transaction"
        ref_hook.write_text(
            "#!/bin/sh\n"
            "while read old new ref; do\n"
            "  case \"$old\" in 0000000000000000000000000000000000000000) continue;; esac\n"
            "  case \"$new\" in 0000000000000000000000000000000000000000) continue;; esac\n"
            "  if ! git merge-base --is-ancestor \"$old\" \"$new\" 2>/dev/null; then exit 1; fi\n"
            "done\n"
            "exit 0\n", encoding="utf-8")
        ref_hook.chmod(0o755)
        try:
            with self.assertRaises(tasks.TaskError) as caught:
                self.archive()
        finally:
            ref_hook.unlink(missing_ok=True)
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertTrue(facts.get("head_moved"), facts)
        self.assertFalse(facts.get("rolled_back"))
        self.assertTrue(any(item.endswith("/check-logs/manual/injected.log")
                            for item in facts.get("extra") or []), facts)
        task = tasks.load_task(self.root, TASK_ID)
        result = tasks.archive_persisted(self.root, task)
        self.assertFalse(result["persisted"], result)
        self.assertFalse(result["verifiable"], result)
        self.assertIn("does not match its recorded identity", result["reason"])
        clone = self.clone()
        cloned = tasks.load_task(clone, TASK_ID)
        result = tasks.archive_persisted(clone, cloned)
        self.assertFalse(result["persisted"], result)
        self.assertFalse(result["verifiable"], result)

    def test_resume_after_restoring_the_fixed_bytes(self):
        self.hook("if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; "
                  "then exit 0; fi\n"
                  "f=$(ls .wf/tasks/archive/*/*/prd.md | head -1)\n"
                  "sed -i 's/ok/OKHACK/' \"$f\"\n"
                  "git add -A -- .wf/tasks/archive\n")
        with self.assertRaises(tasks.TaskError):
            self.archive()
        self.remove_hook()
        moved = tasks.task_dir(self.root, TASK_ID)
        self.assertIsNotNone(moved)
        # 恢复被 hook 改过的字节（记录身份是在提交前固定的）
        Path(moved, "prd.md").write_bytes(self.prd_bytes)
        payload = self.archive()                        # 记录段重入
        self.assertEqual(payload["code"], "WF_OK")
        self.assertTrue(payload["facts"]["archive_persisted"]["persisted"])
        self.assertTrue(any(item.endswith("/prd.md") for item in self.archive_head()))
        blob = git(self.root, "show",
                   f"HEAD:{next(item for item in self.archive_head() if item.endswith('/prd.md'))}")
        self.assertEqual(blob.stdout, PRD)
        clone = self.clone()
        cloned = tasks.load_task(clone, TASK_ID)
        self.assertTrue(tasks.settlement_facts(clone, cloned)["settled"])


class RecordGroupHelperTest(unittest.TestCase):
    """固定清单本身：ignore 排除、显式越过、旧路径删除、目录新增拒绝。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / ".gitignore").write_text("*.log\n", encoding="utf-8")
        self.directory = self.root / ".wf" / "tasks" / "t1"
        self.directory.mkdir(parents=True)
        (self.directory / "task.json").write_text("{}\n", encoding="utf-8")
        (self.directory / "a.md").write_text("a\n", encoding="utf-8")
        (self.directory / "skip.log").write_text("log\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")

    def test_ignored_files_stay_out_unless_forced(self):
        ids = tasks.record_group_commit_ids(self.root, ".wf/tasks/t1")
        self.assertIn(".wf/tasks/t1/a.md", ids)
        self.assertNotIn(".wf/tasks/t1/skip.log", ids)
        forced = tasks.record_group_commit_ids(
            self.root, ".wf/tasks/t1", force_paths=[".wf/tasks/t1/skip.log"])
        self.assertIn(".wf/tasks/t1/skip.log", forced)

    def test_forced_ignored_file_is_committed_only_when_asked(self):
        log_rel = ".wf/tasks/t1/skip.log"
        expected = tasks.record_group_commit_ids(
            self.root, ".wf/tasks/t1", force_paths=[log_rel])
        result = tasks._commit_paths(self.root, [".wf/tasks/t1"], "wf: archive t1",
                                     force_paths=[log_rel], expected_ids=expected)
        self.assertIn(log_rel, result["committed_now"])
        self.assertIn(log_rel, git(self.root, "ls-tree", "-r", "--name-only",
                                   "HEAD").stdout.split())

    def test_old_tracked_paths_are_fixed_as_deletions(self):
        destination = self.root / ".wf" / "tasks" / "archive" / "t1"
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.rename(self.directory, destination)
        ids = tasks.record_group_commit_ids(
            self.root, ".wf/tasks/archive/t1", old_rel=".wf/tasks/t1")
        self.assertIsNone(ids.get(".wf/tasks/t1/task.json"))
        self.assertIn(".wf/tasks/archive/t1/task.json", ids)

    def test_new_file_inside_the_directory_is_refused_before_any_index_write(self):
        expected = tasks.record_group_commit_ids(self.root, ".wf/tasks/t1")
        (self.directory / "smuggled.md").write_text("x\n", encoding="utf-8")
        before = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(self.root, [".wf/tasks/t1"], "wf: archive t1",
                                expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertTrue(any(item.endswith("/smuggled.md")
                            for item in facts["unexpected_files"]), facts)
        self.assertTrue(facts["index_untouched"])
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only").stdout.strip(), "")

    def test_directory_without_fixed_members_is_refused_before_any_index_write(self):
        """目录没有固定清单成员时不得退化为整目录暂存（即使目录内只有未确认 check-logs）。"""
        package = self.root / "pkg"
        (package / "check-logs").mkdir(parents=True)
        (package / "check-logs" / "unconfirmed.txt").write_text("x\n", encoding="utf-8")
        expected = tasks.record_group_commit_ids(self.root, ".wf/tasks/t1")
        before_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        before_index = git(self.root, "diff", "--cached", "--name-only").stdout
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(self.root, ["./pkg/"], "wf: archive t1",
                                expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(facts["reason"], "authorized directory has no fixed expected files")
        self.assertEqual(facts["path"], "pkg")
        self.assertTrue(facts["index_untouched"])
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before_head)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only").stdout, before_index)
        self.assertEqual(git(self.root, "status", "--porcelain", "--", "pkg").stdout,
                         "?? pkg/\n")


class CommittedRecordIdentityTest(unittest.TestCase):
    """已提交记录组的内容身份核对（P0-01 的读取侧）：克隆与工作树同一结论。"""

    TASK_ID = "2026-" + "c" * 32
    RECORD_REL = f".wf/tasks/archive/2026-12/{TASK_ID}-l01"

    def _make(self, crlf=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        git(root, "init", "-q")
        if crlf:
            (root / ".gitattributes").write_text("*.md text eol=crlf\n", encoding="utf-8")
            git(root, "add", ".gitattributes")
            git(root, "commit", "-qm", "attributes")
        directory = root / self.RECORD_REL
        directory.mkdir(parents=True)
        records.write_json(directory / "task.json", {
            "schema_version": 1, "id": self.TASK_ID, "status": "archived",
            "terminal": "normal", "title": "committed identity",
        })
        (directory / "prd.md").write_bytes(b"# prd\r\n" if crlf else b"# prd\n")
        (directory / "review").mkdir()
        (directory / "review" / "notes.md").write_bytes(b"notes\r\n" if crlf else b"notes\n")
        tasks.bind_record_identity(root, directory)
        git(root, "add", "-A")
        git(root, "commit", "-qm", "archive record")
        return root, directory

    def _task(self, root):
        return {"id": self.TASK_ID, "terminal": "normal",
                "action": {"kind": "task.archive",
                           "head_before": git(root, "rev-list", "--max-parents=0",
                                              "HEAD").stdout.strip()}}

    def test_matching_committed_group_is_persisted(self):
        root, _directory = self._make()
        result = tasks.archive_persisted(root, self._task(root))
        self.assertTrue(result["persisted"], result)
        self.assertEqual(result["evidence"], "head_record")
        self.assertTrue(tasks._record_committed(root, self.RECORD_REL))

    def test_committed_content_change_is_not_persisted(self):
        root, directory = self._make()
        (directory / "prd.md").write_text("# changed\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "tamper")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"])
        self.assertFalse(result["verifiable"])
        self.assertEqual(result["state"], "unverifiable")
        self.assertIn("does not match its recorded identity", result["reason"])
        self.assertFalse(tasks._record_committed(root, self.RECORD_REL))

    def test_committed_missing_file_is_not_persisted(self):
        root, directory = self._make()
        (directory / "prd.md").unlink()
        git(root, "add", "-A")
        git(root, "commit", "-qm", "delete prd")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"])
        self.assertFalse(result["verifiable"])

    def test_committed_extra_file_is_not_persisted(self):
        root, directory = self._make()
        (directory / "extra.md").write_text("smuggled\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "add extra")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"])
        self.assertFalse(result["verifiable"])

    def test_clean_clone_gives_the_same_verdict(self):
        root, directory = self._make()
        (directory / "prd.md").write_text("# changed\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "tamper")
        clone = Path(tempfile.mkdtemp(prefix="wf-l01-identity-clone-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        done = git(root, "clone", "-q", f"file://{root}", str(clone))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = tasks.archive_persisted(clone, self._task(clone))
        self.assertFalse(result["persisted"])
        self.assertFalse(result["verifiable"])

    def test_missing_record_files_is_unverifiable(self):
        """缺当前文件映射的记录不能按当前记录恢复。"""
        root, directory = self._make()
        task = records.load_json(directory / "task.json")
        legacy = _legacy_group_identity(root, directory)
        task.pop("archive_record_files", None)
        task["archive_record_identity"] = legacy
        records.write_json(directory / "task.json", task)
        git(root, "add", "-A")
        git(root, "commit", "-qm", "legacy identity")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"], result)
        self.assertFalse(result["verifiable"], result)
        self.assertFalse(result["record_identity"].get("identity") == "verified", result)
        ok, facts = tasks.verify_record_identity(root, records.load_json(
            directory / "task.json"), directory)
        self.assertFalse(ok, facts)
        self.assertIn("archive_record_files", facts.get("reason", ""), facts)

    def test_eol_checkout_clone_still_matches_the_recorded_identity(self):
        root, _directory = self._make(crlf=True)
        self.assertTrue(tasks.archive_persisted(root, self._task(root))["persisted"])
        clone = Path(tempfile.mkdtemp(prefix="wf-l01-identity-eol-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        done = git(root, "clone", "-q", f"file://{root}", str(clone))
        self.assertEqual(done.returncode, 0, done.stderr)
        # 夹具自证：克隆工作树经过 eol 转换，HEAD blob 仍是 LF
        worktree = (clone / self.RECORD_REL / "prd.md").read_bytes()
        self.assertIn(b"\r\n", worktree)
        result = tasks.archive_persisted(clone, self._task(clone))
        self.assertTrue(result["persisted"], result)

    def test_forced_check_log_committed_from_local_exclude_matches_in_clone(self):
        """`--include-check-logs` 强制入库的日志：本机 exclude 不进克隆，身份仍应一致。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        git(root, "init", "-q")
        (root / ".git" / "info").mkdir(parents=True, exist_ok=True)
        (root / ".git" / "info" / "exclude").write_text(
            "/.wf/tasks/**/check-logs/\n", encoding="utf-8")
        directory = root / self.RECORD_REL
        (directory / "check-logs" / "t").mkdir(parents=True)
        records.write_json(directory / "task.json", {
            "schema_version": 1, "id": self.TASK_ID, "status": "archived",
            "terminal": "normal", "title": "forced log",
        })
        (directory / "prd.md").write_text("# prd\n", encoding="utf-8")
        (directory / "check-logs" / "t" / "v1.txt").write_text("log\n", encoding="utf-8")
        log_rel = f"{self.RECORD_REL}/check-logs/t/v1.txt"
        tasks.bind_record_identity(root, directory, force_paths=[log_rel])
        self.assertIn(log_rel, tasks.record_group_commit_ids(root, self.RECORD_REL))
        git(root, "add", "-A")
        git(root, "add", "-f", log_rel)
        git(root, "commit", "-qm", "archive with forced log")
        self.assertTrue(tasks.archive_persisted(root, self._task(root))["persisted"])
        clone = Path(tempfile.mkdtemp(prefix="wf-l01-forced-clone-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        done = git(root, "clone", "-q", f"file://{root}", str(clone))
        self.assertEqual(done.returncode, 0, done.stderr)
        # 克隆里该文件不再被本机 exclude 忽略；固定文件映射已包含这份强制日志，
        # 所以读取侧仍能逐文件认可它（注入的额外日志则会因不在映射里被拒绝）。
        result = tasks.archive_persisted(clone, self._task(clone))
        self.assertTrue(result["persisted"], result)

    def test_injected_check_log_is_not_covered_by_the_fixed_map(self):
        """未确认的 check-logs 文件不能被“排除整个 check-logs 目录”的匹配放过。"""
        root, _directory = self._make()
        log = root / self.RECORD_REL / "check-logs" / "manual" / "injected.log"
        log.parent.mkdir(parents=True)
        log.write_text("injected\n", encoding="utf-8")
        git(root, "add", "-f", str(log.relative_to(root)))
        git(root, "commit", "-qm", "inject log")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"])
        self.assertFalse(result["verifiable"])
        self.assertEqual(result["state"], "unverifiable")
        clone = Path(tempfile.mkdtemp(prefix="wf-l01-injected-clone-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        done = git(root, "clone", "-q", f"file://{root}", str(clone))
        self.assertEqual(done.returncode, 0, done.stderr)
        cloned = tasks.archive_persisted(clone, self._task(clone))
        self.assertFalse(cloned["persisted"])
        self.assertFalse(cloned["verifiable"])

    def test_missing_record_files_forced_check_log_is_not_read(self):
        """缺当前文件映射的记录不按任务记录自证强制日志。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        git(root, "init", "-q")
        info = root / ".git" / "info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "exclude").write_text("/.wf/tasks/**/check-logs/\n", encoding="utf-8")
        active = f".wf/tasks/{self.TASK_ID}-legacy"
        directory = root / self.RECORD_REL
        (directory / "check-logs" / "t").mkdir(parents=True)
        log = (directory / "check-logs" / "t" / "v1.log")
        log.write_bytes(b"argv: ...\nexit_code: 0\n\nok\n")
        task = {
            "schema_version": 1, "id": self.TASK_ID, "status": "archived",
            "terminal": "normal", "title": "legacy forced log",
            "moved_from": active,
            "check": {"commands": [{
                "evidence_ref": f"{active}/check-logs/t/v1.log",
                "log_digest": "sha256:" + records.sha256_hex(log.read_bytes()),
            }]},
        }
        records.write_json(directory / "task.json", task)
        (directory / "prd.md").write_text("# prd\n", encoding="utf-8")
        legacy = _legacy_group_identity(root, directory)
        task["archive_record_identity"] = legacy
        records.write_json(directory / "task.json", task)
        log_rel = f"{self.RECORD_REL}/check-logs/t/v1.log"
        git(root, "add", "-A")
        git(root, "add", "-f", log_rel)
        git(root, "commit", "-qm", "legacy archive with forced log")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"], result)
        self.assertFalse(result["verifiable"], result)

    def test_missing_record_files_unreferenced_check_log_is_not_accepted(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        git(root, "init", "-q")
        info = root / ".git" / "info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "exclude").write_text("/.wf/tasks/**/check-logs/\n", encoding="utf-8")
        active = f".wf/tasks/{self.TASK_ID}-legacy"
        directory = root / self.RECORD_REL
        (directory / "check-logs" / "t").mkdir(parents=True)
        log = directory / "check-logs" / "t" / "v1.log"
        log.write_bytes(b"legit\n")
        task = {
            "schema_version": 1, "id": self.TASK_ID, "status": "archived",
            "terminal": "normal", "title": "legacy injected log",
            "moved_from": active,
            "check": {"commands": [{
                "evidence_ref": f"{active}/check-logs/t/v1.log",
                "log_digest": "sha256:" + records.sha256_hex(log.read_bytes()),
            }]},
        }
        records.write_json(directory / "task.json", task)
        (directory / "prd.md").write_text("# prd\n", encoding="utf-8")
        legacy = _legacy_group_identity(root, directory)
        task["archive_record_identity"] = legacy
        records.write_json(directory / "task.json", task)
        injected = directory / "check-logs" / "manual" / "injected.log"
        injected.parent.mkdir(parents=True)
        injected.write_bytes(b"injected\n")
        git(root, "add", "-A")
        git(root, "add", "-f", f"{self.RECORD_REL}/check-logs/t/v1.log")
        git(root, "add", "-f", f"{self.RECORD_REL}/check-logs/manual/injected.log")
        git(root, "commit", "-qm", "legacy archive with injected log")
        result = tasks.archive_persisted(root, self._task(root))
        self.assertFalse(result["persisted"], result)
        self.assertFalse(result["verifiable"], result)


if __name__ == "__main__":
    unittest.main()
