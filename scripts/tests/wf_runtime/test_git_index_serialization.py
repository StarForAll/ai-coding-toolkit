"""Concurrent wf commits coordinate only their shared Git index writes."""

from __future__ import annotations

import multiprocessing
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock, tasks  # noqa: E402


def _commit_worker(root: str, relative: str, started, results) -> None:
    started.set()
    try:
        expected = tasks.delivery_blob_ids(root, [relative])
        result = tasks._commit_paths(root, [relative], f"wf concurrent {relative}",
                                     expected_ids=expected)
    except tasks.TaskError as exc:
        results.put((relative, "error", exc.code, exc.facts))
    else:
        results.put((relative, "ok", bool(result.get("committed"))))


class GitIndexSerializationTest(unittest.TestCase):
    def git(self, root: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=root, text=True,
                              capture_output=True, check=True)

    def test_disjoint_wf_commits_wait_for_the_shared_git_index(self):
        with tempfile.TemporaryDirectory(prefix="wf-git-index-serial-") as temporary:
            root = Path(temporary)
            self.git(root, "init", "-q")
            self.git(root, "config", "user.email", "wf-test@example.invalid")
            self.git(root, "config", "user.name", "wf-test")
            (root / "a.txt").write_text("base a\n", encoding="utf-8")
            (root / "b.txt").write_text("base b\n", encoding="utf-8")
            (root / "user-staged.txt").write_text("base staged\n", encoding="utf-8")
            self.git(root, "add", "-A")
            self.git(root, "commit", "-qm", "base")

            (root / "user-staged.txt").write_text("independent staged change\n", encoding="utf-8")
            self.git(root, "add", "--", "user-staged.txt")
            (root / "a.txt").write_text("first wf change\n", encoding="utf-8")
            (root / "b.txt").write_text("second wf change\n", encoding="utf-8")

            hook_entered = root / "hook-entered"
            release_hook = root / "release-hook"
            hook = root / ".git" / "hooks" / "pre-commit"
            hook.write_text(
                "#!/usr/bin/env python3\n"
                "from pathlib import Path\n"
                "import time\n"
                f"entered = Path({str(hook_entered)!r})\n"
                f"release = Path({str(release_hook)!r})\n"
                "entered.write_text('ready', encoding='utf-8')\n"
                "deadline = time.monotonic() + 12\n"
                "while not release.exists() and time.monotonic() < deadline:\n"
                "    time.sleep(0.02)\n"
                "if not release.exists():\n"
                "    raise SystemExit('test did not release pre-commit hook')\n",
                encoding="utf-8")
            hook.chmod(0o755)

            context = multiprocessing.get_context("fork")
            first_started = context.Event()
            second_started = context.Event()
            results = context.Queue()
            first = context.Process(target=_commit_worker,
                                    args=(str(root), "a.txt", first_started, results))
            second = context.Process(target=_commit_worker,
                                     args=(str(root), "b.txt", second_started, results))
            first.start()
            try:
                deadline = time.monotonic() + 10
                while not hook_entered.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                if not hook_entered.exists():
                    release_hook.write_text("release", encoding="utf-8")
                    first.join(15)
                    worker_result = results.get(timeout=2) if not results.empty() else None
                    self.fail(f"first commit did not reach pre-commit: exit={first.exitcode}, "
                              f"result={worker_result}")
                self.assertTrue((root / ".git" / "index.lock").exists(),
                                "pre-commit must hold Git's actual index lock")

                second.start()
                self.assertTrue(second_started.wait(5), "second commit process did not start")
                time.sleep(0.2)
                self.assertTrue(second.is_alive(),
                                "a disjoint wf commit must wait for the shared index scope")
            finally:
                release_hook.write_text("release", encoding="utf-8")
                first.join(15)
                if second.pid is not None:
                    second.join(15)

            self.assertFalse(first.is_alive(), "first commit process did not finish")
            self.assertIsNotNone(second.pid, "second commit process was not started")
            self.assertFalse(second.is_alive(), "second commit process did not finish")
            self.assertEqual(first.exitcode, 0)
            self.assertEqual(second.exitcode, 0)
            observed = {results.get(timeout=2)[:2] for _ in range(2)}
            self.assertEqual(observed, {("a.txt", "ok"), ("b.txt", "ok")})
            self.assertEqual(self.git(root, "show", "HEAD:a.txt").stdout, "first wf change\n")
            self.assertEqual(self.git(root, "show", "HEAD:b.txt").stdout, "second wf change\n")
            self.assertEqual(self.git(root, "diff", "--cached", "--name-only").stdout.splitlines(),
                             ["user-staged.txt"])
            self.assertEqual((root / "user-staged.txt").read_text(encoding="utf-8"),
                             "independent staged change\n")
            self.assertFalse((root / ".git" / "index.lock").exists())

    def test_failure_fact_commit_releases_and_reacquires_exclusive_project_lock(self):
        with tempfile.TemporaryDirectory(prefix="wf-git-index-failure-") as temporary:
            root = Path(temporary)
            self.git(root, "init", "-q")
            self.git(root, "config", "user.email", "wf-test@example.invalid")
            self.git(root, "config", "user.name", "wf-test")
            record_dir = root / ".wf" / "tasks" / "t1"
            record_dir.mkdir(parents=True)
            (record_dir / "task.json").write_text(
                '{"schema_version": 2, "id": "t1", "status": "archived", '
                '"archive_record_files": {}}\n', encoding="utf-8")
            self.git(root, "add", "-A")
            self.git(root, "commit", "-qm", "base")

            failure = tasks.TaskError(
                "WF_PERSISTENCE_FAILED",
                {"rolled_back": False, "head_moved": True,
                 "commit": "deadbeef", "reason": "test failure"})
            with lock.acquire(root, holder_hint="run terminate") as handle:
                result = tasks._persist_task_failure_fact_commit(
                    str(root), ".wf/tasks/t1", "t1", "task.archive", failure,
                    lock_handle=handle)
                with self.assertRaises(lock.LockBusy):
                    lock.acquire(root, timeout=0, scopes=["other-task"])

            self.assertTrue(result["failure_fact_persisted"], result)
            self.assertEqual(self.git(root, "log", "-1", "--format=%s").stdout.strip(),
                             "wf: record task.archive failure t1")


if __name__ == "__main__":
    unittest.main()
